# -*- coding: utf-8 -*-
"""
test/test_small_screens_and_products_cleanup.py
================================================
Regression tests for:
1. Small-screen responsiveness across main views (DechargesTab, ClientsTab, etc.)
2. Responsive QDialog sizing & QScrollArea wrapping (BaseDialog, ProductDialog, etc.)
3. ProductsTab column cleanup (removing Stock Unit, Order Unit, Temperature, Automate, Sales Group)
4. Complete removal of the Sales Groups (POS_Priority_Group / Groupe Vente) system in UI.
"""

import os
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QScrollArea, QVBoxLayout

from ui.theme_tokens import fit_dialog_to_screen, install_dialog_screen_fit_filter
from ui.widgets.decharges.decharges_tab import DechargeCreateDialog, DechargesTab
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.inventory.tabs_batches import BatchesTab
from ui.widgets.master_data.dialogs import BaseDialog, ProductDialog, SupplierDialog
from ui.widgets.master_data.products_tab import ProductsTab


@pytest.fixture(scope="module")
def qapp():
    os.environ["PYTEST_CURRENT_TEST"] = "1"
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_mock_dm():
    dm = MagicMock()
    dm.manufacturers.get_all_manufacturers.return_value = [{"Manuf_ID": 1, "Manuf_Name": "Bosch"}]
    dm.families.get_all_families.return_value = [{"Family_ID": 1, "Family_Name": "Froid"}]
    dm.automates.get_all_automates.return_value = []
    dm.suppliers.get_all_suppliers.return_value = []
    dm.locations.get_all_locations_flat.return_value = []
    dm.products.search_products.return_value = [
        {
            "Product_ID": 10,
            "Product_Name": "Réfrigérateur Bosch 400L",
            "Primary_Ref": "KGN39VLEB",
            "Family_Name": "Froid",
            "Manuf_Name": "Bosch",
            "Stock_Unit": "U",
            "Ordering_Unit": "Carton",
            "Minimum_Stock_Level": 2,
            "Storage_Temp_Req": "Sec",
            "Preferred_Automate_ID": None,
            "Show_In_Alerts": True,
            "POS_Priority_Group": 1,
        }
    ]
    dm.batches.get_all_batches_with_details.return_value = [
        {
            "Batch_ID": 1,
            "Product_ID": 10,
            "Product_Name": "Réfrigérateur Bosch 400L",
            "Quantity_Current": 5,
            "Theoretical_Reserved_Qty": 1,
            "Available_Qty": 4,
            "Stock_Unit": "U",
            "Unit_Price_Received": 50000.0,
            "Selling_Price_HT": 65000.0,
            "Lot_Number": "LOT-1",
            "Internal_Barcode": "100000000001",
            "Location_ID": 1,
            "Location_Name": "Dépôt",
            "POS_Priority_Group": 2,
        }
    ]
    dm.decharges.get_all_types.return_value = [{"Type_ID": 1, "Type_Name": "Transport"}]
    dm.decharges.get_decharges.return_value = []
    return dm


def test_dialog_screen_fit_clamps_oversized_dialogs(qapp):
    install_dialog_screen_fit_filter(qapp)
    avail = qapp.primaryScreen().availableGeometry()

    dlg = QDialog()
    dlg.setMinimumSize(3000, 2000)
    dlg.setMaximumSize(3000, 2000)
    dlg.resize(3000, 2000)
    fit_dialog_to_screen(dlg, margin=24)

    assert dlg.minimumWidth() <= avail.width() - 24
    assert dlg.minimumHeight() <= avail.height() - 24
    assert dlg.width() <= avail.width() - 24
    assert dlg.height() <= avail.height() - 24
    dlg.deleteLater()


