# Embedded MCP Control & Vision Server (`tools/mcp_control/`)

Provides HTTP/stdio Model Context Protocol (MCP) visibility and interactive control over StockLam's PySide6 desktop GUI.

## Files

- **`__init__.py`**: Package exports for MCP configuration helpers and `McpServerController` / `get_mcp_controller`.
- **`config.py`**: Persistent MCP server configuration load/save/normalize utilities.
- **`mcp_server.py`**: Embedded HTTP JSON-RPC MCP server exposing vision and control tools.
- **`qt_bridge/`**: Thread-safe PySide6 GUI inspection, screenshot capture, and interactive action bridge (split into focused submodules <= 1,000 lines).
- **`stdio_bridge.py`**: CLI stdio-to-HTTP relay allowing stdio MCP clients to connect to the running desktop app.
