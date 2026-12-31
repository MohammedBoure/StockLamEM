# `ui/widgets/appliance_desks/facilite_desk_view`

Package implementing `FaciliteDeskWidget` and `NewFaciliteDossierDialog` (البيع بالتقسيط / Facilité CCP Commercial), split from the former monolithic `facilite_desk_view.py`.

## Files
- **`__init__.py`**: Public package facade exporting `NewFaciliteDossierDialog` and `FaciliteDeskWidget`.
- **`_new_dossier_dialog.py`**: `NewFaciliteDossierDialog` wizard for opening a new CCP installment dossier.
- **`_widget.py`**: `FaciliteDeskWidget` class definition, lazy `manager` property (deferring `InstallmentManager` DDL off `__init__`), `attach_loading_bar`, and deferred `QTimer.singleShot(0, self.refresh_data)` startup.
- **`_ui.py`**: `_FaciliteDeskUiMixin` handling `_init_ui`, async `refresh_data` & `_on_dossier_selected` (`run_async`), KPI tiles, filters, dossier list, and installment schedule rendering.
- **`_actions.py`**: `_FaciliteDeskActionsMixin` handling installment collection, serial swaps, cancellation, early settlement, PDF exports, CCP CSV import/export, and WhatsApp reminders.
