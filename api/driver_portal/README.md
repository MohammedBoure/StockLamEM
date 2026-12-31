# Driver Dispatch Portal (`api/driver_portal/`)

Mobile-first Arabic RTL Driver Dispatch Portal and Admin Live GPS Map mounted on the StockLam HTTP API.

## Files

- **`__init__.py`**: Public package facade re-exporting all backend functions (including `get_route_by_code` and `mark_route_sheet_printed`) and HTML templates.
- **`_backend.py`**: Thread-safe schema initialization (`Driver_Routes_Board` with `Sheet_Printed_At`, `Sheet_Printed_By`, `Sheet_Print_Count`), route board CRUD, `get_route_by_code`, `mark_route_sheet_printed`, atomic claiming/release/completion, GPS updates, PIN auth, and signed session tokens.
- **`_templates.py`**: Embedded HTML/CSS/JS templates (`DRIVER_PORTAL_HTML` with Code128 SVG barcode card for claimed routes, `ADMIN_MAP_HTML`).
