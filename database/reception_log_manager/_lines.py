# database/reception_log_manager/_lines.py

import logging
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple, Union

import mysql.connector

from ..inventory_batch_manager import InventoryBatchManager
from ..system_logger import log_methods


@log_methods("ReceptionLogManager")
class ReceptionLinesMixin:
    """Ajout/modification/suppression des lignes de réception et notes de lots."""

    def add_reception_line(self, line_data: Dict) -> Tuple[bool, str]:
        """إضافة سطر جديد (Batch) مع تسجيل PO_ID وحركة مخزنية."""
        conn = None
        cursor = None
        barcode_lock_acquired = False
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = self._get_cursor(conn)
            if not line_data.get('Location_ID'):
                line_data['Location_ID'] = self._resolve_default_location_id(cursor)
            self._acquire_barcode_generation_lock(cursor)
            barcode_lock_acquired = True

            # --- [FIX] تمت إضافة PO_ID في جملة INSERT ---
            query = """
                INSERT INTO Inventory_Batches 
                (BR_ID, PO_ID, Product_ID, Location_ID, Quantity_Initial, Quantity_Current, 
                 Unit_Price_Received, Tax_Rate_Percent, Discount_Percent, 
                 Selling_Price_HT, Selling_Price_HT_2, Selling_Price_HT_3, Selling_Price_HT_4, Selling_TVA_Percent,
                 Lot_Number, Expiry_Date, Reception_Note, Internal_Barcode, External_Barcode,
                 Status, Created_At)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'Available', NOW())
            """
            
            # التأكد من وجود قيمة لـ PO_ID (حتى لو كانت None)
            po_id_val = line_data.get('PO_ID')
            from ..product_manager import ProductManager
            split_pair = ProductManager.resolve_split_pair(cursor, line_data['Product_ID'])
            if split_pair:
                line_data['Product_ID'] = split_pair['int_id']
                barcode_to_save = split_pair['int_barcode'] or self._resolve_product_barcode(cursor, line_data['Product_ID'])
            else:
                barcode_to_save = self._resolve_product_barcode(cursor, line_data['Product_ID'])

            params = (
                line_data['BR_ID'],
                po_id_val,
                line_data['Product_ID'],
                line_data['Location_ID'],
                line_data['Quantity_Initial'],
                line_data['Quantity_Current'],
                line_data['Unit_Price_Received'],
                line_data.get('Tax_Rate_Percent', 0),
                line_data.get('Discount_Percent', 0),
                line_data.get('Selling_Price_HT', 0),
                line_data.get('Selling_Price_HT_2', 0),
                line_data.get('Selling_Price_HT_3', 0),
                line_data.get('Selling_Price_HT_4', 0),
                line_data.get('Selling_TVA_Percent', 0),
                line_data.get('Lot_Number'),
                line_data.get('Expiry_Date'),
                line_data.get('Batch_Note', ''),
                barcode_to_save,
                line_data.get('External_Barcode', ''),
            )
            cursor.execute(query, params)
            line_data['Internal_Barcode'] = barcode_to_save
            batch_id = cursor.lastrowid

            ext_batch_id = None
            if split_pair:
                ext_id = split_pair['ext_id']
                ext_barcode = split_pair['ext_barcode'] or self._resolve_product_barcode(cursor, ext_id)
                ext_query = """
                    INSERT INTO Inventory_Batches 
                    (BR_ID, PO_ID, Product_ID, Parent_Batch_ID, Location_ID, Quantity_Initial, Quantity_Current, 
                     Unit_Price_Received, Tax_Rate_Percent, Discount_Percent, 
                     Selling_Price_HT, Selling_Price_HT_2, Selling_Price_HT_3, Selling_Price_HT_4, Selling_TVA_Percent,
                     Lot_Number, Expiry_Date, Reception_Note, Internal_Barcode, External_Barcode,
                     Status, Created_At)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 0, 0, 0, 0, 0, 0, 0, 0, %s, %s, %s, %s, '', 'Available', NOW())
                """
                cursor.execute(
                    ext_query,
                    (
                        line_data['BR_ID'],
                        po_id_val,
                        ext_id,
                        batch_id,
                        line_data['Location_ID'],
                        line_data['Quantity_Initial'],
                        line_data['Quantity_Current'],
                        line_data.get('Lot_Number'),
                        line_data.get('Expiry_Date'),
                        line_data.get('Batch_Note', ''),
                        ext_barcode,
                    ),
                )
                ext_batch_id = cursor.lastrowid
                cursor.execute(
                    "UPDATE Products_Master SET Default_Selling_Price_HT = 0 WHERE Product_ID = %s",
                    (ext_id,),
                )

            ref_code = str(line_data.get('Ref_Code') or '').strip()
            if ref_code and self._ensure_ref_code_column(cursor):
                cursor.execute("UPDATE Inventory_Batches SET Ref_Code = %s WHERE Batch_ID = %s", (ref_code, batch_id))
                if ext_batch_id:
                    ext_ref = (split_pair.get('ext_ref') if split_pair else '') or ref_code
                    cursor.execute("UPDATE Inventory_Batches SET Ref_Code = %s WHERE Batch_ID = %s", (ext_ref, ext_batch_id))

            color_finish = str(line_data.get('Color_Finish') or '').strip()
            if color_finish:
                cursor.execute(
                    "UPDATE Products_Master SET Color_Finish = %s WHERE Product_ID = %s",
                    (color_finish, line_data['Product_ID'])
                )
                try:
                    cursor.execute(
                        "INSERT IGNORE INTO Product_Colors (Color_Name, Color_Code, Description, Is_Active) VALUES (%s, '#CBD5E1', 'Ajouté via Réception', TRUE)",
                        (color_finish,)
                    )
                except Exception:
                    pass

            sell_price_val = float(line_data.get('Selling_Price_HT') or 0.0)
            if sell_price_val > 0:
                cursor.execute(
                    "UPDATE Products_Master SET Default_Selling_Price_HT = %s WHERE Product_ID = %s",
                    (Decimal(str(sell_price_val)), line_data['Product_ID'])
                )

            # 2. تسجيل الحركة
            self.stock_movement_log.create_movement_log(
                product_id=line_data['Product_ID'],
                movement_type='Purchase_Receive',
                qty_change=Decimal(str(line_data['Quantity_Initial'])),
                unit_used='Unit',
                batch_id=batch_id,
                user_id=line_data.get('Created_By'),
                notes=f"Ajout ligne BR #{line_data['BR_ID']} (PO #{po_id_val})",
                external_cursor=cursor
            )
            if ext_batch_id and split_pair:
                self.stock_movement_log.create_movement_log(
                    product_id=split_pair['ext_id'],
                    movement_type='Purchase_Receive',
                    qty_change=Decimal(str(line_data['Quantity_Initial'])),
                    unit_used='Unit',
                    batch_id=ext_batch_id,
                    user_id=line_data.get('Created_By'),
                    notes=f"Ajout ligne BR SPLITE EXT #{line_data['BR_ID']} (PO #{po_id_val})",
                    external_cursor=cursor,
                )

            conn.commit()
            self._release_barcode_generation_lock(cursor)
            barcode_lock_acquired = False
            return True, "Ajouté avec succès."
        except Exception as e:
            if conn: conn.rollback()
            logging.error(f"Error adding line: {e}")
            return False, str(e)
        finally:
            if cursor and barcode_lock_acquired:
                self._release_barcode_generation_lock(cursor)
            if conn: conn.close()


    def update_reception_line(self, batch_id: int, line_data: Dict) -> Tuple[bool, str]:
        """تحديث سطر موجود (تعديل الكمية أو السعر)."""
        conn = None
        cursor = None
        barcode_lock_acquired = False
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = self._get_cursor(conn, dictionary=True)
            self._acquire_barcode_generation_lock(cursor)
            barcode_lock_acquired = True

            # 1. جلب البيانات القديمة لحساب الفرق
            cursor.execute("""
                SELECT Product_ID, Quantity_Initial, Quantity_Current, Internal_Barcode, Location_ID, Lot_Number, BR_ID
                FROM Inventory_Batches
                WHERE Batch_ID = %s
                """, (batch_id,))
            old_data = cursor.fetchone()
            if not old_data:
                return False, "Lot introuvable."

            old_qty = float(old_data['Quantity_Initial'])
            new_qty = float(line_data['Quantity_Initial'])
            diff = new_qty - old_qty
            
            # تحديث Current بناءً على الفرق (مع مراعاة الاستهلاك)
            new_current = float(old_data['Quantity_Current']) + diff
            if new_current < 0:
                return False, "Impossible: Stock consommé."

            from ..product_manager import ProductManager
            split_pair = ProductManager.resolve_split_pair(cursor, line_data['Product_ID'])
            if split_pair:
                line_data['Product_ID'] = split_pair['int_id']
                barcode_to_save = split_pair['int_barcode'] or self._resolve_product_barcode(cursor, line_data['Product_ID'])
            else:
                barcode_to_save = self._resolve_product_barcode(cursor, line_data['Product_ID'])

            # 2. تحديث الباتش
            if not line_data.get('Location_ID'):
                line_data['Location_ID'] = old_data.get('Location_ID') or self._resolve_default_location_id(cursor)
            query = """
                UPDATE Inventory_Batches 
                SET Product_ID=%s, Location_ID=%s, Quantity_Initial=%s, Quantity_Current=%s,
                    Unit_Price_Received=%s, Tax_Rate_Percent=%s, Discount_Percent=%s,
                    Selling_Price_HT=%s, Selling_Price_HT_2=%s, Selling_Price_HT_3=%s, Selling_Price_HT_4=%s, Selling_TVA_Percent=%s,
                    Lot_Number=%s, Expiry_Date=%s, Reception_Note=%s, External_Barcode=%s, Internal_Barcode=%s
                WHERE Batch_ID=%s
            """
            params = (
                line_data['Product_ID'], line_data['Location_ID'], new_qty, new_current,
                line_data['Unit_Price_Received'], line_data.get('Tax_Rate_Percent', 0),
                line_data.get('Discount_Percent', 0), 
                line_data.get('Selling_Price_HT', 0), 
                line_data.get('Selling_Price_HT_2', 0), 
                line_data.get('Selling_Price_HT_3', 0), 
                line_data.get('Selling_Price_HT_4', 0), 
                line_data.get('Selling_TVA_Percent', 0),
                line_data.get('Lot_Number'),
                line_data.get('Expiry_Date'), line_data.get('Batch_Note', ''),
                line_data.get('External_Barcode', ''),
                barcode_to_save,
                batch_id
            )
            cursor.execute(query, params)
            line_data['Internal_Barcode'] = barcode_to_save

            ref_code = str(line_data.get('Ref_Code') or '').strip()
            if 'Ref_Code' in line_data and self._ensure_ref_code_column(cursor):
                cursor.execute(
                    "UPDATE Inventory_Batches SET Ref_Code = %s WHERE Batch_ID = %s",
                    (ref_code or None, batch_id)
                )

            color_finish = str(line_data.get('Color_Finish') or '').strip()
            if color_finish:
                cursor.execute(
                    "UPDATE Products_Master SET Color_Finish = %s WHERE Product_ID = %s",
                    (color_finish, line_data['Product_ID'])
                )
                try:
                    cursor.execute(
                        "INSERT IGNORE INTO Product_Colors (Color_Name, Color_Code, Description, Is_Active) VALUES (%s, '#CBD5E1', 'Ajouté via Réception', TRUE)",
                        (color_finish,)
                    )
                except Exception:
                    pass

            sell_price_val = float(line_data.get('Selling_Price_HT') or 0.0)
            if sell_price_val > 0:
                cursor.execute(
                    "UPDATE Products_Master SET Default_Selling_Price_HT = %s WHERE Product_ID = %s",
                    (Decimal(str(sell_price_val)), line_data['Product_ID'])
                )

            # 3. تسجيل حركة التعديل (إذا تغيرت الكمية)
            if abs(diff) > 0.0001:
                self.stock_movement_log.create_movement_log(
                    product_id=line_data['Product_ID'],
                    movement_type='Adjustment', # أو Purchase_Receive
                    qty_change=Decimal(str(diff)),
                    unit_used='Unit',
                    batch_id=batch_id,
                    user_id=line_data.get('Created_By'),
                    notes=f"Correction BR #{line_data['BR_ID']}",
                    external_cursor=cursor
                )

            if split_pair:
                ext_pid = split_pair['ext_id']
                ext_barcode = split_pair['ext_barcode'] or self._resolve_product_barcode(cursor, ext_pid)
                cursor.execute(
                    """
                    SELECT Batch_ID, Quantity_Initial, Quantity_Current
                    FROM Inventory_Batches
                    WHERE Parent_Batch_ID = %s AND Product_ID = %s
                    LIMIT 1
                    """,
                    (batch_id, ext_pid),
                )
                comp_row = cursor.fetchone()
                if not comp_row:
                    cursor.execute(
                        """
                        SELECT Batch_ID, Quantity_Initial, Quantity_Current
                        FROM Inventory_Batches
                        WHERE BR_ID = %s AND Product_ID = %s AND COALESCE(Lot_Number, '') = COALESCE(%s, '') AND Batch_ID <> %s
                        LIMIT 1
                        """,
                        (old_data.get('BR_ID') or line_data['BR_ID'], ext_pid, old_data.get('Lot_Number'), batch_id),
                    )
                    comp_row = cursor.fetchone()
                if comp_row:
                    comp_bid = comp_row['Batch_ID']
                    comp_curr = max(0.0, float(comp_row['Quantity_Current']) + diff)
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Product_ID = %s, Location_ID = %s, Quantity_Initial = %s, Quantity_Current = %s,
                            Unit_Price_Received = 0, Tax_Rate_Percent = 0, Discount_Percent = 0,
                            Selling_Price_HT = 0, Selling_Price_HT_2 = 0, Selling_Price_HT_3 = 0, Selling_Price_HT_4 = 0, Selling_TVA_Percent = 0,
                            Lot_Number = %s, Expiry_Date = %s, Reception_Note = %s, Internal_Barcode = %s
                        WHERE Batch_ID = %s
                        """,
                        (
                            ext_pid, line_data['Location_ID'], new_qty, comp_curr,
                            line_data.get('Lot_Number'), line_data.get('Expiry_Date'),
                            line_data.get('Batch_Note', ''), ext_barcode, comp_bid,
                        ),
                    )
                    if abs(diff) > 0.0001:
                        self.stock_movement_log.create_movement_log(
                            product_id=ext_pid,
                            movement_type='Adjustment',
                            qty_change=Decimal(str(diff)),
                            unit_used='Unit',
                            batch_id=comp_bid,
                            user_id=line_data.get('Created_By'),
                            notes=f"Correction BR SPLITE EXT #{line_data['BR_ID']}",
                            external_cursor=cursor,
                        )

            conn.commit()
            self._release_barcode_generation_lock(cursor)
            barcode_lock_acquired = False
            return True, "Mis à jour avec succès."
        except Exception as e:
            if conn: conn.rollback()
            logging.error(f"Error updating line: {e}")
            return False, str(e)
        finally:
            if cursor and barcode_lock_acquired:
                self._release_barcode_generation_lock(cursor)
            if conn: conn.close()


    def delete_reception_line(self, batch_id: int) -> Tuple[bool, str]:
        """حذف سطر (باتش) بالكامل."""
        conn = None
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = self._get_cursor(conn)
            # التحقق من الاستهلاك
            cursor.execute(
                "SELECT Quantity_Initial, Quantity_Current, Product_ID, BR_ID, Lot_Number, Location_ID FROM Inventory_Batches WHERE Batch_ID = %s",
                (batch_id,),
            )
            row = cursor.fetchone() # returns tuple in raw cursor
            if not row:
                conn.rollback()
                return False, "Introuvable"
            
            # row[0] -> Initial, row[1] -> Current
            if row[1] < row[0]:
                conn.rollback()
                return False, "Impossible de supprimer : Article déjà consommé."

            from ..product_manager import ProductManager
            comp_bid = None
            split_pair = ProductManager.resolve_split_pair(cursor, row[2]) if len(row) > 2 and row[2] else None
            if split_pair:
                partner_pid = split_pair['ext_id'] if int(row[2]) == split_pair['int_id'] else split_pair['int_id']
                cursor.execute(
                    "SELECT Batch_ID FROM Inventory_Batches WHERE Parent_Batch_ID = %s AND Product_ID = %s LIMIT 1",
                    (batch_id, partner_pid),
                )
                c_row = cursor.fetchone()
                if not c_row:
                    cursor.execute(
                        """
                        SELECT Batch_ID FROM Inventory_Batches
                        WHERE BR_ID = %s AND Product_ID = %s AND COALESCE(Lot_Number, '') = COALESCE(%s, '') AND Batch_ID <> %s
                        LIMIT 1
                        """,
                        (row[3], partner_pid, row[4], batch_id),
                    )
                    c_row = cursor.fetchone()
                if c_row:
                    comp_bid = c_row[0]

            # الحذف
            if comp_bid:
                cursor.execute("DELETE FROM Stock_Movement_Log WHERE Batch_ID = %s", (comp_bid,))
                cursor.execute("DELETE FROM Inventory_Batches WHERE Batch_ID = %s", (comp_bid,))
            cursor.execute("DELETE FROM Stock_Movement_Log WHERE Batch_ID = %s", (batch_id,))
            cursor.execute("DELETE FROM Inventory_Batches WHERE Batch_ID = %s", (batch_id,))
            
            conn.commit()
            return True, "Supprimé avec succès."
        except Exception as e:
            if conn: conn.rollback()
            logging.error(f"Error deleting line: {e}")
            return False, str(e)
        finally:
            if conn: conn.close()


    def update_variance_note(self, br_id, note):
        """تحديث ملاحظة الشكوى (Variance Note) في رأس الاستلام."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE Reception_Log SET Variance_Notes = %s WHERE BR_ID = %s",
                    (note, br_id)
                )
                conn.commit()
                return True
        except Exception as e:
            logging.error(f"Error updating variance note: {e}")
            return False


    def update_batch_note(self, batch_id, note):
        """تحديث ملاحظة منتج محدد (Reception_Note) في جدول الدفعات."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE Inventory_Batches SET Reception_Note = %s WHERE Batch_ID = %s",
                    (note, batch_id)
                )
                conn.commit()
                return True
        except Exception as e:
            logging.error(f"Error updating batch note: {e}")
            return False


