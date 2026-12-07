# -*- coding: utf-8 -*-
"""
Regression suite for Multi-CCP & Multi-TPE separate tracking across
Trésorerie, Bureaux -> Caisse, Versement / Paiement Livraison, and Décharges.
"""

import os
import sys
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from database.treasury_manager import TreasuryManager, normalize_treasury_method
from ui.widgets.appliance_desks.cashier_desk_view import CashierDeskWidget
from ui.widgets.decharges.decharges_tab import DechargeCreateDialog
from ui.widgets.treasury import (
    TreasuryAccountsDialog,
    TreasuryOperationDialog,
    TreasuryTab,
    TreasuryTransferDialog,
)
from ui.widgets.versement.bon_payments_dialogs import BonPaymentAddDialog, BonPaymentsManageDialog


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class _MultiAccCursor:
    def __init__(self, state):
        self.state = state
        self.lastrowid = 1
        self._res = []

    def execute(self, query, params=None):
        sql = " ".join(query.split())
        params = params or ()

        if sql.startswith("CREATE TABLE IF NOT EXISTS Treasury_Accounts"):
            self._res = []
        elif sql.startswith("CREATE TABLE IF NOT EXISTS Treasury_Movements"):
            self._res = []
        elif sql.startswith("SHOW COLUMNS FROM"):
            self._res = [{"Field": "Payment_Method", "Type": "varchar(64)"}]
        elif sql.startswith("INSERT IGNORE INTO Treasury_Accounts"):
            code = str(params[0])
            if not any(a["Account_Code"] == code for a in self.state["accounts"]):
                aid = self.state["next_acc_id"]
                self.state["next_acc_id"] += 1
                self.state["accounts"].append(
                    {
                        "Account_ID": aid,
                        "Account_Code": code,
                        "Account_Type": params[1],
                        "Account_Name": params[2],
                        "Account_Number": None,
                        "Is_Default": int(params[3]),
                        "Is_Active": 1,
                        "Sort_Order": int(params[4]),
                    }
                )
            self._res = []
        elif "FROM Treasury_Accounts ORDER BY" in sql:
            self._res = [dict(a) for a in sorted(self.state["accounts"], key=lambda x: (x["Sort_Order"], x["Account_ID"]))]
        elif sql.startswith("INSERT INTO Treasury_Accounts"):
            aid = self.state["next_acc_id"]
            self.state["next_acc_id"] += 1
            self.lastrowid = aid
            self.state["accounts"].append(
                {
                    "Account_ID": aid,
                    "Account_Code": params[0],
                    "Account_Type": params[1],
                    "Account_Name": params[2],
                    "Account_Number": params[3] or "",
                    "Is_Default": 0,
                    "Is_Active": 1,
                    "Sort_Order": int(params[4]),
                }
            )
            self._res = []
        elif sql.startswith("SELECT Account_ID, Account_Code") and "WHERE Account_ID = %s" in sql:
            row = next((dict(a) for a in self.state["accounts"] if a["Account_ID"] == int(params[0])), None)
            self._res = [row] if row else []
        elif sql.startswith("UPDATE Treasury_Accounts SET Account_Name = %s"):
            for a in self.state["accounts"]:
                if a["Account_ID"] == int(params[3]):
                    a["Account_Name"] = params[0]
                    a["Account_Number"] = params[1] or ""
                    a["Is_Active"] = int(params[2])
            self._res = []
        elif sql.startswith("SELECT COUNT(*) AS cnt"):
            self._res = [{"cnt": 0}]
        elif sql.startswith("DELETE FROM Treasury_Accounts WHERE Account_ID = %s"):
            self.state["accounts"] = [a for a in self.state["accounts"] if a["Account_ID"] != int(params[0])]
            self._res = []
        elif "SELECT COALESCE(MAX(" in sql:
            self._res = [{"max_seq": self.state["next_seq"]}]
            self.state["next_seq"] += 1
        elif "GET_LOCK" in sql:
            self._res = [{"lck": 1}]
        elif "RELEASE_LOCK" in sql:
            self._res = [{"rel": 1}]
        elif sql.startswith("INSERT INTO Treasury_Movements"):
            mid = self.state["next_tm_id"]
            self.state["next_tm_id"] += 1
            self.lastrowid = mid
            if "TRANSFER_OUT" in sql:
                row = {
                    "Movement_ID": mid,
                    "Movement_Code": params[0],
                    "Direction": "OUT",
                    "Operation_Type": "TRANSFER_OUT",
                    "Payment_Method": params[1],
                    "Amount": Decimal(str(params[2])),
                    "Category": "Transfert Interne",
                    "Reason": params[3],
                    "Reference": params[4],
                    "Counterparty": params[5],
                    "Transfer_Group_ID": params[6],
                    "Notes": params[7],
                    "Movement_Date": params[8],
                    "Created_By": params[9],
                    "Is_Cancelled": 0,
                    "Operator_Name": "Admin",
                }
            elif "TRANSFER_IN" in sql:
                row = {
                    "Movement_ID": mid,
                    "Movement_Code": params[0],
                    "Direction": "IN",
                    "Operation_Type": "TRANSFER_IN",
                    "Payment_Method": params[1],
                    "Amount": Decimal(str(params[2])),
                    "Category": "Transfert Interne",
                    "Reason": params[3],
                    "Reference": params[4],
                    "Counterparty": params[5],
                    "Transfer_Group_ID": params[6],
                    "Notes": params[7],
                    "Movement_Date": params[8],
                    "Created_By": params[9],
                    "Is_Cancelled": 0,
                    "Operator_Name": "Admin",
                }
            else:
                row = {
                    "Movement_ID": mid,
                    "Movement_Code": params[0],
                    "Direction": params[1],
                    "Operation_Type": params[2],
                    "Payment_Method": params[3],
                    "Amount": Decimal(str(params[4])),
                    "Category": params[5],
                    "Reason": params[6],
                    "Reference": params[7],
                    "Counterparty": params[8],
                    "Transfer_Group_ID": None,
                    "Notes": params[9],
                    "Movement_Date": params[10],
                    "Created_By": params[11],
                    "Is_Cancelled": 0,
                    "Operator_Name": "Admin",
                }
            self.state["treasury_movements"].append(row)
            self._res = []
        elif "FROM Sales_Invoices i" in sql:
            self._res = [dict(r) for r in self.state["sales_invoices"]]
        elif "FROM Client_Payments cp" in sql:
            self._res = [dict(r) for r in self.state["client_payments"]]
        elif "FROM Treasury_Movements t" in sql:
            self._res = [dict(r) for r in self.state["treasury_movements"] if not r.get("Is_Cancelled")]
        else:
            self._res = []

    def fetchall(self):
        return list(self._res)

    def fetchone(self):
        return self._res[0] if self._res else None

    def close(self):
        pass


