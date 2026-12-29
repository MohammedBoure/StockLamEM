# supplier_manager.py

import mysql.connector
import logging
from datetime import datetime
from .system_logger import log_methods 

@log_methods()
class SupplierManager:
    """إدارة عمليات جدول الموردين (Suppliers)، مع التركيز على المتطلبات المالية والقانونية للمختبرات."""

    def __init__(self, db_instance):
        self.db = db_instance

    def add_supplier(self, Supplier_Name, Contact_Person=None, Phone=None, Email=None, Website=None, 
                    Address_Line1=None, Address_Line2=None, City=None, Postal_Code=None, 
                    Tax_ID_Number=None, Commercial_Reg_No=None, Bank_Name=None, Bank_Account_IBAN=None):
        """
        إضافة مورد جديد مع مطابقة أسماء المتغيرات تماماً مع مفاتيح القاموس القادمة من واجهة المستخدم.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = """
                    INSERT INTO Suppliers 
                    (Supplier_Name, Contact_Person, Phone, Email, Website, 
                    Address_Line1, Address_Line2, City, Postal_Code, 
                    Tax_ID_Number, Commercial_Reg_No, Bank_Name, Bank_Account_IBAN) 
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
                # استخدام المتغيرات بالأسماء الجديدة المتوافقة مع واجهة المستخدم
                params = (
                    Supplier_Name, Contact_Person, Phone, Email, Website, 
                    Address_Line1, Address_Line2, City, Postal_Code, 
                    Tax_ID_Number, Commercial_Reg_No, Bank_Name, Bank_Account_IBAN
                )
                cursor.execute(query, params)
                supplier_id = cursor.lastrowid
                logging.info(f"Supplier '{Supplier_Name}' added with ID {supplier_id}.")
                return supplier_id
        except mysql.connector.Error as err:
            if err.errno == 1062:
                logging.warning(f"Supplier '{Supplier_Name}' already exists.")
            else:
                logging.error(f"Database error: {err}")
            return None

    def update_supplier(self, supplier_id, **kwargs):
        """
        تحديث معلومات المورد بشكل ديناميكي بناءً على الحقول المُمررة.
        
        **kwargs يمكن أن تشمل: Supplier_Name, Contact_Person, Phone, Email, Website, 
                            Address_Line1, City, Tax_ID_Number, Bank_Account_IBAN, ...
        """
        updates = []
        params = []
        
        # قائمة بالحقول المسموح بتحديثها
        allowed_fields = [
            'Supplier_Name', 'Contact_Person', 'Phone', 'Email', 'Website',
            'Address_Line1', 'Address_Line2', 'City', 'Postal_Code',
            'Tax_ID_Number', 'Commercial_Reg_No', 'Bank_Name', 'Bank_Account_IBAN'
        ]

        for key, value in kwargs.items():
            if key in allowed_fields:
                updates.append(f"{key} = %s")
                params.append(value)
            
        if not updates:
            logging.warning(f"No valid fields provided for supplier update (ID: {supplier_id}).")
            return False

        params.append(supplier_id)
        query = f"UPDATE Suppliers SET {', '.join(updates)} WHERE Supplier_ID = %s AND Deleted_At IS NULL"
        
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(query, tuple(params))
                if cursor.rowcount > 0:
                    logging.info(f"Supplier {supplier_id} updated successfully.")
                    return True
                logging.warning(f"No active supplier found with ID {supplier_id} for update.")
                return False
        except mysql.connector.Error as e:
            logging.error(f"Error updating supplier {supplier_id}: {e}")
            raise

    def get_all_suppliers(self, include_deleted=False):
        """
        جلب جميع الموردين مع جميع تفاصيلهم، مع خيار لتضمين الشركات المحذوفة منطقياً.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                
                query = "SELECT * FROM Suppliers"
                if not include_deleted:
                    query += " WHERE Deleted_At IS NULL"
                query += " ORDER BY Supplier_Name"
                
                cursor.execute(query)
                suppliers = cursor.fetchall()
                logging.info(f"Fetched {len(suppliers)} suppliers.")
                return suppliers
        except mysql.connector.Error as e:
            logging.error(f"Error fetching suppliers: {e}")
            raise

    def get_supplier_deletion_blockers(self, supplier_id):
        """
        Return dict of financial/operational reasons preventing soft-deletion of a supplier.
        """
        blockers = {
            "purchase_orders": 0,
            "payments": 0,
            "credit_notes": 0,
        }
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                cursor.execute(
                    """
                    SELECT COUNT(*) AS cnt FROM Purchase_Orders
                    WHERE Supplier_ID = %s AND Status != 'Cancelled'
                    """,
                    (supplier_id,),
                )
                blockers["purchase_orders"] = int((cursor.fetchone() or {}).get("cnt") or 0)

                try:
                    cursor.execute(
                        "SELECT COUNT(*) AS cnt FROM Supplier_Payments WHERE Supplier_ID = %s",
                        (supplier_id,),
                    )
                    blockers["payments"] = int((cursor.fetchone() or {}).get("cnt") or 0)
                except mysql.connector.Error:
                    pass

                try:
                    cursor.execute(
                        "SELECT COUNT(*) AS cnt FROM Supplier_Credit_Notes WHERE Supplier_ID = %s",
                        (supplier_id,),
                    )
                    blockers["credit_notes"] = int((cursor.fetchone() or {}).get("cnt") or 0)
                except mysql.connector.Error:
                    pass

                cursor.close()
        except mysql.connector.Error as e:
            logging.error(f"Database error checking blockers for supplier {supplier_id}: {e}")
        return blockers

    def soft_delete_supplier(self, supplier_id):
        """
        حذف منطقي (Soft Delete) لمورد — ممنوع تماماً إذا كان مرتبطاً بطلبات شراء أو دفعات أو إشعارات دائنة.
        """
        blockers = self.get_supplier_deletion_blockers(supplier_id)
        if (
            blockers["purchase_orders"] > 0
            or blockers["payments"] > 0
            or blockers["credit_notes"] > 0
        ):
            logging.error(f"Cannot soft delete supplier {supplier_id}. Blockers: {blockers}")
            return False
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = "UPDATE Suppliers SET Deleted_At = %s WHERE Supplier_ID = %s AND Deleted_At IS NULL"
                params = (datetime.now(), supplier_id)
                cursor.execute(query, params)

                if cursor.rowcount > 0:
                    logging.info(f"Supplier {supplier_id} soft deleted successfully.")
                    return True
                logging.warning(f"No active supplier found with ID {supplier_id} for soft deletion.")
                return False
        except mysql.connector.Error as e:
            logging.error(f"Database error while soft deleting supplier {supplier_id}: {e}")
            return False

    # database/managers/supplier_manager.py
