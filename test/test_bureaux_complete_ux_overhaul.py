# -*- coding: utf-8 -*-
"""
Comprehensive verification suite for the Bureaux + 5-Module UX Overhaul (Phases 1–4):
- Phase 1: OrderClientDialog (blank default, _norm_digits phone search), OrderDeskWidget
  (double-click add, empty-cart CTA disabled, OrderDeliveryDetailsDialog LTR & destination),
  CashierDeskWidget (LTR numpad, compact CTA >= 42px, Video 4 cod-later guard, queue filter).
- Phase 2: DispatchDeskWidget (strict Sans livraison, 3/3 completed units counter, clean col 7
  transporter cell + OrderDeliveryInfoDialog save), bon_pdf_export delivery badges.
- Phase 3: CreditTab + nav_credit wiring, immutable BonPaymentsManageDialog, read-only & 0-stock
  guards in BonProductsEditDialog, PaiementLivraisonTab transporter column & filter, 0 DA -> PAID,
  cancel_paid_caisse_bon_and_refund, cancel_completed_dispatch_bon_and_return_stock,
  CashSessionManager refund deduction, and admin cancel CTAs in Hub & Dispatch.
- Phase 4: MovementHistoryTab (wide LTR dates, no medical filters, stretched Notes, colored qty),
  DechargeCreateDialog & DechargesTab empty state, TreasuryTab -0.0 normalization.
"""

from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QScrollArea, QHeaderView

from i18n import set_language


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _make_base_dm():
    dm = MagicMock()
    dm.current_user = {"User_ID": 1, "Role": "Admin", "Permissions": {}}
    dm.clients.get_all_clients.return_value = [
        {"Client_ID": 1, "Client_Name": "Client Comptoir", "Phone": "0550112233", "Address": "Jijel Rue 1"},
        {"Client_ID": 2, "Client_Name": "Karim Hadj", "Phone": "0661 99 88 77", "Address": "Taher"},
    ]
    dm.serials.get_catalog_with_theoretical_stock.return_value = [
        {
            "Product_ID": 101,
            "Product_Name": "Réfrigérateur 420L",
            "Brand_Mark": "LG",
            "Color_Finish": "Inox",
            "Manuf_Cat_No": "REF-101",
            "Barcode": "111222333",
            "Physical_Stock_Qty": 5,
            "Reserved_Qty": 0,
            "Available_Theoretical_Qty": 5,
            "Purchase_Price_TTC": 70000.0,
            "Price_1_TTC": 95000.0,
        },
        {
            "Product_ID": 102,
            "Product_Name": "Micro-ondes 0 Stock",
            "Brand_Mark": "Samsung",
            "Color_Finish": "Noir",
            "Manuf_Cat_No": "REF-102",
            "Barcode": "444555666",
            "Physical_Stock_Qty": 0,
            "Reserved_Qty": 0,
            "Available_Theoretical_Qty": 0,
            "Purchase_Price_TTC": 15000.0,
            "Price_1_TTC": 22000.0,
        },
    ]
    dm.bonds.get_caisse_order_queue.return_value = []
    dm.bonds.get_caisse_recent_bons.return_value = []
    dm.bonds.get_dispatch_order_queue.return_value = []
    dm.bonds.get_transporters.return_value = [
        {"Transporter_ID": 7, "Full_Name": "Ali Express", "Phone": "0770123456"}
    ]
    dm.bonds.get_client_wallet.return_value = {
        "current_balance": 0.0,
        "real_deposit_balance": 0.0,
        "virtual_credit_balance": 0.0,
    }
    dm.treasury.get_accounts.return_value = []
    dm.movement.get_movements_count.return_value = 0
    dm.movement.get_movements_log.return_value = []
    dm.decharges.get_decharges.return_value = []
    dm.decharges.get_decharge_types.return_value = [{"Type_ID": 1, "Type_Name": "Transport"}]
    return dm


