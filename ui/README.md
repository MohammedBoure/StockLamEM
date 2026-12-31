# UI Directory (`ui/`)

This directory contains the user interface components, styling, and navigation architecture for the application.

## Files and Purpose

- **`__init__.py`**: Module initialization for the `ui` package.
- **`async_loader.py`**: Crash-proof PySide6 background UI loader backed by a dedicated bounded `QThreadPool` (`_UI_LOADER_POOL`, 4 threads), strong-reference `_IN_FLIGHT` registry, stale-generation cancellation (`run_async`, `cancel_async`), `shiboken6.isValid` widget-safety guards, automatic synchronous test mode (`is_sync_test_mode`), clean shutdown/re-arm lifecycle (`shutdown_async_loader`, `reset_async_loader`), and sleek 3px indeterminate loading-bar helpers (`attach_loading_bar`, `set_loading`).
- **`formatting.py`**: Common formatting helper functions for prices, currency (`format_money`, `format_money_ltr` for BiDi/RTL-safe monetary display), quantities, and dates across the UI.
- **`icons.py`**: Icon generation helpers (`get_duotone_icon`, `apply_button_icon`), cached vector icon utilities, and 83 2D flat dual-tone SVG icons aligned with the StockLam `#0E7471` brand palette covering navigation, all workspace sub-tabs (Dashboard, Master Data, Procurement, Inventory, Settings), KPI cards (`profit_chart`, `consumption`, `valuation`, `waste_bin`, `trophy_best`), empty states, CRUD/action buttons (`plus_white`, `save_white`, `check_white`, `close_slate`, `pdf_doc`), multi-desk appliance workflows (`barcode_scan`, `wrench_sav`, `truck_delivery`, `shield_admin`, `return_arrow`), Caisse payment methods, and Trésorerie.
- **`login_dialog.py`**: Authentication and login dialog handling user credential validation and session initialization.
- **`main_window/`**: Main application window package (`__init__.py`, `_window.py`, `_sidebar.py`, `_navigation.py`) managing the animated collapsible sidebar navigation, responsive screen-aware window sizing, lazy page routing/switching, RBAC permissions-based menu visibility, backup status pill, client updater hook, and dynamic RTL/LTR header layout (re-exports `MainWindow` and patchable `AutoBackupWorker`).
- **`navigation_permissions.py`**: Permission and navigation fallback helpers (`has_permission`, `has_navigation_permission`, `NAVIGATION_PERMISSION_FALLBACKS`).
- **`styles.qss`**: Comprehensive Qt Style Sheet (QSS) defining colors, fonts, margins, tables, buttons, and modern SaaS theme styling.
- **`theme_tokens.py`**: Single source of truth for StockLam Enterprise UI tokens (`BRAND_TEAL`, `CANVAS_BG`, `CARD_BG`, `SUBTLE_BG`, `BORDER_*`, `STATUS_*`), reusable button/table/input/subtab stylesheets (`PRIMARY_CTA_QSS`, `SECONDARY_OUTLINE_QSS`, `SLATE_OUTLINE_QSS`, `DANGER_OUTLINE_QSS`, `AMBER_OUTLINE_QSS`, `CLEAN_TABLE_QSS`, `FLAT_SUBTABS_QSS`), `#ObjectName`-scoped container helpers (`scoped_card_qss`, `scoped_banner_qss`, `scoped_dialog_qss`), `set_enabled_with_reason`, and responsive dialog screen-fitting helpers (`fit_dialog_to_screen`, `install_dialog_screen_fit_filter`).
- **`hardware/`**: Subdirectory containing Windows Raw Input (`WM_INPUT`) multi-scanner HID isolation and session routing (`MultiScannerHIDManager`, `WindowsRawInputFilter`).
- **`widgets/`**: Subdirectory containing modular UI view tabs (Dashboard, Master Data, Procurement, Inventory, History, Settings, Users, Debts, Appliance Desks & SAV, etc.).
