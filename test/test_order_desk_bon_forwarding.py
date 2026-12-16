# -*- coding: utf-8 -*-
"""
End-to-end verification tests ensuring creating Bons in OrderDeskWidget (واجهة الطلب):
1. Forwards all 4 Bond_Types (BON_C, BON_CREDIT, BON_LIVRAISON, BON_VERSEMENT) with exact
   payment_method_requested enum values, items, client_id, phone, and delivery metadata.
2. Respects delivery_address edits made in OrderClientDialog even when WITH_DELIVERY was set.
3. Populates complete bon_snapshot metadata and DB queries (get_order_by_id / get_order_desk_bons)
   for Caisse forwarding and PDF export.
4. Preserves bond_type and delivery_details when editing a Bon via open_bon_in_edit_session.
5. Triggers CashierDeskWidget.refresh_queue() via ApplianceWorkflowTab for all 4 Bond_Types.
"""

import os
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from database.bond_lifecycle_manager import BondLifecycleManager
from ui.widgets.appliance_desks.appliance_workflow_tab import ApplianceWorkflowTab
from ui.widgets.appliance_desks.order_desk_view import OrderDeskWidget


@pytest.fixture(scope="module")
def qapp():
    os.environ["PYTEST_CURRENT_TEST"] = "1"
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class _FakeCursor:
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


class _FakeConn:
    def __init__(self, handler):
        self._handler = handler
        self.in_transaction = False
        self.committed = False
        self.rolled_back = False

    def start_transaction(self):
        self.in_transaction = True

    def commit(self):
        self.committed = True
        self.in_transaction = False

    def rollback(self):
        self.rolled_back = True
        self.in_transaction = False

    def close(self):
        pass

    def cursor(self, dictionary=True):
        return _FakeCursor(self._handler)


class _FakeDB:
    def __init__(self, handler):
        self._handler = handler
        self.last_conn = None

    def get_raw_connection(self):
        self.last_conn = _FakeConn(self._handler)
        return self.last_conn

    def get_db_connection(self):
        class _Ctx:
            def __init__(self, conn):
                self._conn = conn

            def __enter__(self):
                return self._conn

            def __exit__(self, exc_type, exc, tb):
                return False

        return _Ctx(_FakeConn(self._handler))


def _make_dm(real_bonds: BondLifecycleManager):
    dm = MagicMock()
    dm.current_user = {"User_ID": 7, "Role": "Admin"}
    dm.manufacturers.get_all_manufacturers.return_value = []
    dm.families.get_all_families.return_value = []
    dm.colors.get_all_colors.return_value = []
    dm.clients.get_all_clients.return_value = [
        {"Client_ID": 1, "Client_Name": "Client Comptoir", "Phone": "", "Address": "", "Price_Tier": "Prix_1"},
        {"Client_ID": 8, "Client_Name": "Sami Haddad", "Phone": "0551223344", "Address": "Jijel (جيجل)", "Price_Tier": "Prix_1"},
    ]
    dm.serials.get_catalog_with_theoretical_stock.return_value = [
        {
            "Product_ID": 301,
            "Brand_Mark": "Samsung",
            "Product_Name": "Réfrigérateur 500L",
            "Primary_Ref": "SAM-500",
            "Color_Finish": "Inox",
            "Physical_Qty": 10,
            "Available_Theoretical_Qty": 10,
            "Unit_Price_TTC": 140000.0,
            "Price_1_TTC": 140000.0,
            "Purchase_Price_TTC": 110000.0,
        }
    ]
    dm.bonds = real_bonds
    return dm


