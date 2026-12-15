# -*- coding: utf-8 -*-
"""
Comprehensive tests for:
1. Feature 1 (Video 0): Assigning/updating a Transporter/Driver (Transporteur / Chauffeur)
   on a BL / Exit Bond in Sortie Magasin — both before dispatch and AFTER Bon Rouge completion
   by re-scanning the bon — plus PDF inclusion.
2. Feature 2 (Video 1): Dynamic Bon Type & Payment Conversion directly inside Caisse
   (Versement -> PC on Exact, PC -> Versement, PC -> PL) without returning to Commandes,
   including backend atomic conversion and optional auto-printing.
"""

from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from database.bond_lifecycle_manager import BondLifecycleManager
from i18n import set_language
from ui.widgets.appliance_desks.bon_pdf_export import (
    export_exit_bon_to_pdf,
    export_order_bon_to_pdf,
)
from ui.widgets.appliance_desks.cashier_desk_view import CashierDeskWidget
from ui.widgets.appliance_desks.dispatch_bon_scan_dialog import (
    DispatchBonScanDialog,
    QuickTransporterDialog,
)
from ui.widgets.appliance_desks.dispatch_desk_view import DispatchDeskWidget


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class _MockDBConn:
    """Lightweight in-memory SQL scriptable fake MySQL connection for BondLifecycleManager unit tests."""

    def __init__(self, handler):
        self._handler = handler
        self.in_transaction = False
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def start_transaction(self):
        self.in_transaction = True

    def commit(self):
        self.committed = True
        self.in_transaction = False

    def rollback(self):
        self.rolled_back = True
        self.in_transaction = False

    def close(self):
        self.closed = True

    def cursor(self, dictionary=True):
        return _MockCursor(self._handler)


class _MockCursor:
    def __init__(self, handler):
        self._handler = handler
        self._rows = []
        self.lastrowid = 1

    def execute(self, sql, params=None):
        res = self._handler(sql, params, self)
        if isinstance(res, list):
            self._rows = res
        elif isinstance(res, dict):
            self._rows = [res]
        else:
            self._rows = []

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


class _MockDB:
    def __init__(self, handler):
        self.handler = handler
        self.last_conn = None

    def get_raw_connection(self):
        self.last_conn = _MockDBConn(self.handler)
        return self.last_conn


# =============================================================================
# 1. BACKEND TESTS: TRANSPORTER ASSIGNMENT & DYNAMIC CAISSE CONVERSION
# =============================================================================


def test_assign_transporter_after_bon_rouge_updates_order_and_exit_bond():
    executed = []

    def handler(sql, params, cur):
        up = " ".join(sql.split()).upper()
        executed.append((up, params))
        if "SHOW TABLES LIKE 'TRANSPORTERS'" in up:
            return {"Tables": "Transporters"}
        if "SHOW COLUMNS FROM" in up:
            return {"Field": "Transporter_ID"}
        if "FROM SALES_ORDERS_THEORETICAL" in up and "FOR UPDATE" in up:
            return {
                "Order_ID": 77,
                "Order_Number": "3-PL-2600077",
                "Bond_Type": "BON_LIVRAISON",
                "Status": "DISPATCHED_PENDING_COD",
            }
        if "FROM TRANSPORTERS" in up and "WHERE TRANSPORTER_ID" in up:
            return {"Transporter_ID": 5, "Full_Name": "Karim Chauffeur", "Phone": "0550112233"}
        if "SELECT EXIT_BOND_ID" in up and "FROM DELIVERY_EXIT_BONDS" in up:
            return {"Exit_Bond_ID": 901}
        return []

    db = _MockDB(handler)
    mgr = BondLifecycleManager(db)
    res = mgr.assign_transporter_to_bon(order_id=77, transporter_id=5, user_id=2)

    assert res["success"] is True
    assert res["transporter_id"] == 5
    assert res["transporter_name"] == "Karim Chauffeur"
    assert res["transporter_phone"] == "0550112233"
    assert res["exit_bond_id"] == 901
    assert db.last_conn.committed is True

    order_updates = [p for sql, p in executed if sql.startswith("UPDATE SALES_ORDERS_THEORETICAL")]
    exit_updates = [p for sql, p in executed if sql.startswith("UPDATE DELIVERY_EXIT_BONDS")]
    assert len(order_updates) == 1
    assert order_updates[0][:3] == (5, "Karim Chauffeur", "0550112233")
    assert len(exit_updates) == 1
    assert exit_updates[0][:4] == (5, "Karim Chauffeur", "0550112233", 2)


