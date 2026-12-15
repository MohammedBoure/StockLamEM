# -*- coding: utf-8 -*-
"""
Embedded MCP (Model Context Protocol) JSON-RPC 2.0 Streamable HTTP Server for StockLam.

Zero external dependencies (pure Python standard library ThreadingHTTPServer).
Supports:
- POST /mcp  (MCP JSON-RPC 2.0: initialize, ping, tools/list, tools/call, resources/list, resources/read)
- GET  /mcp  (server metadata & capabilities)
- GET  /health (lightweight JSON status check)
"""

import collections
import hmac
import json
import logging
import sys
import threading
import time
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Deque, Dict, List, Optional, Tuple

from .config import load_mcp_config, normalize_mcp_config, save_mcp_config
from .qt_bridge import QtMcpBridge

logger = logging.getLogger("StockLam.MCP.Server")

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {
    "name": "stocklam-desktop-mcp",
    "version": "1.0.0",
}

_CONTROL_TOOLS = {
    "navigate_page",
    "select_tab",
    "click_widget",
    "click_point",
    "set_value",
    "select_table_row",
    "press_key",
    "handle_dialog",
    "scroll_widget",
}

_VISION_TOOLS = {
    "get_app_state",
    "list_windows",
    "list_navigation",
    "inspect_ui",
    "capture_screenshot",
    "read_table",
    "wait",
}