def _build_recording_bond_manager():
    recorded = {
        "order_inserts": [],
        "line_inserts": [],
        "batch_updates": [],
        "order_updates": [],
    }

    def handler(sql, params, cur):
        up = " ".join(sql.split()).upper()
        if up.startswith("SHOW COLUMNS FROM"):
            return [{"Field": "col", "Type": "enum('BON_C','BON_CREDIT','BON_LIVRAISON','BON_VERSEMENT','VERSEMENT','Partial')"}]
        if "SELECT COALESCE(MAX(" in up or "MAX(CAST(" in up:
            return []
        if "SELECT ORDER_NUMBER FROM SALES_ORDERS_THEORETICAL" in up:
            return []
        if "FROM PRODUCT_LINKED_COMPANIONS" in up:
            return []
        if up.startswith("INSERT INTO SALES_ORDERS_THEORETICAL"):
            recorded["order_inserts"].append(params)
            cur.lastrowid = 500 + len(recorded["order_inserts"])
            return []
        if "FROM INVENTORY_BATCHES" in up and "FOR UPDATE" in up:
            return [{"Batch_ID": 91, "Quantity_Current": 10, "Theoretical_Reserved_Qty": 0}]
        if up.startswith("UPDATE INVENTORY_BATCHES SET THEORETICAL_RESERVED_QTY"):
            recorded["batch_updates"].append(params)
            return []
        if up.startswith("INSERT INTO SALES_ORDER_LINES_THEORETICAL"):
            recorded["line_inserts"].append(params)
            return []
        if "FROM SALES_ORDERS_THEORETICAL O" in up and "WHERE O.ORDER_ID = %S" in up:
            assert "O.DELIVERY_MODE" in up
            assert "O.DELIVERY_COST_PAYER" in up
            return [{
                "Order_ID": 501,
                "Order_Number": "3-PL-26-0001",
                "Client_ID": 8,
                "Order_Desk_User_ID": 7,
                "Client_Name": "Sami Haddad",
                "Client_Phone": "0551223344",
                "Client_Address": "Jijel (جيجل)",
                "Bond_Type": "BON_LIVRAISON",
                "Total_Amount_HT": Decimal("117647.06"),
                "Total_Amount_TTC": Decimal("140000.00"),
                "Status": "CONFIRMED_PENDING_PAYMENT",
                "Payment_Method_Requested": "LIVRAISON_COD",
                "Order_Date": "2026-12-16 10:00:00",
                "Delivery_Address": "Taher (الطاهير) - Bazoul (بازول)",
                "Delivery_Phone": "0551223344",
                "Delivery_Notes": "Livraison | Payé par Client",
                "Delivery_Mode": "WITH_DELIVERY",
                "Delivery_Cost_Payer": "CLIENT",
                "Delivery_Schedule_Type": "ON_CALL",
                "Delivery_Requested_At": None,
                "Transporter_ID": None,
                "Transporter_Name": "",
                "Transporter_Phone": "",
                "Invoice_ID": None,
                "Invoice_No": None,
                "Amount_Paid_So_Far": Decimal("0.00"),
                "Amount_Remaining_Credit": Decimal("140000.00"),
            }]
        if "FROM SALES_ORDER_LINES_THEORETICAL" in up and "WHERE ORDER_ID = %S" in up and "FOR UPDATE" in up:
            return [{"Line_ID": 1, "Product_ID": 301, "Quantity_Ordered": 1, "Quantity_Dispatched": 0}]
        if "SELECT ORDER_ID, ORDER_NUMBER, CLIENT_ID, BOND_TYPE, STATUS FROM SALES_ORDERS_THEORETICAL" in up:
            return [{"Order_ID": 501, "Order_Number": "3-PL-26-0001", "Client_ID": 8, "Bond_Type": "BON_LIVRAISON", "Status": "CONFIRMED_PENDING_PAYMENT"}]
        if "FROM SALES_INVOICES" in up and "FOR UPDATE" in up:
            return []
        if up.startswith("UPDATE SALES_ORDERS_THEORETICAL SET"):
            recorded["order_updates"].append(params)
            return []
        return []

    db = _FakeDB(handler)
    mgr = BondLifecycleManager(db)
    return mgr, recorded


