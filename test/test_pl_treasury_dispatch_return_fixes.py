import os
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PYTEST_CURRENT_TEST"] = "1"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

from database.bond_lifecycle_manager import BondLifecycleManager
from database.treasury_manager._snapshot import TreasurySnapshotMixin
from ui.widgets.appliance_desks.jijel_locations import JijelLocationPicker
from ui.widgets.appliance_desks.order_client_dialog import OrderClientDialog
from ui.widgets.appliance_desks.order_desk_view import OrderDeliveryDetailsDialog
from ui.widgets.versement.bon_money_choice_dialog import BonMoneyChoiceDialog
from ui.widgets.versement.bon_payments_workspace import BonPaymentsWorkspaceWidget


class _FakeTreasury(TreasurySnapshotMixin):
    def __init__(self, inv_rows, cp_rows, tm_rows):
        self._inv_rows = inv_rows
        self._cp_rows = cp_rows
        self._tm_rows = tm_rows

    def _get_connection(self):
        return MagicMock()

    def _close_conn(self, _conn):
        pass

    def _fetch_accounts_with_cursor(self, _cursor, active_only=False):
        return [{"Account_Code": "Cash", "Account_Type": "Cash", "Account_Name": "Caisse (Espèces)"}]

    def list_accounts(self, active_only=False):
        return self._fetch_accounts_with_cursor(None, active_only=active_only)

    @staticmethod
    def resolve_payment_account(method, accounts_map=None):
        return ("Cash", "Cash")

    def _safe_fetch_all(self, _cursor, sql: str, _params=()):
        if "FROM Sales_Invoices i" in sql:
            return list(self._inv_rows)
        if "FROM Client_Payments cp" in sql:
            return list(self._cp_rows)
        if "FROM Treasury_Movements t" in sql:
            return list(self._tm_rows)
        return []


class TestPlTreasuryDispatchReturnFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def test_treasury_keeps_cash_inflows_for_cancelled_avoir_and_nets_refund_to_zero(self):
        inv_cancelled = {
            "Invoice_ID": 3,
            "Invoice_No": "BL-LIV-2600005",
            "Order_ID": 5,
            "Invoice_Date": "2026-12-18",
            "Created_At": "2026-12-18 16:15:00",
            "Status": "Cancelled",
            "Payment_Method": "Cash",
            "Bond_Settlement_Type": "BON_LIVRAISON",
            "Amount_Paid_Cash": 121380.00,
            "Amount_Paid_Card": 0.00,
            "Order_Number": "10-0001",
            "Client_Name": "Samir",
            "Operator_Name": "Admin",
        }
        # 1. CLIENT_AVOIR: no Treasury OUT movement -> drawer still holds +121,380 DA
        snap_avoir = _FakeTreasury([inv_cancelled], [], []).get_treasury_snapshot()
        self.assertEqual(snap_avoir["total_balance"], 121380.00)
        self.assertEqual(snap_avoir["balances_by_method"]["Cash"], 121380.00)

        # 2. REFUND_CAISSE: explicit TR-OUT REFUND offsets historical +121,380 DA -> exact 0.00 DA (not -121,380!)
        tr_out = {
            "Movement_ID": 9,
            "Movement_Code": "TR-OUT-1",
            "Direction": "OUT",
            "Operation_Type": "REFUND",
            "Payment_Method": "Cash",
            "Amount": 121380.00,
            "Category": "Remboursement",
            "Reason": "Annulation",
            "Reference": "10-0001",
            "Counterparty": "Samir",
            "Movement_Date": "2026-12-18 16:25:00",
            "Created_At": "2026-12-18 16:25:00",
            "Operator_Name": "Admin",
        }
        snap_refund = _FakeTreasury([inv_cancelled], [], [tr_out]).get_treasury_snapshot()
        self.assertEqual(snap_refund["total_balance"], 0.00)
        self.assertEqual(snap_refund["balances_by_method"]["Cash"], 0.00)

    def test_settle_bon_livraison_cod_checks_real_dispatch_before_completed(self):
        executed = []

        class _CodCursor:
            def __init__(self, dispatched_qty: int):
                self._dispatched = dispatched_qty
                self._last_sql = ""

            def execute(self, sql, params=()):
                self._last_sql = " ".join(sql.split())
                executed.append((self._last_sql, params))

            def fetchone(self):
                if "FROM Sales_Invoices" in self._last_sql:
                    return {
                        "Invoice_ID": 3,
                        "Order_ID": 5,
                        "Client_ID": 10,
                        "Amount_Paid_Cash": Decimal("10000.00"),
                        "Amount_Remaining_Credit": Decimal("111380.00"),
                    }
                if "SUM(Quantity_Ordered)" in self._last_sql:
                    return {"Qty_Ordered": 1, "Qty_Dispatched": self._dispatched}
                if "SELECT Order_Number FROM Sales_Orders_Theoretical" in self._last_sql:
                    return {"Order_Number": "10-0001"}
                return {}

            def close(self):
                pass

        for dispatched_val, expected_status in ((0, "PAID_PENDING_DISPATCH"), (1, "COMPLETED")):
            executed.clear()
            cur = _CodCursor(dispatched_val)
            conn = MagicMock()
            conn.cursor.return_value = cur
            mgr = BondLifecycleManager.__new__(BondLifecycleManager)
            mgr.db = SimpleNamespace(get_raw_connection=lambda: conn)
            mgr._safe_start_transaction = lambda c: None
            mgr._resolve_cash_session_id = lambda c, cs: None
            mgr._normalize_bon_payment_method = lambda pm, c: "Cash"
            mgr.log_bon_event = lambda *a, **k: None

            mgr.settle_bon_livraison_cod(
                invoice_id=3,
                cashier_user_id=1,
                cash_session_id=None,
                collected_cash=Decimal("111380.00"),
            )
            upd = [p for sql, p in executed if sql.startswith("UPDATE Sales_Orders_Theoretical SET Status")]
            self.assertEqual(len(upd), 1)
            self.assertEqual(upd[0][0], expected_status)

    def test_cancel_unified_avoids_phantom_stock_and_handles_defective_returns(self):
        # Case A: Order marked COMPLETED with Quantity_Dispatched=0 -> must NOT add phantom stock
        # Case B: Dispatched unit returned with return_condition='DEFECTIVE' -> logs Waste, no stock increment
        for qty_disp, ret_cond, expect_qty_inc, expect_log_type in (
            (0, "GOOD", False, None),
            (1, "DEFECTIVE", False, "Waste"),
            (1, "GOOD", True, "Sale_Return"),
        ):
            executed = []

            class _DelCursor:
                def __init__(self):
                    self._last_sql = ""
                    self._fetchall_queue = []

                def execute(self, sql, params=()):
                    s = " ".join(sql.split())
                    self._last_sql = s
                    executed.append((s, params))

                def fetchone(self):
                    if "FROM Sales_Orders_Theoretical" in self._last_sql:
                        return {
                            "Order_ID": 5,
                            "Order_Number": "10-0001",
                            "Client_ID": 10,
                            "Bond_Type": "BON_LIVRAISON",
                            "Total_Amount_TTC": Decimal("121380.00"),
                            "Status": "COMPLETED",
                        }
                    if "SELECT Batch_ID FROM Inventory_Batches" in self._last_sql:
                        return {"Batch_ID": 10}
                    if "COALESCE(SUM(Quantity_Current), 0)" in self._last_sql:
                        return {"Total_Stock": 8}
                    return {"SubTotal": Decimal("0.00")}

                def fetchall(self):
                    if "FROM Sales_Invoices" in self._last_sql:
                        return []
                    if "FROM Sales_Order_Lines_Theoretical" in self._last_sql:
                        return [
                            {
                                "Line_ID": 14,
                                "Product_ID": 7,
                                "Quantity_Ordered": 1,
                                "Quantity_Dispatched": qty_disp,
                            }
                        ]
                    return []

                def close(self):
                    pass

            executed.clear()
            conn = MagicMock()
            conn.cursor.return_value = _DelCursor()
            mgr = BondLifecycleManager.__new__(BondLifecycleManager)
            mgr.db = SimpleNamespace(get_raw_connection=lambda: conn)
            mgr._safe_start_transaction = lambda c: None
            mgr.log_bon_event = lambda *a, **k: None

            res = mgr.cancel_or_delete_bon_unified(
                order_id=5,
                user_id=1,
                money_action="NONE",
                reason="Test",
                return_condition=ret_cond,
            )
            qty_inc_sqls = [s for s, _ in executed if "SET Quantity_Current = Quantity_Current +" in s]
            log_sqls = [(s, p) for s, p in executed if "INSERT INTO Stock_Movement_Log" in s]
            self.assertEqual(bool(qty_inc_sqls), expect_qty_inc)
            if expect_log_type is None:
                self.assertEqual(res["returned_units"], 0)
                self.assertEqual(log_sqls, [])
            else:
                self.assertEqual(res["returned_units"], 1)
                self.assertEqual(len(log_sqls), 1)
                self.assertEqual(log_sqls[0][1][2], expect_log_type)

    def test_bon_choice_defective_checkbox_and_cancelled_filter_chip(self):
        dlg = BonMoneyChoiceDialog(order_number="10-0001", amount=121380.0, context_mode="DELETE", client_name="Samir")
        try:
            self.assertTrue(dlg.chk_defective.isVisibleTo(dlg))
            dlg.chk_defective.setChecked(True)
            dlg._pick("CLIENT_AVOIR")
            self.assertEqual(dlg.chosen_action, "CLIENT_AVOIR")
            self.assertEqual(dlg.return_condition, "DEFECTIVE")
        finally:
            dlg.deleteLater()

        dm = MagicMock()
        dm.bonds = MagicMock()
        dm.bonds.get_bons_with_payments.return_value = [
            {"Order_ID": 1, "Order_Number": "1-0001", "Status": "COMPLETED", "Payment_State": "PAID", "Total_Amount_TTC": 50000.0, "Total_Paid": 50000.0, "Remaining_Amount": 0.0, "Bond_Type": "BON_C"},
            {"Order_ID": 5, "Order_Number": "10-0001", "Status": "CANCELLED", "Payment_State": "CANCELLED", "Total_Amount_TTC": 121380.0, "Total_Paid": 121380.0, "Remaining_Amount": 0.0, "Bond_Type": "BON_LIVRAISON"},
        ]
        ws = BonPaymentsWorkspaceWidget(data_manager=dm, bond_type="ALL", current_user={"User_ID": 1})
        try:
            ws.refresh_bons()
            dm.bonds.get_bons_with_payments.assert_called_with(bond_type="ALL", include_cancelled=True)
            # Active ALL tab excludes CANCELLED
            self.assertEqual(ws.bons_table.rowCount(), 1)
            self.assertIn("(1)", ws.btn_filter_cancelled.text())
            ws.btn_filter_cancelled.click()
            self.assertEqual(ws.bons_table.rowCount(), 1)
            self.assertEqual(ws.bons_table.item(0, 0).text(), "10-0001")
        finally:
            ws.deleteLater()

    def test_jijel_location_picker_preserves_commune_and_delivery_dialog_syncs(self):
        picker = JijelLocationPicker()
        try:
            idx = picker.cbo_commune.findData("Chekfa (الشقفة)")
            self.assertGreaterEqual(idx, 1)
            picker.cbo_commune.setCurrentIndex(idx)
            picker.line_edit.setText("بن عماروش")
            self.assertEqual(picker.text(), "Chekfa (الشقفة) - بن عماروش")
        finally:
            picker.deleteLater()

        ddlg = OrderDeliveryDetailsDialog(existing_delivery_address="Chekfa (الشقفة) - بن عماروش")
        try:
            self.assertEqual(ddlg.location_picker.cbo_commune.currentData(), "Chekfa (الشقفة)")
            self.assertEqual(ddlg.get_details()["delivery_address"], "Chekfa (الشقفة) - بن عماروش")
        finally:
            ddlg.deleteLater()


if __name__ == "__main__":
    unittest.main()
