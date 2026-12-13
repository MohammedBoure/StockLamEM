# database/external_transfer_manager/_outbound.py

import logging
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import mysql.connector

from ..system_logger import log_methods


@log_methods("ExternalTransferManager")
class TransferOutboundMixin:
    """Validation, annulation, suppression et synchronisation des bons de transfert (BL)."""

    def finalize_transfer(self, transfer_id: int, user_id: int) -> Tuple[bool, str]:
        """
        إتمام العملية: خصم المخزون وتسجيل الحركات.
        """
        conn = None
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = conn.cursor(dictionary=True)

            # 1. جلب معلومات التحويل
            cursor.execute("SELECT * FROM External_Transfer_Log WHERE Transfer_ID = %s", (transfer_id,))
            transfer = cursor.fetchone()
            if not transfer: return False, "Transfert introuvable."
            if transfer['Status'] == 'Completed': return False, "Déjà complété."

            partner_id = transfer['Partner_ID']
            # جلب اسم العميل/الشريك للملاحظات
            cursor.execute("SELECT Client_Name FROM Clients WHERE Client_ID = %s", (partner_id,))
            c_row = cursor.fetchone()
            if c_row and c_row.get('Client_Name'):
                partner_name = c_row['Client_Name']
            else:
                cursor.execute("SELECT Partner_Name FROM External_Partners WHERE Partner_ID = %s", (partner_id,))
                p_row = cursor.fetchone()
                partner_name = p_row['Partner_Name'] if p_row else f"Client #{partner_id}"

            # 2. جلب التفاصيل
            cursor.execute("SELECT * FROM External_Transfer_Details WHERE Transfer_ID = %s", (transfer_id,))
            details = cursor.fetchall()

            if not details:
                return False, "Aucun article dans le transfert."

            # 3. معالجة كل سطر
            total_amount = 0.0

            for item in details:
                batch_id = item['Batch_ID']
                qty_needed = float(item['Qty_Transferred'])

                # أ. التحقق من توفر المخزون (وقفل السطر)
                cursor.execute("SELECT Quantity_Current, Product_ID FROM Inventory_Batches WHERE Batch_ID = %s FOR UPDATE", (batch_id,))
                batch = cursor.fetchone()

                if not batch:
                    conn.rollback()
                    return False, f"Lot ID {batch_id} introuvable."

                current_qty = float(batch['Quantity_Current'])

                if current_qty < qty_needed:
                    conn.rollback()
                    return False, f"Stock insuffisant pour le lot {batch_id}. Disponible: {current_qty}, Demandé: {qty_needed}."

                # ب. خصم الكمية
                new_qty = current_qty - qty_needed
                cursor.execute("UPDATE Inventory_Batches SET Quantity_Current = %s WHERE Batch_ID = %s", (new_qty, batch_id))

                # ج. تسجيل حركة المخزون (External_Transfer)
                # ملاحظة: Qty_Change بالسالب لأنها خروج
                self.movement_manager.create_movement_log(
                    product_id=item['Product_ID'],
                    movement_type='External_Transfer',
                    qty_change=Decimal(str(-qty_needed)),
                    unit_used='Unit', # أو جلب الوحدة من المنتج
                    batch_id=batch_id,
                    user_id=user_id,
                    notes=f"Vers: {partner_name} (ID: {transfer_id})",
                    external_cursor=cursor
                )

                total_amount += float(item['Line_Total'])

            # 4. تحديث حالة التحويل إلى مكتمل
            cursor.execute("""
                UPDATE External_Transfer_Log
                SET Status = 'Completed', Total_Amount = %s
                WHERE Transfer_ID = %s
            """, (total_amount, transfer_id))

            conn.commit()
            return True, "Transfert validé et stock mis à jour."

        except Exception as e:
            if conn: conn.rollback()
            logging.error(f"Finalize Transfer Error: {e}")
            return False, f"Erreur technique: {str(e)}"
        finally:
            if conn: conn.close()

    def cancel_transfer(self, transfer_id: int) -> bool:
        """إلغاء التحويل (فقط إذا كان مسودة)."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("UPDATE External_Transfer_Log SET Status = 'Cancelled' WHERE Transfer_ID = %s AND Status = 'Draft'", (transfer_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            logging.error(f"Error cancelling transfer: {e}")
            return False

    # --------------------------------------------------------------------------
    #  Helper: FIFO Batch Allocation (Allocateur Automatique)
    # --------------------------------------------------------------------------

    def finalize_transfer_with_stock_logic(self, transfer_id: int, user_id: int, new_items: List[Dict]) -> Tuple[bool, str]:
        """
        الدالة السحرية: تقارن بين المخزون الحالي في الوثيقة والطلب الجديد.
        1. إذا كانت الوثيقة جديدة: تخصم الكمية كاملة.
        2. إذا كانت تعديل: تحسب الفرق وتعدل المخزون صعوداً أو نزولاً.
        """
        conn = None
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = conn.cursor(dictionary=True)

            # 1. جلب البيانات القديمة للوثيقة (إن وجدت)
            cursor.execute("SELECT Status FROM External_Transfer_Log WHERE Transfer_ID = %s", (transfer_id,))
            old_status = cursor.fetchone()

            # جلب تفاصيل السطور القديمة المخزنة حالياً في قاعدة البيانات
            cursor.execute("SELECT Batch_ID, Qty_Transferred FROM External_Transfer_Details WHERE Transfer_ID = %s", (transfer_id,))
            old_details = {item['Batch_ID']: float(item['Qty_Transferred']) for item in cursor.fetchall()}

            # 2. إرجاع الكميات القديمة للمخزون مؤقتاً (لإعادة الحساب من الصفر)
            for b_id, q_old in old_details.items():
                cursor.execute("UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + %s WHERE Batch_ID = %s", (q_old, b_id))

            # 3. معالجة السطور الجديدة والتحقق من التوفر
            total_amount = 0.0
            # حذف التفاصيل القديمة من الجدول الوسيط لإعادة إدخال الجديدة
            cursor.execute("DELETE FROM External_Transfer_Details WHERE Transfer_ID = %s", (transfer_id,))

            for item in new_items:
                b_id = item['batch_id']
                qty_needed = float(item['qty'])
                price = float(item['price'])
                line_total = qty_needed * price
                total_amount += line_total

                # التحقق من المخزون بعد الإرجاع المؤقت
                cursor.execute("SELECT Quantity_Current, Product_ID FROM Inventory_Batches WHERE Batch_ID = %s FOR UPDATE", (b_id,))
                batch = cursor.fetchone()

                if not batch or float(batch['Quantity_Current']) < qty_needed:
                    conn.rollback()
                    return False, f"Stock insuffisant pour le lot {b_id}. Max: {batch['Quantity_Current'] if batch else 0}"

                # خصم الكمية الجديدة
                cursor.execute("UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current - %s WHERE Batch_ID = %s", (qty_needed, b_id))

                # إدخال السطر الجديد في التفاصيل
                query_detail = """
                    INSERT INTO External_Transfer_Details
                    (Transfer_ID, Product_ID, Batch_ID, Qty_Transferred, Unit_Price, Line_Total, Line_Note)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                """
                cursor.execute(query_detail, (transfer_id, item['product_id'], b_id, qty_needed, price, line_total, item['note']))

                # تسجيل الحركة في الـ Log (اختياري: يمكن تحسينه ليسجل "تعديل" بدلاً من خروج جديد)
                self.movement_manager.create_movement_log(
                    product_id=item['product_id'], movement_type='External_Transfer',
                    qty_change=Decimal(str(-qty_needed)), unit_used='Unit',
                    batch_id=b_id, user_id=user_id, notes=f"Facture #{transfer_id} (Sync Stock)",
                    external_cursor=cursor
                )

            # 4. تحديث الرأس والحالة
            cursor.execute("""
                UPDATE External_Transfer_Log
                SET Status = 'Completed', Total_Amount = %s
                WHERE Transfer_ID = %s
            """, (total_amount, transfer_id))

            conn.commit()
            return True, "Success"

        except Exception as e:
            if conn: conn.rollback()
            return False, str(e)
        finally:
            if conn: conn.close()

    def delete_transfer_and_restore_stock(self, transfer_id: int):
        """حذف الوثيقة وإرجاع المخزون مع تسجيل الحركة في السجل"""
        conn = None
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = conn.cursor(dictionary=True)

            # 1. جلب معلومات الوثيقة لمعرفة نوعها
            cursor.execute("SELECT Transfer_Type FROM External_Transfer_Log WHERE Transfer_ID = %s", (transfer_id,))
            transfer_row = cursor.fetchone()
            if not transfer_row:
                return False, "Transfert introuvable."
            transfer_type = transfer_row['Transfer_Type'] or 'Outbound'

            # 2. جلب السطور لاستعادة المخزون ومعرفة المستخدم
            cursor.execute("SELECT Product_ID, Batch_ID, Qty_Transferred FROM External_Transfer_Details WHERE Transfer_ID = %s", (transfer_id,))
            items = cursor.fetchall()

            for item in items:
                if transfer_type == 'Return':
                    # إلغاء إرجاع: نخصم من المخزون
                    cursor.execute("UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current - %s WHERE Batch_ID = %s",
                                (item['Qty_Transferred'], item['Batch_ID']))
                    mov_note = f"Annulation de retour suite à suppression BR #{transfer_id}"
                    qty_c = Decimal(str(-item['Qty_Transferred']))
                else:
                    # إلغاء إرسال: نرجع للمخزون
                    cursor.execute("UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + %s WHERE Batch_ID = %s",
                                (item['Qty_Transferred'], item['Batch_ID']))
                    mov_note = f"Restoration suite à suppression BL #{transfer_id}"
                    qty_c = Decimal(str(item['Qty_Transferred']))

                # تسجيل حركة استعادة في السجل
                self.movement_manager.create_movement_log(
                    product_id=item['Product_ID'],
                    movement_type='Transfer_Return' if transfer_type == 'Return' else 'External_Transfer',
                    qty_change=qty_c, unit_used='Unit',
                    batch_id=item['Batch_ID'], user_id=None,
                    notes=mov_note,
                    external_cursor=cursor
                )

            # 3. حذف الفاتورة
            cursor.execute("DELETE FROM External_Transfer_Log WHERE Transfer_ID = %s", (transfer_id,))

            conn.commit()
            return True, "Supprimé et stock restauré."
        except Exception as e:
            if conn: conn.rollback()
            return False, str(e)
        finally:
            if conn: conn.close()

    def save_and_sync_stock(self, transfer_id, partner_id, new_items, user_id):
        """
        الدالة الذكية لـ BL (Delta Logic):
        تحسب الفرق بين الكمية القديمة والجديدة وتعدل المخزون وتحدث الحالة تلقائياً.
        """
        conn = None
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = conn.cursor(dictionary=True)

            # 1. جلب اسم العميل/الشريك للملاحظات
            cursor.execute("SELECT Client_Name FROM Clients WHERE Client_ID = %s", (partner_id,))
            c_row = cursor.fetchone()
            if c_row and c_row.get('Client_Name'):
                partner_name = c_row['Client_Name']
            else:
                cursor.execute("SELECT Partner_Name FROM External_Partners WHERE Partner_ID = %s", (partner_id,))
                partner_row = cursor.fetchone()
                partner_name = partner_row['Partner_Name'] if partner_row else f"Client #{partner_id}"

            # 2. إعداد وتحضير البيانات القديمة
            old_items_dict = {}
            if transfer_id:
                cursor.execute("SELECT Detail_ID, Product_ID, Batch_ID, Qty_Transferred, Unit_Price, Line_Note FROM External_Transfer_Details WHERE Transfer_ID = %s", (transfer_id,))
                for row in cursor.fetchall():
                    old_items_dict[row['Batch_ID']] = row

                # تحديث رأس الوثيقة
                cursor.execute("UPDATE External_Transfer_Log SET Partner_ID = %s WHERE Transfer_ID = %s", (partner_id, transfer_id))
            else:
                cursor.execute("INSERT INTO External_Transfer_Log (Partner_ID, Status, Created_By, Transaction_Date) VALUES (%s, 'Draft', %s, NOW())", (partner_id, user_id))
                transfer_id = cursor.lastrowid

            grand_total = 0.0
            new_batch_ids = [int(item['batch_id']) for item in new_items]

            # 3. معالجة المنتجات التي تم حذفها من الفاتورة المعدلة (إرجاع كلي للمخزن وإعادة تنشيط الباتش)
            for old_batch_id, old_data in old_items_dict.items():
                if old_batch_id not in new_batch_ids:
                    qty_to_restore = float(old_data['Qty_Transferred'])
                    # إرجاع للمخزون وتحويل الحالة إلى Available في حال كانت Depleted
                    cursor.execute("""
                        UPDATE Inventory_Batches
                        SET Quantity_Current = Quantity_Current + %s,
                            Status = CASE WHEN Status = 'Depleted' THEN 'Available' ELSE Status END
                        WHERE Batch_ID = %s
                    """, (qty_to_restore, old_batch_id))

                    # تسجيل حركة إرجاع
                    self.movement_manager.create_movement_log(
                        product_id=old_data['Product_ID'], movement_type='Adjustment',
                        qty_change=Decimal(str(qty_to_restore)), unit_used='Unit',
                        batch_id=old_batch_id, user_id=user_id,
                        notes=f"Article retiré suite modification BL #{transfer_id}",
                        external_cursor=cursor
                    )
                    # حذف السطر
                    cursor.execute("DELETE FROM External_Transfer_Details WHERE Detail_ID = %s", (old_data['Detail_ID'],))

            # 4. معالجة المنتجات الجديدة والمعدلة
            for item in new_items:
                b_id = int(item['batch_id'])
                p_id = int(item['product_id'])
                new_qty = float(item['qty'])
                price = float(item['price'])
                line_total = new_qty * price
                grand_total += line_total
                note = item.get('note', '')

                if b_id in old_items_dict:
                    # ====== منتج موجود مسبقاً (تحديث الكمية والفرق) ======
                    old_data = old_items_dict[b_id]
                    old_qty = float(old_data['Qty_Transferred'])
                    delta_qty = new_qty - old_qty  # حساب الفرق

                    if abs(delta_qty) > 0.0001: # إذا تغيرت الكمية فعلاً
                        # التأكد من المخزون إذا كنا سنسحب المزيد
                        if delta_qty > 0:
                            cursor.execute("SELECT Quantity_Current FROM Inventory_Batches WHERE Batch_ID = %s FOR UPDATE", (b_id,))
                            res = cursor.fetchone()
                            if not res or float(res['Quantity_Current']) < delta_qty:
                                conn.rollback()
                                return False, f"Stock insuffisant pour le lot {b_id}."

                        # تحديث المخزون (بالفرق) وتحديث الحالة تلقائياً صعوداً أو نزولاً
                        cursor.execute("""
                            UPDATE Inventory_Batches
                            SET Quantity_Current = Quantity_Current - %s,
                                Status = CASE
                                    WHEN (Quantity_Current - %s) <= 0 THEN 'Depleted'
                                    WHEN (Quantity_Current - %s) > 0 AND Status = 'Depleted' THEN 'Available'
                                    ELSE Status
                                END
                            WHERE Batch_ID = %s
                        """, (delta_qty, delta_qty, delta_qty, b_id))

                        # تحديد نوع الحركة بناءً على التغيير (+ أو -)
                        mov_type = 'External_Transfer'
                        mov_note = f"Ajout suppl. BL #{transfer_id}" if delta_qty > 0 else f"Retour partiel BL #{transfer_id}"

                        self.movement_manager.create_movement_log(
                            product_id=p_id, movement_type=mov_type,
                            qty_change=Decimal(str(-delta_qty)), unit_used='Unit',
                            batch_id=b_id, user_id=user_id,
                            notes=mov_note, external_cursor=cursor
                        )

                    # تحديث السطر في تفاصيل الفاتورة
                    cursor.execute("""
                        UPDATE External_Transfer_Details
                        SET Qty_Transferred = %s, Unit_Price = %s, Line_Total = %s, Line_Note = %s
                        WHERE Detail_ID = %s
                    """, (new_qty, price, line_total, note, old_data['Detail_ID']))

                else:
                    # ====== منتج جديد كلياً تمت إضافته للفاتورة ======
                    cursor.execute("SELECT Quantity_Current FROM Inventory_Batches WHERE Batch_ID = %s FOR UPDATE", (b_id,))
                    res = cursor.fetchone()
                    if not res or float(res['Quantity_Current']) < new_qty:
                        conn.rollback()
                        return False, f"Stock insuffisant pour le lot {b_id}."

                    # خصم وتحديث الحالة إلى Depleted إذا أصبح الصفر
                    cursor.execute("""
                        UPDATE Inventory_Batches
                        SET Quantity_Current = Quantity_Current - %s,
                            Status = CASE WHEN (Quantity_Current - %s) <= 0 THEN 'Depleted' ELSE Status END
                        WHERE Batch_ID = %s
                    """, (new_qty, new_qty, b_id))

                    self.movement_manager.create_movement_log(
                        product_id=p_id, movement_type='External_Transfer',
                        qty_change=Decimal(str(-new_qty)), unit_used='Unit',
                        batch_id=b_id, user_id=user_id,
                        notes=f"Sortie vers {partner_name} (BL #{transfer_id})",
                        external_cursor=cursor
                    )

                    cursor.execute("""
                        INSERT INTO External_Transfer_Details (Transfer_ID, Product_ID, Batch_ID, Qty_Transferred, Unit_Price, Line_Total, Line_Note)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """, (transfer_id, p_id, b_id, new_qty, price, line_total, note))

            # 5. إنهاء وإغلاق المعاملة بنجاح
            cursor.execute("UPDATE External_Transfer_Log SET Status='Completed', Total_Amount=%s, Partner_ID=%s WHERE Transfer_ID=%s", (grand_total, partner_id, transfer_id))

            conn.commit()
            return True, "Enregistré avec succès."
        except Exception as e:
            if conn: conn.rollback()
            logging.error(f"Save & Sync Error: {e}")
            return False, str(e)
        finally:
            if conn: conn.close()

