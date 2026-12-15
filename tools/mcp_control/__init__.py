# -*- coding: utf-8 -*-
"""
StockLam Embedded MCP Control & Vision Server.

Provides full agent visibility (screenshots + semantic Qt widget tree + table inspection)
and full interactive control (navigation, clicks, typing, keyboard, and live modal dialog handling)
over StockLam's PySide6 desktop interface.
"""

from .config import DEFAULT_MCP_CONFIG, get_mcp_config_path, load_mcp_config, save_mcp_config
from .mcp_server import McpServerController, get_mcp_controller

__all__ = [
    "DEFAULT_MCP_CONFIG",
    "get_mcp_config_path",
    "load_mcp_config",
    "save_mcp_config",
    "McpServerController",
    "get_mcp_controller",
]
