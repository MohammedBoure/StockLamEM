# api/server.py
"""HTTP API Server and Request Handler for StockLam Mobile & Barcode Clients."""

from __future__ import annotations

import json
import logging
from http import HTTPStatus
from urllib.parse import urlparse

from ..auth import authenticate_user
from ..services.barcode_service import resolve_barcode
from ..services.dispatch_service import (
    assign_mobile_bon_transporter,
    bulk_dispatch,
    safe_consume,
    safe_transfer,
    validate_mobile_bon_dispatch,
)
from ..services.inventory_count_service import (
    apply_session,
    bulk_scan_session,
    cancel_session,
    create_session,
    delete_session,
    mark_session_review,
    scan_session_barcode,
    update_session_line_quantity,
)
from ..services.order_session_service import create_client as create_order_client


class PostApiMixin:
    """Authenticated POST handlers (auth, scans, order sessions, stock, dispatch, inventory)."""

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if self._handle_post_portals(path):
            return

        if not self._is_authorized():
            self._send_error(HTTPStatus.UNAUTHORIZED, "Clé API non autorisée (X-API-Key invalide).")
            return

        if not self.data_manager:
            self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Gestionnaire de données StockLam indisponible.")
            return

        # 1. Authentification utilisateur / Connexion compte
        if path == "/api/auth/login":
            try:
                data = self._read_body()
                username = str(data.get("username") or "").strip()
                password = str(data.get("password") or "").strip()
                if not username or not password:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Nom d'utilisateur et mot de passe obligatoires.")
                    return

                user = authenticate_user(self.data_manager, username, password)
                if not user:
                    self._send_error(HTTPStatus.UNAUTHORIZED, "Nom d'utilisateur ou mot de passe incorrect.")
                    return

                self._send_json(HTTPStatus.OK, {
                    "success": True,
                    "message": "Authentification réussie.",
                    "user": user,
                })
            except Exception as exc:
                logging.exception("Erreur lors de l'authentification API")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        # 2. Pont de Scan Bureau (Desktop Remote Scan Bridge)
        if path == "/api/remote-scans":
            try:
                data = self._read_body()
                barcode = str(data.get("barcode") or "").strip()
                if not barcode:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Le code-barres est obligatoire.")
                    return
                callback = getattr(self.server, "remote_scan_callback", None)
                if not callable(callback):
                    self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "La saisie directe sur bureau est indisponible.")
                    return
                logging.info("Code-barres reçu depuis mobile: %s", barcode)
                accepted = callback(barcode)
                if accepted is False:
                    self._send_error(HTTPStatus.CONFLICT, "L'application bureau a rejeté la saisie du code-barres.")
                    return
                self._send_json(HTTPStatus.OK, {
                    "success": True,
                    "status": "SENT",
                    "barcode": barcode,
                    "message": "Code-barres transmis avec succès à l'application bureau.",
                })
            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
            except Exception as exc:
                logging.exception("Erreur lors de la transmission du scan distant")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        # 2b. Sessions de Commandes (Créer une session / Clients / Supprimer / Ajouter produit)
        if path == "/api/order-sessions/clients":
            try:
                data = self._read_body()
                result = create_order_client(
                    data_manager=self.data_manager,
                    name=data.get("full_name") or data.get("name") or data.get("client_name") or "",
                    phone=data.get("phone") or data.get("client_phone") or "",
                    address=data.get("client_address") or data.get("address") or "",
                    city=data.get("city") or "Jijel",
                    price_tier=data.get("price_tier") or "Prix_1",
                )
                http_status = HTTPStatus.CREATED if result.get("success") else HTTPStatus.BAD_REQUEST
                self._send_json(http_status, result)
            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
            except Exception as exc:
                logging.exception("Erreur création client mobile API")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        if path == "/api/order-sessions":
            bridge = getattr(self.server, "order_session_bridge", None)
            if bridge is None:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Pont de sessions Commandes indisponible.")
                return
            try:
                data = self._read_body()
                client_name = (
                    data.get("client_name")
                    or data.get("customer_name")
                    or ""
                )
                client_phone = (
                    data.get("client_phone")
                    or data.get("phone")
                    or ""
                )
                client_address = (
                    data.get("client_address")
                    or data.get("customer_address")
                    or data.get("address")
                    or ""
                )
                delivery_address = (
                    data.get("delivery_address")
                    or data.get("preferred_location")
                    or data.get("delivery_location")
                    or data.get("location")
                    or ""
                )
                result = bridge.create_session(
                    client_id=data.get("client_id"),
                    label=data.get("label"),
                    created_by=data.get("created_by"),
                    client_name=client_name,
                    client_phone=client_phone,
                    client_address=client_address,
                    delivery_address=delivery_address,
                )
                http_status = HTTPStatus.CREATED if result.get("success") else HTTPStatus.BAD_REQUEST
                self._send_json(http_status, result)
            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
            except Exception as exc:
                logging.exception("Erreur création session Commandes API")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        if path.startswith("/api/order-sessions/") and path.endswith("/items/price"):
            bridge = getattr(self.server, "order_session_bridge", None)
            if bridge is None:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Pont de sessions Commandes indisponible.")
                return
            parts = [p for p in path.split("/") if p]
            if len(parts) == 5 and parts[1] == "order-sessions" and parts[3] == "items" and parts[4] == "price":
                target_sid = parts[2]
                try:
                    data = self._read_body()
                    raw_price = data.get("unit_price")
                    if raw_price is None:
                        raw_price = data.get("unit_price_ttc")
                    if raw_price is None:
                        raw_price = data.get("price")
                    result = bridge.update_item_price(
                        session_id=target_sid,
                        product_id=int(data.get("product_id") or 0),
                        unit_price=float(raw_price or 0.0),
                        actor=data.get("actor"),
                    )
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                except json.JSONDecodeError:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
                except (TypeError, ValueError):
                    self._send_error(HTTPStatus.BAD_REQUEST, "Prix ou produit invalide.")
                except Exception as exc:
                    logging.exception("Erreur mise à jour prix session Commandes API")
                    self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

        if path.startswith("/api/order-sessions/") and path.endswith("/items/qty"):
            bridge = getattr(self.server, "order_session_bridge", None)
            if bridge is None:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Pont de sessions Commandes indisponible.")
                return
            parts = [p for p in path.split("/") if p]
            if len(parts) == 5 and parts[1] == "order-sessions" and parts[3] == "items" and parts[4] == "qty":
                target_sid = parts[2]
                try:
                    data = self._read_body()
                    result = bridge.update_item_qty(
                        session_id=target_sid,
                        product_id=int(data.get("product_id") or 0),
                        delta=int(data.get("delta") or 0),
                        actor=data.get("actor"),
                    )
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                except json.JSONDecodeError:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
                except Exception as exc:
                    logging.exception("Erreur mise à jour quantité session Commandes API")
                    self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

        if path.startswith("/api/order-sessions/") and path.endswith("/items"):
            bridge = getattr(self.server, "order_session_bridge", None)
            if bridge is None:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Pont de sessions Commandes indisponible.")
                return
            parts = [p for p in path.split("/") if p]
            if len(parts) == 4 and parts[1] == "order-sessions" and parts[3] == "items":
                target_sid = parts[2]
                try:
                    data = self._read_body()
                    result = bridge.add_item(
                        session_id=target_sid,
                        product_id=data.get("product_id"),
                        barcode=data.get("barcode"),
                        quantity=data.get("quantity", 1),
                        price_tier=data.get("price_tier"),
                        added_by=data.get("added_by"),
                    )
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                except json.JSONDecodeError:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
                except Exception as exc:
                    logging.exception("Erreur ajout produit session Commandes API")
                    self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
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
                except json.JSONDecodeError:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
                except Exception as exc:
                    logging.exception("Erreur mise à jour client session Commandes API")
                    self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

        if path.startswith("/api/order-sessions/") and path.endswith("/delete"):
            bridge = getattr(self.server, "order_session_bridge", None)
            if bridge is None:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Pont de sessions Commandes indisponible.")
                return
            parts = [p for p in path.split("/") if p]
            if len(parts) == 4 and parts[1] == "order-sessions" and parts[3] == "delete":
                target_sid = parts[2]
                try:
                    data = self._read_body()
                    result = bridge.delete_session(
                        session_id=target_sid,
                        actor=data.get("actor"),
                    )
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                except Exception as exc:
                    logging.exception("Erreur suppression session Commandes API")
                    self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

        # 3. Consommation directe sécurisée avec vérification FEFO
        if path == "/api/stock/consume":
            try:
                data = self._read_body()
                batch_id = data.get("batch_id")
                barcode = data.get("barcode")
                qty = float(data.get("qty", 1) or 1)
                user_id = data.get("user_id")
                allow_fefo_override = bool(data.get("allow_fefo_override", False))
                notes = data.get("notes")

                # Si le batch_id n'a pas été fourni mais que le code-barres l'est
                if not batch_id and barcode:
                    res_bc = resolve_barcode(self.data_manager, str(barcode))
                    if res_bc.get("found") and res_bc.get("scanned_batch"):
                        batch_id = res_bc["scanned_batch"]["Batch_ID"]
                    elif res_bc.get("found") and res_bc.get("recommended_batch_id"):
                        batch_id = res_bc["recommended_batch_id"]

                if not batch_id:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Le 'batch_id' (ou un 'barcode' valide) est obligatoire.")
                    return

                result = safe_consume(
                    data_manager=self.data_manager,
                    batch_id=int(batch_id),
                    qty=int(qty),
                    user_id=user_id,
                    allow_fefo_override=allow_fefo_override,
                    notes=notes,
                )

                status_code = HTTPStatus.OK if result.get("success") else (
                    HTTPStatus.CONFLICT if result.get("fefo_violation") else HTTPStatus.BAD_REQUEST
                )
                self._send_json(status_code, result)
            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
            except Exception as exc:
                logging.exception("Erreur lors de la consommation directe API")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        # 4. Transfert d'emplacement sécurisé
        if path == "/api/stock/transfer":
            try:
                data = self._read_body()
                batch_id = data.get("batch_id")
                target_location_id = data.get("target_location_id")
                qty = float(data.get("qty", 1) or 1)
                user_id = data.get("user_id")

                if not batch_id or not target_location_id:
                    self._send_error(HTTPStatus.BAD_REQUEST, "'batch_id' et 'target_location_id' sont obligatoires.")
                    return

                result = safe_transfer(
                    data_manager=self.data_manager,
                    batch_id=int(batch_id),
                    target_location_id=int(target_location_id),
                    qty=int(qty),
                    user_id=user_id,
                )

                status_code = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                self._send_json(status_code, result)
            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
            except Exception as exc:
                logging.exception("Erreur lors du transfert de lot API")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        # 5. Saisie Rapide Groupée (Bulk Dispatch / Multi-Produits)
        if path == "/api/stock/bulk-dispatch":
            try:
                data = self._read_body()
                mode = str(data.get("mode") or "consume")
                items = data.get("items") or []
                user_id = data.get("user_id")
                allow_fefo_override = bool(data.get("allow_fefo_override", False))

                result = bulk_dispatch(
                    data_manager=self.data_manager,
                    mode=mode,
                    items=items,
                    user_id=user_id,
                    allow_fefo_override=allow_fefo_override,
                )
                self._send_json(HTTPStatus.OK, result)
            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
            except Exception as exc:
                logging.exception("Erreur lors de la saisie groupée multi-produits")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        # 5b. Sortie Magasin (Assignation Transporteur & Validation Sortie)
        if path == "/api/dispatch/assign-transporter":
            try:
                data = self._read_body()
                order_id = int(data.get("order_id") or 0)
                if order_id <= 0:
                    self._send_error(HTTPStatus.BAD_REQUEST, "order_id requis.")
                    return
                res = assign_mobile_bon_transporter(
                    data_manager=self.data_manager,
                    order_id=order_id,
                    transporter_id=data.get("transporter_id"),
                    transporter_name=data.get("transporter_name"),
                    transporter_phone=data.get("transporter_phone"),
                    user_id=int(data.get("user_id") or 1),
                    exit_bond_id=data.get("exit_bond_id"),
                    allow_clear=bool(data.get("allow_clear", True)),
                )
                self._send_json(HTTPStatus.OK, res)
            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
            except Exception as exc:
                logging.exception("Erreur assignation transporteur mobile")
                self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
            return

        if path == "/api/dispatch/validate":
            try:
                data = self._read_body()
                order_id = int(data.get("order_id") or 0)
                items = data.get("items") or []
                if order_id <= 0:
                    self._send_error(HTTPStatus.BAD_REQUEST, "order_id requis.")
                    return
                res = validate_mobile_bon_dispatch(
                    data_manager=self.data_manager,
                    order_id=order_id,
                    items=items,
                    user_id=int(data.get("user_id") or 1),
                    force_override=bool(data.get("force_override", False)),
                    transporter_id=data.get("transporter_id"),
                    transporter_name=data.get("transporter_name"),
                    transporter_phone=data.get("transporter_phone"),
                    revision_code=data.get("revision_code"),
                )
                self._send_json(HTTPStatus.OK, res)
            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
            except Exception as exc:
                logging.exception("Erreur validation sortie magasin mobile")
                self._send_error(HTTPStatus.BAD_REQUEST, str(exc))
            return

        # 6. Création de Session d'Inventaire
        if path == "/api/inventory-sessions":
            try:
                data = self._read_body()
                name = str(data.get("name") or data.get("session_name") or "").strip()
                scope_type = str(data.get("scope_type") or "ALL").upper()
                scope_id = data.get("scope_id")
                user_id = data.get("user_id")
                notes = data.get("notes")

                if not name:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Le nom de la session est obligatoire.")
                    return

                result = create_session(
                    data_manager=self.data_manager,
                    name=name,
                    scope_type=scope_type,
                    scope_id=int(scope_id) if scope_id is not None else None,
                    created_by=user_id,
                    notes=notes,
                )
                http_status = HTTPStatus.CREATED if result.get("success") else HTTPStatus.BAD_REQUEST
                self._send_json(http_status, result)
            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
            except Exception as exc:
                logging.exception("Erreur lors de la création de session d'inventaire")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        # 7. Actions sur Sessions d'Inventaire
        session_id, action, sub_id = self._parse_session_route(path)
        if session_id:
            try:
                data = self._read_body()

                # Scan individuel
                if action == "scan":
                    barcode = str(data.get("barcode") or "").strip()
                    qty = float(data.get("qty", 1) or 1)
                    user_id = data.get("user_id")
                    replace_counted = bool(data.get("replace_counted", True))

                    result = scan_session_barcode(
                        data_manager=self.data_manager,
                        session_id=session_id,
                        barcode=barcode,
                        qty=qty,
                        user_id=user_id,
                        replace_counted=replace_counted,
                    )
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                    return

                # Scan groupé (synchronisation hors-ligne)
                if action == "bulk-scan":
                    scans = data.get("scans") or []
                    user_id = data.get("user_id")
                    replace_counted = bool(data.get("replace_counted", False))

                    result = bulk_scan_session(
                        data_manager=self.data_manager,
                        session_id=session_id,
                        scans=scans,
                        user_id=user_id,
                        replace_counted=replace_counted,
                    )
                    self._send_json(HTTPStatus.OK, result)
                    return

                # Modification manuelle de quantité de ligne
                if action == "lines" and sub_id:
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

                # Passage en revue
                if action == "review":
                    result = mark_session_review(self.data_manager, session_id)
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                    return

                # Application des écarts au stock réel
                if action == "apply":
                    user_id = data.get("user_id")
                    allow_unknown = bool(data.get("allow_unknown", False))
                    uncounted_action = str(data.get("uncounted_action") or "ignore")
                    conflict_resolutions = data.get("conflict_resolutions")

                    result = apply_session(
                        data_manager=self.data_manager,
                        session_id=session_id,
                        user_id=user_id,
                        allow_unknown=allow_unknown,
                        uncounted_action=uncounted_action,
                        conflict_resolutions=conflict_resolutions,
                    )
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                    return

                # Annulation de session
                if action == "cancel":
                    user_id = data.get("user_id")
                    result = cancel_session(self.data_manager, session_id, user_id=user_id)
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                    return

                # Suppression de session
                if action == "delete":
                    result = delete_session(self.data_manager, session_id)
                    http_status = HTTPStatus.OK if result.get("success") else HTTPStatus.BAD_REQUEST
                    self._send_json(http_status, result)
                    return

            except json.JSONDecodeError:
                self._send_error(HTTPStatus.BAD_REQUEST, "Corps JSON invalide.")
                return
            except Exception as exc:
                logging.exception("Erreur lors du traitement de l'action d'inventaire")
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
                return

        self._send_error(HTTPStatus.NOT_FOUND, "Point d'accès API introuvable.")