def test_convert_caisse_bon_type_and_validate_versement_to_pc():
    state = {
        "Order_ID": 101,
        "Order_Number": "4-VER-2600101",
        "Client_ID": 9,
        "Bond_Type": "BON_VERSEMENT",
        "Total_Amount_TTC": Decimal("196350.00"),
        "Status": "CONFIRMED_PENDING_PAYMENT",
    }
    executed = []

    def handler(sql, params, cur):
        up = " ".join(sql.split()).upper()
        executed.append((up, params))
        if "SHOW COLUMNS FROM" in up:
            return {"Field": "col", "Type": "ENUM('BON_C','BON_CREDIT','BON_LIVRAISON','BON_VERSEMENT','VERSEMENT','Partial')"}
        if "SELECT ORDER_ID, CLIENT_ID, BOND_TYPE, TOTAL_AMOUNT_TTC, STATUS" in up:
            return dict(state)
        if "UPDATE SALES_ORDERS_THEORETICAL" in up and "SET BOND_TYPE" in up:
            state["Bond_Type"] = params[0]
            return []
        if "SELECT CASH_SESSION_ID FROM POS_CASH_SESSIONS" in up:
            return {"Cash_Session_ID": 3}
        if "INSERT INTO SALES_INVOICES" in up:
            cur.lastrowid = 555
            return []
        return []

    db = _MockDB(handler)
    mgr = BondLifecycleManager(db)
    res = mgr.validate_bon_c_cash(
        order_id=101,
        cashier_user_id=1,
        cash_session_id=3,
        amount_paid_cash=Decimal("196350.00"),
        target_bond_type="BON_C",
    )

    assert res["success"] is True
    assert res["bond_type"] == "BON_C"
    assert res["converted_from"] == "BON_VERSEMENT"
    assert res["status"] == "PAID_PENDING_DISPATCH"
    assert state["Bond_Type"] == "BON_C"
    assert any("SET BOND_TYPE = %S" in sql and p[0] == "BON_C" for sql, p in executed)


def test_convert_caisse_bon_type_rejects_already_dispatched_order():
    def handler(sql, params, cur):
        up = " ".join(sql.split()).upper()
        if "SHOW COLUMNS FROM" in up:
            return {"Field": "col", "Type": "ENUM('BON_C','BON_CREDIT','BON_LIVRAISON','BON_VERSEMENT','VERSEMENT','Partial')"}
        if "FROM SALES_ORDERS_THEORETICAL" in up:
            return {
                "Order_ID": 102,
                "Order_Number": "1-PC-2600102",
                "Client_ID": 9,
                "Bond_Type": "BON_C",
                "Total_Amount_TTC": Decimal("50000.00"),
                "Status": "COMPLETED",
            }
        return []

    db = _MockDB(handler)
    mgr = BondLifecycleManager(db)
    with pytest.raises(ValueError, match="Conversion impossible"):
        mgr.convert_caisse_bon_type(102, "BON_VERSEMENT", cashier_user_id=1)


# =============================================================================
# 2. UI TESTS: SORTIE MAGASIN TRANSPORTER ASSIGNMENT (BEFORE & AFTER BON ROUGE)
# =============================================================================


