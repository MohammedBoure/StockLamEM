# `ui/widgets/appliance_desks/caisse_recent_bons_hub`

Modular package implementing the Caisse Recent Bons & Instant Printing Hub and daily Caisse open/close cycle (previously `caisse_recent_bons_hub.py`). All public and test-imported symbols are re-exported from `__init__.py`.

## Files

- **`__init__.py`**: Package entry point re-exporting `CaisseRecentBonsHub`, `print_bon_directly`, `BON_TYPE_ORDER`, `BON_TYPE_SHORT_CODES`, `BON_TYPE_THEME`, dialog classes (`_OpenCaisseDialog`, `_CloseCaisseDialog`, `_CashSessionsHistoryDialog`), card/delegate classes, and helpers.
- **`_constants.py`**: Logger, bon type order/codes/theme definitions, `_PENDING_STATUSES`, `_fmt_money_rtl`, `_strip_ui_symbols` (tofu-safe text sanitization), `print_bon_directly`, and package-dispatched `_call_pkg_print_bon_directly` for mock-patch compatibility.
- **`_delegates.py`**: `_RecentTextDelegate` and `_RecentBadgeDelegate` compact content-fitted custom table cell painters.
- **`_cards.py`**: `_BonTypeCard` and `_CaisseIndicatorCard` KPI card widgets.
- **`_session_dialogs.py`**: `_OpenCaisseDialog`, `_CloseCaisseDialog`, and `_CashSessionsHistoryDialog` (with LTR `yyyy-MM-dd` date pickers) for daily cash session management and history.
- **`_hub_ui.py`**: `_HubUiMixin` building the status panel, daily cycle bar, search/LTR-date/status/type filters, compact 10-column table fitting cleanly at 1300×700, and empty state.
- **`_hub_table.py`**: `_HubTableMixin` handling filtering, KPI card counter updates, compact `MM-DD HH:mm` date formatting, zero-DB-query table painting using background-fetched `Return_Bonds` totals, emoji-free badge population, and selection state.
- **`_hub_actions.py`**: `_HubActionsMixin` handling unified detail dialog launch, icon-backed row action menu, delivery activation modal, QR revocation, driver cash dialog, and direct print/PDF export.
- **`_hub.py`**: `CaisseRecentBonsHub` widget class combining the mixins with async `refresh_bons()` and `refresh_caisse_status()` (`ui.async_loader.run_async` + `attach_loading_bar`), visibility-gated daily caisse refresh, consistent `bonsCountChanged` count emission, open/close handlers, and `retranslate_ui`.
