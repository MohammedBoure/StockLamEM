# database/reception_log_manager/_headers.py

import logging
from decimal import Decimal
from typing import Dict, Optional

import mysql.connector

from ..system_logger import log_methods

@log_methods("ReceptionLogManager")
class ReceptionHeadersMixin:
    """Gestion des en-têtes de réception, remises, totaux et traitement complet."""

    def create_new_reception_header(self, header_data: Dict) -> Optional[int]:
        """
        إنشاء سجل رأس استقبال جديد مع معالجة التكرار.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = self._get_cursor(conn)
                
                # التعامل مع القيم الفارغة كنصوص فارغة أو NULL حسب تصميم قاعدة البيانات
                inv_ref = (header_data.get('Supplier_Invoice_Ref') or '').strip() or None
                bl_ref = (header_data.get('Supplier_BL_Ref') or '').strip() or None

                query = """
                    INSERT INTO Reception_Log 
                    (PO_ID, Supplier_ID, Supplier_Invoice_Ref, Supplier_BL_Ref, 
                     Reception_Date, Invoice_Total_HT, Invoice_Total_TVA, 
                     Invoice_Total_TTC, Total_Discount, Received_By, Status) 
                    VALUES (%s, %s, %s, %s, %s, 0, 0, 0, 0, %s, 'Pending Audit')
                """
                
                params = (
                    header_data.get('PO_ID'),
                    header_data.get('Supplier_ID'),
                    inv_ref,
                    bl_ref,
                    header_data.get('Reception_Date'),
                    header_data.get('Created_By')
                )
                cursor.execute(query, params)
                conn.commit()
                return cursor.lastrowid

        except mysql.connector.Error as e:
            # معالجة الخطأ 1062 (Duplicate entry)
            if e.errno == 1062:
                logging.warning(f"Tentative de création de doublon (Facture/BL): {e}")
                return None # نرجع None لكي تفهم الواجهة أن هناك مشكلة تكرار
            else:
                logging.error(f"Error creating reception header: {e}")
                raise e # نعيد رفع الأخطاء الأخرى ليراها المطور

    def update_reception_header_info(self, br_id: int, data: Dict) -> bool:
        """تحديث المعلومات الوصفية للفاتورة (الرقم، التاريخ...)."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = self._get_cursor(conn)
                updates = []
                params = []
                
                if 'Supplier_ID' in data and data['Supplier_ID'] is not None:
                    updates.append("Supplier_ID = %s")
                    params.append(data['Supplier_ID'])

                if 'Supplier_Invoice_Ref' in data:
                    inv_val = (data['Supplier_Invoice_Ref'] or '').strip() or None
                    updates.append("Supplier_Invoice_Ref = %s")
                    params.append(inv_val)
                
                if 'Supplier_BL_Ref' in data:
                    bl_val = (data['Supplier_BL_Ref'] or '').strip() or None
                    updates.append("Supplier_BL_Ref = %s")
                    params.append(bl_val)
                    
                if 'Reception_Date' in data:
                    updates.append("Reception_Date = %s")
                    params.append(data['Reception_Date'])

                if not updates: return True
                
                params.append(br_id)
                query = f"UPDATE Reception_Log SET {', '.join(updates)} WHERE BR_ID = %s"
                cursor.execute(query, tuple(params))
                conn.commit()
                return True
        except Exception as e:
            logging.error(f"Error updating header info: {e}")
            return False

    def update_bon_discount(self, br_id: int, discount_value: float, discount_type: str = '%') -> bool:
        """حفظ خصم البون الإجمالي وإعادة حساب المجاميع."""
        try:
            clean_type = '%' if str(discount_type).strip() == '%' else 'DZD'
            clean_val = max(0.0, float(discount_value or 0.0))
            with self.db.get_db_connection() as conn:
                cursor = self._get_cursor(conn, dictionary=True)
                self._ensure_bon_discount_columns(cursor)
                cursor.execute(
                    "UPDATE Reception_Log SET Bon_Discount_Value = %s, Bon_Discount_Type = %s WHERE BR_ID = %s",
                    (clean_val, clean_type, br_id)
                )
                conn.commit()
            self._recalculate_reception_totals(br_id)
            return True
        except Exception as e:
            logging.error(f"Error updating bon discount for BR {br_id}: {e}")
            return False

    def _recalculate_reception_totals(self, br_id: int):
        """
        إعادة حساب المجاميع المالية للفاتورة وتحديث حالة أمر الشراء (PO) المرتبط.
        [FIX]: يمنع إعادة الحالة إلى Partial إذا كانت Completed بالفعل.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = self._get_cursor(conn, dictionary=True)
                self._ensure_bon_discount_columns(cursor)
                
                # 1. جلب PO_ID وخصم البون المرتبط بهذا الاستلام
                try:
                    cursor.execute(
                        "SELECT PO_ID, Bon_Discount_Value, Bon_Discount_Type FROM Reception_Log WHERE BR_ID = %s",
                        (br_id,)
                    )
                    res = cursor.fetchone()
                except Exception:
                    cursor.execute("SELECT PO_ID FROM Reception_Log WHERE BR_ID = %s", (br_id,))
                    res = cursor.fetchone()

                po_id = res['PO_ID'] if res else None
                bon_disc_val = float(res.get('Bon_Discount_Value') or 0.0) if res else 0.0
                bon_disc_type = (res.get('Bon_Discount_Type') or '%') if res else '%'

                # 2. حساب مجاميع الفاتورة (BR)
                query = """
                    SELECT Quantity_Initial, Unit_Price_Received, Tax_Rate_Percent, Discount_Percent
                    FROM Inventory_Batches 
                    WHERE BR_ID = %s AND Quantity_Initial > 0
                """
                cursor.execute(query, (br_id,))
                batches = cursor.fetchall()

                t_ht, t_tva, items_disc = 0.0, 0.0, 0.0
                
                for b in batches:
                    qty = float(b['Quantity_Initial'] or 0)
                    price = float(b['Unit_Price_Received'] or 0)
                    tax_rate = float(b['Tax_Rate_Percent'] or 0) / 100.0
                    disc_rate = float(b['Discount_Percent'] or 0) / 100.0
                    
                    line_ht = qty * price
                    line_disc = line_ht * disc_rate
                    line_net_ht = line_ht - line_disc
                    line_tva = line_net_ht * tax_rate
                    
                    t_ht += line_ht
                    items_disc += line_disc
                    t_tva += line_tva

                items_net_ht = max(0.0, t_ht - items_disc)
                if bon_disc_type == '%':
                    bon_disc_amt = items_net_ht * (bon_disc_val / 100.0)
                else:
                    bon_disc_amt = min(bon_disc_val, items_net_ht)

                t_disc = items_disc + max(0.0, bon_disc_amt)
                t_ttc = max(0.0, (t_ht - t_disc) + t_tva)
                reception_status = 'Completed' if batches else 'Pending Audit'

                # 3. تحديث رأس الفاتورة (BR)
                update_query = """
                    UPDATE Reception_Log 
                    SET Invoice_Total_HT = %s, Invoice_Total_TVA = %s, 
                        Invoice_Total_TTC = %s, Total_Discount = %s,
                        Status = %s
                    WHERE BR_ID = %s
                """
                cursor.execute(update_query, (t_ht, t_tva, t_ttc, t_disc, reception_status, br_id))
                
                # -------------------------------------------------------------
                # 4. تحديث حالة الـ PO - (المنطق المصحح)
                # -------------------------------------------------------------
                if po_id:
                    # أ) جلب الحالة الحالية أولاً
                    cursor.execute("SELECT Status FROM Purchase_Orders WHERE PO_ID = %s", (po_id,))
                    current_po_row = cursor.fetchone()
                    current_status = current_po_row['Status'] if current_po_row else 'Draft'

                    # ب) لا نغير الطلبات الملغاة، وباقي الحالات يعاد حسابها من الكميات
                    if current_status == 'Cancelled':
                         logging.info(f"PO #{po_id} is Cancelled. Skipping status auto-update.")
                    else:
                        # ج) الحساب التلقائي من مجموع المطلوب والمستلم
                        check_po_query = """
                            SELECT 
                                (SELECT COALESCE(SUM(Qty_Ordered), 0) FROM PO_Details WHERE PO_ID = %s) as Total_Ordered,
                                (SELECT COALESCE(SUM(Quantity_Initial), 0) FROM Inventory_Batches WHERE PO_ID = %s) as Total_Received
                        """
                        cursor.execute(check_po_query, (po_id, po_id))
                        po_stats = cursor.fetchone()
                        
                        total_ordered = float(po_stats['Total_Ordered'])
                        total_received = float(po_stats['Total_Received'])

                        new_po_status = 'Sent'
                        if total_ordered > 0 and total_received >= total_ordered:
                            new_po_status = 'Completed'
                        elif total_received > 0:
                            new_po_status = 'Partial_Received'
                        
                        # تحديث الحالة فقط إذا تغيرت
                        if new_po_status != current_status:
                            cursor.execute("UPDATE Purchase_Orders SET Status = %s WHERE PO_ID = %s", (new_po_status, po_id))
                            logging.info(f"PO #{po_id} status auto-updated to: {new_po_status}")

                conn.commit()
                logging.info(f"Totals updated for BR #{br_id}: TTC={t_ttc:,.2f}")

        except Exception as e:
            logging.error(f"Error recalculating totals: {e}")

    def process_full_reception(self, header_data, items, user_id=None):
        """
        حفظ عملية استلام جديدة وتسجيل الحركة في السجل.
        """
        conn = None
        cursor = None
        barcode_lock_acquired = False
        try:
            conn = self.db.get_raw_connection()
            conn.start_transaction()
            cursor = conn.cursor()
            self._acquire_barcode_generation_lock(cursor)
            barcode_lock_acquired = True

            # 1. إدخال الرأس (Header)
            query_log = """
                INSERT INTO Reception_Log 
                (PO_ID, Supplier_ID, Supplier_Invoice_Ref, Supplier_BL_Ref, Document_Type, 
                Reception_Date, Invoice_Total_HT, Invoice_Total_TVA, Invoice_Total_TTC, 
                Total_Discount, Received_By, Status) 
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'Completed')
            """
            cursor.execute(query_log, (
                header_data.get('PO_ID'), header_data.get('Supplier_ID'), 
                header_data.get('Supplier_Invoice_Ref'), header_data.get('Supplier_BL_Ref'), 
                header_data.get('Document_Type'), header_data.get('Reception_Date'),
                header_data.get('Invoice_Total_HT'), header_data.get('Invoice_Total_TVA'),
                header_data.get('Invoice_Total_TTC'), header_data.get('Total_Discount'),
                user_id  # <--- تسجيل المستخدم الذي قام بالاستلام
            ))
            receipt_id = cursor.lastrowid

            # 2. إدخال المنتجات (Batches)
            po_id = header_data.get('PO_ID')

            for i, item in enumerate(items):
                smart_barcode = self._resolve_product_barcode(cursor, item['Product_ID'])
                loc_id = item.get('Location_ID') or self._resolve_default_location_id(cursor)

                query_batch = """
                    INSERT INTO Inventory_Batches 
                    (Product_ID, Location_ID, Lot_Number, Expiry_Date, Quantity_Initial, 
                    Quantity_Current, PO_ID, BR_ID, Status, Internal_Barcode,
                    Unit_Price_Received, Tax_Rate_Percent, Discount_Percent, Selling_Price_HT, Reception_Note, Created_At) 
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Available', %s, %s, %s, %s, %s, %s, NOW())
                """
                cursor.execute(query_batch, (
                    item['Product_ID'], loc_id, item.get('Lot_Number'),
                    item.get('Expiry_Date'), item['Qty_Received'], item['Qty_Received'],
                    header_data.get('PO_ID'), receipt_id, smart_barcode,
                    item.get('Unit_Price_Received', 0), item.get('Tax_Rate_Percent', 0),
                    item.get('Discount_Percent', 0), item.get('Selling_Price_HT', 0), item.get('Line_Note', '')
                ))
                
                batch_id = cursor.lastrowid

                color_finish = str(item.get('Color_Finish') or '').strip()
                if color_finish:
                    cursor.execute(
                        "UPDATE Products_Master SET Color_Finish = %s WHERE Product_ID = %s",
                        (color_finish, item['Product_ID'])
                    )
                    try:
                        cursor.execute(
                            "INSERT IGNORE INTO Product_Colors (Color_Name, Color_Code, Description, Is_Active) VALUES (%s, '#CBD5E1', 'Ajouté via Réception', TRUE)",
                            (color_finish,)
                        )
                    except Exception:
                        pass

                # 3. تسجيل الحركة في Stock_Movement_Log (الأهم للـ Historique)
                self.stock_movement_log.create_movement_log(
                    product_id=item['Product_ID'],
                    movement_type='Purchase_Receive',
                    qty_change=Decimal(str(item['Qty_Received'])),
                    unit_used=item.get('Unit_Label', 'U'),
                    batch_id=batch_id,
                    user_id=user_id,  # <--- المستخدم
                    notes=f"Réception Initiale BR #{receipt_id}",
                    external_cursor=cursor
                )

            # تحديث حالة الطلب
            conn.commit()
            self._release_barcode_generation_lock(cursor)
            barcode_lock_acquired = False
            self._recalculate_reception_totals(receipt_id)
            return True, "Réception enregistrée avec succès."
        except Exception as e:
            if conn: conn.rollback()
            logging.error(f"Error process_full_reception: {e}")
            return False, str(e)
        finally:
            if cursor and barcode_lock_acquired:
                self._release_barcode_generation_lock(cursor)
            if conn: conn.close()

