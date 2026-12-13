# database/inventory_count_manager/_base.py

import importlib.util
import logging
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional

import mysql.connector
import pandas as pd

from ..base.schema_initializer import INDEX_QUERIES, SCHEMA_QUERIES
from ..system_logger import log_methods


class CountBaseMixin:
    """Helpers de normalisation, gestion de schéma et requêtes internes de base."""

    VALID_SCOPE_TYPES = {"ALL", "LOCATION", "FAMILY", "PRODUCT"}
    OPEN_STATUSES = {"Counting", "Review"}
    FINAL_STATUSES = {"Applied", "Cancelled"}

    @staticmethod
    def _normalize_barcode(barcode) -> str:
        return str(barcode or "").strip()


    @staticmethod
    def _to_decimal(value, default="0") -> Decimal:
        if value is None:
            value = default
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError):
            return Decimal(default)


    @staticmethod
    def _line_status(snapshot_qty, counted_qty) -> str:
        difference = CountBaseMixin._to_decimal(counted_qty) - CountBaseMixin._to_decimal(snapshot_qty)
        if difference == 0:
            return "OK"
        if difference < 0:
            return "SHORT"
        return "EXCESS"


    @staticmethod
    def _difference(snapshot_qty, counted_qty) -> Decimal:
        return CountBaseMixin._to_decimal(counted_qty) - CountBaseMixin._to_decimal(snapshot_qty)


    @staticmethod
    def _quantity_to_int(value) -> int:
        return int(CountBaseMixin._to_decimal(value).to_integral_value(rounding=ROUND_HALF_UP))


    @staticmethod
    def _can_apply_status(status) -> bool:
        return status in CountBaseMixin.OPEN_STATUSES


    @staticmethod
    def _excel_writer_engine() -> Optional[str]:
        if importlib.util.find_spec("xlsxwriter"):
            return "xlsxwriter"
        if importlib.util.find_spec("openpyxl"):
            return "openpyxl"
        return None


    def _ensure_schema(self):
        if type(self)._schema_checked:
            return

        schema_queries = [query for query in SCHEMA_QUERIES if "Inventory_Count_" in query]
        index_queries = [query for query in INDEX_QUERIES if "Inventory_Count_" in query]

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                for query in schema_queries:
                    try:
                        cursor.execute(query)
                        while cursor.nextset():
                            pass
                    except mysql.connector.Error as err:
                        if err.errno not in (1060, 1061, 1826):
                            raise

                for query in index_queries:
                    try:
                        cursor.execute(query)
                        while cursor.nextset():
                            pass
                    except mysql.connector.Error as err:
                        if err.errno != 1061:
                            raise

            type(self)._schema_checked = True
        except mysql.connector.Error as err:
            logging.error(f"Error ensuring inventory count schema: {err}", exc_info=True)


    def _fetch_session(self, cursor, session_id) -> Optional[Dict]:
        cursor.execute(
            """
            SELECT *
            FROM Inventory_Count_Sessions
            WHERE Session_ID = %s
            """,
            (session_id,)
        )
        return cursor.fetchone()


    def _fetch_count_line_by_barcode(self, cursor, session_id, barcode) -> Optional[Dict]:
        cursor.execute(
            """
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
            WHERE l.Session_ID = %s
              AND l.Batch_ID IS NOT NULL
              AND (
                    l.Internal_Barcode = %s OR
                    b.External_Barcode = %s OR
                    FIND_IN_SET(%s, REPLACE(p.Barcode, ' ', '')) > 0 OR
                    p.Manuf_Cat_No = %s
              )
            ORDER BY
                CASE 
                    WHEN l.Internal_Barcode = %s THEN 0
                    WHEN b.External_Barcode = %s THEN 1
                    WHEN FIND_IN_SET(%s, REPLACE(p.Barcode, ' ', '')) > 0 THEN 2
                    WHEN p.Manuf_Cat_No = %s THEN 3
                    ELSE 4
                END,
                b.Expiry_Date ASC,
                b.Batch_ID ASC
            LIMIT 1
            """,
            (session_id, barcode, barcode, barcode, barcode, barcode, barcode, barcode, barcode)
        )
        return cursor.fetchone()


    def _refresh_line_status(self, cursor, line_id) -> Optional[Dict]:
        cursor.execute(
            """
            SELECT Line_ID, Program_Qty_Snapshot, Counted_Qty
            FROM Inventory_Count_Lines
            WHERE Line_ID = %s
            """,
            (line_id,)
        )
        line = cursor.fetchone()
        if not line:
            return None

        difference = self._difference(line["Program_Qty_Snapshot"], line["Counted_Qty"])
        status = self._line_status(line["Program_Qty_Snapshot"], line["Counted_Qty"])
        cursor.execute(
            """
            UPDATE Inventory_Count_Lines
            SET Difference_Qty = %s,
                Line_Status = %s
            WHERE Line_ID = %s
            """,
            (difference, status, line_id)
        )
        line["Difference_Qty"] = difference
        line["Line_Status"] = status
        return line


