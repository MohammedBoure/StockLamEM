# Driver Dispatch Portal (`api/driver_portal/`)

Mobile-first Arabic RTL Driver Dispatch Portal and Admin Live GPS Map mounted on the StockLam HTTP API.

## Files

- **`__init__.py`**: Public package facade re-exporting all backend functions and HTML templates.
- **`_backend.py`**: Schema initialization, route board CRUD, atomic claiming/release/completion, GPS updates, PIN auth, and signed session tokens.
- **`_templates.py`**: Embedded HTML/CSS/JS templates (`DRIVER_PORTAL_HTML`, `ADMIN_MAP_HTML`).
