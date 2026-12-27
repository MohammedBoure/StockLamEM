# -*- coding: utf-8 -*-
"""
database/transporter_manager.py
===============================
Manages Transporteurs / Livreurs (الشخص المسؤول عن النقل) in Données de Base.
"""

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("StockLam.Database.TransporterManager")


class TransporterManager:
    """Handles CRUD operations on the Transporters table."""

    def __init__(self, db_instance):
        self.db = db_instance
        self._schema_ready = False
        self._ensure_schema()

    def _get_connection(self):
        if hasattr(self.db, "get_raw_connection"):
            conn = self.db.get_raw_connection()
            if conn is not None:
                return conn
        if hasattr(self.db, "get_connection"):
            return self.db.get_connection()
        if hasattr(self.db, "cursor"):
            return self.db
        return None

    def _close_conn(self, conn) -> None:
        if conn is not None and hasattr(self.db, "get_raw_connection"):
            try:
                conn.close()
            except Exception:
                pass

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        conn = self._get_connection()
        if conn is None:
            return
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS Transporters (
                    Transporter_ID INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                    Full_Name VARCHAR(150) NOT NULL,
                    Phone VARCHAR(50) NULL,
                    Vehicle_Info VARCHAR(120) NULL,
                    Vehicle_Type VARCHAR(100) NULL,
                    Vehicle_Plate VARCHAR(60) NULL,
                    ID_Card_Number VARCHAR(80) NULL,
                    Zone_Area VARCHAR(150) NULL,
                    Notes VARCHAR(255) NULL,
                    Is_Active TINYINT(1) NOT NULL DEFAULT 1,
                    Deleted_At DATETIME NULL,
                    Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                    Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    INDEX idx_transporters_name (Full_Name),
                    INDEX idx_transporters_phone (Phone)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cursor.execute("SHOW COLUMNS FROM Transporters")
            existing_cols = {
                str(r.get("Field") if isinstance(r, dict) else r[0]).lower()
                for r in (cursor.fetchall() or [])
            }
            migrations = [
                ("phone", "ALTER TABLE Transporters ADD COLUMN Phone VARCHAR(50) NULL"),
                ("vehicle_info", "ALTER TABLE Transporters ADD COLUMN Vehicle_Info VARCHAR(120) NULL"),
                ("vehicle_type", "ALTER TABLE Transporters ADD COLUMN Vehicle_Type VARCHAR(100) NULL"),
                ("vehicle_plate", "ALTER TABLE Transporters ADD COLUMN Vehicle_Plate VARCHAR(60) NULL"),
                ("id_card_number", "ALTER TABLE Transporters ADD COLUMN ID_Card_Number VARCHAR(80) NULL"),
                ("zone_area", "ALTER TABLE Transporters ADD COLUMN Zone_Area VARCHAR(150) NULL"),
                ("notes", "ALTER TABLE Transporters ADD COLUMN Notes VARCHAR(255) NULL"),
                ("portal_pin", "ALTER TABLE Transporters ADD COLUMN Portal_PIN VARCHAR(12) NULL"),
                ("is_warehouse_approved", "ALTER TABLE Transporters ADD COLUMN Is_Warehouse_Approved TINYINT(1) NOT NULL DEFAULT 0"),
                ("is_active", "ALTER TABLE Transporters ADD COLUMN Is_Active TINYINT(1) NOT NULL DEFAULT 1"),
                ("deleted_at", "ALTER TABLE Transporters ADD COLUMN Deleted_At DATETIME NULL"),
                ("created_at", "ALTER TABLE Transporters ADD COLUMN Created_At DATETIME DEFAULT CURRENT_TIMESTAMP"),
                ("updated_at", "ALTER TABLE Transporters ADD COLUMN Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
            ]
            for col_key, ddl in migrations:
                if col_key not in existing_cols:
                    cursor.execute(ddl)
            conn.commit()
            self._schema_ready = True
        except Exception as err:
            logger.error(f"TransporterManager._ensure_schema error: {err}")
        finally:
            try:
                cursor.close()
            except Exception:
                pass
            self._close_conn(conn)

    @staticmethod
    def _clean(val: Any) -> Optional[str]:
        s = str(val or "").strip()
        return s or None

    def get_all_transporters(self, only_active: bool = True) -> List[Dict[str, Any]]:
        self._ensure_schema()
        conn = self._get_connection()
        if conn is None:
            return []
        cursor = conn.cursor(dictionary=True)
        try:
            where = "WHERE Deleted_At IS NULL"
            if only_active:
                where += " AND Is_Active = 1"
            cursor.execute(
                f"""
                SELECT Transporter_ID, Full_Name, Phone, Vehicle_Type, Vehicle_Plate,
                       ID_Card_Number, Zone_Area, Notes, Portal_PIN,
                       COALESCE(Is_Warehouse_Approved, 0) AS Is_Warehouse_Approved,
                       Is_Active, Created_At, Updated_At
                FROM Transporters
                {where}
                ORDER BY Full_Name ASC, Transporter_ID DESC
                """
            )
            return list(cursor.fetchall() or [])
        except Exception as err:
            logger.error(f"get_all_transporters error: {err}")
            return []
        finally:
            try:
                cursor.close()
            except Exception:
                pass
            self._close_conn(conn)

    def get_transporter_by_id(self, transporter_id: int) -> Optional[Dict[str, Any]]:
        self._ensure_schema()
        conn = self._get_connection()
        if conn is None:
            return None
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                """
                SELECT Transporter_ID, Full_Name, Phone, Vehicle_Type, Vehicle_Plate,
                       ID_Card_Number, Zone_Area, Notes, Portal_PIN,
                       COALESCE(Is_Warehouse_Approved, 0) AS Is_Warehouse_Approved,
                       Is_Active, Created_At, Updated_At
                FROM Transporters
                WHERE Transporter_ID = %s AND Deleted_At IS NULL
                LIMIT 1
                """,
                (int(transporter_id),),
            )
            return cursor.fetchone()
        except Exception as err:
            logger.error(f"get_transporter_by_id error: {err}")
            return None
        finally:
            try:
                cursor.close()
            except Exception:
                pass
            self._close_conn(conn)

    def search_transporters(self, query: str) -> List[Dict[str, Any]]:
        q = str(query or "").strip().lower()
        rows = self.get_all_transporters(only_active=True)
        if not q:
            return rows
        return [
            r for r in rows
            if any(
                q in str(r.get(k) or "").lower()
                for k in ("Full_Name", "Phone", "Vehicle_Type", "Vehicle_Plate", "ID_Card_Number", "Zone_Area", "Notes")
            )
        ]

    def add_transporter(self, data: Dict[str, Any]) -> int:
        self._ensure_schema()
        full_name = str((data or {}).get("Full_Name") or "").strip()
        if not full_name:
            raise ValueError("Le nom complet du responsable transport est obligatoire.")

        phone_clean = self._clean(data.get("Phone"))
        import secrets
        raw_pin = str(data.get("Portal_PIN") or "").strip()
        portal_pin = raw_pin if (raw_pin.isdigit() and 4 <= len(raw_pin) <= 6) else f"{secrets.randbelow(9000) + 1000}"

        conn = self._get_connection()
        if conn is None:
            raise RuntimeError("Connexion base de données indisponible.")
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                """
                INSERT INTO Transporters
                    (Full_Name, Phone, Vehicle_Type, Vehicle_Plate, ID_Card_Number, Zone_Area, Notes, Portal_PIN, Is_Warehouse_Approved, Is_Active)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    full_name,
                    phone_clean,
                    self._clean(data.get("Vehicle_Type")),
                    self._clean(data.get("Vehicle_Plate")),
                    self._clean(data.get("ID_Card_Number")),
                    self._clean(data.get("Zone_Area")),
                    self._clean(data.get("Notes")),
                    portal_pin,
                    1 if data.get("Is_Warehouse_Approved", False) else 0,
                    1 if data.get("Is_Active", True) else 0,
                ),
            )
            new_id = int(cursor.lastrowid)
            conn.commit()
            # Auto-provision official Driver Portal login account (phone + hashed PIN)
            if phone_clean:
                try:
                    from api.driver_portal import set_driver_pin
                    set_driver_pin(self.db, full_name, phone_clean, portal_pin)
                except Exception as pin_err:
                    logger.warning(f"Could not sync auto-PIN to Driver_Portal_Accounts: {pin_err}")
            return new_id
        except Exception:
            conn.rollback()
            raise
        finally:
            try:
                cursor.close()
            except Exception:
                pass
            self._close_conn(conn)

    def update_transporter(self, transporter_id: int, data: Dict[str, Any]) -> bool:
        self._ensure_schema()
        full_name = str((data or {}).get("Full_Name") or "").strip()
        if not full_name:
            raise ValueError("Le nom complet du responsable transport est obligatoire.")

        phone_clean = self._clean(data.get("Phone"))
        import secrets
        raw_pin = str(data.get("Portal_PIN") or "").strip()
        portal_pin = raw_pin if (raw_pin.isdigit() and 4 <= len(raw_pin) <= 6) else (f"{secrets.randbelow(9000) + 1000}" if phone_clean else None)

        conn = self._get_connection()
        if conn is None:
            raise RuntimeError("Connexion base de données indisponible.")
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                """
                UPDATE Transporters
                SET Full_Name = %s,
                    Phone = %s,
                    Vehicle_Type = %s,
                    Vehicle_Plate = %s,
                    ID_Card_Number = %s,
                    Zone_Area = %s,
                    Notes = %s,
                    Portal_PIN = %s,
                    Is_Warehouse_Approved = %s,
                    Is_Active = %s
                WHERE Transporter_ID = %s AND Deleted_At IS NULL
                """,
                (
                    full_name,
                    phone_clean,
                    self._clean(data.get("Vehicle_Type")),
                    self._clean(data.get("Vehicle_Plate")),
                    self._clean(data.get("ID_Card_Number")),
                    self._clean(data.get("Zone_Area")),
                    self._clean(data.get("Notes")),
                    portal_pin,
                    1 if data.get("Is_Warehouse_Approved", False) else 0,
                    1 if data.get("Is_Active", True) else 0,
                    int(transporter_id),
                ),
            )
            conn.commit()
            if phone_clean and portal_pin:
                try:
                    from api.driver_portal import set_driver_pin
                    set_driver_pin(self.db, full_name, phone_clean, portal_pin)
                except Exception as pin_err:
                    logger.warning(f"Could not sync updated PIN to Driver_Portal_Accounts: {pin_err}")
            return cursor.rowcount > 0
        except Exception:
            conn.rollback()
            raise
        finally:
            try:
                cursor.close()
            except Exception:
                pass
            self._close_conn(conn)

    def delete_transporter(self, transporter_id: int) -> bool:
        self._ensure_schema()
        conn = self._get_connection()
        if conn is None:
            raise RuntimeError("Connexion base de données indisponible.")
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "UPDATE Transporters SET Deleted_At = NOW(), Is_Active = 0 WHERE Transporter_ID = %s",
                (int(transporter_id),),
            )
            conn.commit()
            return cursor.rowcount > 0
        except Exception:
            conn.rollback()
            raise
        finally:
            try:
                cursor.close()
            except Exception:
                pass
            self._close_conn(conn)
