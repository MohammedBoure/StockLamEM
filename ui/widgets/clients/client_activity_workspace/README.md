# `ui/widgets/clients/client_activity_workspace`

Modularized Client 360° Activity Workspace package (`ClientActivityWorkspace`), preserving the exact import path `from ui.widgets.clients.client_activity_workspace import ClientActivityWorkspace`.

## Files and Purpose

- **`__init__.py`**: Package entry point re-exporting `ClientActivityWorkspace` and delegate/formatting helpers.
- **`_workspace.py`**: Main `ClientActivityWorkspace` widget combining mixins, constructor, `set_client`, and `refresh_data`.
- **`_delegates.py`**: `_fmt_money_rtl_safe`, `_fmt_qty`, `_ActivityTextDelegate`, and `_ActivityBadgeDelegate`.
- **`_ui_builder.py`**: Core shell layout, KPI card, segmented button, filter pill, table styling, and empty-state builders.
- **`_pages_builder.py`**: Master-detail Bons & Products page, Complete Payments page, keyboard shortcuts, and `retranslate_ui`.
- **`_data_and_bons.py`**: Client combo sync, KPI updates, and Bons/Products filtering, rendering, and inspector detail logic.
- **`_payments_view.py`**: Complete Payments History filtering, rendering, double-click jump to linked bon, and empty-state helper.
- **`README.md`**: Documentation for this package.
