# `ui/widgets/treasury/treasury_tab`

Modularized Treasury workspace package (`TreasuryTab`), preserving `from ui.widgets.treasury.treasury_tab import TreasuryTab`.

## Files and Purpose

- **`__init__.py`**: Package entry point re-exporting `TreasuryTab` and `TreasuryDirectionDelegate`.
- **`_tab.py`**: Main `TreasuryTab` widget combining mixins, signals (`movementRecorded`, `accountsUpdated`), and `__init__`.
- **`_delegates.py`**: `TreasuryDirectionDelegate` pill badge renderer for `Entrée` / `Sortie` / `Transfert`.
- **`_ui_builder.py`**: Header card, live balance cards, filter chips, journal page, and summary page builders.
- **`_filters_and_layout.py`**: `retranslate_ui`, responsive KPI/column layout, and period/direction/method/account filters.
- **`_rendering.py`**: Snapshot loading (`refresh_data`) and KPI, journal table, and summary table rendering.
- **`_actions.py`**: Details popup, manual movement cancellation with admin auth, operation/transfer/accounts dialogs, and CSV export.
- **`README.md`**: Documentation for this package.