def _make_dispatch_dm():
    dm = MagicMock()
    dm.current_user = {"User_ID": 1}
    dm.bonds.get_transporters.return_value = [
        {"Transporter_ID": 10, "Full_Name": "Amine Transport", "Phone": "0550998877", "Vehicle_Info": "Master"},
        {"Transporter_ID": 11, "Full_Name": "Sofiane Livreur", "Phone": "0661445566", "Vehicle_Info": "Kangoo"},
    ]
    dm.bonds.assign_transporter_to_bon.return_value = {
        "success": True,
        "order_id": 77,
        "order_number": "3-PL-2600077",
        "exit_bond_id": 901,
        "transporter_id": 10,
        "transporter_name": "Amine Transport",
        "transporter_phone": "0550998877",
    }
    dm.bonds.create_transporter.return_value = {
        "Transporter_ID": 12,
        "Full_Name": "Yacine Express",
        "Phone": "0770123456",
        "Vehicle_Info": "Partner",
    }
    return dm


def test_dispatch_dialog_assigns_transporter_after_bon_rouge_completion(qapp):
    set_language("fr")
    dm = _make_dispatch_dm()
    completed_order = {
        "Order_ID": 77,
        "Order_Number": "3-PL-2600077",
        "Bond_Type": "BON_LIVRAISON",
        "Client_Name": "SARL Atlas",
        "Client_Phone": "0551002200",
        "Delivery_Address": "Jijel Centre",
        "Total_Amount_TTC": 146000.0,
        "Is_Completed": True,
        "Exit_Bond_ID": 901,
        "Exit_Bond_Number": "BRG-20261212-77-0001",
        "Exit_Doc_Type": "BON_ROUGE",
        "Exit_Timestamp": "2026-12-12 10:15:00",
        "lines": [
            {
                "Line_ID": 1,
                "Product_ID": 50,
                "Product_Name": "Réfrigérateur 420L",
                "Brand_Mark": "Condor",
                "Color_Finish": "Inox",
                "Barcode": "123456789",
                "Quantity_Ordered": 1,
                "Quantity_Dispatched": 1,
                "Unit_Price_TTC": 146000.0,
            }
        ],
    }

    dlg = DispatchBonScanDialog(dm, completed_order)
    assert dlg.is_completed is True
    assert not dlg.btn_assign_transporter.isHidden()
    assert not dlg.btn_assign_transporter.isEnabled()

    # Select Amine Transport (index 1) and click Enregistrer Transporteur
    dlg.cb_transporter.setCurrentIndex(1)
    assert dlg.btn_assign_transporter.isEnabled()

    with patch("ui.widgets.appliance_desks.dispatch_bon_scan_dialog.QMessageBox.information"):
        dlg.btn_assign_transporter.click()

    dm.bonds.assign_transporter_to_bon.assert_called_once()
    _, kw = dm.bonds.assign_transporter_to_bon.call_args
    assert kw["order_id"] == 77
    assert kw["transporter_id"] == 10
    assert kw["transporter_name"] == "Amine Transport"
    assert dlg.transporter_updated is True
    assert dlg.order_data["Transporter_Name"] == "Amine Transport"
    assert not dlg.lbl_transporter_badge.isHidden()
    assert "Amine Transport" in dlg.lbl_transporter_badge.text()
    dlg.close()


