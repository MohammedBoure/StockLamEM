# -*- coding: utf-8 -*-
"""Regression tests for the redesigned Order Desk layout architecture,
pane-scoped filter bar, catalog legibility, inline client context, and zero-scroll cart."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from i18n import get_translator
from ui.widgets.appliance_desks.order_desk_view import OrderDeskWidget


@pytest.fixture(scope="module")
def styled_qapp():
    app = QApplication.instance() or QApplication([])
    root = Path(__file__).resolve().parents[1]
    cairo = root / "assets" / "fonts" / "Cairo.ttf"
    if cairo.exists():
        QFontDatabase.addApplicationFont(str(cairo))
    qss = root / "ui" / "styles.qss"
    if qss.exists():
        app.setStyleSheet(qss.read_text(encoding="utf-8"))
    return app


def _make_dm():
    dm = MagicMock()
    dm.manufacturers.get_all_manufacturers.return_value = [{"Manuf_Name": "ABBOTT"}, {"Manuf_Name": "ALEGRIA"}]
    dm.families.get_all_families.return_value = [{"Family_Name": "HORMONOLOGIE ARC"}, {"Family_Name": "CALIBRANT"}]
    dm.clients.get_all_clients.return_value = [
        {"Client_ID": 1, "Client_Name": "Labo El Amal", "Phone": "0550112233", "Address": "Alger", "Price_Tier": "Prix_1"}
    ]
    dm.serials.get_catalog_with_theoretical_stock.return_value = [
        {
            "Product_ID": 1,
            "Brand_Mark": "ABBOTT",
            "Product_Name": "ACCP ARC",
            "Category_Name": "HORMONOLOGIE ARC",
            "Primary_Ref": "REF-1001",
            "Barcode": "613001001",
            "Physical_Qty": 23,
            "Available_Theoretical_Qty": 22,
            "Unit_Price_TTC": 52360.0,
            "Price_1_TTC": 52360.0,
            "Price_2_TTC": 49700.0,
            "Price_3_TTC": 47100.0,
            "Purchase_Price_TTC": 40000.0,
        },
        {
            "Product_ID": 2,
            "Brand_Mark": "ALEGRIA",
            "Product_Name": "ALG ANTI GLIADIN IGA",
            "Category_Name": "AUTO-IMMUNE",
            "Primary_Ref": "ALG-441",
            "Barcode": "61300441",
            "Physical_Qty": 2,
            "Available_Theoretical_Qty": 1,
            "Unit_Price_TTC": 178.5,
            "Price_1_TTC": 178.5,
            "Price_2_TTC": 170.0,
            "Price_3_TTC": 160.0,
            "Purchase_Price_TTC": 100.0,
        },
    ]
    return dm


@pytest.mark.parametrize("lang", ["ar", "fr"])
def test_order_desk_overhaul_proportions_zero_cart_hscroll_and_states(styled_qapp, lang):
    tr_inst = get_translator()
    prev = tr_inst.current_language
    try:
        tr_inst.set_language(lang)
        dm = _make_dm()
        w = OrderDeskWidget(data_manager=dm)
        w.resize(1380, 740)
        w.show()
        styled_qapp.processEvents()

        # 1. Filter bar is scoped inside the Catalog panel (not spanning over the Cart)
        assert w.filter_bar.parentWidget() is w.catalog_panel
        assert w.txt_search.width() >= 210

        # 2. Catalog designation column has generous width (no severe truncation)
        assert w.table.columnWidth(1) >= 200
        assert w.table.isColumnHidden(4)

        # 3. Empty cart shows clean empty state + inline client context strip
        assert w.cart_stack.currentWidget() is w.cart_empty_state
        assert w.client_context_bar.isVisible()
        assert w.btn_select_client.isVisible()

        # 4. Adding a product switches to cart table with ZERO horizontal overflow
        w._add_product_to_session(w._active_session_id, dm.serials.get_catalog_with_theoretical_stock.return_value[0])
        styled_qapp.processEvents()
        assert w.cart_stack.currentWidget() is w.cart_table
        assert w.cart_table.rowCount() == 1
        assert w.cart_table.horizontalScrollBar().maximum() == 0
        assert w.cart_table.isColumnHidden(1)
        assert w.cart_table.isColumnHidden(2)
        assert w.cart_table.item(0, 1).text() == "REF-1001"
        assert "52" in w.lbl_total.text()

        # 5. Clearing cart restores empty state cleanly
        w._clear_current_cart()
        styled_qapp.processEvents()
        assert w.cart_stack.currentWidget() is w.cart_empty_state

        w.close()
    finally:
        tr_inst.set_language(prev)
