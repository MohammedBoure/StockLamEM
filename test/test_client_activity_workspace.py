# -*- coding: utf-8 -*-
"""Comprehensive tests for ClientManager.get_client_bons_and_payments and ClientActivityWorkspace UI."""

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from database.client_manager import ClientManager
from i18n import get_translator
from ui.widgets.clients.client_activity_workspace import ClientActivityWorkspace
from ui.widgets.clients.clients_tab import ClientsTab


class _FakeCursor:
    """Minimal dictionary cursor routing queries by SQL substring for deterministic DB logic testing."""

    def __init__(self, responses):
        self._responses = responses
        self._last = []

    def execute(self, sql, params=None):
        sql_up = " ".join(str(sql).split()).upper()
        for key, val in self._responses:
            if key.upper() in sql_up:
                self._last = val
                return
        self._last = []

    def fetchone(self):
        if isinstance(self._last, list):
            return self._last[0] if self._last else None
        return self._last

    def fetchall(self):
        if isinstance(self._last, list):
            return list(self._last)
        return [self._last] if self._last else []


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


def test_get_client_bons_and_payments_aggregates_bons_products_and_payment_statuses():
    responses = [
        (
            "FROM CLIENTS WHERE CLIENT_ID",
            [{"Client_ID": 7, "Client_Name": "Amine Electromenager", "Phone": "0551002233", "City": "Alger", "Price_Tier": "Prix_2", "Credit_Limit": 200000.0}],
        ),
        (
            "FROM CLIENT_WALLETS",
            [{"Current_Balance": 15000.0, "Real_Deposit_Balance": 15000.0, "Virtual_Credit_Balance": 0.0}],
        ),
        (
            "FROM SALES_ORDERS_THEORETICAL O",
            [
                # Active partial versement bon
                {
                    "Order_ID": 10,
                    "Order_Number": "BON-VRS-10",
                    "Client_ID": 7,
                    "Bond_Type": "BON_VERSEMENT",
                    "Total_Amount_HT": 100000.0,
                    "Total_Amount_TTC": 100000.0,
                    "Order_Status": "PARTIALLY_DISPATCHED",
                    "Payment_Method_Requested": "VERSEMENT",
                    "Order_Date": "2026-12-10",
                    "Delivery_Address": "Rouiba",
                    "Delivery_Phone": "0551002233",
                    "Delivery_Notes": "",
                    "Cancellation_Reason": "",
                    "Invoice_ID": 100,
                    "Invoice_No": "FAC-VRS-10",
                    "Invoice_Date": "2026-12-10",
                    "Invoice_Status": "Partial",
                    "Payment_Method": "Cash",
                    "Amount_Paid_Cash": 40000.0,
                    "Amount_Paid_Card": 0.0,
                    "Amount_Paid_Wallet": 0.0,
                },
                # Past completed & paid bon
                {
                    "Order_ID": 9,
                    "Order_Number": "BON-PC-09",
                    "Client_ID": 7,
                    "Bond_Type": "BON_C",
                    "Total_Amount_HT": 50000.0,
                    "Total_Amount_TTC": 50000.0,
                    "Order_Status": "COMPLETED",
                    "Payment_Method_Requested": "CASH",
                    "Order_Date": "2026-11-20",
                    "Delivery_Address": "",
                    "Delivery_Phone": "",
                    "Delivery_Notes": "",
                    "Cancellation_Reason": "",
                    "Invoice_ID": 99,
                    "Invoice_No": "FAC-C-09",
                    "Invoice_Date": "2026-11-20",
                    "Invoice_Status": "Paid",
                    "Payment_Method": "TPE",
                    "Amount_Paid_Cash": 0.0,
                    "Amount_Paid_Card": 50000.0,
                    "Amount_Paid_Wallet": 0.0,
                },
                # Cancelled bon
                {
                    "Order_ID": 8,
                    "Order_Number": "BON-CR-08",
                    "Client_ID": 7,
                    "Bond_Type": "BON_CREDIT",
                    "Total_Amount_HT": 30000.0,
                    "Total_Amount_TTC": 30000.0,
                    "Order_Status": "CANCELLED",
                    "Payment_Method_Requested": "CREDIT",
                    "Order_Date": "2026-11-15",
                    "Delivery_Address": "",
                    "Delivery_Phone": "",
                    "Delivery_Notes": "",
                    "Cancellation_Reason": "Annulé client",
                    "Invoice_ID": None,
                    "Invoice_No": None,
                    "Invoice_Date": None,
                    "Invoice_Status": None,
                    "Payment_Method": None,
                    "Amount_Paid_Cash": 0.0,
                    "Amount_Paid_Card": 0.0,
                    "Amount_Paid_Wallet": 0.0,
                },
            ],
        ),
        ("AND I.ORDER_ID IS NULL", []),
        (
            "FROM CLIENT_PAYMENTS CP",
            [
                {
                    "Payment_ID": 501,
                    "Invoice_ID": 100,
                    "Payment_Date": "2026-12-11",
                    "Amount": 20000.0,
                    "Payment_Method": "BaridiMob",
                    "Reference": "BM-01",
                    "Notes": "2e tranche",
                    "Invoice_No": "FAC-VRS-10",
                    "Invoice_Status": "Partial",
                    "Order_ID": 10,
                    "Order_Number": "BON-VRS-10",
                    "Bond_Type": "BON_VERSEMENT",
                }
            ],
        ),
        ("FROM POS_SALE_PAYMENTS P", []),
        (
            "FROM DELIVERY_EXIT_BONDS DEB",
            [{"Order_ID": 10, "Product_ID": 1, "Dispatched_Serials": "SN-A1"}],
        ),
        (
            "FROM SALES_ORDER_LINES_THEORETICAL L",
            [
                {
                    "Line_ID": 1,
                    "Order_ID": 10,
                    "Product_ID": 1,
                    "Product_Name": "Frigo 420L",
                    "Brand_Mark": "Brandt",
                    "Color_Finish": "Inox",
                    "Barcode": "613001",
                    "Primary_Ref": "BR-420",
                    "Quantity_Ordered": 2,
                    "Quantity_Dispatched": 1,
                    "Unit_Price_TTC": 50000.0,
                    "Line_Total_TTC": 100000.0,
                },
                {
                    "Line_ID": 2,
                    "Order_ID": 9,
                    "Product_ID": 2,
                    "Product_Name": "TV 50 UHD",
                    "Brand_Mark": "Iris",
                    "Color_Finish": "Noir",
                    "Barcode": "613002",
                    "Primary_Ref": "IR-50",
                    "Quantity_Ordered": 1,
                    "Quantity_Dispatched": 1,
                    "Unit_Price_TTC": 50000.0,
                    "Line_Total_TTC": 50000.0,
                },
            ],
        ),
        (
            "FROM CLIENT_WALLET_TRANSACTIONS",
            [
                {
                    "Transaction_ID": 77,
                    "Transaction_Type": "REAL_CASH_VERSEMENT",
                    "Amount": 15000.0,
                    "Balance_After": 15000.0,
                    "Source_Document_Type": "VERSEMENT",
                    "Source_Document_ID": None,
                    "Transaction_Notes": "Avance",
                    "Created_At": "2026-12-01 10:00:00",
                }
            ],
        ),
    ]

    mgr = ClientManager(_FakeDB(responses))
    res = mgr.get_client_bons_and_payments(7)

    assert res["summary"]["total_bons"] == 3
    assert res["summary"]["active_bons_count"] == 1
    assert res["summary"]["past_bons_count"] == 1
    assert res["summary"]["cancelled_bons_count"] == 1
    assert res["summary"]["total_billed"] == 150000.0
    assert res["summary"]["total_paid"] == 110000.0
    assert res["summary"]["total_remaining"] == 40000.0
    assert res["summary"]["wallet_balance"] == 15000.0

    # Active bon has 2 payments (initial 40k + subsequent 20k = 60k, remaining 40k) + 1 product with serial
    b10 = next(b for b in res["bons"] if b["order_id"] == 10)
    assert b10["is_current"] is True
    assert b10["payment_state"] == "PARTIAL"
    assert b10["total_paid"] == 60000.0
    assert b10["remaining_amount"] == 40000.0
    assert len(b10["products"]) == 1
    assert b10["products"][0]["serials"] == "SN-A1"
    assert len(b10["payments"]) == 2
    assert all(p["status"] == "PARTIAL" for p in b10["payments"])

    # Past bon is not current and PAID
    b9 = next(b for b in res["bons"] if b["order_id"] == 9)
    assert b9["is_current"] is False
    assert b9["payment_state"] == "PAID"

    # Complete payments include 2 on BON-10 (PARTIAL), 1 on BON-09 (PAID), 1 wallet deposit (WALLET_CREDIT)
    statuses = [p["status"] for p in res["payments"]]
    assert statuses.count("PARTIAL") == 2
    assert statuses.count("PAID") == 1
    assert statuses.count("WALLET_CREDIT") == 1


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


