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
from typing import Any, Dict

from ..auth import is_request_authorized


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


class _ApiHandlerBase(BaseHTTPRequestHandler):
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
