# -*- coding: utf-8 -*-
"""Comprehensive tests for Caisse recent bons query, per-type dedicated hub, and 1-click printing."""

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QPushButton

from database.bond_lifecycle_manager import BondLifecycleManager
from database.cash_session_manager import CashSessionManager
from i18n import get_translator
from ui.widgets.appliance_desks.caisse_recent_bons_hub import (
    _CashSessionsHistoryDialog,
    _CloseCaisseDialog,
    _OpenCaisseDialog,
)
from ui.widgets.appliance_desks.cashier_desk_view import CashierDeskWidget


class _FakeCursor:
    def __init__(self, responses):
        self._responses = responses
        self._last = []

    def execute(self, sql, params=None):
        up = " ".join(str(sql).split()).upper()
        for key, val in self._responses:
            if key.upper() in up:
                self._last = val
                return
        self._last = []

    def fetchall(self):
        return list(self._last)

    def fetchone(self):
        return self._last[0] if self._last else None


class _FakeDB:
    def __init__(self, responses):
        self._responses = responses

    @contextmanager
    def get_db_connection(self):
        class _Conn:
            def __init__(self, responses):
                self._responses = responses

            def cursor(self, dictionary=True):
                return _FakeCursor(self._responses)

        yield _Conn(self._responses)


def test_get_caisse_recent_bons_returns_all_types_with_paid_remaining_and_lines():
    responses = [
        (
            "FROM SALES_ORDERS_THEORETICAL O",
            [
                {
                    "Order_ID": 201,
                    "Order_Number": "1-PC-0201",
                    "Client_ID": 1,
                    "Client_Name": "Client A",
                    "Client_Phone": "0550111222",
                    "Credit_Limit": 0.0,
                    "Current_Debt": 0.0,
                    "Bond_Type": "BON_C",
                    "Total_Amount_HT": 100000.0,
                    "Total_Amount_TTC": 100000.0,
                    "Status": "COMPLETED",
                    "Payment_Method_Requested": "CASH",
                    "Order_Date": "2026-12-11 00:30:00",
                    "Delivery_Address": "",
                    "Delivery_Phone": "",
                    "Invoice_ID": 10,
                    "Invoice_No": "FAC-C-201",
                    "Invoice_Date": "2026-12-11",
                    "Payment_Method": "Cash",
                    "Amount_Paid_Cash": 100000.0,
                    "Amount_Paid_Card": 0.0,
                    "Amount_Paid_Wallet": 0.0,
                    "Subsequent_Paid": 0.0,
                },
                {
                    "Order_ID": 202,
                    "Order_Number": "4-VRS-0202",
                    "Client_ID": 2,
                    "Client_Name": "Client B",
                    "Client_Phone": "0661333444",
                    "Credit_Limit": 0.0,
                    "Current_Debt": 0.0,
                    "Bond_Type": "BON_VERSEMENT",
                    "Total_Amount_HT": 150000.0,
                    "Total_Amount_TTC": 150000.0,
                    "Status": "COMPLETED",
                    "Payment_Method_Requested": "VERSEMENT",
                    "Order_Date": "2026-12-10 18:00:00",
                    "Delivery_Address": "",
                    "Delivery_Phone": "",
                    "Invoice_ID": 11,
                    "Invoice_No": "FAC-VRS-202",
                    "Invoice_Date": "2026-12-10",
                    "Payment_Method": "Cash",
                    "Amount_Paid_Cash": 50000.0,
                    "Amount_Paid_Card": 0.0,
                    "Amount_Paid_Wallet": 10000.0,
                    "Subsequent_Paid": 30000.0,
                },
            ],
        ),
        (
            "FROM SALES_ORDER_LINES_THEORETICAL L",
            [
                {"Line_ID": 1, "Order_ID": 201, "Product_ID": 5, "Product_Name": "Frigo", "Quantity_Ordered": 1, "Quantity_Dispatched": 1, "Unit_Price_TTC": 100000.0, "Line_Total_TTC": 100000.0},
                {"Line_ID": 2, "Order_ID": 202, "Product_ID": 6, "Product_Name": "TV 55", "Quantity_Ordered": 2, "Quantity_Dispatched": 2, "Unit_Price_TTC": 75000.0, "Line_Total_TTC": 150000.0},
            ],
        ),
    ]
    mgr = BondLifecycleManager(_FakeDB(responses))
    res = mgr.get_caisse_recent_bons(limit=50)
    assert len(res) == 2
    assert res[0]["Amount_Paid_So_Far"] == 100000.0
    assert res[0]["Amount_Remaining_Credit"] == 0.0
    assert len(res[0]["lines"]) == 1

    assert res[1]["Amount_Paid_So_Far"] == 90000.0
    assert res[1]["Amount_Remaining_Credit"] == 60000.0
    assert len(res[1]["lines"]) == 1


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
    recent_bons = [
        {"Order_ID": 105, "Order_Number": "1-PC-0105", "Client_ID": 1, "Client_Name": "Client PC", "Client_Phone": "0550", "Bond_Type": "BON_C", "Total_Amount_TTC": 115000.0, "Amount_Paid_So_Far": 115000.0, "Amount_Remaining_Credit": 0.0, "Status": "COMPLETED", "Order_Date": "2026-12-11 00:45", "lines": [{"Product_Name": "Frigo 420L", "Quantity_Ordered": 1, "Unit_Price_TTC": 115000.0, "Line_Total_TTC": 115000.0}]},
        {"Order_ID": 104, "Order_Number": "2-CR-0104", "Client_ID": 2, "Client_Name": "Client CR", "Client_Phone": "0661", "Bond_Type": "BON_CREDIT", "Total_Amount_TTC": 240000.0, "Amount_Paid_So_Far": 60000.0, "Amount_Remaining_Credit": 180000.0, "Status": "APPROVED_CREDIT_PENDING_DISPATCH", "Order_Date": "2026-12-10 17:20", "lines": [{"Product_Name": "Clim 18K", "Quantity_Ordered": 2, "Unit_Price_TTC": 120000.0, "Line_Total_TTC": 240000.0}]},
        {"Order_ID": 103, "Order_Number": "3-PL-0103", "Client_ID": 3, "Client_Name": "Client PL", "Client_Phone": "0770", "Bond_Type": "BON_LIVRAISON", "Total_Amount_TTC": 92000.0, "Amount_Paid_So_Far": 20000.0, "Amount_Remaining_Credit": 72000.0, "Status": "DISPATCHED_PENDING_COD", "Order_Date": "2026-12-10 14:10", "lines": [{"Product_Name": "Lave-linge", "Quantity_Ordered": 1, "Unit_Price_TTC": 92000.0, "Line_Total_TTC": 92000.0}]},
        {"Order_ID": 102, "Order_Number": "4-VRS-0102", "Client_ID": 4, "Client_Name": "Client VRS", "Client_Phone": "0555", "Bond_Type": "BON_VERSEMENT", "Total_Amount_TTC": 185000.0, "Amount_Paid_So_Far": 80000.0, "Amount_Remaining_Credit": 105000.0, "Status": "CONFIRMED_PENDING_PAYMENT", "Order_Date": "2026-12-10 11:30", "lines": [{"Product_Name": "TV 55 UHD", "Quantity_Ordered": 2, "Unit_Price_TTC": 92500.0, "Line_Total_TTC": 185000.0}]},
    ]
    dm = MagicMock()
    dm.bonds.get_caisse_order_queue.return_value = [recent_bons[2], recent_bons[3]]
    dm.bonds.get_caisse_recent_bons.return_value = recent_bons
    dm.bonds.get_client_wallet.return_value = {"current_balance": 0.0, "real_deposit_balance": 0.0, "virtual_credit_balance": 0.0}
    dm.treasury.get_accounts_by_type.return_value = []
    dm.cash_sessions.get_daily_caisse_status.return_value = {
        "date": "2026-12-15",
        "status": "OPEN",
        "session_id": 7,
        "session_no": "CS-01-20261215-01",
        "opening_amount": 5000.0,
        "cash_sales_in": 115000.0,
        "versements_in": 80000.0,
        "total_in": 195000.0,
        "decharges_out": 12000.0,
        "decharges_total": 12000.0,
        "decharges_count": 2,
        "current_balance": 188000.0,
        "hand_transfer_amount": 0.0,
        "left_in_caisse": 188000.0,
        "suggested_opening_amount": 0.0,
    }
    return dm


