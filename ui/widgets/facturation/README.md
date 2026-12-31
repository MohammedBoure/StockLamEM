# UI Widgets — Facturation (`ui/widgets/facturation/`)

Standalone commercial documents workspace (isolated from Caisse): Proforma invoices, Definitive invoices, Delivery Notes (BL), and Purchase Orders (BC).

## Files and Purpose

- **`__init__.py`**: Package exports for `FacturationTab`.
- **`facturation_tab.py`**: Main `FacturationTab` archive & launcher with creation buttons, type/search filters, centered empty-state view, selection-aware footer action buttons with disabled tooltips, document conversion, print, and PDF export.
- **`document_editor_dialog.py`**: Modal editor dialog (`DocumentEditorDialog`) for creating and editing commercial document lines, client details, and totals.
- **`document_pdf_export.py`**: ReportLab PDF generation and direct print utilities (`export_document_to_pdf`, `print_document_directly`).