def test_base_and_product_dialog_scrollable_and_compact(qapp):
    base = BaseDialog("master_data.dialogs.product.title")
    assert base.findChild(QScrollArea) is not None
    base.deleteLater()

    dlg = ProductDialog(
        manufacturers=[{"Manuf_ID": 1, "Manuf_Name": "Bosch"}],
        automates=[],
        families=[{"Family_ID": 1, "Family_Name": "Froid"}],
        packaging_units=[],
        data={"Product_ID": 1, "Product_Name": "TV", "Family_ID": 1, "Manuf_ID": 1},
    )
    assert dlg.minimumWidth() < 900
    assert dlg.minimumHeight() < 700
    assert not hasattr(dlg, "pos_priority_group_spin")
    payload = dlg.get_data()
    assert "POS_Priority_Group" not in payload
    dlg.deleteLater()

    sup = SupplierDialog()
    assert sup.findChild(QScrollArea) is not None
    sup.deleteLater()


def test_decharges_tab_responsive_filter_and_kpi_grid(qapp):
    dm = _make_mock_dm()
    tab = DechargesTab(dm)

    # Filter bar uses wrapping FlowLayout
    flow_layouts = tab.findChildren(FlowLayout)
    assert len(flow_layouts) >= 1

    # Narrow resize switches KPI grid to 2x2
    tab.show()
    tab.resize(640, 500)
    qapp.processEvents()
    assert tab._kpi_is_2x2 is True

    # Wide resize switches KPI grid to 4x1
    tab.resize(1100, 600)
    qapp.processEvents()
    assert tab._kpi_is_2x2 is False

    # Header card must stay compact and keep title/subtitle visible with positive width
    hdr = tab.lbl_title.parentWidget().parentWidget()
    assert hdr.height() < 120
    assert tab.lbl_title.width() > 80
    assert tab.lbl_subtitle.width() > 80

    # Create dialog uses scroll area for small screens
    dlg = DechargeCreateDialog(dm.decharges)
    assert dlg.findChild(QScrollArea) is not None
    dlg.deleteLater()
    tab.close()
    tab.deleteLater()


def test_products_tab_removes_unwanted_columns(qapp):
    dm = _make_mock_dm()
    tab = ProductsTab(dm)

    assert tab.table.columnCount() == 7
    assert tab.table.isColumnHidden(0)
    assert tab.table.rowCount() == 1
    assert tab.table.item(0, 1).text() == "Réfrigérateur Bosch 400L"
    assert tab.table.item(0, 2).text() == "KGN39VLEB"
    assert tab.table.item(0, 3).text() == "Froid"
    assert tab.table.item(0, 4).text() == "Bosch"
    assert tab.table.item(0, 5).text() == "2"

    # None of the removed columns should exist in headers
    headers = [tab.table.horizontalHeaderItem(c).text() for c in range(tab.table.columnCount())]
    for forbidden in ("وحدة المخزون", "وحدة الطلب", "درجة الحرارة", "الجهاز المفضل", "مجموعة البيع",
                      "Unité Stock", "Unité Commande", "Température", "Automate Préféré", "Groupe Vente"):
        assert forbidden not in headers

    tab.deleteLater()


def test_batches_tab_removes_sales_group_system(qapp):
    dm = _make_mock_dm()
    tab = BatchesTab(dm)
    tab.load_data()

    assert not hasattr(tab, "combo_priority_group")
    assert not hasattr(tab, "open_assign_pos_group")
    assert tab.table.isColumnHidden(23)
    # Qté Dispo at col 25 remains intact
    assert tab.table.horizontalHeader().visualIndex(25) == 2

    export_cols, _ = tab.get_table_data()
    assert "Groupe Vente" not in export_cols
    assert "مجموعة البيع" not in export_cols

    tab.deleteLater()


