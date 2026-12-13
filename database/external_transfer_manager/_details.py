# database/external_transfer_manager/_details.py

import logging
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import mysql.connector

from ..system_logger import log_methods


@log_methods("ExternalTransferManager")
class TransferDetailsMixin:
    """Détails des lignes de transfert et allocation FIFO des lots."""

    def add_transfer_detail(self, transfer_id: int, product_id: int, batch_id: int, qty: float, price: float, note: str = "") -> bool:
        """
        إضافة منتج للتحويل مع الملاحظة.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                line_total = float(qty) * float(price)

                # تم تحديث الاستعلام ليشمل Line_Note
                query = """
                    INSERT INTO External_Transfer_Details
                    (Transfer_ID, Product_ID, Batch_ID, Qty_Transferred, Unit_Price, Line_Total, Line_Note)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                """
                cursor.execute(query, (transfer_id, product_id, batch_id, qty, price, line_total, note))
                conn.commit()
                return True
        except Exception as e:
            logging.error(f"Error adding transfer detail: {e}")
            return False

    def remove_transfer_detail(self, detail_id: int) -> bool:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM External_Transfer_Details WHERE Detail_ID = %s", (detail_id,))
                conn.commit()
                return True
        except Exception as e:
            logging.error(f"Error removing detail {detail_id}: {e}")
            return False

    def get_transfer_details(self, transfer_id: int) -> List[Dict]:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT d.*, d.Line_Note, p.Product_Name, p.Is_Billable, -- تمت إضافة هذا الحقل
                        b.Lot_Number, b.Expiry_Date, b.Quantity_Current
                    FROM External_Transfer_Details d
                    JOIN Products_Master p ON d.Product_ID = p.Product_ID
                    JOIN Inventory_Batches b ON d.Batch_ID = b.Batch_ID
                    WHERE d.Transfer_ID = %s
                """
                cursor.execute(query, (transfer_id,))
                return cursor.fetchall()
        except Exception as e:
            logging.error(f"Error fetching transfer details: {e}")
            return []
    # --------------------------------------------------------------------------

    def allocate_batches_fifo(self, product_id: int, qty_needed: float) -> Tuple[List[Dict], str]:
        """
        تقوم هذه الدالة بالبحث عن الدفعات المتوفرة للمنتج وترتيبها حسب تاريخ الانتهاء (الأقدم فالأحدث).
        تعيد قائمة بالدفعات والكمية التي يجب أخذها من كل دفعة.
        """
        allocations = []
        remaining_qty = Decimal(str(qty_needed))

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                # جلب الدفعات المتوفرة (Available) والتي بها كمية > 0، مرتبة حسب تاريخ الانتهاء
                query = """
                    SELECT Batch_ID, Quantity_Current, Expiry_Date, Lot_Number
                    FROM Inventory_Batches
                    WHERE Product_ID = %s
                      AND Quantity_Current > 0
                      AND Status = 'Available'
                    ORDER BY Expiry_Date ASC, Created_At ASC
                """
                cursor.execute(query, (product_id,))
                batches = cursor.fetchall()

                # حساب المجموع المتوفر
                total_available = sum(b['Quantity_Current'] for b in batches)
                if total_available < remaining_qty:
                    return [], f"Stock insuffisant. Disponible: {total_available}, Demandé: {qty_needed}"

                # توزيع الكمية المطلوبة على الدفعات
                for batch in batches:
                    if remaining_qty <= 0:
                        break

                    available_in_batch = Decimal(str(batch['Quantity_Current']))

                    if available_in_batch >= remaining_qty:
                        # هذه الدفعة تكفي لما تبقى
                        allocations.append({
                            'Batch_ID': batch['Batch_ID'],
                            'Qty': float(remaining_qty),
                            'Lot': batch['Lot_Number']
                        })
                        remaining_qty = 0
                    else:
                        # نأخذ كل ما في الدفعة وننتقل للتالية
                        allocations.append({
                            'Batch_ID': batch['Batch_ID'],
                            'Qty': float(available_in_batch),
                            'Lot': batch['Lot_Number']
                        })
                        remaining_qty -= available_in_batch

            return allocations, None

        except Exception as e:
            logging.error(f"Allocation Error: {e}")
            return [], str(e)


    def update_draft_details(self, transfer_id, new_details_list):
        """
        تحديث تفاصيل مسودة: حذف القديم وإدخال الجديد (مع الملاحظات).
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()

                # 1. حذف التفاصيل القديمة
                cursor.execute("DELETE FROM External_Transfer_Details WHERE Transfer_ID = %s", (transfer_id,))

                # 2. إضافة الجديدة
                for item in new_details_list:
                    # item يجب أن يحتوي على مفتاح 'note' القادم من الواجهة
                    note = item.get('note', '')

                    query = """
                        INSERT INTO External_Transfer_Details
                        (Transfer_ID, Product_ID, Batch_ID, Qty_Transferred, Unit_Price, Line_Total, Line_Note)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """
                    cursor.execute(query, (
                        transfer_id,
                        item['product_id'],
                        item['batch_id'],
                        item['qty'],
                        item['price'],
                        item['total'],
                        note  # تخزين الملاحظة
                    ))

                conn.commit()
                return True
        except Exception as e:
            logging.error(f"Error updating draft details: {e}")
            return False

