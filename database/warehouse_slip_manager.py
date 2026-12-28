# database/warehouse_slip_manager.py
"""
Warehouse Pickup Slip Manager (وصل جلب سلعة من المخزن — ETS Kenioua / Magasin Jijel).

Workflow:
  1. From Caisse or Route Planner, create a slip choosing real catalog products
     (Products_Master) and an APPROVED driver (🛡️ Is_Warehouse_Approved = 1).
     Optional: mark 🚨 Urgent with default 400 DA driver fee.
  2. Slip stays PENDING (does NOT touch stock yet!).
  3. Inside Sortie/Entrée Magasin ('📥 دخول للمخزن'), when the approved driver returns
     with the paper BL bon from the warehouse:
       - Check which items actually arrived (e.g. 3 out of 4) and adjust quantities.
       - Enter the warehouse paper bon number (N° BL).
       - Click confirm -> atomically logs 1 Reception_Log + Inventory_Batches rows
         under 'ETS Kenioua' or 'Magasin Jijel' and marks the slip ARRIVED.
"""

from __future__ import annotations

import json
import random
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from .base import Database

DEFAULT_URGENT_FEE_DA = 400

SOURCES: Dict[str, Dict[str, str]] = {
    "ETS_KENIOUA": {
        "label": "🏭 المخزن الرئيسي — ETS Kenioua",
        "short": "ETS Kenioua",
        "address": "أمام مستشفى مجذوب السعيد — الطاهير",
    },
    "JIJEL_CASINO": {
        "label": "📍 محل جيجل كنيوة — Magasin Jijel",
        "short": "Magasin Jijel",
        "address": "مدخل الكازينو — جيجل",
    },
}


_SCHEMA_READY = False


def ensure_warehouse_slip_schema(db: Optional[Database] = None) -> None:
    """Create/migrate `warehouse_pickup_slips` and ensure ETS Kenioua supplier exists (cached once)."""
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS warehouse_pickup_slips (
                Slip_ID INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                Slip_Ref VARCHAR(40) NOT NULL,
                Source_Code VARCHAR(30) NOT NULL DEFAULT 'ETS_KENIOUA',
                Driver_ID INT UNSIGNED NULL,
                Driver_Name VARCHAR(150) NULL,
                Items_JSON TEXT NOT NULL,
                Notes VARCHAR(255) NULL,
                Is_Urgent TINYINT(1) NOT NULL DEFAULT 0,
                Driver_Fee_DA INT NOT NULL DEFAULT 0,
                Warehouse_BL_Ref VARCHAR(100) NULL,
                Status ENUM('PENDING', 'ARRIVED', 'CANCELLED') NOT NULL DEFAULT 'PENDING',
                Created_By INT UNSIGNED NULL,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_wps_status (Status),
                INDEX idx_wps_date (Created_At)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
        cur.execute("SHOW COLUMNS FROM warehouse_pickup_slips")
        cols = {str(r["Field"]).lower() for r in (cur.fetchall() or [])}
        if "is_urgent" not in cols:
            cur.execute("ALTER TABLE warehouse_pickup_slips ADD COLUMN Is_Urgent TINYINT(1) NOT NULL DEFAULT 0")
        if "driver_fee_da" not in cols:
            cur.execute("ALTER TABLE warehouse_pickup_slips ADD COLUMN Driver_Fee_DA INT NOT NULL DEFAULT 0")
        if "warehouse_bl_ref" not in cols:
            cur.execute("ALTER TABLE warehouse_pickup_slips ADD COLUMN Warehouse_BL_Ref VARCHAR(100) NULL")
        if "driver_stage" not in cols:
            cur.execute("ALTER TABLE warehouse_pickup_slips ADD COLUMN Driver_Stage VARCHAR(24) NOT NULL DEFAULT 'WAITING'")
        if "driver_accepted_at" not in cols:
            cur.execute("ALTER TABLE warehouse_pickup_slips ADD COLUMN Driver_Accepted_At DATETIME NULL")
        if "driver_onway_at" not in cols:
            cur.execute("ALTER TABLE warehouse_pickup_slips ADD COLUMN Driver_OnWay_At DATETIME NULL")
        if "pickup_otp" not in cols:
            cur.execute("ALTER TABLE warehouse_pickup_slips ADD COLUMN Pickup_OTP VARCHAR(8) NULL")

        cur.execute(
            "SELECT Supplier_ID FROM Suppliers WHERE LOWER(TRIM(Supplier_Name)) = 'ets kenioua' AND Deleted_At IS NULL LIMIT 1"
        )
        if not cur.fetchone():
            cur.execute(
                "INSERT INTO Suppliers (Supplier_Name, Address_Line1) VALUES (%s, %s)",
                ("ETS Kenioua", SOURCES["ETS_KENIOUA"]["address"]),
            )
        conn.commit()
        cur.close()
    _SCHEMA_READY = True


def _ensure_supplier_id(conn, source_code: str) -> tuple[int, str]:
    src = str(source_code or "ETS_KENIOUA").strip().upper()
    meta = SOURCES.get(src) or SOURCES["ETS_KENIOUA"]
    name = meta["short"]
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT Supplier_ID, Supplier_Name FROM Suppliers "
        "WHERE LOWER(TRIM(Supplier_Name)) = LOWER(%s) AND Deleted_At IS NULL LIMIT 1",
        (name,),
    )
    row = cur.fetchone()
    if row:
        return int(row["Supplier_ID"]), str(row["Supplier_Name"])
    cur.execute(
        "INSERT INTO Suppliers (Supplier_Name, Address_Line1) VALUES (%s, %s)",
        (name, meta["address"]),
    )
    return int(cur.lastrowid), name


