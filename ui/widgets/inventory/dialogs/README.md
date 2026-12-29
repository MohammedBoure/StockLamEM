# Inventory Dialogs Package (`ui/widgets/inventory/dialogs/`)

Modularized inventory & batch dialogs preserving the `ui.widgets.inventory.dialogs` public API.

## Files and Purpose

- **`__init__.py`**: Public facade re-exporting all dialog classes and shared widgets.
- **`_base_widgets.py`**: `BarcodeLineEdit` (AZERTY-safe barcode input), `NumericSpinBox`, and `_retranslate_base_dialog_buttons`.
- **`_stock_ops.py`**: `WasteDialog`, `AdjustmentDialog`, and `BatchDetailsDialog`.
- **`_unpack_transfer.py`**: `UnpackTransferDialog` for bulk-to-retail unpacking and location transfer.
- **`_pricing.py`**: `PriceHistoryDialog` and `ModifySalesPricesDialog`.
- **`_auth_return.py`**: `AdminStockAuthDialog` (admin override for Sortie/Ajustement) and `DirectBonRetourDialog`.