class _MultiAccConn:
    def __init__(self, state):
        self.state = state
        self.in_transaction = False

    def cursor(self, dictionary=True):
        return _MultiAccCursor(self.state)

    def start_transaction(self):
        self.in_transaction = True

    def commit(self):
        self.in_transaction = False

    def rollback(self):
        self.in_transaction = False

    def close(self):
        pass


class _MultiAccDB:
    def __init__(self):
        self.state = {
            "accounts": [],
            "treasury_movements": [],
            "sales_invoices": [],
            "client_payments": [],
            "next_acc_id": 1,
            "next_tm_id": 1,
            "next_seq": 1,
        }

    def get_raw_connection(self):
        return _MultiAccConn(self.state)


def test_normalize_method_handles_sub_accounts():
    assert normalize_treasury_method("CCP_2") == "CCP"
    assert normalize_treasury_method("CCP BNA") == "CCP"
    assert normalize_treasury_method("TPE_2") == "TPE"
    assert normalize_treasury_method("TPE Boutique 2") == "TPE"


def test_separate_ccp_and_tpe_balances_transfers_and_filtering():
    TreasuryManager._schema_checked = False
    db = _MultiAccDB()
    mgr = TreasuryManager(db)

    ccp2 = mgr.create_account("CCP", "CCP BNA", "0029911002")
    tpe2 = mgr.create_account("TPE", "TPE Livreur", "TPE-02")
    assert ccp2["Account_Code"] == "CCP_2"
    assert tpe2["Account_Code"] == "TPE_2"

    # Caisse settlement on CCP_2 and Versement on TPE_2
    db.state["sales_invoices"].append(
        {
            "Invoice_ID": 10,
            "Invoice_No": "FAC-C-10",
            "Order_ID": 1,
            "Order_Number": "1-BC-10",
            "Invoice_Date": "2026-12-07",
            "Created_At": "2026-12-07 09:00:00",
            "Payment_Method": "CCP_2",
            "Bond_Settlement_Type": "BON_C_CASH",
            "Amount_Paid_Cash": Decimal("0.00"),
            "Amount_Paid_Card": Decimal("40000.00"),
            "Client_Name": "Nabil",
            "Operator_Name": "Caissier",
            "Status": "Paid",
        }
    )
    db.state["client_payments"].append(
        {
            "Payment_ID": 1,
            "Client_ID": 2,
            "Invoice_ID": 10,
            "Payment_Date": "2026-12-07",
            "Created_At": "2026-12-07 09:30:00",
            "Amount": Decimal("15000.00"),
            "Payment_Method": "TPE_2",
            "Reference": "VRS-10-1",
            "Notes": "Paiement TPE 2",
            "Invoice_No": "FAC-C-10",
            "Bond_Settlement_Type": "BON_VERSEMENT",
            "Client_Name": "Nabil",
            "Operator_Name": "Caissier",
        }
    )
    mgr.record_movement("IN", "CCP", 25000, "Fond CCP 1", movement_date="2026-12-07 10:00:00")
    mgr.record_movement("IN", "TPE", 10000, "Vente TPE 1", movement_date="2026-12-07 10:15:00")
    mgr.record_transfer("CCP_2", "CCP", 10000, reason="Transfert inter-CCP", movement_date="2026-12-07 11:00:00")

    snap = mgr.get_treasury_snapshot()
    by_acc = snap["balances_by_account"]
    assert by_acc["CCP"] == 35000.0      # 25k + 10k transfer IN
    assert by_acc["CCP_2"] == 30000.0    # 40k - 10k transfer OUT
    assert by_acc["TPE"] == 10000.0
    assert by_acc["TPE_2"] == 15000.0
    # Legacy aggregate totals remain accurate for existing consumers
    assert snap["balances_by_method"]["CCP"] == 65000.0
    assert snap["balances_by_method"]["TPE"] == 25000.0

    # Filtering strictly to CCP_2 shows only CCP_2 movements with CCP_2 running balance
    snap_ccp2 = mgr.get_treasury_snapshot(payment_method="CCP_2")
    assert len(snap_ccp2["movements"]) == 2
    assert all(m["payment_account"] == "CCP_2" for m in snap_ccp2["movements"])
    assert snap_ccp2["movements"][0]["display_balance_after"] == 30000.0

    # TYPE:CCP groups all CCP accounts together
    snap_all_ccp = mgr.get_treasury_snapshot(payment_method="TYPE:CCP")
    assert {m["payment_account"] for m in snap_all_ccp["movements"]} == {"CCP", "CCP_2"}


