# Automated Verification Suites & Integration Test Harness (`test/`)

## 1. Executive Summary & Scope

The `test/` directory contains the authoritative automated test harness, integration suites, and hardware concurrency simulations for the **StockLamPlus** enterprise management platform. 

This test suite enforces strict software quality gatekeeping across:
- **Backend Domain Logic & Schema Evolution**: Multi-tier batch management (`Inventory_Batches`), wholesale B2B pricing tiers, debt ledger FIFO reconciliation, unit conversion pipelines, and document numbering sequences.
- **High-Value Domestic Appliance Retail Validation**: Global serial number uniqueness, multi-desk concurrent scan race condition mitigation, physical till isolation during customer returns (`Bon de Retour`), dual-custody `Bon Crédit` administrative approvals, and 4-stage After-Sales Service (SAV) engine workflows.
- **Hardware Isolation & Multi-Scanner Concurrency**: RawInput/HID character buffering tests preventing keystroke interleaving across multiple barcode scanners attached to a single workstation.
- **Client UI & Desktop Interaction**: Qt-based UI regression testing, touch keypad dialog ergonomics, compact debt summary KPIs, and lazy-loading sales history tables.
- **Mobile REST API**: Comprehensive integration tests verifying handheld inventory mobile scanner endpoints, batch transfers, and offline-first counting sessions.

---

## 2. Itemized Breakdown of Test Files & Harness Modules

### 2.1. Specialized Appliance Retail, Concurrency & Security Gatekeeping
- **`test_sync_target_pc_and_dispatch_ui.py`**:
  - *Scope*: Verifies lightweight cross-PC `get_sync_signature()` polling inside `ApplianceWorkflowTab`, central single-target basement Sortie PC enforcement via `Company_Settings` (silencing non-target Sortie PCs even if local sound toggle is checked), dynamic non-clipped Action column sizing in `DispatchDeskWidget` (completed & pending tabs), and the `AutoBackupTab` readiness warning banner.
- **`test_versement_products_edit_ui_fixes.py`**:
  - *Scope*: Verifies visual & layout fixes in `BonProductsEditDialog` and `BonPaymentsManageDialog` under Arabic RTL (unclipped search bar `#BonCatalogSearch`, padded `QSpinBox`/`QDoubleSpinBox` inside `48px` rows, visible trash icon on `#BtnBonLineDelete`, `FlowLayout` inline payment editor, and LTR-isolated BiDi monetary displays).
- **`test_versement_dialogs_design_rtl.py`**:
  - *Scope*: Verifies UI geometry, `ui/styles.qss` specificity overrides, zero clipping in Arabic RTL, and `format_money_ltr` BiDi digit isolation across `BonProductsEditDialog` (`#BonCatalogSearch`, contained `QSpinBox`/`QDoubleSpinBox`, `#BtnBonLineDelete` icon, `#BtnBonCatalogAdd`), `BonPaymentsManageDialog` (`FlowLayout` inline edit & summary, `185px` Actions column), and `BonPaymentAddDialog`.
- **`test_dispatch_admin_force_exit.py`**:
  - *Scope*: Verifies Admin-authorized forced physical dispatch (`Sortie Forcée (Admin)`) in `DispatchBonScanDialog` (`DispatchAdminForceModal`) and `BondLifecycleManager.validate_and_dispatch_items(force_admin_exit=True)`, including permission registration (`tab_desk_dispatch_force_auth`), strict denial of non-admin or unpermitted accounts and invalid secrets, Arabic RTL / small-screen layout fit, merging of partial scans with `FORCE_ADMIN_EXIT` markers, FIFO `Inventory_Batches` deduction, and `Delivery_Exit_Bonds` / `Stock_Movement_Log` audit logging.
- **`test_pdf_a4_a5_bilingual_settings.py`**:
  - *Scope*: Verifies independent PDF document paper size (`A4` / `A5`) and print language (`fr` / `ar` RTL) settings stored in `pdf.json` decoupled from `general.json` UI language (`SettingsTab` & `PdfConfigDialog`), verifies real PDF page point dimensions and QtPdf rendering across `export_order_bon_to_pdf`, `export_exit_bon_to_pdf`, `export_sav_bon_to_pdf`, and `ClientStatementDialog` (`A5-AR` and `A4-FR`), and verifies removal of `btn_bind_scanner` plus clean RTL/LTR close button geometry on `OrderDeskWidget`.
- **`test_ui_consistency_overhaul.py`**:
  - *Scope*: Verifies the shared StockLam design tokens (`ui/theme_tokens.py`), `#ObjectName`-scoped container QSS helpers (`scoped_card_qss`, `scoped_banner_qss`, `scoped_dialog_qss`), `set_enabled_with_reason` tooltips on disabled controls, emoji-free toolbar/group/combo controls across Inventory/Procurement/Dashboard/Master Data/Settings/Users, and complete absence of legacy slop backgrounds (`#ecf0f1`, `#bdc3c7`, `#f4f7fa`).
- **`test_multi_ccp_tpe_accounts.py`**:
  - *Scope*: Verifies multi-CCP and multi-TPE separate account management and tracking (`Treasury_Accounts`), per-account balance and running-balance computation in `TreasuryManager`, `TYPE:CCP` / individual account filtering, low-noise contextual `SubAccountPickerRow` visibility (hidden when <= 1 account, visible when > 1), `TreasuryAccountsDialog`, `CashierDeskWidget`, `BonPaymentAddDialog` / `BonPaymentsManageDialog`, `DechargeCreateDialog`, `TreasuryOperationDialog`, `TreasuryTransferDialog`, and QSS/RTL geometry regression checks (`height >= sizeHint`, no bottom clipping, friendly pre-show sub-account labels, and LTR-isolated BiDi currency formatting).
- **`test_monthly_and_period_profit_decharges.py`**:
  - *Scope*: Verifies monthly and per-day profit calculations (`StatisticsManager.get_monthly_profit_report`, `get_period_profit_report`) deducting active `Decharges`, `MonthlyProfitTab` year & period modes, titleless matplotlib bar chart, LTR-isolated RTL BiDi monetary & margin formatting, auto-fitted table height without nested scrollbars, and unclipped QComboBox/QDateEdit/QPushButton controls under Arabic RTL.
