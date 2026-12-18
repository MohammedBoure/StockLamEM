# -*- coding: utf-8 -*-
"""Regression tests for ReceptionDialog ordering/edit/discount, BatchesTab filter refresh,
QuickAddDialog observation vs reclamation separation, and MCP handle_dialog on QMessageBox."""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QMetaObject, Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database.inventory_batch_manager import InventoryBatchManager
from tools.mcp_control.qt_bridge import QtMcpBridge
from ui.theme_tokens import install_dialog_screen_fit_filter
from ui.widgets.inventory.tabs_batches import BatchesTab
from ui.widgets.inventory.tabs_batches.quick_add_dialog import QuickAddDialog
from ui.widgets.procurement.reception_dialog.reception_dialog import ReceptionDialog


def _get_qapp():
    return QApplication.instance() or QApplication([])


class _FakeBatchCursor:
    def __init__(self):
        self.executed = []
        self.lastrowid = 10
        self._last_result = []

    def execute(self, sql, params=None):
        sql_clean = " ".join(sql.split())
        self.executed.append((sql_clean, params))
        self._last_result = []
        if sql_clean.startswith("SHOW COLUMNS FROM Inventory_Batches"):
            self._last_result = [("ok",)]
        elif sql_clean.startswith("SELECT PO_ID FROM Purchase_Orders"):
            self._last_result = [(261,)]
        elif "FROM Reception_Log WHERE Supplier_ID = %s" in sql_clean:
            self._last_result = [(99,)]
        elif sql_clean.startswith("SELECT Barcode FROM Products_Master"):
            self._last_result = [("123456",)]
        elif sql_clean.startswith("SELECT BR_ID, Product_ID"):
            self._last_result = [(99, 10, 1, "LOT-1")]

    def fetchone(self):
        return self._last_result[0] if self._last_result else None

    def fetchall(self):
        return list(self._last_result)

    def close(self):
        pass


