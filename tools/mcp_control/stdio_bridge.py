# -*- coding: utf-8 -*-
"""
Stdio-to-HTTP MCP Bridge for StockLam Desktop MCP Server.

Allows any stdio-based MCP client (Antigravity, Claude Desktop, Cursor, Windsurf, VS Code)
to connect directly to the running StockLam desktop application.

Usage:
    python tools/mcp_control/stdio_bridge.py
    python tools/mcp_control/stdio_bridge.py --url http://127.0.0.1:8790/mcp --token <optional>
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

# Ensure project root is importable
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from tools.mcp_control.config import load_mcp_config  # noqa: E402


def _forward_request(url: str, payload: Dict[str, Any], token: str = "", timeout: float = 30.0) -> Optional[Dict[str, Any]]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 202:
                return None
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as err:
        err_body = ""
        try:
            err_body = err.read().decode("utf-8")
        except Exception:
            pass
        if "id" not in payload:
            return None
        return {
            "jsonrpc": "2.0",
            "id": payload.get("id"),
            "error": {"code": -32000, "message": f"HTTP {err.code}: {err_body or err.reason}"},
        }
    except Exception as exc:
        if "id" not in payload:
            return None
        return {
            "jsonrpc": "2.0",
            "id": payload.get("id"),
            "error": {
                "code": -32001,
                "message": f"Cannot reach StockLam MCP server at {url}: {exc}. Make sure StockLam is running and MCP is enabled in Settings.",
            },
        }


def main() -> None:
    cfg = load_mcp_config()
    default_host = "127.0.0.1" if cfg.get("host") == "0.0.0.0" else cfg.get("host", "127.0.0.1")
    default_url = os.getenv("STOCKLAM_MCP_URL") or f"http://{default_host}:{cfg.get('port', 8790)}/mcp"
    default_token = os.getenv("STOCKLAM_MCP_TOKEN") or str(cfg.get("auth_token") or "")

    parser = argparse.ArgumentParser(description="StockLam Desktop MCP stdio bridge")
    parser.add_argument("--url", default=default_url, help="StockLam MCP HTTP endpoint URL")
    parser.add_argument("--token", default=default_token, help="Optional Bearer auth token")
    args = parser.parse_args()

    for line in sys.stdin:
        text = line.strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
        except Exception as exc:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Invalid JSON: {exc}"}}
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue

        resp = _forward_request(args.url, payload, token=args.token)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
