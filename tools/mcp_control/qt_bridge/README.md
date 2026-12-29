# Qt MCP Bridge (`tools/mcp_control/qt_bridge/`)

Thread-safe PySide6/Qt GUI inspection, screenshot capture, and interactive action bridge for the StockLam MCP server.

## Files

- **`__init__.py`**: Composes `QtMcpBridge` from internal mixins and preserves the public module API.
- **`_common.py`**: Shared constants, key/modifier maps, `_MainThreadInvoker`, and core window/widget resolution (`_BridgeCoreMixin`).
- **`_inspection.py`**: Widget tree inspection, context summaries, screenshot capture, and table reading (`_InspectionMixin`).
- **`_actions.py`**: Navigation, tab/row selection, clicks, value edits, keyboard events, dialog handling, and scrolling (`_ActionsMixin`).
