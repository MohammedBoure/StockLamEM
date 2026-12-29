# `ui/widgets/versement/bon_unified_detail_dialog`

Modularized Unified 3-Tab Bon Card dialog package preserving `from ui.widgets.versement.bon_unified_detail_dialog import BonUnifiedDetailDialog`.

## Files and Purpose

- **`__init__.py`**: Package entry point re-exporting `BonUnifiedDetailDialog`, `_UNIFIED_BON_TYPES`, and `_UNIFIED_BON_TYPE_STYLE`.
- **`_dialog.py`**: Main `BonUnifiedDetailDialog` class combining mixins, `__init__`, and `showEvent`.
- **`_constants.py`**: `_UNIFIED_BON_TYPES` and `_UNIFIED_BON_TYPE_STYLE` mappings.
- **`_state.py`**: Catalog/client loading and full bon/payment/history state reload.
- **`_ui_builder.py`**: Header card, action hub, footer, and Products/Money/History tab builders.
- **`_header_and_i18n.py`**: `retranslate_ui`, edit-mode unlock, status badges, and bon-type conversion handler.
- **`_products_editor.py`**: Catalog filter, line editing table, totals preview, admin authorization, and save/wallet logic.
- **`_money_and_history.py`**: Money tab rendering, payment/refund/avoir flows, and audit history snapshot view.
- **`_actions.py`**: Direct print, PDF export, delivery edit dialog, retour dialog, and unified cancellation/deletion.
- **`README.md`**: Documentation for this package.
