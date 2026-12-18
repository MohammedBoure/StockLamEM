# -*- coding: utf-8 -*-
"""Regression tests for UX fixes across BonUnifiedDetailDialog, BonsHub/Workspace, ClientsTab, and OrderDeskWidget."""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTEST_CURRENT_TEST", "1")

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from i18n import get_translator
from ui.widgets.appliance_desks.order_desk_view import OrderDeskWidget
from ui.widgets.clients.clients_tab import ClientsTab
from ui.widgets.versement.bon_payments_workspace import BonPaymentsWorkspaceWidget
from ui.widgets.versement.bon_unified_detail_dialog import BonUnifiedDetailDialog


def _get_qapp():
    return QApplication.instance() or QApplication([])


class TestUxFixesBonsClientsOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _get_qapp()
        cls.tr = get_translator()
        cls._prev_lang = cls.tr.current_language
        cls.tr.set_language("ar")

    @classmethod
    def tearDownClass(cls):
        cls.tr.set_language(cls._prev_lang)

    def test_bon_unified_detail_i18n_client_combo_and_unlock_edit(self):
        dm = MagicMock()
        dm.clients.get_all_clients.return_value = [
            {"Client_ID": 1, "Client_Name": "محل البدر", "Phone": "0550112233"},
        ]
        dm.serials.get_catalog_with_theoretical_stock.return_value = []
        dm.bonds.get_order_by_id.return_value = {
            "Order_ID": 1,
            "Order_Number": "1-0001",
            "Client_ID": 1,
            "Client_Name": "محل البدر",
            "Client_Phone": "0550112233",
            "Total_Amount_TTC": 84490.0,
            "Status": "CONFIRMED",
            "lines": [
                {"Product_ID": 10, "Product_Name": "مكيف هواء", "Quantity_Ordered": 1, "Quantity_Dispatched": 1, "Unit_Price_TTC": 84490.0}
            ],
        }
        dm.bonds.get_bon_payments.return_value = {"bon": {"Total_Paid": 84490.0}, "payments": []}
        dm.bonds.get_bon_history.return_value = []

        dlg = BonUnifiedDetailDialog(
            data_manager=dm,
            bon_data={"Order_ID": 1, "Order_Number": "1-0001", "Client_ID": 1},
            read_only=True,
            initial_tab=0,
        )
        try:
            # 1. No raw untranslated keys
            hdrs = [dlg.lines_table.horizontalHeaderItem(i).text() for i in range(dlg.lines_table.columnCount())]
            for h in hdrs:
                self.assertNotIn("versement.products_dialog", h.lower())
            self.assertNotIn("versement.products_dialog", dlg.txt_cat_search.placeholderText().lower())

            # 2. Client combo must show real Client_ID=1 name, not 'Client Comptoir (0)'
            self.assertEqual(dlg.cmb_client.currentData(), 1)
            self.assertIn("محل البدر", dlg.cmb_client.currentText())

            # 3. Unlock edit button switches to edit mode with 6 columns (remove button visible)
            self.assertTrue(dlg.read_only)
            self.assertTrue(dlg.btn_unlock_edit.isVisibleTo(dlg))
            dlg.btn_unlock_edit.click()
            self.assertFalse(dlg.read_only)
            self.assertEqual(dlg.lines_table.columnCount(), 6)
            self.assertNotIn("versement.products_dialog", dlg.lines_table.horizontalHeaderItem(5).text().lower())
        finally:
            dlg.deleteLater()

    def test_clients_tab_displays_avoir_wallet_balance(self):
        dm = MagicMock()
        dm.clients.get_clients_paged.return_value = {
            "items": [
                {
                    "Client_ID": 1,
                    "Client_Name": "محل البدر",
                    "Client_Code": "6183",
                    "Phone": "0550112233",
                    "Price_Tier": "Prix_1",
                    "Credit_Limit": 500000.0,
                    "Current_Balance": 0.0,
                    "Wallet_Balance": 65450.0,
                }
            ],
            "total_count": 1,
            "has_more": False,
        }
        tab = ClientsTab(dm)
        try:
            self.assertEqual(tab.clients_table.rowCount(), 1)
            bal_text = tab.clients_table.item(0, 9).text()
            self.assertIn("65", bal_text)
            self.assertIn("450", bal_text)
            self.assertIn("له رصيد", bal_text)
        finally:
            tab.close()

    def test_order_desk_no_false_zero_warning_and_no_double_client_popup(self):
        dm = MagicMock()
        dm.manufacturers.get_all_manufacturers.return_value = []
        dm.families.get_all_families.return_value = []
        dm.colors.get_all_colors.return_value = []
        dm.clients.get_all_clients.return_value = [
            {"Client_ID": 1, "Client_Name": "محل البدر", "Phone": "0550112233", "Address": "الجزائر", "Price_Tier": "Prix_1"},
        ]
        dm.serials.get_catalog_with_theoretical_stock.return_value = [
            {
                "Product_ID": 101,
                "Brand_Mark": "Condor",
                "Product_Name": "مكيف هواء Condor Alpha",
                "Primary_Ref": "CND-12",
                "Physical_Stock_Qty": 5,
                "Available_Theoretical_Qty": 5,
                "Unit_Price_TTC": 84490.0,
                "Price_1_TTC": 84490.0,
                "Purchase_Price_TTC": 58000.0,
            }
        ]
        dm.products.get_linked_bundle_for_product.return_value = None
        dm.bonds.create_sales_order_draft.return_value = {
            "success": True,
            "order_id": 10,
            "order_number": "1-0010",
            "bond_type": "BON_C",
            "total_ttc": 84490.0,
        }

        desk = OrderDeskWidget(dm)
        try:
            # 1. Adding priced product must NOT trigger zero-price warning
            prod = dm.serials.get_catalog_with_theoretical_stock.return_value[0]
            with patch.object(QMessageBox, "warning", side_effect=AssertionError("Unexpected warning")), \
                 patch.object(QMessageBox, "critical", side_effect=AssertionError("Unexpected critical")), \
                 patch.object(QMessageBox, "information"):
                desk._add_product_to_session(desk._active_session_id, prod)
                self.assertFalse(desk.lbl_cart_price_error.isVisibleTo(desk))

                # 2. Picking client via 'تغيير العميل' skips second OrderClientDialog on _submit_order
                with patch.object(
                    desk,
                    "_prompt_order_client",
                    return_value={
                        "client_id": 1,
                        "client_name": "محل البدر",
                        "client_phone": "0550112233",
                        "client_address": "الجزائر",
                        "delivery_address": "",
                    },
                ) as mock_prompt:
                    desk._on_pick_session_client()
                    self.assertEqual(mock_prompt.call_count, 1)

                    desk._submit_order("BON_C")
                    # Must NOT prompt a second time!
                    self.assertEqual(mock_prompt.call_count, 1)
                    dm.bonds.create_sales_order_draft.assert_called_once()
        finally:
            desk.deleteLater()

    def test_bons_workspace_opens_tab_0_on_double_click(self):
        dm = MagicMock()
        dm.bonds.get_bons_with_payments.return_value = [
            {
                "Order_ID": 1,
                "Order_Number": "1-0001",
                "Order_Date": "2026-12-17",
                "Client_ID": 1,
                "Client_Name": "محل البدر",
                "Total_Amount_TTC": 84490.0,
                "Total_Paid": 84490.0,
                "Remaining_Amount": 0.0,
                "Payments_Count": 1,
                "Stock_State": "DISPATCHED",
            }
        ]
        ws = BonPaymentsWorkspaceWidget(data_manager=dm, bond_type="ALL", read_only=True)
        try:
            with patch("ui.widgets.versement.bon_unified_detail_dialog.BonUnifiedDetailDialog") as mock_dlg_cls:
                mock_inst = MagicMock()
                mock_inst.has_changes = False
                mock_dlg_cls.return_value = mock_inst
                ws._on_row_double_clicked(0, 0)
                mock_dlg_cls.assert_called_once()
                self.assertEqual(mock_dlg_cls.call_args.kwargs["initial_tab"], 0)
        finally:
            ws.close()


    def test_bon_unified_detail_loads_catalog_and_adds_product(self):
        class _StrictSerials:
            def __init__(self):
                self.calls = []

            def get_catalog_with_theoretical_stock(self, only_available=False):
                self.calls.append(only_available)
                return [
                    {
                        "Product_ID": 101,
                        "Product_Name": "ثلاجة Samsung NoFrost 380L",
                        "Primary_Ref": "SAM-REF-380",
                        "All_Refs": "SAM-REF-380",
                        "Barcode": "284313",
                        "Brand_Mark": "Samsung",
                        "Category_Name": "ثلاجات ومجمدات",
                        "Color_Finish": "Inox",
                        "Physical_Qty": 4,
                        "Available_Theoretical_Qty": 4,
                        "Unit_Price_TTC": 111860.0,
                    },
                    {
                        "Product_ID": 102,
                        "Product_Name": "مكيف Gree Inverter 18000",
                        "Primary_Ref": "GRE-INV-18",
                        "All_Refs": "GRE-INV-18",
                        "Barcode": "108102",
                        "Split_Partner_Barcode": "383029",
                        "Brand_Mark": "Gree",
                        "Category_Name": "مكيفات هوائية",
                        "Color_Finish": "Blanc",
                        "Physical_Qty": 2,
                        "Available_Theoretical_Qty": 0,
                        "Unit_Price_TTC": 94010.0,
                    },
                    {
                        "Product_ID": 103,
                        "Product_Name": "منتج نافذ",
                        "Primary_Ref": "OUT-001",
                        "Barcode": "999999",
                        "Physical_Qty": 0,
                        "Available_Theoretical_Qty": 0,
                        "Unit_Price_TTC": 10000.0,
                    },
                ]

        dm = MagicMock()
        dm.serials = _StrictSerials()
        dm.clients.get_all_clients.return_value = [
            {"Client_ID": 1, "Client_Name": "محل البدر", "Phone": "0550112233"},
        ]
        dm.bonds.get_order_by_id.return_value = {
            "Order_ID": 1,
            "Order_Number": "1-0001",
            "Client_ID": 1,
            "Client_Name": "محل البدر",
            "Total_Amount_TTC": 27965.0,
            "Status": "CONFIRMED",
            "lines": [
                {"Product_ID": 10, "Product_Name": "سخان", "Quantity_Ordered": 1, "Quantity_Dispatched": 0, "Unit_Price_TTC": 27965.0}
            ],
        }
        dm.bonds.get_bon_payments.return_value = {"bon": {"Total_Paid": 27965.0}, "payments": []}
        dm.bonds.get_bon_history.return_value = []

        dlg = BonUnifiedDetailDialog(
            data_manager=dm,
            bon_data={"Order_ID": 1, "Order_Number": "1-0001", "Client_ID": 1},
            read_only=False,
            initial_tab=0,
        )
        try:
            self.assertEqual(dm.serials.calls, [False])
            self.assertEqual(dlg.cat_table.rowCount(), 3)
            self.assertEqual(dlg.cat_table.item(0, 1).text(), "SAM-REF-380")
            self.assertEqual(dlg.cat_table.item(0, 2).text(), "4")

            # Row 1 has Physical_Qty=2, Available=0 -> '+' must stay enabled
            btn_row1 = dlg.cat_table.cellWidget(1, 3).findChildren(type(dlg.btn_close))[0]
            self.assertTrue(btn_row1.isEnabled())
            # Row 2 has Physical_Qty=0, Available=0 -> '+' must be disabled
            btn_row2 = dlg.cat_table.cellWidget(2, 3).findChildren(type(dlg.btn_close))[0]
            self.assertFalse(btn_row2.isEnabled())

            # Search by partner barcode matches row 1
            dlg.txt_cat_search.setText("383029")
            self.assertEqual(dlg.cat_table.rowCount(), 1)
            self.assertIn("Gree", dlg.cat_table.item(0, 0).text())

            # Search by Primary_Ref and add product to bon lines
            dlg.txt_cat_search.setText("SAM-REF-380")
            self.assertEqual(dlg.cat_table.rowCount(), 1)
            btn_add = dlg.cat_table.cellWidget(0, 3).findChildren(type(dlg.btn_close))[0]
            btn_add.click()
            self.assertEqual(len(dlg._bon_lines), 2)
            self.assertEqual(dlg._bon_lines[1]["product_id"], 101)
            self.assertEqual(dlg._bon_lines[1]["unit_price_ttc"], 111860.0)
            self.assertEqual(dlg.lines_table.rowCount(), 2)
        finally:
            dlg.deleteLater()


if __name__ == "__main__":
    unittest.main()