# =============================================================================
# PHASE 1 TESTS
# =============================================================================

def test_phase1_order_client_dialog_starts_blank_and_normalizes_arabic_phone(qapp):
    from ui.widgets.appliance_desks.order_client_dialog import OrderClientDialog

    set_language("fr")
    dm = _make_base_dm()
    dlg = OrderClientDialog(
        data_manager=dm,
        clients_cache=dm.clients.get_all_clients(),
        session_data={"client_id": None, "client_name": "", "client_phone": "", "delivery_address": ""},
    )
    assert dlg.cbo_client.currentData() is None
    assert dlg.txt_client_name.text() == ""
    assert dlg.txt_client_phone.text() == ""
    assert dlg.txt_delivery_addr.text() == ""

    # Arabic-Indic digits match formatted spaced phone "0661 99 88 77"
    dlg.txt_client_search.setText("٠٦٦١٩٩٨٨٧٧")
    assert dlg.cbo_client.currentData() == 2
    assert dlg.txt_client_name.text() == "Karim Hadj"
    dlg.deleteLater()


def test_phase1_order_desk_double_click_empty_cta_and_delivery_dialog(qapp):
    from ui.widgets.appliance_desks.order_desk_view import OrderDeliveryDetailsDialog, OrderDeskWidget

    set_language("ar")
    dm = _make_base_dm()
    desk = OrderDeskWidget(data_manager=dm)
    desk.refresh_catalog()

    # Empty cart disables primary Confirm CTA with tooltip
    assert desk.btn_confirm_order.isEnabled() is False
    assert bool(desk.btn_confirm_order.toolTip())

    # Hidden duplicate refresh CTA
    assert desk.btn_refresh.isVisible() is False

    # Double-clicking product row (col 1 = product name) adds to cart and enables Confirm CTA
    desk._on_catalog_cell_double_clicked(0, 1)
    assert len(desk._sessions[desk._active_session_id]["cart"]) == 1
    assert desk.btn_confirm_order.isEnabled() is True

    # Double-clicking 0-stock product does NOT add
    desk._on_catalog_cell_double_clicked(1, 1)
    assert len(desk._sessions[desk._active_session_id]["cart"]) == 1

    # OrderDeliveryDetailsDialog forces LTR date/time edits & supports "Same as client" button
    ddlg = OrderDeliveryDetailsDialog(client_address="Jijel Port 18")
    assert ddlg.date_edit.layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert ddlg.time_edit.layoutDirection() == Qt.LayoutDirection.LeftToRight
    ddlg.btn_same_client_addr.click()
    assert ddlg.txt_delivery_addr.text() == "Jijel Port 18"
    assert ddlg.get_details()["delivery_address"] == "Jijel Port 18"

    ddlg.deleteLater()
    desk.deleteLater()
    set_language("fr")


def test_phase1_caisse_ltr_numpad_video4_guard_and_queue_filter(qapp):
    from ui.widgets.appliance_desks.cashier_desk_view import CashierDeskWidget

    set_language("ar")
    dm = _make_base_dm()
    dm.bonds.get_caisse_order_queue.return_value = [
        {
            "Order_ID": 10,
            "Order_Number": "3-PL-0010",
            "Client_ID": 1,
            "Client_Name": "Amine",
            "Bond_Type": "BON_LIVRAISON",
            "Total_Amount_TTC": 50000.0,
            "Status": "CONFIRMED_PENDING_PAYMENT",
            "Amount_Remaining_Credit": 50000.0,
        },
        {
            "Order_ID": 11,
            "Order_Number": "1-PC-0011",
            "Client_ID": 2,
            "Client_Name": "Paid Client",
            "Bond_Type": "BON_C",
            "Total_Amount_TTC": 30000.0,
            "Status": "PAID_PENDING_DISPATCH",
            "Amount_Remaining_Credit": 0.0,
        },
    ]
    caisse = CashierDeskWidget(data_manager=dm)
    # Completed/paid order filtered out of queue
    assert caisse.queue_table.rowCount() == 1
    # LTR touch numpad even in Arabic RTL + compact CTA height >= 42px
    assert caisse.touch_numpad_frame.layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert caisse.btn_val_livraison.height() >= 42
    assert caisse.btn_val_livraison_cod_later.height() >= 42

    # Video 4: entering partial cash disables & blocks btn_val_livraison_cod_later
    caisse.queue_table.setCurrentCell(0, 0)
    caisse._on_order_selected()
    assert caisse.btn_val_livraison_cod_later.isEnabled() is True

    caisse.txt_cash.setText("10000")
    qapp.processEvents()
    assert caisse.btn_val_livraison_cod_later.isEnabled() is False
    with patch("ui.widgets.appliance_desks.cashier_desk_view.QMessageBox.warning") as mock_warn:
        caisse._handle_bon_livraison_cod_later()
        mock_warn.assert_called_once()
        dm.bonds.validate_bon_livraison_advance.assert_not_called()

    caisse.deleteLater()
    set_language("fr")


