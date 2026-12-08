# -*- coding: utf-8 -*-
"""
UI & RTL geometry regression tests for Versement dialogs:
- BonProductsEditDialog (search bar height, table SpinBox non-clipping, trash delete icon, LTR money isolation)
- BonPaymentAddDialog & BonPaymentsManageDialog (small-screen fit, FlowLayout wrapping, Actions column, RTL BiDi)
"""

import os
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QPushButton, QSpinBox

from i18n import get_language, set_language
from ui.widgets.versement.bon_payments_dialogs import BonPaymentAddDialog, BonPaymentsManageDialog
from ui.widgets.versement.bon_products_edit_dialog import BonProductsEditDialog


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    qss_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "ui", "styles.qss"))
    if os.path.isfile(qss_path):
        with open(qss_path, "r", encoding="utf-8") as fh:
            app.setStyleSheet(fh.read())
    return app


def test_bon_products_edit_dialog_no_clipping_and_rtl_money(qapp):
    """BonProductsEditDialog search bar, SpinBoxes, delete icon, and LTR money work under styles.qss + AR RTL."""
    dm = MagicMock()
    dm.serials.get_catalog_with_theoretical_stock.return_value = [
        {
            "Product_ID": 10,
            "Product_Name": "ACE CAL ARC",
            "Brand_Mark": "ABBOTT",
            "Barcode": "123123",
            "Manuf_Cat_No": "REF-1",
            "Available_Theoretical_Qty": 22,
            "Selling_Price_TTC": 16660.0,
        },
        {
            "Product_ID": 11,
            "Product_Name": "ACIDE WASH ARC",
            "Brand_Mark": "ABBOTT",
            "Barcode": "456456",
            "Manuf_Cat_No": "REF-2",
            "Available_Theoretical_Qty": 3,
            "Selling_Price_TTC": 10591.0,
        },
    ]
    dm.bonds.get_order_by_id.return_value = {
        "Order_ID": 77,
        "Order_Number": "4-VRS-20261119-46462",
        "Client_ID": 1,
        "Client_Name": "AZEA",
        "Bond_Type": "BON_VERSEMENT",
        "Total_Amount_TTC": 27251.0,
        "lines": [
            {"Product_ID": 10, "Product_Name": "ACE CAL ARC", "Quantity_Ordered": 1, "Unit_Price_TTC": 16660.0},
            {"Product_ID": 11, "Product_Name": "ACIDE WASH ARC", "Quantity_Ordered": 1, "Unit_Price_TTC": 10591.0},
        ],
    }

    prev_lang = get_language()
    prev_dir = qapp.layoutDirection()
    try:
        set_language("ar", apply_qt=True)
        dlg = BonProductsEditDialog(
            data_manager=dm,
            bon_data={"Order_ID": 77, "Order_Number": "4-VRS-20261119-46462", "Client_Name": "AZEA", "Total_Paid": 27251.0},
            current_user={"User_ID": 1},
        )
        dlg.show()
        qapp.processEvents()

        # 1. Search bar unclipped
        assert dlg.txt_cat_search.height() >= 38
        assert dlg.txt_cat_search.height() >= dlg.txt_cat_search.sizeHint().height()

        # 2. Generous row heights and wide Add / Delete columns
        assert dlg.lines_table.verticalHeader().defaultSectionSize() >= 46
        assert dlg.cat_table.verticalHeader().defaultSectionSize() >= 44
        assert dlg.lines_table.columnWidth(4) >= 68
        assert dlg.cat_table.columnWidth(4) >= 90

        # 3. SpinBoxes cleanly contained inside row height and non-empty delete icon
        qty_cell = dlg.lines_table.cellWidget(0, 1)
        price_cell = dlg.lines_table.cellWidget(0, 2)
        del_cell = dlg.lines_table.cellWidget(0, 4)
        assert qty_cell is not None and price_cell is not None and del_cell is not None

        sp_qty = qty_cell.findChild(QSpinBox)
        sp_price = price_cell.findChild(QDoubleSpinBox)
        btn_del = del_cell.findChild(QPushButton, "BtnBonLineDelete")
        assert sp_qty is not None and sp_price is not None and btn_del is not None
        assert 28 <= sp_qty.height() <= 34 and sp_qty.width() >= 48
        assert 28 <= sp_price.height() <= 34 and sp_price.width() >= 80
        assert not btn_del.icon().isNull() and btn_del.height() >= 28 and btn_del.width() >= 28

        # 4. Catalog '+ Add' button visible inside padded wrapper
        add_cell = dlg.cat_table.cellWidget(0, 4)
        btn_add = add_cell.findChild(QPushButton, "BtnBonCatalogAdd")
        assert btn_add is not None and btn_add.height() >= 28

        # 5. LTR BiDi isolation on all monetary strings
        assert "\u2066" in dlg.lbl_paid_info.text()
        assert "\u2066" in dlg.lbl_new_total.text()
        assert "\u2066" in dlg.lbl_new_rem.text()
        assert "\u2066" in dlg.lines_table.item(0, 3).text()
        assert "\u2066" in dlg.cat_table.item(0, 3).text()

        dlg.deleteLater()
    finally:
        set_language(prev_lang, apply_qt=False)
        qapp.setLayoutDirection(prev_dir)