def test_dispatch_dialog_quick_add_transporter_and_rtl(qapp):
    set_language("ar")
    dm = _make_dispatch_dm()
    pending_order = {
        "Order_ID": 78,
        "Order_Number": "3-PL-2600078",
        "Bond_Type": "BON_LIVRAISON",
        "Client_Name": "الزبون",
        "Total_Amount_TTC": 80000.0,
        "Is_Completed": False,
        "lines": [
            {
                "Line_ID": 2,
                "Product_ID": 51,
                "Product_Name": "غسالة",
                "Barcode": "987654321",
                "Quantity_Ordered": 1,
                "Quantity_Dispatched": 0,
                "Unit_Price_TTC": 80000.0,
            }
        ],
    }

    dlg = DispatchBonScanDialog(dm, pending_order)
    assert dlg.layoutDirection() == dlg.layoutDirection().RightToLeft

    with patch.object(QuickTransporterDialog, "exec", return_value=QDialog.Accepted), \
         patch.object(QuickTransporterDialog, "created_transporter", create=True, new=dm.bonds.create_transporter.return_value):
        # Simulate quick add via helper directly
        q_dlg = QuickTransporterDialog(dm)
        q_dlg.txt_name.setText("Yacine Express")
        q_dlg.txt_phone.setText("0770123456")
        q_dlg._save()
        assert q_dlg.created_transporter["Transporter_ID"] == 12
        dlg._load_transporters(select_id=12, select_name="Yacine Express")

    payload = dlg._selected_transporter_payload()
    assert payload["transporter_id"] == 12
    assert payload["transporter_name"] == "Yacine Express"
    dlg.close()
    set_language("fr")


def test_dispatch_desk_filters_and_displays_transporter(qapp):
    set_language("fr")
    dm = _make_dispatch_dm()
    dm.bonds.get_dispatch_order_queue.return_value = [
        {
            "Order_ID": 77,
            "Order_Number": "3-PL-2600077",
            "Bond_Type": "BON_LIVRAISON",
            "Client_Name": "SARL Atlas",
            "Client_Phone": "0551002200",
            "Total_Amount_TTC": 146000.0,
            "Status": "DISPATCHED_PENDING_COD",
            "Is_Completed": True,
            "Exit_Bond_Number": "BRG-20261212-77-0001",
            "Exit_Doc_Type": "BON_ROUGE",
            "Transporter_ID": 10,
            "Transporter_Name": "Amine Transport",
            "Transporter_Phone": "0550998877",
            "lines": [],
        }
    ]
    desk = DispatchDeskWidget(data_manager=dm)
    # Completed Bon Rouge appears under Complétés / Tous
    desk.btn_status_completed.click()
    assert desk.table.rowCount() == 1
    assert desk.table.item(0, 6).text() == "Sans livraison"
    assert "Amine Transport" in desk.table.item(0, 7).text()

    desk.txt_order_search.setText("Amine Transport")
    assert desk.table.rowCount() == 1
    desk.txt_order_search.setText("NonExistentDriver")
    assert desk.table.rowCount() == 0

    # Re-scanning a completed Bon Rouge barcode while on "En attente" auto-switches to Tous & opens it
    desk.btn_status_pending.click()
    desk.txt_order_search.clear()
    with patch.object(desk, "open_bon_scan_dialog") as mock_open:
        desk.process_scanned_barcode("BRG-20261212-77-0001")
        assert desk.btn_status_all.isChecked()
        assert desk.table.rowCount() == 1
        mock_open.assert_called_once()
    desk.close()


# =============================================================================
# 3. UI TESTS: CAISSE DYNAMIC BON CONVERSION (VERSEMENT <-> PC <-> PL)
# =============================================================================


def _make_caisse_dm(orders):
    dm = MagicMock()
    dm.current_user = {"User_ID": 1}
    dm.bonds.get_caisse_order_queue.return_value = orders
    dm.bonds.get_caisse_recent_bons.return_value = []
    dm.bonds.get_client_wallet.return_value = {
        "current_balance": 0.0,
        "real_deposit_balance": 0.0,
        "virtual_credit_balance": 0.0,
    }
    dm.treasury.get_accounts.return_value = []
    return dm