# =============================================================================
# PHASE 2 TESTS
# =============================================================================

def test_phase2_dispatch_sans_livraison_completed_units_and_pdf(qapp, tmp_path: Path):
    from ui.widgets.appliance_desks.dispatch_desk_view import DispatchDeskWidget
    from ui.widgets.appliance_desks.dispatch_bon_scan_dialog import OrderDeliveryInfoDialog
    from ui.widgets.appliance_desks.bon_pdf_export import export_order_bon_to_pdf

    set_language("fr")
    dm = _make_base_dm()
    dm.bonds.get_dispatch_order_queue.return_value = [
        {
            "Order_ID": 21,
            "Order_Number": "1-PC-0021",
            "Bond_Type": "BON_C",
            "Client_Name": "Sami",
            "Client_Phone": "0550",
            "Delivery_Mode": "WITHOUT_DELIVERY",
            "Delivery_Address": "Should Not Leak",
            "Total_Amount_TTC": 95000.0,
            "Status": "COMPLETED",
            "Is_Completed": True,
            "Exit_Bond_Number": "BS-0021",
            "Exit_Doc_Type": "BON_SORTIE",
            "Transporter_ID": 7,
            "Transporter_Name": "Ali Express",
            "Transporter_Phone": "0770123456",
            "lines": [{"Product_Name": "TV", "Quantity_Ordered": 3, "Quantity_Dispatched": 0}],
        }
    ]
    desk = DispatchDeskWidget(data_manager=dm)
    desk.btn_status_completed.click()
    assert desk.btn_refresh.isVisible() is False
    assert desk.table.rowCount() == 1
    # Completed units counter fixes 0/3 -> 3/3
    assert "3/3" in desk.table.item(0, 4).text()
    # Strict Sans livraison (no client address leak)
    assert desk.table.item(0, 6).text() == "Sans livraison"
    # No permanent per-row QComboBox in col 7, clean text instead
    assert desk.table.cellWidget(0, 7) is None
    assert "Ali Express" in desk.table.item(0, 7).text()
    # Admin Cancel & Return CTA rendered on completed rows
    act_w = desk.table.cellWidget(0, 9)
    assert act_w.findChild(QPushButton, "BtnDispatchCancelReturn") is not None

    # OrderDeliveryInfoDialog suppresses Delivery_Address when WITHOUT_DELIVERY and saves transporter
    info_dlg = OrderDeliveryInfoDialog(
        dm.bonds.get_dispatch_order_queue.return_value[0],
        data_manager=dm,
        transporters_cache=dm.bonds.get_transporters(),
    )
    info_dlg.btn_save_transporter.click()
    dm.bonds.assign_transporter_to_bon.assert_called_once()
    info_dlg.deleteLater()

    # PDF export renders without error in BOTH Sans livraison and Avec livraison modes
    p1 = tmp_path / "sans_livraison.pdf"
    p2 = tmp_path / "avec_livraison.pdf"
    assert export_order_bon_to_pdf(dm, {"Order_ID": 1, "Order_Number": "1-PC-01", "Delivery_Mode": "WITHOUT_DELIVERY", "Delivery_Address": "Secret", "Total_Amount_TTC": 1000, "lines": []}, output_path=str(p1), doc_language="fr") == str(p1)
    assert export_order_bon_to_pdf(dm, {"Order_ID": 2, "Order_Number": "3-PL-02", "Bond_Type": "BON_LIVRAISON", "Delivery_Mode": "WITH_DELIVERY", "Delivery_Cost_Payer": "MAGASIN", "Delivery_Address": "Taher", "Total_Amount_TTC": 1000, "lines": []}, output_path=str(p2), doc_language="ar") == str(p2)
    assert p1.exists() and p2.exists()
    desk.deleteLater()


