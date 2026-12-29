# `ui/widgets/appliance_desks/facilite_desk_view`

Package implementing `FaciliteDeskWidget` and `NewFaciliteDossierDialog` (البيع بالتقسيط / Facilité CCP Commercial), split from the former monolithic `facilite_desk_view.py`.

## Files
- **`__init__.py`**: Public package facade exporting `NewFaciliteDossierDialog` and `FaciliteDeskWidget`.
- **`_new_dossier_dialog.py`**: `NewFaciliteDossierDialog` wizard for opening a new CCP installment dossier.
- **`_widget.py`**: `FaciliteDeskWidget` class definition and `__init__`.
- **`_ui.py`**: `_FaciliteDeskUiMixin` handling `_init_ui`, KPI tiles, filters, dossier list, and installment schedule rendering.
- **`_actions.py`**: `_FaciliteDeskActionsMixin` handling installment collection, serial swaps, cancellation, early settlement, PDF exports, CCP CSV import/export, and WhatsApp reminders.
