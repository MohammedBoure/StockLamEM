# database/stock_pickup_manager.py
"""
Internal stock replenishment pickup tasks (non-sale) from:
  - JIJEL_CASINO (محل جيجل كنيوة) -> auto-supplier 'Magasin Jijel'
  - ETS_KENIOUA  (مخزن بوشرقة / الشركة) -> auto-supplier 'ETS Kenioua'

Tasks are stored in the existing `branch_transfers` table with:
  Direction = 'IN', Order_ID = NULL, Status IN ('PENDING', 'PICKED_UP', 'SETTLED', 'CANCELLED')

When confirmed received in Taher, `receive_stock_pickup_to_inventory()` atomically:
  1. Ensures the matching supplier exists ('Magasin Jijel' or 'ETS Kenioua').
  2. Creates a `Reception_Log` row (Document_Type='BL', Status='Completed').
  3. Creates an `Inventory_Batches` row adding the quantity into Taher's stock.
  4. Marks the `branch_transfers` row as 'SETTLED'.
"""

from __future__ import annotations

import logging
import random
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from .base import Database

logger = logging.getLogger(__name__)

BRANCH_META: Dict[str, Dict[str, str]] = {
    "JIJEL_CASINO": {
        "label": "📍 محل جيجل كنيوة",
        "short": "محل جيجل كنيوة",
        "supplier_name": "Magasin Jijel",
        "address": "مدخل الكازينو — جيجل",
    },
    "ETS_KENIOUA": {
        "label": "🏭 مخزن بوشرقة (ETS كنيوة)",
        "short": "مخزن بوشرقة",
        "supplier_name": "ETS Kenioua",
        "address": "أمام مستشفى مجذوب السعيد — الطاهير",
    },
}


def ensure_branch_supplier(conn, partner_branch: str) -> tuple[int, str]:
    """Return (Supplier_ID, Supplier_Name), auto-creating if missing."""
    branch = str(partner_branch or "JIJEL_CASINO").strip().upper()
    meta = BRANCH_META.get(branch) or BRANCH_META["JIJEL_CASINO"]
    supplier_name = meta["supplier_name"]

    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT Supplier_ID, Supplier_Name FROM Suppliers "
        "WHERE LOWER(TRIM(Supplier_Name)) = LOWER(%s) AND Deleted_At IS NULL "
        "LIMIT 1",
        (supplier_name,),
    )
    row = cur.fetchone()
    if row:
        return int(row["Supplier_ID"]), str(row["Supplier_Name"])

    cur.execute(
        "INSERT INTO Suppliers (Supplier_Name, Address_Line1) VALUES (%s, %s)",
        (supplier_name, meta["address"]),
    )
    return int(cur.lastrowid), supplier_name


