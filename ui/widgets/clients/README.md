# UI Widgets — Clients (`ui/widgets/clients`)

Dedicated UI module for the **Clients** navigation bar workspace (`Page 16`, `nav_clients`).

## Files and Purpose

- **`__init__.py`**: Package initializer exporting `ClientsTab`, `ClientStatementDialog`, `TransactionDetailsDialog`, `ClientVersementsDialog`, and `ClientActivityWorkspace`.
- **`clients_tab.py`**: Dedicated Clients directory workspace (`ClientsTab`) organized with an integrated `QTabWidget` where each tab has one focused purpose (`Liste des Clients`, `Relevé de Compte`, `Versements`, `Activité Client 360°`) without duplicate tab-jump buttons in the directory toolbar/footer, syncing the active client automatically across tabs (defaulting to the first client so Statement never stalls on loading), with database-level lazy loading (`BATCH_SIZE = 50`), debounced search (including `N° Client`), pricing tier badges (`Prix_1`–`Prix_4`), and real-time debt vs credit ceiling highlighting.
- **`client_activity_workspace.py`**: Integrated Client 360° Activity Workspace (`ClientActivityWorkspace`) displaying KPI summary cards, filterable bons & purchased products inspector (`Bons & Produits`), and complete payments history (`Historique des Paiements`) with double-click jump to linked bons.
- **`client_statement_dialog.py`**: Interactive Client Account Statement (`ClientStatementDialog`, supporting both `embedded=True` tab mode and standalone mode) and non-modal multi-instance transaction breakdown (`TransactionDetailsDialog`) with bilingual (`FR`/`AR` RTL) ReportLab `A4`/`A5` PDF export via `pdf_document_service`.
- **`client_versements_dialog.py`**: Minimalist wallet workspace (`ClientVersementsDialog`, supporting both `embedded=True` tab mode and standalone mode) displaying a client's current wallet balance (`Solde`, `Espèces`, `Avoir`), a direct **`+ Dépôt Client (Versement)`** button opening `VersementDialog` for standalone deposits without products, `clientChanged` synchronization signal, and chronological `Versement` transaction history.
