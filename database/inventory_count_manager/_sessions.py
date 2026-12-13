# database/inventory_count_manager/_sessions.py

import importlib.util
import logging
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional

import mysql.connector
import pandas as pd

from ..base.schema_initializer import INDEX_QUERIES, SCHEMA_QUERIES
from ..system_logger import log_methods


@log_methods("InventoryCountManager")
class CountSessionsMixin:
    """Création des sessions d'inventaire, snapshots, consultation et clôture/annulation."""

    def create_session(self, session_name, scope_type="ALL", scope_id=None, created_by=None, notes=None):
        scope_type = str(scope_type or "ALL").upper()
        if scope_type not in self.VALID_SCOPE_TYPES:
            logging.error(f"Invalid inventory count scope: {scope_type}")
            return None

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO Inventory_Count_Sessions
                    (Session_Name, Scope_Type, Scope_ID, Status, Created_By, Notes)
                    VALUES (%s, %s, %s, 'Draft', %s, %s)
                    """,
                    (session_name, scope_type, scope_id, created_by, notes)
                )
                session_id = cursor.lastrowid
                conn.commit()

            if not self.build_snapshot(session_id):
                return None

            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE Inventory_Count_Sessions
                    SET Status = 'Counting'
                    WHERE Session_ID = %s
                    """,
                    (session_id,)
                )
            return session_id

        except mysql.connector.Error as err:
            logging.error(f"Error creating inventory count session: {err}", exc_info=True)
            return None


    def build_snapshot(self, session_id) -> bool:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                session = self._fetch_session(cursor, session_id)
                if not session:
                    return False

                where_clauses = ["b.Quantity_Current > 0"]
                params = []
                scope_type = session.get("Scope_Type")
                scope_id = session.get("Scope_ID")

                if scope_type == "LOCATION":
                    where_clauses.append("b.Location_ID = %s")
                    params.append(scope_id)
                elif scope_type == "FAMILY":
                    where_clauses.append("p.Family_ID = %s")
                    params.append(scope_id)
                elif scope_type == "PRODUCT":
                    where_clauses.append("b.Product_ID = %s")
                    params.append(scope_id)

                cursor.execute(
                    "DELETE FROM Inventory_Count_Lines WHERE Session_ID = %s",
                    (session_id,)
                )

                query = f"""
                    INSERT INTO Inventory_Count_Lines
                    (Session_ID, Batch_ID, Product_ID, Internal_Barcode,
                     Program_Qty_Snapshot, Counted_Qty, Difference_Qty, Line_Status)
                    SELECT
                        %s,
                        b.Batch_ID,
                        b.Product_ID,
                        b.Internal_Barcode,
                        b.Quantity_Current,
                        0,
                        -CAST(b.Quantity_Current AS DECIMAL(15, 2)),
                        'NOT_COUNTED'
                    FROM Inventory_Batches b
                    JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    WHERE {" AND ".join(where_clauses)}
                """
                cursor.execute(query, tuple([session_id] + params))
                return True

        except mysql.connector.Error as err:
            logging.error(f"Error building inventory count snapshot: {err}", exc_info=True)
            return False


    def get_sessions(self, status=None, limit=100, year=None) -> List[Dict]:
        try:
            limit = max(1, min(int(limit or 100), 1000))
        except (TypeError, ValueError):
            limit = 100

        params = []
        where_clauses = []
        if status:
            where_clauses.append("s.Status = %s")
            params.append(status)

        if year and str(year) != "Toutes les années":
            where_clauses.append("YEAR(s.Started_At) = %s")
            params.append(str(year))

        where = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""
        params.append(limit)

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    f"""
                    SELECT
                        s.*,
                        COUNT(l.Line_ID) AS Total_Lines,
                        SUM(CASE WHEN l.Line_Status = 'OK' THEN 1 ELSE 0 END) AS OK_Count,
                        SUM(CASE WHEN l.Line_Status = 'SHORT' THEN 1 ELSE 0 END) AS Short_Count,
                        SUM(CASE WHEN l.Line_Status = 'EXCESS' THEN 1 ELSE 0 END) AS Excess_Count,
                        SUM(CASE WHEN l.Line_Status = 'NOT_COUNTED' THEN 1 ELSE 0 END) AS Not_Counted_Count,
                        SUM(CASE WHEN l.Line_Status = 'UNKNOWN' THEN 1 ELSE 0 END) AS Unknown_Count,
                        loc.Location_Name,
                        fam.Family_Name,
                        prod.Product_Name
                    FROM Inventory_Count_Sessions s
                    LEFT JOIN Inventory_Count_Lines l ON s.Session_ID = l.Session_ID
                    LEFT JOIN Locations loc ON s.Scope_Type = 'LOCATION' AND s.Scope_ID = loc.Location_ID
                    LEFT JOIN Product_Families fam ON s.Scope_Type = 'FAMILY' AND s.Scope_ID = fam.Family_ID
                    LEFT JOIN Products_Master prod ON s.Scope_Type = 'PRODUCT' AND s.Scope_ID = prod.Product_ID
                    {where}
                    GROUP BY s.Session_ID
                    ORDER BY s.Started_At DESC
                    LIMIT %s
                    """,
                    tuple(params)
                )
                return cursor.fetchall()
        except mysql.connector.Error as err:
            logging.error(f"Error fetching inventory count sessions: {err}", exc_info=True)
            return []


    def get_session_lines(self, session_id, status=None, search=None) -> List[Dict]:
        clauses = ["l.Session_ID = %s"]
        params = [session_id]

        if status:
            clauses.append("l.Line_Status = %s")
            params.append(status)

        if search:
            like = f"%{search}%"
            clauses.append(
                """
                (
                    p.Product_Name LIKE %s OR
                    l.Internal_Barcode LIKE %s OR
                    b.External_Barcode LIKE %s OR
                    p.Barcode LIKE %s OR
                    p.Manuf_Cat_No LIKE %s OR
                    b.Lot_Number LIKE %s OR
                    loc.Location_Name LIKE %s OR
                    pf.Family_Name LIKE %s OR
                    m.Manuf_Name LIKE %s OR
                    a.Automate_Name LIKE %s
                )
                """
            )
            params.extend([like, like, like, like, like, like, like, like, like, like])

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    f"""
                    SELECT
                        l.*,
                        p.Product_Name,
                        p.Barcode AS Product_Barcode,
                        p.Manuf_Cat_No,
                        p.Stock_Unit,
                        p.Ordering_Unit,
                        p.Usage_Unit,
                        p.Usage_Qty_Per_Stock_Unit,
                        p.Minimum_Stock_Level,
                        p.Storage_Temp_Req,
                        pf.Family_Name,
                        m.Manuf_Name,
                        a.Automate_Name,
                        b.External_Barcode,
                        b.Lot_Number,
                        b.Expiry_Date,
                        b.Quantity_Current,
                        b.Quantity_Initial,
                        b.Status AS Batch_Status,
                        b.Reception_Note,
                        b.Unit_Price_Received,
                        loc.Location_Name
                    FROM Inventory_Count_Lines l
                    LEFT JOIN Inventory_Batches b ON l.Batch_ID = b.Batch_ID
                    LEFT JOIN Products_Master p ON COALESCE(l.Product_ID, b.Product_ID) = p.Product_ID
                    LEFT JOIN Product_Families pf ON p.Family_ID = pf.Family_ID
                    LEFT JOIN Manufacturers m ON p.Manuf_ID = m.Manuf_ID
                    LEFT JOIN Automates a ON p.Preferred_Automate_ID = a.Automate_ID
                    LEFT JOIN Locations loc ON b.Location_ID = loc.Location_ID
                    WHERE {" AND ".join(clauses)}
                    ORDER BY
                        CASE l.Line_Status
                            WHEN 'UNKNOWN' THEN 0
                            WHEN 'SHORT' THEN 1
                            WHEN 'EXCESS' THEN 2
                            WHEN 'NOT_COUNTED' THEN 3
                            ELSE 4
                        END,
                        p.Product_Name ASC,
                        b.Expiry_Date ASC
                    """,
                    tuple(params)
                )
                return cursor.fetchall()
        except mysql.connector.Error as err:
            logging.error(f"Error fetching inventory count lines: {err}", exc_info=True)
            return []


    def get_session_summary(self, session_id) -> Dict:
        summary = {
            "OK": 0,
            "SHORT": 0,
            "EXCESS": 0,
            "NOT_COUNTED": 0,
            "UNKNOWN": 0,
            "Total_Lines": 0,
            "Estimated_Variance_Value": Decimal("0"),
        }

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT Line_Status, COUNT(*) AS Count_Value
                    FROM Inventory_Count_Lines
                    WHERE Session_ID = %s
                    GROUP BY Line_Status
                    """,
                    (session_id,)
                )
                for row in cursor.fetchall():
                    status = row.get("Line_Status")
                    count_value = row.get("Count_Value") or 0
                    if status in summary:
                        summary[status] = count_value
                    summary["Total_Lines"] += count_value

                cursor.execute(
                    """
                    SELECT
                        COALESCE(SUM(ABS(l.Difference_Qty) * b.Unit_Price_Received), 0) AS Variance_Value
                    FROM Inventory_Count_Lines l
                    JOIN Inventory_Batches b ON l.Batch_ID = b.Batch_ID
                    WHERE l.Session_ID = %s
                    """,
                    (session_id,)
                )
                row = cursor.fetchone()
                summary["Estimated_Variance_Value"] = self._to_decimal(row.get("Variance_Value") if row else 0)
                return summary
        except mysql.connector.Error as err:
            logging.error(f"Error building inventory count summary: {err}", exc_info=True)
            return summary


    def mark_review(self, session_id) -> bool:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE Inventory_Count_Sessions
                    SET Status = 'Review',
                        Completed_At = COALESCE(Completed_At, NOW())
                    WHERE Session_ID = %s
                      AND Status = 'Counting'
                    """,
                    (session_id,)
                )
                return cursor.rowcount > 0
        except mysql.connector.Error as err:
            logging.error(f"Error marking inventory count for review: {err}", exc_info=True)
            return False


    def cancel_session(self, session_id, user_id=None) -> Dict:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                session = self._fetch_session(cursor, session_id)
                if not session:
                    return {"success": False, "message": "Session not found."}
                if session.get("Status") == "Applied":
                    return {"success": False, "message": "Applied sessions cannot be cancelled."}
                if session.get("Status") == "Cancelled":
                    return {"success": True, "message": "Session is already cancelled."}

                cursor.execute(
                    """
                    UPDATE Inventory_Count_Sessions
                    SET Status = 'Cancelled',
                        Completed_At = COALESCE(Completed_At, NOW())
                    WHERE Session_ID = %s
                    """,
                    (session_id,)
                )
                return {"success": True, "message": "Session cancelled."}
        except mysql.connector.Error as err:
            logging.error(f"Error cancelling inventory count session: {err}", exc_info=True)
            return {"success": False, "message": str(err)}


    def delete_session(self, session_id: int) -> bool:
        """
        Supprime complètement une session d'inventaire et toutes ses données associées (lignes, scans).
        Cette action n'affecte pas le stock réel.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()

                cursor.execute("DELETE FROM Inventory_Count_Scans WHERE Session_ID = %s", (session_id,))
                cursor.execute("DELETE FROM Inventory_Count_Lines WHERE Session_ID = %s", (session_id,))
                cursor.execute("DELETE FROM Inventory_Count_Sessions WHERE Session_ID = %s", (session_id,))

                conn.commit()
                return True
        except Exception as err:
            logging.error(f"Error deleting inventory count session: {err}", exc_info=True)
            return False