def list_catalog_products(db: Optional[Database] = None) -> List[Dict[str, Any]]:
    """Return active products for the searchable pickup selector."""
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT p.Product_ID, p.Product_Name, p.Barcode, p.Manuf_Cat_No,
                   COALESCE((
                       SELECT b.Unit_Price_Received
                       FROM Inventory_Batches b
                       WHERE b.Product_ID = p.Product_ID AND b.Unit_Price_Received > 0
                       ORDER BY b.Batch_ID DESC LIMIT 1
                   ), 0) AS Last_Cost
            FROM Products_Master p
            WHERE p.Deleted_At IS NULL
            ORDER BY p.Product_Name ASC
            """
        )
        return cur.fetchall() or []


def create_stock_pickup_task(
    partner_branch: str,
    product_id: int,
    quantity: int,
    notes: str = "",
    created_by: Optional[int] = None,
    unit_cost_ref: Optional[float] = None,
    db: Optional[Database] = None,
) -> Dict[str, Any]:
    """Create a non-sale stock replenishment pickup task in `branch_transfers`."""
    branch = str(partner_branch or "").strip().upper()
    if branch not in BRANCH_META:
        raise ValueError(f"مصدر غير صالح: {partner_branch}")
    qty = int(quantity or 0)
    if qty <= 0:
        raise ValueError("الكمية يجب أن تكون أكبر من 0.")
    pid = int(product_id or 0)
    if pid <= 0:
        raise ValueError("يرجى اختيار منتج صحيح.")

    db_obj = db or Database()
    transfer_ref = f"PKP-{datetime.now().strftime('%y%m%d')}-{random.randint(1000, 9999)}"
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT Product_ID, Product_Name FROM Products_Master WHERE Product_ID = %s AND Deleted_At IS NULL",
            (pid,),
        )
        prod = cur.fetchone()
        if not prod:
            raise ValueError("المنتج غير موجود في قاعدة البيانات.")

        if unit_cost_ref is None:
            cur.execute(
                "SELECT Unit_Price_Received FROM Inventory_Batches "
                "WHERE Product_ID = %s AND Unit_Price_Received > 0 "
                "ORDER BY Batch_ID DESC LIMIT 1",
                (pid,),
            )
            cost_row = cur.fetchone()
            unit_cost = Decimal(str(cost_row["Unit_Price_Received"])) if cost_row else Decimal("0.00")
        else:
            unit_cost = Decimal(str(max(0.0, float(unit_cost_ref))))

        total_cost = (unit_cost * qty).quantize(Decimal("0.01"))
        cur.execute(
            """
            INSERT INTO branch_transfers (
                Transfer_Ref, Partner_Branch, Direction, Order_ID, Order_Line_ID,
                Product_ID, Quantity, Unit_Cost_Ref, Total_Cost_Ref,
                Status, Notes, Created_By
            ) VALUES (%s, %s, 'IN', NULL, NULL, %s, %s, %s, %s, 'PENDING', %s, %s)
            """,
            (
                transfer_ref,
                branch,
                pid,
                qty,
                unit_cost,
                total_cost,
                (notes or "").strip() or None,
                int(created_by) if created_by else None,
            ),
        )
        tid = int(cur.lastrowid)
        conn.commit()
        return {
            "Transfer_ID": tid,
            "Transfer_Ref": transfer_ref,
            "Partner_Branch": branch,
            "Product_ID": pid,
            "Product_Name": prod["Product_Name"],
            "Quantity": qty,
            "Unit_Cost_Ref": float(unit_cost),
            "Total_Cost_Ref": float(total_cost),
            "Status": "PENDING",
            "Notes": (notes or "").strip(),
        }


def list_pending_stock_pickups(
    partner_branch: Optional[str] = None,
    include_recent_settled: bool = False,
    db: Optional[Database] = None,
) -> List[Dict[str, Any]]:
    """List internal stock pickup tasks (Direction='IN' AND Order_ID IS NULL)."""
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        where = ["bt.Direction = 'IN'", "bt.Order_ID IS NULL"]
        params: List[Any] = []
        if include_recent_settled:
            where.append("bt.Status IN ('PENDING', 'PICKED_UP', 'SETTLED')")
        else:
            where.append("bt.Status IN ('PENDING', 'PICKED_UP')")
        if partner_branch:
            where.append("bt.Partner_Branch = %s")
            params.append(str(partner_branch).strip().upper())

        cur.execute(
            f"""
            SELECT bt.Transfer_ID, bt.Transfer_Ref, bt.Partner_Branch, bt.Product_ID,
                   bt.Quantity, bt.Unit_Cost_Ref, bt.Total_Cost_Ref, bt.Status,
                   bt.Notes, bt.Created_At, bt.Settled_At,
                   p.Product_Name, p.Barcode, p.Manuf_Cat_No
            FROM branch_transfers bt
            LEFT JOIN Products_Master p ON p.Product_ID = bt.Product_ID
            WHERE {' AND '.join(where)}
            ORDER BY (bt.Status = 'SETTLED') ASC, bt.Transfer_ID DESC
            LIMIT 100
            """,
            tuple(params),
        )
        rows = cur.fetchall() or []
        for r in rows:
            meta = BRANCH_META.get(str(r.get("Partner_Branch") or "").upper()) or BRANCH_META["JIJEL_CASINO"]
            r["Branch_Label"] = meta["label"]
            r["Branch_Short"] = meta["short"]
            r["Supplier_Name"] = meta["supplier_name"]
            r["Branch_Address"] = meta["address"]
        return rows


def receive_stock_pickup_to_inventory(
    transfer_id: int,
    received_by: Optional[int] = None,
    location_id: int = 1,
    db: Optional[Database] = None,
) -> Dict[str, Any]:
    """
    Atomically confirm arrival at Taher and auto-add the quantity into:
      - Reception_Log (under Magasin Jijel or ETS Kenioua)
      - Inventory_Batches (Available stock in Taher)
    Idempotent: refuses if already SETTLED or CANCELLED.
    """
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT bt.*, p.Product_Name
            FROM branch_transfers bt
            LEFT JOIN Products_Master p ON p.Product_ID = bt.Product_ID
            WHERE bt.Transfer_ID = %s AND bt.Direction = 'IN' AND bt.Order_ID IS NULL
            FOR UPDATE
            """,
            (int(transfer_id),),
        )
        row = cur.fetchone()
        if not row:
            raise ValueError("مهمة السحب غير موجودة.")
        if str(row["Status"]).upper() not in ("PENDING", "PICKED_UP"):
            raise ValueError(f"لا يمكن الاستلام لأن حالة المهمة هي: {row['Status']}")

        branch = str(row["Partner_Branch"]).upper()
        supplier_id, supplier_name = ensure_branch_supplier(conn, branch)

        qty = int(row["Quantity"] or 0)
        pid = int(row["Product_ID"])
        tref = str(row["Transfer_Ref"])
        note_txt = str(row.get("Notes") or "").strip()

        # Copy selling prices & last valid cost from the latest batch of this product
        cur.execute(
            """
            SELECT Unit_Price_Received, Tax_Rate_Percent, Selling_Price_HT,
                   Selling_Price_HT_2, Selling_Price_HT_3, Selling_Price_HT_4,
                   Selling_TVA_Percent, Ref_Code
            FROM Inventory_Batches
            WHERE Product_ID = %s
            ORDER BY Batch_ID DESC LIMIT 1
            """,
            (pid,),
        )
        latest = cur.fetchone() or {}
        unit_cost = Decimal(str(row.get("Unit_Cost_Ref") or 0))
        if unit_cost <= 0 and latest.get("Unit_Price_Received"):
            unit_cost = Decimal(str(latest["Unit_Price_Received"]))
        total_cost = (unit_cost * qty).quantize(Decimal("0.01"))

        tva_rate = Decimal(str(latest.get("Tax_Rate_Percent") or 0))
        sell_tva = Decimal(str(latest.get("Selling_TVA_Percent") or 0))
        var_note = f"[STOCK_PICKUP:{tref}] سحب داخلي للمخزون من {supplier_name}"
        if note_txt:
            var_note += f" — {note_txt}"

        # 1. Record Reception_Log entry (auto-appears in مقاصة جيجل if Magasin Jijel)
        cur.execute(
            """
            INSERT INTO Reception_Log (
                Supplier_BL_Ref, Document_Type, Reception_Date, Supplier_ID,
                Invoice_Total_HT, Invoice_Total_TVA, Invoice_Total_TTC,
                Status, Variance_Notes, Receiver_User_ID, Received_By
            ) VALUES (%s, 'BL', NOW(), %s, %s, 0.00, %s, 'Completed', %s, %s, %s)
            """,
            (
                tref,
                supplier_id,
                total_cost,
                total_cost,
                var_note,
                int(received_by) if received_by else None,
                int(received_by) if received_by else None,
            ),
        )
        br_id = int(cur.lastrowid)

        # 2. Add batch to Taher's Inventory_Batches
        internal_bc = f"PKP-{br_id}-{pid}"[:50]
        cur.execute(
            """
            INSERT INTO Inventory_Batches (
                Internal_Barcode, Lot_Number, Product_ID, Location_ID, Quantity_Initial, Quantity_Current,
                Unit_Price_Received, Tax_Rate_Percent, Selling_Price_HT,
                Selling_Price_HT_2, Selling_Price_HT_3, Selling_Price_HT_4,
                Selling_TVA_Percent, BR_ID, Status, Reception_Note,
                Supplier_ID, Batch_Type, Theoretical_Reserved_Qty, Ref_Code, BL_Number
            ) VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s,
                %s, %s, 'Available', %s,
                %s, 'Standard_Bulk', 0, %s, %s
            )
            """,
            (
                internal_bc,
                tref,
                pid,
                int(location_id),
                qty,
                qty,
                unit_cost,
                tva_rate,
                latest.get("Selling_Price_HT") or Decimal("0.00"),
                latest.get("Selling_Price_HT_2"),
                latest.get("Selling_Price_HT_3"),
                latest.get("Selling_Price_HT_4"),
                sell_tva,
                br_id,
                var_note,
                supplier_id,
                latest.get("Ref_Code"),
                tref,
            ),
        )
        batch_id = int(cur.lastrowid)

        # 3. Mark transfer as SETTLED
        cur.execute(
            """
            UPDATE branch_transfers
            SET Status = 'SETTLED',
                Unit_Cost_Ref = %s,
                Total_Cost_Ref = %s,
                Picked_Up_At = COALESCE(Picked_Up_At, NOW()),
                Settled_At = NOW(),
                Settled_By = %s
            WHERE Transfer_ID = %s
            """,
            (unit_cost, total_cost, int(received_by) if received_by else None, int(transfer_id)),
        )
        conn.commit()
        return {
            "transfer_id": int(transfer_id),
            "transfer_ref": tref,
            "br_id": br_id,
            "batch_id": batch_id,
            "supplier_id": supplier_id,
            "supplier_name": supplier_name,
            "product_name": row.get("Product_Name") or f"#{pid}",
            "quantity": qty,
        }


def cancel_stock_pickup_task(transfer_id: int, db: Optional[Database] = None) -> bool:
    """Cancel a pending stock pickup task."""
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE branch_transfers
            SET Status = 'CANCELLED'
            WHERE Transfer_ID = %s AND Direction = 'IN' AND Order_ID IS NULL
              AND Status IN ('PENDING', 'PICKED_UP')
            """,
            (int(transfer_id),),
        )
        ok = cur.rowcount > 0
        conn.commit()
        return ok
