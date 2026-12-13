# database/inventory_count_manager/_counting.py

import importlib.util
import logging
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional

import mysql.connector
import pandas as pd

from ..base.schema_initializer import INDEX_QUERIES, SCHEMA_QUERIES
from ..system_logger import log_methods


class CountCountingAndApplyMixin:
    """Scan code-barres, saisie des quantités, application des écarts, conflits et export Excel."""

    def scan_barcode(self, session_id, barcode, qty=1, user_id=None, replace_counted=False) -> Dict:
        barcode = self._normalize_barcode(barcode)
        qty_decimal = self._to_decimal(qty)
        if not barcode:
            return {"success": False, "status": "INVALID", "message": "Barcode is empty.", "line": None}
        if qty_decimal < 0 or (qty_decimal == 0 and not replace_counted):
            return {"success": False, "status": "INVALID", "message": "Quantity must be positive.", "line": None}

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                session = self._fetch_session(cursor, session_id)
                if not session:
                    return {"success": False, "status": "NOT_FOUND", "message": "Session not found.", "line": None}
                if session.get("Status") not in self.OPEN_STATUSES:
                    return {
                        "success": False,
                        "status": "CLOSED",
                        "message": "Session is not open for counting.",
                        "line": None,
                    }

                line = self._fetch_count_line_by_barcode(cursor, session_id, barcode)

                if line:
                    if replace_counted:
                        counted_qty = qty_decimal
                    else:
                        counted_qty = self._to_decimal(line["Counted_Qty"]) + qty_decimal
                    difference = self._difference(line["Program_Qty_Snapshot"], counted_qty)
                    status = self._line_status(line["Program_Qty_Snapshot"], counted_qty)
                    cursor.execute(
                        """
                        UPDATE Inventory_Count_Lines
                        SET Counted_Qty = %s,
                            Difference_Qty = %s,
                            Line_Status = %s,
                            Last_Scanned_At = NOW()
                        WHERE Line_ID = %s
                        """,
                        (counted_qty, difference, status, line["Line_ID"])
                    )
                    cursor.execute(
                        """
                        INSERT INTO Inventory_Count_Scans
                        (Session_ID, Line_ID, Scanned_Barcode, Qty, Scan_Status, Scanned_By)
                        VALUES (%s, %s, %s, %s, 'MATCHED', %s)
                        """,
                        (session_id, line["Line_ID"], barcode, qty_decimal, user_id)
                    )
                    line.update(
                        {
                            "Counted_Qty": counted_qty,
                            "Difference_Qty": difference,
                            "Line_Status": status,
                        }
                    )
                    return {
                        "success": True,
                        "status": "MATCHED",
                        "message": "Barcode matched.",
                        "line": line,
                    }

                cursor.execute(
                    """
                    INSERT INTO Inventory_Count_Lines
                    (Session_ID, Batch_ID, Product_ID, Internal_Barcode,
                     Program_Qty_Snapshot, Counted_Qty, Difference_Qty,
                     Line_Status, Last_Scanned_At)
                    VALUES (%s, NULL, NULL, %s, 0, %s, %s, 'UNKNOWN', NOW())
                    """,
                    (session_id, barcode, qty_decimal, qty_decimal)
                )
                line_id = cursor.lastrowid
                cursor.execute(
                    """
                    INSERT INTO Inventory_Count_Scans
                    (Session_ID, Line_ID, Scanned_Barcode, Qty, Scan_Status, Scanned_By)
                    VALUES (%s, %s, %s, %s, 'UNKNOWN', %s)
                    """,
                    (session_id, line_id, barcode, qty_decimal, user_id)
                )
                return {
                    "success": True,
                    "status": "UNKNOWN",
                    "message": "Barcode was not found in the session snapshot.",
                    "line": {
                        "Line_ID": line_id,
                        "Session_ID": session_id,
                        "Internal_Barcode": barcode,
                        "Program_Qty_Snapshot": Decimal("0"),
                        "Counted_Qty": qty_decimal,
                        "Difference_Qty": qty_decimal,
                        "Line_Status": "UNKNOWN",
                    },
                }

        except mysql.connector.Error as err:
            logging.error(f"Error scanning inventory barcode: {err}", exc_info=True)
            return {"success": False, "status": "ERROR", "message": str(err), "line": None}


    def get_session_line_by_barcode(self, session_id, barcode) -> Optional[Dict]:
        barcode = self._normalize_barcode(barcode)
        if not barcode:
            return None

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                return self._fetch_count_line_by_barcode(cursor, session_id, barcode)
        except mysql.connector.Error as err:
            logging.error(f"Error fetching inventory count line by barcode: {err}", exc_info=True)
            return None


    def set_counted_quantity(self, line_id, counted_qty) -> Dict | bool:
        counted_qty = self._to_decimal(counted_qty)
        if counted_qty < 0:
            return False

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT *
                    FROM Inventory_Count_Lines
                    WHERE Line_ID = %s
                    """,
                    (line_id,)
                )
                line = cursor.fetchone()
                if not line:
                    return False

                if line.get("Line_Status") == "UNKNOWN":
                    difference = counted_qty
                    status = "UNKNOWN"
                else:
                    difference = self._difference(line["Program_Qty_Snapshot"], counted_qty)
                    status = self._line_status(line["Program_Qty_Snapshot"], counted_qty)

                cursor.execute(
                    """
                    UPDATE Inventory_Count_Lines
                    SET Counted_Qty = %s,
                        Difference_Qty = %s,
                        Line_Status = %s
                    WHERE Line_ID = %s
                    """,
                    (counted_qty, difference, status, line_id)
                )
                line.update({"Counted_Qty": counted_qty, "Difference_Qty": difference, "Line_Status": status})
                return {"success": True, "message": "Counted quantity updated.", "line": line}

        except mysql.connector.Error as err:
            logging.error(f"Error updating counted quantity: {err}", exc_info=True)
            return False


    def apply_session(
        self,
        session_id,
        user_id=None,
        allow_unknown=False,
        uncounted_action="ignore",
        conflict_resolutions: Optional[Dict[Any, Any]] = None,
    ) -> Dict:
        conn = None
        cursor = None
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = conn.cursor(dictionary=True)

            cursor.execute(
                """
                SELECT *
                FROM Inventory_Count_Sessions
                WHERE Session_ID = %s
                FOR UPDATE
                """,
                (session_id,)
            )
            session = cursor.fetchone()
            if not session:
                conn.rollback()
                return {"success": False, "applied_count": 0, "conflicts": [], "message": "Session not found."}

            session_status = session.get("Status")
            if session_status == "Applied":
                conn.rollback()
                return {
                    "success": False,
                    "applied_count": 0,
                    "conflicts": [],
                    "message": "Session is already applied.",
                }
            if session_status == "Cancelled":
                conn.rollback()
                return {
                    "success": False,
                    "applied_count": 0,
                    "conflicts": [],
                    "message": "Cancelled sessions cannot be applied.",
                }
            if not self._can_apply_status(session_status):
                conn.rollback()
                return {
                    "success": False,
                    "applied_count": 0,
                    "conflicts": [],
                    "message": "Only Counting or Review sessions can be applied.",
                }

            cursor.execute(
                """
                SELECT COUNT(*) AS Total_Lines
                FROM Inventory_Count_Lines
                WHERE Session_ID = %s
                """,
                (session_id,)
            )
            total_lines = (cursor.fetchone() or {}).get("Total_Lines") or 0
            if total_lines == 0:
                conn.rollback()
                return {
                    "success": False,
                    "applied_count": 0,
                    "conflicts": [],
                    "message": "Session has no count lines to apply.",
                }

            cursor.execute(
                """
                SELECT COUNT(*) AS Unknown_Lines
                FROM Inventory_Count_Lines
                WHERE Session_ID = %s
                  AND Line_Status = 'UNKNOWN'
                """,
                (session_id,)
            )
            unknown_lines = (cursor.fetchone() or {}).get("Unknown_Lines") or 0

            cursor.execute(
                """
                SELECT COUNT(*) AS Unknown_Scans
                FROM Inventory_Count_Scans
                WHERE Session_ID = %s
                  AND Scan_Status = 'UNKNOWN'
                """,
                (session_id,)
            )
            unknown_scans = (cursor.fetchone() or {}).get("Unknown_Scans") or 0
            if (unknown_lines or unknown_scans) and not allow_unknown:
                conn.rollback()
                return {
                    "success": False,
                    "applied_count": 0,
                    "conflicts": [],
                    "message": (
                        "Unknown scanned barcodes must be resolved or explicitly ignored. "
                        f"Lines: {unknown_lines}, scans: {unknown_scans}."
                    ),
                }

            cursor.execute(
                """
                SELECT *
                FROM Inventory_Count_Lines
                WHERE Session_ID = %s
                  AND Batch_ID IS NOT NULL
                ORDER BY Line_ID
                """,
                (session_id,)
            )
            lines = cursor.fetchall()
            conflicts = []
            adjustments = []

            for line in lines:
                if uncounted_action == "ignore" and line.get("Line_Status") == "NOT_COUNTED":
                    continue

                cursor.execute(
                    """
                    SELECT
                        b.Batch_ID,
                        b.Product_ID,
                        b.Lot_Number,
                        b.Internal_Barcode,
                        b.Quantity_Current,
                        b.Status,
                        p.Manuf_Cat_No,
                        p.Barcode AS Product_Barcode,
                        p.Product_Name,
                        p.Stock_Unit
                    FROM Inventory_Batches b
                    JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    WHERE b.Batch_ID = %s
                    FOR UPDATE
                    """,
                    (line["Batch_ID"],)
                )
                batch = cursor.fetchone()
                if not batch:
                    conflicts.append(
                        {
                            "Line_ID": line.get("Line_ID"),
                            "Batch_ID": line["Batch_ID"],
                            "barcode": line.get("Internal_Barcode"),
                            "Product_Code": line.get("Manuf_Cat_No") or line.get("Product_Barcode") or line.get("Product_Code") or "",
                            "Product_Name": line.get("Product_Name") or "",
                            "Lot_Number": line.get("Lot_Number") or "",
                            "Stock_Unit": line.get("Stock_Unit") or "",
                            "snapshot_qty": line.get("Program_Qty_Snapshot"),
                            "current_qty": None,
                            "counted_qty": line.get("Counted_Qty"),
                            "difference_qty": line.get("Difference_Qty"),
                            "intermediate_movement": Decimal("0"),
                            "reason": "Batch not found.",
                        }
                    )
                    continue

                snapshot_qty = self._to_decimal(line["Program_Qty_Snapshot"])
                current_qty = self._to_decimal(batch["Quantity_Current"])
                counted_qty = Decimal("0") if line.get("Line_Status") == "NOT_COUNTED" else self._to_decimal(line["Counted_Qty"])
                batch_id = batch["Batch_ID"]

                if current_qty != snapshot_qty:
                    resolution = None
                    if conflict_resolutions:
                        resolution = conflict_resolutions.get(batch_id)
                        if resolution is None:
                            resolution = conflict_resolutions.get(str(batch_id))

                    if isinstance(resolution, dict):
                        resolution = resolution.get("action")

                    if resolution == "force_counted":
                        target_qty = counted_qty
                        adjustment = target_qty - current_qty
                        adjustments.append(
                            {
                                "batch": batch,
                                "current_qty": current_qty,
                                "target_qty": target_qty,
                                "adjustment": adjustment,
                                "note": (
                                    f"Inventaire #{session_id} - conflit resolu (force comptage: "
                                    f"snapshot={snapshot_qty}, live={current_qty}, compte={counted_qty})"
                                ),
                                "line_id": line.get("Line_ID"),
                                "update_line_snapshot": True,
                            }
                        )
                        continue
                    elif resolution == "apply_delta":
                        delta = counted_qty - snapshot_qty
                        target_qty = max(Decimal("0"), current_qty + delta)
                        adjustment = target_qty - current_qty
                        adjustments.append(
                            {
                                "batch": batch,
                                "current_qty": current_qty,
                                "target_qty": target_qty,
                                "adjustment": adjustment,
                                "note": (
                                    f"Inventaire #{session_id} - conflit resolu (delta relatif: "
                                    f"snapshot={snapshot_qty}, live={current_qty}, delta={delta})"
                                ),
                                "line_id": line.get("Line_ID"),
                                "update_line_snapshot": True,
                            }
                        )
                        continue
                    elif resolution == "skip":
                        continue
                    else:
                        conflicts.append(
                            {
                                "Line_ID": line.get("Line_ID"),
                                "Batch_ID": batch["Batch_ID"],
                                "Product_ID": batch.get("Product_ID"),
                                "Product_Code": batch.get("Manuf_Cat_No") or batch.get("Product_Barcode") or batch.get("Product_Code") or line.get("Product_Code") or "",
                                "Product_Name": batch.get("Product_Name") or line.get("Product_Name") or "",
                                "Lot_Number": batch.get("Lot_Number") or line.get("Lot_Number") or "",
                                "barcode": batch.get("Internal_Barcode") or line.get("Internal_Barcode") or "",
                                "Stock_Unit": batch.get("Stock_Unit") or line.get("Stock_Unit") or "",
                                "snapshot_qty": snapshot_qty,
                                "current_qty": current_qty,
                                "counted_qty": counted_qty,
                                "difference_qty": counted_qty - snapshot_qty,
                                "intermediate_movement": current_qty - snapshot_qty,
                                "reason": "Stock changed after snapshot.",
                            }
                        )
                        continue

                adjustments.append(
                    {
                        "batch": batch,
                        "current_qty": current_qty,
                        "target_qty": counted_qty,
                        "adjustment": counted_qty - current_qty,
                        "note": f"Inventaire #{session_id} - ajustement apres comptage",
                        "line_id": line.get("Line_ID"),
                        "update_line_snapshot": False,
                    }
                )

            if conflicts:
                conn.rollback()
                return {
                    "success": False,
                    "applied_count": 0,
                    "conflicts": conflicts,
                    "message": "Inventory changed after the count snapshot.",
                }

            applied_count = 0
            for adjustment_item in adjustments:
                batch = adjustment_item["batch"]
                current_qty = adjustment_item["current_qty"]
                target_qty = adjustment_item["target_qty"]
                adjustment = adjustment_item["adjustment"]
                if adjustment == 0:
                    continue

                new_status = batch["Status"]
                if new_status not in {"Quarantined", "Expired"}:
                    if target_qty == 0:
                        new_status = "Depleted"
                    elif target_qty > 0 and new_status == "Depleted":
                        new_status = "Available"

                cursor.execute(
                    """
                    UPDATE Inventory_Batches
                    SET Quantity_Current = %s,
                        Status = %s
                    WHERE Batch_ID = %s
                    """,
                    (target_qty, new_status, batch["Batch_ID"])
                )

                movement_id = self.stock_movement_log.create_movement_log(
                    product_id=batch["Product_ID"],
                    movement_type="Adjustment",
                    qty_change=adjustment,
                    unit_used=batch.get("Stock_Unit") or "Unit",
                    batch_id=batch["Batch_ID"],
                    notes=adjustment_item.get("note") or f"Inventaire #{session_id} - ajustement apres comptage",
                    user_id=user_id,
                    external_cursor=cursor
                )
                if not movement_id:
                    conn.rollback()
                    return {
                        "success": False,
                        "applied_count": applied_count,
                        "conflicts": [],
                        "message": "Failed to write stock movement log.",
                    }

                if adjustment_item.get("update_line_snapshot") and adjustment_item.get("line_id"):
                    cursor.execute(
                        """
                        UPDATE Inventory_Count_Lines
                        SET Program_Qty_Snapshot = %s,
                            Counted_Qty = %s,
                            Difference_Qty = %s
                        WHERE Line_ID = %s
                        """,
                        (current_qty, target_qty, adjustment, adjustment_item["line_id"])
                    )

                applied_count += 1

            cursor.execute(
                """
                UPDATE Inventory_Count_Sessions
                SET Status = 'Applied',
                    Completed_At = COALESCE(Completed_At, NOW()),
                    Applied_At = NOW(),
                    Applied_By = %s
                WHERE Session_ID = %s
                """,
                (user_id, session_id)
            )
            conn.commit()
            return {
                "success": True,
                "applied_count": applied_count,
                "conflicts": [],
                "message": f"Inventory count applied. Adjusted batches: {applied_count}.",
            }

        except Exception as err:
            if conn:
                conn.rollback()
            logging.error(f"Error applying inventory count session: {err}", exc_info=True)
            return {"success": False, "applied_count": 0, "conflicts": [], "message": str(err)}
        finally:
            if cursor:
                cursor.close()
            if conn and conn.is_connected():
                conn.close()


    def get_session_conflicts(self, session_id: int) -> List[Dict[str, Any]]:
        """Returns list of batches that changed in live stock since snapshot was created."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT
                        l.Line_ID,
                        l.Batch_ID,
                        l.Program_Qty_Snapshot,
                        l.Counted_Qty,
                        l.Difference_Qty,
                        l.Line_Status,
                        b.Internal_Barcode,
                        b.Lot_Number,
                        b.Quantity_Current,
                        p.Product_ID,
                        p.Manuf_Cat_No,
                        p.Barcode AS Product_Barcode,
                        p.Product_Name,
                        p.Stock_Unit
                    FROM Inventory_Count_Lines l
                    JOIN Inventory_Batches b ON l.Batch_ID = b.Batch_ID
                    JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    WHERE l.Session_ID = %s
                      AND l.Batch_ID IS NOT NULL
                      AND b.Quantity_Current <> l.Program_Qty_Snapshot
                    ORDER BY l.Line_ID
                    """,
                    (session_id,)
                )
                rows = cursor.fetchall() or []
                conflicts = []
                for row in rows:
                    snapshot_qty = self._to_decimal(row["Program_Qty_Snapshot"])
                    current_qty = self._to_decimal(row["Quantity_Current"])
                    counted_qty = self._to_decimal(row["Counted_Qty"])
                    conflicts.append({
                        "Line_ID": row["Line_ID"],
                        "Batch_ID": row["Batch_ID"],
                        "Product_ID": row["Product_ID"],
                        "Product_Code": row.get("Manuf_Cat_No") or row.get("Product_Barcode") or row.get("Product_Code") or "",
                        "Product_Name": row.get("Product_Name") or "",
                        "Lot_Number": row.get("Lot_Number") or "",
                        "barcode": row.get("Internal_Barcode") or "",
                        "Stock_Unit": row.get("Stock_Unit") or "",
                        "snapshot_qty": snapshot_qty,
                        "current_qty": current_qty,
                        "counted_qty": counted_qty,
                        "difference_qty": counted_qty - snapshot_qty,
                        "intermediate_movement": current_qty - snapshot_qty,
                        "reason": "Stock changed after snapshot.",
                    })
                return conflicts
        except Exception as err:
            logging.error(f"Error checking session conflicts: {err}", exc_info=True)
            return []


    def export_session_to_excel(self, session_id, output_path) -> Dict:
        try:
            if not output_path:
                return {"success": False, "message": "Output path is required."}
            output_path = Path(output_path)
            engine = self._excel_writer_engine()
            if not engine:
                return {
                    "success": False,
                    "message": "Excel export requires xlsxwriter or openpyxl.",
                }

            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                session = self._fetch_session(cursor, session_id)
                if not session:
                    return {"success": False, "message": "Inventory count session not found."}

                lines = self.get_session_lines(session_id)
                summary = self.get_session_summary(session_id)

                cursor.execute(
                    """
                    SELECT
                        s.Scanned_Barcode,
                        s.Qty,
                        s.Scan_Status,
                        s.Scanned_At,
                        s.Scanned_By
                    FROM Inventory_Count_Scans s
                    WHERE s.Session_ID = %s
                    ORDER BY s.Scanned_At DESC
                    """,
                    (session_id,)
                )
                scans = cursor.fetchall()

            def excel_value(value):
                if isinstance(value, Decimal):
                    return float(value)
                return value

            quantity_columns = {
                "Program_Qty_Snapshot",
                "Counted_Qty",
                "Difference_Qty",
                "Qty",
            }

            def excel_line_value(column, value):
                if column in quantity_columns:
                    return self._quantity_to_int(value)
                return excel_value(value)

            summary_df = pd.DataFrame(
                [
                    {
                        "Session_ID": session.get("Session_ID"),
                        "Session_Name": session.get("Session_Name"),
                        "Status": session.get("Status"),
                        "Started_At": session.get("Started_At"),
                        "Applied_At": session.get("Applied_At"),
                        "OK count": summary.get("OK", 0),
                        "SHORT count": summary.get("SHORT", 0),
                        "EXCESS count": summary.get("EXCESS", 0),
                        "NOT_COUNTED count": summary.get("NOT_COUNTED", 0),
                        "UNKNOWN count": summary.get("UNKNOWN", 0),
                        "estimated variance value": excel_value(summary.get("Estimated_Variance_Value", 0)),
                    }
                ]
            )

            line_columns = [
                "Product_Name",
                "Internal_Barcode",
                "Lot_Number",
                "Expiry_Date",
                "Location_Name",
                "Program_Qty_Snapshot",
                "Counted_Qty",
                "Difference_Qty",
                "Line_Status",
                "Comment",
            ]
            lines_df = pd.DataFrame(
                [
                    {column: excel_line_value(column, line.get(column)) for column in line_columns}
                    for line in lines
                ],
                columns=line_columns,
            )

            scan_columns = ["Scanned_Barcode", "Qty", "Scan_Status", "Scanned_At", "Scanned_By"]
            scans_df = pd.DataFrame(
                [
                    {column: excel_line_value(column, scan.get(column)) for column in scan_columns}
                    for scan in scans
                ],
                columns=scan_columns,
            )
            with pd.ExcelWriter(output_path, engine=engine) as writer:
                summary_df.to_excel(writer, sheet_name="Résumé", index=False)
                lines_df.to_excel(writer, sheet_name="Lignes", index=False)
                scans_df.to_excel(writer, sheet_name="Scans", index=False)

            return {"success": True, "message": f"Exported inventory count to {output_path}."}
        except Exception as err:
            logging.error(f"Error exporting inventory count session: {err}", exc_info=True)
            return {"success": False, "message": str(err)}


