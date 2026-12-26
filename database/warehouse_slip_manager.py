# database/warehouse_slip_manager.py
"""
Lightweight, informal paper pickup slip manager (وصل جلب سلعة شكلي من المخزن).
IMPORTANT:
  - Creating, printing, or marking a slip as ARRIVED NEVER mutates Inventory_Batches,
    Reception_Log, or sales balances.
  - When goods actually arrive, the stock manager enters them normally via
    'إضافة سريعة للمخزون' / Reception under 'ETS Kenioua' or 'Magasin Jijel'.
"""

from __future__ import annotations

import json
import random
from datetime import datetime
from typing import Any, Dict, List, Optional

from .base import Database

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


def ensure_warehouse_slip_schema(db: Optional[Database] = None) -> None:
    """Create `warehouse_pickup_slips` table and ensure ETS Kenioua supplier exists."""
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
                Status ENUM('PENDING', 'ARRIVED', 'CANCELLED') NOT NULL DEFAULT 'PENDING',
                Created_By INT UNSIGNED NULL,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_wps_status (Status),
                INDEX idx_wps_date (Created_At)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
        # Ensure main supplier ETS Kenioua exists in Suppliers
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


def list_product_names(db: Optional[Database] = None) -> List[str]:
    """Return active product names for quick autocomplete (free text still allowed)."""
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT Product_Name FROM Products_Master WHERE Deleted_At IS NULL ORDER BY Product_Name ASC"
        )
        return [str(r["Product_Name"]) for r in (cur.fetchall() or []) if r.get("Product_Name")]


def create_slip(
    source_code: str,
    driver_id: Optional[int],
    driver_name: str,
    items: List[Dict[str, Any]],
    notes: str = "",
    created_by: Optional[int] = None,
    db: Optional[Database] = None,
) -> Dict[str, Any]:
    ensure_warehouse_slip_schema(db)
    src = str(source_code or "ETS_KENIOUA").strip().upper()
    if src not in SOURCES:
        src = "ETS_KENIOUA"
    clean_items = [
        {"name": str(it.get("name") or "").strip(), "qty": max(1, int(it.get("qty") or 1))}
        for it in (items or [])
        if str(it.get("name") or "").strip()
    ]
    if not clean_items:
        raise ValueError("أضف على الأقل منتجاً واحداً قبل الحفظ أو الطباعة.")

    slip_ref = f"DEM-{datetime.now().strftime('%y%m%d')}-{random.randint(100, 999)}"
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO warehouse_pickup_slips (
                Slip_Ref, Source_Code, Driver_ID, Driver_Name, Items_JSON, Notes, Status, Created_By
            ) VALUES (%s, %s, %s, %s, %s, %s, 'PENDING', %s)
            """,
            (
                slip_ref,
                src,
                int(driver_id) if driver_id else None,
                (driver_name or "").strip() or None,
                json.dumps(clean_items, ensure_ascii=False),
                (notes or "").strip() or None,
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
        "Status": "PENDING",
        "Created_At": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def list_slips(limit: int = 50, db: Optional[Database] = None) -> List[Dict[str, Any]]:
    ensure_warehouse_slip_schema(db)
    db_obj = db or Database()
    with db_obj.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT Slip_ID, Slip_Ref, Source_Code, Driver_ID, Driver_Name,
                   Items_JSON, Notes, Status, Created_At
            FROM warehouse_pickup_slips
            ORDER BY Slip_ID DESC
            LIMIT %s
            """,
            (int(limit),),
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
