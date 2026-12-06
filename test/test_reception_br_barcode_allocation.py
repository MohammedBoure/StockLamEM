# -*- coding: utf-8 -*-
"""
Unit tests verifying Bon de Réception internal barcode allocation (`BR<BR_ID>-<NNN>`):
- Strictly uses BR_ID + item sequence inside the reception (independent of PO_ID).
- Enforces prefix & global uniqueness across all locations under MySQL lock.
- Covers add_reception_line (with/without PO_ID, concurrent collision across locations,
  invalid/legacy preferred_barcode), process_full_reception multi-line allocation,
  InventoryBatchManager.get_next_reception_barcode, and ReceptionDialog.generate_internal_barcode.
"""

from contextlib import contextmanager
import os
import sys
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QTableWidgetItem
import pytest

from database.inventory_batch_manager import InventoryBatchManager
from database.reception_log_manager import ReceptionLogManager
from ui.widgets.procurement.reception_dialog.reception_dialog import ReceptionDialog


class InMemoryReceptionCursor:
    """In-memory SQL cursor simulating Reception_Log, Inventory_Batches, and MySQL GET_LOCK."""

    def __init__(self, state):
        self.state = state
        self.lastrowid = None
        self._rows = []

    def execute(self, sql, params=None):
        q = " ".join(str(sql).split())
        p = tuple(params or ())
        self._rows = []

        if q.startswith("SELECT GET_LOCK"):
            self._rows = [(1,)]
        elif q.startswith("SELECT RELEASE_LOCK"):
            self._rows = [(1,)]
        elif q.startswith("SHOW COLUMNS FROM Inventory_Batches"):
            self._rows = [("ok",)]
        elif q.startswith("SELECT Internal_Barcode FROM Inventory_Batches WHERE BR_ID = %s AND Internal_Barcode LIKE %s"):
            br_id, like_pat = p[0], p[1].rstrip("%")
            self._rows = [
                (b["Internal_Barcode"],)
                for b in self.state["batches"].values()
                if b["BR_ID"] == br_id and str(b["Internal_Barcode"] or "").startswith(like_pat)
            ]
        elif q.startswith("SELECT Internal_Barcode FROM Inventory_Batches WHERE Internal_Barcode LIKE %s"):
            like_pat = p[0].rstrip("%")
            self._rows = [
                (b["Internal_Barcode"],)
                for b in self.state["batches"].values()
                if str(b["Internal_Barcode"] or "").startswith(like_pat)
            ]
        elif q.startswith("SELECT Batch_ID FROM Inventory_Batches WHERE Internal_Barcode = %s"):
            bc = p[0]
            excl = p[1] if len(p) > 1 else None
            matches = [
                (bid,)
                for bid, b in self.state["batches"].items()
                if b["Internal_Barcode"] == bc and bid != excl
            ]
            self._rows = matches[:1]
        elif q.startswith("SELECT COUNT(*) FROM Inventory_Batches WHERE Internal_Barcode = %s"):
            bc = p[0]
            cnt = sum(1 for b in self.state["batches"].values() if b["Internal_Barcode"] == bc)
            self._rows = [(cnt,)]
        elif q.startswith("INSERT INTO Reception_Log"):
            br_id = self.state["next_br_id"]
            self.state["next_br_id"] += 1
            self.state["receptions"][br_id] = {"BR_ID": br_id, "PO_ID": p[0]}
            self.lastrowid = br_id
        elif q.startswith("INSERT INTO Inventory_Batches"):
            bid = self.state["next_batch_id"]
            self.state["next_batch_id"] += 1
            if "(BR_ID, PO_ID, Product_ID" in q:
                br_id, po_id, prod_id, loc_id = p[0], p[1], p[2], p[3]
                barcode = p[17]
            else:
                # process_full_reception order:
                # (Product_ID, Location_ID, Lot, Exp, Qty_Init, Qty_Curr, PO_ID, BR_ID, Status, Internal_Barcode, ...)
                prod_id, loc_id = p[0], p[1]
                po_id, br_id, barcode = p[6], p[7], p[8]
            self.state["batches"][bid] = {
                "Batch_ID": bid,
                "BR_ID": br_id,
                "PO_ID": po_id,
                "Product_ID": prod_id,
                "Location_ID": loc_id,
                "Internal_Barcode": barcode,
            }
            self.lastrowid = bid

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


def _make_db():
    state = {"batches": {}, "receptions": {}, "next_br_id": 15, "next_batch_id": 1}

    class FakeConn:
        def start_transaction(self):
            pass

        def cursor(self, dictionary=False):
            return InMemoryReceptionCursor(state)

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

        def is_connected(self):
            return True

    db = MagicMock()
    db.get_raw_connection.side_effect = lambda: FakeConn()

    @contextmanager
    def _ctx():
        yield FakeConn()

    db.get_db_connection = _ctx
    return db, state


def test_br_barcode_prefix_and_next_reception_barcode_ignores_po_id():
    db, state = _make_db()
    batch_mgr = InventoryBatchManager(db)

    assert batch_mgr.get_barcode_prefix_for_br(15) == "BR15-"
    # PO_ID is ignored even when passed
    assert batch_mgr.get_next_reception_barcode(15, po_id=2618) == "BR15-001"
    assert batch_mgr.get_next_reception_barcode(15, po_id=None) == "BR15-001"

    # Existing BR15-001 in location 1 -> next is BR15-002
    state["batches"][1] = {"Batch_ID": 1, "BR_ID": 15, "PO_ID": 2618, "Location_ID": 1, "Internal_Barcode": "BR15-001"}
    # Also simulate global collision on BR15-002 in another location -> skips to BR15-003
    state["batches"][2] = {"Batch_ID": 2, "BR_ID": 99, "PO_ID": None, "Location_ID": 2, "Internal_Barcode": "BR15-002"}
    assert batch_mgr.get_next_reception_barcode(15, po_id=2618) == "BR15-003"


