# -*- coding: utf-8 -*-
"""
test/test_reception_comprehensive.py
====================================
Regression tests verifying Bon de Réception across DB manager, ReceptionDialog UI/logic,
and ReceptionHistoryTab:
1. ReceptionLogManager opens buffered cursors, drains SHOW COLUMNS / GET_LOCK / RELEASE_LOCK via fetchall(),
   normalizes empty Invoice/BL refs to None in update_reception_header_info, resolves default Location_ID
   and Master Data Barcode, and returns Barcode/Primary_Ref/Color_Finish in details & summary queries.
2. ReceptionDialog fits cleanly with FlowLayout header/financial/action bars, ScrollBarAlwaysOff,
   wide QDateEdit (>=128px) in Arabic RTL, displays both Ref and Barcode in cb_product, and supports
   barcode scanning via Enter (_on_product_barcode_entered).
3. ReceptionHistoryTab widens date pickers (>=128px) and prefers get_reception_full_details when editing.
"""

import os
import sys
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PYTEST_CURRENT_TEST"] = "1"

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database.reception_log_manager import ReceptionLogManager
from i18n import get_translator
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.inventory.tabs_batches import BatchesTab
from ui.widgets.procurement.reception_dialog.reception_dialog import ReceptionDialog
from ui.widgets.procurement.reception_history_tab import ReceptionHistoryTab


