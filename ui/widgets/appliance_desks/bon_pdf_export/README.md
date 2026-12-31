# `ui/widgets/appliance_desks/bon_pdf_export`

Bilingual (Arabic RTL / French LTR) A4/A5 PDF exporter package for desk vouchers, split from the former monolithic `bon_pdf_export.py`.

## Files
- **`__init__.py`**: Public package facade re-exporting `HAS_REPORTLAB`, `BOND_TITLE_KEYS`, `logger`, `resolve_pdf_preferences`, `SimpleDocTemplate` (when ReportLab is installed), helper functions, and all export/print functions (`export_order_bon_to_pdf`, `print_bon_directly`, `export_exit_bon_to_pdf`, `export_sav_bon_to_pdf`, `build_return_bon_html`, `export_return_bon_pdf`).
- **`_helpers.py`**: Shared logger, `BOND_TITLE_KEYS`, ReportLab guarded imports, `_resolve_save_path`, `_open_pdf_if_interactive`, `_build_signature_block`, and `_build_delivery_card_rows` (including cooker/plaque Gaz Naturel and Gaz Butane stock notices).
- **`_order_bon_pdf.py`**: `export_order_bon_to_pdf` (resolves `resolve_pdf_preferences` and `_open_pdf_if_interactive` via package module for test mocking; appends cooker/plaque gas-type suffix; removes the redundant shadowing conditional `from reportlab.lib.styles import ParagraphStyle` that caused `UnboundLocalError: ParagraphStyle`).
- **`_exit_bon_pdf.py`**: `export_exit_bon_to_pdf` for `BON_SORTIE` and `BON_ROUGE`.
- **`_sav_and_print.py`**: `print_bon_directly` and `export_sav_bon_to_pdf`.
- **`return_bon_pdf.py`**: Clean A4 RTL HTML-to-`QPrinter` PDF exporter (`build_return_bon_html`, `export_return_bon_pdf`) for `Bon de Retour` (`BR-RET-...`) with Code128 barcode, LTR-isolated numeric cells, and Wallet vs Direct Cash Refund breakdown.