def test_add_reception_line_enforces_br_format_and_rejects_cross_location_duplicates():
    db, state = _make_db()
    mgr = ReceptionLogManager(db)
    mgr.stock_movement_log = MagicMock()

    # 1. With PO_ID=2618 and wrong-format preferred_barcode ("2618001") -> forces BR15-001
    line1 = {
        "BR_ID": 15,
        "PO_ID": 2618,
        "Product_ID": 101,
        "Location_ID": 1,
        "Quantity_Initial": 5,
        "Quantity_Current": 5,
        "Unit_Price_Received": 1000.0,
        "Internal_Barcode": "2618001",
    }
    ok1, _ = mgr.add_reception_line(line1)
    assert ok1 is True
    assert line1["Internal_Barcode"] == "BR15-001"

    # 2. Concurrent collision across a DIFFERENT Location_ID (Location 2 passing stale "BR15-001")
    #    must be rejected and reallocated atomically as BR15-002.
    line2 = {
        "BR_ID": 15,
        "PO_ID": 2618,
        "Product_ID": 102,
        "Location_ID": 2,
        "Quantity_Initial": 3,
        "Quantity_Current": 3,
        "Unit_Price_Received": 2000.0,
        "Internal_Barcode": "BR15-001",
    }
    ok2, _ = mgr.add_reception_line(line2)
    assert ok2 is True
    assert line2["Internal_Barcode"] == "BR15-002"

    # 3. Direct BL without PO_ID (PO_ID=None, BR_ID=88) and empty barcode -> BR88-001
    line3 = {
        "BR_ID": 88,
        "PO_ID": None,
        "Product_ID": 103,
        "Location_ID": 1,
        "Quantity_Initial": 4,
        "Quantity_Current": 4,
        "Unit_Price_Received": 1500.0,
        "Internal_Barcode": "",
    }
    ok3, _ = mgr.add_reception_line(line3)
    assert ok3 is True
    assert line3["Internal_Barcode"] == "BR88-001"


def test_process_full_reception_generates_sequential_br_barcodes_with_or_without_po():
    db, state = _make_db()
    mgr = ReceptionLogManager(db)
    mgr.stock_movement_log = MagicMock()
    mgr._recalculate_reception_totals = MagicMock()

    ok, _ = mgr.process_full_reception(
        header_data={"PO_ID": None, "Supplier_ID": 5, "Document_Type": "BL", "Supplier_BL_Ref": "BL-77"},
        items=[
            {"Product_ID": 1, "Location_ID": 1, "Qty_Received": 2},
            {"Product_ID": 2, "Location_ID": 1, "Qty_Received": 4},
            {"Product_ID": 3, "Location_ID": 2, "Qty_Received": 1},
        ],
        user_id=1,
    )
    assert ok is True
    barcodes = [b["Internal_Barcode"] for b in state["batches"].values()]
    assert barcodes == ["BR15-001", "BR15-002", "BR15-003"]


def test_reception_dialog_generate_internal_barcode_uses_br_id_and_increments_on_table_match():
    app = QApplication.instance() or QApplication(sys.argv)
    db, state = _make_db()

    mgr = MagicMock()
    mgr.db = db
    mgr.batches = InventoryBatchManager(db)
    mgr.products.get_all_products.return_value = []
    mgr.locations = MagicMock()

    # Case A: With PO_ID=505 and BR_ID=15 -> generates BR15-001, then BR15-002 if already in table
    dlg = ReceptionDialog(
        po_data={"PO_ID": 505, "Supplier_ID": 1, "Supplier_Name": "Fournisseur Test"},
        locations_list=[],
        location_manager=mgr.locations,
        manager=mgr,
        printer_manager=MagicMock(),
    )
    dlg.br_id = 15
    assert dlg.generate_internal_barcode() == "BR15-001"

    dlg.table_items.insertRow(0)
    dlg.table_items.setItem(0, 0, QTableWidgetItem("Produit A"))
    dlg.table_items.setItem(0, 2, QTableWidgetItem("BR15-001"))
    assert dlg.generate_internal_barcode() == "BR15-002"
    dlg.deleteLater()

    # Case B: Without PO_ID (PO_ID=None) and BR_ID=88 -> generates BR88-001, then BR88-002
    dlg_direct = ReceptionDialog(
        po_data={"PO_ID": None, "Supplier_ID": 1, "Supplier_Name": "Fournisseur Test"},
        locations_list=[],
        location_manager=mgr.locations,
        manager=mgr,
        printer_manager=MagicMock(),
    )
    dlg_direct.br_id = 88
    assert dlg_direct.generate_internal_barcode() == "BR88-001"

    dlg_direct.table_items.insertRow(0)
    dlg_direct.table_items.setItem(0, 0, QTableWidgetItem("Produit B"))
    dlg_direct.table_items.setItem(0, 2, QTableWidgetItem("BR88-001"))
    assert dlg_direct.generate_internal_barcode() == "BR88-002"
    dlg_direct.deleteLater()
    app.processEvents()
