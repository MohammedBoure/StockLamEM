# database/bond_lifecycle_manager/_dispatch/_transporters.py

from typing import Any, Dict, List, Optional

from .._common import (
    logger,
)

class DispatchTransportersMixin:
    """Transporter lookup, creation, and bon assignment."""

    def _resolve_transporter_locked(
        self,
        cursor,
        transporter_id: Optional[int] = None,
        transporter_name: Optional[str] = None,
        transporter_phone: Optional[str] = None,
    ) -> tuple[Optional[int], Optional[str], Optional[str]]:
        """Resolves transporter ID, name, and phone from DB or explicit inputs."""
        t_id = int(transporter_id) if transporter_id else None
        t_name = str(transporter_name or "").strip() or None
        t_phone = str(transporter_phone or "").strip() or None

        if t_id:
            cursor.execute(
                """
                SELECT Transporter_ID, Full_Name, Phone
                FROM Transporters
                WHERE Transporter_ID = %s
                LIMIT 1
                """,
                (t_id,),
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"Transporteur #{t_id} introuvable.")
            t_name = str(row.get("Full_Name") or t_name or "").strip() or None
            if not t_phone:
                t_phone = str(row.get("Phone") or "").strip() or None
        return t_id, t_name, t_phone

    def get_transporters(self, active_only: bool = True) -> List[Dict[str, Any]]:
        """Returns registered transporters/drivers ordered alphabetically."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                self._ensure_transporter_schema(cursor, conn)
                where_sql = "WHERE Deleted_At IS NULL AND Is_Active = 1" if active_only else "WHERE Deleted_At IS NULL"
                cursor.execute(
                    f"""
                    SELECT Transporter_ID, Full_Name, COALESCE(Phone, '') AS Phone,
                           COALESCE(NULLIF(TRIM(CONCAT_WS(' - ', NULLIF(Vehicle_Type, ''), NULLIF(Vehicle_Plate, ''))), ''), COALESCE(Vehicle_Info, '')) AS Vehicle_Info,
                           COALESCE(Vehicle_Type, '') AS Vehicle_Type,
                           COALESCE(Vehicle_Plate, '') AS Vehicle_Plate,
                           COALESCE(Zone_Area, '') AS Zone_Area,
                           COALESCE(Notes, '') AS Notes, Is_Active, Created_At
                    FROM Transporters
                    {where_sql}
                    ORDER BY Full_Name ASC, Transporter_ID ASC
                    """
                )
                return [dict(r) for r in (cursor.fetchall() or [])]
        except Exception as err:
            logger.error(f"Error fetching transporters: {err}")
            return []

    def create_transporter(
        self,
        full_name: str,
        phone: str = "",
        vehicle_info: str = "",
        notes: str = "",
    ) -> Dict[str, Any]:
        """Creates (or reuses by exact name) a transporter/driver record."""
        clean_name = str(full_name or "").strip()
        if not clean_name:
            raise ValueError("Le nom du transporteur est obligatoire.")
        clean_phone = str(phone or "").strip()
        clean_vehicle = str(vehicle_info or "").strip()
        clean_notes = str(notes or "").strip()

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_transporter_schema(cursor, conn)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Transporter_ID, Full_Name, COALESCE(Phone, '') AS Phone,
                       COALESCE(Vehicle_Info, '') AS Vehicle_Info
                FROM Transporters
                WHERE LOWER(TRIM(Full_Name)) = LOWER(%s) AND Deleted_At IS NULL
                LIMIT 1
                """,
                (clean_name,),
            )
            existing = cursor.fetchone()
            if existing:
                if clean_phone and not existing.get("Phone"):
                    cursor.execute(
                        "UPDATE Transporters SET Phone = %s, Is_Active = 1 WHERE Transporter_ID = %s",
                        (clean_phone, existing["Transporter_ID"]),
                    )
                    existing["Phone"] = clean_phone
                else:
                    cursor.execute(
                        "UPDATE Transporters SET Is_Active = 1 WHERE Transporter_ID = %s",
                        (existing["Transporter_ID"],),
                    )
                conn.commit()
                return dict(existing)

            cursor.execute(
                """
                INSERT INTO Transporters (Full_Name, Phone, Vehicle_Info, Vehicle_Type, Notes, Is_Active)
                VALUES (%s, %s, %s, %s, %s, 1)
                """,
                (clean_name, clean_phone or None, clean_vehicle or None, clean_vehicle or None, clean_notes or None),
            )
            new_id = cursor.lastrowid
            conn.commit()
            return {
                "Transporter_ID": new_id,
                "Full_Name": clean_name,
                "Phone": clean_phone,
                "Vehicle_Info": clean_vehicle,
                "Notes": clean_notes,
                "Is_Active": 1,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error creating transporter: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def assign_transporter_to_bon(
        self,
        order_id: int,
        transporter_id: Optional[int] = None,
        transporter_name: Optional[str] = None,
        transporter_phone: Optional[str] = None,
        user_id: int = 1,
        exit_bond_id: Optional[int] = None,
        allow_clear: bool = False,
    ) -> Dict[str, Any]:
        """
        Assigns or updates the transporter/driver on an order (BL / Bon) and its
        associated exit bond (Bon Rouge / Bon de Sortie) without re-scanning items
        or modifying stock.
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_transporter_schema(cursor, conn)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Bond_Type, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order_row = cursor.fetchone()
            if not order_row:
                raise ValueError(f"Bon #{order_id} introuvable.")

            t_id, t_name, t_phone = self._resolve_transporter_locked(
                cursor,
                transporter_id=transporter_id,
                transporter_name=transporter_name,
                transporter_phone=transporter_phone,
            )
            if not t_id and not t_name and not allow_clear:
                raise ValueError("Veuillez sélectionner ou saisir un transporteur.")

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Transporter_ID = %s,
                    Transporter_Name = %s,
                    Transporter_Phone = %s,
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (t_id, t_name, t_phone, int(order_id)),
            )

            target_exit_id = int(exit_bond_id) if exit_bond_id else None
            if not target_exit_id:
                cursor.execute(
                    """
                    SELECT Exit_Bond_ID
                    FROM Delivery_Exit_Bonds
                    WHERE Order_ID = %s AND Exit_Status = 'VALIDATED_EXIT'
                    ORDER BY Exit_Bond_ID DESC
                    LIMIT 1
                    """,
                    (int(order_id),),
                )
                deb_row = cursor.fetchone()
                if deb_row:
                    target_exit_id = int(deb_row["Exit_Bond_ID"])

            if target_exit_id:
                cursor.execute(
                    """
                    UPDATE Delivery_Exit_Bonds
                    SET Transporter_ID = %s,
                        Transporter_Name = %s,
                        Transporter_Phone = %s,
                        Transporter_Assigned_At = NOW(),
                        Transporter_Assigned_By_User_ID = %s
                    WHERE Exit_Bond_ID = %s
                    """,
                    (t_id, t_name, t_phone, int(user_id), target_exit_id),
                )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order_row.get("Order_Number"),
                "exit_bond_id": target_exit_id,
                "transporter_id": t_id,
                "transporter_name": t_name or "",
                "transporter_phone": t_phone or "",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error assigning transporter to bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()