@pytest.mark.parametrize(
    "bond_type,btn_attr,expected_pay",
    [
        ("BON_C", "btn_bon_c", "CASH"),
        ("BON_CREDIT", "btn_credit", "CREDIT"),
        ("BON_LIVRAISON", "btn_livraison", "LIVRAISON_COD"),
        ("BON_VERSEMENT", "btn_versement", "VERSEMENT"),
    ],
)
def test_order_desk_all_four_bond_types_create_and_forward_cleanly(qapp, bond_type, btn_attr, expected_pay):
    mgr, recorded = _build_recording_bond_manager()
    dm = _make_dm(mgr)
    desk = OrderDeskWidget(dm)
    try:
        desk.refresh_catalog()
        desk._add_product_to_session(desk._active_session_id, desk._catalog_filtered_items[0])

        # Configure WITH_DELIVERY with an initial address, then refine in OrderClientDialog
        sdata = desk._sessions[desk._active_session_id]
        sdata["delivery_details"] = {
            "delivery_mode": "WITH_DELIVERY",
            "delivery_cost_payer": "CLIENT",
            "delivery_schedule_type": "ON_CALL",
            "delivery_requested_at": None,
            "delivery_address": "Jijel (جيجل)",
            "delivery_notes_text": "Avec livraison | Sur appel",
        }
        desk._sync_delivery_bar_from_session(desk._active_session_id)

        getattr(desk, btn_attr).click()

        with patch.object(
            desk,
            "_prompt_order_client",
            return_value={
                "client_id": 8,
                "client_name": "Sami Haddad",
                "client_phone": "0551223344",
                "client_address": "Jijel (جيجل)",
                "delivery_address": "Taher (الطاهير) - Bazoul (بازول)",
            },
        ), patch.object(QMessageBox, "information"):
            desk.btn_confirm_order.click()

        assert len(recorded["order_inserts"]) == 1
        ins = recorded["order_inserts"][0]
        # Tuple: (order_num, client_id, order_desk_user_id, scanner_session_id,
        #         normalized_bond, total_ht, total_ttc, norm_pay_req,
        #         delivery_address, delivery_phone, delivery_notes,
        #         delivery_mode, delivery_cost_payer, delivery_schedule_type, delivery_requested_at)
        assert ins[1] == 8
        assert ins[2] == 7
        assert ins[4] == bond_type
        assert ins[6] == Decimal("140000.00")
        assert ins[7] == expected_pay
        # Confirmed delivery address from OrderClientDialog MUST win over stale delivery_details address
        assert ins[8] == "Taher (الطاهير) - Bazoul (بازول)"
        assert ins[9] == "0551223344"
        assert ins[11] == "WITH_DELIVERY"
        assert ins[12] == "CLIENT"
        assert ins[13] == "ON_CALL"

        # Line & batch theoretical reservation created properly
        assert len(recorded["line_inserts"]) == 1
        assert recorded["line_inserts"][0][1] == 301
        assert recorded["line_inserts"][0][3] == 1
        assert len(recorded["batch_updates"]) == 1
        assert recorded["batch_updates"][0] == (1, 91)

        # Complete bon_snapshot built for PDF / listeners
        snap = desk._last_created_bon
        assert snap["Bond_Type"] == bond_type
        assert snap["Delivery_Address"] == "Taher (الطاهير) - Bazoul (بازول)"
        assert snap["Delivery_Mode"] == "WITH_DELIVERY"
        assert snap["Delivery_Cost_Payer"] == "CLIENT"
        assert snap["Client_Phone"] == "0551223344"
        assert snap["Client_Address"] == "Jijel (جيجل)"

        # get_order_by_id includes Delivery_Mode & Delivery_Cost_Payer for PDF export
        fetched = mgr.get_order_by_id(501)
        assert fetched["Delivery_Mode"] == "WITH_DELIVERY"
        assert fetched["Delivery_Cost_Payer"] == "CLIENT"
    finally:
        desk.deleteLater()


def test_edit_bon_preserves_bond_type_and_delivery_details_and_forwards_phone(qapp):
    mgr, recorded = _build_recording_bond_manager()
    dm = _make_dm(mgr)
    desk = OrderDeskWidget(dm)
    try:
        sample_bon = {
            "Order_ID": 501,
            "Order_Number": "3-PL-26-0001",
            "Client_ID": 8,
            "Client_Name": "Sami Haddad",
            "Client_Phone": "0551223344",
            "Client_Address": "Jijel (جيجل)",
            "Bond_Type": "BON_LIVRAISON",
            "Status": "CONFIRMED_PENDING_PAYMENT",
            "Delivery_Address": "Taher (الطاهير) - Bazoul (بازول)",
            "Delivery_Mode": "WITH_DELIVERY",
            "Delivery_Cost_Payer": "MAGASIN",
            "Delivery_Schedule_Type": "ON_CALL",
            "Delivery_Notes": "Avec livraison | Magasin",
            "lines": [
                {
                    "Product_ID": 301,
                    "Product_Name": "Réfrigérateur 500L",
                    "Brand_Mark": "Samsung",
                    "Primary_Ref": "SAM-500",
                    "Color_Finish": "Inox",
                    "Quantity_Ordered": 1,
                    "Unit_Price_TTC": 140000.0,
                    "Purchase_Price_TTC": 110000.0,
                }
            ],
        }
        edit_sid = desk.open_bon_in_edit_session(sample_bon)
        assert desk.btn_livraison.isChecked() is True
        assert desk._sessions[edit_sid]["selected_bond_type"] == "BON_LIVRAISON"
        assert desk._sessions[edit_sid]["delivery_details"]["delivery_cost_payer"] == "MAGASIN"

        with patch.object(
            desk,
            "_prompt_order_client",
            return_value={
                "client_id": 8,
                "client_name": "Sami Haddad",
                "client_phone": "0777112233",
                "client_address": "Jijel (جيجل)",
                "delivery_address": "El Milia (الميلية) - Bellara (بلارة)",
            },
        ), patch.object(QMessageBox, "information"):
            desk.btn_confirm_order.click()

        assert len(recorded["order_updates"]) == 1
        upd = recorded["order_updates"][0]
        assert upd[1] == "BON_LIVRAISON"
        assert upd[5] == "El Milia (الميلية) - Bellara (بلارة)"
        assert upd[6] == "0777112233"
        assert upd[7] == "WITH_DELIVERY"
        assert upd[8] == "MAGASIN"
    finally:
        desk.deleteLater()


