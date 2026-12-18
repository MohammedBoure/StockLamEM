# -*- coding: utf-8 -*-
"""Regression tests for Scenario #22: Daily Caisse keeps cancelled cash inflows and matches Session History."""

import sys
import unittest
from unittest.mock import MagicMock

from PySide6.QtWidgets import QApplication

from database.cash_session_manager import CashSessionManager
from ui.widgets.appliance_desks.caisse_recent_bons_hub import _CashSessionsHistoryDialog


def _get_qapp():
    return QApplication.instance() or QApplication(sys.argv)


class TestDailyCaisseCancelledAndHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _get_qapp()

    def test_daily_caisse_queries_keep_cancelled_cash_inflows(self):
        conn = MagicMock()
        cur = MagicMock()
        conn.cursor.return_value = cur
        db = MagicMock()
        cm = MagicMock()
        cm.__enter__.return_value = conn
        cm.__exit__.return_value = False
        db.get_db_connection.return_value = cm

        csm = CashSessionManager(db)
        cur.reset_mock()
        cur.fetchone.side_effect = [
            {
                "Cash_Session_ID": 1,
                "Session_No": "CS-01-20261218-01",
                "Terminal_ID": 1,
                "Status": "Open",
                "Opened_At": "2026-12-18 20:30:32",
                "Closed_At": None,
                "Opening_Amount": 50000.0,
                "Notes": "",
            },
            None,
            {"total": 27965.0},   # inv_cash_sales (includes cancelled 9-0006)
            {"total": 0.0},       # pos_cash_sales
            {"total": 0.0},       # inv_vrs_cash
            {"total": 15000.0},   # cp_vrs_cash (CR payment on 2-0001)
            {"cnt": 1, "total_all": 2000.0, "total_cash": 2000.0},  # decharges
            {"total": 27965.0},   # refunds_cash_out (REFUND_CAISSE 9-0006)
            {"total_in": 0.0, "total_out": 0.0},  # other treasury
            {"total_in": 0.0, "total_out": 0.0},  # pos_cash_movements
        ]
        st = csm.get_daily_caisse_status(target_date="2026-12-18")

        self.assertEqual(st["total_in"], 42965.0)
        self.assertEqual(st["decharges_out"], 2000.0)
        self.assertEqual(st["refunds_out"], 27965.0)
        self.assertEqual(st["current_balance"], 63000.0)
        self.assertEqual(st["left_in_caisse"], 63000.0)

        # Ensure NONE of the cash inflow queries exclude Status = 'Cancelled'
        executed_sql = "\n".join(str(c.args[0]) for c in cur.execute.call_args_list)
        self.assertNotIn("Status != 'Cancelled'", executed_sql)
        self.assertNotIn("Status <> 'Cancelled'", executed_sql)

    def test_sessions_history_dialog_shows_full_drawer_balance_for_open_session(self):
        dm = MagicMock()
        dm.cash_sessions.get_cash_sessions_report.return_value = [
            {
                "Cash_Session_ID": 1,
                "Session_No": "CS-01-20261218-01",
                "Opened_At": "2026-12-18 20:30:32",
                "Closed_At": None,
                "Status": "Open",
                "Opening_Amount": 50000.0,
                "Expected_Cash": 13000.0,  # Net movement delta in DB
                "Hand_Transfer_Amount": 0.0,
                "Closing_Left_In_Caisse": None,
                "Cash_Difference": None,
                "Notes": "",
            },
            {
                "Cash_Session_ID": 2,
                "Session_No": "CS-01-20261217-01",
                "Opened_At": "2026-12-17 08:00:00",
                "Closed_At": "2026-12-17 20:00:00",
                "Status": "Closed",
                "Opening_Amount": 20000.0,
                "Expected_Cash": 85000.0,  # Already full drawer balance for closed sessions
                "Hand_Transfer_Amount": 65000.0,
                "Closing_Left_In_Caisse": 20000.0,
                "Cash_Difference": 0.0,
                "Notes": "",
            },
        ]
        dm.cash_sessions.get_daily_caisse_status.return_value = {
            "session_id": 1,
            "current_balance": 63000.0,
        }

        dlg = _CashSessionsHistoryDialog(data_manager=dm)
        try:
            self.assertEqual(dlg.table.rowCount(), 2)
            # Open session displays 63 000,00 (Opening + Net), NOT 13 000,00
            open_expected_txt = dlg.table.item(0, 5).text()
            self.assertIn("63", open_expected_txt)
            self.assertIn("000", open_expected_txt)
            # Closed session keeps its stored 85 000,00
            closed_expected_txt = dlg.table.item(1, 5).text()
            self.assertIn("85", closed_expected_txt)
            self.assertIn("000", closed_expected_txt)
        finally:
            dlg.deleteLater()


if __name__ == "__main__":
    unittest.main()