def test_reception_dialog_requires_and_persists_base_selling_price(qapp):
    from unittest.mock import patch
    from ui.widgets.procurement.reception_dialog.reception_dialog import ReceptionDialog

    mock_mgr = MagicMock()
    mock_mgr.products.get_all_products.return_value = [
        {
            "Product_ID": 10,
            "Product_Name": "Réfrigérateur Bosch",
            "Stock_Unit": "U",
            "Default_Selling_Price_HT": 68000.0,
        }
    ]
    mock_mgr.locations = MagicMock()
    mock_mgr.reception = MagicMock()
    mock_mgr.reception.add_reception_line.return_value = (True, "OK")
    mock_mgr.reception.get_reception_full_details.return_value = {
        "Header": {"BR_ID": 9, "Supplier_ID": 1, "Supplier_Name": "Fournisseur"},
        "Batches": [
            {
                "Batch_ID": 90,
                "Product_ID": 10,
                "Product_Name": "Réfrigérateur Bosch",
                "Location_ID": 1,
                "Location_Name": "Dépôt",
                "Quantity_Initial": 2,
                "Unit_Price_Received": 50000.0,
                "Selling_Price_HT": 72000.0,
                "Tax_Rate_Percent": 0.0,
                "Discount_Percent": 0.0,
                "Lot_Number": "LOT-9",
                "Internal_Barcode": "BR9-001",
                "Stock_Unit": "U",
            }
        ],
    }

    dlg = ReceptionDialog(
        po_data={"PO_ID": 1, "Supplier_Name": "Fournisseur", "Supplier_ID": 1},
        locations_list=[{"Location_ID": 1, "Location_Name": "Dépôt"}],
        location_manager=mock_mgr.locations,
        manager=mock_mgr,
        printer_manager=MagicMock(),
    )
    dlg.br_id = 9
    dlg.toggle_inputs_state(True)

    # Selecting product prefills base selling price
    dlg.cb_product.setCurrentIndex(1)
    assert dlg.inp_sell_price.value() == 68000.0

    # Zero selling price triggers validation warning and blocks submit
    dlg.inp_qty.setValue(2)
    dlg.inp_price.setValue(50000.0)
    dlg.inp_sell_price.setValue(0.0)
    with patch("ui.widgets.procurement.reception_dialog.reception_dialog_logic.QMessageBox.warning") as mock_warn:
        dlg.add_item_to_table()
        assert mock_warn.called
        assert not mock_mgr.reception.add_reception_line.called

    # Valid selling price saves Selling_Price_HT and displays it in table col 15
    dlg.inp_sell_price.setValue(72000.0)
    with patch.object(dlg.cb_location, "get_current_location_id", return_value=1):
        dlg.add_item_to_table()

    mock_mgr.reception.add_reception_line.assert_called_once()
    payload = mock_mgr.reception.add_reception_line.call_args[0][0]
    assert payload["Selling_Price_HT"] == 72000.0
    assert dlg.table_items.columnCount() == 16
    assert dlg.table_items.rowCount() == 1
    assert "72" in dlg.table_items.item(0, 15).text()

    # Load item for edit populates inp_sell_price
    dlg.table_items.selectRow(0)
    dlg.load_item_for_edit()
    assert dlg.inp_sell_price.value() == 72000.0

    dlg.deleteLater()


def test_quick_add_dialog_hides_lot_and_external_barcode(qapp):
    from ui.widgets.inventory.tabs_batches.quick_add_dialog import QuickAddDialog

    mgr = _make_mock_dm()
    mgr.products.get_all_products.return_value = [
        {"Product_ID": 10, "Product_Name": "TV 55", "Default_Selling_Price_HT": 85000.0}
    ]
    dlg = QuickAddDialog(mgr)

    assert dlg.lbl_lot.isHidden()
    assert dlg.inp_lot.isHidden()
    assert dlg.lbl_ext_bc.isHidden()
    assert dlg.inp_barcode.isHidden()

    dlg.cb_product.setCurrentIndex(1)
    data = dlg.get_data()
    assert data["Lot_Number"].startswith("LOT-")
    assert data["External_Barcode"] == ""
    dlg.deleteLater()


def test_navbar_excludes_reclamations_button_while_procurement_keeps_tab(qapp):
    from unittest.mock import patch
    from i18n import get_language, set_language
    from ui.main_window import MainWindow

    dm = _make_mock_dm()
    admin_user = {
        "Role": "Admin",
        "Permissions": {
            "nav_dashboard": True,
            "nav_procurement": True,
            "tab_proc_po": True,
            "tab_proc_reclamation": True,
        },
    }
    prev_lang = get_language()
    prev_dir = qapp.layoutDirection()
    try:
        with patch("ui.main_window.AutoBackupWorker"), \
             patch("ui.widgets.dashboard.dashboard_view.DashboardTab.refresh_all"), \
             patch("PySide6.QtWidgets.QMessageBox.question"):
            win = MainWindow(data_manager=dm, current_user=admin_user)

        assert win.nav_group.button(8) is None
        assert 8 not in win.nav_text_keys

        win.switch_page(2)
        proc_widget = win.content_area.currentWidget()
        assert hasattr(proc_widget, "reclamation_tab")
        tab_widgets = [proc_widget.tabs.widget(i) for i in range(proc_widget.tabs.count())]
        assert proc_widget.reclamation_tab in tab_widgets
        win.deleteLater()
    finally:
        set_language(prev_lang)
        qapp.setLayoutDirection(prev_dir)