def list_approved_drivers(db: Optional[Database] = None) -> List[Dict[str, Any]]:
    """Return active transporters marked as approved (Is_Warehouse_Approved = 1)."""
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT Transporter_ID, Full_Name, Phone,
                   COALESCE(Is_Warehouse_Approved, 0) AS Is_Warehouse_Approved
            FROM Transporters
            WHERE Deleted_At IS NULL AND Is_Active = 1
              AND COALESCE(Is_Warehouse_Approved, 0) = 1
            ORDER BY Full_Name ASC
            """
        )
        return cur.fetchall() or []


def list_catalog_products(db: Optional[Database] = None) -> List[Dict[str, Any]]:
    """Return active products from Products_Master for structured selection."""
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT Product_ID, Product_Name, Barcode, Manuf_Cat_No
            FROM Products_Master
            WHERE Deleted_At IS NULL
            ORDER BY Product_Name ASC
            """
        )
        return cur.fetchall() or []


def create_slip(
    source_code: str,
    driver_id: Optional[int],
    driver_name: str,
    items: List[Dict[str, Any]],
    notes: str = "",
    is_urgent: bool = False,
    driver_fee_da: int = 0,
    created_by: Optional[int] = None,
    db: Optional[Database] = None,
) -> Dict[str, Any]:
    ensure_warehouse_slip_schema(db)
    src = str(source_code or "ETS_KENIOUA").strip().upper()
    if src not in SOURCES:
        src = "ETS_KENIOUA"
    clean_items = []
    for it in (items or []):
        nm = str(it.get("name") or "").strip()
        if not nm:
            continue
        pid = it.get("product_id")
        clean_items.append({
            "product_id": int(pid) if pid else None,
            "name": nm,
            "qty": max(1, int(it.get("qty") or 1)),
        })
    if not clean_items:
        raise ValueError("أضف على الأقل منتجاً واحداً قبل الحفظ أو الطباعة.")

    urg_flag = 1 if is_urgent else 0
    fee_val = int(driver_fee_da) if (is_urgent and int(driver_fee_da or 0) > 0) else (DEFAULT_URGENT_FEE_DA if is_urgent else 0)
    slip_ref = f"DEM-{datetime.now().strftime('%y%m%d')}-{random.randint(100, 999)}"
    pickup_otp = f"{random.randint(1000, 9999)}"
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO warehouse_pickup_slips (
                Slip_Ref, Source_Code, Driver_ID, Driver_Name, Items_JSON,
                Notes, Is_Urgent, Driver_Fee_DA, Pickup_OTP, Status, Created_By
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'PENDING', %s)
            """,
            (
                slip_ref,
                src,
                int(driver_id) if driver_id else None,
                (driver_name or "").strip() or None,
                json.dumps(clean_items, ensure_ascii=False),
                (notes or "").strip() or None,
                urg_flag,
                fee_val,
                pickup_otp,
                int(created_by) if created_by else None,
            ),
        )
        sid = int(cur.lastrowid)
        conn.commit()
        cur.close()
    return {
        "Slip_ID": sid,
        "Slip_Ref": slip_ref,
        "Source_Code": src,
        "Driver_ID": driver_id,
        "Driver_Name": (driver_name or "").strip(),
        "items": clean_items,
        "Notes": (notes or "").strip(),
        "Is_Urgent": urg_flag,
        "Driver_Fee_DA": fee_val,
        "Pickup_OTP": pickup_otp,
        "Warehouse_BL_Ref": None,
        "Status": "PENDING",
        "Created_At": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def list_slips(
    limit: int = 50,
    only_pending: bool = False,
    status_filter: Optional[str] = None,
    target_date: Optional[str] = None,
    db: Optional[Database] = None,
) -> List[Dict[str, Any]]:
    ensure_warehouse_slip_schema(db)
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        clauses: List[str] = []
        params: List[Any] = []
        if only_pending:
            clauses.append("Status = 'PENDING'")
        elif status_filter and status_filter.upper() != "ALL":
            sf_up = status_filter.upper()
            if sf_up in ("CONFIRMED", "RECEIVED", "ENTERED", "ARRIVED"):
                sf_up = "ARRIVED"
            clauses.append("Status = %s")
            params.append(sf_up)
        if target_date:
            d_str = str(target_date).strip()[:10]
            if d_str:
                if (status_filter or "").upper() in ("ARRIVED", "CONFIRMED", "RECEIVED", "ENTERED"):
                    clauses.append("DATE(COALESCE(Updated_At, Created_At)) = %s")
                else:
                    clauses.append("DATE(Created_At) = %s")
                params.append(d_str)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order = (
            "ORDER BY Is_Urgent DESC, Slip_ID DESC"
            if only_pending
            else "ORDER BY (Status = 'PENDING') DESC, COALESCE(Updated_At, Created_At) DESC, Slip_ID DESC"
        )
        params.append(int(limit))
        cur.execute(
            f"""
            SELECT Slip_ID, Slip_Ref, Source_Code, Driver_ID, Driver_Name,
                   Items_JSON, Notes,
                   COALESCE(Is_Urgent, 0) AS Is_Urgent,
                   COALESCE(Driver_Fee_DA, 0) AS Driver_Fee_DA,
                   COALESCE(Driver_Stage, 'WAITING') AS Driver_Stage,
                   Driver_Accepted_At, Driver_OnWay_At, Pickup_OTP,
                   Warehouse_BL_Ref, Status, Created_At, Updated_At
            FROM warehouse_pickup_slips
            {where}
            {order}
            LIMIT %s
            """,
            tuple(params),
        )
        rows = cur.fetchall() or []
        cur.close()
    for r in rows:
        try:
            r["items"] = json.loads(r.get("Items_JSON") or "[]")
        except Exception:
            r["items"] = []
        meta = SOURCES.get(str(r.get("Source_Code") or "ETS_KENIOUA").upper()) or SOURCES["ETS_KENIOUA"]
        r["Source_Short"] = meta["short"]
        r["Source_Address"] = meta["address"]
    return rows


def count_pending_slips(db: Optional[Database] = None) -> int:
    try:
        ensure_warehouse_slip_schema(db)
        db_obj = db or Database()
        with db_obj.get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM warehouse_pickup_slips WHERE Status = 'PENDING'")
            row = cur.fetchone()
            cur.close()
            return int(row[0] or 0) if row else 0
    except Exception:
        return 0


def update_slip_status(slip_id: int, status: str, db: Optional[Database] = None) -> bool:
    st = str(status or "").strip().upper()
    if st not in ("PENDING", "ARRIVED", "CANCELLED"):
        return False
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE warehouse_pickup_slips SET Status = %s WHERE Slip_ID = %s",
            (st, int(slip_id)),
        )
        ok = cur.rowcount > 0
        conn.commit()
        cur.close()
        return ok


def _norm_phone(raw: str) -> str:
    d = "".join(ch for ch in str(raw or "") if ch.isdigit())
    if d.startswith("213") and len(d) >= 12:
        d = "0" + d[3:]
    return d


def _get_approved_transporter_by_phone(conn, driver_phone: str) -> Optional[Dict[str, Any]]:
    norm = _norm_phone(driver_phone)
    if not norm:
        return None
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """
        SELECT Transporter_ID, Full_Name, Phone
        FROM Transporters
        WHERE Deleted_At IS NULL AND Is_Active = 1
          AND COALESCE(Is_Warehouse_Approved, 0) = 1
        """
    )
    for row in cur.fetchall() or []:
        if _norm_phone(row.get("Phone") or "") == norm:
            return row
    return None


def list_slips_for_approved_driver(driver_phone: str, db: Optional[Database] = None) -> List[Dict[str, Any]]:
    """Return PENDING warehouse slips strictly for approved drivers (🛡️). Returns [] for normal drivers."""
    ensure_warehouse_slip_schema(db)
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        tr = _get_approved_transporter_by_phone(conn, driver_phone)
        if not tr:
            return []
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT Slip_ID, Slip_Ref, Source_Code, Driver_ID, Driver_Name,
                   Items_JSON, Notes,
                   COALESCE(Is_Urgent, 0) AS Is_Urgent,
                   COALESCE(Driver_Fee_DA, 0) AS Driver_Fee_DA,
                   COALESCE(Driver_Stage, 'WAITING') AS Driver_Stage,
                   Driver_Accepted_At, Driver_OnWay_At, Pickup_OTP, Created_At
            FROM warehouse_pickup_slips
            WHERE Status = 'PENDING'
            ORDER BY Is_Urgent DESC, Slip_ID DESC
            LIMIT 20
            """
        )
        rows = cur.fetchall() or []
        cur.close()
    out = []
    my_id = int(tr["Transporter_ID"])
    for r in rows:
        try:
            items = json.loads(r.get("Items_JSON") or "[]")
        except Exception:
            items = []
        meta = SOURCES.get(str(r.get("Source_Code") or "ETS_KENIOUA").upper()) or SOURCES["ETS_KENIOUA"]
        stage = str(r.get("Driver_Stage") or "WAITING").upper()
        assigned_id = int(r["Driver_ID"]) if r.get("Driver_ID") else None
        is_mine = (assigned_id == my_id)
        # Hide slips already accepted by a different approved driver
        if stage in ("ACCEPTED", "ON_THE_WAY") and assigned_id and not is_mine:
            continue
        out.append({
            "slip_id": int(r["Slip_ID"]),
            "slip_ref": str(r.get("Slip_Ref") or ""),
            "source_name": meta["short"],
            "source_address": meta["address"],
            "driver_name": str(r.get("Driver_Name") or ""),
            "driver_stage": stage,
            "is_mine": is_mine,
            "is_urgent": bool(int(r.get("Is_Urgent") or 0)),
            "driver_fee_da": int(r.get("Driver_Fee_DA") or 0),
            "pickup_otp": str(r.get("Pickup_OTP") or ""),
            "items": [{"name": str(it.get("name") or ""), "qty": int(it.get("qty") or 1)} for it in items],
            "notes": str(r.get("Notes") or ""),
        })
    return out


