# ui/managers/packaging_unit_manager.py

import mysql.connector
import logging
from .system_logger import log_methods 

@log_methods()
class PackagingUnitManager:
    """
    إدارة عمليات جدول وحدات التغليف والتخزين (Packaging_Units).
    يستخدم لتحديد وحدات مثل: Carton, Box, Kit, Test, Trest...
    """

    def __init__(self, db_instance):
        self.db = db_instance

    def get_all_units(self, include_deleted=False):
        """
        جلب جميع الوحدات لملء القوائم المنسدلة (ComboBox).
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = "SELECT * FROM Packaging_Units"
                if not include_deleted:
                    query += " WHERE Deleted_At IS NULL"
                query += " ORDER BY Unit_Name"
                
                cursor.execute(query)
                return cursor.fetchall()
        except mysql.connector.Error as e:
            logging.error(f"Error fetching packaging units: {e}")
            raise
