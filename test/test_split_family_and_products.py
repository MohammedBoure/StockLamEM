import os
import sys
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database.product_family_manager import ProductFamilyManager
from database.product_manager import ProductManager
from i18n import get_translator
from ui.widgets.master_data.dialogs import ProductDialog, ProductFamilyDialog
from ui.widgets.master_data.product_families_tab import ProductFamiliesTab
from ui.widgets.master_data.products_tab import ProductsTab


class _FakeCursor:
    def __init__(self, state):
        self.state = state
        self._rows = []
        self.lastrowid = 0
        self.rowcount = 0

    def execute(self, query, params=None):
        q = " ".join(str(query).split())
        self.state["queries"].append((q, params))

        if q.startswith("SHOW COLUMNS FROM Product_Families LIKE 'Is_Split'"):
            self._rows = [{"Field": "Is_Split"}] if self.state["has_split_col"] else []
            return
        if q.startswith("ALTER TABLE Product_Families ADD COLUMN Is_Split"):
            self.state["has_split_col"] = True
            self._rows = []
            return
        if q.startswith("INSERT INTO Product_Families (Family_Name, Is_Split)"):
            new_id = len(self.state["families"]) + 1
            self.state["families"].append({
                "Family_ID": new_id,
                "Family_Name": params[0],
                "Is_Split": params[1],
                "Deleted_At": None,
            })
            self.lastrowid = new_id
            self.rowcount = 1
            self._rows = []
            return
        if q.startswith("UPDATE Product_Families SET Family_Name = %s, Is_Split = %s"):
            name, is_split, fam_id = params
            self.rowcount = 0
            for f in self.state["families"]:
                if f["Family_ID"] == fam_id and f["Deleted_At"] is None:
                    f["Family_Name"] = name
                    f["Is_Split"] = is_split
                    self.rowcount = 1
            return
        if q.startswith("SELECT * FROM Product_Families"):
            self._rows = [dict(f) for f in self.state["families"] if f["Deleted_At"] is None]
            return

        if "FROM Products_Master WHERE Manuf_Cat_No = %s" in q:
            ref = params[0]
            matches = [
                (p["Product_ID"], p["Product_Name"])
                for p in self.state["products"]
                if p.get("Manuf_Cat_No") == ref and p.get("Deleted_At") is None
            ]
            self._rows = matches
            return
        if "FROM Products_Master WHERE Barcode = %s" in q and "Deleted_At" in q:
            bc = params[0]
            matches = [
                (p["Product_ID"], p["Product_Name"])
                for p in self.state["products"]
                if p.get("Barcode") == bc and p.get("Deleted_At") is None
            ]
            self._rows = matches
            return
        if "FROM Products_Master WHERE Barcode = %s" in q:
            bc = params[0]
            matches = [
                (p["Product_ID"],)
                for p in self.state["products"]
                if p.get("Barcode") == bc
            ]
            self._rows = matches
            return
        if "FROM Inventory_Batches WHERE Internal_Barcode = %s" in q:
            self._rows = []
            return
        if q.startswith("INSERT INTO Products_Master"):
            new_id = len(self.state["products"]) + 101
            self.state["products"].append({
                "Product_ID": new_id,
                "Product_Name": params[0],
                "Family_ID": params[1],
                "Barcode": params[2],
                "Manuf_Cat_No": params[3],
                "Manuf_ID": params[11],
                "Deleted_At": None,
            })
            self.lastrowid = new_id
            self.rowcount = 1
            self._rows = []
            return
        self._rows = []

    def fetchall(self):
        rows = list(self._rows)
        self._rows = []
        return rows

    def fetchone(self):
        if not self._rows:
            return None
        row = self._rows[0]
        self._rows = self._rows[1:]
        return row