def driver_accept_slip(
    slip_id: int,
    driver_name: str,
    driver_phone: str,
    db: Optional[Database] = None,
) -> Dict[str, Any]:
    ensure_warehouse_slip_schema(db)
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        tr = _get_approved_transporter_by_phone(conn, driver_phone)
        if not tr:
            try:
                from database.money_audit_manager import log_money_event
                log_money_event(
                    "SECURITY_ALERT",
                    "محاولة سائق غير معتمد قبول مهمة مخزن",
                    severity="ALERT",
                    ref_doc=f"SLIP#{slip_id}",
                    client_or_entity=f"{driver_name} ({driver_phone})",
                    db=db_obj,
                )
            except Exception:
                pass
            return {"success": False, "status_code": 403, "message": "غير مصرح — مهام المخزن للسائقين المعتمدين (🛡️) فقط."}
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT Slip_ID, Status, Driver_ID, COALESCE(Driver_Stage, 'WAITING') AS Driver_Stage "
            "FROM warehouse_pickup_slips WHERE Slip_ID = %s FOR UPDATE",
            (int(slip_id),),
        )
        row = cur.fetchone()
        if not row or str(row.get("Status") or "").upper() != "PENDING":
            return {"success": False, "status_code": 404, "message": "هذه المهمة لم تعد متاحة."}
        stage = str(row.get("Driver_Stage") or "WAITING").upper()
        if stage in ("ACCEPTED", "ON_THE_WAY") and row.get("Driver_ID") and int(row["Driver_ID"]) != int(tr["Transporter_ID"]):
            return {"success": False, "status_code": 409, "message": "تم قبول هذه المهمة من طرف سائق معتمد آخر."}
        cur.execute(
            """
            UPDATE warehouse_pickup_slips
            SET Driver_ID = %s,
                Driver_Name = %s,
                Driver_Stage = 'ACCEPTED',
                Driver_Accepted_At = NOW()
            WHERE Slip_ID = %s
            """,
            (int(tr["Transporter_ID"]), str(tr["Full_Name"] or driver_name), int(slip_id)),
        )
        conn.commit()
        cur.close()
    return {"success": True, "status_code": 200, "driver_stage": "ACCEPTED"}


