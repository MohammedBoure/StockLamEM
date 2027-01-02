# api/server.py
"""HTTP API Server and Request Handler for StockLam Mobile & Barcode Clients."""

from __future__ import annotations

import json
from http import HTTPStatus

from ..auth import authenticate_user


class PostPortalsMixin:
    """Pre-API-key POST handlers (admin/driver/gate/public-delivery/LAN updater)."""

    def _handle_post_portals(self, path: str) -> bool:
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
                return True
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
            return True

        if path == "/api/admin/map-logout":
            payload = json.dumps({"success": True}).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Set-Cookie", "stocklam_admin_map=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")
            self.end_headers()
            self.wfile.write(payload)
            return True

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
                return True
            try:
                body = self._read_body()
            except Exception:
                body = {}
            db_obj = getattr(self.data_manager, "db", None)
            if not db_obj:
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "message": "Database unavailable"})
                return True
            res = set_driver_pin(db_obj, body.get("name") or "", body.get("phone") or "", body.get("pin") or "")
            self._send_json(res.pop("status_code", 200), res)
            return True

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
                return True
            result = verify_and_consume_gate_pass(
                db_obj,
                code=str(body.get("code") or ""),
                guard_name=str(body.get("guard_name") or ""),
            )
            self._send_json(HTTPStatus.OK, result)
            return True

        # 0d-2. External Warehouse Pickup Verification & One-Time Confirm (`/pickup`)
        if path == "/api/pickup/verify":
            from database.external_pickup_manager import verify_pickup_token
            try:
                body = self._read_body()
            except Exception:
                body = {}
            db_obj = getattr(self.data_manager, "db", None)
            if not db_obj:
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"status": "ERROR", "message": "Database unavailable"})
                return True
            self._send_json(HTTPStatus.OK, verify_pickup_token(db_obj, str(body.get("code") or "")))
            return True

        if path == "/api/pickup/confirm":
            from database.external_pickup_manager import confirm_pickup_token
            try:
                body = self._read_body()
            except Exception:
                body = {}
            db_obj = getattr(self.data_manager, "db", None)
            if not db_obj:
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"status": "ERROR", "message": "Database unavailable"})
                return True
            self._send_json(
                HTTPStatus.OK,
                confirm_pickup_token(
                    db_obj,
                    raw_code=str(body.get("code") or ""),
                    confirmed_by=str(body.get("confirmed_by") or ""),
                    serial_notes=str(body.get("serial_notes") or ""),
                ),
            )
            return True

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
                return True
            drv = verify_driver_pin(db_obj, body.get("phone") or "", body.get("pin") or "")
            if not drv:
                self._send_json(HTTPStatus.FORBIDDEN, {"success": False, "message": "رقم الهاتف أو رمز PIN غير صحيح"})
                return True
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
            return True

        if path == "/api/driver/logout":
            payload = json.dumps({"success": True}).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Set-Cookie", "stocklam_driver_sess=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")
            self.end_headers()
            self.wfile.write(payload)
            return True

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
                return True
            parts = [p for p in path.split("/") if p]
            if len(parts) == 5 and parts[3].isdigit():
                sid = int(parts[3])
                act = parts[4]
                db_obj = getattr(self.data_manager, "db", None)
                if not db_obj:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "message": "Database unavailable"})
                    return True
                if act == "accept":
                    res = driver_accept_slip(sid, drv_sess["name"], drv_sess["phone"], db=db_obj)
                    self._send_json(res.pop("status_code", 200), res)
                    return True
                if act == "onway":
                    res = driver_mark_slip_on_way(sid, drv_sess["phone"], db=db_obj)
                    self._send_json(res.pop("status_code", 200), res)
                    return True
            self._send_json(HTTPStatus.NOT_FOUND, {"success": False, "message": "Invalid slip action"})
            return True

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
                return True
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
                    return True
                auth_name = drv_sess["name"]
                auth_phone = drv_sess["phone"]
                if act == "claim":
                    res = claim_route_atomic(
                        db_obj,
                        rid,
                        auth_name,
                        auth_phone,
                        driver_lat=body.get("lat") if isinstance(body, dict) else None,
                        driver_lng=body.get("lng") if isinstance(body, dict) else None,
                    )
                    self._send_json(res.pop("status_code", 200), res)
                    return True
                if act == "release":
                    res = release_route(db_obj, rid, auth_phone, force=False)
                    self._send_json(res.pop("status_code", 200), res)
                    return True
                if act == "complete":
                    res = complete_route(db_obj, rid, auth_phone)
                    self._send_json(res.pop("status_code", 200), res)
                    return True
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
                    return True

        # 0b. Admin-only Mobile/Tablet Manager Portal POST endpoints
        if path.startswith("/api/manager/"):
            from http.cookies import SimpleCookie
            from api.manager_portal import (
                COOKIE_NAME,
                authenticate_manager,
                verify_manager_session_token,
            )
            if path == "/api/manager/login":
                try:
                    body = self._read_body()
                except Exception:
                    body = {}
                code, resp, tok = authenticate_manager(
                    self.data_manager,
                    (body or {}).get("username", ""),
                    (body or {}).get("password", ""),
                )
                raw = json.dumps(resp, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                if tok:
                    self.send_header("Set-Cookie", f"{COOKIE_NAME}={tok}; HttpOnly; SameSite=Lax; Path=/; Max-Age=43200")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return True
            if path == "/api/manager/logout":
                raw = json.dumps({"success": True}).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Set-Cookie", f"{COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return True
            ck = SimpleCookie()
            try:
                ck.load(self.headers.get("Cookie", ""))
            except Exception:
                pass
            tok = ck[COOKIE_NAME].value if COOKIE_NAME in ck else ""
            sess = verify_manager_session_token(tok)
            if not sess:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"success": False, "error": "مطلوب تسجيل دخول المدير"})
                return True
            if path == "/api/manager/clients/create":
                from api.manager_portal import create_client_quick
                try:
                    body = self._read_body()
                except Exception:
                    body = {}
                code, resp = create_client_quick(self.data_manager.db, body or {})
                self._send_json(code, resp)
                return True
            if path == "/api/manager/bons/create":
                from api.manager_portal import create_remote_pl_bon
                try:
                    body = self._read_body()
                except Exception:
                    body = {}
                code, resp = create_remote_pl_bon(self.data_manager, sess["user_id"], body or {})
                self._send_json(code, resp)
                return True
            if path.startswith("/api/manager/inventory/") and path.endswith("/price"):
                from api.manager_portal import update_product_selling_price
                try:
                    body = self._read_body()
                    pid = int(path.strip("/").split("/")[3])
                    code, resp = update_product_selling_price(self.data_manager.db, pid, (body or {}).get("price_ttc", 0))
                    self._send_json(code, resp)
                except Exception as err:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"success": False, "error": str(err)})
                return True
            if path.startswith("/api/manager/cheques/") and (path.endswith("/encash") or path.endswith("/reject")):
                from database.cheque_manager import ChequeManager
                try:
                    body = self._read_body()
                except Exception:
                    body = {}
                mgr = ChequeManager(getattr(self.data_manager, "db", None), getattr(self.data_manager, "bonds", None))
                parts = path.strip("/").split("/")
                cid = int(parts[3])
                act = parts[4]
                try:
                    if act == "encash":
                        res = mgr.encash_cheque(cid, target=(body or {}).get("target", "CASH"), cashier_user_id=sess["user_id"])
                    else:
                        res = mgr.reject_cheque(cid, reason=(body or {}).get("reason", ""), user_id=sess["user_id"])
                    self._send_json(HTTPStatus.OK, res)
                except Exception as err:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"success": False, "error": str(err)})
                return True
            self._send_json(HTTPStatus.NOT_FOUND, {"success": False, "error": "Endpoint not found"})
            return True

        # 0. Public Customer Delivery Confirmation endpoint (HMAC token + phone last-4 gated)
        if path.startswith("/api/public/delivery/") and path.endswith("/confirm"):
            from api.customer_delivery_portal import handle_confirm_delivery, verify_order_token_with_version
            tok = path[len("/api/public/delivery/"):-len("/confirm")].strip("/")
            parsed_tok = verify_order_token_with_version(tok)
            if not parsed_tok:
                self._send_json(HTTPStatus.FORBIDDEN, {"success": False, "error": "Lien invalide / رابط غير صالح"})
                return True
            if not self.data_manager:
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "error": "StockLam indisponible"})
                return True
            try:
                body = self._read_body()
            except Exception:
                body = {}
            status_code, resp = handle_confirm_delivery(
                self.data_manager, parsed_tok[0], body or {}, token_version=parsed_tok[2]
            )
            self._send_json(status_code, resp)
            return True

        # 0d. LAN Auto-Update client status report & admin push trigger (protected by UPDATE_API_TOKEN)
        if path == "/api/updates/report":
            if not self._is_update_authorized():
                self._send_error(HTTPStatus.UNAUTHORIZED, "Clé API mise à jour invalide.")
                return True
            try:
                body = self._read_body()
                from database.update_manager import report_terminal_status
                db_obj = getattr(self.data_manager, "db", None)
                if db_obj is None:
                    self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Base de données indisponible.")
                    return True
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
            return True

        if path == "/api/updates/trigger-push":
            if not self._is_update_authorized():
                self._send_error(HTTPStatus.UNAUTHORIZED, "Clé API mise à jour invalide.")
                return True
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
                    return True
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
            return True
        return False
