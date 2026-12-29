# -*- coding: utf-8 -*-
"""Thread-safe PySide6/Qt Vision & Full-Control Bridge for StockLam MCP Server."""

from ._actions import _ActionsMixin
from ._common import (
    _HTML_TAG_RE,
    _INVOKE_EVENT_TYPE,
    _KEY_MAP,
    _MOD_MAP,
    _BridgeCoreMixin,
    _InvokeEvent,
    _MainThreadInvoker,
    _clean_text,
    logger,
)
from ._inspection import _InspectionMixin


class QtMcpBridge(_BridgeCoreMixin, _InspectionMixin, _ActionsMixin):
    """Thread-safe controller executing Qt inspection and actions on the GUI thread."""


__all__ = [
    "QtMcpBridge",
    "_InvokeEvent",
    "_MainThreadInvoker",
    "_clean_text",
]
