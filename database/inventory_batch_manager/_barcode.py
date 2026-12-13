# database/inventory_batch_manager/_barcode.py

import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import mysql.connector

from ..system_logger import log_methods


class BatchBarcodeMixin:
    """Gestion des codes-barres de lots (génération, préfixes, disponibilité)."""

    @staticmethod
    def get_barcode_prefix_for_br(br_id) -> str:
        """
        Return the reception barcode prefix scoped to one Bon de Réception (BR_ID).

        Example: BR_ID=15 -> 'BR15-' (barcodes: BR15-001, BR15-002, ...).
        """
        br_text = str(br_id or "").strip()
        if br_text and br_text != "0":
            return f"BR{br_text}-"
        return f"BR{datetime.now().strftime('%y')}-"


    @staticmethod
    def get_barcode_prefix_for_po(po_id):
        """
        Return the legacy reception barcode prefix.

        PO_ID already contains the two-digit year and the annual order number
        (example: 2618 for order 18 in 2026). Reception barcodes therefore use
        PO_ID + a zero-padded serial: 2618001, 2618002, ...
        """
        po_text = str(po_id or "").strip()
        if po_text and po_text != "0":
            return po_text
        return datetime.now().strftime('%y')


    @staticmethod
    def extract_smart_barcode_serial(barcode, prefix):
        barcode_text = str(barcode or "")
        prefix_text = str(prefix or "")
        if not prefix_text or not barcode_text.startswith(prefix_text):
            return None

        serial_text = barcode_text[len(prefix_text):]
        if not serial_text.isdigit():
            return None
        return int(serial_text)


    def get_next_smart_barcode(self, po_id):
        """Return the next legacy barcode for a purchase order: PO_ID + 001."""
        prefix = self.get_barcode_prefix_for_po(po_id)
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT Internal_Barcode FROM Inventory_Batches WHERE Internal_Barcode LIKE %s",
                    (f"{prefix}%",)
                )

                max_serial = 0
                for row in cursor.fetchall():
                    barcode = row[0] if row else None
                    serial = self.extract_smart_barcode_serial(barcode, prefix)
                    if serial is not None:
                        max_serial = max(max_serial, serial)

                next_serial = max_serial + 1
                next_barcode = self.generate_smart_barcode(prefix, next_serial)
                while self.is_barcode_exists_in_db(next_barcode):
                    next_serial += 1
                    next_barcode = self.generate_smart_barcode(prefix, next_serial)
                return next_barcode

        except Exception as e:
            logging.error(f"Error getting next barcode: {e}")
            return self.generate_smart_barcode(prefix, 1)


    def get_next_reception_barcode(self, br_id, po_id=None):
        """
        Return the next barcode scoped to one Bon de Réception: BR<BR_ID>-<NNN>.

        Uses BR_ID as the sole identifier prefix (independent of PO_ID) and checks
        Inventory_Batches globally so multiple receptions or locations never collide.
        """
        prefix = self.get_barcode_prefix_for_br(br_id)
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                if br_id:
                    cursor.execute(
                        """
                        SELECT Internal_Barcode
                        FROM Inventory_Batches
                        WHERE BR_ID = %s AND Internal_Barcode LIKE %s
                        """,
                        (br_id, f"{prefix}%")
                    )
                else:
                    cursor.execute(
                        """
                        SELECT Internal_Barcode
                        FROM Inventory_Batches
                        WHERE Internal_Barcode LIKE %s
                        """,
                        (f"{prefix}%",)
                    )

                max_serial = 0
                for row in cursor.fetchall():
                    barcode = row[0] if not isinstance(row, dict) else row.get("Internal_Barcode")
                    serial = self.extract_smart_barcode_serial(barcode, prefix)
                    if serial is not None:
                        max_serial = max(max_serial, serial)

                next_serial = max_serial + 1
                next_barcode = self.generate_smart_barcode(prefix, next_serial)
                while self.is_barcode_exists_in_db(next_barcode):
                    next_serial += 1
                    next_barcode = self.generate_smart_barcode(prefix, next_serial)
                return next_barcode

        except Exception as e:
            logging.error(f"Error getting next reception barcode: {e}")
            return self.generate_smart_barcode(prefix, 1)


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


    @staticmethod
    def generate_ean13_for_batch(batch_id: int) -> str:
        """
        Generates an EAN-13 barcode using prefix '200' + 9-digit Batch_ID + check digit.
        """
        prefix = "200"
        padded_id = str(batch_id).zfill(9)
        base = prefix + padded_id

        odds = sum(int(base[i]) for i in range(0, 12, 2))
        evens = sum(int(base[i]) for i in range(1, 12, 2))
        total = odds + (evens * 3)
        check_digit = (10 - (total % 10)) % 10

        return base + str(check_digit)


    def is_barcode_available(self, barcode: str, exclude_batch_id: Optional[int] = None) -> Tuple[bool, Optional[str]]:
        """
        Vérifie si le code-barres est libre et non assigné à un autre lot ou produit.
        """
        clean_code = str(barcode or '').strip()
        if not clean_code:
            return False, "Le code-barres ne peut pas être vide."

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                # 1. Vérifier Inventory_Batches
                query_batch = """
                    SELECT b.Batch_ID, b.Lot_Number, p.Product_Name, b.Quantity_Current
                    FROM Inventory_Batches b
                    JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    WHERE (b.Internal_Barcode = %s OR b.External_Barcode = %s)
                """
                params = [clean_code, clean_code]
                if exclude_batch_id:
                    query_batch += " AND b.Batch_ID != %s"
                    params.append(exclude_batch_id)
                query_batch += " LIMIT 1"
                cursor.execute(query_batch, tuple(params))
                match_batch = cursor.fetchone()
                if match_batch:
                    return False, f"Code-barres déjà utilisé par le lot '{match_batch['Lot_Number']}' du produit '{match_batch['Product_Name']}'."

                # 2. Vérifier Products_Master
                cursor.execute("SELECT Product_ID, Product_Name FROM Products_Master WHERE Barcode = %s LIMIT 1", (clean_code,))
                match_prod = cursor.fetchone()
                if match_prod:
                    return False, f"Code-barres déjà attribué au produit maître '{match_prod['Product_Name']}'."

                return True, None
        except Exception as e:
            logging.error(f"Error checking barcode availability: {e}")
            return False, f"Erreur lors de la vérification du code-barres: {e}"


    def generate_unique_barcode(self, prefix: str = "200") -> str:
        """
        Génère un code-barres EAN-13 interne unique, valide et garanti sans collision.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT COALESCE(MAX(Batch_ID), 0) FROM Inventory_Batches")
                row = cursor.fetchone()
                max_id = row[0] if row else 1000
        except Exception:
            max_id = 1000

        counter = max_id + 1
        for _ in range(10000):
            padded = str(counter).zfill(9)
            base = prefix[:3] + padded[-9:]
            odds = sum(int(base[i]) for i in range(0, 12, 2))
            evens = sum(int(base[i]) for i in range(1, 12, 2))
            total = odds + (evens * 3)
            check_digit = (10 - (total % 10)) % 10
            candidate = base + str(check_digit)

            is_avail, _ = self.is_barcode_available(candidate)
            if is_avail:
                return candidate
            counter += 1

        import time
        ts = str(int(time.time()))[-9:]
        base = prefix[:3] + ts
        odds = sum(int(base[i]) for i in range(0, 12, 2))
        evens = sum(int(base[i]) for i in range(1, 12, 2))
        total = odds + (evens * 3)
        check_digit = (10 - (total % 10)) % 10
        return base + str(check_digit)


    @staticmethod
    def generate_smart_barcode(prefix, item_serial):
        """
        توليد باركود يعتمد على المعرف (PO_ID) + تسلسل.
        مثال: PO 252, Item 1 -> 252001
        """
        try:
            serial_formatted = str(item_serial).zfill(3)
            return f"{prefix}{serial_formatted}"
        except:
            current_year = datetime.now().strftime('%y')
            return f"{current_year}{item_serial}"


