# -*- coding: utf-8 -*-
"""
UI Design & Layout Verification for Versement Products Editor (`BonProductsEditDialog`),
Payment Edit Dialog (`BonPaymentsManageDialog`), and RTL BiDi Monetary Formatting.
"""

from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QPushButton, QSpinBox

from i18n import get_language, set_language
from ui.widgets.versement.bon_payments_dialogs import BonPaymentsManageDialog
from ui.widgets.versement.bon_products_edit_dialog import BonProductsEditDialog


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_bon_products_edit_dialog_arabic_rtl_no_clipping_and_ltr_amounts(qapp):
    """Ensure BonProductsEditDialog renders cleanly without clipped inputs, blank delete buttons, or reversed amounts."""
    dm = MagicMock()
    dm.serials.get_catalog_with_theoretical_stock.return_value = [
        {
            "Product_ID": 10,
            "Product_Name": "ACCP ARC",
            "Brand_Mark": "ABBOTT",
            "Color_Finish": "",
            "Barcode": "123123123,345",
            "Manuf_Cat_No": "123123123,345",
            "Available_Theoretical_Qty": 22,
            "Selling_Price_TTC": 52360.00,
        },
    ]
    dm.bonds.get_order_by_id.return_value = {
        "Order_ID": 88,
        "Order_Number": "4-VRS-20261119-46462",
        "Client_ID": 1,
        "Client_Name": "AZEA",
        "Bond_Type": "BON_VERSEMENT",
        "Total_Amount_TTC": 27251.00,
        "lines": [
            {
                "Line_ID": 1,
                "Product_ID": 20,
                "Product_Name": "ACE CAL ARC",
                "Quantity_Ordered": 1,
                "Unit_Price_TTC": 16660.00,
            },
            {
                "Line_ID": 2,
                "Product_ID": 21,
                "Product_Name": "ACIDE WASH ARC",
                "Quantity_Ordered": 1,
                "Unit_Price_TTC": 10591.00,
            },
        ],
    }

    prev_lang = get_language()
    prev_dir = qapp.layoutDirection()
    try:
        set_language("ar", apply_qt=True)
        dlg = BonProductsEditDialog(
            data_manager=dm,
            bon_data={"Order_ID": 88, "Order_Number": "4-VRS-20261119-46462", "Total_Paid": 27251.00},
            current_user={"User_ID": 1},
        )
        dlg.show()
        qapp.processEvents()

        # 1. Search bar unclipped with generous height
        assert dlg.txt_cat_search.height() >= 38
        assert dlg.txt_cat_search.height() >= dlg.txt_cat_search.sizeHint().height()

        # 2. Catalog "+ Ajout" button wrapped with comfortable row height
        assert dlg.cat_table.rowCount() == 1
        assert dlg.cat_table.rowHeight(0) >= 44
        assert dlg.cat_table.columnWidth(4) >= 90
        add_btn = dlg.cat_table.cellWidget(0, 4).findChild(QPushButton, "BtnBonCatalogAdd")
        assert add_btn is not None and add_btn.height() <= dlg.cat_table.rowHeight(0) - 8

        # 3. Line SpinBoxes and Delete button cleanly fitted inside >= 46px row
        assert dlg.lines_table.rowCount() == 2
        for r in range(dlg.lines_table.rowCount()):
            row_h = dlg.lines_table.rowHeight(r)
            assert row_h >= 46
            sp_q = dlg.lines_table.cellWidget(r, 1).findChild(QSpinBox)
            sp_p = dlg.lines_table.cellWidget(r, 2).findChild(QDoubleSpinBox)
            assert sp_q is not None and sp_q.height() <= row_h - 8
            assert sp_p is not None and sp_p.height() <= row_h - 8

            del_btn = dlg.lines_table.cellWidget(r, 4).findChild(QPushButton, "BtnBonLineDelete")
            assert del_btn is not None
            assert not del_btn.icon().isNull()
            assert "padding:0px" in del_btn.styleSheet().replace(" ", "")
            assert dlg.lines_table.columnWidth(4) >= 68

        # 4. Monetary numbers wrapped in Unicode LTR isolates to prevent BiDi digit reversal
        assert "\u206627 251,00\u2069" in dlg.lbl_new_total.text()
        assert "\u206627 251,00\u2069" in dlg.lbl_paid_info.text()
        assert "\u206652 360,00 DA\u2069" in dlg.cat_table.item(0, 3).text()
        assert "\u206616 660,00 DA\u2069" in dlg.lines_table.item(0, 3).text()

        dlg.deleteLater()
    finally:
        set_language(prev_lang, apply_qt=False)
        qapp.setLayoutDirection(prev_dir)


def test_bon_payments_manage_dialog_responsive_inline_edit_and_ltr_totals(qapp):
    """Ensure BonPaymentsManageDialog keeps inline edit fields wrapped cleanly and formats amounts LTR."""
    dm = MagicMock()
    dm.treasury.list_accounts.return_value = [
        {"Account_ID": 1, "Account_Code": "Cash", "Account_Name": "Cash", "Account_Type": "Cash", "Sort_Order": 1}
    ]
    dm.bonds.get_bon_payments.return_value = {
        "bon": {
            "Order_ID": 88,
            "Order_Number": "4-VRS-20261119-46462",
            "Client_Name": "AZEA",
            "Total_Amount_TTC": 27251.00,
            "Total_Paid": 15000.00,
            "Remaining_Amount": 12251.00,
        },
        "payments": [
            {
                "entry_type": "CLIENT_PAYMENT",
                "payment_id": 11,
                "payment_date": "2026-12-07",
                "payment_method": "Cash",
                "amount": 15000.00,
                "notes": "Avance",
                "editable": True,
                "deletable": True,
            }
        ],
    }

    prev_lang = get_language()
    prev_dir = qapp.layoutDirection()
    try:
        set_language("ar", apply_qt=True)
        dlg = BonPaymentsManageDialog(data_manager=dm, order_id=88, current_user={"User_ID": 1})
        dlg.resize(620, 480)
        dlg.show()
        dlg._start_inline_edit(dm.bonds.get_bon_payments.return_value["payments"][0])
        qapp.processEvents()

        assert dlg.edit_card.isVisible() is True
        assert dlg.edit_amount.height() >= 34
        assert dlg.btn_save_edit.height() >= 34
        assert "\u206627 251,00\u2069" in dlg.lbl_sum_total.text()
        assert "\u206615 000,00\u2069" in dlg.table.item(0, 3).text()
        dlg.deleteLater()
    finally:
        set_language(prev_lang, apply_qt=False)
        qapp.setLayoutDirection(prev_dir)