class _FakeConn:
    def __init__(self, cursor):
        self._cursor = cursor
        self.cursor_kwargs = []
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def cursor(self, **kwargs):
        self.cursor_kwargs.append(kwargs)
        return self._cursor

    def start_transaction(self):
        pass

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class TestReceptionComprehensive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls._prev_lang = get_translator().current_language

    @classmethod
    def tearDownClass(cls):
        get_translator().set_language(cls._prev_lang)

    def _make_mock_db(self, fetchall_side_effect=None, fetchone_side_effect=None):
        cursor = MagicMock()
        cursor.lastrowid = 101
        if fetchall_side_effect is not None:
            cursor.fetchall.side_effect = fetchall_side_effect
        else:
            cursor.fetchall.return_value = []
        if fetchone_side_effect is not None:
            cursor.fetchone.side_effect = fetchone_side_effect
        else:
            cursor.fetchone.return_value = None

        conn = _FakeConn(cursor)
        db = MagicMock()
        db.get_raw_connection.return_value = conn

        @contextmanager
        def _ctx():
            yield conn

        db.get_db_connection.side_effect = _ctx
        return db, conn, cursor

    def test_manager_uses_buffered_cursors_and_drains_lock_and_show_columns(self):
        db, conn, cursor = self._make_mock_db(
            fetchall_side_effect=[
                [(1,)],            # GET_LOCK
                [(1,)],            # RELEASE_LOCK
            ]
        )
        mgr = ReceptionLogManager(db)
        cur = mgr._get_cursor(conn, dictionary=True)
        self.assertIs(cur, cursor)
        self.assertEqual(conn.cursor_kwargs[-1], {"dictionary": True, "buffered": True})

        mgr._acquire_barcode_generation_lock(cursor)
        mgr._release_barcode_generation_lock(cursor)
        self.assertEqual(cursor.fetchall.call_count, 2)
        cursor.fetchone.assert_not_called()

        # Verify _ensure_bon_discount_columns and _ensure_ref_code_column drain via fetchall
        cursor2 = MagicMock()
        cursor2.fetchall.side_effect = [
            [{"Field": "Bon_Discount_Value"}],
            [{"Field": "Bon_Discount_Type"}],
            [{"Field": "Ref_Code"}],
        ]
        self.assertTrue(mgr._ensure_bon_discount_columns(cursor2))
        self.assertTrue(mgr._ensure_ref_code_column(cursor2))
        self.assertEqual(cursor2.fetchall.call_count, 3)
        cursor2.fetchone.assert_not_called()

    def test_update_reception_header_info_normalizes_empty_refs_to_none(self):
        db, conn, cursor = self._make_mock_db()
        mgr = ReceptionLogManager(db)

        ok = mgr.update_reception_header_info(
            12,
            {"Supplier_ID": 3, "Supplier_Invoice_Ref": "  ", "Supplier_BL_Ref": "BL-77"},
        )
        self.assertTrue(ok)
        self.assertTrue(conn.committed)
        _, params = cursor.execute.call_args[0]
        self.assertEqual(params, (3, None, "BL-77", 12))

    def test_add_reception_line_resolves_default_location_and_master_barcode(self):
        db, conn, cursor = self._make_mock_db(
            fetchall_side_effect=[
                [(1,)],                         # GET_LOCK
                [{"Field": "Ref_Code"}],        # _ensure_ref_code_column
                [(1,)],                         # RELEASE_LOCK
            ]
        )
        mgr = ReceptionLogManager(db)
        mgr._resolve_default_location_id = MagicMock(return_value=7)
        mgr._resolve_product_barcode = MagicMock(return_value="383467")
        mgr.stock_movement_log = MagicMock()

        line = {
            "BR_ID": 10,
            "PO_ID": None,
            "Product_ID": 55,
            "Location_ID": None,
            "Quantity_Initial": 4,
            "Quantity_Current": 4,
            "Unit_Price_Received": 12000.0,
            "Selling_Price_HT": 15000.0,
            "Ref_Code": "REF-X",
            "Lot_Number": "LOT-AUTO",
            "Created_By": 1,
        }
        ok, _ = mgr.add_reception_line(line)
        self.assertTrue(ok)
        self.assertTrue(conn.committed)
        self.assertEqual(line["Location_ID"], 7)
        self.assertEqual(line["Internal_Barcode"], "383467")
        self.assertEqual(conn.cursor_kwargs[0], {"buffered": True})

    def test_summary_and_full_details_queries_include_product_barcode(self):
        db, _, cursor = self._make_mock_db(
            fetchall_side_effect=[
                [{"Field": "Ref_Code"}],
                [{"Batch_ID": 1, "Barcode": "226151"}],
                [{"Field": "Ref_Code"}],
                [{"Batch_ID": 1, "Barcode": "226151"}],
            ],
            fetchone_side_effect=[
                {"BR_ID": 5, "Supplier_Name": "Fournisseur Test"},
                {"BR_ID": 5, "Supplier_Name": "Fournisseur Test"},
            ],
        )
        mgr = ReceptionLogManager(db)
        summary = mgr.get_reception_summary(5)
        details = mgr.get_reception_full_details(5)

        self.assertEqual(summary["Batches"][0]["Barcode"], "226151")
        self.assertEqual(details["Batches"][0]["Barcode"], "226151")
        executed_sql = "\n".join(call.args[0] for call in cursor.execute.call_args_list)
        self.assertIn("p.Barcode", executed_sql)

    def test_dialog_rtl_layout_date_width_and_barcode_scanning(self):
        get_translator().set_language("ar")
        mock_mgr = MagicMock()
        mock_mgr.products.get_all_products.return_value = [
            {
                "Product_ID": 10,
                "Product_Name": "Stream TV 55",
                "Manuf_Name": "stream",
                "Manuf_Cat_No": "STV-55",
                "Primary_Ref": "STV-55",
                "Barcode": "383467",
                "Stock_Unit": "U",
                "Default_Selling_Price_HT": 42000.0,
            },
            {
                "Product_ID": 11,
                "Product_Name": "Clim 12000",
                "Manuf_Name": "Cristor",
                "Barcode": "226151",
                "Stock_Unit": "U",
                "Default_Selling_Price_HT": 55000.0,
            },
        ]
        mock_mgr.suppliers.get_all_suppliers.return_value = [
            {"Supplier_ID": 3, "Supplier_Name": "ets kenioua"}
        ]
        mock_mgr.locations.get_all_locations_flat.return_value = [
            {"Location_ID": 1, "Location_Name": "Principal"}
        ]

        dlg = ReceptionDialog(
            po_data={"PO_ID": None, "Supplier_ID": None, "Supplier_Name": None},
            locations_list=[{"Location_ID": 1, "Location_Name": "Principal"}],
            location_manager=mock_mgr.locations,
            manager=mock_mgr,
            printer_manager=MagicMock(),
        )

        try:
            self.assertEqual(dlg.layoutDirection(), Qt.RightToLeft)
            self.assertGreaterEqual(dlg.reception_date.minimumWidth(), 128)
            self.assertEqual(dlg.scroll_area.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
            self.assertGreaterEqual(dlg.table_items.minimumHeight(), 210)
            self.assertFalse(dlg.table_items.verticalHeader().isVisible())

            # Top header bar, financial summary bar, and action bar wrap cleanly
            flow_layouts = dlg.form_widget.findChildren(FlowLayout)
            self.assertGreaterEqual(len(flow_layouts), 4)

            # cb_product text contains both Ref and Master Barcode when both exist
            item1_text = dlg.cb_product.itemText(1)
            self.assertIn("STV-55", item1_text)
            self.assertIn("383467", item1_text)

            # Scanning barcode + pressing Enter selects product and sets default selling price
            dlg.cb_product.setEditText("226151")
            dlg._on_product_barcode_entered()
            self.assertEqual(dlg.cb_product.currentIndex(), 2)
            self.assertAlmostEqual(dlg.inp_sell_price.value(), 55000.0, places=2)
        finally:
            dlg.deleteLater()
            self.app.processEvents()

    def test_dialog_loads_barcode_fallback_and_history_tab_edit_prefers_full_details(self):
        get_translator().set_language("ar")
        mock_mgr = MagicMock()
        mock_mgr.products.get_all_products.return_value = [
            {"Product_ID": 10, "Product_Name": "Produit A", "Barcode": "938836", "Stock_Unit": "U"}
        ]
        mock_mgr.locations.get_all_locations_flat.return_value = [
            {"Location_ID": 1, "Location_Name": "Principal"}
        ]
        mock_mgr.suppliers.get_all_suppliers.return_value = [
            {"Supplier_ID": 1, "Supplier_Name": "Fournisseur A"}
        ]
        mock_mgr.po.get_full_order_details.return_value = None
        mock_mgr.reception.get_all_receptions.return_value = [
            {
                "BR_ID": 44,
                "Supplier_Invoice_Ref": "FAC-44",
                "Supplier_Name": "Fournisseur A",
                "Supplier_ID": 1,
                "Reception_Date": "2026-12-08",
                "Invoice_Total_HT": 1000.0,
                "Invoice_Total_TVA": 0.0,
                "Invoice_Total_TTC": 1000.0,
                "PO_ID": None,
            }
        ]
        full_details = {
            "Header": {
                "BR_ID": 44,
                "Supplier_ID": 1,
                "Supplier_Name": "Fournisseur A",
                "Supplier_Invoice_Ref": "FAC-44",
                "Reception_Date": "2026-12-08",
                "Bon_Discount_Value": 0.0,
                "Bon_Discount_Type": "%",
            },
            "Batches": [
                {
                    "Batch_ID": 9,
                    "Product_ID": 10,
                    "Product_Name": "Produit A",
                    "Location_ID": 1,
                    "Location_Name": "Principal",
                    "Quantity_Initial": 5,
                    "Unit_Price_Received": 200.0,
                    "Selling_Price_HT": 300.0,
                    "Tax_Rate_Percent": 0.0,
                    "Discount_Percent": 0.0,
                    "Internal_Barcode": "",
                    "Barcode": "938836",
                    "Stock_Unit": "U",
                }
            ],
        }
        mock_mgr.reception.get_reception_full_details.return_value = full_details

        tab = ReceptionHistoryTab(mock_mgr)
        try:
            self.assertGreaterEqual(tab.date_from.minimumWidth(), 128)
            self.assertGreaterEqual(tab.date_to.minimumWidth(), 128)
            self.assertEqual(tab.table.rowCount(), 1)
            tab.table.setCurrentCell(0, 0)

            with patch(
                "ui.widgets.procurement.reception_history_tab.ReceptionDialog"
            ) as mock_dlg_cls, patch.object(
                QMessageBox, "warning", side_effect=AssertionError("Unexpected QMessageBox.warning")
            ), patch.object(
                QMessageBox, "critical", side_effect=AssertionError("Unexpected QMessageBox.critical")
            ):
                mock_dlg_cls.return_value.exec.return_value = 0
                tab.edit_reception()
                mock_mgr.reception.get_reception_full_details.assert_called_once_with(44)
                mock_mgr.reception.get_reception_summary.assert_not_called()

            dlg = ReceptionDialog(
                po_data={"PO_ID": None, "Supplier_ID": 1, "Supplier_Name": "Fournisseur A"},
                locations_list=[{"Location_ID": 1, "Location_Name": "Principal"}],
                location_manager=mock_mgr.locations,
                manager=mock_mgr,
                printer_manager=MagicMock(),
                edit_mode=True,
                reception_data=full_details,
            )
            try:
                self.assertEqual(dlg.table_items.item(0, 2).text(), "938836")
            finally:
                dlg.deleteLater()
        finally:
            tab.deleteLater()
            self.app.processEvents()

    def test_get_receptions_for_product_and_history_tab_filter_banner(self):
        expected_rows = [
            {
                "BR_ID": 91,
                "Supplier_Invoice_Ref": "FAC-91",
                "Supplier_Name": "ets kenioua",
                "Supplier_ID": 5,
                "Reception_Date": "2024-05-10",
                "Invoice_Total_HT": 60000.0,
                "Invoice_Total_TVA": 0.0,
                "Invoice_Total_TTC": 60000.0,
                "PO_ID": 261,
            }
        ]
        db, _, cursor = self._make_mock_db(fetchall_side_effect=[expected_rows])
        mgr = ReceptionLogManager(db)
        rows = mgr.get_receptions_for_product(77)
        self.assertEqual(rows, expected_rows)
        sql, params = cursor.execute.call_args[0]
        self.assertIn("ib.Product_ID = %s", sql)
        self.assertEqual(params, (77,))

        get_translator().set_language("ar")
        mock_dm = MagicMock()
        mock_dm.suppliers.get_all_suppliers.return_value = []
        mock_dm.reception.get_all_receptions.return_value = []
        mock_dm.reception.get_receptions_for_product.return_value = expected_rows

        tab = ReceptionHistoryTab(mock_dm)
        try:
            self.assertFalse(tab.product_filter_bar.isVisible())
            tab.show_history_for_product(77, "stream65")
            self.assertEqual(tab._product_filter_id, 77)
            self.assertFalse(tab.product_filter_bar.isHidden())
            self.assertIn("stream65", tab.lbl_product_filter.text())
            self.assertEqual(tab.table.rowCount(), 1)
            mock_dm.reception.get_receptions_for_product.assert_called_with(77)

            tab.clear_product_filter()
            self.assertIsNone(tab._product_filter_id)
            self.assertTrue(tab.product_filter_bar.isHidden())
            self.assertEqual(tab.table.rowCount(), 0)
        finally:
            tab.deleteLater()
            self.app.processEvents()

    def test_stock_actuel_groups_same_product_and_supplier_and_navigates_to_product_receptions(self):
        get_translator().set_language("ar")
        mock_dm = MagicMock()
        mock_dm.families.get_all_families.return_value = []
        mock_dm.manufacturers.get_all_manufacturers.return_value = []
        mock_dm.automates.get_all_automates.return_value = []
        mock_dm.suppliers.get_all_suppliers.return_value = []
        mock_dm.locations.get_all_locations_flat.return_value = []
        mock_dm.batches.get_all_batches_with_details.return_value = [
            {
                "Batch_ID": 101,
                "Product_ID": 2,
                "Product_Name": "stream65",
                "Supplier_ID": 5,
                "Supplier_Name": "ets kenioua",
                "PO_ID": 261,
                "BR_ID": 91,
                "Barcode": "383467",
                "Internal_Barcode": "383467",
                "Quantity_Current": 2,
                "Available_Qty": 0,
                "Theoretical_Reserved_Qty": 2,
                "Unit_Price_Received": 20000.0,
                "Tax_Rate_Percent": 0.0,
                "Discount_Percent": 0.0,
                "Selling_Price_HT": 25000.0,
                "Date_Received": "2026-12-08 10:00:00",
            },
            {
                "Batch_ID": 102,
                "Product_ID": 2,
                "Product_Name": "stream65",
                "Supplier_ID": 5,
                "Supplier_Name": "ets kenioua",
                "PO_ID": 263,
                "BR_ID": 95,
                "Barcode": "383467",
                "Internal_Barcode": "383467",
                "Quantity_Current": 1,
                "Available_Qty": 1,
                "Theoretical_Reserved_Qty": 0,
                "Unit_Price_Received": 30000.0,
                "Tax_Rate_Percent": 0.0,
                "Discount_Percent": 0.0,
                "Selling_Price_HT": 35000.0,
                "Date_Received": "2026-12-08 11:00:00",
            },
            {
                "Batch_ID": 103,
                "Product_ID": 2,
                "Product_Name": "stream65",
                "Supplier_ID": 8,
                "Supplier_Name": "FOURN",
                "PO_ID": 262,
                "BR_ID": 92,
                "Barcode": "383467",
                "Internal_Barcode": "383467",
                "Quantity_Current": 3,
                "Available_Qty": 2,
                "Theoretical_Reserved_Qty": 1,
                "Unit_Price_Received": 50000.0,
                "Tax_Rate_Percent": 0.0,
                "Discount_Percent": 0.0,
                "Selling_Price_HT": 60000.0,
                "Date_Received": "2026-12-08 10:30:00",
            },
        ]

        tab = BatchesTab(mock_dm)
        tab.current_user = {
            "User_ID": 1,
            "Role": "Admin",
            "Permissions": {"tab_proc_reception": True, "tab_inv_financials": True},
        }
        try:
            tab.load_data()
            # 3 raw batches -> 2 grouped rows: (stream65, ets kenioua) and (stream65, FOURN)
            self.assertEqual(tab.table.rowCount(), 2)
            self.assertEqual(len(tab.filtered_data), 2)

            by_sup = {row["Supplier_Name"]: row for row in tab.filtered_data}
            kenioua_row = by_sup["ets kenioua"]
            self.assertEqual(kenioua_row["Quantity_Current"], 3.0)
            self.assertEqual(kenioua_row["Available_Qty"], 1.0)
            self.assertAlmostEqual(kenioua_row["_Grouped_Total_Value_TTC"], 70000.0, places=2)
            self.assertEqual(kenioua_row["PO_ID"], "263, 261")
            self.assertEqual(by_sup["FOURN"]["Quantity_Current"], 3.0)

            # Context menu replaces exact view_reception with view_product_receptions
            from PySide6.QtWidgets import QMenu as _RealQMenu
            captured_actions = []

            class _NonBlockingMenu(_RealQMenu):
                def exec(self, *_args, **_kwargs):
                    captured_actions.extend(a.text() for a in self.actions() if a.text())
                    return None

            with patch("ui.widgets.inventory.tabs_batches._context_menu.QMenu", _NonBlockingMenu):
                tab.table.selectRow(0)
                idx_pos = tab.table.visualItemRect(tab.table.item(0, 0)).center()
                tab.show_context_menu(idx_pos)

            self.assertIn("عرض وصول الاستلام التي بها هذا المنتوج", captured_actions)
            self.assertNotIn("عرض وصل الاستلام", captured_actions)

            emitted = []
            tab.request_product_receptions.connect(lambda pid, pname: emitted.append((pid, pname)))
            tab.go_to_product_receptions(2, "stream65")
            self.assertEqual(emitted, [(2, "stream65")])
        finally:
            tab.deleteLater()
            self.app.processEvents()

    def test_master_data_tabs_omit_locations_and_waste_reasons(self):
        from ui.widgets.master_data.master_data_tabs import MasterDataTabs
        from ui.navigation_permissions import NAVIGATION_PERMISSION_FALLBACKS
        from ui.widgets.users.user_management_tab import SYSTEM_PERMISSIONS

        mock_dm = MagicMock()
        mock_dm.products.get_all_products.return_value = []
        mock_dm.families.get_all_families.return_value = []
        mock_dm.suppliers.get_all_suppliers.return_value = []
        mock_dm.manufacturers.get_all_manufacturers.return_value = []
        mock_dm.partners.get_all_partners.return_value = []
        mock_dm.decharge_types.get_all_types.return_value = []

        tabs = MasterDataTabs(mock_dm)
        try:
            self.assertFalse(hasattr(tabs, "tab_locations"))
            self.assertFalse(hasattr(tabs, "tab_waste"))
            self.assertNotIn("tab_data_locations", NAVIGATION_PERMISSION_FALLBACKS["nav_data"])
            self.assertNotIn("tab_data_waste_reasons", NAVIGATION_PERMISSION_FALLBACKS["nav_data"])
            md_perms = SYSTEM_PERMISSIONS["2. DONNEES_DE_BASE"]["perms"]
            self.assertNotIn("tab_data_locations", md_perms)
            self.assertNotIn("tab_data_waste_reasons", md_perms)
        finally:
            tabs.deleteLater()
            self.app.processEvents()

    def test_procurement_tab_standalone_without_purchase_orders(self):
        from ui.widgets.procurement.procurement_tabs import ProcurementTab
        from ui.navigation_permissions import NAVIGATION_PERMISSION_FALLBACKS
        from ui.widgets.users.user_management_tab import SYSTEM_PERMISSIONS

        mock_dm = MagicMock()
        mock_dm.suppliers.get_all_suppliers.return_value = []
        mock_dm.reception.get_all_receptions.return_value = []
        mock_dm.credit_notes.get_all_credit_notes.return_value = []

        proc = ProcurementTab(mock_dm)
        try:
            self.assertFalse(hasattr(proc, "po_tab"))
            self.assertFalse(hasattr(proc, "rec_tab"))
            self.assertTrue(hasattr(proc, "history_tab"))
            self.assertTrue(proc.history_tab.table.isColumnHidden(8))
            self.assertNotIn("tab_proc_po", NAVIGATION_PERMISSION_FALLBACKS["nav_procurement"])
            self.assertNotIn("tab_proc_po", SYSTEM_PERMISSIONS["3. ACHATS"]["perms"])
        finally:
            proc.deleteLater()
            self.app.processEvents()

    def test_dashboard_omits_removed_statistics_tabs(self):
        from ui.widgets.dashboard.dashboard_view import DashboardTab
        from ui.navigation_permissions import NAVIGATION_PERMISSION_FALLBACKS
        from ui.widgets.users.user_management_tab import SYSTEM_PERMISSIONS

        mock_dm = MagicMock()
        mock_dm.stats.get_kpi_summary.return_value = {}
        mock_dm.stats.get_detailed_consumption_report.return_value = []
        mock_dm.stats.get_consumption_trend.return_value = []
        mock_dm.stats.get_reception_trend.return_value = []
        mock_dm.stats.get_active_alerts.return_value = []

        dash = DashboardTab(mock_dm)
        try:
            for removed_attr in (
                "page_family_reception",
                "page_consumption",
                "page_valuation",
                "page_waste",
            ):
                self.assertFalse(hasattr(dash, removed_attr))
            for kept_attr in ("page_overview", "page_monthly_profit", "page_alerts"):
                self.assertTrue(hasattr(dash, kept_attr))

            dash_perms = SYSTEM_PERMISSIONS["1. TABLEAU_DE_BORD"]["perms"]
            for perm_key in (
                "tab_dash_reception",
                "tab_dash_consumption",
                "tab_dash_valuation",
                "tab_dash_waste",
            ):
                self.assertNotIn(perm_key, dash_perms)
                self.assertNotIn(perm_key, NAVIGATION_PERMISSION_FALLBACKS["nav_dashboard"])
        finally:
            dash.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
