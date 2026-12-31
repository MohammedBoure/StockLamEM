# `ui/widgets/appliance_desks/order_desk_view` Package Overview

Modular package replacing the former monolithic `order_desk_view.py` (7,078 lines). Re-exports the complete public API (including `OrderDeskWidget`, cell widgets, style constants, dialogs, and `QSettings` for test patch compatibility) from `__init__.py`.

## Files in this Directory

- **`__init__.py`**: Package facade re-exporting all public classes, constants, helpers, `logger`, `qta`, `QSettings`, and internal delegate/format symbols used by external modules and tests.
- **`_constants.py`**: Optional `qtawesome` handle (`qta`), module `logger`, `COLOR_PALETTE`, `get_color_hex`, shared QSS style constants (`TABLE_STYLE`, `PRIMARY_BTN_STYLE`, `OUTLINE_BTN_STYLE`, `DANGER_BTN_STYLE`, `SLATE_OUTLINE_BTN_STYLE`), and `_fmt_order_money`.
- **`_widgets.py`**: Reusable table cell and badge widgets: `ColorBadgeWidget`, `ColorFilterBadge`, `ProductPriceWidget`, `AddActionCellWidget`, `CartRemoveCellWidget`, `CartQtyStepper`, and `CartPriceEditor`.
- **`_delegates.py`**: Custom Qt item delegates for Order Desk catalog and cart tables: `_OrderCellTextDelegate`, `_OrderStockBadgeDelegate`, and `_CartProductCellDelegate`.
- **`_dialogs.py`**: Modal dialogs for delivery configuration: `OrderDeliveryDetailsDialog` and `DeliveryHourPickerDialog`.
- **`_catalog_filters.py`**: `_OrderCatalogFiltersMixin` — top filter bar creation (duotone SVG icons), async manufacturer/family/color combobox loading (`ui.async_loader.run_async`), debounced search, color swatch badge handling, availability toggle, filter reset, and search wildcard helpers.
- **`_catalog_panel.py`**: `_OrderCatalogPanelMixin` — catalog table panel layout, delivery mode/details bar, bottom summary metrics bar, metric aggregation, and responsive catalog column sizing.
- **`_catalog.py`**: `_OrderCatalogMixin` — async catalog query/filtering (`refresh_catalog` via `run_async` + loading bar), lazy chunked row appending, scroll handling, cell click/double-click actions, and inline price tier dropdown menu.
- **`_top_ventes.py`**: `_OrderTopVentesMixin` — tactile Top Ventes quick-sale strip, category/brand drilldown navigation, custom icon gallery/picker menu, and cached product pixmap helpers.
- **`_cart.py`**: `_OrderCartMixin` — cart panel layout, responsive cart column sizing, inline price editing validation/error banners, cart rendering, line quantity updates, line deletion, and cart clearing.
- **`_sessions.py`**: `_OrderSessionsMixin` — multi-session tab bar UI and styling, tab lifecycle/context menu, `QSplitter` state persistence (via runtime `order_desk_view.QSettings` lookup), scanner session bindings, and legacy `cbo_session` adapter property.
- **`_scanner_pricing.py`**: `_OrderScannerPricingMixin` — HID scanner routing, barcode lookup, tiered retail/wholesale and purchase-price extraction, linked bundle resolution, and cart entry insertion.
- **`_mobile_sessions.py`**: `_OrderMobileSessionsMixin` — async-safe client cache fetch/apply helpers (`_fetch_clients_raw` / `_apply_clients_cache`), comptoir client fallback resolution, session snapshot serialization, and mobile order session CRUD synchronization methods.
- **`_submit.py`**: `_OrderSubmitMixin` — bond type selection/sync, client and payment confirmation prompts (`_prompt_order_client`, `_prompt_payment_confirmation`), order submission (`_submit_order`), inline bon edit sessions (`open_bon_in_edit_session`), and daily bons dialog launcher.
- **`_view.py`**: Main `OrderDeskWidget` class composing all nine domain mixins with Qt signals (`bonCGenerated`, `bonCreditRequested`, `bonLivraisonGenerated`, `scanDispatched`), deferred/async initial loading (`defer_until_visible`, `ensure_initial_loaded`, `attach_loading_bar`), layout setup, Qt event overrides, and `retranslate_ui`.
