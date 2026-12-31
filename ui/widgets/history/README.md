# UI Widgets — Traçabilité (`ui/widgets/history`)

Dedicated UI module for the **Traçabilité** navigation bar workspace (`Page 7`, `nav_history`).

## Files and Purpose

- **`__init__.py`**: Package initializer exporting `MovementHistoryTab` and `MovementDetailsDialog`.
- **`movement_history_tab.py`**: Comprehensive stock movement traceability workspace (`MovementHistoryTab`) with deferred non-blocking async loading (`ui.async_loader` + `attach_loading_bar`) for count/batch queries and serial audits, pure `retranslate_ui()`, date/type filters, a unified search & barcode/serial scan input (`search_input` `BarcodeLineEdit` handling both hardware scanner scans and manual text filtering with an inline `serial_audit_banner`), `Bon de Sortie` and `Bon de Retour` tracking, a conditional **`Bénéfice`** column (`Prix Vente − Prix Moyen PMP`) shown exclusively when the sales filter (`Sale`) is active, and detailed movement inspection (`MovementDetailsDialog`).