def driver_mark_slip_on_way(
    slip_id: int,
    driver_phone: str,
    db: Optional[Database] = None,
) -> Dict[str, Any]:
    ensure_warehouse_slip_schema(db)
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        tr = _get_approved_transporter_by_phone(conn, driver_phone)
        if not tr:
            return {"success": False, "status_code": 403, "message": "غير مصرح."}
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            UPDATE warehouse_pickup_slips
            SET Driver_ID = %s,
                Driver_Name = %s,
                Driver_Stage = 'ON_THE_WAY',
                Driver_OnWay_At = NOW()
            WHERE Slip_ID = %s AND Status = 'PENDING'
            """,
            (int(tr["Transporter_ID"]), str(tr["Full_Name"]), int(slip_id)),
        )
        ok = cur.rowcount > 0
        conn.commit()
        cur.close()
    if not ok:
        return {"success": False, "status_code": 404, "message": "المهمة غير موجودة أو مكتملة."}
    return {"success": True, "status_code": 200, "driver_stage": "ON_THE_WAY"}


def confirm_slip_entry_to_stock(
    slip_id: int,
    received_items: List[Dict[str, Any]],
    bl_ref: str = "",
    received_by: Optional[int] = None,
    location_id: int = 1,
    db: Optional[Database] = None,
) -> Dict[str, Any]:
    """
    Atomically confirm arrival of selected items/quantities into Taher's Stock:
      - Logs 1 Reception_Log row with Supplier_BL_Ref = bl_ref (or slip_ref).
      - Inserts Inventory_Batches rows ONLY for checked items with product_id and qty > 0.
      - Marks the slip as ARRIVED with Warehouse_BL_Ref and received summary.
    """
    valid_items = [
        it for it in (received_items or [])
        if it.get("product_id") and int(it.get("qty_received") or 0) > 0
    ]
    if not valid_items:
        raise ValueError("يرجى اختيار منتج واحد على الأقل مرتبط بالكتالوج وبكمية أكبر من 0.")

    clean_bl = (bl_ref or "").strip()
    if not clean_bl:
        raise ValueError("رقم بون المخزن (N° BL) إجباري لتأكيد دخول السلعة للستوك.")

    ensure_warehouse_slip_schema(db)
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT * FROM warehouse_pickup_slips WHERE Slip_ID = %s FOR UPDATE",
            (int(slip_id),),
        )
        slip = cur.fetchone()
        if not slip:
            raise ValueError("الوصل غير موجود.")
        if str(slip.get("Status") or "").upper() != "PENDING":
            raise ValueError(f"لا يمكن تأكيد هذا الوصل لأن حالته: {slip.get('Status')}")

        src_code = str(slip.get("Source_Code") or "ETS_KENIOUA").upper()
        supplier_id, supplier_name = _ensure_supplier_id(conn, src_code)
        sref = str(slip.get("Slip_Ref") or f"SLIP-{slip_id}")

        # Duplicate N° BL guard (prevents double-entering the same warehouse bon)
        cur.execute(
            """
            SELECT BR_ID FROM Reception_Log
            WHERE LOWER(TRIM(Supplier_BL_Ref)) = LOWER(%s)
              AND Supplier_ID = %s
              AND COALESCE(Variance_Notes, '') NOT LIKE '%[ANNULÉ]%'
            LIMIT 1
            """,
            (clean_bl, supplier_id),
        )
        dup = cur.fetchone()
        if dup:
            try:
                from database.money_audit_manager import log_money_event
                log_money_event(
                    "SECURITY_ALERT",
                    "محاولة إدخال رقم بون مخزن (N° BL) مكرر",
                    severity="ALERT",
                    ref_doc=clean_bl,
                    client_or_entity=supplier_name,
                    details=f"موجود مسبقاً في BR #{dup['BR_ID']} — الوصل {sref}",
                    user_id=received_by,
                    db=db_obj,
                )
            except Exception:
                pass
            raise ValueError(
                f"⛔ رقم البون «{clean_bl}» مسجّل مسبقاً تحت {supplier_name} (BR #{dup['BR_ID']}).\n"
                "لا يمكن إدخال نفس البضاعة مرتين."
            )

        try:
            orig_items = json.loads(slip.get("Items_JSON") or "[]")
        except Exception:
            orig_items = []
        urg_note = f" | مستعجل ({int(slip.get('Driver_Fee_DA') or 0)} DA)" if int(slip.get("Is_Urgent") or 0) else ""
        var_note = f"[ENTRÉE:{sref}] دخل {len(valid_items)}/{max(len(orig_items), len(valid_items))} — BL: {clean_bl}{urg_note}"

        cur.execute(
            """
            INSERT INTO Reception_Log (
                Supplier_BL_Ref, Document_Type, Reception_Date, Supplier_ID,
                Invoice_Total_HT, Invoice_Total_TVA, Invoice_Total_TTC,
                Status, Variance_Notes, Receiver_User_ID, Received_By
            ) VALUES (%s, 'BL', NOW(), %s, 0.00, 0.00, 0.00, 'Completed', %s, %s, %s)
            """,
            (
                clean_bl,
                supplier_id,
                var_note,
                int(received_by) if received_by else None,
                int(received_by) if received_by else None,
            ),
        )
        br_id = int(cur.lastrowid)

        grand_total = Decimal("0.00")
        added_batches = []
        for it in valid_items:
            pid = int(it["product_id"])
            qty = int(it["qty_received"])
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
            unit_cost = Decimal(str(latest.get("Unit_Price_Received") or 0))
            grand_total += (unit_cost * qty).quantize(Decimal("0.01"))

            internal_bc = f"ENT-{br_id}-{pid}"[:50]
            cur.execute(
                """
                INSERT INTO Inventory_Batches (
                    Internal_Barcode, Lot_Number, Product_ID, Location_ID,
                    Quantity_Initial, Quantity_Current,
                    Unit_Price_Received, Tax_Rate_Percent, Selling_Price_HT,
                    Selling_Price_HT_2, Selling_Price_HT_3, Selling_Price_HT_4,
                    Selling_TVA_Percent, BR_ID, Status, Reception_Note,
                    Supplier_ID, Batch_Type, Theoretical_Reserved_Qty, Ref_Code, BL_Number
                ) VALUES (
                    %s, %s, %s, %s,
                    %s, %s,
                    %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, 'Available', %s,
                    %s, 'Standard_Bulk', 0, %s, %s
                )
                """,
                (
                    internal_bc,
                    clean_bl,
                    pid,
                    int(location_id),
                    qty,
                    qty,
                    unit_cost,
                    Decimal(str(latest.get("Tax_Rate_Percent") or 0)),
                    latest.get("Selling_Price_HT") or Decimal("0.00"),
                    latest.get("Selling_Price_HT_2"),
                    latest.get("Selling_Price_HT_3"),
                    latest.get("Selling_Price_HT_4"),
                    Decimal(str(latest.get("Selling_TVA_Percent") or 0)),
                    br_id,
                    var_note,
                    supplier_id,
                    latest.get("Ref_Code"),
                    clean_bl,
                ),
            )
            added_batches.append({
                "batch_id": int(cur.lastrowid),
                "product_id": pid,
                "name": str(it.get("name") or f"#{pid}"),
                "qty": qty,
            })

        cur.execute(
            "UPDATE Reception_Log SET Invoice_Total_HT = %s, Invoice_Total_TTC = %s WHERE BR_ID = %s",
            (grand_total, grand_total, br_id),
        )
        old_notes = str(slip.get("Notes") or "").strip()
        new_notes = (f"{old_notes} | " if old_notes else "") + f"تم استلام {len(valid_items)}/{max(len(orig_items), len(valid_items))} — BL: {clean_bl}"
        cur.execute(
            """
            UPDATE warehouse_pickup_slips
            SET Status = 'ARRIVED',
                Driver_Stage = 'DELIVERED',
                Warehouse_BL_Ref = %s,
                Notes = %s
            WHERE Slip_ID = %s
            """,
            (clean_bl, new_notes[:255], int(slip_id)),
        )
        conn.commit()
        cur.close()
        try:
            from database.money_audit_manager import log_money_event
            log_money_event(
                "STOCK_ENTRY",
                f"دخول مخزن ({len(added_batches)} أصناف)",
                severity="INFO",
                ref_doc=clean_bl,
                client_or_entity=supplier_name,
                amount_after=float(grand_total),
                details=var_note,
                user_id=received_by,
                db=db_obj,
            )
        except Exception:
            pass
        return {
            "slip_id": int(slip_id),
            "slip_ref": sref,
            "br_id": br_id,
            "bl_ref": clean_bl,
            "supplier_name": supplier_name,
            "added_count": len(added_batches),
            "batches": added_batches,
            "total_cost": float(grand_total),
        }
