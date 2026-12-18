# -*- coding: utf-8 -*-
"""Regression tests for Scenario #17B: no double-charge when using Avoir with BaridiMob/Card/Cash."""

import sys
import unittest
from decimal import Decimal
from unittest.mock import MagicMock

from PySide6.QtWidgets import QApplication

from database.bond_lifecycle_manager._caisse import BondCaisseMixin
from ui.widgets.appliance_desks.cashier_desk_view import CashierDeskWidget


def _get_qapp():
    return QApplication.instance() or QApplication(sys.argv)


class _FakeCaisseMgr(BondCaisseMixin):
    def __init__(self, total_ttc: Decimal):
        self.db = MagicMock()
        self.conn = MagicMock()
        self.cur = MagicMock()
        self.conn.cursor.return_value = self.cur
        self.cur.fetchone.return_value = {
            "Order_ID": 18,
            "Order_Number": "10-0002",
            "Client_ID": 10,
            "Bond_Type": "BON_C",
            "Total_Amount_TTC": total_ttc,
            "Status": "CONFIRMED_PENDING_PAYMENT",
        }
        self.cur.lastrowid = 99
        self.debited = []
        self.events = []

    def _get_connection(self):
        return self.conn

    def _ensure_bond_enum_schema(self, cursor, conn):
        pass

    def _safe_start_transaction(self, conn):
        pass

    def _resolve_cash_session_id(self, cursor, cash_session_id):
        return cash_session_id

    def _normalize_bon_payment_method(self, payment_method, cursor):
        return payment_method

    def _debit_client_wallet_locked(self, cursor, client_id, amount, invoice_id, user_id, reason, wallet_source="AUTO"):
        self.debited.append((client_id, amount, wallet_source))

    def log_bon_event(self, cursor, **kwargs):
        self.events.append(kwargs)


class TestAvoirBaridiMobNoDoubleCharge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _get_qapp()

    def _inserted_invoice_params(self, mgr: _FakeCaisseMgr):
        for call in mgr.cur.execute.call_args_list:
            sql = call.args[0]
            if "INSERT INTO Sales_Invoices" in sql:
                return call.args[1]
        self.fail("INSERT INTO Sales_Invoices not executed")

    def test_backend_caps_baridimob_to_zero_when_avoir_covers_full_total(self):
        mgr = _FakeCaisseMgr(Decimal("27965.00"))
        res = mgr.validate_bon_c_cash(
            order_id=18,
            cashier_user_id=1,
            cash_session_id=1,
            amount_paid_cash=Decimal("0.00"),
            amount_paid_card=Decimal("27965.00"),
            amount_paid_wallet=Decimal("27965.00"),
            payment_method="BaridiMob",
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["net_cash_retained"], 0.0)
        self.assertEqual(res["card_retained"], 0.0)
        self.assertEqual(res["wallet_debited"], 27965.0)
        self.assertEqual(res["change_due"], 0.0)

        params = self._inserted_invoice_params(mgr)
        # Last 3 params: Amount_Paid_Cash, Amount_Paid_Card, Amount_Paid_Wallet
        self.assertEqual(params[-3], Decimal("0.00"))
        self.assertEqual(params[-2], Decimal("0.00"))
        self.assertEqual(params[-1], Decimal("27965.00"))
        self.assertEqual(mgr.debited, [(10, Decimal("27965.00"), "AUTO")])

    def test_backend_partial_avoir_plus_baridimob_updates_expected_card(self):
        mgr = _FakeCaisseMgr(Decimal("74970.00"))
        res = mgr.validate_bon_c_cash(
            order_id=18,
            cashier_user_id=1,
            cash_session_id=5,
            amount_paid_cash=Decimal("0.00"),
            amount_paid_card=Decimal("19635.00"),
            amount_paid_wallet=Decimal("55335.00"),
            payment_method="BaridiMob",
        )
        self.assertEqual(res["card_retained"], 19635.0)
        self.assertEqual(res["wallet_debited"], 55335.0)
        self.assertEqual(res["net_cash_retained"], 0.0)
        self.assertEqual(res["change_due"], 0.0)

        params = self._inserted_invoice_params(mgr)
        self.assertEqual(params[-2], Decimal("19635.00"))
        self.assertEqual(params[-1], Decimal("55335.00"))

        session_updates = [
            c.args[1] for c in mgr.cur.execute.call_args_list if "UPDATE POS_Cash_Sessions" in c.args[0]
        ]
        self.assertEqual(session_updates, [(Decimal("0.00"), Decimal("19635.00"), 5)])

    def test_backend_cash_overpayment_returns_change_only(self):
        mgr = _FakeCaisseMgr(Decimal("65450.00"))
        res = mgr.validate_bon_c_cash(
            order_id=18,
            cashier_user_id=1,
            cash_session_id=1,
            amount_paid_cash=Decimal("100000.00"),
            amount_paid_card=Decimal("0.00"),
            amount_paid_wallet=Decimal("0.00"),
            payment_method="Cash",
        )
        self.assertEqual(res["net_cash_retained"], 65450.0)
        self.assertEqual(res["change_due"], 34550.0)
        self.assertEqual(res["card_retained"], 0.0)
        self.assertEqual(res["wallet_debited"], 0.0)

    def test_ui_wallet_toggle_zeroes_and_caps_tendered_input(self):
        dm = MagicMock()
        dm.bonds.get_pending_orders_for_caisse.return_value = []
        dm.clients.get_client_wallet_balance.return_value = {"current_balance": 121380.0}
        view = CashierDeskWidget(dm)
        try:
            view._selected_order = {
                "Order_ID": 18,
                "Order_Number": "10-0002",
                "Client_ID": 10,
                "Client_Name": "سمير بوعلام",
                "Bond_Type": "BON_C",
                "Status": "CONFIRMED_PENDING_PAYMENT",
                "Total_Amount_TTC": 27965.0,
            }
            view._wallet_info = {"current_balance": 121380.0, "real_deposit_balance": 0.0, "virtual_credit_balance": 121380.0}
            view.txt_cash.setText("27965")
            view.cb_wallet.setEnabled(True)
            view.cb_wallet.setChecked(True)
            self.assertEqual(view.txt_cash.text(), "0")
            self.assertEqual(view._current_remaining_due, 0.0)

            # Now partial avoir case: total 74970, wallet 55335 -> txt_cash becomes 19635
            view.cb_wallet.setChecked(False)
            view._selected_order["Total_Amount_TTC"] = 74970.0
            view._wallet_info = {"current_balance": 55335.0, "real_deposit_balance": 0.0, "virtual_credit_balance": 55335.0}
            view.txt_cash.setText("74970")
            view.cb_wallet.setChecked(True)
            self.assertEqual(view.txt_cash.text(), "19635")
            self.assertEqual(view._current_remaining_due, 19635.0)
        finally:
            view.deleteLater()


if __name__ == "__main__":
    unittest.main()
