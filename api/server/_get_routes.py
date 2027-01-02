# api/server.py
"""HTTP API Server and Request Handler for StockLam Mobile & Barcode Clients."""

from __future__ import annotations

import logging
from http import HTTPStatus
from urllib.parse import parse_qs, urlparse

from ..auth import get_active_users_list
from ..services.barcode_service import resolve_barcode
from ..services.dispatch_service import (
    list_mobile_dispatch_queue,
    resolve_dispatch_barcode,
)
from ..services.fefo_service import evaluate_fefo_compliance
from ..services.inventory_count_service import (
    get_inventory_scopes,
    get_session_by_id,
    get_session_line,
    get_session_lines,
    get_session_summary,
    get_sessions,
)
from ..services.location_service import get_locations
from ..services.order_session_service import list_clients as list_order_clients, search_catalog as search_order_catalog


class GetRoutesMixin:
    """HTTP GET route handlers for StockLam API and embedded web portals."""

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

            # 0a-2. External Warehouse Pickup Verification Portal (`/pickup` — Boucharka / Jijel)
            if path == "/pickup":
                from api.external_pickup_portal import EXTERNAL_PICKUP_PORTAL_HTML
                raw = EXTERNAL_PICKUP_PORTAL_HTML.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/api/pickup/recent":
                from database.external_pickup_manager import list_recent_pickups
                db_obj = getattr(self.data_manager, "db", None)
                pickups = list_recent_pickups(db_obj, limit=20) if db_obj else []
                self._send_json(HTTPStatus.OK, {"success": True, "pickups": pickups})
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

            if path.startswith("/api/driver/barcode/") and path.endswith(".svg"):
                import io
                import re
                from urllib.parse import unquote
                raw_code = unquote(path[len("/api/driver/barcode/"):-4]).strip().upper()
                if not re.fullmatch(r"[A-Z0-9\-_]{3,40}", raw_code):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"success": False, "message": "Invalid barcode"})
                    return
                try:
                    import barcode
                    from barcode.writer import SVGWriter
                    c128 = barcode.get("code128", raw_code, writer=SVGWriter())
                    buf = io.BytesIO()
                    c128.write(
                        buf,
                        options={
                            "write_text": True,
                            "module_height": 11.0,
                            "module_width": 0.32,
                            "font_size": 9,
                            "text_distance": 3.0,
                            "quiet_zone": 2.5,
                        },
                    )
                    svg_bytes = buf.getvalue()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
                    self.send_header("Cache-Control", "public, max-age=3600")
                    self.send_header("Content-Length", str(len(svg_bytes)))
                    self.end_headers()
                    self.wfile.write(svg_bytes)
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"success": False, "message": str(exc)})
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

            # 0b. Admin-only Mobile/Tablet Manager Web Portal / PWA (`/manager`)
            if path in ("/manager", "/manager/"):
                from api.manager_portal import render_manager_html
                raw = render_manager_html().encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/manager/manifest.json":
                from api.manager_portal import render_manifest_json
                raw = render_manifest_json().encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/manifest+json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if path.startswith("/api/manager/"):
                from http.cookies import SimpleCookie
                from api.manager_portal import (
                    COOKIE_NAME,
                    fetch_bons,
                    fetch_cheques,
                    fetch_clients,
                    fetch_inventory,
                    fetch_overview,
                    verify_manager_session_token,
                )
                ck = SimpleCookie()
                try:
                    ck.load(self.headers.get("Cookie", ""))
                except Exception:
                    pass
                tok = ck[COOKIE_NAME].value if COOKIE_NAME in ck else ""
                if not verify_manager_session_token(tok):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"success": False, "error": "مطلوب تسجيل دخول المدير"})
                    return
                if not self.data_manager or not getattr(self.data_manager, "db", None):
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"success": False, "error": "Database unavailable"})
                    return
                db_obj = self.data_manager.db
                if path == "/api/manager/overview":
                    self._send_json(HTTPStatus.OK, fetch_overview(db_obj))
                    return
                if path == "/api/manager/inventory":
                    q_txt = (query.get("q") or [""])[0]
                    mode = (query.get("mode") or (query.get("low") or ["all"]))[0]
                    self._send_json(HTTPStatus.OK, {"success": True, "items": fetch_inventory(db_obj, q_txt, mode)})
                    return
                if path == "/api/manager/bons":
                    q_txt = (query.get("q") or [""])[0]
                    self._send_json(HTTPStatus.OK, {"success": True, "items": fetch_bons(db_obj, q_txt)})
                    return
                if path.startswith("/api/manager/bons/") and path.endswith("/pdf"):
                    import os as _os, tempfile as _tf
                    from ui.widgets.appliance_desks.bon_pdf_export._order_bon_pdf import export_order_bon_to_pdf
                    try:
                        oid = int(path.strip("/").split("/")[3])
                        ord_data = self.data_manager.bonds.get_order_by_id(oid) if hasattr(self.data_manager, "bonds") else None
                        if not ord_data:
                            self._send_json(HTTPStatus.NOT_FOUND, {"success": False, "error": "البون غير موجود"})
                            return
                        if str(ord_data.get("Status") or "").strip().upper() == "CONFIRMED_PENDING_PAYMENT":
                            self._send_json(
                                HTTPStatus.FORBIDDEN,
                                {"success": False, "error": "لا يمكن طباعة البون قبل تأكيده في الصندوق (Caisse) — ما زال Bon de Commande."},
                            )
                            return
                        fd, tmp_pdf = _tf.mkstemp(suffix=".pdf")
                        _os.close(fd)
                        try:
                            out_p = export_order_bon_to_pdf(
                                self.data_manager,
                                ord_data,
                                output_path=tmp_pdf,
                                open_after=False,
                            )
                            if not out_p or not _os.path.exists(out_p):
                                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"success": False, "error": "تعذّر إنشاء PDF"})
                                return
                            pdf_bytes = open(out_p, "rb").read()
                        finally:
                            try:
                                if _os.path.exists(tmp_pdf):
                                    _os.remove(tmp_pdf)
                            except Exception:
                                pass
                        fname = f"{str(ord_data.get('Order_Number') or oid).replace('/', '-')}.pdf"
                        self.send_response(HTTPStatus.OK)
                        self.send_header("Content-Type", "application/pdf")
                        self.send_header("Content-Disposition", f'inline; filename="{fname}"')
                        self.send_header("Content-Length", str(len(pdf_bytes)))
                        self.end_headers()
                        self.wfile.write(pdf_bytes)
                    except Exception as err:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"success": False, "error": str(err)})
                    return
                if path.startswith("/api/manager/bons/"):
                    from api.manager_portal import fetch_bon_detail
                    try:
                        oid = int(path.strip("/").split("/")[-1])
                        d_bon = fetch_bon_detail(db_obj, oid)
                        if not d_bon:
                            self._send_json(HTTPStatus.NOT_FOUND, {"success": False, "error": "البون غير موجود"})
                        else:
                            self._send_json(HTTPStatus.OK, {"success": True, "bon": d_bon})
                    except Exception as err:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"success": False, "error": str(err)})
                    return
                if path == "/api/manager/rh":
                    from api.manager_portal import fetch_rh_and_routes
                    self._send_json(HTTPStatus.OK, fetch_rh_and_routes(db_obj))
                    return
                if path == "/api/manager/locations":
                    from api.manager_portal import fetch_jijel_locations
                    self._send_json(HTTPStatus.OK, fetch_jijel_locations())
                    return
                if path == "/api/manager/clients":
                    q_txt = (query.get("q") or [""])[0]
                    self._send_json(HTTPStatus.OK, {"success": True, "items": fetch_clients(db_obj, q_txt)})
                    return
                if path == "/api/manager/cheques":
                    st = (query.get("status") or ["ALL"])[0]
                    self._send_json(HTTPStatus.OK, fetch_cheques(db_obj, st))
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"success": False, "error": "Endpoint not found"})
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
                if not zip_path.is_relative_to(storage_base) or not zip_path.is_file():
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
