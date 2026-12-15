# -*- coding: utf-8 -*-
"""Persistent configuration for StockLam's embedded MCP Control & Vision Server."""

import copy
import json
import os
import secrets
import sys
from typing import Any, Dict, Optional

DEFAULT_MCP_CONFIG: Dict[str, Any] = {
    "enabled": True,
    "host": "127.0.0.1",
    "port": 8790,
    "allow_control": True,
    "allow_screenshots": True,
    "screenshot_max_width": 1440,
    "auth_token": "",
}


def _get_base_dir() -> str:
    if hasattr(sys, "_MEIPASS"):
        return os.path.dirname(sys.executable)
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def get_mcp_config_path(custom_path: Optional[str] = None) -> str:
    if custom_path:
        return os.path.abspath(custom_path)
    return os.path.join(_get_base_dir(), "local_settings", "mcp_config.json")


def normalize_mcp_config(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_MCP_CONFIG)
    if isinstance(raw, dict):
        cfg.update(raw)

    cfg["enabled"] = bool(cfg.get("enabled", True))
    host = str(cfg.get("host") or "127.0.0.1").strip()
    cfg["host"] = host if host in ("127.0.0.1", "0.0.0.0", "localhost") else "127.0.0.1"

    try:
        port = int(cfg.get("port", 8790))
    except (TypeError, ValueError):
        port = 8790
    cfg["port"] = max(1024, min(65535, port))

    cfg["allow_control"] = bool(cfg.get("allow_control", True))
    cfg["allow_screenshots"] = bool(cfg.get("allow_screenshots", True))

    try:
        max_w = int(cfg.get("screenshot_max_width", 1440))
    except (TypeError, ValueError):
        max_w = 1440
    cfg["screenshot_max_width"] = max(480, min(3840, max_w))

    cfg["auth_token"] = str(cfg.get("auth_token") or "").strip()
    return cfg


def load_mcp_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    path = get_mcp_config_path(config_path)
    if not os.path.exists(path):
        return copy.deepcopy(DEFAULT_MCP_CONFIG)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return normalize_mcp_config(data if isinstance(data, dict) else {})
    except (OSError, ValueError, TypeError):
        return copy.deepcopy(DEFAULT_MCP_CONFIG)


def save_mcp_config(config: Dict[str, Any], config_path: Optional[str] = None) -> Dict[str, Any]:
    path = get_mcp_config_path(config_path)
    normalized = normalize_mcp_config(config)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.{os.getpid()}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(normalized, fh, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)
    return normalized


def generate_auth_token(length_bytes: int = 24) -> str:
    return secrets.token_urlsafe(length_bytes)
