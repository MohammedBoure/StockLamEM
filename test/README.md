# Automated Test Suite (`test/`)

Unit, integration, UI regression, API, and hardware concurrency tests for **StockLamEM**.

## Running Tests

```powershell
pytest -q
pytest -q test/test_inventory_count_manager
```

> [!NOTE]
> Set `QT_QPA_PLATFORM=offscreen` when running Qt tests headless. Tests that connect to a live MySQL database should only be run against a dedicated test database.

## Test Modules & Packages (115 entries)

- **`__init__.py`**: Package marker.
- **`test_avoir_baridimob_no_double_charge.py`**: Regression tests for Scenario #17B: no double-charge when using Avoir with BaridiMob/Card/Cash.
- **`test_batch_reception_path_restriction.py`**: test/test_batch_reception_path_restriction.py
- **`test_bons_caisse_dynamic_and_clients_versement.py`**: Automated tests verifying:
- **`test_bureaux_caisse_ux_redesign.py`**: test/test_bureaux_caisse_ux_redesign.py
- **`test_bureaux_complete_ux_overhaul.py`**: Comprehensive verification suite for the Bureaux + 5-Module UX Overhaul (Phases 1–4):
- **`test_bureaux_new_barcode_system.py`**: Tests verifying all Bureaux (المكتب) sub-interfaces work with and display the new product barcode system.
- **`test_caisse_barcode_and_order_removal.py`**: test/test_caisse_barcode_and_order_removal.py
- **`test_caisse_bon_articles_and_fk_guard.py`**: test/test_caisse_bon_articles_and_fk_guard.py
- **`test_caisse_recent_bons_and_print.py`**: Comprehensive tests for Caisse recent bons query, per-type dedicated hub, and 1-click printing.
- **`test_caisse_task5_visual_payment_and_live_reste.py`**: test/test_caisse_task5_visual_payment_and_live_reste.py
- **`test_caisse_task6_versement_real_virtual_dialogs.py`**: test/test_caisse_task6_versement_real_virtual_dialogs.py
- **`test_cashier_desk_task3_enhancements.py`**: test/test_cashier_desk_task3_enhancements.py
- **`test_cashier_wallet_and_simplified_buttons.py`**: test/test_cashier_wallet_and_simplified_buttons.py
- **`test_client_activity_workspace.py`**: Comprehensive tests for ClientManager.get_client_bons_and_payments and ClientActivityWorkspace UI.
- **`test_client_ledger_no_double_count.py`**: Regression test: get_client_ledger must never double-count LEGACY_BACKFILL / POS_Sale_Payments.
- **`test_client_statement_ui_layout.py`**: Regression tests for ClientStatementDialog UI geometry, badge/button non-clipping,
- **`test_client_unique_code.py`**: test/test_client_unique_code.py
- **`test_clients_lazy_loading_and_navigation.py`**: test/test_clients_lazy_loading_and_navigation.py
- **`test_daily_caisse_cancelled_and_history.py`**: Regression tests for Scenario #22: Daily Caisse keeps cancelled cash inflows and matches Session History.
- **`test_dispatch_admin_force_exit.py`**: Tests for Sortie Magasin (Bureaux -> 3. Dispatch) Admin-Authorized Forced Physical Exit.
- **`test_document_code_generator.py`**: Unit tests verifying compact, collision-free sequential document & barcode codes:
- **`test_financial_isolation_and_bon_credit.py`**: test/test_financial_isolation_and_bon_credit.py
- **`test_fixes_fk1452_commandes_qtedispo.py`**: Regression tests for:
- **`test_fixes_reception_stock_mcp.py`**: Regression tests for ReceptionDialog ordering/edit/discount, BatchesTab filter refresh,
- **`test_global_and_bureaux_clean_theme.py`**: Regression tests verifying the SAV-style flat, underline, minimal UI overhaul across Bureaux and all workspaces.
- **`test_history_widget.py`**: Automated test module.
- **`test_i18n_settings_and_rtl.py`**: Tests for JSON-driven i18n, RTL switching, and full Settings UI localization.
- **`test_inventory_count_manager/`** (5 `.py` files): Unit tests for `database.inventory_count_manager`, split into focused modules (<= 1,000 lines each) with 67 total tests.
- **`test_inventory_mobile_api.py`**: Automated test module.
- **`test_inventory_product_details.py`**: Tests for Stock Actuel (BatchesTab) product details action, double-click, context menu, and BatchDetailsDialog.
- **`test_local_settings.py`**: Automated test module.
- **`test_mcp_control.py`**: End-to-end tests for StockLam's embedded MCP Control & Vision Server and Settings UI.
- **`test_mobile_order_sessions_api.py`**: End-to-end tests for Mobile Companion Order Desk Sessions API & Bridge.
- **`test_monthly_and_period_profit_decharges.py`**: Unit tests for Décharges deduction in Monthly & Period Profit reports
- **`test_multi_ccp_tpe_accounts.py`**: Regression suite for Multi-CCP & Multi-TPE separate tracking across
- **`test_multiscanner_hid_concurrency.py`**: test/test_multiscanner_hid_concurrency.py
- **`test_navbar_short_names.py`**: test/test_navbar_short_names.py
- **`test_navbar_versement_paiement_livraison.py`**: Tests verifying Versement and Paiement Livraison sidebar entries and permissions.
- **`test_navigation_permissions.py`**: Automated test module.
- **`test_no_fake_or_unregistered_ui_data.py`**: test/test_no_fake_or_unregistered_ui_data.py
- **`test_no_oversell_reservation.py`**: Regression tests for Scenario #21: strictly block overselling / negative available stock.
- **`test_order_desk_available_only_filter.py`**: test/test_order_desk_available_only_filter.py
- **`test_order_desk_bon_forwarding.py`**: End-to-end verification tests ensuring creating Bons in OrderDeskWidget (واجهة الطلب):
- **`test_order_desk_cart_table_and_remove_item.py`**: test/test_order_desk_cart_table_and_remove_item.py
- **`test_order_desk_decontainerization_task7.py`**: test/test_order_desk_decontainerization_task7.py
- **`test_order_desk_filter_bar_simplification.py`**: test/test_order_desk_filter_bar_simplification.py
- **`test_order_desk_filter_vibrancy_and_colors.py`**: test/test_order_desk_filter_vibrancy_and_colors.py
- **`test_order_desk_filters_like_stock_actuel.py`**: test/test_order_desk_filters_like_stock_actuel.py
- **`test_order_desk_horizontal_scroll.py`**: test/test_order_desk_horizontal_scroll.py
- **`test_order_desk_inline_edit_session.py`**: test/test_order_desk_inline_edit_session.py
- **`test_order_desk_layout_overhaul.py`**: Regression tests for the redesigned Order Desk layout architecture,
- **`test_order_desk_manual_cart_price.py`**: test/test_order_desk_manual_cart_price.py
- **`test_order_desk_payment_labels.py`**: test/test_order_desk_payment_labels.py
- **`test_order_desk_price_column_and_add_button.py`**: test/test_order_desk_price_column_and_add_button.py
- **`test_order_desk_price_dropdown_menu.py`**: test/test_order_desk_price_dropdown_menu.py
- **`test_order_desk_redesign_task1.py`**: test/test_order_desk_redesign_task1.py
- **`test_order_desk_ref_and_stock_only.py`**: test/test_order_desk_ref_and_stock_only.py
- **`test_order_desk_scanner_sessions.py`**: test/test_order_desk_scanner_sessions.py
- **`test_order_desk_session_bar_compact.py`**: test/test_order_desk_session_bar_compact.py
- **`test_order_desk_session_client_popup.py`**: test/test_order_desk_session_client_popup.py
- **`test_order_desk_session_close_button_radical_fix.py`**: test/test_order_desk_session_close_button_radical_fix.py
- **`test_order_desk_stock_actuel_theme.py`**: test/test_order_desk_stock_actuel_theme.py
- **`test_order_desk_task1_enhancements.py`**: test/test_order_desk_task1_enhancements.py
- **`test_order_desk_task2_flaw_fixes.py`**: test/test_order_desk_task2_flaw_fixes.py
- **`test_order_desk_task2_ui_fixes.py`**: test/test_order_desk_task2_ui_fixes.py
- **`test_order_desk_versement_and_shipping_dialog.py`**: test/test_order_desk_versement_and_shipping_dialog.py
- **`test_paiement_livraison_tab.py`**: Tests for Task #8: Standalone Paiement Livraison management workspace and COD payment lifecycle.
- **`test_pdf_a4_a5_bilingual_settings.py`**: Comprehensive tests for:
- **`test_pl_treasury_dispatch_return_fixes.py`**: Automated test module.
- **`test_po_dialog_rtl_and_headers.py`**: Tests for PurchaseOrderDialog RTL layout, Arabic table headers, and barcode search.
- **`test_product_barcode_and_stock_actuel_columns.py`**: Tests for Master Data product barcodes, removal of BR/QuickAdd auto-barcodes, and Stock Actuel hidden columns.
- **`test_product_colors_and_bon_comptant.py`**: test/test_product_colors_and_bon_comptant.py
- **`test_product_references.py`**: test/test_product_references.py
- **`test_quick_add_color_assignment.py`**: test/test_quick_add_color_assignment.py
- **`test_quick_add_ref_and_optional_bl.py`**: test/test_quick_add_ref_and_optional_bl.py
- **`test_quick_add_virtual_po_and_br.py`**: Unit tests for Ajouter Rapide -> Virtual Reference PO per Supplier +
- **`test_receipt_config.py`**: Automated test module.
- **`test_reception_bon_remise_and_product_ref.py`**: test/test_reception_bon_remise_and_product_ref.py
- **`test_reception_br_barcode_allocation.py`**: Unit tests verifying Bon de Réception internal barcode allocation (`BR<BR_ID>-<NNN>`):
- **`test_reception_comprehensive.py`**: test/test_reception_comprehensive.py
- **`test_reception_dialog_color_support.py`**: test/test_reception_dialog_color_support.py
- **`test_reception_direct_bl.py`**: test/test_reception_direct_bl.py
- **`test_reception_no_lot_expiry_tva.py`**: test/test_reception_no_lot_expiry_tva.py
- **`test_reception_ref_and_optional_lot.py`**: Tests for Bon de Réception Réf selector + '+' button and optional Lot across product entry.
- **`test_remove_tracabilite_lots_tab.py`**: test/test_remove_tracabilite_lots_tab.py
- **`test_sav_reception_minimal_ui.py`**: Tests verifying minimalist, distraction-free SAVReceptionDialog and SAVWorkspaceTab UI.
- **`test_sav_workspace_tabs_and_navigation.py`**: test/test_sav_workspace_tabs_and_navigation.py
- **`test_serial_uniqueness_and_concurrency.py`**: test/test_serial_uniqueness_and_concurrency.py
- **`test_small_screens_and_products_cleanup.py`**: test/test_small_screens_and_products_cleanup.py
- **`test_split_family_and_products.py`**: Automated test module.
- **`test_stock_actuel_ref_and_quick_add.py`**: Targeted tests for Stock Actuel Réf column and QuickAddDialog Réf selector + '+' button.
- **`test_stock_actuel_simplified.py`**: test/test_stock_actuel_simplified.py
- **`test_stock_and_tracabilite_enforcement.py`**: test/test_stock_and_tracabilite_enforcement.py
- **`test_stock_direct_bon_retour.py`**: test/test_stock_direct_bon_retour.py
- **`test_stock_sortie_ajustement_admin_auth.py`**: test/test_stock_sortie_ajustement_admin_auth.py
- **`test_sync_target_pc_and_dispatch_ui.py`**: Tests for cross-PC sync signature, single-target Sortie basement PC, Dispatch action column fit, and backup readiness banner.
- **`test_task1_global_theme_and_sidebar.py`**: Regression tests for Task #1: Global Theme, Single Sidebar Toggle, CheckBox/Disabled States & Icon Contrast.
- **`test_task2_caisse_ui_hierarchy.py`**: Regression tests for Task #2: Caisse UI button hierarchy, clean hero card, equal quick-cash widths, and single refresh.
- **`test_task3_caisse_ux_workflows.py`**: Regression tests for Task #3: Caisse UX (Auto-focus, Enter/Esc, zero-due lock, confirmation, right-alignment).
- **`test_task4_order_desk_catalog_table.py`**: Regression tests for Task #4: Order Desk catalog table, right-aligned text pricing, resize modes, and empty state.
- **`test_task6_cross_screen_ux_consistency.py`**: Regression tests for Task #6: Cross-screen UI/UX consistency (Sortie Magasin, Versement, Stock & Magasin).
- **`test_theme_and_settings_fixes.py`**: Automated test module.
- **`test_tracabilite_unified_search_scan.py`**: Tests for Task #9: Unified Scan & Search input in Traçabilité (MovementHistoryTab).
- **`test_transporter_and_caisse_bon_conversion.py`**: Comprehensive tests for:
- **`test_treasury_workspace.py`**: Comprehensive tests for the Trésorerie (Page 19) feature:
- **`test_ui_consistency_overhaul.py`**: Regression tests verifying the comprehensive StockLam UI consistency overhaul.
- **`test_ui_formatting.py`**: Automated test module.
- **`test_user_management_appliance_and_sav_permissions.py`**: Unit and integration tests for the simplified User Permissions System (Sidebar + Internal Tabs only).
- **`test_ux_fixes_bons_clients_order.py`**: Regression tests for UX fixes across BonUnifiedDetailDialog, BonsHub/Workspace, ClientsTab, and OrderDeskWidget.
- **`test_versement_dialogs_design_rtl.py`**: UI & RTL geometry regression tests for Versement dialogs:
- **`test_versement_management_tab.py`**: Tests for Task #7: Standalone Versement management workspace and backend methods.
- **`test_versement_products_edit_ui_fixes.py`**: UI Design & Layout Verification for Versement Products Editor (`BonProductsEditDialog`),
- **`test_wholesale_b2b_features.py`**: Automated test module.
- **`test_wholesale_retail_migration.py`**: Automated test module.
- **`test_workflow_five_interfaces_integration.py`**: test/test_workflow_five_interfaces_integration.py