def test_workflow_tab_forwards_all_order_bon_signals_to_caisse_refresh(qapp):
    mgr, _ = _build_recording_bond_manager()
    dm = _make_dm(mgr)
    wf = ApplianceWorkflowTab(data_manager=dm)
    try:
        with patch.object(wf.cashier_desk, "refresh_queue") as mock_caisse_refresh:
            for btype in ("BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT"):
                wf.order_desk._sessions[wf.order_desk._active_session_id]["cart"] = [
                    {
                        "product_id": 301,
                        "name": "Réfrigérateur 500L",
                        "mark": "Samsung",
                        "ref": "SAM-500",
                        "coloure": "Inox",
                        "unit_price_ttc": 140000.0,
                        "purchase_price": 110000.0,
                        "quantity": 1,
                        "max_avail": 10,
                    }
                ]
                with patch.object(
                    wf.order_desk,
                    "_prompt_order_client",
                    return_value={
                        "client_id": 8,
                        "client_name": "Sami Haddad",
                        "client_phone": "0551223344",
                        "client_address": "Jijel (جيجل)",
                        "delivery_address": "",
                    },
                ), patch.object(QMessageBox, "information"):
                    wf.order_desk._submit_order(btype)

            assert mock_caisse_refresh.call_count == 4
    finally:
        wf.deleteLater()


@pytest.mark.parametrize("orig_bond_type", ["BON_LIVRAISON", "BON_VERSEMENT", "BON_CREDIT"])
def test_caisse_full_amount_always_switches_pending_bon_to_pc(qapp, orig_bond_type):
    from ui.widgets.appliance_desks.cashier_desk_view import CashierDeskWidget

    dm = MagicMock()
    dm.current_user = {"User_ID": 3, "Role": "Caissier"}
    dm.bonds.get_client_wallet.return_value = {
        "current_balance": 20000.0,
        "real_deposit_balance": 20000.0,
        "virtual_credit_balance": 0.0,
    }
    dm.bonds.get_caisse_order_queue.return_value = [
        {
            "Order_ID": 88,
            "Order_Number": "3-PL-26-0088",
            "Client_ID": 8,
            "Client_Name": "Sami Haddad",
            "Bond_Type": orig_bond_type,
            "Total_Amount_TTC": 100000.0,
            "Status": "CONFIRMED_PENDING_PAYMENT",
            "Amount_Remaining_Credit": 100000.0,
            "Delivery_Mode": "WITHOUT_DELIVERY",
            "lines": [],
        }
    ]
    caisse = CashierDeskWidget(data_manager=dm)
    try:
        caisse.queue_table.selectRow(0)
        caisse._on_order_selected()
        assert caisse._effective_bond_type() == orig_bond_type

        # Typing full amount manually (100000) automatically converts pending bon to PC (BON_C)
        caisse.txt_cash.setText("100000")
        qapp.processEvents()
        assert caisse._effective_bond_type() == "BON_C"
        assert caisse.bon_mode_buttons["BON_C"].isChecked() is True
        assert not caisse.btn_val_bon_c.isHidden()

        # Split cash (80000) + wallet (20000) == 100000 -> also triggers PC (BON_C)
        caisse.txt_cash.setText("80000")
        qapp.processEvents()
        caisse.cb_wallet.setChecked(True)
        qapp.processEvents()
        assert caisse._effective_bond_type() == "BON_C"

        with patch("ui.widgets.appliance_desks.cashier_desk_view.QMessageBox.information"):
            caisse.btn_val_bon_c.click()

        dm.bonds.validate_bon_c_cash.assert_called_once()
        kw = dm.bonds.validate_bon_c_cash.call_args.kwargs
        assert kw["order_id"] == 88
        assert kw["target_bond_type"] == "BON_C"
    finally:
        caisse.deleteLater()


