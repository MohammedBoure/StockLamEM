# -*- coding: utf-8 -*-
"""
Tests for Sortie Magasin (Bureaux -> 3. Dispatch) Admin-Authorized Forced Physical Exit.
"""

import json
import os
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QApplication, QDialog

from database.bond_lifecycle_manager import BondLifecycleManager, SecurityViolationException
from database.user_manager import UserManager
from i18n import get_language, set_language
from ui.widgets.appliance_desks.dispatch_bon_scan_dialog import (
    DispatchAdminForceModal,
    DispatchBonScanDialog,
)
from ui.widgets.users.user_management_tab import SYSTEM_PERMISSIONS


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _sample_order():
    return {
        "Order_ID": 55,
        "Invoice_ID": 155,
        "Order_Number": "1-BC-0055",
        "Bond_Type": "BON_C",
        "Client_Name": "Client Urgent",
        "Client_Phone": "0550112233",
        "Delivery_Address": "Alger",
        "Order_Date": "2026-12-07 18:00",
        "Total_Amount_TTC": 95000.0,
        "lines": [
            {
                "Line_ID": 501,
                "Product_ID": 12,
                "Product_Name": "Réfrigérateur 400L",
                "Brand_Mark": "LG",
                "Color_Finish": "Inox",
                "Barcode": "6130000000123",
                "Manuf_Cat_No": "LG-400",
                "Quantity_Ordered": 2,
                "Quantity_Dispatched": 0,
                "Unit_Price_TTC": 47500.0,
            }
        ],
    }


def test_dispatch_force_permission_registered_and_button_states(qapp):
    """Force-exit button starts enabled while scans remain and disables once complete."""
    assert "tab_desk_dispatch_force_auth" in SYSTEM_PERMISSIONS["10. BUREAUX_WORKFLOW"]["perms"]
    assert UserManager.ROLE_PERMISSION_PRESETS["Admin"].get("tab_desk_dispatch_force_auth") is True

    dm = MagicMock()
    dm.serials.get_serial_details.return_value = None
    dm.serials.find_product_by_any_barcode.return_value = None

    dlg = DispatchBonScanDialog(dm, _sample_order())
    assert dlg.btn_force_admin_exit.isEnabled() is True
    assert dlg.btn_confirm_sortie.isEnabled() is False
    assert dlg.btn_confirm_rouge.isEnabled() is False

    # Scan both required units -> normal confirm buttons enable & force button disables
    assert dlg.process_scan("6130000000123") is True
    assert dlg.btn_force_admin_exit.isEnabled() is True
    assert dlg.process_scan("6130000000123") is True
    assert dlg.btn_confirm_sortie.isEnabled() is True
    assert dlg.btn_confirm_rouge.isEnabled() is True
    assert dlg.btn_force_admin_exit.isEnabled() is False
    dlg.deleteLater()


