# api/server.py
"""HTTP API Server and Request Handler for StockLam Mobile & Barcode Clients."""

from __future__ import annotations

import json
import logging
import socket
import uuid
from datetime import date, datetime
from decimal import Decimal
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional
from urllib.parse import parse_qs, urlparse

from .auth import authenticate_user, get_active_users_list, is_request_authorized
from .services.barcode_service import resolve_barcode
from .services.dispatch_service import (
    assign_mobile_bon_transporter,
    bulk_dispatch,
    list_mobile_dispatch_queue,
    resolve_dispatch_barcode,
    safe_consume,
    safe_transfer,
    validate_mobile_bon_dispatch,
)
from .services.fefo_service import evaluate_fefo_compliance
from .services.inventory_count_service import (
    apply_session,
    bulk_scan_session,
    cancel_session,
    create_session,
    delete_session,
    get_inventory_scopes,
    get_session_by_id,
    get_session_line,
    get_session_lines,
    get_session_summary,
    get_sessions,
    mark_session_review,
    scan_session_barcode,
    update_session_line_quantity,
)
from .services.location_service import get_locations
from .services.order_session_service import (
    create_client as create_order_client,
    list_clients as list_order_clients,
    search_catalog as search_order_catalog,
)


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _device_identity() -> tuple[str, str]:
    name = socket.gethostname() or "StockLam PC"
    return name, f"{name}-{uuid.getnode():012x}"


