# waste_reason_manager.py

import mysql.connector
import logging
from .system_logger import log_methods 

@log_methods()
class WasteReasonManager:
    """إدارة عمليات جدول أسباب التلف/الرفض (Waste_Reasons) لتوحيد أسباب خروج المخزون."""

    def __init__(self, db_instance):
        self.db = db_instance

    def get_all_reasons(self, include_inactive=False):
        """
        جلب جميع الأسباب، مع خيار لتضمين الأسباب غير النشطة.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                
                query = "SELECT * FROM Waste_Reasons"
                if not include_inactive:
                    query += " WHERE Is_Active = TRUE"
                query += " ORDER BY Reason_Name"
                
                cursor.execute(query)
                reasons = cursor.fetchall()
                logging.info(f"Fetched {len(reasons)} waste reasons.")
                return reasons
        except mysql.connector.Error as e:
            logging.error(f"Error fetching waste reasons: {e}")
            raise
