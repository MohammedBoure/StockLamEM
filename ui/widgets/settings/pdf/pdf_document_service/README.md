# PDF Document Service Package (`ui/widgets/settings/pdf/pdf_document_service/`)

Modularized unified A4/A5 bilingual (`fr`/`ar` RTL) ReportLab PDF engine preserving the full `pdf_document_service` API.

## Files and Purpose

- **`__init__.py`**: Public facade re-exporting all constants, helpers, and ReportLab/BiDi flags.
- **`_config.py`**: Paper/language defaults, per-bon-type specs, optional ReportLab/BiDi probes, bilingual `doc_tr`, company info & preference resolution.
- **`_fonts_bidi.py`**: Unicode TTF font registration, Arabic reshaping/BiDi display helpers, logical line wrapping, and ReportLab `Paragraph` builders.
- **`_layout.py`**: Page dimensions/metrics, RTL mirroring, styles, stamp/header/footer drawer, Code128 barcode blocks, info cards, and table styles.