def test_caisse_pl_automatically_sets_livraison_mode_in_ui_and_db(qapp):
    from ui.widgets.appliance_desks.cashier_desk_view import CashierDeskWidget

    executed_sql = []

    def handler(sql, params, cur):
        up = " ".join(sql.split()).upper()
        executed_sql.append((up, params))
        if up.startswith("SHOW COLUMNS FROM"):
            return [{"Field": "col", "Type": "enum('BON_C','BON_CREDIT','BON_LIVRAISON','BON_VERSEMENT','VERSEMENT','Partial')"}]
        if "SELECT ORDER_ID, CLIENT_ID, BOND_TYPE, TOTAL_AMOUNT_TTC, STATUS FROM SALES_ORDERS_THEORETICAL" in up:
            return [{
                "Order_ID": 95,
                "Client_ID": 8,
                "Bond_Type": "BON_C",
                "Total_Amount_TTC": Decimal("80000.00"),
                "Status": "CONFIRMED_PENDING_PAYMENT",
            }]
        if "SELECT COALESCE(MAX(" in up or "MAX(CAST(" in up or "SELECT ORDER_NUMBER FROM SALES_ORDERS_THEORETICAL" in up:
            return []
        return []

    bond_mgr = BondLifecycleManager(_FakeDB(handler))
    res = bond_mgr.validate_bon_livraison_advance(
        order_id=95,
        cashier_user_id=3,
        cash_session_id=None,
        advance_cash=Decimal("20000.00"),
        target_bond_type="BON_LIVRAISON",
    )
    assert res["bond_type"] == "BON_LIVRAISON"
    assert any(
        "DELIVERY_MODE = CASE WHEN %S = 'BON_LIVRAISON' THEN 'WITH_DELIVERY'" in sql
        for sql, _ in executed_sql
    )
    assert any(
        "SET STATUS = 'APPROVED_LIVRAISON_PENDING_DISPATCH', DELIVERY_MODE = 'WITH_DELIVERY'" in sql
        for sql, _ in executed_sql
    )

    # UI side: switching a prefilled PC order to PL resets cash and tags Delivery_Mode = WITH_DELIVERY
    dm = MagicMock()
    dm.current_user = {"User_ID": 3, "Role": "Caissier"}
    dm.bonds.get_client_wallet.return_value = {"current_balance": 0.0, "real_deposit_balance": 0.0, "virtual_credit_balance": 0.0}
    dm.bonds.get_caisse_order_queue.return_value = [
        {
            "Order_ID": 95,
            "Order_Number": "1-PC-26-0095",
            "Client_ID": 8,
            "Client_Name": "Sami Haddad",
            "Bond_Type": "BON_C",
            "Total_Amount_TTC": 80000.0,
            "Status": "CONFIRMED_PENDING_PAYMENT",
            "Amount_Remaining_Credit": 80000.0,
            "Delivery_Mode": "WITHOUT_DELIVERY",
            "lines": [],
        }
    ]
    caisse = CashierDeskWidget(data_manager=dm)
    try:
        caisse.queue_table.selectRow(0)
        caisse._on_order_selected()
        assert caisse.txt_cash.text() == "80000"

        caisse.bon_mode_buttons["BON_LIVRAISON"].click()
        qapp.processEvents()
        assert caisse._effective_bond_type() == "BON_LIVRAISON"
        assert caisse.txt_cash.text() == "0"
        assert caisse._selected_order["Delivery_Mode"] == "WITH_DELIVERY"
    finally:
        caisse.deleteLater()

    # OrderDeskWidget clicking btn_livraison automatically toggles WITH_DELIVERY
    mgr, _ = _build_recording_bond_manager()
    odm = _make_dm(mgr)
    desk = OrderDeskWidget(odm)
    try:
        desk.btn_livraison.click()
        qapp.processEvents()
        sdata = desk._sessions[desk._active_session_id]
        assert sdata["selected_bond_type"] == "BON_LIVRAISON"
        assert sdata["delivery_details"]["delivery_mode"] == "WITH_DELIVERY"
        assert desk.btn_with_delivery.isChecked() is True
    finally:
        desk.deleteLater()