def build_tool_definitions() -> List[Dict[str, Any]]:
    """Returns MCP JSON Schema tool definitions for full StockLam vision & control."""
    return [
        {
            "name": "get_app_state",
            "description": (
                "Get the current live state of StockLam: active window, whether a modal dialog/popup "
                "is open, current sidebar page, language/RTL mode, logged-in user, and all open windows."
            ),
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "list_windows",
            "description": "List all currently visible windows, dialogs, and popups with their titles, classes, modal flags, and geometry.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "list_navigation",
            "description": "List all sidebar navigation pages (with page_id and label) and all visible tab widgets/tabs in the active window.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "inspect_ui",
            "description": (
                "Inspect the live Qt widget tree of the active window, open modal dialog, or main window. "
                "Returns semantic widgets with ref_id (e.g. w1, w2), class, object_name, text, value, "
                "enabled/visible state, and bounding rect. Use ref_id or object_name in subsequent control calls."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "'active' (default, prefers active modal/popup), 'modal', 'main', or a window_ref/objectName.",
                        "default": "active",
                    },
                    "include_hidden": {"type": "boolean", "default": False},
                    "max_widgets": {"type": "integer", "default": 300},
                    "filter_text": {
                        "type": "string",
                        "description": "Optional case-insensitive text filter across text, title, object_name, placeholder, value.",
                        "default": "",
                    },
                    "filter_type": {
                        "type": "string",
                        "description": "Optional widget class filter (e.g. 'button', 'lineedit', 'spinbox', 'table', 'combo').",
                        "default": "",
                    },
                },
            },
        },
        {
            "name": "capture_screenshot",
            "description": (
                "Capture a live PNG screenshot of the active window, active modal dialog, main window, "
                "or a specific widget. Returned directly as an MCP image so you can visually inspect the UI."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": "'active' (default, captures open modal dialog if one is open), 'modal', 'main', or window_ref.",
                        "default": "active",
                    },
                    "widget_ref": {"type": "string", "description": "Optional ref_id from inspect_ui to capture a single widget."},
                    "object_name": {"type": "string", "description": "Optional Qt objectName to capture a single widget."},
                    "max_width": {"type": "integer", "description": "Optional max image width in pixels."},
                },
            },
        },
        {
            "name": "read_table",
            "description": "Read headers, rows, cell texts, and selected rows from a QTableWidget or QTableView.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "widget_ref": {"type": "string"},
                    "object_name": {"type": "string"},
                    "target": {"type": "string", "default": "active"},
                    "start_row": {"type": "integer", "default": 0},
                    "max_rows": {"type": "integer", "default": 80},
                },
            },
        },
        {
            "name": "navigate_page",
            "description": "Switch StockLam's main sidebar page by numeric page_id or label substring (Arabic or French).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "page_id": {"type": "integer", "description": "Numeric sidebar page ID from list_navigation."},
                    "name": {"type": "string", "description": "Page label substring if page_id is omitted."},
                    "wait_ms": {"type": "integer", "default": 250},
                },
            },
        },
        {
            "name": "select_tab",
            "description": "Switch a QTabWidget tab by zero-based tab_index or tab_text substring.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tab_index": {"type": "integer"},
                    "tab_text": {"type": "string"},
                    "widget_ref": {"type": "string"},
                    "object_name": {"type": "string"},
                    "target": {"type": "string", "default": "active"},
                    "wait_ms": {"type": "integer", "default": 180},
                },
            },
        },
        {
            "name": "click_widget",
            "description": (
                "Click any button, checkbox, radio button, clickable card, or widget by widget_ref, "
                "object_name, or visible text. Safe for buttons that open blocking modal dialogs (QDialog.exec): "
                "returns immediately with the new modal dialog state so you can inspect and control it."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "widget_ref": {"type": "string"},
                    "object_name": {"type": "string"},
                    "text": {"type": "string"},
                    "target": {"type": "string", "default": "active"},
                    "wait_ms": {"type": "integer", "default": 220},
                },
            },
        },
        {
            "name": "click_point",
            "description": "Click or double-click at (x, y) coordinates inside the target window or active modal dialog.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                    "button": {"type": "string", "enum": ["left", "right"], "default": "left"},
                    "double_click": {"type": "boolean", "default": False},
                    "target": {"type": "string", "default": "active"},
                    "wait_ms": {"type": "integer", "default": 220},
                },
                "required": ["x", "y"],
            },
        },
        {
            "name": "set_value",
            "description": (
                "Set the value of any input widget: QLineEdit, QTextEdit, QSpinBox, QDoubleSpinBox, "
                "QComboBox (by text or index), QCheckBox/QRadioButton (boolean), or QDateEdit (YYYY-MM-DD)."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "value": {"description": "String, number, or boolean value to set."},
                    "widget_ref": {"type": "string"},
                    "object_name": {"type": "string"},
                    "text": {"type": "string", "description": "Match input by placeholder/tooltip if ref/object_name omitted."},
                    "target": {"type": "string", "default": "active"},
                    "press_enter": {"type": "boolean", "default": False},
                    "wait_ms": {"type": "integer", "default": 120},
                },
                "required": ["value"],
            },
        },
        {
            "name": "select_table_row",
            "description": "Select a row (and optionally double-click to open its detail dialog) in a QTableWidget or QTableView.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "row": {"type": "integer"},
                    "col": {"type": "integer", "default": 0},
                    "double_click": {"type": "boolean", "default": False},
                    "widget_ref": {"type": "string"},
                    "object_name": {"type": "string"},
                    "target": {"type": "string", "default": "active"},
                    "wait_ms": {"type": "integer", "default": 220},
                },
                "required": ["row"],
            },
        },
        {
            "name": "press_key",
            "description": "Send a keyboard key press (Enter, Escape, Tab, F5, Up, Down, single chars, etc.) with optional modifiers (Ctrl, Shift, Alt).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "modifiers": {"type": "array", "items": {"type": "string"}, "default": []},
                    "widget_ref": {"type": "string"},
                    "object_name": {"type": "string"},
                    "target": {"type": "string", "default": "active"},
                    "wait_ms": {"type": "integer", "default": 180},
                },
                "required": ["key"],
            },
        },
        {
            "name": "handle_dialog",
            "description": "Accept, reject/cancel, or click a named button on the currently open modal QDialog or QMessageBox.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["accept", "reject", "click_button"],
                        "default": "accept",
                    },
                    "button_text": {"type": "string", "description": "Required when action='click_button'."},
                    "wait_ms": {"type": "integer", "default": 200},
                },
            },
        },
        {
            "name": "scroll_widget",
            "description": "Scroll a table or scroll area up, down, to top, or to bottom.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "direction": {"type": "string", "enum": ["down", "up", "top", "bottom"], "default": "down"},
                    "amount": {"type": "integer", "default": 3},
                    "widget_ref": {"type": "string"},
                    "object_name": {"type": "string"},
                    "target": {"type": "string", "default": "active"},
                },
            },
        },
        {
            "name": "wait",
            "description": "Wait for a specified number of milliseconds and return the updated active window/modal state.",
            "inputSchema": {
                "type": "object",
                "properties": {"ms": {"type": "integer", "default": 300}},
            },
        },
    ]