def test_ui_receivers_low_noise_and_separate_tracking(qapp):
    TreasuryManager._schema_checked = False
    db = _MultiAccDB()
    mgr = TreasuryManager(db)

    dm = MagicMock()
    dm.db = db
    dm.treasury = mgr
    dm.current_user = {"User_ID": 1, "Username": "admin", "Role": "Admin", "Permissions": {}}
    dm.bonds.get_caisse_order_queue.return_value = [
        {
            "Order_ID": 1,
            "Order_Number": "1-BC-1",
            "Client_ID": 1,
            "Client_Name": "Ali",
            "Bond_Type": "BON_C",
            "Total_Amount_TTC": 50000.0,
            "Status": "CONFIRMED_PENDING_PAYMENT",
            "lines": [],
        }
    ]
    dm.bonds.get_bon_payments.return_value = {
        "bon": {
            "Order_Number": "4-VRS-1",
            "Client_Name": "Ali",
            "Total_Amount_TTC": 50000.0,
            "Total_Paid": 10000.0,
            "Remaining_Amount": 40000.0,
        },
        "payments": [
            {
                "entry_type": "CLIENT_PAYMENT",
                "payment_id": 1,
                "payment_date": "2026-12-07",
                "payment_method": "CCP",
                "amount": 10000.0,
                "notes": "",
                "editable": True,
                "deletable": True,
            }
        ],
    }

    # 1. With single CCP & TPE: zero visual noise (pills bar & sub-account row hidden!)
    tab = TreasuryTab(data_manager=dm, current_user=dm.current_user)
    assert tab.account_pills_bar.isHidden()
    assert tab.cbo_account_filter.isHidden()

    caisse = CashierDeskWidget(data_manager=dm)
    caisse.payment_method_buttons["CCP"].click()
    assert caisse.sub_account_picker.isHidden()
    assert caisse.selected_payment_method() == "CCP"

    # 2. Add a 2nd CCP & 2nd TPE -> pills bar & contextual picker appear cleanly
    mgr.create_account("CCP", "CCP BNA", "00998877")
    mgr.create_account("TPE", "TPE Livreur", "ID-02")
    mgr.record_movement("IN", "CCP_2", 18000, "Encaissement BNA")
    tab.refresh_data()

    assert not tab.account_pills_bar.isHidden()
    assert not tab.cbo_account_filter.isHidden()
    assert "CCP_2" in tab._account_pill_buttons
    assert "TPE_2" in tab._account_pill_buttons
    assert tab.summary_table.rowCount() >= 6  # 4 defaults + 2 added + Total row (7)

    # Clicking CCP_2 pill filters journal strictly to CCP_2
    tab._account_pill_buttons["CCP_2"].click()
    assert tab.table.rowCount() == 1
    assert "CCP BNA" in tab.table.item(0, 3).text()

    # Caisse shows contextual picker ONLY on CCP or TPE, hidden on Cash/BaridiMob
    caisse.refresh_queue()
    caisse.payment_method_buttons["Cash"].click()
    assert caisse.sub_account_picker.isHidden()
    caisse.payment_method_buttons["CCP"].click()
    assert not caisse.sub_account_picker.isHidden()
    idx_bna = caisse.sub_account_picker.combo.findData("CCP_2")
    assert idx_bna >= 0
    caisse.sub_account_picker.combo.setCurrentIndex(idx_bna)
    assert caisse.selected_payment_method() == "CCP_2"

    # Versement / Paiement Livraison Add & Manage dialogs expose CCP_2 / TPE_2
    add_dlg = BonPaymentAddDialog(dm, {"Order_ID": 1, "Remaining_Amount": 40000.0})
    add_dlg.method_buttons["TPE"].click()
    assert not add_dlg.sub_account_picker.isHidden()
    add_dlg.sub_account_picker.combo.setCurrentIndex(add_dlg.sub_account_picker.combo.findData("TPE_2"))
    assert add_dlg._selected_payment_method() == "TPE_2"
    add_dlg.deleteLater()

    mng_dlg = BonPaymentsManageDialog(dm, order_id=1)
    assert mng_dlg.edit_method.findData("CCP_2") >= 0
    assert mng_dlg.edit_method.findData("TPE_2") >= 0
    mng_dlg.deleteLater()

    # Decharge Create Dialog & Treasury Operation/Transfer dialogs expose CCP_2 / TPE_2
    fake_dch_mgr = MagicMock()
    fake_dch_mgr.db = db
    fake_dch_mgr.get_all_types.return_value = [{"Type_ID": 1, "Type_Name": "Transport"}]
    dch_dlg = DechargeCreateDialog(fake_dch_mgr)
    dch_dlg.src_buttons["CCP"].click()
    assert not dch_dlg.sub_account_picker.isHidden()
    dch_dlg.deleteLater()

    op_dlg = TreasuryOperationDialog(dm, "IN", balances_by_method=tab._balances_lookup(), default_method="CCP_2")
    assert not op_dlg.sub_account_picker.isHidden()
    assert op_dlg._selected_method() == "CCP_2"
    op_dlg.deleteLater()

    trf_dlg = TreasuryTransferDialog(dm, balances_by_method=tab._balances_lookup())
    assert trf_dlg.cbo_from.findData("CCP_2") >= 0
    assert trf_dlg.cbo_to.findData("TPE_2") >= 0
    trf_dlg.deleteLater()

    acc_dlg = TreasuryAccountsDialog(mgr, balances_by_account=tab._snapshot["balances_by_account"])
    assert acc_dlg.table.rowCount() == 6
    acc_dlg.deleteLater()

    tab.deleteLater()
    caisse.deleteLater()