class _FakeDB:
    def __init__(self, has_split_col=False):
        self.state = {
            "has_split_col": has_split_col,
            "families": [],
            "products": [],
            "queries": [],
        }

    @contextmanager
    def get_db_connection(self):
        conn = MagicMock()
        conn.cursor.side_effect = lambda dictionary=False, buffered=False: _FakeCursor(self.state)
        yield conn


class TestSplitFamilyAndProducts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        get_translator().set_language("ar")

    def test_family_manager_migrates_split_column_and_persists_flag(self):
        db = _FakeDB(has_split_col=False)
        mgr = ProductFamilyManager(db)

        fam_split_id = mgr.add_family("Climatiseurs Split", is_split=True)
        fam_std_id = mgr.add_family("Téléviseurs", is_split=False)

        self.assertTrue(db.state["has_split_col"])
        self.assertEqual(fam_split_id, 1)
        self.assertEqual(fam_std_id, 2)

        families = mgr.get_all_families()
        by_id = {f["Family_ID"]: f for f in families}
        self.assertIs(by_id[1]["Is_Split"], True)
        self.assertIs(by_id[2]["Is_Split"], False)

        # Updating split flag works
        self.assertTrue(mgr.update_family(2, "Téléviseurs Smart", is_split=True))
        families_after = mgr.get_all_families()
        by_id_after = {f["Family_ID"]: f for f in families_after}
        self.assertEqual(by_id_after[2]["Family_Name"], "Téléviseurs Smart")
        self.assertIs(by_id_after[2]["Is_Split"], True)

    def test_product_manager_add_split_products_creates_int_and_ext(self):
        db = _FakeDB(has_split_col=True)
        pmgr = ProductManager(db)

        created = pmgr.add_split_products({
            "Product_Name": "Condor 18000 BTU",
            "Family_ID": 1,
            "Manuf_ID": 3,
            "Barcode": "123456",
            "Manuf_Cat_No": "CND18",
            "Minimum_Stock_Level": 2,
        })
        self.assertEqual(len(created), 2)
        self.assertEqual(created[0]["Product_Name"], "Condor 18000 BTU INT")
        self.assertEqual(created[1]["Product_Name"], "Condor 18000 BTU EXT")
        self.assertEqual(created[0]["Manuf_Cat_No"], "CND18-INT")
        self.assertEqual(created[1]["Manuf_Cat_No"], "CND18-EXT")
        self.assertEqual(created[0]["Barcode"], "123456")
        self.assertTrue(created[1]["Barcode"])
        self.assertNotEqual(created[0]["Barcode"], created[1]["Barcode"])

        stored = db.state["products"]
        self.assertEqual(len(stored), 2)
        self.assertEqual([p["Product_Name"] for p in stored], ["Condor 18000 BTU INT", "Condor 18000 BTU EXT"])

        # Without Manuf_Cat_No, both keep Manuf_Cat_No=None
        created_no_ref = pmgr.add_split_products({
            "Product_Name": "LG Dual Inverter 12000",
            "Family_ID": 1,
            "Manuf_ID": 4,
            "Barcode": None,
            "Manuf_Cat_No": None,
        })
        self.assertEqual(len(created_no_ref), 2)
        self.assertIsNone(created_no_ref[0]["Manuf_Cat_No"])
        self.assertIsNone(created_no_ref[1]["Manuf_Cat_No"])
        self.assertNotEqual(created_no_ref[0]["Barcode"], created_no_ref[1]["Barcode"])

    def test_family_dialog_and_tab_handle_splite(self):
        dlg_new = ProductFamilyDialog()
        try:
            self.assertFalse(dlg_new.split_chk.isChecked())
            dlg_new.name_input.setText("Climatisation")
            dlg_new.split_chk.setChecked(True)
            data = dlg_new.get_data()
            self.assertEqual(data["Family_Name"], "Climatisation")
            self.assertTrue(data["Is_Split"])
        finally:
            dlg_new.close()

        dlg_edit = ProductFamilyDialog(data={"Family_ID": 9, "Family_Name": "Split AC", "Is_Split": 1})
        try:
            self.assertTrue(dlg_edit.split_chk.isChecked())
        finally:
            dlg_edit.close()

        dm = MagicMock()
        dm.families.get_all_families.return_value = [
            {"Family_ID": 1, "Family_Name": "Climatisation", "Is_Split": True},
            {"Family_ID": 2, "Family_Name": "Réfrigérateurs", "Is_Split": False},
        ]
        tab = ProductFamiliesTab(dm)
        try:
            self.assertEqual(tab.table.columnCount(), 3)
            self.assertEqual(tab.table.rowCount(), 2)
            self.assertIn("SPLITE", tab.table.item(0, 2).text())
            self.assertNotIn("SPLITE", tab.table.item(1, 2).text())
        finally:
            tab.close()

    def test_product_dialog_split_preview_and_tab_creates_pair(self):
        families = [
            {"Family_ID": 1, "Family_Name": "Réfrigérateurs", "Is_Split": False},
            {"Family_ID": 2, "Family_Name": "Climatiseurs", "Is_Split": True},
        ]
        manufs = [{"Manuf_ID": 10, "Manuf_Name": "Condor"}]

        dlg = ProductDialog(
            manufacturers=manufs,
            automates=[],
            families=families,
            packaging_units=[],
            barcode_generator=lambda: "445566",
        )
        try:
            # Non-split family hides preview
            idx_std = dlg.family_combo.findData(1)
            dlg.family_combo.setCurrentIndex(idx_std)
            dlg.name_input.setText("Condor NoFrost")
            self.assertTrue(dlg.split_preview_banner.isHidden())
            self.assertFalse(dlg.get_data()["Is_Split_Family"])

            # Split family shows live INT/EXT preview and marks Is_Split_Family=True
            idx_split = dlg.family_combo.findData(2)
            dlg.family_combo.setCurrentIndex(idx_split)
            dlg.name_input.setText("Condor Split 18000")
            self.assertFalse(dlg.split_preview_banner.isHidden())
            banner_txt = dlg.split_preview_banner.text()
            self.assertIn("Condor Split 18000 INT", banner_txt)
            self.assertIn("Condor Split 18000 EXT", banner_txt)
            payload = dlg.get_data()
            self.assertTrue(payload["Is_Split_Family"])
        finally:
            dlg.close()

        # ProductsTab.open_add_dialog routes Is_Split_Family=True to add_split_products
        dm = MagicMock()
        dm.families.get_all_families.return_value = list(families)
        dm.manufacturers.get_all_manufacturers.return_value = list(manufs)
        dm.products.search_products.return_value = []
        dm.products.generate_new_barcode.return_value = "112233"
        dm.products.add_split_products.return_value = [
            {"Product_ID": 1, "Product_Name": "Samsung 24000 INT", "Barcode": "112233"},
            {"Product_ID": 2, "Product_Name": "Samsung 24000 EXT", "Barcode": "778899"},
        ]

        tab = ProductsTab(dm)
        try:
            with patch("ui.widgets.master_data.products_tab.ProductDialog") as mock_dlg_cls, patch(
                "ui.widgets.master_data.products_tab.QMessageBox.information"
            ) as mock_info:
                mock_dlg = MagicMock()
                mock_dlg.exec.return_value = True
                mock_dlg.get_data.return_value = {
                    "Product_Name": "Samsung 24000",
                    "Family_ID": 2,
                    "Manuf_ID": 10,
                    "Barcode": "112233",
                    "Manuf_Cat_No": "SAM24",
                    "Is_Split_Family": True,
                }
                mock_dlg_cls.return_value = mock_dlg

                tab.open_add_dialog()

                dm.products.add_split_products.assert_called_once()
                dm.products.add_product.assert_not_called()
                mock_info.assert_called_once()
        finally:
            tab.close()


if __name__ == "__main__":
    unittest.main()