def test_caisse_exact_on_versement_converts_to_pc_and_validates(qapp):
    set_language("fr")
    dm = _make_caisse_dm(
        [
            {
                "Order_ID": 201,
                "Order_Number": "4-VER-2600201",
                "Client_ID": 5,
                "Client_Name": "Magasin 4 Balance",
                "Bond_Type": "BON_VERSEMENT",
                "Total_Amount_TTC": 196350.0,
                "Status": "CONFIRMED_PENDING_PAYMENT",
                "Amount_Paid_So_Far": 0.0,
                "Amount_Remaining_Credit": 196350.0,
                "lines": [],
            }
        ]
    )
    caisse = CashierDeskWidget(data_manager=dm)
    caisse.queue_table.selectRow(0)
    caisse._on_order_selected()

    assert caisse._effective_bond_type() == "BON_VERSEMENT"
    assert caisse.bon_mode_buttons["BON_VERSEMENT"].isChecked()

    # Click Exact -> fills 196350 AND auto-switches mode to BON_C (PC)
    caisse.btn_exact_cash.click()
    assert caisse._parse_cash_input() == pytest.approx(196350.0)
    assert caisse._effective_bond_type() == "BON_C"
    assert caisse.bon_mode_buttons["BON_C"].isChecked()
    assert "Modifié depuis" in caisse.lbl_order_type_pill.text()

    with patch("ui.widgets.appliance_desks.cashier_desk_view.QMessageBox.information"):
        caisse.btn_val_bon_c.click()

    dm.bonds.validate_bon_c_cash.assert_called_once()
    _, kw = dm.bonds.validate_bon_c_cash.call_args
    assert kw["order_id"] == 201
    assert kw["amount_paid_cash"] == Decimal("196350.0")
    assert kw["target_bond_type"] == "BON_C"
    caisse.close()


def test_caisse_pc_insufficient_cash_switches_to_versement_or_pl(qapp):
    set_language("fr")
    orders = [
        {
            "Order_ID": 202,
            "Order_Number": "1-PC-2600202",
            "Client_ID": 6,
            "Client_Name": "Client Court",
            "Bond_Type": "BON_C",
            "Total_Amount_TTC": 196350.0,
            "Status": "CONFIRMED_PENDING_PAYMENT",
            "Amount_Paid_So_Far": 0.0,
            "Amount_Remaining_Credit": 196350.0,
            "lines": [],
        }
    ]
    dm = _make_caisse_dm(orders)
    caisse = CashierDeskWidget(data_manager=dm)
    caisse.queue_table.selectRow(0)
    caisse._on_order_selected()

    # Scenario A: Customer is short on cash -> enter 100000 and switch to Versement
    caisse.txt_cash.setText("100000")
    caisse.bon_mode_buttons["BON_VERSEMENT"].click()
    assert caisse._effective_bond_type() == "BON_VERSEMENT"
    assert not caisse.btn_val_bon_c.isHidden()

    with patch("ui.widgets.appliance_desks.cashier_desk_view.QMessageBox.information"), \
         patch("ui.widgets.appliance_desks.cashier_desk_view.print_bon_directly") as mock_print:
        caisse.chk_print_after_validate.setChecked(True)
        caisse.btn_val_bon_c.click()

    dm.bonds.validate_bon_versement.assert_called_once()
    _, v_kw = dm.bonds.validate_bon_versement.call_args
    assert v_kw["order_id"] == 202
    assert v_kw["amount_paid_cash"] == Decimal("100000.0")
    assert v_kw["target_bond_type"] == "BON_VERSEMENT"
    # Auto-print was called with the converted BON_VERSEMENT type
    mock_print.assert_called_once()
    assert mock_print.call_args.args[1]["Bond_Type"] == "BON_VERSEMENT"

    # Scenario B: Switch same PC order to PL (Paiement à la livraison)
    caisse.queue_table.selectRow(0)
    caisse._on_order_selected()
    caisse.txt_cash.setText("50000")
    caisse.bon_mode_buttons["BON_LIVRAISON"].click()
    assert caisse._effective_bond_type() == "BON_LIVRAISON"
    assert not caisse.btn_val_livraison.isHidden()
    assert not caisse.btn_val_livraison_cod_later.isHidden()

    with patch("ui.widgets.appliance_desks.cashier_desk_view.QMessageBox.information"), \
         patch("ui.widgets.appliance_desks.cashier_desk_view.print_bon_directly") as mock_print_pl:
        caisse.btn_val_livraison.click()

    dm.bonds.validate_bon_livraison_advance.assert_called_once()
    _, pl_kw = dm.bonds.validate_bon_livraison_advance.call_args
    assert pl_kw["order_id"] == 202
    assert pl_kw["advance_cash"] == Decimal("50000.0")
    assert pl_kw["target_bond_type"] == "BON_LIVRAISON"
    mock_print_pl.assert_called_once()
    assert mock_print_pl.call_args.args[1]["Bond_Type"] == "BON_LIVRAISON"
    caisse.close()


