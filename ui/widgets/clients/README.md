# UI Widgets — Clients (`ui/widgets/clients`)

Dedicated UI module for the **Clients** navigation bar workspace (`Page 16`, `nav_clients`).

## Files and Purpose

- **`__init__.py`**: Package initializer exporting `ClientsTab`, `ClientStatementDialog`, `TransactionDetailsDialog`, and `ClientVersementsDialog`.
- **`clients_tab.py`**: Dedicated Clients directory workspace (`ClientsTab`) organized with an integrated `QTabWidget` (`Liste des Clients`, `Relevé de Compte`, `Versements`) so selecting a client lets the user switch directly into their Statement or Versements tab without modal popups, featuring database-level lazy loading (`BATCH_SIZE = 50`), debounced search (including `N° Client`), pricing tier badges (`Prix_1`–`Prix_4`), and real-time debt vs credit ceiling highlighting.
- **`client_statement_dialog.py`**: Interactive Client Account Statement (`ClientStatementDialog`, supporting both `embedded=True` tab mode and standalone mode) and non-modal multi-instance transaction breakdown (`TransactionDetailsDialog`) with bilingual (`FR`/`AR` RTL) ReportLab `A4`/`A5` PDF export via `pdf_document_service`.
- **`client_versements_dialog.py`**: Minimalist view (`ClientVersementsDialog`, supporting both `embedded=True` tab mode and standalone mode) displaying a client's current wallet balance (`Solde`, `Espèces`, `Avoir`) and chronological `Versement` transaction history.
