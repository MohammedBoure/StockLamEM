# `ui/widgets/versement/bon_payments_dialogs`

Modularized Bon payment dialogs package preserving `from ui.widgets.versement.bon_payments_dialogs import BonPaymentAddDialog, BonPaymentsManageDialog, _resolve_bonds_manager`.

## Files and Purpose

- **`__init__.py`**: Package entry point re-exporting `BonPaymentAddDialog`, `BonPaymentsManageDialog`, `PAYMENT_METHODS`, and `_resolve_bonds_manager`.
- **`_common.py`**: Shared `PAYMENT_METHODS` definition and `_resolve_bonds_manager` helper.
- **`_add_dialog.py`**: `BonPaymentAddDialog` for recording a new payment tranche with visual method picker and live validation.
- **`_manage_dialog.py`**: `BonPaymentsManageDialog` for inspecting, adding, inline-editing, and deleting payments with admin auth.
- **`README.md`**: Documentation for this package.