class _StockLamMcpHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: Tuple[str, int], handler_cls, controller: "McpServerController"):
        self.controller = controller
        super().__init__(server_address, handler_cls)

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = sys.exc_info()[1] if "sys" in globals() else None
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            logger.debug("MCP client %s disconnected cleanly (%s).", client_address, exc)
            return
        super().handle_error(request, client_address)


class _McpRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        logger.debug("MCP HTTP: " + format, *args)

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            self.close_connection = True

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Mcp-Session-Id")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _check_auth(self) -> bool:
        token = str(self.server.controller.config.get("auth_token") or "").strip()
        if not token:
            return True
        auth_hdr = str(self.headers.get("Authorization") or "").strip()
        expected = f"Bearer {token}"
        if hmac.compare_digest(auth_hdr, expected):
            return True
        self._send_json(
            HTTPStatus.UNAUTHORIZED,
            {"error": "Unauthorized: invalid or missing Bearer token."},
        )
        return False

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Mcp-Session-Id")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if path == "/health":
            self._send_json(HTTPStatus.OK, self.server.controller.get_health())
            return
        if not self._check_auth():
            return
        if path in ("/", "/mcp"):
            self._send_json(
                HTTPStatus.OK,
                {
                    "server": SERVER_INFO,
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "endpoint": "/mcp",
                    "tools_count": len(build_tool_definitions()),
                    "allow_control": bool(self.server.controller.config.get("allow_control", True)),
                    "allow_screenshots": bool(self.server.controller.config.get("allow_screenshots", True)),
                },
            )
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if path not in ("/", "/mcp"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})
            return
        if not self._check_auth():
            return

        try:
            content_len = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            content_len = 0
        raw_body = self.rfile.read(content_len) if content_len > 0 else b""
        try:
            req = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
            )
            return

        if isinstance(req, list):
            responses = []
            for item in req:
                resp = self.server.controller.handle_jsonrpc(item)
                if resp is not None:
                    responses.append(resp)
            if not responses:
                self.send_response(HTTPStatus.ACCEPTED)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._send_json(HTTPStatus.OK, responses)
            return

        resp = self.server.controller.handle_jsonrpc(req)
        if resp is None:
            # Notification (no id) -> 202 Accepted
            self.send_response(HTTPStatus.ACCEPTED)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send_json(HTTPStatus.OK, resp)


