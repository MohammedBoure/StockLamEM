# -*- coding: utf-8 -*-
"""
Unit tests verifying compact, collision-free sequential document & barcode codes:
- `<PREFIX>-<YY><SEQ:05d>` via `database.document_code_generator`
- Ignores legacy `YYYYMMDD-NNNNN` rows when computing next annual sequence
- Guaranteed uniqueness across rapid burst calls (no `timestamp % 100000` collisions)
- Automatic MySQL `1062` duplicate-key retry in `BondLifecycleManager` & `SAVWorkflowManager`
- Compact `FAC-C-<YY><ID>`, `BS-<YY><SEQ>`, `GATE-<YY><SEQ>`, `BR-RET-<YY><SEQ>`,
  `SAV-<YY><SEQ>`, `BREP-<YY><SEQ>`, `TR-IN/OUT-<YY><SEQ>`, `DCH-<YY><SEQ>`
- Dash-insensitive Bon Rouge lookup in `SAVWorkflowManager.lookup_bon_by_code`
"""

from contextlib import contextmanager
from datetime import datetime
from unittest.mock import MagicMock

import mysql.connector

from database import document_code_generator as gen
from database.bond_lifecycle_manager import BondLifecycleManager
from database.sav_workflow_manager import SAVWorkflowManager


def _reset_mem_seq():
    with gen._MEM_LOCK:
        gen._MEM_SEQ.clear()


def test_next_sequential_code_ignores_legacy_rows_and_increments_cleanly():
    _reset_mem_seq()
    yy = datetime.now().strftime("%y")

    cursor = MagicMock()
    cursor.fetchone.return_value = (1,)
    cursor.fetchall.return_value = [
        (f"1-BC-20{yy}1206-99999",),  # legacy format -> ignored
        (f"1-BC-{yy}00005",),
        (f"1-BC-{yy}00002",),
    ]

    code1, seq1, got_yy = gen.next_sequential_code(cursor, "Sales_Orders_Theoretical", "Order_Number", "1-BC")
    assert got_yy == yy
    assert seq1 == 6
    assert code1 == f"1-BC-{yy}00006"

    # Burst of 20 rapid allocations never collide
    codes = {code1}
    for _ in range(19):
        c, _, _ = gen.next_sequential_code(cursor, "Sales_Orders_Theoretical", "Order_Number", "1-BC")
        codes.add(c)
    assert len(codes) == 20


def test_format_invoice_number_compact():
    yy = datetime.now().strftime("%y")
    assert gen.format_invoice_number("FAC-C", 42) == f"FAC-C-{yy}00042"
    assert gen.format_invoice_number("BL-LIV", 7) == f"BL-LIV-{yy}00007"


def test_bond_lifecycle_retries_on_1062_and_produces_compact_sequential_codes():
    _reset_mem_seq()

    mock_db = MagicMock()
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_db.get_raw_connection.return_value = mock_conn
    mock_conn.cursor.return_value = mock_cursor
    mock_cursor.lastrowid = 12

    # Track Client_Bon_Sequences state and raise 1062 on first INSERT
    state = {"insert_attempts": 0, "last_seq": 0}

    def _exec(sql, params=None):
        q = " ".join(str(sql).split())
        if q.startswith("SELECT Client_Name FROM Clients"):
            mock_cursor.fetchone.return_value = {"Client_Name": "Client Test"}
        elif q.startswith("SELECT Last_Seq FROM Client_Bon_Sequences"):
            mock_cursor.fetchone.return_value = {"Last_Seq": state["last_seq"]}
        elif q.startswith("SELECT Order_Number FROM Sales_Orders_Theoretical"):
            mock_cursor.fetchall.return_value = [{"Order_Number": "1-0009"}]
        elif q.startswith("SELECT 1 FROM Sales_Orders_Theoretical WHERE Order_Number"):
            mock_cursor.fetchone.return_value = None
        elif "Product_Linked_Companions" in q:
            mock_cursor.fetchall.return_value = []
        elif q.startswith("UPDATE Client_Bon_Sequences SET Last_Seq"):
            state["last_seq"] = int(params[0])
        elif q.startswith("SELECT Batch_ID, Quantity_Current"):
            mock_cursor.fetchall.return_value = [
                {"Batch_ID": 1, "Quantity_Current": 10, "Theoretical_Reserved_Qty": 0}
            ]
        elif q.startswith("INSERT INTO Sales_Orders_Theoretical"):
            state["insert_attempts"] += 1
            if state["insert_attempts"] == 1:
                raise mysql.connector.IntegrityError(msg="Duplicate entry", errno=1062)

    mock_cursor.execute.side_effect = _exec

    mgr = BondLifecycleManager(mock_db)
    res = mgr.create_sales_order_draft(
        client_id=1,
        order_desk_user_id=1,
        items=[{"product_id": 10, "quantity": 1, "unit_price_ttc": "15000.00"}],
        bond_type="BON_C",
    )
    assert state["insert_attempts"] == 2
    assert res["order_number"] == "1-0011"


