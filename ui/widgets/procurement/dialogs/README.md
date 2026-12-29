# Procurement Dialogs Package (`ui/widgets/procurement/dialogs/`)

Modularized purchase order and stock alert dialogs preserving the `ui.widgets.procurement.dialogs` public API.

## Files and Purpose

- **`__init__.py`**: Public facade exporting `StockAlertDialog` and `PurchaseOrderDialog`.
- **`_stock_alert_dialog.py`**: `StockAlertDialog` listing low-stock items for quick selection.
- **`_po_ui.py`**: `PurchaseOrderUiMixin` (dialog layout, RTL/LTR retranslation, line table rows, read-only toggling).
- **`_po_dialog.py`**: `PurchaseOrderDialog` business logic (header lock, search/completer, line CRUD, TTC totals).
