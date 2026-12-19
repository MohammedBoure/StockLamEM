# database/bond_lifecycle_manager/_history.py
"""
Unified Bon Numbering ({Client_ID}-{Seq:04d}) & Complete Bon Event History Log.
"""

import json
import random
from typing import Any, Dict, List, Optional
from ._common import logger

# Modification events that invalidate the previous printed bon and mint a new 6-digit revision code
REVISION_EVENT_TYPES = {
    "MODE_CHANGED",
    "CLIENT_CHANGED",
    "PRODUCTS_UPDATED",
    "PAYMENT_ADDED",
    "PAYMENT_UPDATED",
    "PAYMENT_DELETED",
    "REFUND_CAISSE",
    "TRANSFERRED_TO_AVOIR",
}


class BondHistoryMixin:
    """Provides atomic per-client unified bon numbering, 6-digit revision tracking, and full stage snapshots."""

    def _column_exists(self, cursor, table_name: str, column_name: str) -> bool:
        cursor.execute(
            """
            SELECT 1
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE()
              AND TABLE_NAME = %s
              AND COLUMN_NAME = %s
            LIMIT 1
            """,
            (table_name, column_name),
        )
        return cursor.fetchone() is not None

    def _ensure_bon_history_schema(self, cursor) -> None:
        if getattr(self, "_bon_history_schema_verified", False):
            return
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS Client_Bon_Sequences (
                Client_Key INT NOT NULL PRIMARY KEY,
                Last_Seq INT UNSIGNED NOT NULL DEFAULT 0,
                Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS Bon_History_Log (
                History_ID BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                Order_ID INT UNSIGNED NOT NULL,
                Order_Number VARCHAR(64) NULL,
                Event_Type VARCHAR(64) NOT NULL,
                Old_Value TEXT NULL,
                New_Value TEXT NULL,
                Summary TEXT NULL,
                Revision_Code VARCHAR(12) NULL,
                Revision_Version INT UNSIGNED NULL,
                Snapshot_JSON LONGTEXT NULL,
                User_ID INT UNSIGNED NULL,
                User_Name VARCHAR(120) NULL,
                Created_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_bon_hist_order (Order_ID, Created_At),
                INDEX idx_bon_hist_rev (Order_ID, Revision_Code)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
        # Incremental column migrations for existing deployments
        for col_name, col_ddl in (
            ("Current_Revision_Code", "VARCHAR(12) NULL"),
            ("Revision_Count", "INT UNSIGNED NOT NULL DEFAULT 1"),
        ):
            if not self._column_exists(cursor, "Sales_Orders_Theoretical", col_name):
                try:
                    cursor.execute(f"ALTER TABLE Sales_Orders_Theoretical ADD COLUMN {col_name} {col_ddl}")
                except Exception as err:
                    logger.debug(f"Could not add column Sales_Orders_Theoretical.{col_name}: {err}")

        for col_name, col_ddl in (
            ("Revision_Code", "VARCHAR(12) NULL"),
            ("Revision_Version", "INT UNSIGNED NULL"),
            ("Snapshot_JSON", "LONGTEXT NULL"),
        ):
            if not self._column_exists(cursor, "Bon_History_Log", col_name):
                try:
                    cursor.execute(f"ALTER TABLE Bon_History_Log ADD COLUMN {col_name} {col_ddl}")
                except Exception as err:
                    logger.debug(f"Could not add column Bon_History_Log.{col_name}: {err}")

        self._bon_history_schema_verified = True

    def generate_unique_revision_code(self, cursor, order_id: int) -> str:
        """
        Generates a random, strictly unique 6-digit numeric revision code (100000..999999)
        for a modified bon so only the latest printed copy can pass Dispatch verification.
        """
        self._ensure_bon_history_schema(cursor)
        used = set()
        cursor.execute(
            "SELECT Revision_Code FROM Bon_History_Log WHERE Order_ID = %s AND Revision_Code IS NOT NULL",
            (int(order_id),),
        )
        for row in cursor.fetchall() or []:
            val = str(row.get("Revision_Code") or "").strip()
            if val:
                used.add(val)

        for _ in range(50):
            candidate = f"{random.randint(100000, 999999)}"
            if candidate in used:
                continue
            cursor.execute(
                "SELECT 1 FROM Sales_Orders_Theoretical WHERE Current_Revision_Code = %s LIMIT 1",
                (candidate,),
            )
            if not cursor.fetchone():
                return candidate
        # Deterministic fallback if random space ever collided (practically impossible)
        return f"{random.randint(100000, 999999)}"

    def _build_order_snapshot_json(self, cursor, order_id: int) -> Optional[str]:
        """Captures the complete state of a bon (header + client + delivery + paid + all product lines)."""
        try:
            cursor.execute(
                """
                SELECT
                    o.Order_ID, o.Order_Number, o.Client_ID,
                    COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                    COALESCE(c.Phone, '') AS Client_Phone,
                    o.Bond_Type, o.Status,
                    o.Delivery_Mode, o.Delivery_Address, o.Delivery_Phone, o.Delivery_Notes,
                    o.Total_Amount_HT, o.Total_Amount_TTC,
                    o.Current_Revision_Code, o.Revision_Count,
                    COALESCE((
                        SELECT i.Amount_Paid_Cash + i.Amount_Paid_Card + i.Amount_Paid_Wallet
                        FROM Sales_Invoices i
                        WHERE i.Order_ID = o.Order_ID AND i.Status != 'Cancelled'
                        ORDER BY i.Invoice_ID DESC LIMIT 1
                    ), 0.00) AS Header_Paid,
                    COALESCE((
                        SELECT SUM(cp.Amount)
                        FROM Client_Payments cp
                        JOIN Sales_Invoices i2 ON i2.Invoice_ID = cp.Invoice_ID
                        WHERE i2.Order_ID = o.Order_ID AND i2.Status != 'Cancelled'
                    ), 0.00) AS Subsequent_Paid
                FROM Sales_Orders_Theoretical o
                LEFT JOIN Clients c ON c.Client_ID = o.Client_ID
                WHERE o.Order_ID = %s
                LIMIT 1
                """,
                (int(order_id),),
            )
            hdr = cursor.fetchone()
            if not hdr:
                return None

            cursor.execute(
                """
                SELECT
                    l.Product_ID,
                    COALESCE(p.Product_Name, CONCAT('Produit #', l.Product_ID)) AS Product_Name,
                    COALESCE(p.Manuf_Cat_No, '') AS Manuf_Cat_No,
                    COALESCE(p.Barcode, '') AS Barcode,
                    COALESCE(l.Requested_Color, p.Color_Finish, '') AS Color_Finish,
                    l.Quantity_Ordered,
                    l.Quantity_Dispatched,
                    l.Unit_Price_TTC,
                    l.Line_Total_TTC
                FROM Sales_Order_Lines_Theoretical l
                LEFT JOIN Products_Master p ON p.Product_ID = l.Product_ID
                WHERE l.Order_ID = %s
                ORDER BY l.Line_ID ASC
                """,
                (int(order_id),),
            )
            lines_raw = cursor.fetchall() or []
            lines = [
                {
                    "product_id": int(ln.get("Product_ID") or 0),
                    "product_name": str(ln.get("Product_Name") or ""),
                    "ref": str(ln.get("Manuf_Cat_No") or ""),
                    "barcode": str(ln.get("Barcode") or ""),
                    "color": str(ln.get("Color_Finish") or ""),
                    "quantity_ordered": int(ln.get("Quantity_Ordered") or 0),
                    "quantity_dispatched": int(ln.get("Quantity_Dispatched") or 0),
                    "unit_price_ttc": float(ln.get("Unit_Price_TTC") or 0.0),
                    "line_total_ttc": float(ln.get("Line_Total_TTC") or 0.0),
                }
                for ln in lines_raw
            ]
            total_paid = round(float(hdr.get("Header_Paid") or 0.0) + float(hdr.get("Subsequent_Paid") or 0.0), 2)
            total_ttc = float(hdr.get("Total_Amount_TTC") or 0.0)
            snapshot = {
                "order_id": int(hdr.get("Order_ID") or 0),
                "order_number": str(hdr.get("Order_Number") or ""),
                "bond_type": str(hdr.get("Bond_Type") or "BON_C"),
                "status": str(hdr.get("Status") or ""),
                "client_id": int(hdr.get("Client_ID") or 0),
                "client_name": str(hdr.get("Client_Name") or ""),
                "client_phone": str(hdr.get("Client_Phone") or ""),
                "delivery_mode": str(hdr.get("Delivery_Mode") or "WITHOUT_DELIVERY"),
                "delivery_address": str(hdr.get("Delivery_Address") or ""),
                "delivery_phone": str(hdr.get("Delivery_Phone") or ""),
                "delivery_notes": str(hdr.get("Delivery_Notes") or ""),
                "total_amount_ht": float(hdr.get("Total_Amount_HT") or 0.0),
                "total_amount_ttc": total_ttc,
                "total_paid": total_paid,
                "remaining_amount": max(0.0, round(total_ttc - total_paid, 2)),
                "revision_code": str(hdr.get("Current_Revision_Code") or "") or None,
                "revision_version": int(hdr.get("Revision_Count") or 1),
                "lines": lines,
            }
            return json.dumps(snapshot, ensure_ascii=False)
        except Exception as err:
            logger.debug(f"Could not capture snapshot for Order_ID={order_id}: {err}")
            return None

    def _resolve_client_bon_key(self, cursor, client_id: Optional[int]) -> int:
        cid = int(client_id or 0)
        if cid <= 0:
            return 0
        cursor.execute("SELECT Client_Name FROM Clients WHERE Client_ID = %s LIMIT 1", (cid,))
        row = cursor.fetchone()
        name = str((row or {}).get("Client_Name") or "").strip().lower()
        if not name or name in ("client comptoir", "comptoir", "عميل كونتوار"):
            return 0
        return cid

    def generate_unified_bon_number(self, cursor, client_id: Optional[int]) -> str:
        """
        Generates a permanent, monotonically ascending bon number per client:
        {Client_ID}-{Seq:04d} (e.g. 15-0001, 15-0002; walk-in Client Comptoir uses 0-0001).
        """
        self._ensure_bon_history_schema(cursor)
        ckey = self._resolve_client_bon_key(cursor, client_id)

        cursor.execute(
            """
            INSERT INTO Client_Bon_Sequences (Client_Key, Last_Seq)
            VALUES (%s, 0)
            ON DUPLICATE KEY UPDATE Client_Key = Client_Key
            """,
            (ckey,),
        )
        cursor.execute(
            "SELECT Last_Seq FROM Client_Bon_Sequences WHERE Client_Key = %s FOR UPDATE",
            (ckey,),
        )
        seq_row = cursor.fetchone()
        last_seq = int((seq_row or {}).get("Last_Seq") or 0)

        # Seed from existing matching Order_Numbers if any exist ahead of Last_Seq
        prefix = f"{ckey}-"
        cursor.execute(
            """
            SELECT Order_Number
            FROM Sales_Orders_Theoretical
            WHERE Order_Number LIKE %s
            """,
            (f"{prefix}%",),
        )
        for r in cursor.fetchall() or []:
            raw = str(r.get("Order_Number") or "")
            if raw.startswith(prefix):
                tail = raw[len(prefix):]
                if tail.isdigit():
                    last_seq = max(last_seq, int(tail))

        next_seq = last_seq + 1
        while True:
            candidate = f"{ckey}-{next_seq:04d}"
            cursor.execute(
                "SELECT 1 FROM Sales_Orders_Theoretical WHERE Order_Number = %s LIMIT 1",
                (candidate,),
            )
            if not cursor.fetchone():
                break
            next_seq += 1

        cursor.execute(
            "UPDATE Client_Bon_Sequences SET Last_Seq = %s WHERE Client_Key = %s",
            (next_seq, ckey),
        )
        return f"{ckey}-{next_seq:04d}"

    def _resolve_user_display_name(self, cursor, user_id: Optional[int], user_name: Optional[str] = None) -> str:
        if user_name and str(user_name).strip():
            return str(user_name).strip()
        if not user_id:
            return ""
        try:
            cursor.execute("SELECT Full_Name, Username FROM Users WHERE User_ID = %s LIMIT 1", (int(user_id),))
            u = cursor.fetchone() or {}
            return str(u.get("Full_Name") or u.get("Username") or f"User #{user_id}")
        except Exception:
            return f"User #{user_id}"

    def log_bon_event(
        self,
        cursor,
        order_id: int,
        order_number: Optional[str],
        event_type: str,
        old_value: Optional[str] = None,
        new_value: Optional[str] = None,
        summary: Optional[str] = None,
        user_id: Optional[int] = None,
        user_name: Optional[str] = None,
    ) -> Optional[str]:
        self._ensure_bon_history_schema(cursor)
        uname = self._resolve_user_display_name(cursor, user_id, user_name)
        ev_upper = str(event_type or "EVENT").strip().upper()[:64]

        rev_code: Optional[str] = None
        rev_ver: Optional[int] = None
        try:
            cursor.execute(
                "SELECT Current_Revision_Code, COALESCE(Revision_Count, 1) AS Revision_Count "
                "FROM Sales_Orders_Theoretical WHERE Order_ID = %s LIMIT 1",
                (int(order_id),),
            )
            ord_meta = cursor.fetchone() or {}
            cur_code = str(ord_meta.get("Current_Revision_Code") or "").strip() or None
            cur_ver = int(ord_meta.get("Revision_Count") or 1)

            if ev_upper in REVISION_EVENT_TYPES:
                rev_code = self.generate_unique_revision_code(cursor, int(order_id))
                rev_ver = cur_ver + 1
                cursor.execute(
                    """
                    UPDATE Sales_Orders_Theoretical
                    SET Current_Revision_Code = %s,
                        Revision_Count = %s
                    WHERE Order_ID = %s
                    """,
                    (rev_code, rev_ver, int(order_id)),
                )
            else:
                rev_code = cur_code
                rev_ver = cur_ver
        except Exception as err:
            logger.debug(f"Revision code update skipped for Order_ID={order_id}: {err}")

        snapshot_json = self._build_order_snapshot_json(cursor, int(order_id))

        cursor.execute(
            """
            INSERT INTO Bon_History_Log (
                Order_ID, Order_Number, Event_Type, Old_Value, New_Value, Summary,
                Revision_Code, Revision_Version, Snapshot_JSON, User_ID, User_Name
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                int(order_id),
                str(order_number or "")[:64] or None,
                ev_upper,
                None if old_value is None else str(old_value),
                None if new_value is None else str(new_value),
                None if summary is None else str(summary),
                rev_code,
                rev_ver,
                snapshot_json,
                int(user_id) if user_id else None,
                uname[:120] if uname else None,
            ),
        )
        return rev_code

    def verify_bon_revision_code(self, order_id: int, scanned_code: Optional[str] = None) -> Dict[str, Any]:
        """
        Checks whether a bon requires scanning a 2nd 6-digit revision barcode at Dispatch.
        - Unmodified bon (Current_Revision_Code is NULL): returns NO_REVISION_REQUIRED (valid=True).
        - Modified bon: returns MATCH (valid=True), OBSOLETE (valid=False), or INVALID (valid=False).
        Never exposes the expected valid 6-digit code in failure responses.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                self._ensure_bon_history_schema(cursor)
                conn.commit()
                cursor.execute(
                    "SELECT Current_Revision_Code, COALESCE(Revision_Count, 1) AS Revision_Count "
                    "FROM Sales_Orders_Theoretical WHERE Order_ID = %s LIMIT 1",
                    (int(order_id),),
                )
                row = cursor.fetchone()
                if not row:
                    return {"valid": False, "status": "NOT_FOUND", "expected_required": False}
                cur_code = str(row.get("Current_Revision_Code") or "").strip()
                if not cur_code:
                    return {"valid": True, "status": "NO_REVISION_REQUIRED", "expected_required": False}
                clean_scan = str(scanned_code or "").strip()
                if not clean_scan:
                    return {"valid": False, "status": "REQUIRED", "expected_required": True}
                if clean_scan == cur_code:
                    return {"valid": True, "status": "MATCH", "expected_required": True}
                cursor.execute(
                    """
                    SELECT 1 FROM Bon_History_Log
                    WHERE Order_ID = %s AND Revision_Code = %s
                    LIMIT 1
                    """,
                    (int(order_id), clean_scan),
                )
                if cursor.fetchone():
                    return {"valid": False, "status": "OBSOLETE", "expected_required": True}
                return {"valid": False, "status": "INVALID", "expected_required": True}
        except Exception as err:
            logger.error(f"Error verifying revision code for Order_ID={order_id}: {err}")
            return {"valid": False, "status": "ERROR", "expected_required": True}

    def get_bon_history(self, order_id: int) -> List[Dict[str, Any]]:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                self._ensure_bon_history_schema(cursor)
                conn.commit()
                cursor.execute(
                    """
                    SELECT
                        History_ID, Order_ID, Order_Number, Event_Type,
                        Old_Value, New_Value, Summary,
                        Revision_Code, Revision_Version, Snapshot_JSON,
                        User_ID, User_Name, Created_At
                    FROM Bon_History_Log
                    WHERE Order_ID = %s
                    ORDER BY Created_At DESC, History_ID DESC
                    """,
                    (int(order_id),),
                )
                rows = cursor.fetchall() or []
                for r in rows:
                    raw_snap = r.get("Snapshot_JSON")
                    if raw_snap and isinstance(raw_snap, str):
                        try:
                            r["Snapshot"] = json.loads(raw_snap)
                        except Exception:
                            r["Snapshot"] = None
                    else:
                        r["Snapshot"] = None
                return rows
        except Exception as err:
            logger.error(f"Error fetching bon history for Order_ID={order_id}: {err}")
            return []
