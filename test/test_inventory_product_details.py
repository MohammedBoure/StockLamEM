# -*- coding: utf-8 -*-
"""Tests for Stock Actuel (BatchesTab) product details action, double-click, context menu, and BatchDetailsDialog."""

from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QLabel, QMenu

from i18n import set_language
from ui.widgets.inventory.dialogs import BatchDetailsDialog
from ui.widgets.inventory.tabs_batches import BatchesTab
from ui.widgets.inventory.tabs_batches._context_menu import show_context_menu


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_dm(sample_rows=None):
    dm = MagicMock()
    dm.current_user = {
        "User_ID": 1,
        "Role": "Admin",
        "Permissions": {"tab_inv_financials": True, "nav_history": True, "tab_proc_reception": True},
    }
    rows = sample_rows if sample_rows is not None else [
        {
            "Batch_ID": 55,
            "Product_ID": 12,
            "Product_Name": "Réfrigérateur Condor 420L",
            "Ref_Code": "REF-CRD-420",
            "All_Refs": "REF-CRD-420",
            "Manuf_Name": "Condor",
            "Family_Name": "Réfrigérateurs",
            "Color_Finish": "Inox",
            "Stock_Unit": "Pièce",
            "Barcode": "613000112233",
            "Internal_Barcode": "BR10-001",
            "Location_Name": "Dépôt Principal",
            "Quantity_Current": 8,
            "Theoretical_Reserved_Qty": 2,
            "Available_Qty": 6,
            "Supplier_Name": "Fournisseur Alpha",
            "BL_Number": "BL-2026-88",
            "Unit_Price_Received": 75000.0,
            "Discount_Percent": 0.0,
            "Tax_Rate_Percent": 0.0,
            "Selling_Price_HT": 92000.0,
            "Selling_Price_HT_2": 89000.0,
            "Selling_Price_HT_3": 86000.0,
            "Selling_Price_HT_4": 84000.0,
            "Created_At": "2026-12-10 09:15:00",
        }
    ]
    dm.batches.get_all_batches_with_details.return_value = rows
    dm.families.get_all_families.return_value = []
    dm.manufacturers.get_all_manufacturers.return_value = []
    dm.suppliers.get_all_suppliers.return_value = []
    dm.products.get_all_linked_companions_map.return_value = {}
    return dm


def test_batches_tab_has_details_button_and_double_click_opens_dialog(qapp):
    set_language("fr")
    dm = _make_dm()
    tab = BatchesTab(dm)
    tab.current_user = dm.current_user
    tab.load_data()

    assert hasattr(tab, "btn_details")
    assert tab.btn_details.text() == "Détails Produit"
    assert tab.table.rowCount() == 1

    # Clicking details with no selection informs user cleanly
    tab.table.setCurrentCell(-1, -1)
    with patch("ui.widgets.inventory.tabs_batches._actions.QMessageBox.information") as mock_info:
        tab.btn_details.click()
        mock_info.assert_called_once()

    # Double-clicking row 0 opens BatchDetailsDialog with row data
    idx = tab.table.model().index(0, 0)
    with patch("ui.widgets.inventory.tabs_batches._actions.BatchDetailsDialog") as mock_dlg_cls:
        mock_dlg_cls.return_value.exec.return_value = 0
        tab.table.doubleClicked.emit(idx)
        mock_dlg_cls.assert_called_once()
        passed_batch = mock_dlg_cls.call_args.args[0]
        assert passed_batch["Product_Name"] == "Réfrigérateur Condor 420L"
        assert passed_batch["Ref_Code"] == "REF-CRD-420"

    # Clicking bottom btn_details on selected row also opens BatchDetailsDialog
    tab.table.selectRow(0)
    with patch("ui.widgets.inventory.tabs_batches._actions.BatchDetailsDialog") as mock_dlg_cls:
        mock_dlg_cls.return_value.exec.return_value = 0
        tab.btn_details.click()
        mock_dlg_cls.assert_called_once()
    tab.close()


def test_batches_context_menu_includes_product_details(qapp):
    set_language("ar")
    dm = _make_dm()
    tab = BatchesTab(dm)
    tab.current_user = dm.current_user
    tab.load_data()

    assert tab.btn_details.text() == "تفاصيل المنتوج"

    captured_actions = []

    class FakeMenu(QMenu):
        def exec(self, *_args, **_kwargs):
            captured_actions.extend(a.text() for a in self.actions() if a.text())
            return None

    rect = tab.table.visualItemRect(tab.table.item(0, 0))
    with patch("ui.widgets.inventory.tabs_batches._context_menu.QMenu", FakeMenu):
        show_context_menu(tab, rect.center())

    assert captured_actions
    assert captured_actions[0] == "تفاصيل المنتوج"
    tab.close()
    set_language("fr")


def test_batch_details_dialog_content_permissions_and_rtl(qapp):
    set_language("ar")
    dm = _make_dm()
    batch = dm.batches.get_all_batches_with_details.return_value[0]

    # Admin / permitted user sees financials and no Save button
    parent_admin = BatchesTab(dm)
    parent_admin.current_user = dm.current_user
    dlg_admin = BatchDetailsDialog(batch, parent=parent_admin)
    assert dlg_admin.layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert not dlg_admin.save_btn.isVisible()
    assert not dlg_admin.grp_financial.isHidden()
    labels_txt = " | ".join(lbl.text() for lbl in dlg_admin.findChildren(QLabel))
    assert "Réfrigérateur Condor 420L" in labels_txt
    assert "REF-CRD-420" in labels_txt
    assert "Condor" in labels_txt
    assert "Inox" in labels_txt
    assert "BL-2026-88" in labels_txt
    dlg_admin.close()
    parent_admin.close()

    # Non-financial user hides financial section
    parent_no_fin = BatchesTab(dm)
    parent_no_fin.current_user = {"User_ID": 2, "Role": "Technician", "Permissions": {"tab_inv_financials": False}}
    dlg_no_fin = BatchDetailsDialog(batch, parent=parent_no_fin)
    assert dlg_no_fin.grp_financial.isHidden()
    dlg_no_fin.close()
    parent_no_fin.close()
    set_language("fr")
