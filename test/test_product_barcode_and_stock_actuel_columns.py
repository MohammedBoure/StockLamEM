# -*- coding: utf-8 -*-
"""Tests for Master Data product barcodes, removal of BR/QuickAdd auto-barcodes, and Stock Actuel hidden columns."""

import os
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QApplication, QMessageBox

from database.inventory_batch_manager import InventoryBatchManager
from database.product_manager import ProductManager
from database.reception_log_manager import ReceptionLogManager
from ui.widgets.inventory.tabs_batches import BatchesTab
from ui.widgets.master_data.dialogs import ProductDialog
from ui.widgets.master_data.products_tab import ProductsTab
from ui.widgets.procurement.reception_dialog.reception_dialog import ReceptionDialog


class TestProductBarcodeAndStockActuel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["PYTEST_CURRENT_TEST"] = "1"
        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def _make_fake_db(cursor):
        conn = MagicMock()
        conn.cursor.return_value = cursor
        conn.is_connected.return_value = True
        db = MagicMock()

        @contextmanager
        def _ctx():
            yield conn

        db.get_db_connection = _ctx
        db.get_raw_connection.return_value = conn
        return db, conn

    def test_product_manager_generates_short_random_unique_barcode(self):
        cursor = MagicMock()
        cursor.fetchone.side_effect = [None, None]  # Not in Products_Master, not in Inventory_Batches
        db, _ = self._make_fake_db(cursor)
        mgr = ProductManager(db)

        payload = {
            "Product_Name": "Lave-Linge Test",
            "Family_ID": 1,
            "Manuf_ID": 2,
        }
        self.assertTrue(mgr.add_product(payload))
        bc = payload.get("Barcode")
        self.assertIsNotNone(bc)
        self.assertTrue(bc.isdigit(), f"Expected numeric barcode, got {bc}")
        self.assertEqual(len(bc), 6)

    def test_product_manager_rejects_duplicate_barcode_on_add_and_update(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = (99, "Autre Produit")
        db, _ = self._make_fake_db(cursor)
        mgr = ProductManager(db)

        with self.assertRaises(ValueError):
            mgr.add_product({
                "Product_Name": "Produit X",
                "Family_ID": 1,
                "Manuf_ID": 1,
                "Barcode": "123456",
            })

        cursor2 = MagicMock()
        cursor2.fetchone.side_effect = [
            {"StockCount": 0},
            {"Product_ID": 10, "Usage_Qty_Per_Stock_Unit": 1, "Stock_Unit": "U", "Usage_Unit": "U"},
            {"Product_ID": 99, "Product_Name": "Autre Produit"},
        ]
        db2, _ = self._make_fake_db(cursor2)
        mgr2 = ProductManager(db2)
        ok, err = mgr2.update_product(10, {"Barcode": "123456"})
        self.assertFalse(ok)
        self.assertIn("123456", err)

    def test_product_dialog_and_tab_show_and_generate_barcode(self):
        dlg = ProductDialog(
            manufacturers=[{"Manuf_ID": 1, "Manuf_Name": "LG"}],
            automates=[],
            families=[{"Family_ID": 1, "Family_Name": "Lavage"}],
            packaging_units=[],
            barcode_generator=lambda: "482915",
        )
        try:
            self.assertEqual(dlg.barcode_input.text(), "482915")
            dlg.name_input.setText("Machine LG")
            data = dlg.get_data()
            self.assertEqual(data["Barcode"], "482915")
        finally:
            dlg.close()

        dm = MagicMock()
        dm.products.search_products.return_value = [
            {
                "Product_ID": 5,
                "Product_Name": "Machine LG",
                "Primary_Ref": "LG-100",
                "Family_Name": "Lavage",
                "Manuf_Name": "LG",
                "Minimum_Stock_Level": 2,
                "Show_In_Alerts": False,
                "Barcode": "482915",
            }
        ]
        tab = ProductsTab(dm)
        try:
            self.assertEqual(tab.table.columnCount(), 8)
            self.assertEqual(tab.table.item(0, 7).text(), "482915")
        finally:
            tab.deleteLater()

    def test_reception_and_quick_add_use_master_product_barcode_without_auto_seq(self):
        # 1) ReceptionDialog uses product's Barcode directly
        mgr = MagicMock()
        mgr.suppliers.get_all_suppliers.return_value = [{"Supplier_ID": 1, "Supplier_Name": "Fourn A"}]
        mgr.products.get_all_products.return_value = [
            {"Product_ID": 10, "Product_Name": "Four 60L", "Barcode": "654321", "Stock_Unit": "U"}
        ]
        mgr.locations.get_all_locations_flat.return_value = [{"Location_ID": 1, "Location_Name": "Stock Principal"}]
        mgr.reception.add_reception_line.return_value = (True, "OK")
        mgr.reception.get_reception_full_details.return_value = None

        dlg = ReceptionDialog(
            po_data={"PO_ID": 261, "Supplier_ID": 1, "Supplier_Name": "Fourn A"},
            locations_list=[{"Location_ID": 1, "Location_Name": "Stock Principal"}],
            location_manager=mgr.locations,
            manager=mgr,
            printer_manager=MagicMock(),
        )
        try:
            dlg.br_id = 55
            dlg.cb_product.setCurrentIndex(1)
            dlg.inp_qty.setValue(3)
            dlg.inp_price.setValue(10000.0)
            dlg.inp_sell_price.setValue(12000.0)
            with patch.object(QMessageBox, "warning", side_effect=AssertionError("Unexpected warning")), \
                 patch.object(QMessageBox, "critical", side_effect=AssertionError("Unexpected critical")):
                dlg.add_item_to_table()
            saved = mgr.reception.add_reception_line.call_args[0][0]
            self.assertEqual(saved["Internal_Barcode"], "654321")
        finally:
            dlg.deleteLater()

        # 2) ReceptionLogManager.add_reception_line resolves Products_Master.Barcode
        rec_cursor = MagicMock()
        rec_cursor.fetchone.side_effect = [
            (1,),         # GET_LOCK
            ("654321",),  # Products_Master.Barcode
            (1,),         # RELEASE_LOCK
        ]
        rec_cursor.lastrowid = 900
        rec_db, _ = self._make_fake_db(rec_cursor)
        rec_mgr = ReceptionLogManager(rec_db)
        rec_mgr.stock_movement_log = MagicMock()
        line_payload = {
            "BR_ID": 55,
            "PO_ID": 261,
            "Product_ID": 10,
            "Location_ID": 1,
            "Quantity_Initial": 3,
            "Quantity_Current": 3,
            "Unit_Price_Received": 10000.0,
            "Lot_Number": "LOT-1",
            "Internal_Barcode": "SHOULD-BE-REPLACED",
        }
        with patch("database.product_manager.ensure_non_unique_barcode_location_index"):
            ok, _ = rec_mgr.add_reception_line(line_payload)
        self.assertTrue(ok)
        self.assertEqual(line_payload["Internal_Barcode"], "654321")

        # 3) InventoryBatchManager.add_direct_batch uses the exact same Products_Master.Barcode
        ib_cursor = MagicMock()
        ib_cursor.fetchone.side_effect = [
            (262,),       # existing virtual PO
            (77,),        # existing BR
            ("654321",),  # Products_Master.Barcode
        ]
        ib_cursor.lastrowid = 901
        ib_db, _ = self._make_fake_db(ib_cursor)
        ib_mgr = InventoryBatchManager(ib_db)
        quick_payload = {
            "Product_ID": 10,
            "Supplier_ID": 1,
            "Location_ID": 1,
            "Quantity": 2,
            "Unit_Price_HT": 10000.0,
            "Expiry_Date": None,
        }
        with patch("database.product_manager.ensure_non_unique_barcode_location_index"):
            self.assertTrue(ib_mgr.add_direct_batch(quick_payload, user_id=1))
        self.assertEqual(quick_payload["Generated_Barcode"], "654321")

    def test_stock_actuel_hides_requested_columns_and_location_filter_keeps_supplier(self):
        mgr = MagicMock()
        mgr.families.get_all_families.return_value = []
        mgr.manufacturers.get_all_manufacturers.return_value = []
        mgr.automates.get_all_automates.return_value = []
        mgr.suppliers.get_all_suppliers.return_value = [{"Supplier_ID": 1, "Supplier_Name": "Fourn A"}]
        mgr.locations.get_all_locations_flat.return_value = [{"Location_ID": 1, "Location_Name": "Dépôt A"}]
        mgr.batches.get_all_batches_with_details.return_value = [
            {
                "Batch_ID": 1,
                "Product_ID": 10,
                "Product_Name": "Four 60L",
                "Quantity_Current": 5,
                "Available_Qty": 5,
                "Stock_Unit": "U",
                "Quantity_Initial": 5,
                "Lot_Number": "LOT-1",
                "External_Barcode": "EXT-1",
                "Location_ID": 1,
                "Location_Name": "Dépôt A",
                "Supplier_Name": "Fourn A",
                "Barcode": "654321",
                "Internal_Barcode": "654321",
            }
        ]
        mgr.batches.get_priority_groups_summary.return_value = []

        tab = BatchesTab(mgr)
        try:
            tab.load_data()
            for hidden_col in (2, 3, 7, 8, 9, 11, 12, 15, 23):
                self.assertTrue(tab.table.isColumnHidden(hidden_col), f"Column {hidden_col} should be hidden")
            self.assertFalse(tab.table.isColumnHidden(16))  # Fournisseur
            self.assertTrue(tab.loc_filter.isHidden())
            self.assertFalse(tab.combo_supplier.isHidden())

            cols, rows = tab.get_table_data()
            self.assertIn("Fournisseur", cols)
            for removed_hdr in ("Unité", "N° Lot", "Qté Init.", "Code Ext", "Emplacement"):
                self.assertNotIn(removed_hdr, cols)
            self.assertEqual(len(rows), 1)
        finally:
            tab.deleteLater()

    def test_product_dialog_inline_add_family_and_manufacturer(self):
        dm = MagicMock()
        families_store = [{"Family_ID": 1, "Family_Name": "Froid"}]
        manufs_store = [{"Manuf_ID": 1, "Manuf_Name": "Cristor"}]

        def _add_fam(name):
            new_id = 5
            families_store.append({"Family_ID": new_id, "Family_Name": name})
            return new_id

        def _add_manuf(name, country_of_origin=None, website=None):
            new_id = 8
            manufs_store.append({"Manuf_ID": new_id, "Manuf_Name": name})
            return new_id

        dm.families.get_all_families.side_effect = lambda: list(families_store)
        dm.families.add_family.side_effect = _add_fam
        dm.manufacturers.get_all_manufacturers.side_effect = lambda: list(manufs_store)
        dm.manufacturers.add_manufacturer.side_effect = _add_manuf

        dlg = ProductDialog(
            manufacturers=manufs_store,
            automates=[],
            families=families_store,
            packaging_units=[],
            data_manager=dm,
            barcode_generator=lambda: "778899",
        )
        try:
            self.assertEqual(dlg.btn_add_family.text(), "+")
            self.assertEqual(dlg.btn_add_manuf.text(), "+")

            # Add new family inline via ProductFamilyDialog
            with patch("ui.widgets.master_data.dialogs.ProductFamilyDialog") as mock_f_cls:
                mock_f = MagicMock()
                mock_f.exec.return_value = True
                mock_f.get_data.return_value = {"Family_Name": "Climatisation", "Description": None}
                mock_f_cls.return_value = mock_f
                dlg.family_combo.setEditText("Climatisation")
                dlg.btn_add_family.click()
                mock_f.name_input.setText.assert_called_with("Climatisation")

            self.assertEqual(dlg.family_combo.currentData(), 5)
            self.assertEqual(dlg.family_combo.currentText(), "Climatisation")

            # Add new manufacturer inline via ManufacturerDialog
            with patch("ui.widgets.master_data.dialogs.ManufacturerDialog") as mock_m_cls:
                mock_m = MagicMock()
                mock_m.exec.return_value = True
                mock_m.get_data.return_value = {
                    "Manuf_Name": "Brandt",
                    "Country_of_Origin": "Algérie",
                    "Website": None,
                }
                mock_m_cls.return_value = mock_m
                dlg.btn_add_manuf.click()

            self.assertEqual(dlg.manuf_combo.currentData(), 8)
            self.assertEqual(dlg.manuf_combo.currentText(), "Brandt")

            dlg.name_input.setText("Climatiseur 18000 BTU")
            data = dlg.get_data()
            self.assertEqual(data["Family_ID"], 5)
            self.assertEqual(data["Manuf_ID"], 8)
            self.assertEqual(data["Barcode"], "778899")
        finally:
            dlg.close()


if __name__ == "__main__":
    unittest.main()
