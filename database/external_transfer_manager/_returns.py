# database/external_transfer_manager/_returns.py

import logging
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import mysql.connector

from ..system_logger import log_methods


class TransferReturnsMixin:
    """Calcul des lots retournables et synchronisation des bons de retour (BR)."""

    def get_returnable_batches_for_partner(self, partner_id: int, exclude_return_transfer_id: Optional[int] = None, ref_transfer_id: Optional[int] = None) -> List[Dict]:
        """
        يتم حساب الكميات التي يمكن إرجاعها بناءً على ما تم إرساله وطرح ما تم إرجاعه مسبقاً.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                if ref_transfer_id is not None:
                    query = """
                        SELECT
                            d.Product_ID,
                            d.Batch_ID,
                            b.Lot_Number,
                            p.Product_Name,
                            b.Expiry_Date,
                            b.Location_ID,
                            b.Internal_Barcode,
                            p.Barcode,
                            b.Quantity_Current,
                            b.Unit_Price_Received,
                            b.Discount_Percent,
                            b.Tax_Rate_Percent,
                            p.Is_Billable,
                            MAX(d.Unit_Price) as Transfer_Unit_Price,
                            SUM(CASE WHEN t.Transfer_ID = %s THEN d.Qty_Transferred ELSE 0 END) as Total_Sent,
                            SUM(CASE WHEN t.Transfer_Type = 'Return' AND t.Ref_Transfer_ID = %s AND (%s IS NULL OR t.Transfer_ID <> %s) THEN d.Qty_Transferred ELSE 0 END) as Total_Returned
                        FROM External_Transfer_Details d
                        JOIN External_Transfer_Log t ON d.Transfer_ID = t.Transfer_ID
                        JOIN Inventory_Batches b ON d.Batch_ID = b.Batch_ID
                        JOIN Products_Master p ON d.Product_ID = p.Product_ID
                        WHERE t.Partner_ID = %s AND t.Status = 'Completed'
                        GROUP BY d.Product_ID, d.Batch_ID, b.Lot_Number, p.Product_Name, b.Expiry_Date, b.Location_ID, b.Internal_Barcode, p.Barcode, b.Quantity_Current, b.Unit_Price_Received, b.Discount_Percent, b.Tax_Rate_Percent, p.Is_Billable
                        HAVING (Total_Sent - Total_Returned) > 0
                    """
                    cursor.execute(query, (ref_transfer_id, ref_transfer_id, exclude_return_transfer_id, exclude_return_transfer_id, partner_id))
                else:
                    query = """
                        SELECT
                            d.Product_ID,
                            d.Batch_ID,
                            b.Lot_Number,
                            p.Product_Name,
                            b.Expiry_Date,
                            b.Location_ID,
                            b.Internal_Barcode,
                            p.Barcode,
                            b.Quantity_Current,
                            b.Unit_Price_Received,
                            b.Discount_Percent,
                            b.Tax_Rate_Percent,
                            p.Is_Billable,
                            MAX(d.Unit_Price) as Transfer_Unit_Price,
                            SUM(CASE WHEN IFNULL(t.Transfer_Type, 'Outbound') != 'Return' THEN d.Qty_Transferred ELSE 0 END) as Total_Sent,
                            SUM(CASE WHEN t.Transfer_Type = 'Return' AND (%s IS NULL OR t.Transfer_ID <> %s) THEN d.Qty_Transferred ELSE 0 END) as Total_Returned
                        FROM External_Transfer_Details d
                        JOIN External_Transfer_Log t ON d.Transfer_ID = t.Transfer_ID
                        JOIN Inventory_Batches b ON d.Batch_ID = b.Batch_ID
                        JOIN Products_Master p ON d.Product_ID = p.Product_ID
                        WHERE t.Partner_ID = %s AND t.Status = 'Completed'
                        GROUP BY d.Product_ID, d.Batch_ID, b.Lot_Number, p.Product_Name, b.Expiry_Date, b.Location_ID, b.Internal_Barcode, p.Barcode, b.Quantity_Current, b.Unit_Price_Received, b.Discount_Percent, b.Tax_Rate_Percent, p.Is_Billable
                        HAVING (Total_Sent - Total_Returned) > 0
                    """
                    cursor.execute(query, (exclude_return_transfer_id, exclude_return_transfer_id, partner_id))
                results = cursor.fetchall()

                # إعداد النتيجة لتشبه الكاش العادي لكن مع حقل Available_To_Return
                for r in results:
                    r['Partner_ID'] = int(partner_id)
                    r['Available_To_Return'] = r['Total_Sent'] - r['Total_Returned']
                return results
        except Exception as e:
            logging.error(f"Error get_returnable_batches_for_partner: {e}")
            return []

    def _get_returnable_quantities_for_partner(self, cursor, partner_id: int, batch_ids: List[int], exclude_return_transfer_id: Optional[int] = None, ref_transfer_id: Optional[int] = None) -> Dict[int, float]:
        if not batch_ids:
            return {}

        placeholders = ", ".join(["%s"] * len(batch_ids))
        if ref_transfer_id is not None:
            query = f"""
                SELECT
                    d.Batch_ID,
                    SUM(CASE WHEN t.Transfer_ID = %s THEN d.Qty_Transferred ELSE 0 END) as Total_Sent,
                    SUM(CASE WHEN t.Transfer_Type = 'Return' AND t.Ref_Transfer_ID = %s AND (%s IS NULL OR t.Transfer_ID <> %s) THEN d.Qty_Transferred ELSE 0 END) as Total_Returned
                FROM External_Transfer_Details d
                JOIN External_Transfer_Log t ON d.Transfer_ID = t.Transfer_ID
                WHERE t.Partner_ID = %s
                  AND t.Status = 'Completed'
                  AND d.Batch_ID IN ({placeholders})
                GROUP BY d.Batch_ID
            """
            params = [ref_transfer_id, ref_transfer_id, exclude_return_transfer_id, exclude_return_transfer_id, partner_id] + batch_ids
        else:
            query = f"""
                SELECT
                    d.Batch_ID,
                    SUM(CASE WHEN IFNULL(t.Transfer_Type, 'Outbound') != 'Return' THEN d.Qty_Transferred ELSE 0 END) as Total_Sent,
                    SUM(CASE WHEN t.Transfer_Type = 'Return' AND (%s IS NULL OR t.Transfer_ID <> %s) THEN d.Qty_Transferred ELSE 0 END) as Total_Returned
                FROM External_Transfer_Details d
                JOIN External_Transfer_Log t ON d.Transfer_ID = t.Transfer_ID
                WHERE t.Partner_ID = %s
                  AND t.Status = 'Completed'
                  AND d.Batch_ID IN ({placeholders})
                GROUP BY d.Batch_ID
            """
            params = [exclude_return_transfer_id, exclude_return_transfer_id, partner_id] + batch_ids
        cursor.execute(query, params)

        quantities = {}
        for row in cursor.fetchall():
            sent = float(row.get('Total_Sent') or 0)
            returned = float(row.get('Total_Returned') or 0)
            quantities[int(row['Batch_ID'])] = sent - returned
        return quantities

    def save_and_sync_return_stock(self, transfer_id, partner_id, new_items, user_id, ref_transfer_id=None):
        """
        الدالة الخاصة بـ Bon de Retour:
        تضمن عودة المنتجات المرتجعة إلى المخزن وتحويل حالتها تلقائياً إلى Available.
        """
        conn = None
        try:
            self._ensure_transfer_schema()
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = conn.cursor(dictionary=True)

            cursor.execute("SELECT Client_Name FROM Clients WHERE Client_ID = %s", (partner_id,))
            c_row = cursor.fetchone()
            if c_row and c_row.get('Client_Name'):
                partner_name = c_row['Client_Name']
            else:
                cursor.execute("SELECT Partner_Name FROM External_Partners WHERE Partner_ID = %s", (partner_id,))
                partner_row = cursor.fetchone()
                partner_name = partner_row['Partner_Name'] if partner_row else f"Client #{partner_id}"

            old_items_dict = {}
            if transfer_id:
                cursor.execute("SELECT Partner_ID, IFNULL(Transfer_Type, 'Outbound') AS Transfer_Type FROM External_Transfer_Log WHERE Transfer_ID = %s", (transfer_id,))
                header_row = cursor.fetchone()
                if not header_row:
                    conn.rollback()
                    return False, "Bon de retour introuvable."
                if header_row['Transfer_Type'] == 'Return' and int(header_row['Partner_ID']) != int(partner_id):
                    conn.rollback()
                    return False, "Le partenaire d'un bon de retour ne peut pas etre change."

                cursor.execute("SELECT Detail_ID, Product_ID, Batch_ID, Qty_Transferred, Unit_Price, Line_Note FROM External_Transfer_Details WHERE Transfer_ID = %s", (transfer_id,))
                for row in cursor.fetchall():
                    old_items_dict[row['Batch_ID']] = row

                cursor.execute("UPDATE External_Transfer_Log SET Partner_ID = %s, Transfer_Type = 'Return', Ref_Transfer_ID = %s WHERE Transfer_ID = %s", (partner_id, ref_transfer_id, transfer_id))
            else:
                cursor.execute("INSERT INTO External_Transfer_Log (Partner_ID, Transfer_Type, Status, Created_By, Ref_Transfer_ID, Transaction_Date) VALUES (%s, 'Return', 'Draft', %s, %s, NOW())", (partner_id, user_id, ref_transfer_id))
                transfer_id = cursor.lastrowid

            grand_total = 0.0
            new_batch_ids = [int(item['batch_id']) for item in new_items]
            requested_by_batch = {}
            for item in new_items:
                b_id = int(item['batch_id'])
                requested_by_batch[b_id] = requested_by_batch.get(b_id, 0.0) + float(item['qty'])

            allowed_by_batch = self._get_returnable_quantities_for_partner(
                cursor, partner_id, list(requested_by_batch.keys()), exclude_return_transfer_id=transfer_id, ref_transfer_id=ref_transfer_id
            )
            for b_id, requested_qty in requested_by_batch.items():
                allowed_qty = float(allowed_by_batch.get(b_id, 0.0))
                if requested_qty > allowed_qty + 0.0001:
                    conn.rollback()
                    return False, f"Le lot {b_id} n'est pas disponible pour ce partenaire. Max retour: {allowed_qty:g}."

            # التراجع عن المنتجات المحذوفة من وصل الإرجاع (خصمها من المخزن وحمايتها من النزول تحت الصفر)
            for old_batch_id, old_data in old_items_dict.items():
                if old_batch_id not in new_batch_ids:
                    qty_to_reverse = float(old_data['Qty_Transferred'])
                    cursor.execute("""
                        UPDATE Inventory_Batches
                        SET Quantity_Current = Quantity_Current - %s,
                            Status = CASE WHEN (Quantity_Current - %s) <= 0 THEN 'Depleted' ELSE Status END
                        WHERE Batch_ID = %s
                    """, (qty_to_reverse, qty_to_reverse, old_batch_id))

                    self.movement_manager.create_movement_log(
                        product_id=old_data['Product_ID'], movement_type='Transfer_Return',
                        qty_change=Decimal(str(-qty_to_reverse)), unit_used='Unit',
                        batch_id=old_batch_id, user_id=user_id,
                        notes=f"Annulation retour suite modification BR #{transfer_id}",
                        external_cursor=cursor
                    )
                    cursor.execute("DELETE FROM External_Transfer_Details WHERE Detail_ID = %s", (old_data['Detail_ID'],))

            # معالجة التحديثات والإضافات الجديدة لوصل الإرجاع
            for item in new_items:
                b_id = int(item['batch_id'])
                p_id = int(item['product_id'])
                new_qty = float(item['qty'])
                price = float(item['price'])
                line_total = new_qty * price
                grand_total += line_total
                note = item.get('note', '')

                if b_id in old_items_dict:
                    old_data = old_items_dict[b_id]
                    old_qty = float(old_data['Qty_Transferred'])
                    delta_qty = new_qty - old_qty

                    if abs(delta_qty) > 0.0001:
                        # زيادة أو نقص المخزن حسب التعديل وتحديث الحالات ديناميكياً
                        cursor.execute("""
                            UPDATE Inventory_Batches
                            SET Quantity_Current = Quantity_Current + %s,
                                Status = CASE
                                    WHEN (Quantity_Current + %s) <= 0 THEN 'Depleted'
                                    WHEN (Quantity_Current + %s) > 0 AND Status = 'Depleted' THEN 'Available'
                                    ELSE Status
                                END
                            WHERE Batch_ID = %s
                        """, (delta_qty, delta_qty, delta_qty, b_id))

                        mov_type = 'Transfer_Return'
                        mov_note = f"Retour suppl. BR #{transfer_id}" if delta_qty > 0 else f"Annulation partiel retour BR #{transfer_id}"

                        self.movement_manager.create_movement_log(
                            product_id=p_id, movement_type=mov_type,
                            qty_change=Decimal(str(delta_qty)), unit_used='Unit',
                            batch_id=b_id, user_id=user_id,
                            notes=mov_note, external_cursor=cursor
                        )

                    cursor.execute("""
                        UPDATE External_Transfer_Details
                        SET Qty_Transferred = %s, Unit_Price = %s, Line_Total = %s, Line_Note = %s
                        WHERE Detail_ID = %s
                    """, (new_qty, price, line_total, note, old_data['Detail_ID']))

                else:
                    # منتج يتم إرجاعه لأول مرة في هذا الوصل (زيادة المخزن وتفعيله كـ Available)
                    cursor.execute("""
                        UPDATE Inventory_Batches
                        SET Quantity_Current = Quantity_Current + %s,
                            Status = CASE WHEN Status = 'Depleted' THEN 'Available' ELSE Status END
                        WHERE Batch_ID = %s
                    """, (new_qty, b_id))

                    self.movement_manager.create_movement_log(
                        product_id=p_id, movement_type='Transfer_Return',
                        qty_change=Decimal(str(new_qty)), unit_used='Unit',
                        batch_id=b_id, user_id=user_id,
                        notes=f"Retour de {partner_name} (BR #{transfer_id})",
                        external_cursor=cursor
                    )

                    cursor.execute("""
                        INSERT INTO External_Transfer_Details (Transfer_ID, Product_ID, Batch_ID, Qty_Transferred, Unit_Price, Line_Total, Line_Note)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """, (transfer_id, p_id, b_id, new_qty, price, line_total, note))

            cursor.execute("UPDATE External_Transfer_Log SET Status='Completed', Total_Amount=%s, Partner_ID=%s WHERE Transfer_ID=%s", (grand_total, partner_id, transfer_id))

            conn.commit()
            return True, "Enregistré avec succès."
        except Exception as e:
            if conn: conn.rollback()
            logging.error(f"Save & Sync Return Error: {e}")
            return False, str(e)
        finally:
            if conn: conn.close()