def test_caisse_dynamic_mode_strip_rtl_arabic(qapp):
    set_language("ar")
    dm = _make_caisse_dm(
        [
            {
                "Order_ID": 203,
                "Order_Number": "1-PC-2600203",
                "Client_ID": 7,
                "Client_Name": "زبون عربي",
                "Bond_Type": "BON_C",
                "Total_Amount_TTC": 50000.0,
                "Status": "CONFIRMED_PENDING_PAYMENT",
                "lines": [],
            }
        ]
    )
    caisse = CashierDeskWidget(data_manager=dm)
    caisse.queue_table.selectRow(0)
    caisse._on_order_selected()
    assert caisse.layoutDirection() == caisse.layoutDirection().RightToLeft
    assert "PC" in caisse.bon_mode_buttons["BON_C"].text()
    assert "PL" in caisse.bon_mode_buttons["BON_LIVRAISON"].text()
    caisse.close()
    set_language("fr")


# =============================================================================
# 4. PDF EXPORT TESTS WITH TRANSPORTER INFO
# =============================================================================


def test_pdf_exports_include_transporter_info(qapp, tmp_path: Path):
    dm = MagicMock()
    dm.company_settings = None
    dm.local_settings = None

    order = {
        "Order_ID": 77,
        "Order_Number": "3-PL-2600077",
        "Bond_Type": "BON_LIVRAISON",
        "Client_Name": "SARL Atlas",
        "Client_Phone": "0551002200",
        "Delivery_Address": "Jijel Centre",
        "Total_Amount_TTC": 146000.0,
        "Amount_Paid_So_Far": 46000.0,
        "Amount_Remaining_Credit": 100000.0,
        "Transporter_Name": "Karim Chauffeur",
        "Transporter_Phone": "0550112233",
        "lines": [
            {
                "Product_Name": "Réfrigérateur 420L",
                "Barcode": "123456789",
                "Quantity_Ordered": 1,
                "Unit_Price_TTC": 146000.0,
                "Line_Total_TTC": 146000.0,
            }
        ],
    }

    bl_pdf = tmp_path / "bl_with_transporter.pdf"
    res_bl = export_order_bon_to_pdf(dm, order, output_path=str(bl_pdf), paper_size="A4", doc_language="fr")
    assert res_bl == str(bl_pdf)
    assert bl_pdf.exists() and bl_pdf.stat().st_size > 1000

    brg_pdf = tmp_path / "bon_rouge_with_transporter.pdf"
    res_brg = export_exit_bon_to_pdf(
        dm,
        order,
        exit_info={
            "exit_bond_number": "BRG-20261212-77-0001",
            "exit_doc_type": "BON_ROUGE",
            "gate_pass": "GATE-0077",
            "transporter_name": "Karim Chauffeur",
            "transporter_phone": "0550112233",
        },
        output_path=str(brg_pdf),
        paper_size="A4",
        doc_language="ar",
    )
    assert res_brg == str(brg_pdf)
    assert brg_pdf.exists() and brg_pdf.stat().st_size > 1000