def test_multi_account_dialogs_no_clipping_and_rtl_bidi(qapp):
    """Ensure inputs/combos are never clipped by global QSS, friendly names show before show(), and RTL money is LTR-isolated."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox, QDateEdit, QDoubleSpinBox, QLineEdit, QPushButton, QWidget
    from i18n import get_language, set_language

    db = _MultiAccDB()
    mgr = TreasuryManager(db)
    mgr.create_account("CCP", "CCP BNA", "007999990001")
    mgr.create_account("TPE", "TPE Desk 2", "TPE-DESK-02")

    dm = MagicMock()
    dm.db = db
    dm.treasury = mgr

    prev_qss = qapp.styleSheet()
    prev_lang = get_language()
    prev_dir = qapp.layoutDirection()
    try:
        qss_path = os.path.join(os.path.dirname(__file__), "..", "ui", "styles.qss")
        with open(qss_path, "r", encoding="utf-8") as fh:
            qapp.setStyleSheet(fh.read())
        set_language("ar")
        qapp.setLayoutDirection(Qt.RightToLeft)

        def _assert_unclipped(root):
            root.setProperty("rtl", True)
            root.show()
            qapp.processEvents()
            for w in root.findChildren(QWidget):
                if (
                    isinstance(w, (QComboBox, QLineEdit, QDateEdit, QDoubleSpinBox, QPushButton))
                    and w.objectName() != "qt_spinbox_lineedit"
                    and not w.isHidden()
                ):
                    sh = w.sizeHint().height()
                    msh = w.minimumSizeHint().height()
                    assert w.height() >= sh, f"Clipped widget {type(w).__name__}#{w.objectName()}: h={w.height()} < sh={sh}"
                    assert w.height() >= msh, f"Clipped widget {type(w).__name__}#{w.objectName()}: h={w.height()} < msh={msh}"
                    assert w.maximumHeight() >= sh, f"MaxHeight clips {type(w).__name__}#{w.objectName()}: maxh={w.maximumHeight()} < sh={sh}"

        op_dlg = TreasuryOperationDialog(dm, "IN", balances_by_method={"TPE_2": 120582.42}, default_method="TPE_2")
        assert "TPE Desk 2" in op_dlg.lbl_cur_bal.text()
        assert "TPE_2" not in op_dlg.lbl_cur_bal.text()
        assert "\u2066120 582,42\u2069" in op_dlg.lbl_cur_bal.text()
        _assert_unclipped(op_dlg)
        op_dlg.deleteLater()

        mgr.record_movement("IN", "Cash", 120582.42, reason="Opening")
        acc_dlg = TreasuryAccountsDialog(mgr)
        _assert_unclipped(acc_dlg)
        assert "\u2066120 582,42 DA\u2069" in acc_dlg.table.item(0, 3).text()
        row0_btns = acc_dlg.table.cellWidget(0, 5).findChildren(QPushButton)
        assert row0_btns and row0_btns[0].height() >= 28
        acc_dlg.deleteLater()

        trf_dlg = TreasuryTransferDialog(dm, balances_by_method={"Cash": 5000.0})
        _assert_unclipped(trf_dlg)
        trf_dlg.deleteLater()

        tab = TreasuryTab(dm)
        tab.resize(1100, 700)
        _assert_unclipped(tab)
        tab.deleteLater()
    finally:
        qapp.setStyleSheet(prev_qss)
        set_language(prev_lang)
        qapp.setLayoutDirection(prev_dir)
