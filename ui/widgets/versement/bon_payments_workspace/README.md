# `ui/widgets/versement/bon_payments_workspace`

Modularized reusable Bon payments workspace package preserving `from ui.widgets.versement.bon_payments_workspace import BonPaymentsWorkspaceWidget`.

## Files and Purpose

- **`__init__.py`**: Package entry point re-exporting `BonPaymentsWorkspaceWidget`, delegate classes, and `BON_TYPE_*` constants.
- **`_workspace.py`**: Main `BonPaymentsWorkspaceWidget` class combining mixins, `paymentUpdated` signal, `attach_loading_bar`, and deferred non-blocking `__init__`.
- **`_delegates.py`**: `BON_TYPE_CODES`, `BON_TYPE_ORDER_ALL`, `BON_TYPE_PILL_COLORS`, `BonNumberBadgeDelegate`, `BonTypeBadgeDelegate`, `BonStockDeliveryDelegate`, and `BonStatusBadgeDelegate`.
- **`_ui_builder.py`**: Header, KPI grid, search/filter toolbar (using duotone SVG icons), table setup, stage bar, and empty state.
- **`_layout_and_i18n.py`**: `retranslate_ui`, responsive KPI grid, progressive column hiding, and non-blocking resize/show event handlers.
- **`_data_and_filters.py`**: Async sync-signature polling (`run_async`), async `refresh_bons`, search/status/transporter/date filtering, and KPI counts.
- **`_table_renderer.py`**: Batched table row rendering (`setUpdatesEnabled`), status pills, tooltips, and per-row action buttons.
- **`_actions.py`**: Stage-bar selection, double-click unified detail dialog, add/manage payment, PC PDF export, and products edit triggers.
- **`README.md`**: Documentation for this package.