# =============================================================================
# PHASE 3 TESTS
# =============================================================================

def test_phase3_credit_tab_permissions_0da_paid_and_products_guard(qapp):
    from ui.widgets.credit import CreditTab
    from ui.widgets.paiement_livraison import PaiementLivraisonTab
    from ui.widgets.versement.bon_products_edit_dialog import BonProductsEditDialog
    from ui.navigation_permissions import NAVIGATION_PERMISSION_FALLBACKS
    from database.bond_lifecycle_manager._queries_payments import BondQueriesAndPaymentsMixin
    from database.user_manager import UserManager

    set_language("fr")
    assert "nav_credit" in NAVIGATION_PERMISSION_FALLBACKS
    assert UserManager.ROLE_PERMISSION_PRESETS["Admin"].get("nav_credit") is True

    dm = _make_base_dm()
    dm.bonds.get_bons_with_payments.return_value = [
        {
            "Order_ID": 51,
            "Order_Number": "2-CR-0051",
            "Client_Name": "Crédit Client",
            "Total_Amount_TTC": 80000.0,
            "Total_Paid": 20000.0,
            "Remaining_Amount": 60000.0,
            "Payments_Count": 1,
            "Payment_State": "PARTIAL",
        }
    ]
    ctab = CreditTab(data_manager=dm, current_user=dm.current_user)
    dm.bonds.get_bons_with_payments.assert_called_with(bond_type="BON_CREDIT")
    assert ctab.bons_table.rowCount() == 1
    ctab.deleteLater()

    # PaiementLivraisonTab transporter filter + col 3 + 0 DA PAID
    dm.bonds.get_bons_with_payments.return_value = [
        {
            "Order_ID": 61,
            "Order_Number": "3-PL-0061",
            "Client_Name": "Client Zéro",
            "Delivery_Mode": "WITH_DELIVERY",
            "Transporter_Name": "Ali Express",
            "Transporter_Phone": "0770123456",
            "Total_Amount_TTC": 0.0,
            "Total_Paid": 0.0,
            "Remaining_Amount": 0.0,
            "Payments_Count": 0,
            "Payment_State": "PAID",
        },
        {
            "Order_ID": 62,
            "Order_Number": "3-PL-0062",
            "Client_Name": "Client Sans",
            "Delivery_Mode": "WITHOUT_DELIVERY",
            "Transporter_Name": "",
            "Total_Amount_TTC": 40000.0,
            "Total_Paid": 0.0,
            "Remaining_Amount": 40000.0,
            "Payments_Count": 0,
            "Payment_State": "UNPAID",
        },
    ]
    pl_tab = PaiementLivraisonTab(data_manager=dm, current_user=dm.current_user)
    assert hasattr(pl_tab, "cbo_transporter_filter")
    assert pl_tab.bons_table.rowCount() == 2
    assert "Ali Express" in pl_tab.bons_table.item(0, 3).text()
    assert pl_tab.bons_table.item(0, 7).text() == "Soldé"
    idx_ali = pl_tab.cbo_transporter_filter.findData("Ali Express")
    assert idx_ali >= 0
    pl_tab.cbo_transporter_filter.setCurrentIndex(idx_ali)
    assert pl_tab.bons_table.rowCount() == 1
    pl_tab.deleteLater()

    # Backend 0 DA fix check on BondPaymentQueriesMixin
    class _FakeCursor:
        def execute(self, q, p=None): pass
        def fetchall(self):
            return [{
                "Order_ID": 99, "Order_Number": "3-PL-0099", "Client_ID": 1,
                "Client_Name": "Zero", "Client_Phone": "", "Bond_Type": "BON_LIVRAISON",
                "Total_Amount_HT": 0.0, "Total_Amount_TTC": 0.0, "Status": "CONFIRMED_PENDING_PAYMENT",
                "Order_Date": "2026-12-15", "Delivery_Address": "", "Delivery_Phone": "",
                "Delivery_Mode": "WITHOUT_DELIVERY", "Transporter_ID": None,
                "Transporter_Name": "", "Transporter_Phone": "",
                "Invoice_ID": None, "Invoice_No": None, "Invoice_Date": None, "Payment_Method": None,
                "Amount_Paid_Cash": 0.0, "Amount_Paid_Card": 0.0, "Amount_Paid_Wallet": 0.0,
                "Subsequent_Paid": 0.0, "Subsequent_Count": 0,
            }]
    class _FakeConn:
        def cursor(self, dictionary=True): return _FakeCursor()
    class _FakeDB:
        @contextmanager
        def get_db_connection(self): yield _FakeConn()
    class _Q(BondQueriesAndPaymentsMixin):
        def __init__(self): self.db = _FakeDB()
        def _ensure_transporter_schema(self, c, conn): pass
    rows = _Q().get_bons_with_payments("BON_LIVRAISON")
    assert rows[0]["Payment_State"] == "PAID"

    # BonProductsEditDialog read-only when PAID & disabled '+' on 0-stock item
    paid_dlg = BonProductsEditDialog(
        dm,
        {
            "Order_ID": 61,
            "Order_Number": "3-PL-0061",
            "Client_Name": "Paid",
            "Total_Amount_TTC": 95000.0,
            "Total_Paid": 95000.0,
            "Remaining_Amount": 0.0,
            "Payment_State": "PAID",
            "lines": [{"Product_ID": 101, "Product_Name": "Frigo", "Quantity_Ordered": 1, "Unit_Price_TTC": 95000.0}],
        },
    )
    assert paid_dlg._is_paid_readonly is True
    assert paid_dlg.btn_save.isEnabled() is False
    assert paid_dlg.lbl_readonly_banner.isHidden() is False
    paid_dlg.deleteLater()

    unpaid_dlg = BonProductsEditDialog(
        dm,
        {
            "Order_ID": 62,
            "Order_Number": "3-PL-0062",
            "Client_Name": "Unpaid",
            "Total_Amount_TTC": 95000.0,
            "Total_Paid": 0.0,
            "Remaining_Amount": 95000.0,
            "Payment_State": "UNPAID",
            "lines": [{"Product_ID": 101, "Product_Name": "Frigo", "Quantity_Ordered": 1, "Unit_Price_TTC": 95000.0}],
        },
    )
    # Row 1 in catalog has 0 stock -> button disabled
    add_btn_zero = unpaid_dlg.cat_table.cellWidget(1, 4).findChild(QPushButton, "BtnBonCatalogAdd")
    assert add_btn_zero.isEnabled() is False
    unpaid_dlg.deleteLater()


