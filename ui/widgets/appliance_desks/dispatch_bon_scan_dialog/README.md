# `ui/widgets/appliance_desks/dispatch_bon_scan_dialog`

Package implementing `DispatchBonScanDialog` and its supporting Sortie Magasin modal dialogs, split from the former monolithic `dispatch_bon_scan_dialog.py`.

## Files
- **`__init__.py`**: Public package facade exporting `DispatchBonScanDialog`, `DispatchAdminForceModal`, `QuickTransporterDialog`, `OrderDeliveryInfoDialog`, `BON_ROUGE_CTA_QSS`, `_FORCE_AUTH_PERM_KEYS`, and `QMessageBox` (for test patch compatibility).
- **`_constants.py`**: Shared `BON_ROUGE_CTA_QSS` stylesheet and `_FORCE_AUTH_PERM_KEYS`.
- **`_dialogs.py`**: `DispatchAdminForceModal`, `QuickTransporterDialog`, and `OrderDeliveryInfoDialog`.
- **`_scan_ui.py`**: `_DispatchBonScanUiMixin` handling `_init_ui`, `retranslate_ui`, and `_refresh_table`.
- **`_scan_transporters.py`**: `_DispatchBonScanTransportersMixin` handling transporter loading, selection, badge display, quick creation, and assignment persistence.
- **`_scan_dialog.py`**: `DispatchBonScanDialog` core scan state, `process_scan`, dispatch submission, forced admin exit (resolving `DispatchAdminForceModal` via package module), and PDF export.