class McpServerController:
    """Lifecycle controller, JSON-RPC dispatcher, and activity logger for StockLam MCP."""

    def __init__(self, config_path: Optional[str] = None):
        self._config_path = config_path
        self.config: Dict[str, Any] = load_mcp_config(config_path)
        self.bridge = QtMcpBridge()
        self._httpd: Optional[_StockLamMcpHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._logs: Deque[Dict[str, Any]] = collections.deque(maxlen=150)
        self._request_count: int = 0
        self._started_at: Optional[str] = None
        self._last_error: str = ""

    def attach_window(self, window: Any, data_manager: Any = None) -> None:
        self.bridge.attach_window(window, data_manager=data_manager)

    def reload_config(self) -> Dict[str, Any]:
        self.config = load_mcp_config(self._config_path)
        return dict(self.config)

    def update_config(self, new_config: Dict[str, Any], apply_runtime: bool = True) -> Dict[str, Any]:
        old_host = self.config.get("host")
        old_port = self.config.get("port")
        self.config = save_mcp_config(new_config, self._config_path)
        if apply_runtime:
            if not self.config.get("enabled"):
                self.stop()
            elif not self.is_running() or old_host != self.config.get("host") or old_port != self.config.get("port"):
                self.restart()
        return dict(self.config)

    def is_running(self) -> bool:
        return self._httpd is not None and self._thread is not None and self._thread.is_alive()

    def start(self) -> Tuple[bool, str]:
        with self._lock:
            if self.is_running():
                return True, self.get_endpoint_url()
            host = str(self.config.get("host") or "127.0.0.1")
            port = int(self.config.get("port") or 8790)
            try:
                httpd = _StockLamMcpHTTPServer((host, port), _McpRequestHandler, self)
                actual_port = int(httpd.server_address[1])
                self.config["port"] = actual_port
                thread = threading.Thread(
                    target=httpd.serve_forever,
                    name="StockLamMCPServer",
                    daemon=True,
                )
                thread.start()
                self._httpd = httpd
                self._thread = thread
                self._started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self._last_error = ""
                url = self.get_endpoint_url()
                logger.info("StockLam MCP server started at %s", url)
                self._append_log("system", "server_start", "OK", url)
                return True, url
            except Exception as exc:
                self._httpd = None
                self._thread = None
                self._last_error = str(exc)
                logger.warning("Failed to start StockLam MCP server on %s:%s: %s", host, port, exc)
                self._append_log("system", "server_start", "ERROR", str(exc))
                return False, str(exc)

    def stop(self) -> None:
        with self._lock:
            httpd = self._httpd
            self._httpd = None
            self._thread = None
            if httpd is not None:
                try:
                    httpd.shutdown()
                    httpd.server_close()
                    logger.info("StockLam MCP server stopped.")
                    self._append_log("system", "server_stop", "OK", "Stopped")
                except Exception as exc:
                    logger.warning("Error stopping StockLam MCP server: %s", exc)

    def restart(self) -> Tuple[bool, str]:
        self.stop()
        return self.start()

    def get_endpoint_url(self) -> str:
        host = str(self.config.get("host") or "127.0.0.1")
        display_host = "127.0.0.1" if host == "0.0.0.0" else host
        port = int(self.config.get("port") or 8790)
        return f"http://{display_host}:{port}/mcp"

    def get_health(self) -> Dict[str, Any]:
        return {
            "status": "ok" if self.is_running() else "stopped",
            "running": self.is_running(),
            "host": self.config.get("host"),
            "port": self.config.get("port"),
            "endpoint": self.get_endpoint_url(),
            "allow_control": bool(self.config.get("allow_control", True)),
            "allow_screenshots": bool(self.config.get("allow_screenshots", True)),
            "auth_enabled": bool(self.config.get("auth_token")),
            "tools_count": len(build_tool_definitions()),
            "request_count": self._request_count,
            "started_at": self._started_at,
            "last_error": self._last_error,
        }

    def get_recent_logs(self) -> List[Dict[str, Any]]:
        return list(self._logs)

    def clear_logs(self) -> None:
        self._logs.clear()

    def _append_log(self, kind: str, action: str, status: str, detail: str = "") -> None:
        self._logs.appendleft(
            {
                "time": datetime.now().strftime("%H:%M:%S"),
                "kind": kind,
                "action": action,
                "status": status,
                "detail": str(detail or "")[:180],
            }
        )

    # ------------------------------------------------------------------
    # JSON-RPC 2.0 MCP Dispatch
    # ------------------------------------------------------------------

    def handle_jsonrpc(self, req: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(req, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request"},
            }

        req_id = req.get("id")
        method = str(req.get("method") or "")
        params = req.get("params") or {}
        is_notification = "id" not in req

        self._request_count += 1

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": SERVER_INFO,
                }
                self._append_log("rpc", "initialize", "OK", str(params.get("clientInfo", {}).get("name", "")))
            elif method in ("notifications/initialized", "initialized"):
                return None
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": build_tool_definitions()}
            elif method == "resources/list":
                result = {
                    "resources": [
                        {
                            "uri": "stocklam://app/state",
                            "name": "StockLam Live App State",
                            "mimeType": "application/json",
                            "description": "Current active window, open dialogs, page, language, and open windows.",
                        },
                        {
                            "uri": "stocklam://app/navigation",
                            "name": "StockLam Navigation Map",
                            "mimeType": "application/json",
                            "description": "All sidebar pages and currently visible tab widgets.",
                        },
                    ]
                }
            elif method == "resources/read":
                uri = str(params.get("uri") or "")
                if uri == "stocklam://app/state":
                    data = self.bridge.get_app_state()
                elif uri == "stocklam://app/navigation":
                    data = self.bridge.list_navigation()
                else:
                    raise ValueError(f"Unknown resource URI: {uri}")
                result = {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "application/json",
                            "text": json.dumps(data, ensure_ascii=False, indent=2),
                        }
                    ]
                }
            elif method == "tools/call":
                tool_name = str(params.get("name") or "")
                arguments = params.get("arguments") or {}
                result = self._call_tool(tool_name, arguments)
            else:
                if is_notification:
                    return None
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }

            if is_notification:
                return None
            return {"jsonrpc": "2.0", "id": req_id, "result": result}

        except Exception as exc:
            logger.debug("MCP RPC error on %s: %s", method, exc)
            self._append_log("rpc", method, "ERROR", str(exc))
            if is_notification:
                return None
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    def _call_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        if name in _CONTROL_TOOLS and not self.config.get("allow_control", True):
            self._append_log("tool", name, "DENIED", "Control disabled (Read-Only mode)")
            return {
                "isError": True,
                "content": [
                    {
                        "type": "text",
                        "text": "Control action blocked: MCP server is in Read-Only mode. Enable 'Allow Full Control' in Settings -> MCP.",
                    }
                ],
            }

        if name == "capture_screenshot" and not self.config.get("allow_screenshots", True):
            self._append_log("tool", name, "DENIED", "Screenshots disabled")
            return {
                "isError": True,
                "content": [
                    {
                        "type": "text",
                        "text": "Screenshot capture is disabled in Settings -> MCP.",
                    }
                ],
            }

        t0 = time.monotonic()
        try:
            if name == "get_app_state":
                data = self.bridge.get_app_state()
            elif name == "list_windows":
                data = {"windows": self.bridge.list_windows()}
            elif name == "list_navigation":
                data = self.bridge.list_navigation()
            elif name == "inspect_ui":
                data = self.bridge.inspect_ui(
                    target=args.get("target", "active"),
                    include_hidden=bool(args.get("include_hidden", False)),
                    max_widgets=int(args.get("max_widgets", 300)),
                    filter_text=str(args.get("filter_text", "")),
                    filter_type=str(args.get("filter_type", "")),
                )
            elif name == "capture_screenshot":
                max_w = args.get("max_width") or self.config.get("screenshot_max_width", 1440)
                shot = self.bridge.capture_screenshot(
                    target=args.get("target", "active"),
                    widget_ref=args.get("widget_ref"),
                    object_name=args.get("object_name"),
                    max_width=int(max_w),
                )
                elapsed_ms = int((time.monotonic() - t0) * 1000)
                self._append_log("tool", name, "OK", f"{shot['width']}x{shot['height']} ({elapsed_ms}ms)")
                meta = {k: v for k, v in shot.items() if k != "base64_png"}
                return {
                    "isError": False,
                    "content": [
                        {
                            "type": "image",
                            "data": shot["base64_png"],
                            "mimeType": "image/png",
                        },
                        {
                            "type": "text",
                            "text": json.dumps(meta, ensure_ascii=False),
                        },
                    ],
                }
            elif name == "read_table":
                data = self.bridge.read_table(
                    widget_ref=args.get("widget_ref"),
                    object_name=args.get("object_name"),
                    target=args.get("target", "active"),
                    start_row=int(args.get("start_row", 0)),
                    max_rows=int(args.get("max_rows", 80)),
                )
            elif name == "navigate_page":
                data = self.bridge.navigate_page(
                    page_id=args.get("page_id"),
                    name=args.get("name"),
                    wait_ms=int(args.get("wait_ms", 250)),
                )
            elif name == "select_tab":
                data = self.bridge.select_tab(
                    tab_index=args.get("tab_index"),
                    tab_text=args.get("tab_text"),
                    widget_ref=args.get("widget_ref"),
                    object_name=args.get("object_name"),
                    target=args.get("target", "active"),
                    wait_ms=int(args.get("wait_ms", 180)),
                )
            elif name == "click_widget":
                data = self.bridge.click_widget(
                    widget_ref=args.get("widget_ref"),
                    object_name=args.get("object_name"),
                    text=args.get("text"),
                    target=args.get("target", "active"),
                    wait_ms=int(args.get("wait_ms", 220)),
                )
            elif name == "click_point":
                data = self.bridge.click_point(
                    x=int(args["x"]),
                    y=int(args["y"]),
                    button=str(args.get("button", "left")),
                    double_click=bool(args.get("double_click", False)),
                    target=args.get("target", "active"),
                    wait_ms=int(args.get("wait_ms", 220)),
                )
            elif name == "set_value":
                data = self.bridge.set_value(
                    value=args.get("value"),
                    widget_ref=args.get("widget_ref"),
                    object_name=args.get("object_name"),
                    text=args.get("text"),
                    target=args.get("target", "active"),
                    press_enter=bool(args.get("press_enter", False)),
                    wait_ms=int(args.get("wait_ms", 120)),
                )
            elif name == "select_table_row":
                data = self.bridge.select_table_row(
                    row=int(args["row"]),
                    col=int(args.get("col", 0)),
                    double_click=bool(args.get("double_click", False)),
                    widget_ref=args.get("widget_ref"),
                    object_name=args.get("object_name"),
                    target=args.get("target", "active"),
                    wait_ms=int(args.get("wait_ms", 220)),
                )
            elif name == "press_key":
                data = self.bridge.press_key(
                    key=str(args["key"]),
                    modifiers=args.get("modifiers"),
                    widget_ref=args.get("widget_ref"),
                    object_name=args.get("object_name"),
                    target=args.get("target", "active"),
                    wait_ms=int(args.get("wait_ms", 180)),
                )
            elif name == "handle_dialog":
                data = self.bridge.handle_dialog(
                    action=str(args.get("action", "accept")),
                    button_text=args.get("button_text"),
                    wait_ms=int(args.get("wait_ms", 200)),
                )
            elif name == "scroll_widget":
                data = self.bridge.scroll_widget(
                    direction=str(args.get("direction", "down")),
                    amount=int(args.get("amount", 3)),
                    widget_ref=args.get("widget_ref"),
                    object_name=args.get("object_name"),
                    target=args.get("target", "active"),
                )
            elif name == "wait":
                data = self.bridge.wait(ms=int(args.get("ms", 300)))
            else:
                raise ValueError(f"Unknown MCP tool: {name}")

            elapsed_ms = int((time.monotonic() - t0) * 1000)
            self._append_log("tool", name, "OK", f"{elapsed_ms}ms")
            return {
                "isError": False,
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(data, ensure_ascii=False),
                    }
                ],
            }
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            self._append_log("tool", name, "ERROR", f"{exc} ({elapsed_ms}ms)")
            return {
                "isError": True,
                "content": [{"type": "text", "text": f"Error executing '{name}': {exc}"}],
            }


_GLOBAL_MCP_CONTROLLER: Optional[McpServerController] = None


def get_mcp_controller() -> McpServerController:
    global _GLOBAL_MCP_CONTROLLER
    if _GLOBAL_MCP_CONTROLLER is None:
        _GLOBAL_MCP_CONTROLLER = McpServerController()
    return _GLOBAL_MCP_CONTROLLER
