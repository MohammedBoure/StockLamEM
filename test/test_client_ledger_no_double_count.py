# -*- coding: utf-8 -*-
"""Regression test: get_client_ledger must never double-count LEGACY_BACKFILL / POS_Sale_Payments."""

import unittest
from unittest.mock import MagicMock

from database.client_manager._ledger import ClientLedgerMixin


class _FakeLedgerManager(ClientLedgerMixin):
    def __init__(self, conn):
        self.db = MagicMock()
        cm = MagicMock()
        cm.__enter__.return_value = conn
        cm.__exit__.return_value = False
        self.db.get_db_connection.return_value = cm


class TestClientLedgerNoDoubleCount(unittest.TestCase):
    def test_no_double_deduction_when_pos_sale_payments_exists(self):
        conn = MagicMock()
        cur = MagicMock()
        conn.cursor.return_value = cur

        cur.fetchone.return_value = {"Client_ID": 3, "Client_Name": "مؤسسة السلام التجارية"}
        # Query sequence inside get_client_ledger(client_id=3) with start_date=None:
        # 1. Sales_Invoices (has_pos_payments=1)
        # 2. POS_Sale_Payments (LEGACY_BACKFILL = 20000)
        # 3. Client_Payments
        # 4. Client_Credit_Notes
        cur.fetchall.side_effect = [
            [
                {
                    "Invoice_ID": 4,
                    "Invoice_No": "FAC-CR-2600010",
                    "op_date": "2026-12-18",
                    "Total_Amount_TTC": 74970.00,
                    "Sale_Type": "POS",
                    "Status": "Validated",
                    "Bond_Settlement_Type": "BON_CREDIT",
                    "Amount_Paid_Cash": 20000.00,
                    "Amount_Paid_Card": 0.00,
                    "Amount_Paid_Wallet": 0.00,
                    "has_pos_payments": 1,
                }
            ],
            [
                {
                    "Payment_ID": 2,
                    "Payment_Method": "Cash",
                    "Amount": 20000.00,
                    "Reference": "LEGACY_BACKFILL",
                    "Invoice_No": "FAC-CR-2600010",
                    "op_date": "2026-12-18",
                }
            ],
            [],
            [],
        ]

        mgr = _FakeLedgerManager(conn)
        res = mgr.get_client_ledger(3)

        self.assertEqual(res["final_balance"], 54970.00)
        self.assertEqual(len(res["transactions"]), 2)
        self.assertEqual(res["transactions"][0]["debit"], 74970.00)
        self.assertEqual(res["transactions"][0]["balance"], 74970.00)
        self.assertEqual(res["transactions"][1]["credit"], 20000.00)
        self.assertEqual(res["transactions"][1]["reference"], "FAC-CR-2600010")
        self.assertEqual(res["transactions"][1]["balance"], 54970.00)

    def test_header_payment_still_credited_when_no_pos_sale_payments_row(self):
        conn = MagicMock()
        cur = MagicMock()
        conn.cursor.return_value = cur

        cur.fetchone.return_value = {"Client_ID": 3, "Client_Name": "مؤسسة السلام التجارية"}
        cur.fetchall.side_effect = [
            [
                {
                    "Invoice_ID": 99,
                    "Invoice_No": "FAC-CR-2600099",
                    "op_date": "2026-12-18",
                    "Total_Amount_TTC": 74970.00,
                    "Sale_Type": "POS",
                    "Status": "Validated",
                    "Bond_Settlement_Type": "BON_CREDIT",
                    "Amount_Paid_Cash": 20000.00,
                    "Amount_Paid_Card": 0.00,
                    "Amount_Paid_Wallet": 0.00,
                    "has_pos_payments": 0,
                }
            ],
            [],
            [],
            [],
        ]

        mgr = _FakeLedgerManager(conn)
        res = mgr.get_client_ledger(3)

        self.assertEqual(res["final_balance"], 54970.00)
        self.assertEqual(len(res["transactions"]), 2)
        self.assertEqual(res["transactions"][1]["credit"], 20000.00)


if __name__ == "__main__":
    unittest.main()
