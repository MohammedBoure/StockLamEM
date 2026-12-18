# database/reception_log_manager/_queries.py

import logging
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple, Union

import mysql.connector

from ..inventory_batch_manager import InventoryBatchManager
from ..system_logger import log_methods


class ReceptionQueriesMixin:
    """Consultation des réceptions, détails, anomalies et historiques."""

    def get_reception_summary(self, br_id):
        try:
            with self.db.get_db_connection() as conn:
                cursor = self._get_cursor(conn, dictionary=True)
                has_ref_col = self._ensure_ref_code_column(cursor)
                ref_select = "b.Ref_Code," if has_ref_col else "NULL AS Ref_Code,"
                primary_ref_expr = (
                    "COALESCE(NULLIF(TRIM(b.Ref_Code), ''), NULLIF(TRIM(p.Manuf_Cat_No), ''), NULLIF(TRIM(p.Barcode), ''))"
                    if has_ref_col else
                    "COALESCE(NULLIF(TRIM(p.Manuf_Cat_No), ''), NULLIF(TRIM(p.Barcode), ''))"
                )
                cursor.execute("""
                    SELECT rl.*, s.Supplier_Name 
                    FROM Reception_Log rl 
                    LEFT JOIN Suppliers s ON rl.Supplier_ID = s.Supplier_ID 
                    WHERE rl.BR_ID = %s
                """, (br_id,))
                header = cursor.fetchone()

                if not header:
                    logging.error(f"No reception header found for BR_ID: {br_id}")
                    return {"Header": {}, "Batches": []}

                query_batches = f"""
                    SELECT 
                        b.*, p.Product_Name, p.Barcode, p.Manuf_Cat_No, p.Color_Finish,
                        {ref_select} {primary_ref_expr} AS Primary_Ref,
                        p.Stock_Unit, p.Ordering_Unit,
                        l.Location_Name, m.Manuf_Name AS Brand_Name, b.Reception_Note
                    FROM Inventory_Batches b
                    JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    LEFT JOIN Locations l ON b.Location_ID = l.Location_ID
                    LEFT JOIN Manufacturers m ON p.Manuf_ID = m.Manuf_ID 
                    WHERE b.BR_ID = %s AND b.Quantity_Initial > 0
                    ORDER BY b.Batch_ID ASC
                """
                cursor.execute(query_batches, (br_id,))
                batches = cursor.fetchall()
                
                return {"Header": header, "Batches": batches}
        except Exception as e:
            logging.error(f"Error fetching reception summary: {e}")
            return {"Header": {}, "Batches": []}


    def get_reception_full_details(self, br_id: int) -> Dict:
        # نفس الكود الموجود في رسالتك السابقة (هو صحيح)
        try:
            with self.db.get_db_connection() as conn:
                cursor = self._get_cursor(conn, dictionary=True)
                has_ref_col = self._ensure_ref_code_column(cursor)
                ref_select = "b.Ref_Code" if has_ref_col else "NULL AS Ref_Code"
                primary_ref_expr = (
                    "COALESCE(NULLIF(TRIM(b.Ref_Code), ''), NULLIF(TRIM(p.Manuf_Cat_No), ''), NULLIF(TRIM(p.Barcode), ''))"
                    if has_ref_col else
                    "COALESCE(NULLIF(TRIM(p.Manuf_Cat_No), ''), NULLIF(TRIM(p.Barcode), ''))"
                )
                query_header = "SELECT rl.*, s.Supplier_Name FROM Reception_Log rl LEFT JOIN Suppliers s ON rl.Supplier_ID = s.Supplier_ID WHERE rl.BR_ID = %s"
                cursor.execute(query_header, (br_id,))
                header = cursor.fetchone()
                if not header: return None
                
                query_batches = f"""
                    SELECT b.Batch_ID, b.Product_ID, b.Location_ID, b.Lot_Number, b.Expiry_Date, 
                           b.Quantity_Initial, b.Internal_Barcode, b.External_Barcode, b.Unit_Price_Received, b.Tax_Rate_Percent, 
                           b.Discount_Percent, b.Reception_Note, 
                           b.Selling_Price_HT, b.Selling_Price_HT_2, b.Selling_Price_HT_3, b.Selling_Price_HT_4, b.Selling_TVA_Percent,
                           {ref_select}, {primary_ref_expr} AS Primary_Ref,
                           COALESCE(NULLIF(TRIM(p.Split_Base_Name), ''), p.Product_Name) AS Product_Name,
                           p.Product_Name AS Raw_Product_Name,
                           COALESCE(pf.Is_Split, 0) AS Is_Split,
                           p.Split_Role,
                           p.Split_Base_Name,
                           p_part.Barcode AS Split_Partner_Barcode,
                           p.Barcode, p.Manuf_Cat_No, p.Stock_Unit, p.Color_Finish, l.Location_Name
                    FROM Inventory_Batches b
                    JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    LEFT JOIN Product_Families pf ON p.Family_ID = pf.Family_ID
                    LEFT JOIN Products_Master p_part ON p.Split_Partner_ID = p_part.Product_ID AND p_part.Deleted_At IS NULL
                    LEFT JOIN Locations l ON b.Location_ID = l.Location_ID
                    WHERE b.BR_ID = %s AND b.Quantity_Initial > 0
                      AND NOT (
                          COALESCE(p.Split_Role, '') = 'EXT'
                          AND p.Split_Partner_ID IS NOT NULL
                          AND EXISTS (
                              SELECT 1 FROM Inventory_Batches b_main
                              WHERE b_main.BR_ID = b.BR_ID
                                AND b_main.Product_ID = p.Split_Partner_ID
                                AND b_main.Quantity_Initial > 0
                          )
                      )
                    ORDER BY b.Batch_ID ASC
                """
                cursor.execute(query_batches, (br_id,))
                batches = cursor.fetchall()
                return {"Header": header, "Batches": batches}
        except Exception as e:
            logging.error(f"Error: {e}")
            return None


    def get_all_receptions(self):
        try:
            with self.db.get_db_connection() as conn:
                cursor = self._get_cursor(conn, dictionary=True)
                query = """
                    SELECT rl.BR_ID, rl.Supplier_Invoice_Ref, rl.Supplier_BL_Ref, 
                           s.Supplier_Name, rl.Supplier_ID, rl.Reception_Date,
                           rl.Invoice_Total_HT, rl.Invoice_Total_TVA, rl.Invoice_Total_TTC, 
                           rl.Status, rl.PO_ID, rl.Total_Discount, rl.Variance_Notes
                    FROM Reception_Log rl
                    JOIN Suppliers s ON rl.Supplier_ID = s.Supplier_ID
                    WHERE rl.Status IN ('Completed', 'Variance Detected', 'Pending Audit') 
                    ORDER BY rl.Reception_Date DESC, rl.BR_ID DESC
                """
                cursor.execute(query)
                return cursor.fetchall()
        except Exception as e:
            logging.error(f"Error fetching receptions: {e}")
            return []


    def get_receptions_for_product(self, product_id: int) -> List[Dict]:
        """جلب قائمة وصول الاستلام التي تحتوي على منتج محدد."""
        if not product_id:
            return self.get_all_receptions()
        try:
            with self.db.get_db_connection() as conn:
                cursor = self._get_cursor(conn, dictionary=True)
                query = """
                    SELECT DISTINCT
                           rl.BR_ID, rl.Supplier_Invoice_Ref, rl.Supplier_BL_Ref,
                           s.Supplier_Name, rl.Supplier_ID, rl.Reception_Date,
                           rl.Invoice_Total_HT, rl.Invoice_Total_TVA, rl.Invoice_Total_TTC,
                           rl.Status, rl.PO_ID, rl.Total_Discount, rl.Variance_Notes
                    FROM Reception_Log rl
                    JOIN Suppliers s ON rl.Supplier_ID = s.Supplier_ID
                    JOIN Inventory_Batches ib ON ib.BR_ID = rl.BR_ID
                    WHERE rl.Status IN ('Completed', 'Variance Detected', 'Pending Audit')
                      AND ib.Product_ID = %s
                      AND ib.Quantity_Initial > 0
                    ORDER BY rl.Reception_Date DESC, rl.BR_ID DESC
                """
                cursor.execute(query, (int(product_id),))
                return cursor.fetchall()
        except Exception as e:
            logging.error(f"Error fetching receptions for product {product_id}: {e}")
            return []


    def get_reception_details(self, br_id: int) -> Dict:
        try:
            with self.db.get_db_connection() as conn:
                cursor = self._get_cursor(conn, dictionary=True)
                header_query = """
                    SELECT rl.*, s.Supplier_Name 
                    FROM Reception_Log rl LEFT JOIN Suppliers s ON rl.Supplier_ID = s.Supplier_ID 
                    WHERE rl.BR_ID = %s
                """
                cursor.execute(header_query, (br_id,))
                header = cursor.fetchone()
                if not header: return None
                
                batches_query = """
                    SELECT ib.*, pm.Product_Name, pm.Barcode, pm.Manuf_Cat_No, pm.Stock_Unit, l.Location_Name
                    FROM Inventory_Batches ib
                    JOIN Products_Master pm ON ib.Product_ID = pm.Product_ID
                    LEFT JOIN Locations l ON ib.Location_ID = l.Location_ID
                    WHERE ib.BR_ID = %s AND ib.Quantity_Initial > 0
                    ORDER BY ib.Batch_ID ASC
                """
                cursor.execute(batches_query, (br_id,))
                return {'Header': header, 'Batches': cursor.fetchall()}
        except Exception as e:
            logging.error(f"Error fetching details: {e}")
            return None


    def get_receptions_with_issues(self):
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT 
                        rl.*, 
                        s.Supplier_Name,
                        (SELECT COUNT(*) FROM Inventory_Batches ib 
                         WHERE ib.BR_ID = rl.BR_ID
                           AND ib.Reception_Note IS NOT NULL
                           AND ib.Reception_Note != ''
                           AND LOWER(TRIM(ib.Reception_Note)) NOT IN ('none', 'null')) as Product_Issues_Count
                    FROM Reception_Log rl
                    JOIN Suppliers s ON rl.Supplier_ID = s.Supplier_ID
                    WHERE 
                        (rl.Variance_Notes IS NOT NULL
                         AND rl.Variance_Notes != ''
                         AND LOWER(TRIM(rl.Variance_Notes)) NOT IN ('none', 'null'))
                        OR 
                        EXISTS (SELECT 1 FROM Inventory_Batches ib 
                                WHERE ib.BR_ID = rl.BR_ID
                                  AND ib.Reception_Note IS NOT NULL
                                  AND ib.Reception_Note != ''
                                  AND LOWER(TRIM(ib.Reception_Note)) NOT IN ('none', 'null'))
                    ORDER BY rl.Reception_Date DESC
                """
                cursor.execute(query)
                return cursor.fetchall()
        except Exception as e:
            logging.error(f"Error fetching receptions with issues: {e}")
            return []


    def get_reception_with_batches_by_ref(self, ref):
        """
        البحث عن وصل الاستلام باستخدام رقم الفاتورة أو رقم الـ BL
        وجلب جميع المنتجات (الحصص) المرتبطة بهذا الوصل.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                
                # 1. جلب المعلومات العامة للوصل (Header)
                query_header = """
                    SELECT * FROM Reception_Log 
                    WHERE Supplier_Invoice_Ref = %s OR Supplier_BL_Ref = %s
                    LIMIT 1
                """
                cursor.execute(query_header, (ref, ref))
                header = cursor.fetchone()
                
                if not header:
                    return None  # لم يتم العثور على الوصل
                    
                br_id = header['BR_ID']
                
                query_batches = """
                    SELECT 
                        b.Batch_ID, b.Product_ID, b.Lot_Number, b.Expiry_Date, 
                        b.Quantity_Current, b.Unit_Price_Received, b.Internal_Barcode,
                        p.Product_Name, p.Barcode
                    FROM Inventory_Batches b
                    JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    WHERE b.BR_ID = %s AND b.Quantity_Initial > 0
                """
                cursor.execute(query_batches, (br_id,))
                batches = cursor.fetchall()
                
                return {
                    'Header': header,
                    'Batches': batches
                }
                
        except Exception as e:
            import logging
            logging.error(f"Erreur get_reception_with_batches_by_ref: {e}")
            raise e


    def get_reception_with_batches_by_id(self, br_id):
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute("SELECT * FROM Reception_Log WHERE BR_ID = %s", (br_id,))
                header = cursor.fetchone()
                if not header:
                    return None

                query_batches = """
                    SELECT
                        b.Batch_ID, b.Product_ID, b.Lot_Number, b.Expiry_Date,
                        b.Quantity_Current, b.Unit_Price_Received, b.Internal_Barcode,
                        p.Product_Name, p.Barcode
                    FROM Inventory_Batches b
                    JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    WHERE b.BR_ID = %s AND b.Quantity_Initial > 0
                """
                cursor.execute(query_batches, (br_id,))
                return {'Header': header, 'Batches': cursor.fetchall()}
        except Exception as e:
            logging.error(f"Erreur get_reception_with_batches_by_id: {e}")
            raise e


    def get_reception_by_id(self, br_id):
        """جلب بيانات رأس وصل استلام محدد بواسطة معرفه"""
        with self.db.get_db_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT * FROM Reception_Log WHERE BR_ID = %s", (br_id,))
            return cursor.fetchone()