@pytest.mark.parametrize("lang", ["ar", "fr"])
def test_caisse_recent_bons_hub_type_cards_and_printing(styled_qapp, lang):
    tr_inst = get_translator()
    prev = tr_inst.current_language
    try:
        tr_inst.set_language(lang)
        dm = _make_dm()
        caisse = CashierDeskWidget(data_manager=dm)
        caisse.resize(1380, 760)
        caisse.show()
        styled_qapp.processEvents()

        # 1. Queue mode has enabled Print Bon button for selected pending bon
        assert caisse.btn_print_selected_bon.isEnabled()
        with patch("ui.widgets.appliance_desks.cashier_desk_view.print_bon_directly") as mock_q_print:
            caisse.btn_print_selected_bon.click()
            assert mock_q_print.call_count == 1
            assert mock_q_print.call_args[0][1]["Order_ID"] == 103

        # 2. Switch to Recent Bons & Printing Hub
        caisse.btn_mode_recent.click()
        styled_qapp.processEvents()
        assert caisse.main_stack.currentWidget() is caisse.recent_bons_hub

        hub = caisse.recent_bons_hub
        # Only the 3 requested Bon Type cards exist (BON_CREDIT is removed) + Décharges & La Caisse cards
        assert set(hub.type_cards.keys()) == {"BON_C", "BON_LIVRAISON", "BON_VERSEMENT"}
        assert "BON_CREDIT" not in hub.type_cards
        assert hub.table.rowCount() == 3
        assert all(b["Bond_Type"] != "BON_CREDIT" for b in hub._all_bons)

        # Décharges & La Caisse indicator cards + Daily Caisse summary strip display live values
        assert "12" in hub.decharges_card.lbl_total.text()
        assert "188" in hub.la_caisse_card.lbl_total.text()
        assert "5" in hub.lbl_val_opening.text()
        assert "188" in hub.lbl_val_available.text()

        # Toolbar print/PDF/products buttons are enabled immediately in both RTL and LTR
        assert hub.btn_print_selected.isEnabled()
        assert hub.btn_save_pdf.isEnabled()
        assert hub.btn_view_items.isEnabled()

        # Row print button fits cleanly inside its cell container (zero clipping)
        cell_w = hub.table.cellWidget(0, 9)
        btn_row_p = cell_w.findChild(QPushButton, "BtnRecentBonRowPrint")
        assert btn_row_p is not None
        assert cell_w.rect().contains(btn_row_p.geometry())

        # Clicking row print triggers direct PDF print for that exact bon
        with patch("ui.widgets.appliance_desks.caisse_recent_bons_hub.print_bon_directly") as mock_hub_print:
            btn_row_p.click()
            assert mock_hub_print.call_count == 1
            assert mock_hub_print.call_args[0][1]["Order_ID"] == 105

        # Clicking each dedicated type card filters exclusively to that bon type
        for btype, expected_oid in (
            ("BON_C", 105),
            ("BON_LIVRAISON", 103),
            ("BON_VERSEMENT", 102),
        ):
            hub.select_bon_type(btype)
            assert hub.table.rowCount() == 1
            assert hub._filtered_bons[0]["Order_ID"] == expected_oid

        # Show All restores all 3 supported bons
        hub.btn_show_all_types.click()
        assert hub.table.rowCount() == 3

        caisse.close()
    finally:
        tr_inst.set_language(prev)