def test_bon_payments_manage_and_add_dialogs_rtl_design(qapp):
    """BonPaymentsManageDialog & BonPaymentAddDialog wrap controls cleanly without clipping in AR RTL."""
    dm = MagicMock()
    dm.treasury.list_accounts.return_value = [
        {"Account_ID": 1, "Account_Code": "Cash", "Account_Name": "Cash", "Account_Type": "Cash", "Sort_Order": 1}
    ]
    dm.bonds.get_bon_payments.return_value = {
        "bon": {
            "Order_ID": 77,
            "Order_Number": "4-VRS-20261119-46462",
            "Client_Name": "AZEA",
            "Invoice_No": "FAC-VRS-01",
            "Total_Amount_TTC": 27251.0,
            "Total_Paid": 12000.0,
            "Remaining_Amount": 15251.0,
        },
        "payments": [
            {
                "entry_type": "CLIENT_PAYMENT",
                "payment_id": 5,
                "payment_date": "2026-12-07",
                "payment_method": "Cash",
                "amount": 12000.0,
                "notes": "Tranche 1",
                "editable": True,
                "deletable": True,
            }
        ],
    }

    prev_lang = get_language()
    prev_dir = qapp.layoutDirection()
    try:
        set_language("ar", apply_qt=True)
        mng = BonPaymentsManageDialog(dm, order_id=77, current_user={"User_ID": 1})
        mng.show()
        qapp.processEvents()

        assert mng.table.columnWidth(5) >= 180
        assert "\u2066" in mng.lbl_sum_total.text()
        assert "\u2066" in mng.lbl_sum_paid.text()
        assert "\u2066" in mng.lbl_sum_rem.text()
        assert "\u2066" in mng.table.item(0, 3).text()

        # Open inline edit card and test FlowLayout + control sizes
        mng._start_inline_edit(mng._payments[0])
        mng.resize(520, 520)
        qapp.processEvents()
        assert mng.edit_card.isVisible()
        assert mng.edit_amount.height() >= 30 and mng.edit_method.height() >= 30
        assert mng.btn_save_edit.height() >= mng.btn_save_edit.sizeHint().height()

        add_dlg = BonPaymentAddDialog(
            dm,
            bon_data={"Order_ID": 77, "Order_Number": "4-VRS-20261119-46462", "Client_Name": "AZEA", "Total_Amount_TTC": 27251.0, "Total_Paid": 12000.0, "Remaining_Amount": 15251.0},
            current_user={"User_ID": 1},
        )
        add_dlg.show()
        qapp.processEvents()
        assert add_dlg.txt_amount.height() >= 34
        assert add_dlg.btn_save.height() >= add_dlg.btn_save.sizeHint().height()
        add_dlg.deleteLater()
        mng.deleteLater()
    finally:
        set_language(prev_lang, apply_qt=False)
        qapp.setLayoutDirection(prev_dir)