def _make_sample_dm():
    payload = {
        "client": {
            "Client_ID": 7,
            "Client_Name": "Amine Electromenager",
            "Client_Code": "1007",
            "Phone": "0551002233",
            "City": "Alger",
            "Price_Tier": "Prix_2",
            "Credit_Limit": 200000.0,
        },
        "wallet": {"current_balance": 15000.0, "real_deposit_balance": 15000.0, "virtual_credit_balance": 0.0},
        "bons": [
            {
                "bon_key": "ORD-10",
                "order_id": 10,
                "invoice_id": 100,
                "bon_number": "BON-VRS-10",
                "invoice_no": "FAC-VRS-10",
                "bon_date": "2026-12-10",
                "bond_type": "BON_VERSEMENT",
                "workflow_status": "PARTIALLY_DISPATCHED",
                "is_current": True,
                "is_cancelled": False,
                "total_ttc": 100000.0,
                "total_paid": 60000.0,
                "remaining_amount": 40000.0,
                "payment_state": "PARTIAL",
                "payment_method": "Cash",
                "delivery_address": "Rouiba",
                "delivery_phone": "0551002233",
                "cancellation_reason": "",
                "products": [
                    {
                        "product_id": 1,
                        "product_name": "Frigo 420L",
                        "brand_mark": "Brandt",
                        "color_finish": "Inox",
                        "barcode": "613001",
                        "primary_ref": "BR-420",
                        "qty_ordered": 2.0,
                        "qty_dispatched": 1.0,
                        "unit_price_ttc": 50000.0,
                        "line_total_ttc": 100000.0,
                        "serials": "SN-A1",
                    }
                ],
                "payments": [
                    {"payment_date": "2026-12-10", "payment_method": "Cash", "amount": 40000.0, "status": "PARTIAL"},
                    {"payment_date": "2026-12-11", "payment_method": "BaridiMob", "amount": 20000.0, "status": "PARTIAL"},
                ],
            },
            {
                "bon_key": "ORD-9",
                "order_id": 9,
                "invoice_id": 99,
                "bon_number": "BON-PC-09",
                "invoice_no": "FAC-C-09",
                "bon_date": "2026-11-20",
                "bond_type": "BON_C",
                "workflow_status": "COMPLETED",
                "is_current": False,
                "is_cancelled": False,
                "total_ttc": 50000.0,
                "total_paid": 50000.0,
                "remaining_amount": 0.0,
                "payment_state": "PAID",
                "payment_method": "TPE",
                "delivery_address": "",
                "delivery_phone": "",
                "cancellation_reason": "",
                "products": [
                    {
                        "product_id": 2,
                        "product_name": "TV 50 UHD",
                        "brand_mark": "Iris",
                        "color_finish": "Noir",
                        "barcode": "613002",
                        "primary_ref": "IR-50",
                        "qty_ordered": 1.0,
                        "qty_dispatched": 1.0,
                        "unit_price_ttc": 50000.0,
                        "line_total_ttc": 50000.0,
                        "serials": "",
                    }
                ],
                "payments": [
                    {"payment_date": "2026-11-20", "payment_method": "TPE", "amount": 50000.0, "status": "PAID"},
                ],
            },
        ],
        "payments": [
            {
                "payment_date": "2026-12-11",
                "bon_key": "ORD-10",
                "bon_number": "BON-VRS-10",
                "invoice_no": "FAC-VRS-10",
                "source_type": "CLIENT_PAYMENT",
                "payment_method": "BaridiMob",
                "reference": "BM-01",
                "amount": 20000.0,
                "status": "PARTIAL",
                "notes": "2e tranche",
            },
            {
                "payment_date": "2026-11-20",
                "bon_key": "ORD-9",
                "bon_number": "BON-PC-09",
                "invoice_no": "FAC-C-09",
                "source_type": "BON_INITIAL",
                "payment_method": "TPE",
                "reference": "FAC-C-09",
                "amount": 50000.0,
                "status": "PAID",
                "notes": "",
            },
        ],
        "summary": {
            "total_bons": 2,
            "active_bons_count": 1,
            "past_bons_count": 1,
            "cancelled_bons_count": 0,
            "unpaid_bons_count": 1,
            "total_billed": 150000.0,
            "total_paid": 110000.0,
            "total_remaining": 40000.0,
            "total_products_lines": 2,
            "total_units": 3.0,
            "payments_count": 2,
            "wallet_balance": 15000.0,
        },
    }
    dm = MagicMock()
    dm.clients.get_all_clients.return_value = [payload["client"]]
    dm.clients.get_clients_paged.return_value = {"items": [payload["client"]], "total_count": 1, "has_more": False}
    dm.clients.get_client_bons_and_payments.return_value = payload
    dm.bonds.get_client_wallet.return_value = payload["wallet"]
    dm.bonds.get_client_wallet_transactions.return_value = []
    return dm