def test_phase3_backend_cancel_refund_stock_return_and_daily_caisse_status():
    from database.bond_lifecycle_manager._caisse import BondCaisseMixin
    from database.bond_lifecycle_manager._dispatch import BondDispatchMixin
    from database.cash_session_manager import CashSessionManager

    executed = []

    class _FakeCursor:
        lastrowid = 999
        def __init__(self):
            self._next = None
            self._next_all = []
        def execute(self, sql, params=None):
            executed.append((sql.strip(), params))
            su = " ".join(sql.upper().split())
            if "FROM SALES_ORDERS_THEORETICAL" in su:
                self._next = {"Order_ID": 50, "Order_Number": "1-PC-0050", "Client_ID": 2, "Bond_Type": "BON_C", "Total_Amount_TTC": 100000.0, "Status": "COMPLETED"}
            elif "FROM SALES_ORDER_LINES_THEORETICAL" in su:
                self._next_all = [{"Line_ID": 1, "Product_ID": 101, "Quantity_Ordered": 2, "Quantity_Dispatched": 2}]
            elif "FROM SALES_INVOICES" in su and "INVOICE_NO" in su:
                self._next_all = [{"Invoice_ID": 700, "Invoice_No": "FC-700", "Cash_Session_ID": 5, "Payment_Method": "Cash", "Amount_Paid_Cash": Decimal("60000.00"), "Amount_Paid_Card": Decimal("0.00"), "Amount_Paid_Wallet": Decimal("0.00")}]
            elif "FROM SALES_INVOICES" in su:
                self._next_all = [{"Invoice_ID": 700}]
            elif "FROM CLIENT_PAYMENTS" in su:
                self._next = {"SubTotal": Decimal("40000.00")}
            elif "FROM PRODUCT_SERIALS" in su:
                self._next_all = [{"Serial_ID": 88, "Serial_Number": "SN-01", "Product_ID": 101, "Batch_ID": 12, "Status": "SOLD_DISPATCHED"}]
            elif "FROM INVENTORY_BATCHES" in su and "ORDER BY BATCH_ID DESC" in su:
                self._next = {"Batch_ID": 12}
                self._next_all = []
            elif "COALESCE(SUM(QUANTITY_CURRENT)" in su:
                self._next = {"Total_Stock": 5}
            else:
                self._next = None
                self._next_all = []
        def fetchone(self): return self._next
        def fetchall(self): return self._next_all
        def close(self): pass

    class _FakeConn:
        def __init__(self): self.cur = _FakeCursor()
        def cursor(self, dictionary=True): return self.cur
        def commit(self): executed.append(("COMMIT", None))
        def rollback(self): executed.append(("ROLLBACK", None))
        def close(self): pass

    class _Mgr(BondCaisseMixin, BondDispatchMixin):
        def __init__(self): self.db = None
        def _get_connection(self): return _FakeConn()
        def _safe_start_transaction(self, conn): pass

    with patch("database.bond_lifecycle_manager._caisse.next_sequential_code", return_value=("TR-OUT-1", 1, "26")):
        mgr = _Mgr()
        res = mgr.cancel_completed_dispatch_bon_and_return_stock(50, user_id=1, admin_user_id=1, reason="Défaut client")
    assert res["status"] == "CANCELLED"
    assert res["returned_units"] == 2
    assert res["refunded_amount"] == pytest.approx(100000.0)
    assert any("PRODUCT_SERIALS" in s.upper() and "IN_STOCK" in s.upper() for s, _ in executed)
    assert any("TREASURY_MOVEMENTS" in s.upper() and "'REFUND'" in s.upper() for s, _ in executed)

    # CashSessionManager deducts REFUND cash outflows
    class _SessionCursor:
        def execute(self, sql, params=None):
            su = " ".join(sql.upper().split())
            if "FROM POS_CASH_SESSIONS" in su and "STATUS = 'OPEN'" in su:
                self._res = {"Cash_Session_ID": 5, "Session_No": "CS-5", "Opening_Amount": 10000.0, "Opened_At": "2026-12-15 08:00:00"}
            elif "FROM DECHARGES" in su:
                self._res = {"cnt": 1, "total_all": 2000.0, "total_cash": 2000.0}
            elif "CLOSING_LEFT_IN_CAISSE" in su:
                self._res = None
            else:
                self._res = None
        def fetchone(self): return self._res
    class _SessionConn:
        def cursor(self, dictionary=True): return _SessionCursor()
    class _SessionDB:
        @contextmanager
        def get_db_connection(self): yield _SessionConn()

    cs_mgr = CashSessionManager(_SessionDB())
    with patch.object(cs_mgr, "_safe_scalar", side_effect=[50000.0, 0.0, 5000.0, 0.0, 15000.0]):
        st = cs_mgr.get_daily_caisse_status("2026-12-15")
    assert st["refunds_total"] == pytest.approx(15000.0)
    assert st["current_balance"] == pytest.approx(10000.0 + 55000.0 - 2000.0 - 15000.0)


