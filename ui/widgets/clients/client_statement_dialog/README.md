# `ui/widgets/clients/client_statement_dialog`

Modularized Client Account Statement & Transaction Details package, preserving `from ui.widgets.clients.client_statement_dialog import ClientStatementDialog, TransactionDetailsDialog, _format_statement_op_label`.

## Files and Purpose

- **`__init__.py`**: Package entry point re-exporting `ClientStatementDialog`, `TransactionDetailsDialog`, `_StatementCellDelegate`, `_format_statement_op_label`, and `HAS_REPORTLAB`.
- **`_dialog.py`**: Main `ClientStatementDialog` class combining mixins, `__init__`, `showEvent`, and `set_client`.
- **`_helpers.py`**: `_format_statement_op_label` and `_StatementCellDelegate`.
- **`_transaction_details_dialog.py`**: Non-modal multi-instance `TransactionDetailsDialog` with invoice PDF print.
- **`_statement_ui.py`**: Statement layout (`init_ui`), KPI card builders, and `retranslate_ui`.
- **`_statement_ledger.py`**: Period presets, ledger loading, badge creation, table rendering, and detail launch.
- **`_statement_pdf.py`**: `print_statement`, `export_pdf`, and bilingual A4/A5 `_generate_pdf_file` export.
- **`README.md`**: Documentation for this package.
