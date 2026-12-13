# database/reception_log_manager/_helpers.py

import logging
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple, Union

import mysql.connector

from ..inventory_batch_manager import InventoryBatchManager
from ..system_logger import log_methods


class ReceptionHelpersMixin:
    """Helpers de curseur, verrouillage, schéma, résolution d'emplacement et code-barres."""

    @staticmethod
    def _first_value(row):
        if row is None:
            return None
        if isinstance(row, dict):
            return next(iter(row.values()), None)
        return row[0]


    def _get_cursor(self, conn, dictionary: bool = False):
        """Open a buffered cursor with graceful fallback for mock connections in tests."""
        try:
            return conn.cursor(dictionary=dictionary, buffered=True) if dictionary else conn.cursor(buffered=True)
        except TypeError:
            return conn.cursor(dictionary=dictionary) if dictionary else conn.cursor()


    def _acquire_barcode_generation_lock(self, cursor, timeout=10):
        cursor.execute("SELECT GET_LOCK(%s, %s)", ("stocklam_inventory_barcode", timeout))
        rows = cursor.fetchall()
        row = rows[0] if isinstance(rows, (list, tuple)) and rows else cursor.fetchone()
        if self._first_value(row) != 1:
            raise RuntimeError("Impossible de verrouiller la génération du code-barres.")


    def _release_barcode_generation_lock(self, cursor):
        try:
            cursor.execute("SELECT RELEASE_LOCK(%s)", ("stocklam_inventory_barcode",))
            rows = cursor.fetchall()
            if not (isinstance(rows, (list, tuple)) and rows):
                cursor.fetchone()
        except Exception as e:
            logging.warning(f"Unable to release barcode generation lock: {e}")


    def _resolve_product_barcode(self, cursor, product_id: int) -> str:
        """Resolve the product's unique Master Data barcode, creating it once if missing."""
        from ..product_manager import ProductManager, ensure_non_unique_barcode_location_index

        ensure_non_unique_barcode_location_index(cursor)
        return ProductManager.ensure_product_barcode(cursor, product_id)


    def _allocate_reception_barcode(self, cursor, br_id, preferred_barcode=None, exclude_batch_id=None, po_id=None, product_id=None):
        if product_id is not None:
            return self._resolve_product_barcode(cursor, product_id)
        preferred_barcode = str(preferred_barcode).strip() if preferred_barcode else None
        if preferred_barcode and preferred_barcode != '---':
            return preferred_barcode
        return ""


    def _ensure_bon_discount_columns(self, cursor) -> bool:
        """التأكد من وجود أعمدة الخصم الإجمالي للبون في جدول Reception_Log."""
        try:
            cursor.execute("SHOW COLUMNS FROM Reception_Log LIKE 'Bon_Discount_Value'")
            if not cursor.fetchall():
                cursor.execute("ALTER TABLE Reception_Log ADD COLUMN Bon_Discount_Value DECIMAL(15, 2) DEFAULT 0.00")
            cursor.execute("SHOW COLUMNS FROM Reception_Log LIKE 'Bon_Discount_Type'")
            if not cursor.fetchall():
                cursor.execute("ALTER TABLE Reception_Log ADD COLUMN Bon_Discount_Type VARCHAR(10) DEFAULT '%'")
            return True
        except Exception as e:
            logging.debug(f"Could not ensure bon discount columns: {e}")
            return False


    def _ensure_ref_code_column(self, cursor) -> bool:
        """التأكد من وجود عمود المرجع المختار (Ref_Code) في جدول Inventory_Batches."""
        try:
            cursor.execute("SHOW COLUMNS FROM Inventory_Batches LIKE 'Ref_Code'")
            if not cursor.fetchall():
                cursor.execute("ALTER TABLE Inventory_Batches ADD COLUMN Ref_Code VARCHAR(100) NULL")
            return True
        except Exception:
            return False


    def _resolve_default_location_id(self, cursor) -> int:
        """Retourne le premier emplacement disponible ou crée un emplacement par défaut."""
        from ..location_manager import LocationManager

        return LocationManager.resolve_default_location_id(cursor)


    def is_barcode_exists_in_db(self, barcode):
        """التحقق مما إذا كان الباركود موجوداً في قاعدة البيانات"""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = "SELECT COUNT(*) FROM Inventory_Batches WHERE Internal_Barcode = %s"
                cursor.execute(query, (barcode,))
                count = cursor.fetchone()[0]
                return count > 0
        except Exception as e:
            logging.error(f"Error checking barcode existence: {e}")
            return True # نفترض وجوده لتجنب الأخطاء