class StockLamApiHandler(BaseHTTPRequestHandler):
    server_version = "StockLamAPI/1.1"

    def log_message(self, format, *args):
        logging.info("API HTTP %s - %s", self.client_address[0], format % args)

    @property
    def data_manager(self) -> Any:
        return getattr(self.server, "data_manager", None)

    def _send_json(self, status: int, payload: Dict[str, Any]):
        body = json.dumps(payload, ensure_ascii=False, default=_json_default).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, status: int, message: str, **kwargs):
        payload = {"success": False, "message": message}
        payload.update(kwargs)
        self._send_json(status, payload)

    def _is_authorized(self) -> bool:
        return is_request_authorized(self.headers)

    def _is_update_authorized(self) -> bool:
        from updater.config import get_update_token
        return is_request_authorized(self.headers, token=get_update_token())

    def _stream_file_with_range(self, file_path: str, download_name: str) -> None:
        import os as _os
        file_size = _os.path.getsize(file_path)
        range_header = self.headers.get("Range")
        start = 0
        end = max(0, file_size - 1)
        status = HTTPStatus.OK

        if range_header and range_header.strip().lower().startswith("bytes=") and file_size > 0:
            spec = range_header.strip()[6:].split(",", 1)[0].strip()
            if "-" in spec:
                s_part, e_part = spec.split("-", 1)
                try:
                    if s_part:
                        start = max(0, int(s_part))
                    if e_part:
                        end = min(file_size - 1, int(e_part))
                    if start >= file_size or start > end:
                        self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                        self.send_header("Content-Range", f"bytes */{file_size}")
                        self.end_headers()
                        return
                    status = HTTPStatus.PARTIAL_CONTENT
                except ValueError:
                    start, end, status = 0, max(0, file_size - 1), HTTPStatus.OK

        length = (end - start + 1) if file_size > 0 else 0
        self.send_response(status)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()

        remaining = length
        chunk_size = 256 * 1024
        with open(file_path, "rb") as f:
            if start > 0:
                f.seek(start)
            while remaining > 0:
                chunk = f.read(min(chunk_size, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    break
                remaining -= len(chunk)

    def _read_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw or "{}")

    def _parse_session_route(self, path: str):
        parts = [part for part in path.split("/") if part]
        if len(parts) < 2 or parts[0] != "api" or parts[1] != "inventory-sessions":
            return None, None, None
        if len(parts) == 2:
            return None, None, None
        try:
            session_id = int(parts[2])
        except (TypeError, ValueError):
            return None, None, None
        action = parts[3] if len(parts) > 3 else None
        sub_id = None
        if len(parts) > 4:
            try:
                sub_id = int(parts[4])
            except (TypeError, ValueError):
                sub_id = parts[4]
        return session_id, action, sub_id

    def do_OPTIONS(self):
        self._send_json(HTTPStatus.OK, {"success": True})

    # =========================================================================
    # GET Endpoints
    # =========================================================================
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)

        try:
            # 0a. Security Gate Exit Scanner Portal (`/gate`)
            if path == "/gate":
                from api.gate_portal import GATE_PORTAL_HTML
                raw = GATE_PORTAL_HTML.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/api/gate/recent":
                from database.gate_exit_manager import list_recent_gate_exits
                db_obj = getattr(self.data_manager, "db", None)
                exits = list_recent_gate_exits(db_obj, limit=12) if db_obj else []
                self._send_json(HTTPStatus.OK, {"success": True, "exits": exits})
                return

            # 0b. Mobile Driver Dispatch Portal (PWA)
            if path == "/driver":
                from api.driver_portal import DRIVER_PORTAL_HTML
                raw = DRIVER_PORTAL_HTML.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/admin/drivers-map":
                from api.driver_portal import ADMIN_MAP_HTML
                raw = ADMIN_MAP_HTML.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/api/admin/drivers-locations":
                import os
                from http.cookies import SimpleCookie
                from api.driver_portal import list_active_driver_locations, verify_admin_session_token
                secret = getattr(self.server, "_admin_map_secret", None) or os.getenv("STOCKLAM_SECRET_KEY", "")
                ck_raw = self.headers.get("Cookie") or ""
                ck = SimpleCookie()
                try:
                    ck.load(ck_raw)
                except Exception:
                    pass
                tok = ck["stocklam_admin_map"].value if "stocklam_admin_map" in ck else ""
                if not secret or not verify_admin_session_token(tok, secret):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"success": False, "message": "مطلوب تسجيل دخول الأدمن"})
                    return
                if not self.data_manager or not getattr(self.data_manager, "db", None):
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "message": "Database unavailable"})
                    return
                self._send_json(HTTPStatus.OK, list_active_driver_locations(self.data_manager.db))
                return

            if path == "/api/driver/routes":
                import os
                from http.cookies import SimpleCookie
                from api.driver_portal import list_routes_for_driver, verify_driver_session_token
                secret = getattr(self.server, "_admin_map_secret", None) or os.getenv("STOCKLAM_SECRET_KEY", "")
                ck_raw = self.headers.get("Cookie") or ""
                ck = SimpleCookie()
                try:
                    ck.load(ck_raw)
                except Exception:
                    pass
                tok = ck["stocklam_driver_sess"].value if "stocklam_driver_sess" in ck else ""
                drv_sess = verify_driver_session_token(tok, secret) if secret else None
                if not drv_sess:
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"success": False, "message": "مطلوب تسجيل دخول الناقل برمز PIN"})
                    return
                if not self.data_manager or not getattr(self.data_manager, "db", None):
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "message": "Database unavailable"})
                    return
                self._send_json(HTTPStatus.OK, list_routes_for_driver(self.data_manager.db, drv_sess["phone"]))
                return

            # 0. Public Customer Delivery Confirmation Portal (HMAC token-gated)
            if path.startswith("/livraison/"):
                from api.customer_delivery_portal import (
                    fetch_order_for_portal,
                    get_order_qr_version,
                    render_portal_html,
                    verify_order_token_with_version,
                )
                tok = path.split("/livraison/", 1)[1].strip("/")
                parsed_tok = verify_order_token_with_version(tok)
                if not parsed_tok:
                    raw = "<html><body dir='rtl' style='font-family:Arial;padding:30px;text-align:center'><h2>رابط غير صالح / Lien invalide</h2></body></html>".encode("utf-8")
                    self.send_response(HTTPStatus.NOT_FOUND)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                order = fetch_order_for_portal(self.data_manager, parsed_tok[0])
                if not order:
                    raw = "<html><body dir='rtl' style='font-family:Arial;padding:30px;text-align:center'><h2>البون غير موجود / Bon introuvable</h2></body></html>".encode("utf-8")
                    self.send_response(HTTPStatus.NOT_FOUND)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                if parsed_tok[2] < get_order_qr_version(order.get("Delivery_Notes") or ""):
                    raw = "<html><body dir='rtl' style='font-family:Arial;padding:36px;text-align:center;background:#FEF2F2;color:#991B1B'><h2>🔒 تم إيقاف هذه الورقة القديمة</h2><p>تم إصدار نسخة بديلة بكود QR جديد. يرجى مسح النسخة الجديدة أو الاتصال بالمحل.</p></body></html>".encode("utf-8")
                    self.send_response(HTTPStatus.FORBIDDEN)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                raw = render_portal_html(order, tok).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            # 1. Health & Capabilities
            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {
                    "success": True,
                    "app": "StockLam",
                    "version": "1.1",
                    "service": "stocklam_api",
                    "device_name": getattr(self.server, "device_name", "StockLam PC"),
                    "device_id": getattr(self.server, "device_id", "stocklam-pc"),
                    "remote_input": callable(getattr(self.server, "remote_scan_callback", None)),
                    "capabilities": [
                        "barcode_lookup",
                        "user_auth",
                        "safe_consumption",
                        "safe_transfer",
                        "bulk_dispatch",
                        "fefo_validation",
                        "location_catalog",
                        "remote_scans",
                        "inventory_sessions",
                        "order_sessions",
                        "dispatch_queue",
                        "dispatch_resolve_barcode",
                        "dispatch_assign_transporter",
                        "dispatch_validate",
                    ],
                })
                return

            # 0c. LAN Auto-Update Server endpoints (`/api/updates/*`, protected by UPDATE_API_TOKEN)
            if path == "/api/updates/latest":
                if not self._is_update_authorized():
                    self._send_error(HTTPStatus.UNAUTHORIZED, "Clé API mise à jour invalide.")
                    return
                from database.update_manager import get_active_release, get_terminal_force_flag
                from updater.config import get_update_storage_dir
                db_obj = getattr(self.data_manager, "db", None)
                brand = (query.get("brand", ["stocklam"])[0] or "stocklam").strip().lower()
                terminal_code = (query.get("terminal_code", [""])[0] or "").strip()
                storage_override = getattr(self.server, "update_storage_dir", None)
                manifest = get_active_release(
                    db=db_obj,
                    brand_key=brand,
                    storage_dir=storage_override or get_update_storage_dir(),
                )
                if not manifest:
                    self._send_json(HTTPStatus.OK, {"success": True, "available": False, "release": None})
                    return
                dl_id = manifest.get("release_id") or manifest.get("version") or "latest"
                force_flag = False
                if terminal_code and db_obj is not None:
                    force_flag = get_terminal_force_flag(db_obj, terminal_code)
                out_manifest = dict(manifest)
                out_manifest["download_path"] = f"/api/updates/download/{dl_id}"
                out_manifest["force_update"] = bool(force_flag or manifest.get("is_mandatory"))
                self._send_json(HTTPStatus.OK, {"success": True, "available": True, "release": out_manifest})
                return

            if path.startswith("/api/updates/download/"):
                if not self._is_update_authorized():
                    self._send_error(HTTPStatus.UNAUTHORIZED, "Clé API mise à jour invalide.")
                    return
                from pathlib import Path as _Path
                from database.update_manager import get_release_by_id_or_version
                from updater.config import get_update_storage_dir
                ident = path.split("/api/updates/download/", 1)[1].strip("/")
                storage_base = _Path(getattr(self.server, "update_storage_dir", None) or get_update_storage_dir()).resolve()
                db_obj = getattr(self.data_manager, "db", None)
                manifest = get_release_by_id_or_version(db_obj, ident, storage_dir=storage_base)
                if not manifest or not manifest.get("zip_filename"):
                    self._send_error(HTTPStatus.NOT_FOUND, "Archive de mise à jour introuvable.")
                    return
                safe_name = _Path(str(manifest["zip_filename"])).name
                zip_path = (storage_base / safe_name).resolve()
                if not str(zip_path).startswith(str(storage_base)) or not zip_path.is_file():
                    self._send_error(HTTPStatus.NOT_FOUND, "Fichier ZIP de mise à jour manquant sur le serveur.")
                    return
                self._stream_file_with_range(str(zip_path), safe_name)
                return

            # Vérification de sécurité pour tous les autres points d'accès
            if not self._is_authorized():
                self._send_error(HTTPStatus.UNAUTHORIZED, "Clé API non autorisée (X-API-Key invalide).")
                return

            if not self.data_manager:
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Gestionnaire de données StockLam indisponible.")
                return

            # 2. Active Users List (pour la sélection sur mobile)
            if path == "/api/users/list":
                users = get_active_users_list(self.data_manager)
                self._send_json(HTTPStatus.OK, {"success": True, "users": users})
                return

            # 3. Barcode Lookup (Recherche et Détection de produit / lots)
            if path == "/api/barcode/lookup":
                barcode = (query.get("barcode", [""])[0] or "").strip()
                if not barcode:
                    self._send_error(HTTPStatus.BAD_REQUEST, "Le paramètre 'barcode' est obligatoire.")
                    return
                result = resolve_barcode(self.data_manager, barcode)
                self._send_json(HTTPStatus.OK, result)
                return

            # 4. FEFO Compliance Check (Contrôle de conformité FEFO/FIFO)
            if path == "/api/stock/fefo-check":
                batch_id_str = (query.get("batch_id", [""])[0] or "").strip()
                if not batch_id_str.isdigit():
                    self._send_error(HTTPStatus.BAD_REQUEST, "Le paramètre 'batch_id' numérique est obligatoire.")
                    return
                batch_id = int(batch_id_str)
                compliance = evaluate_fefo_compliance(self.data_manager, batch_id)
                rec_batch = compliance.get("recommended_batch")
                self._send_json(HTTPStatus.OK, {
                    "success": True,
                    "is_compliant": compliance.get("is_compliant", False),
                    "is_oldest": compliance.get("is_oldest", False),
                    "is_recommended": compliance.get("is_recommended", False),
                    "reason": compliance.get("reason", ""),
                    "recommended_batch_id": compliance.get("recommended_batch_id"),
                    "recommended_batch": {
                        "Batch_ID": rec_batch.get("Batch_ID"),
                        "Lot_Number": rec_batch.get("Lot_Number", "---"),
                        "Expiry_Date": str(rec_batch.get("Expiry_Date") or ""),
                        "Location_Name": rec_batch.get("Location_Name", "---"),
                        "Quantity_Current": float(rec_batch.get("Quantity_Current") or 0) if rec_batch else 0,
                    } if rec_batch else None,
                })
                return

            # 4b. Sessions de Commandes (Bureaux -> Commandes)
            if path == "/api/order-sessions":
                bridge = getattr(self.server, "order_session_bridge", None)
                if bridge is None:
                    self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Pont de sessions Commandes indisponible.")
                    return
                created_by = (query.get("created_by", [""])[0] or "").strip() or None
                res = bridge.list_sessions(created_by=created_by)
                http_status = HTTPStatus.OK if res.get("success") else HTTPStatus.SERVICE_UNAVAILABLE
                self._send_json(http_status, res)
                return

            if path == "/api/order-sessions/clients":
                search = (query.get("search", [""])[0] or "").strip()
                limit = int(query.get("limit", ["50"])[0] or 50)
                clients = list_order_clients(self.data_manager, search=search, limit=limit)
                self._send_json(HTTPStatus.OK, {"success": True, "clients": clients})
                return

            if path == "/api/order-sessions/catalog":
                search = (query.get("search", [""])[0] or "").strip()
                limit = int(query.get("limit", ["30"])[0] or 30)
                products = search_order_catalog(self.data_manager, search=search, limit=limit)
                self._send_json(HTTPStatus.OK, {"success": True, "products": products})
                return

            # 4c. Sortie Magasin (Bureaux -> Sortie Magasin / Dispatch mobile)
            if path == "/api/dispatch/queue":
                status_filter = (query.get("status", ["all"])[0] or "all").strip()
                search = (query.get("q", [""])[0] or "").strip()
                res = list_mobile_dispatch_queue(
                    self.data_manager,
                    status_filter=status_filter,
                    search=search,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/dispatch/resolve-barcode":
                code = (query.get("barcode", [""])[0] or "").strip()
                res = resolve_dispatch_barcode(self.data_manager, code)
                self._send_json(HTTPStatus.OK, res)
                return

            # 5. Storage Locations List
            if path == "/api/locations":
                locations = get_locations(self.data_manager)
                self._send_json(HTTPStatus.OK, {"success": True, "locations": locations})
                return

            # 6. Inventory Scopes (Locations, Families)
            if path == "/api/inventory-scopes":
                scopes = get_inventory_scopes(self.data_manager)
                self._send_json(HTTPStatus.OK, scopes)
                return

            # 7. Inventory Sessions List
            if path == "/api/inventory-sessions":
                status = query.get("status", [None])[0]
                year = query.get("year", [None])[0]
                limit = int(query.get("limit", ["50"])[0] or 50)
                sessions = get_sessions(self.data_manager, status=status, limit=limit, year=year)
                self._send_json(HTTPStatus.OK, {"success": True, "sessions": sessions})
                return

            # 8. Single Inventory Session & Actions
            session_id, action, sub_id = self._parse_session_route(path)
            if session_id:
                if action is None:
                    session = get_session_by_id(self.data_manager, session_id)
                    if session:
                        self._send_json(HTTPStatus.OK, {"success": True, "session": session})
                    else:
                        self._send_error(HTTPStatus.NOT_FOUND, f"Session #{session_id} introuvable.")
                    return

                if action == "summary":
                    summary = get_session_summary(self.data_manager, session_id)
                    self._send_json(HTTPStatus.OK, {"success": True, "summary": summary})
                    return

                if action == "lookup":
                    barcode = (query.get("barcode", [""])[0] or "").strip()
                    if not barcode:
                        self._send_error(HTTPStatus.BAD_REQUEST, "Le code-barres est obligatoire.")
                        return
                    line = get_session_line(self.data_manager, session_id, barcode)
                    self._send_json(HTTPStatus.OK, {"success": True, "line": line})
                    return

                if action == "lines":
                    line_status = query.get("status", [None])[0]
                    search = query.get("search", [None])[0]
                    lines = get_session_lines(self.data_manager, session_id, status=line_status, search=search)
                    self._send_json(HTTPStatus.OK, {"success": True, "lines": lines})
                    return

            self._send_error(HTTPStatus.NOT_FOUND, "Point d'accès API introuvable.")

        except Exception as exc:
            logging.exception("Erreur inattendue dans l'API StockLam (GET)")
            self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))

    # =========================================================================
    # POST Endpoints
    # =========================================================================
    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        # 0c. Admin-only Driver GPS Map Login / Logout
        if path == "/api/admin/map-login":
            import os
            import secrets
            from api.driver_portal import make_admin_session_token
            try:
                body = self._read_body()
            except Exception:
                body = {}
            u = str(body.get("username") or "").strip()
            p = str(body.get("password") or "")
            user_info = None
            if self.data_manager:
                try:
                    user_info = authenticate_user(self.data_manager, u, p)
                except Exception:
                    user_info = None
            role = str((user_info or {}).get("Role") or (user_info or {}).get("role") or "").lower()
            if not user_info or role not in ("admin", "superadmin", "administrator", "administrateur"):
                self._send_json(HTTPStatus.FORBIDDEN, {"success": False, "message": "هذا القسم مخصص للأدمن فقط — بيانات غير صحيحة"})
                return
            secret = getattr(self.server, "_admin_map_secret", None)
            if not secret:
                secret = os.getenv("STOCKLAM_SECRET_KEY") or secrets.token_hex(32)
                setattr(self.server, "_admin_map_secret", secret)
            tok = make_admin_session_token(u, secret)
            payload = json.dumps({"success": True, "username": u}, ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Set-Cookie", f"stocklam_admin_map={tok}; HttpOnly; SameSite=Lax; Path=/")
            self.end_headers()
            self.wfile.write(payload)
            return

        if path == "/api/admin/map-logout":
            payload = json.dumps({"success": True}).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Set-Cookie", "stocklam_admin_map=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")
            self.end_headers()
            self.wfile.write(payload)
            return

        # 0d. Admin-only Driver PIN management
        if path == "/api/admin/driver-pin":
            import os
            from http.cookies import SimpleCookie
            from api.driver_portal import set_driver_pin, verify_admin_session_token
            secret = getattr(self.server, "_admin_map_secret", None) or os.getenv("STOCKLAM_SECRET_KEY", "")
            ck = SimpleCookie()
            try:
                ck.load(self.headers.get("Cookie") or "")
            except Exception:
                pass
            tok = ck["stocklam_admin_map"].value if "stocklam_admin_map" in ck else ""
            if not secret or not verify_admin_session_token(tok, secret):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"success": False, "message": "مطلوب تسجيل دخول الأدمن"})
                return
            try:
                body = self._read_body()
            except Exception:
                body = {}
            db_obj = getattr(self.data_manager, "db", None)
            if not db_obj:
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "message": "Database unavailable"})
                return
            res = set_driver_pin(db_obj, body.get("name") or "", body.get("phone") or "", body.get("pin") or "")
            self._send_json(res.pop("status_code", 200), res)
            return

        # 0d. Security Gate Exit Scan (consume Bon de Sortie once, block duplicates)
        if path == "/api/gate/scan":
            from database.gate_exit_manager import verify_and_consume_gate_pass
            try:
                body = self._read_body()
            except Exception:
                body = {}
            db_obj = getattr(self.data_manager, "db", None)
            if not db_obj:
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"status": "ERROR", "message": "Database unavailable"})
                return
            result = verify_and_consume_gate_pass(
                db_obj,
                code=str(body.get("code") or ""),
                guard_name=str(body.get("guard_name") or ""),
            )
            self._send_json(HTTPStatus.OK, result)
            return

        # 0e. Official Driver Portal PIN Login / Logout
        if path == "/api/driver/login":
            import os
            import secrets
            from api.driver_portal import make_driver_session_token, verify_driver_pin
            try:
                body = self._read_body()
            except Exception:
                body = {}
            db_obj = getattr(self.data_manager, "db", None)
            if not db_obj:
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "message": "Database unavailable"})
                return
            drv = verify_driver_pin(db_obj, body.get("phone") or "", body.get("pin") or "")
            if not drv:
                self._send_json(HTTPStatus.FORBIDDEN, {"success": False, "message": "رقم الهاتف أو رمز PIN غير صحيح"})
                return
            secret = getattr(self.server, "_admin_map_secret", None)
            if not secret:
                secret = os.getenv("STOCKLAM_SECRET_KEY") or secrets.token_hex(32)
                setattr(self.server, "_admin_map_secret", secret)
            tok = make_driver_session_token(drv["phone"], drv["name"], secret)
            payload = json.dumps({"success": True, "driver": drv}, ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Set-Cookie", f"stocklam_driver_sess={tok}; HttpOnly; SameSite=Lax; Path=/; Max-Age=2592000")
            self.end_headers()
            self.wfile.write(payload)
            return

        if path == "/api/driver/logout":
            payload = json.dumps({"success": True}).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Set-Cookie", "stocklam_driver_sess=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")
            self.end_headers()
            self.wfile.write(payload)
            return

        # 0c. Mobile Approved Driver Warehouse Slip actions (accept / onway)
        if path.startswith("/api/driver/slips/"):
            import os
            from http.cookies import SimpleCookie
            from api.driver_portal import verify_driver_session_token
            from database.warehouse_slip_manager import driver_accept_slip, driver_mark_slip_on_way
            secret = getattr(self.server, "_admin_map_secret", None) or os.getenv("STOCKLAM_SECRET_KEY", "")
            ck = SimpleCookie()
            try:
                ck.load(self.headers.get("Cookie") or "")
            except Exception:
                pass
            tok = ck["stocklam_driver_sess"].value if "stocklam_driver_sess" in ck else ""
            drv_sess = verify_driver_session_token(tok, secret) if secret else None
            if not drv_sess:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"success": False, "message": "مطلوب تسجيل دخول الناقل برمز PIN"})
                return
            parts = [p for p in path.split("/") if p]
            if len(parts) == 5 and parts[3].isdigit():
                sid = int(parts[3])
                act = parts[4]
                db_obj = getattr(self.data_manager, "db", None)
                if not db_obj:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "message": "Database unavailable"})
                    return
                if act == "accept":
                    res = driver_accept_slip(sid, drv_sess["name"], drv_sess["phone"], db=db_obj)
                    self._send_json(res.pop("status_code", 200), res)
                    return
                if act == "onway":
                    res = driver_mark_slip_on_way(sid, drv_sess["phone"], db=db_obj)
                    self._send_json(res.pop("status_code", 200), res)
                    return
            self._send_json(HTTPStatus.NOT_FOUND, {"success": False, "message": "Invalid slip action"})
            return

        # 0b. Mobile Driver Dispatch Portal actions (claim / release / complete / location)
        if path.startswith("/api/driver/routes/"):
            import os
            from http.cookies import SimpleCookie
            from api.driver_portal import (
                claim_route_atomic,
                complete_route,
                release_route,
                update_driver_location,
                verify_driver_session_token,
            )
            secret = getattr(self.server, "_admin_map_secret", None) or os.getenv("STOCKLAM_SECRET_KEY", "")
            ck = SimpleCookie()
            try:
                ck.load(self.headers.get("Cookie") or "")
            except Exception:
                pass
            tok = ck["stocklam_driver_sess"].value if "stocklam_driver_sess" in ck else ""
            drv_sess = verify_driver_session_token(tok, secret) if secret else None
            if not drv_sess:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"success": False, "message": "مطلوب تسجيل دخول الناقل برمز PIN"})
                return
            parts = [p for p in path.split("/") if p]
            if len(parts) == 5 and parts[3].isdigit():
                rid = int(parts[3])
                act = parts[4]
                try:
                    body = self._read_body()
                except Exception:
                    body = {}
                db_obj = getattr(self.data_manager, "db", None)
                if not db_obj:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "message": "Database unavailable"})
                    return
                auth_name = drv_sess["name"]
                auth_phone = drv_sess["phone"]
                if act == "claim":
                    res = claim_route_atomic(db_obj, rid, auth_name, auth_phone)
                    self._send_json(res.pop("status_code", 200), res)
                    return
                if act == "release":
                    res = release_route(db_obj, rid, auth_phone, force=False)
                    self._send_json(res.pop("status_code", 200), res)
                    return
                if act == "complete":
                    res = complete_route(db_obj, rid, auth_phone)
                    self._send_json(res.pop("status_code", 200), res)
                    return
                if act == "location":
                    res = update_driver_location(
                        db_obj,
                        rid,
                        auth_phone,
                        body.get("lat"),
                        body.get("lng"),
                        body.get("accuracy_m"),
                    )
                    self._send_json(res.pop("status_code", 200), res)
                    return

        # 0. Public Customer Delivery Confirmation endpoint (HMAC token + phone last-4 gated)
        if path.startswith("/api/public/delivery/") and path.endswith("/confirm"):
            from api.customer_delivery_portal import handle_confirm_delivery, verify_order_token_with_version
            tok = path[len("/api/public/delivery/"):-len("/confirm")].strip("/")
            parsed_tok = verify_order_token_with_version(tok)
            if not parsed_tok:
                self._send_json(HTTPStatus.FORBIDDEN, {"success": False, "error": "Lien invalide / رابط غير صالح"})
                return
            if not self.data_manager:
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "error": "StockLam indisponible"})
                return
            try:
                body = self._read_body()
            except Exception:
                body = {}
            status_code, resp = handle_confirm_delivery(
                self.data_manager, parsed_tok[0], body or {}, token_version=parsed_tok[2]
            )
            self._send_json(status_code, resp)
            return

        # 0d. LAN Auto-Update client status report & admin push trigger (protected by UPDATE_API_TOKEN)
        if path == "/api/updates/report":
            if not self._is_update_authorized():
                self._send_error(HTTPStatus.UNAUTHORIZED, "Clé API mise à jour invalide.")
                return
            try:
                body = self._read_body()
                from database.update_manager import report_terminal_status
                db_obj = getattr(self.data_manager, "db", None)
                if db_obj is None:
                    self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Base de données indisponible.")
                    return
                ok = report_terminal_status(
                    db_obj,
                    terminal_code=str(body.get("terminal_code") or self.client_address[0]),
                    terminal_name=str(body.get("terminal_name") or ""),
                    brand_key=str(body.get("brand_key") or "stocklam"),
                    ip_address=str(body.get("ip_address") or self.client_address[0]),
                    current_version=str(body.get("current_version") or ""),
                    current_build=int(body.get("current_build") or 0),
                    update_status=str(body.get("update_status") or "UP_TO_DATE"),
                    progress_pct=int(body.get("progress_pct") or 0),
                    last_error=str(body.get("last_error") or ""),
                    clear_force_flag=bool(body.get("clear_force_flag")),
                )
                self._send_json(HTTPStatus.OK, {"success": bool(ok)})
            except Exception as exc:
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        if path == "/api/updates/trigger-push":
            if not self._is_update_authorized():
                self._send_error(HTTPStatus.UNAUTHORIZED, "Clé API mise à jour invalide.")
                return
            try:
                body = self._read_body()
                from database.update_manager import get_active_release, request_force_push_all
                from api.discovery import broadcast_update_notification
                from updater.config import get_env_config, get_update_storage_dir, get_update_target_ips
                db_obj = getattr(self.data_manager, "db", None)
                brand = str(body.get("brand_key") or "stocklam").lower()
                force = bool(body.get("force", True))
                storage_override = getattr(self.server, "update_storage_dir", None)
                manifest = get_active_release(db=db_obj, brand_key=brand, storage_dir=storage_override or get_update_storage_dir())
                if not manifest:
                    self._send_error(HTTPStatus.NOT_FOUND, "Aucune version active à diffuser.")
                    return
                flagged = request_force_push_all(db_obj, brand_key=brand) if (db_obj and force) else 0
                cfg = get_env_config()
                targets = get_update_target_ips(db=db_obj)
                broadcast_update_notification(
                    api_port=int(cfg.get("INVENTORY_MOBILE_API_PORT") or self.server.server_port),
                    version=str(manifest.get("version") or ""),
                    build_number=int(manifest.get("build_number") or 0),
                    force=force,
                    discovery_port=int(cfg.get("INVENTORY_MOBILE_DISCOVERY_PORT") or 8788),
                    target_ips=targets,
                )
                self._send_json(HTTPStatus.OK, {"success": True, "flagged_terminals": flagged, "notified_targets": targets, "release": manifest})
            except Exception as exc:
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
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

    # =========================================================================
    # PUT Endpoints
    # =========================================================================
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