def test_bureaux_order_desk_shows_products_in_arabic_and_wraps_filter_bar(qapp):
    from unittest.mock import patch
    from PySide6.QtCore import Qt
    from i18n import get_language, set_language
    from database.serial_tracking_manager import SerialTrackingManager
    from ui.widgets.appliance_desks.appliance_workflow_tab import ApplianceWorkflowTab

    prev_lang = get_language()
    prev_dir = qapp.layoutDirection()
    try:
        set_language("ar")
        dm = _make_mock_dm()
        dm.serials.get_catalog_with_theoretical_stock.return_value = [
            {
                "Product_ID": 101,
                "Brand_Mark": "LG",
                "Product_Name": "Lave-linge DirectDrive",
                "Category_Name": "Lave-linge",
                "Primary_Ref": "LG-900",
                "Color_Finish": "Blanc",
                "Physical_Qty": 6,
                "Reserved_Qty": 0,
                "Available_Theoretical_Qty": 6,
                "Unit_Price_TTC": 82000.0,
                "Price_1_TTC": 82000.0,
                "Price_2_TTC": 78000.0,
                "Price_3_TTC": 75000.0,
                "Barcode": "8806098321092",
            }
        ]
        dm.bonds.get_caisse_order_queue.return_value = []
        dm.bonds.get_dispatch_order_queue.return_value = []

        with patch("ui.widgets.appliance_desks.order_desk_view.QSettings"):
            tab = ApplianceWorkflowTab(
                db_manager=dm,
                user_permissions={"tab_desk_order", "tab_desk_caisse", "tab_desk_dispatch"},
            )
        tab.resize(840, 620)
        tab.show()
        qapp.processEvents()

        od = tab.order_desk
        assert od.cbo_mark.currentText() == "الكل"
        assert len(od._catalog_filtered_items) == 1
        assert od.table.rowCount() == 1
        assert od.table.isVisible()

        fb = od.txt_search.parentWidget()
        assert fb.maximumHeight() > 54
        assert fb.height() >= fb.layout().heightForWidth(fb.width())
        assert tab.desk_tabs.cornerWidget(Qt.TopLeftCorner) is tab.corner_frame

        # Switching tabs refreshes badges & focuses Dispatch search cleanly without txt_scan AttributeError
        tab.desk_tabs.setCurrentWidget(tab.dispatch_desk)
        qapp.processEvents()
        dd = tab.dispatch_desk
        assert dd.txt_order_search.parentWidget().height() >= dd.txt_order_search.height()

        # Verify backend wildcard filtering accepts Arabic 'الكل'
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            {
                "Product_ID": 101,
                "Product_Name": "Lave-linge DirectDrive",
                "Brand_Mark": "LG",
                "Category_Name": "Lave-linge",
                "Color_Finish": "Blanc",
                "Barcode": "8806098321092",
                "Physical_Qty": 6,
                "Reserved_Qty": 0,
                "Batch_Selling_Price_HT": 68907.56,
                "Default_Selling_Price_HT": 68907.56,
                "Selling_TVA_Percent": 19.0,
            }
        ]
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_db = MagicMock()
        mock_db.get_db_connection.return_value.__enter__.return_value = mock_conn
        stm = SerialTrackingManager(mock_db)
        rows = stm.get_catalog_with_theoretical_stock(
            brand_mark="الكل", category_name="الكل", color_finish="الكل", only_available=True
        )
        assert len(rows) == 1

        tab.deleteLater()
    finally:
        set_language(prev_lang)
        qapp.setLayoutDirection(prev_dir)
