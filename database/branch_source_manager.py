# -*- coding: utf-8 -*-
"""
database/branch_source_manager.py
=================================
Unified source-of-fulfillment & zero-cash internal branch transfer manager
for the 3 official locations of the business:

  - TAHER        : محل الطاهير — المدخل الغربي لمدينة الطاهير (فوق محطة المسافرين)
  - ETS_KENIOUA  : مخزن بوشرقة (ETS Kenioua) — أمام مستشفى مجذوب السعيد (الطاهير)
  - JIJEL_CASINO : محل جيجل كنيوة — مدخل الكازينو (جيجل)

All transfers between these 3 points have **zero cash impact (Δ Caisse = 0 DA)**
and are settled periodically against the main warehouse (**ETS Kenioua**).
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from database.base.database import Database


SOURCE_TAHER = "TAHER"
SOURCE_ETS_KENIOUA = "ETS_KENIOUA"
SOURCE_JIJEL_CASINO = "JIJEL_CASINO"

VALID_SOURCES: Tuple[str, ...] = (SOURCE_TAHER, SOURCE_ETS_KENIOUA, SOURCE_JIJEL_CASINO)

SOURCE_META: Dict[str, Dict[str, str]] = {
    SOURCE_TAHER: {
        "code": SOURCE_TAHER,
        "short": "🏪 محل الطاهير",
        "label": "محل الطاهير — المدخل الغربي (فوق محطة المسافرين)",
        "prefix": "TR-TAH",
        "color": "#0F766E",
        "bg": "#CCFBF1",
    },
    SOURCE_ETS_KENIOUA: {
        "code": SOURCE_ETS_KENIOUA,
        "short": "🏭 مخزن بوشرقة",
        "label": "مخزن بوشرقة (أمام مستشفى مجذوب السعيد — الطاهير)",
        "prefix": "TR-KEN",
        "color": "#1D4ED8",
        "bg": "#DBEAFE",
    },
    SOURCE_JIJEL_CASINO: {
        "code": SOURCE_JIJEL_CASINO,
        "short": "📍 محل جيجل كنيوة",
        "label": "محل جيجل كنيوة (مدخل الكازينو)",
        "prefix": "TR-JJL",
        "color": "#B45309",
        "bg": "#FEF3C7",
    },
}

# Exact geography-based pickup surcharge rules approved by the owner:
# [محل جيجل — كازينو] <- غرباً <- [محل الطاهير — فوق محطة المسافرين] -> شرقاً -> [ديبو ETS Kenioua — أمام مستشفى مجذوب السعيد]
WEST_CORRIDORS = {"WEST_JIJEL", "SW_KAOUS"}
EAST_CORRIDORS = {"EAST_CHEKFA", "SE_ELMILIA"}


def normalize_source(value: Any) -> str:
    """Normalize any label/code into one of VALID_SOURCES."""
    s = str(value or SOURCE_TAHER).strip().upper()
    if s in VALID_SOURCES:
        return s
    if "KENIOUA" in s or "كنيو" in s:
        if "جيجل" in s or "JIJEL" in s or "CASINO" in s or "كازينو" in s:
            return SOURCE_JIJEL_CASINO
        return SOURCE_ETS_KENIOUA
    if "بوشرقة" in s or "بوشركة" in s or "BOUCHERKA" in s or "BOUCHERGA" in s or "BOUCHAR" in s or "DEPOT" in s or "ديبو" in s or "رئيسي" in s:
        return SOURCE_ETS_KENIOUA
    if "JIJEL" in s or "CASINO" in s or "جيجل" in s or "كازينو" in s:
        return SOURCE_JIJEL_CASINO
    return SOURCE_TAHER


def source_short_label(source: Any) -> str:
    return SOURCE_META[normalize_source(source)]["short"]


def source_full_label(source: Any) -> str:
    return SOURCE_META[normalize_source(source)]["label"]


def compute_pickup_surcharges(
    corridor_key: str,
    pickup_sources: Iterable[str],
    base_driver_cost: int,
) -> Tuple[int, List[str]]:
    """
    Compute extra driver surcharge (in DA) for external pickup stops on a trip.

    Rules:
    - ETS_KENIOUA (front of M'zdouej Said hospital, east side of Taher):
        * Going east (EAST_CHEKFA / SE_ELMILIA) -> 0 DA (directly on the way)
        * Going west / south / local            -> +200 DA (short backtrack)
    - JIJEL_CASINO (entrance of Jijel city, west):
        * Going west (WEST_JIJEL / SW_KAOUS)    -> 0 DA (directly on the way)
        * LOCAL_TAHER only                      -> min 1 000 DA total (enters Jijel)
        * Going east / south                    -> +500 DA (crosses Taher axis)
    """
    sources: Set[str] = {
        normalize_source(s) for s in pickup_sources if normalize_source(s) != SOURCE_TAHER
    }
    if not sources:
        return 0, []

    extra = 0
    notes: List[str] = []

    if SOURCE_ETS_KENIOUA in sources:
        if corridor_key in EAST_CORRIDORS:
            notes.append("مخزن بوشرقة: 0 DA (في الطريق شرقاً)")
        else:
            extra += 200
            notes.append("مخزن بوشرقة: +200 DA (أمام مستشفى مجذوب السعيد)")

    if SOURCE_JIJEL_CASINO in sources:
        if corridor_key in WEST_CORRIDORS:
            notes.append("محل جيجل كنيوة: 0 DA (في الطريق غرباً)")
        elif corridor_key == "LOCAL_TAHER":
            needed = max(0, 1000 - int(base_driver_cost + extra))
            if needed > 0:
                extra += needed
                notes.append(f"محل جيجل كنيوة: +{needed} DA (وصول إلى 1 000 DA)")
            else:
                notes.append("محل جيجل كنيوة: 0 DA (ضمن حد 1 000 DA)")
        else:
            extra += 500
            notes.append("محل جيجل كنيوة: +500 DA (عبور محور جيجل)")

    return extra, notes


class BranchSourceManager:
    """Persistence layer for fulfillment sources and ETS Kenioua settlement ledger."""

    _schema_checked: bool = False

    def __init__(self, db: Optional[Database] = None):
        self.db = db or Database()
        self.ensure_schema()

    def ensure_schema(self) -> None:
        if type(self)._schema_checked:
            return
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SHOW COLUMNS FROM Sales_Order_Lines_Theoretical LIKE 'Fulfillment_Source'"
                )
                if not cur.fetchone():
                    cur.execute(
                        """
                        ALTER TABLE Sales_Order_Lines_Theoretical
                        ADD COLUMN Fulfillment_Source ENUM('TAHER','JIJEL_CASINO','ETS_KENIOUA')
                        NOT NULL DEFAULT 'TAHER'
                        """
                    )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS Branch_Transfers (
                        Transfer_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
                        Transfer_Ref VARCHAR(40) NOT NULL,
                        Partner_Branch ENUM('JIJEL_CASINO','ETS_KENIOUA') NOT NULL,
                        Direction ENUM('IN','OUT') NOT NULL DEFAULT 'IN',
                        Order_ID BIGINT UNSIGNED NULL,
                        Order_Line_ID BIGINT UNSIGNED NULL,
                        Product_ID INT UNSIGNED NOT NULL,
                        Quantity INT NOT NULL DEFAULT 1,
                        Unit_Cost_Ref DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                        Total_Cost_Ref DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                        Serial_Number VARCHAR(120) NULL,
                        Status ENUM('PENDING','PICKED_UP','SETTLED','CANCELLED') NOT NULL DEFAULT 'PENDING',
                        Notes TEXT NULL,
                        Created_By INT UNSIGNED NULL,
                        Settled_By INT UNSIGNED NULL,
                        Created_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        Picked_Up_At DATETIME NULL,
                        Settled_At DATETIME NULL,
                        PRIMARY KEY (Transfer_ID),
                        UNIQUE KEY uq_transfer_ref (Transfer_Ref),
                        KEY idx_bt_order (Order_ID),
                        KEY idx_bt_order_line (Order_Line_ID),
                        KEY idx_bt_status_branch (Status, Partner_Branch)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                    """
                )
                conn.commit()
                type(self)._schema_checked = True
        except Exception as exc:
            logging.error("BranchSourceManager.ensure_schema failed: %s", exc)

    def _generate_ref(self, cursor, partner_branch: str, direction: str) -> str:
        prefix = SOURCE_META[normalize_source(partner_branch)]["prefix"]
        dir_code = "IN" if direction == "IN" else "OUT"
        day = datetime.now().strftime("%y%m%d")
        base = f"{prefix}-{dir_code}-{day}"
        cursor.execute(
            "SELECT COUNT(*) AS cnt FROM Branch_Transfers WHERE Transfer_Ref LIKE %s",
            (f"{base}-%",),
        )
        row = cursor.fetchone()
        cnt = int((row["cnt"] if isinstance(row, dict) else row[0]) or 0)
        return f"{base}-{cnt + 1:03d}"

    def _lookup_unit_cost(self, cursor, product_id: int) -> Decimal:
        try:
            cursor.execute(
                """
                SELECT COALESCE(MAX(Purchase_Price_Unit), 0) AS cost
                FROM Inventory_Batches
                WHERE Product_ID = %s
                """,
                (int(product_id),),
            )
            row = cursor.fetchone()
            val = row["cost"] if isinstance(row, dict) else (row[0] if row else 0)
            if val and Decimal(str(val)) > 0:
                return Decimal(str(val)).quantize(Decimal("0.01"))
        except Exception:
            pass
        try:
            cursor.execute(
                "SELECT COALESCE(Purchase_Price, 0) AS cost FROM Products_Master WHERE Product_ID = %s",
                (int(product_id),),
            )
            row = cursor.fetchone()
            val = row["cost"] if isinstance(row, dict) else (row[0] if row else 0)
            return Decimal(str(val or 0)).quantize(Decimal("0.01"))
        except Exception:
            return Decimal("0.00")

    def set_order_line_source(
        self,
        line_id: int,
        source: str,
        user_id: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """Toggle an order line's Fulfillment_Source and sync Branch_Transfers (0 DA cash)."""
        src = normalize_source(source)
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(
                    """
                    SELECT Line_ID, Order_ID, Product_ID, Quantity_Ordered,
                           COALESCE(Quantity_Dispatched, 0) AS Quantity_Dispatched,
                           COALESCE(Fulfillment_Source, 'TAHER') AS Fulfillment_Source
                    FROM Sales_Order_Lines_Theoretical
                    WHERE Line_ID = %s
                    FOR UPDATE
                    """,
                    (int(line_id),),
                )
                line = cur.fetchone()
                if not line:
                    return False, "السطر غير موجود."
                if int(line["Quantity_Dispatched"] or 0) > 0:
                    return False, "لا يمكن تغيير المصدر بعد خروج القطعة فعلياً."

                old_src = normalize_source(line.get("Fulfillment_Source"))
                cur.execute(
                    "UPDATE Sales_Order_Lines_Theoretical SET Fulfillment_Source = %s WHERE Line_ID = %s",
                    (src, int(line_id)),
                )
                # If moving a line OUT of TAHER (e.g. defective unit found en panne),
                # automatically release its theoretical reservation in Taher batches.
                if old_src == SOURCE_TAHER and src != SOURCE_TAHER:
                    rem = max(0, int(line.get("Quantity_Ordered") or 0) - int(line.get("Quantity_Dispatched") or 0))
                    if rem > 0:
                        cur.execute(
                            """
                            SELECT Batch_ID, COALESCE(Theoretical_Reserved_Qty, 0) AS res_qty
                            FROM Inventory_Batches
                            WHERE Product_ID = %s AND COALESCE(Theoretical_Reserved_Qty, 0) > 0
                            ORDER BY Batch_ID DESC
                            FOR UPDATE
                            """,
                            (int(line["Product_ID"]),),
                        )
                        for b in cur.fetchall() or []:
                            rel = min(rem, int(b["res_qty"] or 0))
                            if rel <= 0:
                                continue
                            cur.execute(
                                """
                                UPDATE Inventory_Batches
                                SET Theoretical_Reserved_Qty = GREATEST(0, COALESCE(Theoretical_Reserved_Qty, 0) - %s)
                                WHERE Batch_ID = %s
                                """,
                                (rel, int(b["Batch_ID"])),
                            )
                            rem -= rel
                            if rem <= 0:
                                break
                conn.commit()
            self.sync_order_transfers(int(line["Order_ID"]), user_id=user_id)
            return True, f"تم تحديث المصدر إلى {source_short_label(src)}"
        except Exception as exc:
            logging.error("set_order_line_source error: %s", exc)
            return False, f"خطأ أثناء تحديث المصدر: {exc}"

    def sync_order_transfers(
        self,
        order_id: int,
        user_id: Optional[int] = None,
    ) -> int:
        """
        Idempotently keep Branch_Transfers in sync with Sales_Order_Lines_Theoretical
        for a given Order_ID. Non-TAHER lines create/keep PENDING 'IN' transfers
        (zero cash impact). Switching back to TAHER cancels any un-settled row.
        """
        created = 0
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(
                    """
                    SELECT l.Line_ID, l.Product_ID, l.Quantity_Ordered,
                           COALESCE(l.Fulfillment_Source, 'TAHER') AS Fulfillment_Source,
                           o.Order_Number
                    FROM Sales_Order_Lines_Theoretical l
                    JOIN Sales_Orders_Theoretical o ON o.Order_ID = l.Order_ID
                    WHERE l.Order_ID = %s
                    """,
                    (int(order_id),),
                )
                lines = cur.fetchall() or []
                active_line_ids: Set[int] = set()

                for ln in lines:
                    src = normalize_source(ln.get("Fulfillment_Source"))
                    lid = int(ln["Line_ID"])
                    if src == SOURCE_TAHER:
                        cur.execute(
                            """
                            UPDATE Branch_Transfers
                            SET Status = 'CANCELLED'
                            WHERE Order_Line_ID = %s AND Status IN ('PENDING', 'PICKED_UP')
                            """,
                            (lid,),
                        )
                        continue

                    active_line_ids.add(lid)
                    qty = int(ln["Quantity_Ordered"] or 1)
                    cost = self._lookup_unit_cost(cur, int(ln["Product_ID"]))
                    tot = (cost * qty).quantize(Decimal("0.01"))
                    note = f"ربط تلقائي بالبون {ln.get('Order_Number') or order_id} — تسليم من {source_short_label(src)}"

                    cur.execute(
                        """
                        SELECT Transfer_ID, Partner_Branch, Status
                        FROM Branch_Transfers
                        WHERE Order_Line_ID = %s AND Status != 'CANCELLED'
                        ORDER BY Transfer_ID DESC
                        LIMIT 1
                        """,
                        (lid,),
                    )
                    existing = cur.fetchone()
                    if existing:
                        if existing["Status"] in ("PENDING", "PICKED_UP"):
                            cur.execute(
                                """
                                UPDATE Branch_Transfers
                                SET Partner_Branch = %s, Quantity = %s,
                                    Unit_Cost_Ref = %s, Total_Cost_Ref = %s, Notes = %s
                                WHERE Transfer_ID = %s
                                """,
                                (src, qty, cost, tot, note, int(existing["Transfer_ID"])),
                            )
                    else:
                        ref = self._generate_ref(cur, src, "IN")
                        cur.execute(
                            """
                            INSERT INTO Branch_Transfers (
                                Transfer_Ref, Partner_Branch, Direction,
                                Order_ID, Order_Line_ID, Product_ID, Quantity,
                                Unit_Cost_Ref, Total_Cost_Ref, Status, Notes, Created_By
                            ) VALUES (%s, %s, 'IN', %s, %s, %s, %s, %s, %s, 'PENDING', %s, %s)
                            """,
                            (ref, src, int(order_id), lid, int(ln["Product_ID"]), qty, cost, tot, note, user_id),
                        )
                        created += 1

                # Cancel any orphan active transfers for removed lines on this order
                if active_line_ids:
                    placeholders = ",".join(["%s"] * len(active_line_ids))
                    cur.execute(
                        f"""
                        UPDATE Branch_Transfers
                        SET Status = 'CANCELLED'
                        WHERE Order_ID = %s AND Order_Line_ID IS NOT NULL
                          AND Order_Line_ID NOT IN ({placeholders})
                          AND Status IN ('PENDING', 'PICKED_UP')
                        """,
                        (int(order_id), *active_line_ids),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE Branch_Transfers
                        SET Status = 'CANCELLED'
                        WHERE Order_ID = %s AND Order_Line_ID IS NOT NULL
                          AND Status IN ('PENDING', 'PICKED_UP')
                        """,
                        (int(order_id),),
                    )
                conn.commit()
        except Exception as exc:
            logging.error("sync_order_transfers error for order %s: %s", order_id, exc)
        return created

    def get_order_external_sources(self, order_ids: Iterable[int]) -> Dict[int, List[str]]:
        """Return {order_id: sorted list of non-TAHER sources} for a batch of orders."""
        ids = [int(i) for i in order_ids if i]
        if not ids:
            return {}
        out: Dict[int, Set[str]] = {}
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                ph = ",".join(["%s"] * len(ids))
                cur.execute(
                    f"""
                    SELECT DISTINCT Order_ID, COALESCE(Fulfillment_Source, 'TAHER') AS src
                    FROM Sales_Order_Lines_Theoretical
                    WHERE Order_ID IN ({ph})
                      AND COALESCE(Fulfillment_Source, 'TAHER') != 'TAHER'
                    """,
                    tuple(ids),
                )
                for r in cur.fetchall() or []:
                    out.setdefault(int(r["Order_ID"]), set()).add(normalize_source(r["src"]))
        except Exception as exc:
            logging.error("get_order_external_sources error: %s", exc)
        return {k: sorted(v) for k, v in out.items()}

    def get_order_external_items(self, order_ids: Iterable[int]) -> Dict[int, List[Dict[str, Any]]]:
        """Return {order_id: [{product_name, qty, source, source_short}]} for external lines."""
        ids = [int(i) for i in order_ids if i]
        if not ids:
            return {}
        out: Dict[int, List[Dict[str, Any]]] = {}
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                ph = ",".join(["%s"] * len(ids))
                cur.execute(
                    f"""
                    SELECT l.Order_ID, l.Line_ID, l.Quantity_Ordered,
                           COALESCE(l.Fulfillment_Source, 'TAHER') AS Fulfillment_Source,
                           p.Product_Name
                    FROM Sales_Order_Lines_Theoretical l
                    LEFT JOIN Products_Master p ON p.Product_ID = l.Product_ID
                    WHERE l.Order_ID IN ({ph})
                      AND COALESCE(l.Fulfillment_Source, 'TAHER') != 'TAHER'
                    ORDER BY l.Order_ID, l.Line_ID
                    """,
                    tuple(ids),
                )
                for r in cur.fetchall() or []:
                    src = normalize_source(r["Fulfillment_Source"])
                    out.setdefault(int(r["Order_ID"]), []).append({
                        "line_id": int(r["Line_ID"]),
                        "product_name": str(r.get("Product_Name") or ""),
                        "qty": int(r.get("Quantity_Ordered") or 1),
                        "source": src,
                        "source_short": source_short_label(src),
                    })
        except Exception as exc:
            logging.error("get_order_external_items error: %s", exc)
        return out

    def create_manual_transfer(
        self,
        partner_branch: str,
        direction: str,
        product_id: int,
        quantity: int,
        unit_cost_ref: Optional[float] = None,
        serial_number: str = "",
        notes: str = "",
        user_id: Optional[int] = None,
    ) -> Tuple[bool, str, Optional[str]]:
        """Record a standalone IN/OUT transfer between Taher and Jijel Casino / ETS Kenioua."""
        src = normalize_source(partner_branch)
        if src == SOURCE_TAHER:
            return False, "يرجى اختيار محل جيجل أو ديبو ETS Kenioua.", None
        dir_norm = "OUT" if str(direction).upper() == "OUT" else "IN"
        qty = max(1, int(quantity or 1))
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cost = (
                    Decimal(str(unit_cost_ref)).quantize(Decimal("0.01"))
                    if unit_cost_ref is not None and float(unit_cost_ref) > 0
                    else self._lookup_unit_cost(cur, int(product_id))
                )
                tot = (cost * qty).quantize(Decimal("0.01"))
                ref = self._generate_ref(cur, src, dir_norm)
                cur.execute(
                    """
                    INSERT INTO Branch_Transfers (
                        Transfer_Ref, Partner_Branch, Direction, Product_ID,
                        Quantity, Unit_Cost_Ref, Total_Cost_Ref, Serial_Number,
                        Status, Notes, Created_By
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'PICKED_UP', %s, %s)
                    """,
                    (
                        ref, src, dir_norm, int(product_id), qty,
                        cost, tot, (serial_number or "").strip() or None,
                        (notes or "").strip(), user_id,
                    ),
                )
                conn.commit()
                return True, f"تم تسجيل التحويل {ref} (0 دج كاش)", ref
        except Exception as exc:
            logging.error("create_manual_transfer error: %s", exc)
            return False, f"خطأ أثناء حفظ التحويل: {exc}", None

    def list_transfers(
        self,
        include_settled: bool = False,
        partner_branch: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        where = ["t.Status != 'CANCELLED'"]
        params: List[Any] = []
        if not include_settled:
            where.append("t.Status != 'SETTLED'")
        if partner_branch and normalize_source(partner_branch) != SOURCE_TAHER:
            where.append("t.Partner_Branch = %s")
            params.append(normalize_source(partner_branch))
        sql = f"""
            SELECT t.*, p.Product_Name, COALESCE(p.Barcode, p.Manuf_Cat_No, '') AS Product_SKU, o.Order_Number
            FROM Branch_Transfers t
            LEFT JOIN Products_Master p ON p.Product_ID = t.Product_ID
            LEFT JOIN Sales_Orders_Theoretical o ON o.Order_ID = t.Order_ID
            WHERE {' AND '.join(where)}
            ORDER BY t.Created_At DESC, t.Transfer_ID DESC
        """
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(sql, tuple(params))
                return cur.fetchall() or []
        except Exception as exc:
            logging.error("list_transfers error: %s", exc)
            return []

    def get_open_settlement_summary(self, partner_branch: Optional[str] = None) -> Dict[str, Any]:
        rows = self.list_transfers(include_settled=False, partner_branch=partner_branch)
        in_qty = sum(int(r["Quantity"] or 0) for r in rows if r["Direction"] == "IN")
        out_qty = sum(int(r["Quantity"] or 0) for r in rows if r["Direction"] == "OUT")
        in_val = sum(float(r["Total_Cost_Ref"] or 0) for r in rows if r["Direction"] == "IN")
        out_val = sum(float(r["Total_Cost_Ref"] or 0) for r in rows if r["Direction"] == "OUT")
        return {
            "count": len(rows),
            "in_qty": in_qty,
            "out_qty": out_qty,
            "in_value": round(in_val, 2),
            "out_value": round(out_val, 2),
            "net_value": round(in_val - out_val, 2),
            "rows": rows,
        }

    def settle_transfers(
        self,
        transfer_ids: Iterable[int],
        user_id: Optional[int] = None,
    ) -> Tuple[bool, int]:
        ids = [int(i) for i in transfer_ids if i]
        if not ids:
            return False, 0
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor()
                ph = ",".join(["%s"] * len(ids))
                cur.execute(
                    f"""
                    UPDATE Branch_Transfers
                    SET Status = 'SETTLED', Settled_By = %s, Settled_At = NOW()
                    WHERE Transfer_ID IN ({ph}) AND Status IN ('PENDING', 'PICKED_UP')
                    """,
                    (user_id, *ids),
                )
                affected = cur.rowcount
                conn.commit()
                return True, int(affected)
        except Exception as exc:
            logging.error("settle_transfers error: %s", exc)
            return False, 0

    def cancel_transfer(self, transfer_id: int) -> Tuple[bool, str]:
        """Cancel an open (PENDING/PICKED_UP) transfer row cleanly."""
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    UPDATE Branch_Transfers
                    SET Status = 'CANCELLED'
                    WHERE Transfer_ID = %s AND Status IN ('PENDING', 'PICKED_UP')
                    """,
                    (int(transfer_id),),
                )
                affected = cur.rowcount
                conn.commit()
                if affected > 0:
                    return True, "تم إلغاء التحويل بنجاح."
                return False, "لا يمكن إلغاء تحويل مصفّى أو ملغى مسبقاً."
        except Exception as exc:
            logging.error("cancel_transfer error: %s", exc)
            return False, f"خطأ أثناء الإلغاء: {exc}"

    def mark_transfer_picked_up(self, transfer_id: int) -> bool:
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    UPDATE Branch_Transfers
                    SET Status = 'PICKED_UP', Picked_Up_At = NOW()
                    WHERE Transfer_ID = %s AND Status = 'PENDING'
                    """,
                    (int(transfer_id),),
                )
                conn.commit()
                return cur.rowcount > 0
        except Exception as exc:
            logging.error("mark_transfer_picked_up error: %s", exc)
            return False

    @staticmethod
    def export_settlement_pdf(filepath: str, summary: Dict[str, Any], title_note: str = "") -> str:
        """Render a clean 1-page RTL A4 PDF settlement sheet for ETS Kenioua."""
        from html import escape
        from PySide6.QtCore import QMarginsF, Qt
        from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
        from PySide6.QtPrintSupport import QPrinter

        rows = summary.get("rows") or []
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

        trs = []
        for r in rows:
            src_lbl = source_short_label(r.get("Partner_Branch"))
            dir_lbl = "⬅️ استلام (دخول)" if r.get("Direction") == "IN" else "➡️ إرسال (خروج)"
            st_map = {
                "PENDING": "معلّق",
                "PICKED_UP": "تم الاستلام",
                "SETTLED": "مصفّى",
            }
            st_lbl = st_map.get(str(r.get("Status") or ""), str(r.get("Status") or ""))
            bon_ref = str(r.get("Order_Number") or "—")
            trs.append(
                f"<tr>"
                f"<td>{escape(str(r.get('Transfer_Ref') or ''))}</td>"
                f"<td>{escape(src_lbl)}</td>"
                f"<td>{escape(dir_lbl)}</td>"
                f"<td>{escape(str(r.get('Product_Name') or ''))}</td>"
                f"<td style='text-align:center'>{int(r.get('Quantity') or 0)}</td>"
                f"<td style='text-align:left'>{float(r.get('Total_Cost_Ref') or 0):,.2f}</td>"
                f"<td>{escape(bon_ref)}</td>"
                f"<td>{escape(st_lbl)}</td>"
                f"</tr>"
            )

        body_rows = "\n".join(trs) if trs else "<tr><td colspan='8' style='text-align:center'>لا توجد تحويلات مفتوحة حالياً</td></tr>"
        net_val = float(summary.get("net_value") or 0)
        net_label = (
            f"على محل الطاهير لـ ETS Kenioua: {net_val:,.2f} DA"
            if net_val > 0
            else (
                f"لصالح محل الطاهير عند ETS Kenioua: {abs(net_val):,.2f} DA"
                if net_val < 0
                else "الحساب متوازن (0.00 DA)"
            )
        )

        html = f"""
        <html dir="rtl" lang="ar">
        <head><meta charset="utf-8">
        <style>
            body {{ font-family: "Segoe UI", "Tahoma", sans-serif; font-size: 9pt; color: #0F172A; }}
            h1 {{ font-size: 14pt; margin: 0 0 4px 0; color: #1E3A8A; }}
            .meta {{ color: #475569; font-size: 8.5pt; margin-bottom: 10px; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 8px; }}
            th, td {{ border: 1px solid #CBD5E1; padding: 5px 6px; font-size: 8.5pt; }}
            th {{ background: #EFF6FF; color: #1E3A8A; font-weight: bold; }}
            .kpi-box {{ background: #F8FAFC; border: 1px solid #CBD5E1; padding: 8px; margin-top: 10px; }}
            .net {{ font-size: 11pt; font-weight: bold; color: #0F766E; margin-top: 4px; }}
        </style></head>
        <body>
            <h1>كشف تصفية التحويلات الداخلية — المخزن الرئيسي ETS Kenioua</h1>
            <div class="meta">
                المحل: المدخل الغربي لمدينة الطاهير (فوق محطة المسافرين) &nbsp;|&nbsp;
                الديبو الرئيسي (مخزن بوشرقة): أمام مستشفى مجذوب السعيد &nbsp;|&nbsp;
                محل جيجل كنيوة: مدخل الكازينو &nbsp;|&nbsp;
                تاريخ الطباعة: {now_str} {escape(title_note)}
            </div>
            <table>
                <thead>
                    <tr>
                        <th>المرجع</th>
                        <th>الجهة</th>
                        <th>النوع</th>
                        <th>المنتج</th>
                        <th>الكمية</th>
                        <th>القيمة المرجعية</th>
                        <th>رقم البون</th>
                        <th>الحالة</th>
                    </tr>
                </thead>
                <tbody>{body_rows}</tbody>
            </table>
            <div class="kpi-box">
                <div>إجمالي المستلم (دخول): <b>{int(summary.get('in_qty') or 0)}</b> قطعة — <b>{float(summary.get('in_value') or 0):,.2f} DA</b></div>
                <div>إجمالي المُرسل (خروج): <b>{int(summary.get('out_qty') or 0)}</b> قطعة — <b>{float(summary.get('out_value') or 0):,.2f} DA</b></div>
                <div class="net">الصافي للمخزن الرئيسي: {escape(net_label)}</div>
                <div style="color:#64748B; font-size:8pt; margin-top:4px;">ملاحظة: جميع التحويلات بصفر تأثير نقدي على الصندوق (Δ Caisse = 0 DA) وتُصفّى مع ETS Kenioua.</div>
            </div>
        </body></html>
        """

        doc = QTextDocument()
        doc.setHtml(html)
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(os.path.abspath(filepath))
        printer.setPageLayout(
            QPageLayout(
                QPageSize(QPageSize.PageSizeId.A4),
                QPageLayout.Orientation.Landscape,
                QMarginsF(8, 8, 8, 8),
            )
        )
        doc.print_(printer)
        return os.path.abspath(filepath)

    @staticmethod
    def export_transfer_voucher_pdf(filepath: str, row: Dict[str, Any]) -> str:
        """
        Render a crisp 1-page A4 RTL voucher split into TWO identical cut-ready halves:
          - Top half    : نسخة السائق / ترجع لمحل الطاهير موقّعة
          - Bottom half : نسخة الفرع / الديبو (محل جيجل أو ETS Kenioua)
        Automatically adapts header/labels for IN (وصل استلام — Récupération) vs OUT (وصل خروج — Sortie).
        Zero prices/margins shown (safe for driver & branch staff).
        """
        from html import escape
        from PySide6.QtCore import QMarginsF
        from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
        from PySide6.QtPrintSupport import QPrinter

        is_in = str(row.get("Direction") or "IN").upper() == "IN"
        ref = str(row.get("Transfer_Ref") or "—")
        branch_lbl = source_full_label(row.get("Partner_Branch"))
        branch_short = source_short_label(row.get("Partner_Branch"))
        prod_name = str(row.get("Product_Name") or "—")
        prod_sku = str(row.get("Product_SKU") or "—")
        qty = int(row.get("Quantity") or 1)
        sn = str(row.get("Serial_Number") or "").strip()
        bon_no = str(row.get("Order_Number") or "تحويل داخلي")
        dt_str = str(row.get("Created_At") or datetime.now().strftime("%Y-%m-%d %H:%M"))[:16]
        notes = str(row.get("Notes") or "").strip()

        if is_in:
            title_ar = "وصل استلام للسائق — أخذ سلعة"
            driver_order = f"👉 للسائق: توجه إلى {branch_lbl} وخذ هذه القطعة"
            accent = "#B45309"
            soft_bg = "#FEF3C7"
            from_lbl = branch_lbl
            to_lbl = "محل الطاهير — المدخل الغربي (فوق محطة المسافرين)"
            sig1 = f"مسؤول {branch_short} (المُسلّم)"
            sig2 = "السائق (الناقل)"
            sig3 = "مسؤول محل الطاهير (المستلم)"
        else:
            title_ar = "وصل توصيل داخلي — تسليم سلعة"
            driver_order = f"👉 للسائق: خذ هذه القطعة من محل الطاهير وسلّمها إلى {branch_lbl}"
            accent = "#1D4ED8"
            soft_bg = "#DBEAFE"
            from_lbl = "محل الطاهير — المدخل الغربي (فوق محطة المسافرين)"
            to_lbl = branch_lbl
            sig1 = "مسؤول محل الطاهير (المُسلّم)"
            sig2 = "السائق (الناقل)"
            sig3 = f"مسؤول {branch_short} (المستلم)"

        sn_cell = escape(sn) if sn else "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;"
        note_html = f"<div style='font-size:8pt; color:#475569; margin-top:4px;'><b>ملاحظة:</b> {escape(notes)}</div>" if notes else ""

        def _half(copy_badge: str) -> str:
            return f"""
            <div style="border:1.5px solid {accent}; border-radius:6px; padding:10px 12px; margin-bottom:6px;">
                <table style="width:100%; border:none; border-collapse:collapse;">
                    <tr>
                        <td style="border:none; padding:0;">
                            <div style="font-size:13pt; font-weight:bold; color:{accent};">{escape(title_ar)}</div>
                            <div style="font-size:8.5pt; color:#334155; margin-top:2px;">
                                <b>المرجع:</b> {escape(ref)} &nbsp;|&nbsp;
                                <b>التاريخ:</b> {escape(dt_str)} &nbsp;|&nbsp;
                                <b>البون المرتبط:</b> {escape(bon_no)}
                            </div>
                        </td>
                        <td style="border:none; padding:0; text-align:left; width:170px;">
                            <div style="background:{soft_bg}; color:{accent}; border:1px solid {accent}; border-radius:4px; padding:3px 6px; font-size:8pt; font-weight:bold; text-align:center;">
                                {escape(copy_badge)}
                            </div>
                        </td>
                    </tr>
                </table>

                <div style="background:{soft_bg}; border:1.5px solid {accent}; border-radius:4px; padding:6px 8px; margin-top:7px; font-size:10pt; font-weight:bold; color:#0F172A; text-align:center;">
                    {escape(driver_order)}
                </div>

                <table style="width:100%; border-collapse:collapse; margin-top:6px; font-size:8.5pt;">
                    <tr>
                        <td style="border:1px solid #CBD5E1; background:#F8FAFC; padding:4px 6px; width:50%;">
                            <b>من:</b> {escape(from_lbl)}
                        </td>
                        <td style="border:1px solid #CBD5E1; background:#F8FAFC; padding:4px 6px; width:50%;">
                            <b>إلى:</b> {escape(to_lbl)}
                        </td>
                    </tr>
                </table>

                <table style="width:100%; border-collapse:collapse; margin-top:7px;">
                    <thead>
                        <tr>
                            <th style="border:1px solid #94A3B8; background:{soft_bg}; color:#0F172A; padding:5px; font-size:8.5pt;">المنتج / التسمية</th>
                            <th style="border:1px solid #94A3B8; background:{soft_bg}; color:#0F172A; padding:5px; font-size:8.5pt; width:110px;">المرجع / الكود</th>
                            <th style="border:1px solid #94A3B8; background:{soft_bg}; color:#0F172A; padding:5px; font-size:8.5pt; width:55px;">الكمية</th>
                            <th style="border:1px solid #94A3B8; background:{soft_bg}; color:#0F172A; padding:5px; font-size:8.5pt; width:180px;">Numéro de Série</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr>
                            <td style="border:1px solid #94A3B8; padding:8px 6px; font-size:9.5pt; font-weight:bold;">{escape(prod_name)}</td>
                            <td style="border:1px solid #94A3B8; padding:8px 6px; font-size:8.5pt; text-align:center;">{escape(prod_sku)}</td>
                            <td style="border:1px solid #94A3B8; padding:8px 6px; font-size:10.5pt; font-weight:bold; text-align:center;">{qty}</td>
                            <td style="border:1px solid #94A3B8; padding:8px 6px; font-size:9pt; text-align:center;">{sn_cell}</td>
                        </tr>
                    </tbody>
                </table>
                {note_html}

                <table style="width:100%; border-collapse:collapse; margin-top:10px; font-size:8pt;">
                    <tr>
                        <td style="border:1px dashed #94A3B8; padding:6px 6px 26px 6px; width:33%; text-align:center; vertical-align:top;">
                            <b>{escape(sig1)}</b>
                        </td>
                        <td style="border:1px dashed #94A3B8; padding:6px 6px 26px 6px; width:34%; text-align:center; vertical-align:top;">
                            <b>{escape(sig2)}</b>
                        </td>
                        <td style="border:1px dashed #94A3B8; padding:6px 6px 26px 6px; width:33%; text-align:center; vertical-align:top;">
                            <b>{escape(sig3)}</b>
                        </td>
                    </tr>
                </table>
                <div style="font-size:7pt; color:#64748B; margin-top:4px; text-align:center;">
                    تحويل داخلي بصفر قيمة نقدية (Δ Caisse = 0 DA) — التصفية الدورية مع المخزن الرئيسي ETS Kenioua.
                </div>
            </div>
            """

        html = f"""
        <html dir="rtl" lang="ar">
        <head><meta charset="utf-8">
        <style>
            body {{ font-family: "Segoe UI", "Tahoma", sans-serif; color: #0F172A; margin: 0; padding: 0; }}
        </style></head>
        <body>
            {_half("نسخة 1: ترجع لمحل الطاهير موقّعة")}
            <div style="text-align:center; color:#64748B; font-size:8pt; margin:8px 0; letter-spacing:2px;">
                ✂ - - - - - - - - - - - - - - - - - - - - - - خط القص - - - - - - - - - - - - - - - - - - - - - - ✂
            </div>
            {_half(f"نسخة 2: تبقى عند {branch_short}")}
        </body></html>
        """

        doc = QTextDocument()
        doc.setHtml(html)
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(os.path.abspath(filepath))
        printer.setPageLayout(
            QPageLayout(
                QPageSize(QPageSize.PageSizeId.A4),
                QPageLayout.Orientation.Portrait,
                QMarginsF(8, 8, 8, 8),
            )
        )
        doc.print_(printer)
        return os.path.abspath(filepath)