def test_dispatch_admin_force_modal_denies_unauthorized_and_accepts_admin_rtl(qapp):
    """Modal strictly denies frontline/unpermitted users and fits cleanly in Arabic RTL."""
    dm = MagicMock()
    # Case 1: Storekeeper / cashier without admin force permission -> DENIED
    dm.users.authenticate.return_value = {
        "User_ID": 4,
        "Username": "magasinier",
        "Role": "Technician",
        "Permissions": {"tab_desk_dispatch": True},
    }

    prev_lang = get_language()
    try:
        set_language("ar", apply_qt=True)
        modal = DispatchAdminForceModal(
            order_num="1-BC-0055",
            client_name="عميل مستعجل",
            remaining_units=2,
            total_units=2,
            data_manager=dm,
        )
        modal.show()
        qapp.processEvents()
        assert modal.height() >= modal.minimumHeight()
        assert modal.btn_authorize.height() >= modal.btn_authorize.sizeHint().height()

        with patch("ui.widgets.appliance_desks.dispatch_bon_scan_dialog.QMessageBox.critical") as mock_crit:
            modal.txt_admin_user.setText("magasinier")
            modal.txt_admin_pin.setText("pass123")
            modal._verify_credentials()
            assert modal.approved is False
            assert mock_crit.called

        # Case 2: User with Role='Admin' WITHOUT explicit permission -> still DENIED per RBAC rules
        dm.users.authenticate.return_value = {
            "User_ID": 8,
            "Username": "fake_admin",
            "Role": "Admin",
            "Permissions": {"tab_desk_dispatch": True},
        }
        with patch("ui.widgets.appliance_desks.dispatch_bon_scan_dialog.QMessageBox.critical") as mock_crit2:
            modal.txt_admin_user.setText("fake_admin")
            modal.txt_admin_pin.setText("pass123")
            modal._verify_credentials()
            assert modal.approved is False
            assert mock_crit2.called

        # Case 3: Authorized Admin with explicit permission -> APPROVED
        dm.users.authenticate.return_value = {
            "User_ID": 1,
            "Username": "admin",
            "Role": "Admin",
            "Permissions": {"tab_desk_dispatch_force_auth": True},
        }
        modal.btn_doc_rouge.setChecked(True)
        modal.txt_reason.setText("ملصق الباركود ممزق")
        modal.txt_admin_user.setText("admin")
        modal.txt_admin_pin.setText("admin123")
        modal._verify_credentials()
        assert modal.approved is True
        assert modal.admin_user_id == 1
        assert modal.selected_doc_type == "BON_ROUGE"
        assert modal.force_reason == "ملصق الباركود ممزق"
        modal.deleteLater()
    finally:
        set_language(prev_lang, apply_qt=True)


def test_dispatch_dialog_force_merges_partial_scans_and_dispatches(qapp):
    """Partial serial/barcode scan + Admin Force Exit sends full payload cleanly."""
    dm = MagicMock()
    dm.current_user = {"User_ID": 3, "Username": "dispatch_user"}
    dm.serials.get_serial_details.return_value = None
    dm.serials.find_product_by_any_barcode.return_value = None
    dm.bonds.validate_and_dispatch_items.return_value = {
        "success": True,
        "exit_bond_number": "BRG-20261207-55-0001",
        "exit_doc_type": "BON_ROUGE",
        "gate_pass": "GATE-550001",
        "order_status": "COMPLETED",
    }

    dlg = DispatchBonScanDialog(dm, _sample_order())
    # Scan 1 of 2 items manually
    assert dlg.process_scan("6130000000123") is True

    class _ApprovedModal:
        approved = True
        admin_user_id = 1
        admin_secret = "AdminSecret"
        selected_doc_type = "BON_ROUGE"
        force_reason = "Code illisible"

        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            return QDialog.Accepted

    with patch("ui.widgets.appliance_desks.dispatch_bon_scan_dialog.DispatchAdminForceModal", _ApprovedModal), \
         patch("ui.widgets.appliance_desks.dispatch_bon_scan_dialog.QMessageBox.question", return_value=0):
        dlg._force_admin_dispatch()

    assert dm.bonds.validate_and_dispatch_items.called
    call_kw = dm.bonds.validate_and_dispatch_items.call_args.kwargs
    assert call_kw["force_admin_exit"] is True
    assert call_kw["admin_user_id"] == 1
    assert call_kw["admin_pin_or_pwd"] == "AdminSecret"
    assert call_kw["exit_doc_type"] == "BON_ROUGE"
    assert call_kw["force_reason"] == "Code illisible"
    codes = [it["scanned_code"] for it in call_kw["scanned_items"]]
    assert codes == ["6130000000123", "FORCE_ADMIN_EXIT"]
    dlg.deleteLater()


