# StockLam HTTP API Server (`api/server/`)

Multithreaded HTTP REST server and request handler package powering mobile scanners, portals, and LAN auto-updates.

## Files

- **`__init__.py`**: Composes `StockLamApiHandler`, defines `StockLamApiServer` and `build_server`, and preserves the original `api.server` API.
- **`_common.py`**: `ReusableThreadingHTTPServer`, JSON/device helpers, and `_ApiHandlerBase` (auth, Range streaming, body parsing, OPTIONS).
- **`_get_routes.py`**: `GetRoutesMixin` (`do_GET` endpoints and portal HTML routes).
- **`_post_portals.py`**: `PostPortalsMixin` (admin/driver/gate/public-delivery/updater pre-API-key POST endpoints).
- **`_post_api.py`**: `PostApiMixin` (authenticated POST endpoints for auth, remote scans, order sessions, stock, dispatch, and inventory).
- **`_put_delete_routes.py`**: `PutDeleteRoutesMixin` (`do_PUT` and `do_DELETE` handlers).