def test_daily_caisse_open_and_close_dialogs(styled_qapp):
    # 1. Morning open dialog: 0 DA vs float with suggestion
    dlg_open = _OpenCaisseDialog(suggested_amount=15000.0)
    assert dlg_open.spn_opening.value() == 15000.0
    dlg_open.btn_mode_zero.click()
    assert dlg_open.spn_opening.value() == 0.0
    dlg_open.btn_mode_float.click()
    assert dlg_open.spn_opening.value() == 15000.0
    dlg_open.spn_opening.setValue(8500.0)
    dlg_open.txt_notes.setText("Monnaie matin")
    assert dlg_open.get_values() == {"opening_amount": 8500.0, "notes": "Monnaie matin"}

    # 2. Evening close dialog: hand transfer auto-updates left_in_caisse
    status = {
        "opening_amount": 5000.0,
        "cash_sales_in": 100000.0,
        "versements_in": 25000.0,
        "decharges_out": 10000.0,
        "current_balance": 120000.0,
    }
    dlg_close = _CloseCaisseDialog(status=status)
    assert dlg_close.spn_left_in_caisse.value() == 120000.0
    dlg_close.spn_hand_transfer.setValue(100000.0)
    assert dlg_close.spn_left_in_caisse.value() == 20000.0
    assert not dlg_close.lbl_diff_warning.isVisible()

    # Withdraw all button sets hand transfer = available and left = 0
    dlg_close.btn_withdraw_all.click()
    assert dlg_close.spn_hand_transfer.value() == 120000.0
    assert dlg_close.spn_left_in_caisse.value() == 0.0

    # Manual override on left_in_caisse with discrepancy shows inline warning
    dlg_close.spn_hand_transfer.setValue(100000.0)
    dlg_close.spn_left_in_caisse.setValue(19000.0)
    assert not dlg_close.lbl_diff_warning.isHidden()
    assert dlg_close.get_values()["hand_transfer_amount"] == 100000.0
    assert dlg_close.get_values()["left_in_caisse"] == 19000.0