- **`test_small_screens_and_products_cleanup.py`**:
  - *Scope*: Verifies responsive dialog screen-fitting (`fit_dialog_to_screen`, `install_dialog_screen_fit_filter`, `QScrollArea` wrapping in `BaseDialog` and `DechargeCreateDialog`), `FlowLayout` filter toolbars and 2x2 responsive KPI grids on narrow screens (`DechargesTab`), removal of Stock Unit / Order Unit / Temperature / Automate / Sales Group columns from `ProductsTab`, complete UI removal of the Sales Groups (`POS_Priority_Group` / `Groupe Vente`) system across `ProductDialog` and `BatchesTab`, mandatory base selling price input (`inp_sell_price` / `Selling_Price_HT`) in `ReceptionDialog`, hidden `Lot_Number` & `External_Barcode` inputs in `QuickAddDialog`, removal of the redundant Reclamations button (`page_id == 8`) from `MainWindow` sidebar while retaining `ProcurementTab.reclamation_tab`, and Bureaux Arabic/small-screen fixes (Order Desk catalog rendering with `"الكل"`, unclipped wrapped `OrderTopFilterBar`, RTL corner `Actualiser` placement, Caisse scrollable settlement panel, and Dispatch wrapped filter rows).
- **`test_task1_global_theme_and_sidebar.py`**:
  - *Scope*: Verifies Task #1 (`Global Theme & Navigation`): single sidebar toggle (`btn_sidebar_toggle`) aligned at top in compact mode, `QCheckBox::indicator` visibility with `check_white.svg`, `:disabled` button contrast (`#475569` on `#F1F5F9`), `16x16` white vector icons with `QIcon.Disabled` tinting on primary buttons, and scoped `QFrame#ObjectName` QSS.
- **`test_task2_caisse_ui_hierarchy.py`**:
  - *Scope*: Verifies Task #2 (`Bureaux - 2. Caisse - UI`): removal of duplicate `Actualiser` inside `CashierDeskWidget`, neutral `#CBD5E1` button hierarchy vs single primary CTA, clean uniform borders on `CaisseAmountHeroCard` & `CustomerWalletCard` without gradients/left-accent strips, and equal-width quick-cash buttons (`+1 000`..`0 DA`).
- **`test_task3_caisse_ux_workflows.py`**:
  - *Scope*: Verifies Task #3 (`Bureaux - 2. Caisse - UX`): auto-focus on scan input on show and after payment, `Enter` matching by Bon number or Client name, `Esc` filter reset, automatic disabling of payment controls/chips when `Reste == 0,00 DA`, deduplication of wallet/Versement buttons, `Retirer Bon` confirmation naming Bon and Client, and right-alignment of `Montant TTC`.
- **`test_task4_order_desk_catalog_table.py`**:
  - *Scope*: Verifies Task #4 (`Bureaux - 1. Commandes`): removal of per-row dropdown widget in `Prix TTC` in favor of right-aligned text + on-click `PriceTierMenu`, `ResizeToContents` (`Marque`, `Catégorie`, `Réf`, `Prix TTC`) & `Stretch` (`Désignation Produit`), no right-edge clipping, and catalog Empty State with quick filter reset.
- **`test_task5_paiement_livraison_ui.py`**:
  - *Scope*: Verifies Task #5 (`Paiement Livraison`): `defaultSectionSize >= 44px` (`46px`) and `28px` unclipped action buttons, high-contrast `:disabled` `+ Paiement` styling with descriptive tooltips, and compact proportional KPI cards (`<= 72px` height, `<= 250px` width).
- **`test_task6_cross_screen_ux_consistency.py`**:
  - *Scope*: Verifies Task #6 (`3. Sortie Magasin`, `Versement`, `Stock & Magasin`): right-aligned monetary columns across `BatchesTab` and `BonPaymentsWorkspace`, `F5`/`Ctrl+R` and `Esc` keyboard shortcuts, empty states with quick filter reset, `BonPaymentsManageDialog` `46px` row height with `28px` buttons, and descriptive disabled `ToolTip`s.
- **`test_reception_no_lot_expiry_tva.py`**:
  - *Scope*: Verifies Task #2 (Achats & Entrées -> Bons de Réceptions): ensures `ReceptionDialog` hides Lot, Expiry Date, and TVA inputs/columns, defaults TVA to 0%, auto-generates `Lot_Number` with `Expiry_Date=None`, and `ReceptionHistoryTab` hides `Total TVA`.
- **`test_client_unique_code.py`**:
  - *Scope*: Validates Task #1 (Clients): verifies O(1) bijective unique pseudo-random `Client_Code` generation (>= 4 digits, expanding to 5+ digits cleanly with zero collisions across 12,000 IDs), `ClientManager.add_client` persistence, `get_clients_paged` code search, `ClientsTab` `N° Client` column & filtering, and `ClientDialog` badge display.
- **`test_bons_caisse_dynamic_and_clients_versement.py`**:
  - *Scope*: Validates SQL column alignment (`Unit_Price_Received`, `Total_Return_Value`, `Return_Date`, `Clients.Phone`), dynamic Cashier Desk (`Caisse`) action button switching by bon type (`BC`, `BCréde`, and `BL` advance vs 0 DA COD options), graceful `BL` advance overpayment capping with `change_due` calculation (`validate_bon_livraison_advance`), Order Desk `Bons du Jour` editing and A4 PDF export (`bon_pdf_export.py`, `order_bons_dialog.py`), strict visibility persistence of unclosed `Bon de Livraison` across Order Desk and Caisse queues, minimalist `Versements` dialog (`ClientVersementsDialog`) in `ClientsTab`, `QFrame#objectName` border scoping in `ClientWalletDialog`, unclipped `OrderDeskWidget` columns/buttons, and strict 1-to-1 navbar dedicated directory structure under `ui/widgets/`.
