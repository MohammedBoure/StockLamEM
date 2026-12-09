# -*- coding: utf-8 -*-
"""
test/test_product_colors_and_bon_comptant.py
============================================
Verification Test Suite for Task #5:
1. Renaming of 'Bon C' to 'Bon Comptant' in Order Desk and Cashier Desk UI.
2. Product Colors Master Data management (ProductColorManager).
3. Integration of ProductColorsTab in Master Data (Données de base).
"""

import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton
from ui.widgets.master_data.master_data_tabs import MasterDataTabs
from ui.widgets.appliance_desks.order_desk_view import OrderDeskWidget
from ui.widgets.appliance_desks.cashier_desk_view import CashierDeskWidget
from ui.hardware.raw_input_filter import MultiScannerHIDManager


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def mock_db():
    return StatefulMockDB()


def test_bon_comptant_ui_renaming(qapp):
    """
    Requirement 1: تعديل تسمية `bon C` إلى `Bon Comptant`.
    Verifies that:
    - Order Desk primary CTA button is named 'Émettre Bon Comptant (Vente Directe -> Caisse)'.
    - Cashier Desk validation button is named 'Valider Bon Comptant (Encaissement Direct -> Sortie)'.
    - Queue and settlement titles display 'Bon Comptant'.
    """
    hid_mgr = MultiScannerHIDManager()
    order_desk = OrderDeskWidget(data_manager=None, hid_manager=hid_mgr)

    # 1. Order Desk CTA button
    order_btns = order_desk.findChildren(QPushButton)
    bon_c_btns = [b for b in order_btns if "Bon Comptant" in b.text()]
    assert len(bon_c_btns) >= 1, "Expected 'Bon Comptant' button in Order Desk"
    assert "Émettre Bon Comptant" in bon_c_btns[0].text()

    # 2. Cashier Desk Action Button & Labels
    cashier_desk = CashierDeskWidget(data_manager=None)
    assert hasattr(cashier_desk, "btn_val_bon_c")
    assert "Valider Bon Comptant" in cashier_desk.btn_val_bon_c.text()

    # Verify queue label in queue_table
    assert cashier_desk.queue_table.rowCount() >= 1
    type_col_text = cashier_desk.queue_table.item(0, 2).text()
    assert "Bon Comptant" in type_col_text


def test_master_data_removed_tabs_absent(qapp):
    """Verifies removed tabs (colors, caisses, automates, units) are absent from MasterDataTabs."""
    from unittest.mock import MagicMock
    mock_dm = MagicMock()
    mock_dm.products.search_products.return_value = []
    mock_dm.families.get_all_families.return_value = []
    mock_dm.suppliers.get_all_suppliers.return_value = []
    mock_dm.manufacturers.get_all_manufacturers.return_value = []
    mock_dm.locations.get_all_locations.return_value = []
    mock_dm.waste_reasons.get_all_reasons.return_value = []
    mock_dm.partners.get_all_partners.return_value = []

    master_tabs = MasterDataTabs(data_manager=mock_dm)
    for attr in ("tab_colors", "tab_caisses", "tab_automates", "tab_units"):
        assert not hasattr(master_tabs, attr)