@pytest.mark.parametrize("lang", ["ar", "fr"])
def test_client_activity_workspace_filters_product_search_and_cross_navigation(styled_qapp, lang):
    tr_inst = get_translator()
    prev = tr_inst.current_language
    try:
        tr_inst.set_language(lang)
        dm = _make_sample_dm()
        w = ClientActivityWorkspace(dm, client_id=7)
        w.resize(1360, 720)
        w.show()
        styled_qapp.processEvents()

        # Both bons loaded & first bon auto-selected with its products and payments displayed
        assert w.bons_table.rowCount() == 2
        assert w.products_table.rowCount() == 1
        assert "Frigo 420L" in w.products_table.item(0, 0).text()
        assert w.bon_pay_table.rowCount() == 2

        # Filter by CURRENT -> only BON-VRS-10
        w._bon_filter_btns["CURRENT"].click()
        assert w.bons_table.rowCount() == 1
        assert w.bons_table.item(0, 0).text() == "BON-VRS-10"

        # Filter by PAST -> only BON-PC-09 & inspector updates to TV 50 UHD
        w._bon_filter_btns["PAST"].click()
        assert w.bons_table.rowCount() == 1
        assert w.bons_table.item(0, 0).text() == "BON-PC-09"
        assert "TV 50 UHD" in w.products_table.item(0, 0).text()

        # Search by product name across all bons
        w._bon_filter_btns["ALL"].click()
        w.bons_search.setText("Iris")
        w._apply_bons_filter()
        assert w.bons_table.rowCount() == 1
        assert w.bons_table.item(0, 0).text() == "BON-PC-09"

        # Zero-match shows empty state with reset recovery
        w.bons_search.setText("NON_EXISTENT_XYZ")
        w._apply_bons_filter()
        assert w.bons_stack.currentWidget() is w.bons_empty
        w._reset_bons_filters()
        assert w.bons_stack.currentWidget() is w.bons_table
        assert w.bons_table.rowCount() == 2

        # Switch to Complete Payments History view
        w.btn_seg_payments.click()
        assert w.section_stack.currentIndex() == 1
        assert w.payments_table.rowCount() == 2

        # Filter payments by PAID
        w._pay_filter_btns["PAID"].click()
        assert w.payments_table.rowCount() == 1
        assert w.payments_table.item(0, 1).text() == "BON-PC-09"

        # Double-clicking payment jumps back to Bons & Products with BON-PC-09 selected
        w._on_payment_double_clicked(0, 1)
        assert w.section_stack.currentIndex() == 0
        assert w._selected_bon_key == "ORD-9"
        assert "TV 50 UHD" in w.products_table.item(0, 0).text()

        w.close()
    finally:
        tr_inst.set_language(prev)


def test_clients_tab_integrates_activity_tab_and_button(styled_qapp):
    tr_inst = get_translator()
    prev = tr_inst.current_language
    try:
        tr_inst.set_language("ar")
        dm = _make_sample_dm()
        tab = ClientsTab(data_manager=dm)
        tab.show()
        styled_qapp.processEvents()
        assert hasattr(tab, "activity_tab")
        assert hasattr(tab, "btn_activity")
        assert tab.main_tabs.count() == 4
        assert tab.main_tabs.widget(3) is tab.activity_tab

        tab.clients_table.setCurrentCell(0, 1)
        tab.open_activity_tab()
        assert tab.main_tabs.currentWidget() is tab.activity_tab
        assert tab.activity_tab.client_id == 7
        assert tab.activity_tab.bons_table.rowCount() == 2
        tab.close()
    finally:
        tr_inst.set_language(prev)