class StockLamApiServer(ReusableThreadingHTTPServer):
    """Serveur HTTP Threadé StockLam avec support des callbacks et de l'identité système."""

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        data_manager: Any = None,
        remote_scan_callback: Optional[Callable[[str], bool]] = None,
        order_session_bridge: Optional[Any] = None,
        device_name: Optional[str] = None,
        device_id: Optional[str] = None,
        update_storage_dir: Optional[Any] = None,
    ):
        super().__init__(server_address, RequestHandlerClass)
        default_name, default_id = _device_identity()
        self.data_manager = data_manager
        self.remote_scan_callback = remote_scan_callback
        self.order_session_bridge = order_session_bridge
        self.device_name = device_name or default_name
        self.device_id = device_id or default_id
        self.update_storage_dir = update_storage_dir


def build_server(
    host: str,
    port: int,
    data_manager: Any = None,
    remote_scan_callback: Optional[Callable[[str], bool]] = None,
    order_session_bridge: Optional[Any] = None,
    device_name: Optional[str] = None,
    device_id: Optional[str] = None,
    update_storage_dir: Optional[Any] = None,
) -> StockLamApiServer:
    """Construit et configure une instance de serveur API StockLam."""
    return StockLamApiServer(
        (host, int(port)),
        StockLamApiHandler,
        data_manager=data_manager,
        remote_scan_callback=remote_scan_callback,
        order_session_bridge=order_session_bridge,
        device_name=device_name,
        device_id=device_id,
        update_storage_dir=update_storage_dir,
    )
