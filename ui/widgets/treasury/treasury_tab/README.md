# `ui/widgets/treasury/treasury_tab`

Modularized Treasury workspace package (`TreasuryTab`), preserving `from ui.widgets.treasury.treasury_tab import TreasuryTab`.

## Files and Purpose

- **`__init__.py`**: Package entry point re-exporting `TreasuryTab` and `TreasuryDirectionDelegate`.
- **`_tab.py`**: Main `TreasuryTab` widget combining mixins, signals (`movementRecorded`, `accountsUpdated`), `attach_loading_bar`, and deferred non-blocking `__init__`.
- **`_delegates.py`**: `TreasuryDirectionDelegate` pill badge renderer for `Entrée` / `Sortie` / `Transfert`.
- **`_ui_builder.py`**: Header card, live balance cards, filter chips (using duotone SVG search icon), journal page, and summary page builders.
- **`_filters_and_layout.py`**: `retranslate_ui`, responsive KPI/column layout, and debounced period/direction/method/account filters.
- **`_rendering.py`**: Async snapshot & TTL-cached account loading (`refresh_data` via `run_async`), KPI cards, batched journal table rendering, and lazy summary table rendering on Tab 2 selection.
- **`_actions.py`**: Details popup, manual movement cancellation with admin auth, operation/transfer/accounts dialogs, and CSV export.
- **`README.md`**: Documentation for this package.
