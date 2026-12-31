# Inventory Widgets (`ui/widgets/inventory/`)

This directory contains the widgets, tabs, and dialogs related to inventory and batch management.

## Files and Purpose

- **`inventory_tabs.py`**: Main container widget (`InventoryTab`) hosting the `Stock Actuel` (`BatchesTab`) view.
- **`dialogs/`**: Modular dialog package (`_base_widgets.py`, `_stock_ops.py`, `_unpack_transfer.py`, `_pricing.py`, `_auth_return.py`) exposing `BarcodeLineEdit`, `NumericSpinBox`, `WasteDialog`, `AdjustmentDialog`, `BatchDetailsDialog`, `UnpackTransferDialog`, `PriceHistoryDialog`, `ModifySalesPricesDialog`, `AdminStockAuthDialog`, and `DirectBonRetourDialog`.
- **`location_tree_combo.py`**: Custom hierarchical tree combo box for storage location selection with async loading (`ui.async_loader`), deferred hidden-widget support (`defer_load`), and lazy `qtawesome` icon loading.
- **`quick_actions.py`**: Quick action buttons and shortcut controls for fast stock operations.
- **`tabs_batches/`**: Modular sub-package managing the detailed batches table, lazy loading, sorting, filtering, and export.