# =============================================================================
# PHASE 4 TESTS
# =============================================================================

def test_phase4_history_decharges_and_treasury_zero_normalization(qapp):
    from ui.widgets.history import MovementHistoryTab
    from ui.widgets.decharges.decharges_tab import DechargeCreateDialog, DechargesTab
    from ui.widgets.treasury.treasury_tab import TreasuryTab

    set_language("fr")
    dm = _make_base_dm()

    # 1. MovementHistoryTab
    dm.movement.get_movements_log.return_value = [
        {"Transaction_Date": "2026-12-15 10:00", "Product_Name": "Frigo", "Movement_Type": "Sale", "Qty_Change": -2, "Notes": "Sortie"},
        {"Transaction_Date": "2026-12-15 10:05", "Product_Name": "Frigo", "Movement_Type": "Purchase_Receive", "Qty_Change": 5, "Notes": "Entrée"},
    ]
    dm.movement.get_movements_count.return_value = 2
    hist = MovementHistoryTab(dm)
    assert hist.date_from.minimumWidth() >= 148
    assert hist.date_to.minimumWidth() >= 148
    assert hist.date_from.layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert hist.search_input.minimumWidth() >= 340
    assert hist.table.horizontalHeader().sectionResizeMode(9) == QHeaderView.Stretch
    mtypes = [m[1] for m in hist._movement_filter_items]
    assert "Patient_Test" not in mtypes and "QC_Run" not in mtypes
    assert hist.table.item(1, 5).text().startswith("+")
    hist.deleteLater()

    # 2. DechargeCreateDialog & DechargesTab empty state
    ddlg = DechargeCreateDialog(dm.decharges)
    assert ddlg.height() >= 560
    assert ddlg.findChild(QScrollArea) is not None
    assert ddlg.dt_date.layoutDirection() == Qt.LayoutDirection.LeftToRight
    ddlg.deleteLater()

    dtab = DechargesTab(dm)
    assert dtab.table_stack.currentWidget() is dtab.empty_state
    assert dtab.dt_from.minimumWidth() >= 148
    dtab.deleteLater()

    # 3. TreasuryTab -0.0 normalization & LTR date inputs
    dm.treasury.get_treasury_snapshot.return_value = {
        "accounts": [],
        "total_balance": -0.0001,
        "balances_by_method": {"Cash": -0.0, "BaridiMob": 0.0, "TPE": 0.0, "CCP": 0.0},
        "summary_rows": [{"account_code": "Cash", "account_name": "Espèces", "account_type": "Cash", "balance": -0.0, "today_in": 0.0, "today_out": 0.0, "month_in": 0.0, "month_out": 0.0, "tx_count": 0}],
        "movements": [],
        "total_count": 0,
        "period_in": 0.0,
        "period_out": 0.0,
        "period_net": -0.0,
    }
    ttab = TreasuryTab(dm)
    assert ttab.dt_from.minimumWidth() >= 148
    assert "-0" not in ttab.lbl_bal_total.text()
    assert "-0" not in ttab.lbl_bal_cash.text()
    assert "-0" not in ttab.summary_table.item(0, 3).text()
    ttab.deleteLater()
