# database/bond_lifecycle_manager/_history.py
"""
Unified Bon Numbering ({Client_ID}-{Seq:04d}) & Complete Bon Event History Log.
"""

from typing import Any, Dict, List, Optional
from ._common import logger


class BondHistoryMixin:
    """Provides atomic per-client unified bon numbering and full audit trail logging."""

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
                User_ID INT UNSIGNED NULL,
                User_Name VARCHAR(120) NULL,
                Created_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_bon_hist_order (Order_ID, Created_At)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
        self._bon_history_schema_verified = True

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
    ) -> None:
        self._ensure_bon_history_schema(cursor)
        uname = self._resolve_user_display_name(cursor, user_id, user_name)
        cursor.execute(
            """
            INSERT INTO Bon_History_Log (
                Order_ID, Order_Number, Event_Type, Old_Value, New_Value, Summary, User_ID, User_Name
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                int(order_id),
                str(order_number or "")[:64] or None,
                str(event_type or "EVENT")[:64],
                None if old_value is None else str(old_value),
                None if new_value is None else str(new_value),
                None if summary is None else str(summary),
                int(user_id) if user_id else None,
                uname[:120] if uname else None,
            ),
        )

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
                        Old_Value, New_Value, Summary, User_ID, User_Name, Created_At
                    FROM Bon_History_Log
                    WHERE Order_ID = %s
                    ORDER BY Created_At DESC, History_ID DESC
                    """,
                    (int(order_id),),
                )
                return cursor.fetchall() or []
        except Exception as err:
            logger.error(f"Error fetching bon history for Order_ID={order_id}: {err}")
            return []