- **[`docs/analysis_testing_and_validation_matrix.md`](file:///home/pluto/projects/StockLamPlus/docs/analysis_testing_and_validation_matrix.md)**:
  - *Scope*: Master validation matrix, mathematical proof of physical cash drawer isolation, threat modeling, and acceptance criteria.
- **`test_serial_uniqueness_and_concurrency.py`**:
  - *Scope*: Validates global uniqueness constraints (`(Product_ID, Serial_Number)` and `Barcode_Serial_Composite`) across supplier consignments; simulates high-concurrency race conditions where two loading desks attempt to scan the identical serial number simultaneously.
- **`test_financial_isolation_and_bon_credit.py`**:
  - *Scope*: Proves that customer product returns (`Bon de Retour`) and SAV irreparable compensations strictly credit client virtual wallets (`Client_Wallets`) with zero impact on the physical cash drawer ($\Delta \text{Till\_Balance} \equiv 0.00\text{ DA}$); tests bcrypt-based administrative authentication and credit ceiling boundaries for `Bon Crédit`.
- **`test_caisse_bon_articles_and_fk_guard.py`**:
  - *Scope*: Verifies Bon Purchased Articles display and Foreign Key constraint 1452 prevention: tests `BondLifecycleManager.get_order_lines(order_id)` and queue line retrieval; verifies `record_real_versement` client existence guard raising `ValueError` for unknown clients; verifies `OrderArticlesDialog` modal table with codes, product designations, brands, colors, quantities, and TTC unit/line prices; verifies `CashierDeskWidget.btn_view_articles` dynamic activation and item counts; verifies double-click row trigger on `queue_table`; and validates safe client selection via dedicated `VersementDialog` with `clients.get_all_clients()`, wallet balance display, quick chips, and empty client confirmation lockdown.
- **`test_workflow_five_interfaces_integration.py`**:
  - *Scope*: End-to-end integration tests across the 5 core interfaces (`Historique Ventes`, `Créances Clients`, `Bureaux`, `SAV`, `Traçabilité`): verifies `SalesManager` operation labels (`Bon Comptant`, `Bon Crédit`, `Bon de Livraison`, `Bon de Retour (Avoir Virtuel)`) and theoretical order line fallback with dispatched `N° de Série` in `SaleDetailsDialog`; verifies live `N° de Série` auto-lookup in `BonRetourDialog` and `DISPATCHED_PENDING_COD` queue handling in `CashierDeskWidget`; and verifies live `N° de Série` lookup in `SAVReceptionDialog` and the quick `N° de Série` lifecycle audit bar in `MovementHistoryTab` (`Traçabilité`).
- **`test_multiscanner_hid_concurrency.py`**:
- **`test_user_management_appliance_and_sav_permissions.py`**:
  * *Scope*: Verifies Task #5 deliverables: ensures complete integration of all operational desks (`10. BUREAUX_WORKFLOW`), Service Après-Vente (`11. SAV_WORKSPACE`), and Serial Traceability (`7. TRACABILITE`) into `SYSTEM_PERMISSIONS` and `UserDialog.tree_perms`; verifies natural numbering and ordering in the tree; verifies default role permissions for Administrateur, Responsable, and Technicien; verifies permission JSON round-trip; verifies `nav_appliance_workflow` and `nav_sav` navigation fallback resolution; verifies desk tab enabling/disabling in `ApplianceWorkflowTab`; and verifies granular action gating across `SAVWorkspaceTab`, `CashierDeskWidget`, `OrderDeskWidget`, and `DispatchDeskWidget`.

- **`test_no_fake_or_unregistered_ui_data.py`**:
  * *Scope*: Verifies Task #4: ensures that when the database has zero records for SAV tickets, Caisse orders, Dispatch orders, catalog items, or movement logs, all appliance desk interfaces (`SAVWorkspaceTab`, `SAVKanbanWidget`, `CashierDeskWidget`, `DispatchDeskWidget`, `SerialBatchRegistryWidget`, and `OrderDeskWidget`) strictly display genuine empty states (0 rows / 0 counts) without injecting phantom mock/fake products, tickets, orders, or customers ("Amine Benali", "Omar Belkacem", "SARL Electro-Nord", "KGN39VLEB", "Mode démo").
- **`test_order_desk_session_close_button_radical_fix.py`**:
  * *Scope*: Verifies Task #3 radical fix for the session tab close button (`TabCloseBtn`): verifies close button geometry is strictly inside tab bounding box (`btn.right() <= tab.right()`, `btn.left() >= tab.left()`, `btn.top() >= tab.top()`, `btn.bottom() <= tab.bottom()`) across single and multiple sessions with zero horizontal protrusion; verifies explicit `padding: 0px; margin: 0px;` overrides global `QPushButton` padding from `styles.qss` ensuring the `"×"` glyph is always rendered crisp and centered; verifies smooth circular hover badge (`border-radius: 7px; background-color: #EF4444`) without harsh red square clipping; verifies dynamic high-contrast palette (white on active teal tab, slate on inactive tab); and verifies single session reset vs multiple session removal triggers.
- **`test_order_desk_task2_flaw_fixes.py`**:
  - *Scope*: Verifies Task #2 visual design flaws and ergonomic fixes: expanded Brand column (`col 0 >= 110px`) preventing brand name truncation (`KBIOCH...` -> full `KBIOCHIMIE`), dedicated Price column (`col 6 >= 150px`) with 1.5px border avoiding number/chevron clipping, dedicated Action slot column (`col 7 >= 60px`) with centered framed slot (`38x30px`, `1.5px solid #CED4DA`) and borderless `+` button (`34x26px`) with 100% visible, unclipped borders, outer scroll area stabilized with `ScrollBarAlwaysOff` to keep the bottom summary bar (`catalog_bottom_bar`) permanently pinned and visible, and splitter minimum bounds preventing panel collapse.
- **`test_order_desk_stock_actuel_theme.py`**:
  - *Scope*: Verifies Task #1 deliverables: harmonization of Order Desk (Bureau des Commandes) theme with Stock & Magasin -> Stock Actuel (`BatchesTab`), including crisp white canvas (`#FFFFFF`), filter panel border (`1px solid #DCDFE6; border-radius: 6px;`), standardized input fields (`border: 1px solid #CED4DA; border-radius: 4px; color: #2C3E50;` with `1.5px solid #007572` focus), button hierarchy (`Actualiser` in solid `#007572` primary, `Réinitialiser` in slate outline `#CED4DA`, `Émettre Bon Comptant` in solid `#007572`, `Bon Crédit` & `Bon de Livraison` in `#007572` outline, `Vider` in `#C0392B` danger outline, `+ Nouvelle Session` in `#007572` outline), and table/scrollbar styling with `#007572` handles.
- **`test_sav_workspace_tabs_and_navigation.py`**:
  - *Scope*: Verifies Task #9 deliverables: decoupling of After-Sales Service (SAV) into its own dedicated Left Navigation Bar button (Page 15, `nav_sav` permission fallback, `wrench_sav` dual-tone icon); verification of `SAVWorkspaceTab` hosting 6 dedicated status tabs (Toutes les Demandes, Réception Dépôt, En Atelier, Prêt Restitution, Clôturés, Irréparables); verification of multi-field search filtering across Ticket #, Bon barcode, Serial #, Client, and Product; and verification of stage transition triggers (technician dispatch, repair return, client delivery, irreparable defect compensation).
- **`test_order_desk_filters_like_stock_actuel.py`**:
  - *Scope*: Verifies Task #8 deliverables: dynamic loading of Brands (`cbo_mark`) from database manufacturers and catalog cache, dynamic loading of Categories (`cbo_category`) from database families and catalog cache, automatic combo view expansion (`_adjust_combo_view_width`), accurate filter application across all criteria, and rendering of the Stock Actuel filter metrics in the dedicated bottom bar (`lbl_total_value`, `lbl_total_quantity`, `lbl_count_info`) and KPI badges.
- **`test_order_desk_price_dropdown_menu.py`**:
  - *Scope*: Verifies Task #7 deliverables: dedicated Price column (Column 6, `Prix TTC`) displays only the primary price (`Prix 1 - Détail / Comptoir`) on an interactive styled button (`QPushButton#BtnPriceDropdown`) with dropdown chevron (`▾`); complete elimination of overlapping text fragments (QTableWidgetItem text empty, secondary labels hidden); dropdown menu (`PriceTierMenu`) triggered on click listing all 3 tiers with active checkmarks; and dynamic price tier selection updating displayed button text and adding products to cart at the selected price tier (`selected_price_ttc`).
- **`test_order_desk_available_only_filter.py`**:
  - *Scope*: Verifies Task #6 deliverables: default active state of the 'Disponibles uniquement' filter (`chk_available_only.isChecked() == True`), automatic filtering and hiding of exhausted/out-of-stock items (`Available_Theoretical_Qty <= 0`), dynamic toggle behavior revealing exhausted items with disabled `—` action slots when unchecked, filter restoration to `True` upon clicking 'Réinitialiser' (`_reset_filters`), and backend support in `SerialTrackingManager.get_catalog_with_theoretical_stock(only_available=True)`.
- **`test_order_desk_cart_table_and_remove_item.py`**:
  - *Scope*: Verifies the Order Desk active session cart table (`cart_table`: Désignation, Réf, Qté, Prix U., Total TTC, Suppr.), dedicated per-row removal button (`CartRemoveCellWidget`) with vector trash icon and hover feedback, instant row deletion with live total recalculation, responsive designation clamping (>= 180px), and horizontal scrolling support (`ScrollPerPixel`) preventing control clipping.
- **`test_order_desk_price_column_and_add_button.py`**:
  - *Scope*: Verifies Task #4 deliverables: 8-column layout in the Order Desk catalog table, dedicated Price column (Column 6, `Prix TTC`, 150px) displaying all 3 pricing tiers (Prix 1 Détail/Comptoir, Prix 2 Demi-Gros, Prix 3 Grossiste B2B), dedicated Action slot column (Column 7, `Ajout`, 55px) with borderless `+` button inside a framed slot widget (`AddActionCellWidget`), zero vertical clipping (32px slot inside 48px row height), automated client pricing tier resolution (`Prix_1`, `Prix_2`, `Prix_3`) upon cart addition, and disabled state (`—`) for out-of-stock items.
- **`test_order_desk_filter_vibrancy_and_colors.py`**:
  - *Scope*: Verifies Task #3 deliverables: presence of circular visual color swatches in the filter combobox (`cbo_color`), live `ColorFilterBadge` preview displaying swatch dot, color name, and hex codes, interactive badge click-to-reset behavior, vibrant styling of `OrderTopFilterBar` (gradient, left accent border, vector badges for Marque/Catégorie/Couleur), instant clear button on search field (`setClearButtonEnabled(True)`), and live catalog product counter badge (`lbl_catalog_count_badge`).
- **`test_order_desk_horizontal_scroll.py`**:
  - *Scope*: Verifies Task #2 deliverables: prevention of product name (`Désignation Produit`, column 1) clipping when the catalog table is narrowed or the splitter is moved; enforces minimum clamped column width (>= 280px); validates automatic horizontal scrollbar activation with smooth pixel scrolling (`ScrollPerPixel`) when viewport is narrower than total column widths (>= 918px); validates dynamic space expansion on wide screens (>= 1600px); and verifies manual header drag protection clamping width at >= 260px.
- **`test_order_desk_session_bar_compact.py`**:
  - *Scope*: Verifies Task #1 compact session bar deliverables: ultra-compact session bar height (<= 28px, tabs 22px height), compact '+ Nouvelle Session' button (22px), presence of close button ('×', 16x16) on all tabs with high-contrast color styling (white on active teal tab, slate on inactive tab, red hover), and clean session close/reset behavior for both single and multiple sessions.
- **`test_remove_tracabilite_lots_tab.py`**:
  - *Scope*: Verifies Task #2 deliverables: complete removal of the 'Traçabilité & Lots' tab from `ApplianceWorkflowTab` (Bureaux & SAV), leaving exactly 4 operational desks (Commandes, Caisse, Sortie Magasin, and SAV), ensuring cross-desk signal listeners execute safely without exceptions, and verifying RBAC permission handling across the remaining 4 tabs without index errors.
- **`test_order_desk_redesign_task1.py`**:
  - *Scope*: Verifies Task #1 redesign and fixes in Order Desk: lazy loading in the catalog table (loading in 35-item chunks and incremental on-scroll loading), elimination of overlapping double color text (QTableWidgetItem text empty, rendering through `ColorBadgeWidget`), complete removal of "Vente Théorique" and "Isolation HID Active" texts, true connected session tabs with refined close buttons, action button ergonomics (195px column, crisp white shopping cart vector icons, clean "Épuisé" label), and renaming of Desk 5 in `ApplianceWorkflowTab` to `5. Référentiel Lots && Séries`.
- **`test_order_desk_task1_enhancements.py`**:
  - *Scope*: Verifies Task #1 enhancements in Order Desk (`OrderDeskWidget`): universal barcode recognition across product, batch, and serial barcodes with auto-addition to cart; cart stores strictly theoretical products without literal serial registration; category column width >= 160px with tooltips; increased action button heights under Total TTC (`Bon Comptant` >= 44px, `Bon Crédit` / `Bon de Livraison` >= 40px); movable horizontal separator (`QSplitter`) with persistent position memory via `QSettings`; interactive `ColorBadgeWidget` displaying visual color swatches and tooltips with hex codes; elegant session close button management (hidden when only 1 session, custom styled when > 1); and removal of redundant "Associer Scanner USB" button from the session bar.
- **`test_order_desk_task2_ui_fixes.py`**:
  - *Scope*: Verifies Task #2 ergonomic and clipping fixes in Order Desk: table default row height >= 44px (46px) and action column width >= 180px (185px) eliminating bottom button clipping; button height 30px with 4px margins vertically centered; out-of-stock button cleanly labeled "Épuisé" without emojis; client search combobox height >= 36px with dedicated full-width layout and separate header row for "+ Nouveau Client" eliminating horizontal and vertical text clipping.
- **`test_cashier_desk_task3_enhancements.py`**:
  - *Scope*: Verifies Task #3 button height and ergonomic enhancements in Cashier Desk (`CashierDeskWidget`): validation console buttons heightened (`btn_val_bon_c` >= 46px, `btn_val_credit` >= 42px, `btn_val_livraison` >= 42px); bottom operations buttons heightened (`btn_versement` >= 44px, `btn_retour` >= 44px); and modal dialog buttons heightened (`BonRetourDialog` and `AdminAuthModal` >= 40px).
- **`test_product_colors_and_bon_comptant.py`**:
  - *Scope*: Verifies Task #5 deliverables: renaming of Bon C to Bon Comptant across Order Desk and Cashier Desk UI, full CRUD and active filtering in ProductColorManager, and UI integration of ProductColorsTab within Master Data (Données de base).
- **`test_batch_reception_path_restriction.py`**:
  - *Scope*: Verifies Task #6 deliverables: strict restriction of batch reception and registration to only two authorized paths (Achats & Entrées, and Stock & Magasin), blocking of additions from other desks (Bureaux & SAV), and mandatory complete product/batch data validation.
### 2.2. Core Financial, Billing & Debt Management
- **`test_quick_add_color_assignment.py`**:
  - *Scope*: Verifies Task #4 deliverables: in Stock & Magasin -> Stock Actuel -> Ajout Rapide (`QuickAddDialog`), dynamic color swatch badge preview (`lbl_color_swatch`), color combobox populated with active finishes (`ProductColorManager` / `Product_Colors`), automatic pre-selection from product Master Data (`Color_Finish`) or existing batch data, custom color input support, and persistence of `Color_Finish` on `Products_Master` and `Product_Colors` via `InventoryBatchManager` (`add_direct_batch` and `update_direct_batch`).
- **`test_product_references.py`**:
  - *Scope*: Verifies Task #1 (`Données de Base`): renaming `Fabricants` to `Marque` across permissions, UI labels, and `MainWindow` tabs; complete removal of `ProductReferencesTab`, `ProductReferenceManager`, and `tab_data_references`; and direct single-`Réf` (`Manuf_Cat_No`) validation, dialog/table display, and `OrderDeskWidget` rendering.
- **`test_tracabilite_unified_search_scan.py`**:
  - *Scope*: Verifies Task #9 (`Traçabilité`): removal of the separate serial/scan input field in `MovementHistoryTab`, leaving one unified `BarcodeLineEdit` (`search_input`) handling both barcode scanner `returnPressed` serial audits (`serial_audit_banner` / `lbl_serial_audit_result`) and manual debounced movement log filtering.
- **`test_paiement_livraison_tab.py`**:
  - *Scope*: Verifies Task #8 (`Paiement Livraison` main navbar workspace): `PaiementLivraisonTab` mirroring `VersementTab` for `BON_LIVRAISON` orders, search (including delivery address) & filters, per-row `+ Paiement` and `Modifier` buttons, `BonPaymentAddDialog` / `BonPaymentsManageDialog` integration, and backend COD completion (`COMPLETED` / `DELIVERED_PAID`) without client debt mutation.
- **`test_versement_management_tab.py`**:
  - *Scope*: Verifies Task #7 (`Versement` main navbar workspace): `VersementTab` organized table of `BON_VERSEMENT` orders, KPI metrics, search/status filtering, per-row direct `+ Versement` and `Modifier` buttons, `BonPaymentAddDialog` validation/submission, `BonPaymentsManageDialog` inline payment edit & delete, and backend `BondLifecycleManager` `add_payment_to_bon`, `update_bon_payment`, and `delete_bon_payment`.
- **`test_caisse_task6_versement_real_virtual_dialogs.py`**:
  - *Scope*: Verifies Task #6 (`Bureaux -> 2. Caisse`): `VersementTypeChoiceDialog` (`REAL` vs `VIRTUAL`), `VersementAmountApplyDialog` live remaining client balance (`الباقي`) & validation, `CashierDeskWidget` sequential `btn_use_versement` flow with isolated wallet deduction and clear toggle, and backend `BondLifecycleManager._debit_client_wallet_locked` isolation by `wallet_source`.
- **`test_caisse_task5_visual_payment_and_live_reste.py`**:
  - *Scope*: Verifies Task #5 (`Bureaux -> 2. Caisse`): unified Bon names in Caisse matching `Commandes` (`Paiement complet`, `Paiement à crédit`, `Paiement à la livraison`, `Versement`), oversized `26px` `lbl_total_montant` hero display, instant live `Reste` updates on `txt_cash` edits and wallet toggle, and replacement of `QComboBox` with the horizontal `CaissePaymentMethodStrip` vector icon buttons (`Cash`, `BaridiMob`, `TPE`, `CCP`).
- **`test_order_desk_versement_and_shipping_dialog.py`**:
  - *Scope*: Verifies Task #4 (`Bureaux -> 1. Commandes`): verifies `BON_VERSEMENT` displays only `OrderClientDialog` with no payment/amount dialog (amount handled strictly in Caisse), and regular orders display the centered `OrderPaymentConfirmationDialog` (`Méthode de paiement`) right after `OrderClientDialog` with mobile shipping location auto-prefill.
- **`test_order_desk_session_client_popup.py`**:
  - *Scope*: Verifies Task #3 (`Bureaux -> 1. Commandes`): removal of inline client/search/delivery inputs from `OrderDeskWidget`, mobile session naming with optional `client_name`/`client_phone`/`delivery_address` vs unnamed sessions when omitted, and popup `OrderClientDialog` pre-fill, modification, search/client-switching, and submission/cancellation behavior.
- **`test_order_desk_manual_cart_price.py`**:
  - *Scope*: Verifies Task #2 (`Bureaux -> 1. Commandes`): manual inline selling price editing (`CartPriceEditor`) inside `cart_table`, instant validation rejecting/reverting any price below actual purchase price (`Purchase_Price_TTC`), live line/cart total recalculation, and backend validation in `BondLifecycleManager` and `SerialTrackingManager`.
- **`test_order_desk_inline_edit_session.py`**:
  - *Scope*: Verifies Task #12 deliverables in `OrderDeskBonsDialog` and `OrderDeskWidget`: emitting `editBonRequested` without launching `OrderBonEditDialog` when `inline_edit=True`, opening an editable bon inside a dedicated `"تعديل"` session tab with pre-filled client/address/cart lines, and submitting updates via `update_sales_order_draft`.
- **`test_order_desk_payment_labels.py`**:
  - *Scope*: Verifies Task #11 deliverables in `OrderDeskWidget`: checks corrected French payment option labels (`Paiement complet`, `Paiement à la livraison`, `Paiement à crédit`) and verifies each button dispatches the expected underlying bond type (`BON_C`, `BON_LIVRAISON`, `BON_CREDIT`).
- **`test_order_desk_scanner_sessions.py`**:
  - *Scope*: Verifies Task #10 deliverables in `OrderDeskWidget`: creating and closing direct-search sessions (`🔍 Recherche`), binding a barcode scanner with a distinctive tab name (`📷 Scanner [<id>]`), enforcing scanner uniqueness across sessions on the same device, unbinding scanners back to search mode, and highlighting inactive session tab colors (`#D97706`) on events until focused.
- **`test_order_desk_ref_and_stock_only.py`**:
  - *Scope*: Verifies Task #9 deliverables in `OrderDeskWidget`: hides `chk_available_only` and `lbl_total_value` (`Valeur Totale`), strictly excludes products with zero physical or available stock, and replaces `Couleur` with `Réf` in both the catalog table and cart table.
- **`test_stock_direct_bon_retour.py`**:
  - *Scope*: Verifies Task #8 deliverables: `DirectBonRetourDialog` shows Fournisseur & BL info with a single quantity input (`spin_qty_return`), `BatchesTab` context menu exposes `Créer Bon de Retour / Avoir`, and `create_direct_bon_retour` creates a linked supplier credit note (`BR_ID` + `Supplier_ID` + `Batch_ID`) via `CreditNoteManager.create_credit_note`.
- **`test_stock_sortie_ajustement_admin_auth.py`**:
  - *Scope*: Verifies Task #7 deliverables: `AdminStockAuthDialog` validates Admin credentials and rejects non-admin roles, and `BatchesTab.direct_use_process` (`Sortie`) and `BatchesTab.adjust_stock` (`Ajustement`) block execution unless authorized by an Admin account.
- **`test_reception_ref_and_optional_lot.py`**:
  - *Scope*: Verifies that `ReceptionDialog` (`Bon de Réception`) provides the product-linked `Réf` selector (`cb_ref`) + `+` button (`btn_add_ref`) and persists `Ref_Code`, and that `Lot_Number` is optional (auto-generated when blank) in `ReceptionDialog`, `QuickAddDialog`, and `InventoryBatchManager.add_direct_batch`.
- **`test_mobile_order_sessions_api.py`**:
  - *Scope*: Verifies end-to-end mobile Order Desk session creation and item addition via `StockLamApiServer` (`/api/order-sessions`, `/api/order-sessions/clients`, `/api/order-sessions/catalog`, `/api/order-sessions/<sid>/items`), `MobileOrderSessionBridge`, and `OrderDeskWidget` without stealing the desktop operator's active tab.
- **`test_bureaux_caisse_ux_redesign.py`**:
  - *Scope*: Verifies the Bureaux & Caisse UX and Theme Overhaul (`_theme.py` design tokens, `CashierDeskWidget` resizable `QSplitter`, live queue summary pill, quick type filter chips, `Exact` amount button, live `Monnaie à rendre` / `Manquant` indicator, bon type pill, Enter-key validation shortcut, `ApplianceWorkflowTab` live queue badges, and clean emoji-free `OrderDeskWidget` / `DispatchDeskWidget` controls).
- **`test_navbar_versement_paiement_livraison.py`**:
  - *Scope*: Verifies the dedicated `Versement` (`page_id=17`, `nav_versement`) and `Paiement Livraison` (`page_id=18`, `nav_paiement_livraison`) sidebar entries, their tooltips, icons, compact-mode toggling, placeholder page switching (`VersementTab`, `PaiementLivraisonTab`), and RBAC permission/fallback checks.
- **`test_fixes_fk1452_commandes_qtedispo.py`**:
  - *Scope*: Verifies FK 1452 prevention on `Sales_Invoices.Cash_Session_ID` (`_resolve_cash_session_id` / `_resolve_active_cash_session_id`) and `Stock Actuel` (`BatchesTab`) `Qté Dispo` column (col 25 positioned at visual section 2) computing `Quantity_Current - Theoretical_Reserved_Qty`.
- **`test_treasury_workspace.py`**:
  - *Scope*: Verifies the dedicated `Trésorerie` (`page_id=19`, `nav_treasury`) sidebar workspace, `TreasuryManager` multi-method balance computation (`Cash`, `BaridiMob`, `TPE`, `CCP`) across Caisse/POS/Client payments and manual `Treasury_Movements` (`Entrée`, `Sortie`, `Transfert Interne`, cancellation), empty-DB zero-fake-data compliance, UI filtering/dialogs, and RBAC permission gating.
- **`test_sav_reception_minimal_ui.py`**:
  - *Scope*: Verifies the minimalist, distraction-free `SAVReceptionDialog` (no container border leakage onto labels, uncorrupted tab titles, non-clipping table headers, empty optional fields with placeholders, 1-step Bon Rouge auto-selection) and emoji-free `SAVWorkspaceTab` tabs/KPIs.
- **`test_global_and_bureaux_clean_theme.py`**:
  - *Scope*: Verifies the SAV-style flat, underline, emoji-free visual overhaul across `ui/styles.qss`, `ui/main_window.py` sub-tabs, `ApplianceWorkflowTab`, `CashierDeskWidget`, `DispatchDeskWidget`, `SerialBatchRegistryWidget`, `BonRetourDialog`, `DashboardTab`, `WasteAnalysisTab`, `KPICardsSection`, `AiAnalyticsTab`, and `SYSTEM_PERMISSIONS`.
- **`test_stock_actuel_ref_and_quick_add.py`**:
  - *Scope*: Verifies that `BatchesTab` (`Stock Actuel`) displays the `Réf` column (`col 24`) with `All_Refs` tooltip and supports filtering by `Réf`, that `QuickAddDialog` provides a product-linked `Réf` selector (`cb_ref`) with a `+` button (`btn_add_ref`) to add a new reference to the selected product and pre-fills `Ref_Code` on edit, and that `InventoryBatchManager` persists `Ref_Code` on add/update.
- **`test_quick_add_ref_and_optional_bl.py`**:
  - *Scope*: Verifies Task #6 deliverables: `QuickAddDialog` product selector displays `Réf` alongside product name with case-insensitive `MatchContains` filtering, provides optional `N° BL` (`inp_bl_number`) input with edit pre-fill, and `InventoryBatchManager.add_direct_batch` persists `BL_Number`.
- **`test_stock_actuel_simplified.py`**:
  - *Scope*: Verifies Task #5 deliverables: `BatchesTab` (`Stock Actuel`) hides `Prix U. HT`, `Date Exp.`, and `Automate` columns/filters while renaming `Prix U. TTC` to `Prix d'Achat` (preserved across `apply_role_permissions`), `QuickAddDialog` hides Expiry Date and TVA fields (defaulting to `None` / `0%`), and `ModifySalesPricesDialog` hides `TVA Vente`.
- **`test_document_code_generator.py`**:
  - *Scope*: Verifies compact sequential document & barcode allocation (`<PREFIX>-<YY><SEQ:05d>`), ignoring legacy `YYYYMMDD-NNNNN` entries, burst collision freedom, MySQL `1062` retry handling in `BondLifecycleManager`, paired `SAV`/`BREP` allocation and dash-tolerant Bon Rouge lookup in `SAVWorkflowManager`, and `TR-*`/`TRF-*`/`DCH-*` sequencing in `TreasuryManager` & `DechargeManager`.
- **`test_reception_br_barcode_allocation.py`**:
  - *Scope*: Verifies BR-scoped reception barcode allocation (`BR<BR_ID>-<NNN>` independent of `PO_ID`), atomic uniqueness validation across locations in `ReceptionLogManager._allocate_reception_barcode` and `add_reception_line`, multi-line `process_full_reception`, `InventoryBatchManager.get_next_reception_barcode`, and `ReceptionDialog.generate_internal_barcode`.
- **`test_reception_direct_bl.py`**:
  - *Scope*: Verifies Task #4 deliverables: `ReceptionHistoryTab` provides `+ Nouveau BL Direct` to open `ReceptionDialog` without a purchase order (`PO_ID=None`), displays `Direct (Sans BC)` for direct receptions, and `ReceptionDialog` validates/persists direct supplier selection (`cb_supplier`) and generates barcodes cleanly with `PO_ID=None`.
- **`test_reception_bon_remise_and_product_ref.py`**:
  - *Scope*: Verifies Task #3 deliverables: product selector displays `Réf` alongside product name with case-insensitive `MatchContains` filtering, per-item `Remise` (`%` and `DZD`), bon-level `Remise Bon` (`%` and `DZD`) live recalculation and persistence via `ReceptionLogManager.update_bon_discount` and `_recalculate_reception_totals`.
- **`test_reception_dialog_color_support.py`**:
  - *Scope*: Verifies Task #5 deliverables: in Achats & Entrées -> Bon de Réceptions -> `ReceptionDialog`, full product color finish support (`cb_color`, `lbl_color_swatch`, 'Couleur' column in `table_items`), automatic pre-selection from Master Data, and database persistence in `ReceptionLogManager` (`add_reception_line`, `update_reception_line`, `process_full_reception`, and `get_reception_full_details`).
- **[`test_debts_management.py`](file:///home/pluto/projects/StockLamPlus/test/test_debts_management.py)**:
  - *Scope*: Verifies client balance calculation audits, FIFO settlement distribution of global payments, free downpayments (*acomptes libres*), `nav_debts` navigation permissions, autocomplete client dropdowns (`SearchableClientComboBox`), and debt UI dialog ergonomics (`ClientStatementDialog`, non-modal `TransactionDetailsDialog`).
- **[`test_billing_unit_price_ttc.py`](file:///home/pluto/projects/StockLamPlus/test/test_billing_unit_price_ttc.py)**:
  - *Scope*: Tests automatic unit acquisition price calculation (TTC) for transfer line items and delivery notes (`get_batch_unit_price_ttc`), tax/discount overrides, and dynamic fallback calculations.
- **[`test_wholesale_refactoring.py`](file:///home/pluto/projects/StockLamPlus/test/test_wholesale_refactoring.py)**:
  - *Scope*: Verifies accounting segregation ensuring quotes (*Devis*) and draft sales orders (*Bon de Commande*) are strictly excluded from client ledger debt totals, and validates dynamic B2B pricing tier selection.
- **[`test_wholesale_b2b_features.py`](file:///home/pluto/projects/StockLamPlus/test/test_wholesale_b2b_features.py)**:
  - *Scope*: Validates wholesale document sequential numbering, multi-tier volume discounts, and credit limit ceilings.

### 2.3. Inventory Management, Batch Allocation & Unit Conversion
- **[`test_inventory_count_manager.py`](file:///home/pluto/projects/StockLamPlus/test/test_inventory_count_manager.py)**:
  - *Scope*: Validates physical inventory counting session lifecycles, discrepancy detection, theoretical vs. physical stock adjustments, and frozen inventory auditing.
- **[`test_lot_split_dialog.py`](file:///home/pluto/projects/StockLamPlus/test/test_lot_split_dialog.py)**:
  - *Scope*: Unit tests for the multi-lot allocation modal (`MultiLotSelectionDialog`), ensuring solid opaque dialog background, dynamic vertical sizing, FIFO pre-allocation, spinbox padding, and F10 validation hotkeys.
- **[`test_wholesale_retail_migration.py`](file:///home/pluto/projects/StockLamPlus/test/test_wholesale_retail_migration.py)**:
  - *Scope*: Verifies idempotent DDL migration scripts for unified depot/shelf inventory structures, location visibility flags (`Private` vs. `Public`), and parent-child batch links.

### 2.4. POS, UI Components & Peripheral Integration
- **[`test_inventory_mobile_api.py`](file:///home/pluto/projects/StockLamPlus/test/test_inventory_mobile_api.py)**:
  - *Scope*: Integration tests for the mobile Flutter REST backend (authentication, batch lookups, offline barcode sync, internal movement requests).
- **[`test_inventory_count_ui.py`](file:///home/pluto/projects/StockLamPlus/test/test_inventory_count_ui.py)**:
  - *Scope*: Qt GUI test cases for inventory count sessions, table filtering, and batch reconciliation.
- **[`test_touch_keypad_support.py`](file:///home/pluto/projects/StockLamPlus/test/test_touch_keypad_support.py)**:
  - *Scope*: Tests the shared on-screen touch virtual keypad (`TouchKeypadDialog`), tactile numeric inputs, and POS checkout ergonomics.
- **[`test_wholesale_ui_improvements.py`](file:///home/pluto/projects/StockLamPlus/test/test_wholesale_ui_improvements.py)**:
  - *Scope*: Tests the redesigned B2B sales tab (`WholesaleSalesTab`), direct barcode search bar, fluid horizontal table scrolling, and pricing alert dialogs.
- **[`test_sales_history_widget.py`](file:///home/pluto/projects/StockLamPlus/test/test_sales_history_widget.py)**:
  - *Scope*: Validates sales history lazy-loading on scroll, KPI summary bar calculations (transaction counts, purchase cost, turnover, gross margin), and unified bottom action bars.
- **[`test_ui_formatting.py`](file:///home/pluto/projects/StockLamPlus/test/test_ui_formatting.py)**:
  - *Scope*: Tests currency and numeric formatting utilities (thousands space separation, decimal commas, quantity rounding).
- **[`test_navigation_permissions.py`](file:///home/pluto/projects/StockLamPlus/test/test_navigation_permissions.py)**:
  - *Scope*: Tests role-based sidebar and action bar permissions (`nav_pos`, `nav_sales`, `nav_debts`, `nav_inventory`).
- **[`test_receipt_config.py`](file:///home/pluto/projects/StockLamPlus/test/test_receipt_config.py)**:
  - *Scope*: Tests receipt printer layout, paper size configurations (80mm vs. 58mm thermal), and receipt header/footer templates.
- **[`test_theme_and_settings_fixes.py`](file:///home/pluto/projects/StockLamPlus/test/test_theme_and_settings_fixes.py)**:
  - *Scope*: Verifies separation of settings tabs (Experimental Laboratory vs. Auto Backup) and visual alignment fixes.
- **[`test_local_settings.py`](file:///home/pluto/projects/StockLamPlus/test/test_local_settings.py)**:
  - *Scope*: Tests local client preference persistence and workstation device configurations.
- **[`test_pos_terminal_manager.py`](file:///home/pluto/projects/StockLamPlus/test/test_pos_terminal_manager.py)**:
  - *Scope*: Validates POS workstation binding, cash drawer port communication, and terminal licensing.
- **[`test_history_widget.py`](file:///home/pluto/projects/StockLamPlus/test/test_history_widget.py)**:
  - *Scope*: Tests audit trail history logging and user action tracking.

---

## 3. Step-by-Step Test Execution Instructions

### 3.1. Environment Setup
Activate the certified Python environment:
```bash
source /home/pluto/Desktop/venv/ai/bin/activate
cd /home/pluto/projects/StockLamPlus
```

### 3.2. Running Full Test Suite
To run all automated test suites with standard verbosity:
```bash
pytest -v
```

### 3.3. Running Specialized Validation Suites
To run specific domain test suites:

- **Appliance Concurrency & Race Tests**:
  ```bash
  pytest -v test/test_serial_uniqueness_and_concurrency.py
  ```
- **Financial & Cashier Isolation Tests**:
  ```bash
  pytest -v test/test_financial_isolation_and_bon_credit.py
  ```
- **Hardware Multi-Scanner HID Stress Tests**:
  ```bash
  pytest -v test/test_multiscanner_hid_concurrency.py
  ```
- **Debts & Accounting Reconciliation Tests**:
  ```bash
  pytest -v test/test_debts_management.py
  ```
- **Mobile Inventory API Integration Tests**:
  ```bash
  pytest -v test/test_inventory_mobile_api.py
  ```

---

## 4. Critical Edge Cases, Validation Boundaries & Dependencies

1. **Pessimistic Concurrency Invariant**:
   - In multi-desk dispatch environments, rows in `Product_Serials` must be selected with `FOR UPDATE`.
   - When a collision occurs, the secondary desk must receive a clean `StateCollisionException` and never complete a duplicate exit voucher.
2. **Strict Cash Drawer Isolation Firewall**:
   - Customer returns (`Bon de Retour`) and irreparable SAV defect settlements (`Versement Virtuel`) must update `Client_Wallets` exclusively.
   - Physical cash drawers (`POS_Cash_Sessions`) must experience $\Delta \text{Till\_Balance} \equiv 0.00\text{ DA}$.
3. **Hardware Keystroke Interleaving**:
   - USB barcode scanners sharing a single workstation must be decoupled via OS RawInput/HID handle separation.
   - Keystrokes must be buffered in device-isolated queues to prevent garbled barcodes.
4. **Administrative Dual-Custody Approval**:
   - `Bon Crédit` term sales require cryptographic bcrypt verification of manager credentials and hard checks against client credit limits.

---

## 5. Maintenance Mandate
This `README.md` must be dynamically updated whenever new test modules, fixtures, or verification scripts are introduced. All documentation must strictly adhere to the English language requirement.