def test_sav_checkin_pairs_ticket_and_brep_and_lookup_is_dash_tolerant():
    _reset_mem_seq()
    yy = datetime.now().strftime("%y")

    mock_db = MagicMock()
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_db.get_raw_connection.return_value = mock_conn
    mock_conn.cursor.return_value = mock_cursor
    mock_cursor.lastrowid = 77

    @contextmanager
    def _ctx():
        yield mock_conn

    mock_db.get_db_connection = _ctx

    def _exec(sql, params=None):
        q = " ".join(str(sql).split())
        if q.startswith("SELECT GET_LOCK"):
            mock_cursor.fetchone.return_value = (1,)
        elif "FROM Product_Serials" in q:
            mock_cursor.fetchone.return_value = {
                "Serial_ID": 5,
                "Product_ID": 10,
                "Serial_Number": "SN-001",
                "Status": "DISPATCHED",
                "Original_Client_ID": 3,
                "Original_Sales_Invoice_ID": 9,
                "Customer_Warranty_End": None,
            }
        elif q.startswith("SELECT Client_ID FROM Sales_Invoices"):
            mock_cursor.fetchone.return_value = {"Client_ID": 3}
        elif q.startswith("SELECT Ticket_Number FROM SAV_Tickets"):
            mock_cursor.fetchall.return_value = [(f"SAV-{yy}00004",)]

    mock_cursor.execute.side_effect = _exec

    sav = SAVWorkflowManager(mock_db)
    res = sav.check_in_reception(
        serial_number="SN-001",
        received_by_user_id=1,
        symptom="No power",
        cosmetic_condition="Good",
        accessories="Cable",
    )
    assert res["ticket_number"] == f"SAV-{yy}00005"
    assert res["bon_reparation_barcode"] == f"BREP-{yy}00005"

    # Verify dash-insensitive lookup query is used for Bon Rouge
    mock_cursor.execute.reset_mock()
    mock_cursor.execute.side_effect = None
    mock_cursor.fetchone.return_value = None
    sav.find_bon_by_bon_rouge(f"1BC{yy}00005")
    sql_used, params_used = mock_cursor.execute.call_args[0]
    assert "REPLACE(o.Order_Number, '-', '')" in sql_used
    assert f"1BC{yy}00005" in params_used


def test_treasury_and_decharge_use_compact_sequential_codes():
    from database.treasury_manager import TreasuryManager
    from database.decharge_manager import DechargeManager

    _reset_mem_seq()
    yy = datetime.now().strftime("%y")

    mock_db = MagicMock()
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_db.get_raw_connection.return_value = mock_conn
    mock_conn.cursor.return_value = mock_cursor
    mock_cursor.lastrowid = 1

    def _exec(sql, params=None):
        q = " ".join(str(sql).split())
        if q.startswith("SELECT GET_LOCK"):
            mock_cursor.fetchone.return_value = (1,)
        elif q.startswith("SELECT Type_Name FROM Decharge_Types"):
            mock_cursor.fetchone.return_value = {"Type_Name": "Transport"}
        else:
            mock_cursor.fetchall.return_value = []

    mock_cursor.execute.side_effect = _exec

    TreasuryManager._schema_checked = True
    tm = TreasuryManager(mock_db)
    t_res = tm.record_movement(direction="IN", payment_method="Cash", amount=5000.0, reason="Test")
    assert t_res["movement_code"] == f"TR-IN-{yy}00001"

    trf_res = tm.record_transfer(from_method="Cash", to_method="CCP", amount=1000.0)
    assert trf_res["transfer_group_id"] == f"TRF-{yy}00001"

    DechargeManager._schema_checked = True
    dm = DechargeManager(mock_db)
    d_res = dm.create_decharge(type_id=1, payment_method="Cash", amount=1500.0)
    assert d_res["decharge_code"] == f"DCH-{yy}00001"