def test_cash_session_manager_daily_caisse_status_and_close():
    class _DailyCursor:
        def __init__(self):
            self._last = None
            self.executed = []

        def execute(self, sql, params=None):
            up = " ".join(str(sql).split()).upper()
            self.executed.append((up, params))
            if "FROM POS_CASH_SESSIONS" in up and "STATUS = 'OPEN'" in up and "FOR UPDATE" in up:
                self._last = {"Cash_Session_ID": 7, "Session_No": "CS-01-20261215-01", "Terminal_ID": 1, "Opened_By": 1, "Opening_Amount": 5000.0, "Opened_At": "2026-12-15 08:00:00", "Notes": ""}
            elif "FROM POS_CASH_SESSIONS" in up and "STATUS = 'OPEN'" in up:
                self._last = {"Cash_Session_ID": 7, "Session_No": "CS-01-20261215-01", "Terminal_ID": 1, "Opening_Amount": 5000.0, "Opened_At": "2026-12-15 08:00:00", "Notes": ""}
            elif "CLOSING_LEFT_IN_CAISSE" in up and "SELECT" in up:
                self._last = {"Closing_Left_In_Caisse": 3000.0}
            elif "FROM SALES_INVOICES I" in up and "!= 'BON_VERSEMENT'" in up:
                self._last = {"total": 100000.0}
            elif "FROM POS_SALE_PAYMENTS P" in up:
                self._last = {"total": 0.0}
            elif "FROM SALES_INVOICES I" in up and "= 'BON_VERSEMENT'" in up:
                self._last = {"total": 20000.0}
            elif "FROM CLIENT_PAYMENTS CP" in up:
                self._last = {"total": 15000.0}
            elif "FROM DECHARGES D" in up:
                self._last = {"cnt": 2, "total_all": 10000.0, "total_cash": 10000.0}
            else:
                self._last = None

        def fetchone(self):
            return self._last

        def fetchall(self):
            return [self._last] if self._last else []

    cursor_log = []

    class _DailyDB:
        @contextmanager
        def get_db_connection(self):
            cur = _DailyCursor()
            cursor_log.append(cur)

            class _Conn:
                def cursor(self, dictionary=True):
                    return cur

                def start_transaction(self):
                    pass

                def commit(self):
                    pass

                def rollback(self):
                    pass

            yield _Conn()

    CashSessionManager._schema_checked = True
    mgr = CashSessionManager(_DailyDB())
    st = mgr.get_daily_caisse_status(target_date="2026-12-15")
    assert st["status"] == "OPEN"
    assert st["opening_amount"] == 5000.0
    assert st["cash_sales_in"] == 100000.0
    assert st["versements_in"] == 35000.0
    assert st["total_in"] == 135000.0
    assert st["decharges_total"] == 10000.0
    assert st["decharges_count"] == 2
    assert st["current_balance"] == 130000.0  # 5000 + 135000 - 10000
    assert st["suggested_opening_amount"] == 3000.0

    ok, close_res = mgr.close_daily_caisse(
        cash_session_id=7,
        hand_transfer_amount=110000.0,
        left_in_caisse=20000.0,
        user_id=1,
        notes="Remis à main",
    )
    assert ok is True
    assert close_res["opening_amount"] == 5000.0
    assert close_res["current_balance"] == 130000.0
    assert close_res["hand_transfer_amount"] == 110000.0
    assert close_res["left_in_caisse"] == 20000.0
    assert close_res["cash_difference"] == 0.0


def test_cash_sessions_history_dialog(styled_qapp):
    dm = _make_dm()
    dm.cash_sessions.get_cash_sessions_report.return_value = [
        {
            "Cash_Session_ID": 7,
            "Session_No": "CS-01-20261215-01",
            "Opened_At": "2026-12-15 08:00:00",
            "Closed_At": "2026-12-15 19:30:00",
            "Status": "Closed",
            "Opening_Amount": 5000.0,
            "Expected_Cash": 130000.0,
            "Hand_Transfer_Amount": 110000.0,
            "Closing_Left_In_Caisse": 20000.0,
            "Cash_Difference": 0.0,
            "Notes": "Remis à main",
        }
    ]
    dlg = _CashSessionsHistoryDialog(data_manager=dm)
    assert dlg.table.rowCount() == 1
    assert dlg.table.item(0, 0).text() == "CS-01-20261215-01"
    assert "110" in dlg.table.item(0, 6).text()
    assert "20" in dlg.table.item(0, 7).text()
    assert dlg.table.item(0, 9).text() == "Remis à main"
