# -*- coding: utf-8 -*-
"""HTTP API Server and Request Handler package for StockLam Mobile & Barcode Clients."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler
from typing import Any, Callable, Optional

from ._common import (
    ReusableThreadingHTTPServer,
    _ApiHandlerBase,
    _device_identity,
    _json_default,
)
from ._get_routes import GetRoutesMixin
from ._post_api import PostApiMixin
from ._post_portals import PostPortalsMixin
from ._put_delete_routes import PutDeleteRoutesMixin


class StockLamApiHandler(
    GetRoutesMixin,
    PostPortalsMixin,
    PostApiMixin,
    PutDeleteRoutesMixin,
    _ApiHandlerBase,
):
    """Multithreaded HTTP request handler composing all StockLam API route mixins."""


class StockLamApiServer(ReusableThreadingHTTPServer):
    """Serveur HTTP Threadé StockLam avec support des callbacks et de l'identité système."""

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        data_manager: Any = None,
        remote_scan_callback: Optional[Callable[[str], bool]] = None,
        order_session_bridge: Optional[Any] = None,
        device_name: Optional[str] = None,
        device_id: Optional[str] = None,
        update_storage_dir: Optional[Any] = None,
    ):
        super().__init__(server_address, RequestHandlerClass)
        default_name, default_id = _device_identity()
        self.data_manager = data_manager
        self.remote_scan_callback = remote_scan_callback
        self.order_session_bridge = order_session_bridge
        self.device_name = device_name or default_name
        self.device_id = device_id or default_id
        self.update_storage_dir = update_storage_dir


def build_server(
    host: str,
    port: int,
    data_manager: Any = None,
    remote_scan_callback: Optional[Callable[[str], bool]] = None,
    order_session_bridge: Optional[Any] = None,
    device_name: Optional[str] = None,
    device_id: Optional[str] = None,
    update_storage_dir: Optional[Any] = None,
) -> StockLamApiServer:
    """Construit et configure une instance de serveur API StockLam."""
    return StockLamApiServer(
        (host, int(port)),
        StockLamApiHandler,
        data_manager=data_manager,
        remote_scan_callback=remote_scan_callback,
        order_session_bridge=order_session_bridge,
        device_name=device_name,
        device_id=device_id,
        update_storage_dir=update_storage_dir,
    )

__all__ = [
    "ReusableThreadingHTTPServer",
    "StockLamApiHandler",
    "StockLamApiServer",
    "_device_identity",
    "_json_default",
    "build_server",
]