def test_backend_validate_and_dispatch_force_enforces_admin_and_decrements_fifo():
    """Backend validate_and_dispatch_items blocks non-admin force and updates batches/logs on valid Admin."""
    class _FakeCursor:
        def __init__(self, users_by_id):
            self.users_by_id = users_by_id
            self.lastrowid = 88
            self._one = None
            self._all = []
            self.executed = []

        def execute(self, sql, params=()):
            self.executed.append((sql.strip(), params))
            norm = " ".join(sql.split()).upper()
            if "FROM USERS WHERE USER_ID" in norm:
                self._one = self.users_by_id.get(int(params[0]))
            elif "FROM SALES_ORDERS_THEORETICAL" in norm:
                self._one = {
                    "Order_ID": 55,
                    "Order_Number": "1-BC-0055",
                    "Status": "PAID_PENDING_DISPATCH",
                    "Bond_Type": "BON_C",
                    "Client_ID": 7,
                }
            elif "FROM SALES_INVOICES WHERE ORDER_ID" in norm:
                self._one = {"Invoice_ID": 155}
            elif "SELECT LINE_ID, PRODUCT_ID, QUANTITY_ORDERED, QUANTITY_DISPATCHED FROM SALES_ORDER_LINES_THEORETICAL WHERE ORDER_ID" in norm:
                self._all = [{"Line_ID": 501, "Product_ID": 12, "Quantity_Ordered": 2, "Quantity_Dispatched": 0}]
            elif "FROM SALES_ORDER_LINES_THEORETICAL WHERE LINE_ID" in norm:
                self._one = {
                    "Line_ID": 501,
                    "Product_ID": 12,
                    "Quantity_Ordered": 2,
                    "Quantity_Dispatched": 0,
                    "Unit_Price_TTC": 47500.0,
                }
            elif "FROM INVENTORY_BATCHES WHERE PRODUCT_ID = %S AND QUANTITY_CURRENT > 0" in norm:
                self._one = {"Batch_ID": 9, "Quantity_Current": 5, "Theoretical_Reserved_Qty": 2}
            elif "COALESCE(SUM(QUANTITY_CURRENT), 0) AS TOTAL_STOCK" in norm:
                self._one = {"Total_Stock": 4}
            elif "REMAINING_UNITS" in norm:
                self._one = {"Remaining_Units": 0}
            else:
                self._one = None

        def fetchone(self):
            return self._one

        def fetchall(self):
            return self._all

        def close(self):
            pass

    users_map = {
        4: {
            "User_ID": 4,
            "Username": "storekeeper",
            "Password": "userpass",
            "Role": "Technician",
            "Permissions": json.dumps({"tab_desk_dispatch": True}),
        },
        1: {
            "User_ID": 1,
            "Username": "admin",
            "Password": "admin_secret",
            "Role": "Admin",
            "Permissions": json.dumps({"tab_desk_dispatch_force_auth": True}),
        },
    }

    fake_conn = MagicMock()
    fake_cur = _FakeCursor(users_map)
    fake_conn.cursor.return_value = fake_cur

    mgr = BondLifecycleManager(MagicMock())
    mgr._get_connection = lambda: fake_conn
    mgr._safe_start_transaction = lambda _c: None

    # Non-admin denied at SQL layer
    with pytest.raises(SecurityViolationException):
        mgr.validate_and_dispatch_items(
            order_id=55,
            invoice_id=155,
            storekeeper_user_id=4,
            scanned_items=[],
            force_admin_exit=True,
            admin_user_id=4,
            admin_pin_or_pwd="userpass",
        )

    # Valid admin wrong password denied
    with pytest.raises(SecurityViolationException):
        mgr.validate_and_dispatch_items(
            order_id=55,
            invoice_id=155,
            storekeeper_user_id=4,
            scanned_items=[],
            force_admin_exit=True,
            admin_user_id=1,
            admin_pin_or_pwd="wrongpass",
        )

    # Valid admin approved even with empty scanned_items -> auto-expands remaining units cleanly
    res = mgr.validate_and_dispatch_items(
        order_id=55,
        invoice_id=155,
        storekeeper_user_id=4,
        scanned_items=[],
        exit_doc_type="BON_SORTIE",
        force_admin_exit=True,
        admin_user_id=1,
        admin_pin_or_pwd="admin_secret",
        force_reason="Livraison urgente",
    )
    assert res["success"] is True
    assert res["order_status"] == "COMPLETED"
    all_sql = "\n".join(sql for sql, _ in fake_cur.executed)
    assert "INSERT INTO Delivery_Exit_Bonds" in all_sql
    assert "UPDATE Inventory_Batches" in all_sql
    assert "INSERT INTO Stock_Movement_Log" in all_sql
    assert any("SORTIE FORCÉE ADMIN" in str(p) for _, p in fake_cur.executed)
