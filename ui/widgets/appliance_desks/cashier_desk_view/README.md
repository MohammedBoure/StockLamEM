# `ui/widgets/appliance_desks/cashier_desk_view`

Modular package implementing the Cashier Desk UI (`Bureau Caisse & Règlements`, previously `cashier_desk_view.py`). All public and test-imported symbols are re-exported from `__init__.py`.

## Files

- **`__init__.py`**: Package entry point re-exporting `CashierDeskWidget`, `AdminAuthModal`, `BonRetourDialog`, `ClientWalletDialog`, `OrderArticlesDialog`, `VersementDialog`, `_resolve_active_cash_session_id`, `print_bon_directly`, `CaisseRecentBonsHub`, `QMessageBox`, `TABLE_STYLE`, and module constants.
- **`_constants.py`**: Logger, `_BON_SHORT_CODES`, `_PAYMENT_METHOD_TOOLTIP_KEYS`, `_resolve_active_cash_session_id`, and package-dispatched `_call_pkg_print_bon_directly` for mock-patch compatibility.
- **`_admin_auth_modal.py`**: `AdminAuthModal` dual-custody supervisor authentication dialog.
- **`_return_and_wallet_dialogs.py`**: `BonRetourDialog` (virtual return credit flow) and `ClientWalletDialog` (wallet balance and transaction history viewer).
- **`_order_articles_dialog.py`**: `OrderArticlesDialog` displaying ordered bon line items with inline fulfillment source switching and reprint support.
- **`_versement_dialog.py`**: `VersementDialog` for recording client wallet deposits with live projected balance and payment method selection with duotone icons.
- **`_desk_ui_left.py`**: `_DeskLeftUiMixin` building the top mode switcher, compact action toolbar, compact queue panel (5-column layout fitting cleanly at 1300×700), single-row type filter chips, barcode scan frame with contextual type badge, and main splitter/stack with lazy placeholders for `CaisseRecentBonsHub` (Mode 1/2).
- **`_desk_ui_right.py`**: `_DeskRightUiMixin` building the zero-scroll 1300×700 settlement console: inline header pill & actions, compact order summary and wallet cards, Arabic-safe amount hero card, single-row 4-tile payment method strip, cash/exact/split row, quick cash strip, collapsible touch numpad (`btn_toggle_numpad` collapsed by default at window height <= 760), deferred sub-account picker warmup, and pinned footer with 1-row 4-mode bon switcher, transport fee strip, bring-up checkbox, and primary validation CTA buttons.
- **`_desk_queue.py`**: `_DeskQueueMixin` handling async queue refresh (`run_async` + `attach_loading_bar`), active-mode-only `recent_bons_hub` refresh, compact emoji-free table population, urgent flag toggling, safe RTL selection changes, cached/async client wallet loading, unselected-state cleanup, and selected order summaries.
- **`_desk_scan_and_wallet.py`**: `_DeskScanWalletMixin` handling barcode scan detection (with async refresh callback fallback, hiding badge when query is empty), filtering, bon removal, real/virtual versement application, live amount recalculation, and `_maybe_print_settled_bon`.
- **`_desk_settlement.py`**: `_DeskSettlementMixin` handling transport fee tags/persistence, split payments, Bon C / Crédit / Livraison settlements, and secondary Caisse modal launchers.
- **`_desk.py`**: `CashierDeskWidget` assembling all mixins with signals, deferred/async initial loading (`defer_until_visible`, `ensure_initial_loaded`, lazy `recent_bons_hub` property, async warehouse slip badge & sub-account refresh), responsive touch-numpad auto-collapse, mode switcher handlers, payment method helpers, touch numpad handlers, and `retranslate_ui`.