class TestFixesReceptionStockMcp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _get_qapp()
        install_dialog_screen_fit_filter(cls.app)

    def test_reception_dialog_keeps_insertion_order_preserves_dzd_and_resets_after_delete(self):
        mock_mgr = MagicMock()
        mock_mgr.products.get_all_products.return_value = [
            {"Product_ID": 1, "Product_Name": "ثلاجة LG", "Barcode": "111", "Stock_Unit": "U"},
            {"Product_ID": 2, "Product_Name": "غسالة LG", "Barcode": "222", "Stock_Unit": "U"},
            {"Product_ID": 3, "Product_Name": "تلفاز Iris", "Barcode": "333", "Stock_Unit": "U"},
        ]
        # Alphabetically, 'تلفاز' would jump ahead of 'ثلاجة' if sorting were enabled.
        reception_data = {
            "Header": {"BR_ID": 50, "Supplier_Invoice_Ref": "FAC-50", "Bon_Discount_Value": 0.0, "Bon_Discount_Type": "%"},
            "Batches": [
                {"Batch_ID": 1, "Product_ID": 1, "Product_Name": "ثلاجة LG", "Quantity_Initial": 6, "Unit_Price_Received": 85000.0, "Discount_Percent": 0.0, "Tax_Rate_Percent": 0.0, "Internal_Barcode": "111", "Stock_Unit": "U"},
                {"Batch_ID": 2, "Product_ID": 2, "Product_Name": "غسالة LG", "Quantity_Initial": 7, "Unit_Price_Received": 64000.0, "Discount_Percent": 0.0, "Tax_Rate_Percent": 0.0, "Internal_Barcode": "222", "Stock_Unit": "U"},
                {"Batch_ID": 3, "Product_ID": 3, "Product_Name": "تلفاز Iris", "Quantity_Initial": 4, "Unit_Price_Received": 110000.0, "Discount_Percent": 0.45454545, "Tax_Rate_Percent": 0.0, "Internal_Barcode": "333", "Stock_Unit": "U"},
            ],
        }
        mock_mgr.reception.get_reception_full_details.return_value = reception_data
        mock_mgr.reception.delete_reception_line.return_value = (True, "OK")

        dlg = ReceptionDialog(
            po_data={"PO_ID": 1, "Supplier_Name": "Fournisseur", "Supplier_ID": 1},
            locations_list=[{"Location_ID": 1, "Location_Name": "Principal"}],
            location_manager=MagicMock(),
            manager=mock_mgr,
            printer_manager=MagicMock(),
            edit_mode=True,
            reception_data=reception_data,
        )

        # Row order must match Batches order, NOT alphabetical!
        self.assertFalse(dlg.table_items.isSortingEnabled())
        self.assertEqual(dlg.table_items.item(0, 0).text(), "ثلاجة LG")
        self.assertEqual(dlg.table_items.item(1, 0).text(), "غسالة LG")
        self.assertEqual(dlg.table_items.item(2, 0).text(), "تلفاز Iris")

        # Load row 2 (exact 2000 DZD discount = 0.45454545% on 440,000) for edit -> must load DZD 2000.00
        dlg.table_items.selectRow(2)
        dlg.load_item_for_edit()
        self.assertEqual(dlg.current_editing_row, 2)
        self.assertEqual(dlg.cb_remise_type.currentText(), "DZD")
        self.assertAlmostEqual(dlg.inp_remise.value(), 2000.0, places=2)

        # Delete while in edit mode -> must reset current_editing_row and inputs
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            dlg.delete_selected_row()
        self.assertEqual(dlg.current_editing_row, -1)
        self.assertEqual(dlg.inp_price.value(), 0.0)
        dlg.deleteLater()
        self.app.processEvents()

    def test_batches_tab_refreshes_filter_combos_on_load_data(self):
        mgr = MagicMock()
        mgr.locations.get_all_locations.return_value = []
        mgr.locations.get_location_hierarchy.return_value = []
        mgr.families.get_all_families.return_value = []
        mgr.manufacturers.get_all_manufacturers.return_value = []
        mgr.automates.get_all_automates.return_value = []
        mgr.batches.get_all_batches_with_details.return_value = []
        conn = MagicMock()
        cur = MagicMock()
        cur.fetchall.return_value = []
        conn.cursor.return_value = cur
        mgr.db.get_raw_connection.return_value = conn

        tab = BatchesTab(mgr)
        self.assertEqual(tab.combo_family.count(), 1)
        self.assertEqual(tab.combo_manuf.count(), 1)

        # Simulate adding a family & brand after startup
        mgr.families.get_all_families.return_value = [{"Family_ID": 7, "Family_Name": "ثلاجات"}]
        mgr.manufacturers.get_all_manufacturers.return_value = [{"Manuf_ID": 3, "Manuf_Name": "Samsung"}]
        tab.load_data()

        self.assertEqual(tab.combo_family.count(), 2)
        self.assertEqual(tab.combo_family.itemText(1), "ثلاجات")
        self.assertEqual(tab.combo_manuf.count(), 2)
        self.assertEqual(tab.combo_manuf.itemText(1), "Samsung")
        tab.close()

    def test_quick_add_separates_observation_from_reclamation(self):
        cur = _FakeBatchCursor()
        conn = MagicMock()
        conn.cursor.return_value = cur
        conn.is_connected.return_value = True
        db = MagicMock()
        db.get_raw_connection.return_value = conn

        ib = InventoryBatchManager(db)
        with patch("database.product_manager.ensure_non_unique_barcode_location_index"), \
             patch("database.product_manager.ProductManager.resolve_split_pair", return_value=None):
            ok = ib.add_direct_batch({
                "Product_ID": 10,
                "Location_ID": 1,
                "Supplier_ID": 5,
                "Quantity": 3,
                "Unit_Price_HT": 1000.0,
                "Selling_Price_HT": 1500.0,
                "Batch_Note": "توصيل مباشر للمستودع",
                "Reclamation_Note": "",
            }, user_id=1)
        self.assertTrue(ok)

        insert_calls = [p for s, p in cur.executed if s.startswith("INSERT INTO Inventory_Batches")]
        self.assertEqual(len(insert_calls), 1)
        # Reception_Note param (index 16) must be empty when Reclamation_Note is empty
        self.assertEqual(insert_calls[0][16], "")
        # Batch_Observation must be updated separately with Batch_Note
        obs_updates = [p for s, p in cur.executed if "SET Batch_Observation = %s" in s]
        self.assertEqual(obs_updates, [("توصيل مباشر للمستودع", 10)])

        # Verify QuickAddDialog prefills Batch_Observation and Reception_Note into separate fields
        mgr = MagicMock()
        mgr.locations.get_all_locations.return_value = [{"Location_ID": 1, "Location_Name": "Main", "Parent_ID": None}]
        mgr.locations.get_location_hierarchy.return_value = [{"Location_ID": 1, "Location_Name": "Main", "Parent_ID": None}]
        mgr.products.get_all_products.return_value = [{"Product_ID": 10, "Product_Name": "Prod A", "Manuf_Name": "B", "Barcode": "123"}]
        mgr.db.get_raw_connection.return_value = conn
        dlg = QuickAddDialog(mgr, batch_data={
            "Product_ID": 10,
            "Location_ID": 1,
            "Quantity_Initial": 3,
            "Lot_Number": "LOT-1",
            "Batch_Observation": "ملاحظة عادية",
            "Reception_Note": "Réclamation: خدش بسيط",
        })
        self.assertEqual(dlg.inp_observation.text(), "ملاحظة عادية")
        self.assertEqual(dlg.inp_reclamation.text(), "خدش بسيط")
        dlg.close()

    def test_mcp_handle_dialog_accepts_qmessagebox_without_shiboken_error(self):
        import threading
        bridge = QtMcpBridge()
        loop = QEventLoop()
        box = QMessageBox(QMessageBox.Information, "Info", "Saved successfully", QMessageBox.Ok)
        box.setAttribute(Qt.WA_DeleteOnClose, True)

        result = {}
        def _worker():
            try:
                result["res"] = bridge.handle_dialog(action="accept", wait_ms=150)
            except Exception as exc:
                result["err"] = exc
            finally:
                QMetaObject.invokeMethod(loop, "quit", Qt.QueuedConnection)

        def _start_worker():
            threading.Thread(target=_worker, daemon=True).start()

        QTimer.singleShot(80, _start_worker)
        QTimer.singleShot(3000, loop.quit)
        box.open()
        loop.exec()
        self.assertNotIn("err", result)
        self.assertEqual(result.get("res", {}).get("dialog_class"), "QMessageBox")


if __name__ == "__main__":
    unittest.main()
