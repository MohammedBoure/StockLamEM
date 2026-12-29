# api/server.py
"""HTTP API Server and Request Handler for StockLam Mobile & Barcode Clients."""

from __future__ import annotations

import json
import logging
from http import HTTPStatus
from urllib.parse import urlparse

from ..services.inventory_count_service import delete_session, update_session_line_quantity


class PutDeleteRoutesMixin:
    """HTTP PUT and DELETE route handlers for order and inventory sessions."""

    def do_PUT(self):
        if not self._is_authorized():
            self._send_error(HTTPStatus.UNAUTHORIZED, "Clé API non autorisée (X-API-Key invalide).")
            return

        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if not self.data_manager:
            self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Gestionnaire de données StockLam indisponible.")
            return

        if path.startswith("/api/order-sessions/") and path.endswith("/bond-type"):
            bridge = getattr(self.server, "order_session_bridge", None)
            if bridge is None:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Pont de sessions Commandes indisponible.")
                return
            parts = [p for p in path.split("/") if p]
            if len(parts) == 4 and parts[1] == "order-sessions" and parts[3] == "bond-type":
                target_sid = parts[2]
                try:
                    data = self._read_body()
                    result = bridge.update_session_bond_type(
                        session_id=target_sid,
                        bond_type=str(data.get("bond_type") or "BON_C"),
                        actor=data.get("actor"),
                    )
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                except json.JSONDecodeError:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
                except Exception as exc:
                    logging.exception("Erreur mise à jour type de bon session Commandes API")
                    self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

        if path.startswith("/api/order-sessions/") and path.endswith("/delivery"):
            bridge = getattr(self.server, "order_session_bridge", None)
            if bridge is None:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Pont de sessions Commandes indisponible.")
                return
            parts = [p for p in path.split("/") if p]
            if len(parts) == 4 and parts[1] == "order-sessions" and parts[3] == "delivery":
                target_sid = parts[2]
                try:
                    data = self._read_body()
                    result = bridge.update_session_delivery(
                        session_id=target_sid,
                        delivery_details=data.get("delivery_details"),
                        actor=data.get("actor"),
                    )
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                except json.JSONDecodeError:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
                except Exception as exc:
                    logging.exception("Erreur mise à jour livraison session Commandes API")
                    self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

        if path.startswith("/api/order-sessions/") and path.endswith("/client"):
            bridge = getattr(self.server, "order_session_bridge", None)
            if bridge is None:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Pont de sessions Commandes indisponible.")
                return
            parts = [p for p in path.split("/") if p]
            if len(parts) == 4 and parts[1] == "order-sessions" and parts[3] == "client":
                target_sid = parts[2]
                try:
                    data = self._read_body()
                    result = bridge.update_session_client(
                        session_id=target_sid,
                        client_id=data.get("client_id"),
                        client_name=data.get("client_name") or data.get("full_name") or "",
                        client_phone=data.get("client_phone") or data.get("phone") or "",
                        client_address=data.get("client_address") or data.get("customer_address") or data.get("address") or "",
                        delivery_address=data.get("delivery_address") or data.get("delivery_location") or data.get("location") or "",
                        actor=data.get("actor"),
                    )
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                    return
                except json.JSONDecodeError:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
                    return
                except Exception as exc:
                    logging.exception("Erreur mise à jour client session Commandes API")
                    self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                    return

        session_id, action, sub_id = self._parse_session_route(path)
        if session_id and action == "lines" and sub_id:
            try:
                data = self._read_body()
                counted_qty = float(data.get("counted_qty", 0))
                result = update_session_line_quantity(
                    data_manager=self.data_manager,
                    session_id=session_id,
                    line_id=int(sub_id),
                    counted_qty=counted_qty,
                )
                http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                self._send_json(http_status, result)
                return
            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
                return
            except Exception as exc:
                logging.exception("Erreur lors de la mise à jour de ligne")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

        self._send_error(HTTPStatus.NOT_FOUND, "Point d'accès API introuvable.")

    # =========================================================================
    # DELETE Endpoints
    # =========================================================================
    def do_DELETE(self):
        if not self._is_authorized():
            self._send_error(HTTPStatus.UNAUTHORIZED, "Clé API non autorisée (X-API-Key invalide).")
            return

        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if not self.data_manager:
            self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Gestionnaire de données StockLam indisponible.")
            return

        if path.startswith("/api/order-sessions/"):
            parts = [p for p in path.split("/") if p]
            if len(parts) == 3 and parts[1] == "order-sessions":
                bridge = getattr(self.server, "order_session_bridge", None)
                if bridge is None:
                    self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Pont de sessions Commandes indisponible.")
                    return
                try:
                    result = bridge.delete_session(session_id=parts[2])
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                    return
                except Exception as exc:
                    logging.exception("Erreur suppression session Commandes API")
                    self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                    return

        session_id, action, sub_id = self._parse_session_route(path)
        if session_id and action is None:
            try:
                result = delete_session(self.data_manager, session_id)
                http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                self._send_json(http_status, result)
                return
            except Exception as exc:
                logging.exception("Erreur lors de la suppression de la session d'inventaire")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

        self._send_error(HTTPStatus.NOT_FOUND, "Point d'accès API introuvable.")
