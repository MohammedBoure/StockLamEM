# database/location_manager.py

import mysql.connector
import logging
from typing import List, Dict, Optional
from .system_logger import log_methods 

@log_methods()
class LocationManager:
    def __init__(self, db_instance):
        self.db = db_instance

    # ============================================================
    #  1. دوال العرض والبحث (View & Fetch)
    # ============================================================

    def get_all_locations(self) -> List[Dict]:
        """
        جلب جميع المواقع بتنسيق مسطح مع المسار الكامل للاسم.
        مثال: 'Bâtiment A > Salle 1 > Frigo 2'
        هذه الدالة هي التي كانت تسبب الخطأ سابقاً.
        """
        return self.get_all_locations_flat()

    def get_location_by_id(self, location_id: int) -> Optional[Dict]:
        """جلب تفاصيل موقع واحد."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT l.*, lt.Type_Name 
                    FROM Locations l
                    LEFT JOIN Location_Types lt ON l.Type_ID = lt.Type_ID
                    WHERE l.Location_ID = %s AND l.Deleted_At IS NULL
                """
                cursor.execute(query, (location_id,))
                return cursor.fetchone()
        except mysql.connector.Error as e:
            logging.error(f"Error fetching location by ID {location_id}: {e}")
            return None

    def _fetch_all_raw_locations(self) -> List[Dict]:
        """جلب البيانات الخام من قاعدة البيانات."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT l.*, t.Type_Name 
                    FROM Locations l
                    LEFT JOIN Location_Types t ON l.Type_ID = t.Type_ID
                    WHERE l.Deleted_At IS NULL 
                    ORDER BY l.Location_Name ASC
                """
                cursor.execute(query)
                return cursor.fetchall()
        except mysql.connector.Error: return []

    def get_all_locations_flat(self) -> List[Dict]:
        """
        بناء قائمة مسطحة حيث يتم تعديل الاسم ليحتوي على المسار الكامل.
        مثال: الابن يصبح 'الأب > الابن'
        """
        raw_list = self._fetch_all_raw_locations()
        if not raw_list: return []

        # إنشاء قواميس للبحث السريع
        id_to_name = {item['Location_ID']: item['Location_Name'] for item in raw_list}
        id_to_parent = {item['Location_ID']: item['Parent_Location_ID'] for item in raw_list}

        # بناء المسار لكل عنصر
        for item in raw_list:
            path = item['Location_Name']
            parent_id = item['Parent_Location_ID']
            depth = 0
            
            # الصعود للأعلى حتى 10 مستويات كحد أقصى لمنع التكرار اللانهائي
            while parent_id and parent_id in id_to_name and depth < 10:
                parent_name = id_to_name[parent_id]
                path = f"{parent_name} > {path}"
                parent_id = id_to_parent[parent_id]
                depth += 1
                
            item['Location_Name'] = path # تحديث الاسم ليكون المسار الكامل

        # إعادة ترتيب القائمة أبجدياً حسب المسار الجديد
        return sorted(raw_list, key=lambda x: x['Location_Name'])

    def get_location_hierarchy(self) -> List[Dict]:
        """بناء هيكل شجري (للـ TreeView)."""
        raw_list = self._fetch_all_raw_locations()
        node_map = {item['Location_ID']: item for item in raw_list}
        for item in raw_list: item['children'] = []
        
        roots = []
        for item in raw_list:
            parent_id = item.get('Parent_Location_ID')
            if parent_id and parent_id in node_map:
                node_map[parent_id]['children'].append(item)
            else:
                roots.append(item)
        return roots

    # ============================================================
    #  2. إدارة أنواع المواقع (Location Types CRUD)
    # ============================================================

    # ============================================================
    #  3. إدارة المواقع (Locations CRUD)
    # ============================================================
    def get_pos_locations(self) -> List[Dict]:
        """
        جلب المواقع المخصصة والمؤهلة للبيع في نقطة البيع (POS) فقط.
        (Visibility = 'Public' AND Allow_POS_Sales = TRUE)
        """
        raw_list = self.get_all_locations_flat()
        return [
            loc for loc in raw_list 
            if loc.get('Visibility') == 'Public' and loc.get('Allow_POS_Sales')
        ]

    @staticmethod
    def resolve_default_location_id(cursor) -> int:
        """Return the first active location ID or create a default location."""
        cursor.execute(
            "SELECT Location_ID FROM Locations WHERE Deleted_At IS NULL ORDER BY Location_ID ASC LIMIT 1"
        )
        row = cursor.fetchone()
        if row:
            return int(row[0] if not isinstance(row, dict) else row["Location_ID"])
        cursor.execute(
            "INSERT INTO Locations (Location_Name, Temperature_Zone) VALUES (%s, %s)",
            ("Stock Principal", "Room Temp"),
        )
        return int(cursor.lastrowid)
