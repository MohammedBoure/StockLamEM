# database/bond_lifecycle_manager/_dispatch.py

import hashlib
import logging
import random
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

import mysql.connector

from ..document_code_generator import (
    format_invoice_number,
    format_sequential_code,
    next_sequential_code,
)
from ..serial_tracking_manager import SerialTrackingManager
from ._common import (
    SecurityViolationException,
    SplitPaymentMismatchException,
    StateCollisionException,
    _verify_password_secret,
    logger,
)


class BondDispatchMixin:
    """Dispatch Exit Bonds, transporters, and product returns."""

    # =========================================================================
    # 4. DISPATCH DESK (مكتب إخراج السلع والمخزن - Bon de Sortie)
    # =========================================================================

    def validate_and_dispatch_serials(
        self,
        order_id: int,
        invoice_id: int,
        storekeeper_user_id: int,
        scanned_serial_numbers: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Executes physical serial assignment and issues a Bon de Sortie (سند الخروج) at the Dispatch Desk.
        - Uses pessimistic row-level locking (SELECT ... FOR UPDATE) on Product_Serials.
        - Prevents double-dispatch race conditions across concurrent loading docks (StateCollisionException).
        - Zero cash impact (strictly logistical).
        - Activates customer warranty clock and decrements physical & theoretical batch stock.
        """
        if not scanned_serial_numbers:
            raise ValueError("At least one scanned serial number is required to emit a Bon de Sortie.")

        max_retries = 3
        for attempt in range(max_retries):
            conn = self._get_connection()
            cursor = conn.cursor(dictionary=True)
            try:
                self._ensure_transporter_schema(cursor, conn)
                self._safe_start_transaction(conn)

                cursor.execute(
                    """
                    SELECT Order_ID, Status, Bond_Type, Client_ID
                    FROM Sales_Orders_Theoretical
                    WHERE Order_ID = %s
                    FOR UPDATE
                    """,
                    (int(order_id),),
                )
                order_row = cursor.fetchone()
                if order_row:
                    st = order_row.get("Status")
                    if st in ("CANCELLED", "REJECTED"):
                        raise SecurityViolationException(
                            f"Sortie physique non autorisée : La commande #{order_id} est annulée/rejetée ({st})."
                        )

                exit_num, exit_seq, exit_yy = next_sequential_code(
                    cursor,
                    "Delivery_Exit_Bonds",
                    "Exit_Bond_Number",
                    "BS",
                )
                gate_pass = format_sequential_code("GATE", exit_seq, year_2d=exit_yy)

                for _attempt in range(10):
                    try:
                        cursor.execute(
                            """
                            INSERT INTO Delivery_Exit_Bonds (
                                Exit_Bond_Number, Order_ID, Invoice_ID, Storekeeper_User_ID,
                                Security_Gate_Pass_Barcode, Exit_Status
                            ) VALUES (%s, %s, %s, %s, %s, 'VALIDATED_EXIT')
                            """,
                            (exit_num, int(order_id), int(invoice_id), int(storekeeper_user_id), gate_pass),
                        )
                        break
                    except mysql.connector.Error as err:
                        if getattr(err, "errno", None) == 1062:
                            exit_seq += 1
                            exit_num = format_sequential_code("BS", exit_seq, year_2d=exit_yy)
                            gate_pass = format_sequential_code("GATE", exit_seq, year_2d=exit_yy)
                            continue
                        raise
                exit_bond_id = cursor.lastrowid

                seen_serials = set()
                for scan in scanned_serial_numbers:
                    line_id = int(scan["order_line_id"])
                    sn_clean = SerialTrackingManager.sanitize_serial_number(scan["serial_number"])
                    if sn_clean in seen_serials:
                        raise StateCollisionException(f"Duplicate scan of serial '{sn_clean}' in the same exit voucher.")
                    seen_serials.add(sn_clean)

                    # Lock theoretical order line
                    cursor.execute(
                        """
                        SELECT Product_ID, Quantity_Ordered, Quantity_Dispatched
                        FROM Sales_Order_Lines_Theoretical
                        WHERE Line_ID = %s
                        FOR UPDATE
                        """,
                        (line_id,),
                    )
                    line = cursor.fetchone()
                    if not line:
                        raise ValueError(f"Order line {line_id} not found.")

                    # Lock physical serial record with SELECT ... FOR UPDATE
                    cursor.execute(
                        """
                        SELECT Serial_ID, Product_ID, Batch_ID, Status
                        FROM Product_Serials
                        WHERE Serial_Number = %s
                        FOR UPDATE
                        """,
                        (sn_clean,),
                    )
                    serial_record = cursor.fetchone()

                    if not serial_record:
                        raise ValueError(f"Serial number '{sn_clean}' does not exist in master registry.")
                    if serial_record["Status"] != "IN_STOCK":
                        raise StateCollisionException(
                            f"Serial '{sn_clean}' is not IN_STOCK (Current Status: {serial_record['Status']})."
                        )
                    if int(serial_record["Product_ID"]) != int(line["Product_ID"]):
                        raise ValueError(
                            f"Model mismatch: Serial '{sn_clean}' belongs to Product {serial_record['Product_ID']}, "
                            f"expected Product {line['Product_ID']}."
                        )

                    serial_id = serial_record["Serial_ID"]
                    batch_id = serial_record["Batch_ID"]

                    # A. Bind serial to Delivery_Exit_Serials
                    cursor.execute(
                        """
                        INSERT INTO Delivery_Exit_Serials (
                            Exit_Bond_ID, Order_Line_ID, Product_ID, Serial_ID,
                            Scanned_Barcode, Scanned_By_User_ID
                        ) VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (exit_bond_id, line_id, int(line["Product_ID"]), serial_id, sn_clean, int(storekeeper_user_id)),
                    )

                    # B. Update Serial Status to DISPATCHED and initiate warranty
                    cursor.execute(
                        """
                        UPDATE Product_Serials
                        SET Status = 'DISPATCHED',
                            Customer_Warranty_Start = CURRENT_DATE(),
                            Customer_Warranty_End = DATE_ADD(CURRENT_DATE(), INTERVAL 24 MONTH),
                            Original_Sales_Invoice_ID = %s
                        WHERE Serial_ID = %s
                        """,
                        (int(invoice_id), serial_id),
                    )

                    # C. Record Immutable Serial History
                    cursor.execute(
                        """
                        INSERT INTO Product_Serial_History (
                            Serial_ID, Previous_Status, New_Status, Voucher_Type,
                            Voucher_ID, Changed_By_User_ID, Action_Notes
                        ) VALUES (%s, 'IN_STOCK', 'DISPATCHED', 'BON_SORTIE', %s, %s, 'Exit Desk Physical Scan')
                        """,
                        (serial_id, exit_bond_id, int(storekeeper_user_id)),
                    )

                    # D. Decrement Physical & Theoretical Inventory on Batch
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Quantity_Current = GREATEST(0, Quantity_Current - 1),
                            Theoretical_Reserved_Qty = GREATEST(0, COALESCE(Theoretical_Reserved_Qty, 1) - 1)
                        WHERE Batch_ID = %s
                        """,
                        (batch_id,),
                    )

                    # E. Increment line dispatched counter
                    cursor.execute(
                        """
                        UPDATE Sales_Order_Lines_Theoretical
                        SET Quantity_Dispatched = Quantity_Dispatched + 1
                        WHERE Line_ID = %s
                        """,
                        (line_id,),
                    )

                    # F. Record Physical Exit in Stock_Movement_Log (Traçabilité)
                    try:
                        cursor.execute(
                            "SELECT SUM(Quantity_Current) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                            (int(line["Product_ID"]),),
                        )
                        stk_row = cursor.fetchone()
                        stk_after = (stk_row.get("Total_Stock") if isinstance(stk_row, dict) else stk_row[0]) if stk_row else 0
                        cursor.execute(
                            """
                            INSERT INTO Stock_Movement_Log (
                                Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                Notes, User_ID, Transaction_Date, Stock_After
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s)
                            """,
                            (
                                int(line["Product_ID"]),
                                batch_id,
                                'Sale',
                                -1,
                                'Pièce',
                                f"Bon de Sortie {exit_num} - N° Série: {sn_clean} (Réf Commande #{order_id})",
                                int(storekeeper_user_id),
                                stk_after,
                            ),
                        )
                    except Exception as log_err:
                        logger.warning(f"Could not record Stock_Movement_Log for serial exit {sn_clean}: {log_err}")

                # Update order status (if Bon de Livraison still has COD remaining, mark DISPATCHED_PENDING_COD)
                cursor.execute(
                    """
                    SELECT Bond_Type FROM Sales_Orders_Theoretical WHERE Order_ID = %s
                    """,
                    (int(order_id),),
                )
                ord_row = cursor.fetchone()
                next_status = "COMPLETED"
                if ord_row and ord_row.get("Bond_Type") == "BON_LIVRAISON":
                    cursor.execute(
                        "SELECT Amount_Remaining_Credit FROM Sales_Invoices WHERE Invoice_ID = %s",
                        (int(invoice_id),),
                    )
                    inv_row = cursor.fetchone()
                    if inv_row and Decimal(str(inv_row.get("Amount_Remaining_Credit") or "0.00")) > Decimal("0.00"):
                        next_status = "DISPATCHED_PENDING_COD"

                cursor.execute(
                    """
                    UPDATE Sales_Orders_Theoretical
                    SET Status = %s
                    WHERE Order_ID = %s
                    """,
                    (next_status, int(order_id)),
                )

                conn.commit()
                return {
                    "success": True,
                    "exit_bond_id": exit_bond_id,
                    "exit_bond_number": exit_num,
                    "gate_pass": gate_pass,
                    "financial_impact": "NONE",
                    "order_status": next_status,
                }
            except mysql.connector.Error as db_err:
                conn.rollback()
                if getattr(db_err, "errno", None) in (1213, 1205) and attempt < max_retries - 1:
                    wait_sec = ((2 ** attempt) * 0.025) + random.uniform(0.0, 0.015)
                    time.sleep(wait_sec)
                    continue
                raise
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
                if hasattr(self.db, "get_raw_connection"):
                    conn.close()

    # =========================================================================
    # 4.1 TRANSPORTER / CHAUFFEUR MANAGEMENT & ASSIGNMENT ON BL / BON ROUGE
    # =========================================================================

    def _record_jijel_supplier_pull_locked(
        self,
        cursor,
        items: List[Dict[str, Any]],
        order_number: str,
        exit_bond_number: str,
        user_id: int = 1,
    ) -> Optional[int]:
        """Auto-register items pulled from محل جيجل كنيوة under Supplier 'Magasin Jijel' in Reception_Log."""
        if not items:
            return None
        # Ensure supplier "Magasin Jijel" exists (reuse if already created)
        cursor.execute(
            """
            SELECT Supplier_ID FROM Suppliers
            WHERE Deleted_At IS NULL
              AND (LOWER(TRIM(Supplier_Name)) = 'magasin jijel' OR Supplier_Name LIKE '%جيجل%')
            ORDER BY Supplier_ID ASC
            LIMIT 1
            """
        )
        sup_row = cursor.fetchone()
        if sup_row:
            sup_id = int(sup_row["Supplier_ID"] if isinstance(sup_row, dict) else sup_row[0])
        else:
            cursor.execute(
                """
                INSERT INTO Suppliers (Supplier_Name, Address_Line1, City)
                VALUES (%s, %s, %s)
                """,
                ("Magasin Jijel", "محل جيجل كنيوة — مدخل الكازينو", "Jijel"),
            )
            sup_id = int(cursor.lastrowid)

        qty_by_pid: Dict[int, int] = {}
        for it in items:
            pid = int(it.get("product_id") or 0)
            if pid > 0:
                qty_by_pid[pid] = qty_by_pid.get(pid, 0) + 1
        if not qty_by_pid:
            return None

        total_cost = Decimal("0.00")
        summary_parts: List[str] = []
        for pid, qty in qty_by_pid.items():
            cursor.execute("SELECT Product_Name FROM Products_Master WHERE Product_ID = %s LIMIT 1", (pid,))
            p_row = cursor.fetchone()
            p_name = (p_row["Product_Name"] if isinstance(p_row, dict) else p_row[0]) if p_row else f"#{pid}"
            cursor.execute(
                """
                SELECT Unit_Price_Received
                FROM Inventory_Batches
                WHERE Product_ID = %s AND Unit_Price_Received > 0
                ORDER BY Batch_ID DESC
                LIMIT 1
                """,
                (pid,),
            )
            c_row = cursor.fetchone()
            unit_cost = Decimal(str((c_row["Unit_Price_Received"] if isinstance(c_row, dict) else c_row[0]) if c_row else "0.00")).quantize(Decimal("0.01"))
            line_cost = (unit_cost * qty).quantize(Decimal("0.01"))
            total_cost += line_cost
            summary_parts.append(f"{p_name} × {qty} ({unit_cost} DA)")

        notes = f"سحب تلقائي من محل جيجل كنيوة — الطلب {order_number}: " + " | ".join(summary_parts)
        cursor.execute(
            """
            INSERT INTO Reception_Log (
                Supplier_Invoice_Ref, Supplier_BL_Ref, Document_Type, Reception_Date,
                Supplier_ID, Invoice_Total_HT, Invoice_Total_TVA, Invoice_Total_TTC,
                Status, Variance_Notes, Receiver_User_ID, Total_Discount
            ) VALUES (%s, %s, %s, NOW(), %s, %s, 0.00, %s, 'Completed', %s, %s, 0.00)
            """,
            (
                str(order_number or "")[:60],
                str(exit_bond_number or "")[:60],
                "BL",
                sup_id,
                total_cost,
                total_cost,
                notes[:500],
                int(user_id or 1),
            ),
        )
        return int(cursor.lastrowid)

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

    def validate_and_dispatch_items(
        self,
        order_id: int,
        invoice_id: int,
        storekeeper_user_id: int,
        scanned_items: List[Dict[str, Any]],
        exit_doc_type: str = "BON_SORTIE",
        force_admin_exit: bool = False,
        admin_user_id: Optional[int] = None,
        admin_pin_or_pwd: str = "",
        force_reason: str = "",
        transporter_id: Optional[int] = None,
        transporter_name: Optional[str] = None,
        transporter_phone: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Dispatches physical items for a confirmed order at Sortie Magasin and issues either
        a 'Bon de Sortie' (BON_SORTIE) or a 'Bon Rouge' (BON_ROUGE).
        Supports BOTH:
          - Product / Réf barcode tracking (decrements Inventory_Batches FIFO for Product_ID)
          - Unique Serial Number tracking (when scanned_code matches an IN_STOCK Product_Serials row)
          - Admin-authorized forced physical exit (`force_admin_exit=True`) requiring valid
            Administrator credentials and explicit authorization permission.
        """
        if not force_admin_exit and not scanned_items:
            raise ValueError("Au moins un article scanné est requis pour valider la sortie.")

        norm_doc_type = str(exit_doc_type or "BON_SORTIE").strip().upper()
        if norm_doc_type not in ("BON_SORTIE", "BON_ROUGE"):
            norm_doc_type = "BON_SORTIE"

        max_retries = 3
        for attempt in range(max_retries):
            conn = self._get_connection()
            cursor = conn.cursor(dictionary=True)
            try:
                self._ensure_transporter_schema(cursor, conn)
                self._safe_start_transaction(conn)

                admin_username = None
                if force_admin_exit:
                    if not admin_user_id or not str(admin_pin_or_pwd or "").strip():
                        raise SecurityViolationException(
                            "Authentification Administrateur requise pour forcer la sortie physique."
                        )
                    cursor.execute(
                        """
                        SELECT User_ID, Username, Password, Role, Permissions
                        FROM Users
                        WHERE User_ID = %s AND Is_Active = 1
                        """,
                        (int(admin_user_id),),
                    )
                    admin = cursor.fetchone()
                    if not admin:
                        raise SecurityViolationException("Compte Administrateur introuvable ou inactif.")

                    perms_raw = admin.get("Permissions") or {}
                    if isinstance(perms_raw, str):
                        import json
                        try:
                            perms_raw = json.loads(perms_raw)
                        except Exception:
                            perms_raw = {}

                    allowed_keys = (
                        "tab_desk_dispatch_force_auth",
                        "tab_inv_stock_auth",
                        "tab_desk_credit_auth",
                        "CREDIT_ADMIN_AUTHORIZE",
                    )
                    has_force_perm = bool(
                        isinstance(perms_raw, dict) and any(bool(perms_raw.get(k)) for k in allowed_keys)
                    )
                    if not has_force_perm:
                        raise SecurityViolationException(
                            "Sortie forcée refusée : ce compte ne dispose pas de la permission Administrateur requise."
                        )

                    stored_pwd = admin.get("Password") or admin.get("Password_Hash") or ""
                    if not _verify_password_secret(str(admin_pin_or_pwd), stored_pwd):
                        raise SecurityViolationException("Mot de passe / PIN Administrateur invalide.")
                    admin_username = str(admin.get("Username") or f"User#{admin_user_id}")

                cursor.execute(
                    """
                    SELECT Order_ID, Order_Number, Status, Bond_Type, Client_ID
                    FROM Sales_Orders_Theoretical
                    WHERE Order_ID = %s
                    FOR UPDATE
                    """,
                    (int(order_id),),
                )
                order_row = cursor.fetchone()
                if not order_row:
                    raise ValueError(f"Bon #{order_id} introuvable.")
                st = str(order_row.get("Status") or "")
                b_type_row = str(order_row.get("Bond_Type") or "").upper()
                if b_type_row == "BON_VERSEMENT":
                    raise SecurityViolationException(
                        f"Sortie physique non autorisée : Un Bon Versement (#{order_id}) ne passe pas par la sortie magasin."
                    )
                if st in ("CANCELLED", "REJECTED"):
                    raise SecurityViolationException(
                        f"Sortie physique non autorisée : La commande #{order_id} est annulée/rejetée ({st})."
                    )
                _allowed_dispatch_statuses = (
                    "PAID_PENDING_DISPATCH",
                    "APPROVED_CREDIT_PENDING_DISPATCH",
                    "APPROVED_LIVRAISON_PENDING_DISPATCH",
                    "PARTIALLY_DISPATCHED",
                )
                if st not in _allowed_dispatch_statuses:
                    raise SecurityViolationException(
                        f"Sortie physique refusée : le bon #{order_id} n'est pas validé en Caisse "
                        f"(Statut: {st}). Il doit être Payé complet (PC), Paiement à la Livraison (PL), "
                        f"ou Crédit approuvé Admin (CR)."
                    )

                self._ensure_split_dispatch_lines_for_order(cursor, int(order_id))

                items_to_dispatch = list(scanned_items or [])
                if force_admin_exit and not items_to_dispatch:
                    cursor.execute(
                        """
                        SELECT Line_ID, Product_ID, Quantity_Ordered, Quantity_Dispatched
                        FROM Sales_Order_Lines_Theoretical
                        WHERE Order_ID = %s
                        FOR UPDATE
                        """,
                        (int(order_id),),
                    )
                    for l_row in cursor.fetchall() or []:
                        rem_q = max(0, int(l_row.get("Quantity_Ordered") or 0) - int(l_row.get("Quantity_Dispatched") or 0))
                        for _ in range(rem_q):
                            items_to_dispatch.append(
                                {
                                    "order_line_id": int(l_row["Line_ID"]),
                                    "product_id": int(l_row["Product_ID"]),
                                    "scanned_code": "FORCE_ADMIN_EXIT",
                                }
                            )
                if not items_to_dispatch:
                    raise ValueError("Aucun article restant à sortir pour ce bon.")

                # Resolve valid Invoice_ID if not provided
                resolved_inv_id = int(invoice_id or 0)
                if resolved_inv_id <= 0:
                    cursor.execute(
                        "SELECT Invoice_ID FROM Sales_Invoices WHERE Order_ID = %s AND Status != 'Cancelled' ORDER BY Invoice_ID DESC LIMIT 1",
                        (int(order_id),),
                    )
                    inv_lookup = cursor.fetchone()
                    resolved_inv_id = int(inv_lookup["Invoice_ID"]) if inv_lookup else int(order_id)

                prefix = "BRG" if norm_doc_type == "BON_ROUGE" else "BS"
                exit_num = f"{prefix}-{datetime.now().strftime('%Y%m%d')}-{order_id}-{int(datetime.now().timestamp() * 1000) % 10000:04d}"
                gate_pass = f"GATE-{hashlib.sha1(exit_num.encode('utf-8')).hexdigest()[:12].upper()}"
                doc_label = "Bon Rouge" if norm_doc_type == "BON_ROUGE" else "Bon de Sortie"
                clean_reason = str(force_reason or "").strip() or "Sortie physique forcée par Administrateur"
                logistics_note = f"Type: {norm_doc_type} ({doc_label})"
                if force_admin_exit:
                    logistics_note += f" | SORTIE FORCÉE ADMIN ({admin_username}, ID:{admin_user_id}) : {clean_reason}"

                t_id, t_name, t_phone = self._resolve_transporter_locked(
                    cursor,
                    transporter_id=transporter_id,
                    transporter_name=transporter_name,
                    transporter_phone=transporter_phone,
                )

                cursor.execute(
                    """
                    INSERT INTO Delivery_Exit_Bonds (
                        Exit_Bond_Number, Order_ID, Invoice_ID, Storekeeper_User_ID,
                        Security_Gate_Pass_Barcode, Exit_Status,
                        Transporter_ID, Transporter_Name, Transporter_Phone,
                        Transporter_Assigned_At, Transporter_Assigned_By_User_ID,
                        Logistics_Notes
                    ) VALUES (%s, %s, %s, %s, %s, 'VALIDATED_EXIT', %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        exit_num,
                        int(order_id),
                        resolved_inv_id,
                        int(storekeeper_user_id),
                        gate_pass,
                        t_id,
                        t_name,
                        t_phone,
                        datetime.now() if (t_id or t_name) else None,
                        int(storekeeper_user_id) if (t_id or t_name) else None,
                        logistics_note,
                    ),
                )
                exit_bond_id = cursor.lastrowid

                seen_serials = set()
                jijel_pull_items: List[Dict[str, Any]] = []
                for scan in items_to_dispatch:
                    line_id = int(scan["order_line_id"])
                    code_raw = str(scan.get("scanned_code") or scan.get("serial_number") or "").strip()
                    is_forced_item = force_admin_exit and code_raw.upper() in ("", "FORCE_ADMIN_EXIT")
                    sn_clean = "" if is_forced_item else (SerialTrackingManager.sanitize_serial_number(code_raw) if code_raw else "")

                    cursor.execute(
                        """
                        SELECT Line_ID, Product_ID, Quantity_Ordered, Quantity_Dispatched, Unit_Price_TTC,
                               COALESCE(Fulfillment_Source, 'TAHER') AS Fulfillment_Source
                        FROM Sales_Order_Lines_Theoretical
                        WHERE Line_ID = %s
                        FOR UPDATE
                        """,
                        (line_id,),
                    )
                    line = cursor.fetchone()
                    if not line:
                        raise ValueError(f"Ligne de commande #{line_id} introuvable.")

                    line_src = str(line.get("Fulfillment_Source") or "TAHER").strip().upper()
                    is_external_source = line_src != "TAHER" or code_raw.upper().startswith("EXTERNAL_")
                    if is_external_source:
                        # External pickup (محل جيجل كنيوة / مخزن بوشرقة): mark dispatched WITHOUT touching Taher stock/serials
                        cursor.execute(
                            """
                            UPDATE Sales_Order_Lines_Theoretical
                            SET Quantity_Dispatched = Quantity_Dispatched + 1
                            WHERE Line_ID = %s
                            """,
                            (line_id,),
                        )
                        if line_src == "JIJEL_CASINO" or "JIJEL" in code_raw.upper():
                            jijel_pull_items.append({"product_id": int(line["Product_ID"])})
                        continue

                    prod_id = int(line["Product_ID"])
                    unit_sale_ttc = Decimal(str(line.get("Unit_Price_TTC") or "0.00")).quantize(Decimal("0.01"))

                    # Check if scanned code is a registered unique serial in Product_Serials
                    serial_record = None
                    if sn_clean:
                        cursor.execute(
                            """
                            SELECT Serial_ID, Product_ID, Batch_ID, Status
                            FROM Product_Serials
                            WHERE Serial_Number = %s
                            FOR UPDATE
                            """,
                            (sn_clean,),
                        )
                        serial_record = cursor.fetchone()

                    if serial_record:
                        if sn_clean in seen_serials:
                            raise StateCollisionException(f"Double scan du N° de Série '{sn_clean}' sur le même bon.")
                        seen_serials.add(sn_clean)
                        if serial_record["Status"] != "IN_STOCK":
                            raise StateCollisionException(
                                f"N° de Série '{sn_clean}' non disponible en stock (Statut: {serial_record['Status']})."
                            )
                        if int(serial_record["Product_ID"]) != prod_id:
                            raise ValueError(
                                f"Incohérence modèle : le N° de Série '{sn_clean}' appartient au produit #{serial_record['Product_ID']}, attendu #{prod_id}."
                            )

                        serial_id = serial_record["Serial_ID"]
                        batch_id = serial_record["Batch_ID"]

                        cursor.execute(
                            """
                            INSERT INTO Delivery_Exit_Serials (
                                Exit_Bond_ID, Order_Line_ID, Product_ID, Serial_ID,
                                Scanned_Barcode, Scanned_By_User_ID
                            ) VALUES (%s, %s, %s, %s, %s, %s)
                            """,
                            (exit_bond_id, line_id, prod_id, serial_id, sn_clean, int(storekeeper_user_id)),
                        )
                        cursor.execute(
                            """
                            UPDATE Product_Serials
                            SET Status = 'DISPATCHED',
                                Customer_Warranty_Start = CURRENT_DATE(),
                                Customer_Warranty_End = DATE_ADD(CURRENT_DATE(), INTERVAL 24 MONTH),
                                Original_Sales_Invoice_ID = %s
                            WHERE Serial_ID = %s
                            """,
                            (resolved_inv_id, serial_id),
                        )
                        cursor.execute(
                            """
                            INSERT INTO Product_Serial_History (
                                Serial_ID, Previous_Status, New_Status, Voucher_Type,
                                Voucher_ID, Changed_By_User_ID, Action_Notes
                            ) VALUES (%s, 'IN_STOCK', 'DISPATCHED', 'BON_SORTIE', %s, %s, %s)
                            """,
                            (serial_id, exit_bond_id, int(storekeeper_user_id), f"{doc_label} Scan"),
                        )
                        cursor.execute(
                            """
                            UPDATE Inventory_Batches
                            SET Quantity_Current = GREATEST(0, Quantity_Current - 1),
                                Theoretical_Reserved_Qty = GREATEST(0, COALESCE(Theoretical_Reserved_Qty, 1) - 1)
                            WHERE Batch_ID = %s
                            """,
                            (batch_id,),
                        )
                        note_detail = f"{doc_label} {exit_num} - N° Série: {sn_clean} (Réf Commande #{order_id} | Prix: {unit_sale_ttc} DA)"
                    else:
                        # Product / Réf barcode tracking: decrement FIFO batch for Product_ID
                        cursor.execute(
                            """
                            SELECT Batch_ID, Quantity_Current, COALESCE(Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty
                            FROM Inventory_Batches
                            WHERE Product_ID = %s AND Quantity_Current > 0
                            ORDER BY Batch_ID ASC
                            LIMIT 1
                            FOR UPDATE
                            """,
                            (prod_id,),
                        )
                        batch_row = cursor.fetchone()
                        batch_id = int(batch_row["Batch_ID"]) if batch_row else None
                        if batch_id is not None:
                            cursor.execute(
                                """
                                UPDATE Inventory_Batches
                                SET Quantity_Current = GREATEST(0, Quantity_Current - 1),
                                    Theoretical_Reserved_Qty = GREATEST(0, COALESCE(Theoretical_Reserved_Qty, 1) - 1)
                                WHERE Batch_ID = %s
                                """,
                                (batch_id,),
                            )
                        if is_forced_item:
                            note_detail = (
                                f"{doc_label} {exit_num} - [SORTIE FORCÉE ADMIN: {admin_username}] "
                                f"{clean_reason} (Réf Commande #{order_id} | Prix: {unit_sale_ttc} DA)"
                            )
                        else:
                            note_detail = f"{doc_label} {exit_num} - Code: {code_raw or 'REF'} (Réf Commande #{order_id} | Prix: {unit_sale_ttc} DA)"

                    cursor.execute(
                        """
                        UPDATE Sales_Order_Lines_Theoretical
                        SET Quantity_Dispatched = Quantity_Dispatched + 1
                        WHERE Line_ID = %s
                        """,
                        (line_id,),
                    )

                    # Record Physical Exit in Stock_Movement_Log (Traçabilité)
                    try:
                        cursor.execute(
                            "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                            (prod_id,),
                        )
                        stk_row = cursor.fetchone()
                        stk_after = (stk_row.get("Total_Stock") if isinstance(stk_row, dict) else stk_row[0]) if stk_row else 0
                        cursor.execute(
                            """
                            INSERT INTO Stock_Movement_Log (
                                Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                Notes, User_ID, Transaction_Date, Stock_After
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s)
                            """,
                            (
                                prod_id,
                                batch_id,
                                "Sale",
                                -1,
                                "Pièce",
                                note_detail,
                                int(storekeeper_user_id),
                                stk_after,
                            ),
                        )
                    except Exception as log_err:
                        logger.warning(f"Could not record Stock_Movement_Log for item exit {code_raw}: {log_err}")

                # Auto-log any items pulled from محل جيجل كنيوة under Supplier "Magasin Jijel"
                if jijel_pull_items:
                    try:
                        self._record_jijel_supplier_pull_locked(
                            cursor=cursor,
                            items=jijel_pull_items,
                            order_number=str(order_row.get("Order_Number") or f"#{order_id}"),
                            exit_bond_number=str(exit_num or ""),
                            user_id=int(storekeeper_user_id),
                        )
                    except Exception as jijel_err:
                        logger.warning(f"Could not log Magasin Jijel supplier pull: {jijel_err}")

                # Check if all order lines are fully dispatched
                cursor.execute(
                    """
                    SELECT SUM(GREATEST(0, Quantity_Ordered - Quantity_Dispatched)) AS Remaining_Units
                    FROM Sales_Order_Lines_Theoretical
                    WHERE Order_ID = %s
                    """,
                    (int(order_id),),
                )
                rem_row = cursor.fetchone()
                rem_units = int((rem_row.get("Remaining_Units") if isinstance(rem_row, dict) else rem_row[0]) or 0) if rem_row else 0

                if rem_units > 0:
                    next_status = "PARTIALLY_DISPATCHED"
                else:
                    next_status = "COMPLETED"
                    if order_row.get("Bond_Type") == "BON_LIVRAISON":
                        cursor.execute(
                            "SELECT Amount_Remaining_Credit FROM Sales_Invoices WHERE Invoice_ID = %s",
                            (resolved_inv_id,),
                        )
                        inv_row = cursor.fetchone()
                        if inv_row and Decimal(str(inv_row.get("Amount_Remaining_Credit") or "0.00")) > Decimal("0.00"):
                            next_status = "DISPATCHED_PENDING_COD"

                if t_id or t_name:
                    cursor.execute(
                        """
                        UPDATE Sales_Orders_Theoretical
                        SET Status = %s,
                            Transporter_ID = %s,
                            Transporter_Name = %s,
                            Transporter_Phone = %s,
                            Updated_At = NOW()
                        WHERE Order_ID = %s
                        """,
                        (next_status, t_id, t_name, t_phone, int(order_id)),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE Sales_Orders_Theoretical
                        SET Status = %s, Updated_At = NOW()
                        WHERE Order_ID = %s
                        """,
                        (next_status, int(order_id)),
                    )

                self.log_bon_event(
                    cursor,
                    order_id=int(order_id),
                    order_number=order_row.get("Order_Number"),
                    event_type="DISPATCHED",
                    old_value=str(order_row.get("Status") or ""),
                    new_value=f"{next_status} ({exit_num})",
                    summary=f"Sortie Magasin {exit_num} : {len(items_to_dispatch)} article(s)" + (f" • Transporteur: {t_name}" if t_name else ""),
                    user_id=storekeeper_user_id,
                )

                conn.commit()
                return {
                    "success": True,
                    "exit_bond_id": exit_bond_id,
                    "exit_bond_number": exit_num,
                    "exit_doc_type": norm_doc_type,
                    "gate_pass": gate_pass,
                    "financial_impact": "NONE",
                    "order_status": next_status,
                    "transporter_id": t_id,
                    "transporter_name": t_name or "",
                    "transporter_phone": t_phone or "",
                }
            except mysql.connector.Error as db_err:
                conn.rollback()
                if getattr(db_err, "errno", None) in (1213, 1205) and attempt < max_retries - 1:
                    wait_sec = ((2 ** attempt) * 0.025) + random.uniform(0.0, 0.015)
                    time.sleep(wait_sec)
                    continue
                raise
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
                if hasattr(self.db, "get_raw_connection"):
                    conn.close()

    def cancel_completed_dispatch_bon_and_return_stock(
        self,
        order_id: int,
        user_id: int = 1,
        admin_user_id: Optional[int] = None,
        reason: str = "",
    ) -> Dict[str, Any]:
        """
        Video 7: Reverses a dispatched/completed Dispatch bon cleanly:
        - Restores serialized & non-serialized stock back into Inventory_Batches + Product_Serials ('IN_STOCK').
        - Logs 'Sale_Return' entries in Stock_Movement_Log.
        - Releases any un-dispatched theoretical reservations.
        - Marks Sales_Orders_Theoretical Status='CANCELLED' and reverses any paid invoices via REFUND.
        """
        reason_clean = str(reason or "").strip() or "Annulation Sortie & Retour Stock"
        actor_uid = int(admin_user_id or user_id or 1)
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True) if hasattr(conn, "cursor") else None
        try:
            self._safe_start_transaction(conn)
            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Client_ID, Bond_Type, Total_Amount_TTC, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError(f"Bon #{order_id} introuvable.")
            order_num = str(order.get("Order_Number") or f"#{order_id}")
            if str(order.get("Status") or "").upper() == "CANCELLED":
                raise ValueError(f"Le bon '{order_num}' est déjà annulé.")

            cursor.execute(
                "SELECT Invoice_ID FROM Sales_Invoices WHERE Order_ID = %s AND Status != 'Cancelled'",
                (int(order_id),),
            )
            inv_ids = [int(r["Invoice_ID"]) for r in (cursor.fetchall() or [])]

            returned_serial_counts: Dict[int, int] = {}
            returned_units = 0
            if inv_ids:
                placeholders = ", ".join(["%s"] * len(inv_ids))
                cursor.execute(
                    f"""
                    SELECT Serial_ID, Serial_Number, Product_ID, Batch_ID, Status
                    FROM Product_Serials
                    WHERE Original_Sales_Invoice_ID IN ({placeholders})
                      AND Status = 'SOLD_DISPATCHED'
                    FOR UPDATE
                    """,
                    tuple(inv_ids),
                )
                for s_row in (cursor.fetchall() or []):
                    pid = int(s_row["Product_ID"])
                    bid = int(s_row["Batch_ID"])
                    cursor.execute(
                        "UPDATE Product_Serials SET Status = 'IN_STOCK', Original_Sales_Invoice_ID = NULL WHERE Serial_ID = %s",
                        (s_row["Serial_ID"],),
                    )
                    cursor.execute(
                        "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + 1 WHERE Batch_ID = %s",
                        (bid,),
                    )
                    try:
                        cursor.execute(
                            "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                            (pid,),
                        )
                        stk_row = cursor.fetchone() or {}
                        stk_after = int(stk_row.get("Total_Stock") or 0)
                        cursor.execute(
                            """
                            INSERT INTO Stock_Movement_Log (
                                Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                Notes, User_ID, Transaction_Date, Stock_After
                            ) VALUES (%s, %s, 'Sale_Return', 1, 'Pièce', %s, %s, NOW(), %s)
                            """,
                            (pid, bid, f"Annulation Sortie {order_num} - S/N: {s_row['Serial_Number']}", actor_uid, stk_after),
                        )
                    except Exception as log_err:
                        logger.warning(f"Could not log serial return for {order_num}: {log_err}")
                    returned_serial_counts[pid] = returned_serial_counts.get(pid, 0) + 1
                    returned_units += 1

            cursor.execute(
                """
                SELECT Line_ID, Product_ID, Quantity_Ordered, COALESCE(Quantity_Dispatched, 0) AS Quantity_Dispatched
                FROM Sales_Order_Lines_Theoretical
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )
            for line in (cursor.fetchall() or []):
                pid = int(line["Product_ID"])
                q_ord = int(line.get("Quantity_Ordered") or 0)
                q_disp = int(line.get("Quantity_Dispatched") or 0)
                if q_disp <= 0 and str(order.get("Status") or "").upper() in ("COMPLETED", "DISPATCHED_PENDING_COD"):
                    q_disp = q_ord
                unrestored_disp = max(0, q_disp - returned_serial_counts.get(pid, 0))
                if unrestored_disp > 0:
                    cursor.execute(
                        """
                        SELECT Batch_ID FROM Inventory_Batches
                        WHERE Product_ID = %s
                        ORDER BY Batch_ID DESC
                        LIMIT 1
                        FOR UPDATE
                        """,
                        (pid,),
                    )
                    b_row = cursor.fetchone()
                    if b_row:
                        bid = int(b_row["Batch_ID"])
                        cursor.execute(
                            "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + %s WHERE Batch_ID = %s",
                            (unrestored_disp, bid),
                        )
                        try:
                            cursor.execute(
                                "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                                (pid,),
                            )
                            stk_row = cursor.fetchone() or {}
                            stk_after = int(stk_row.get("Total_Stock") or 0)
                            cursor.execute(
                                """
                                INSERT INTO Stock_Movement_Log (
                                    Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                    Notes, User_ID, Transaction_Date, Stock_After
                                ) VALUES (%s, %s, 'Sale_Return', %s, 'Pièce', %s, %s, NOW(), %s)
                                """,
                                (pid, bid, unrestored_disp, f"Annulation Sortie {order_num} ({reason_clean})", actor_uid, stk_after),
                            )
                        except Exception as log_err:
                            logger.warning(f"Could not log qty return for {order_num}: {log_err}")
                    returned_units += unrestored_disp

                rem_reserved = max(0, q_ord - q_disp)
                if rem_reserved > 0:
                    cursor.execute(
                        """
                        SELECT Batch_ID, COALESCE(Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty
                        FROM Inventory_Batches
                        WHERE Product_ID = %s AND Theoretical_Reserved_Qty > 0
                        ORDER BY Batch_ID DESC
                        FOR UPDATE
                        """,
                        (pid,),
                    )
                    for b in (cursor.fetchall() or []):
                        alloc = min(rem_reserved, int(b["Theoretical_Reserved_Qty"]))
                        cursor.execute(
                            "UPDATE Inventory_Batches SET Theoretical_Reserved_Qty = GREATEST(0, Theoretical_Reserved_Qty - %s) WHERE Batch_ID = %s",
                            (alloc, b["Batch_ID"]),
                        )
                        rem_reserved -= alloc
                        if rem_reserved <= 0:
                            break

            refunded_amount = self._reverse_order_financials_locked(
                cursor,
                order_id=int(order_id),
                order_row=order,
                user_id=user_id,
                admin_user_id=admin_user_id,
                reason=reason_clean,
            )

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'CANCELLED', Cancellation_Reason = %s, Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (reason_clean[:255], int(order_id)),
            )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order_num,
                event_type="DISPATCH_CANCELLED",
                old_value=str(order.get("Status") or ""),
                new_value="CANCELLED",
                summary=f"Annulation sortie + retour {returned_units} u. • Remb.: {refunded_amount} DA ({reason_clean})",
                user_id=actor_uid,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order_num,
                "status": "CANCELLED",
                "returned_units": returned_units,
                "refunded_amount": float(refunded_amount),
            }
        except Exception:
            if hasattr(conn, "rollback"):
                conn.rollback()
            raise
        finally:
            if cursor:
                cursor.close()
            if getattr(self, "db", None) is not None and hasattr(self.db, "get_raw_connection"):
                conn.close()

    # =========================================================================
    # 5. BON DE RETOUR & VERSEMENT VIRTUEL (إرجاع السلع مع حماية سيولة الصندوق)
    # =========================================================================

    def process_bon_retour(
        self,
        original_invoice_id: int,
        client_id: int,
        received_by_user_id: int,
        return_reason: str,
        returned_serials: List[Dict[str, Any]],
        verify_dispatched_on_invoice: bool = True,
    ) -> Dict[str, Any]:
        """
        Processes a Bon de Retour (سند إرجاع) and issues a Versement Virtuel into the customer's wallet.
        - Verifies that each returned serial was actually dispatched on the referenced invoice (prevents Serial Swap Fraud).
        - Updates physical serial state based on inspection:
          - LIKE_NEW_RESTOCK / MINOR_BLEMISH_RESTOCK -> IN_STOCK (and increments batch Quantity_Current)
          - DEFECTIVE_NEEDS_SAV -> IN_SAV
          - SCRAP_TOTAL_LOSS -> SCRAPPED
        - Strictly credits Client_Wallets (RETURN_VIRTUAL_CREDIT) with ZERO impact on physical Caisse (Δ Till_Balance = 0.00 DA).
        """
        if not returned_serials:
            raise ValueError("Bon de Retour requires at least one returned serial item.")

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            total_return_val = sum(
                Decimal(str(item["unit_credit_value"])).quantize(Decimal("0.01"))
                for item in returned_serials
            )
            ret_num, ret_seq, ret_yy = next_sequential_code(
                cursor,
                "Return_Bonds",
                "Return_Bond_Number",
                "BR-RET",
            )

            for _attempt in range(10):
                try:
                    cursor.execute(
                        """
                        INSERT INTO Return_Bonds (
                            Return_Bond_Number, Original_Invoice_ID, Client_ID,
                            Received_By_User_ID, Return_Reason, Total_Return_Value, Return_Status
                        ) VALUES (%s, %s, %s, %s, %s, %s, 'APPROVED_VIRTUAL_CREDITED')
                        """,
                        (
                            ret_num,
                            int(original_invoice_id),
                            int(client_id),
                            int(received_by_user_id),
                            return_reason,
                            total_return_val,
                        ),
                    )
                    break
                except mysql.connector.Error as err:
                    if getattr(err, "errno", None) == 1062:
                        ret_seq += 1
                        ret_num = format_sequential_code("BR-RET", ret_seq, year_2d=ret_yy)
                        continue
                    raise
            return_bond_id = cursor.lastrowid

            for item in returned_serials:
                sn_clean = SerialTrackingManager.sanitize_serial_number(item["serial_number"])
                condition = item.get("inspection_condition", "LIKE_NEW_RESTOCK")
                unit_val = Decimal(str(item["unit_credit_value"])).quantize(Decimal("0.01"))

                cursor.execute(
                    """
                    SELECT Serial_ID, Product_ID, Batch_ID, Status, Original_Sales_Invoice_ID
                    FROM Product_Serials
                    WHERE Serial_Number = %s
                    FOR UPDATE
                    """,
                    (sn_clean,),
                )
                s_row = cursor.fetchone()
                if not s_row:
                    raise SecurityViolationException(f"Returned serial '{sn_clean}' does not exist in registry.")

                if verify_dispatched_on_invoice and s_row.get("Original_Sales_Invoice_ID") is not None:
                    if int(s_row["Original_Sales_Invoice_ID"]) != int(original_invoice_id):
                        raise SecurityViolationException(
                            f"Serial mismatch: Serial '{sn_clean}' was never dispatched on Invoice #{original_invoice_id}."
                        )

                if condition in ("LIKE_NEW_RESTOCK", "MINOR_BLEMISH_RESTOCK"):
                    new_serial_status = "IN_STOCK"
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Quantity_Current = Quantity_Current + 1
                        WHERE Batch_ID = %s
                        """,
                        (s_row["Batch_ID"],),
                    )
                    # Record Return in Stock_Movement_Log (Traçabilité)
                    try:
                        ret_prod_id = int(s_row["Product_ID"])
                        cursor.execute(
                            "SELECT SUM(Quantity_Current) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                            (ret_prod_id,),
                        )
                        stk_row = cursor.fetchone()
                        stk_after = (
                            (stk_row.get("Total_Stock") if isinstance(stk_row, dict) else stk_row[0])
                            if stk_row
                            else 0
                        )
                        cursor.execute(
                            """
                            INSERT INTO Stock_Movement_Log (
                                Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                Notes, User_ID, Transaction_Date, Stock_After
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s)
                            """,
                            (
                                ret_prod_id,
                                s_row["Batch_ID"],
                                'Sale_Return',
                                1,
                                'Pièce',
                                f"Bon de Retour {ret_num} - N° Série: {sn_clean}",
                                int(received_by_user_id),
                                stk_after,
                            ),
                        )
                    except Exception as log_err:
                        logger.warning(f"Could not record Stock_Movement_Log for return {sn_clean}: {log_err}")
                elif condition == "DEFECTIVE_NEEDS_SAV":
                    new_serial_status = "IN_SAV"
                else:
                    new_serial_status = "SCRAPPED"

                cursor.execute(
                    """
                    UPDATE Product_Serials
                    SET Status = %s, Last_Inspected_At = CURRENT_TIMESTAMP
                    WHERE Serial_ID = %s
                    """,
                    (new_serial_status, s_row["Serial_ID"]),
                )

                cursor.execute(
                    """
                    INSERT INTO Return_Bond_Serials (
                        Return_Bond_ID, Serial_ID, Inspection_Condition, Unit_Credit_Value, Target_Batch_ID
                    ) VALUES (%s, %s, %s, %s, %s)
                    """,
                    (return_bond_id, s_row["Serial_ID"], condition, unit_val, s_row["Batch_ID"]),
                )

                cursor.execute(
                    """
                    INSERT INTO Product_Serial_History (
                        Serial_ID, Previous_Status, New_Status, Voucher_Type,
                        Voucher_ID, Changed_By_User_ID, Action_Notes
                    ) VALUES (%s, %s, %s, 'BON_RETOUR', %s, %s, %s)
                    """,
                    (
                        s_row["Serial_ID"],
                        s_row["Status"],
                        new_serial_status,
                        return_bond_id,
                        int(received_by_user_id),
                        f"Return condition: {condition}",
                    ),
                )

            # Issue Versement Virtuel into Client_Wallets (ZERO physical cash drawer impact!)
            wallet = self._get_or_create_wallet_locked(cursor, client_id)
            bal_before = wallet["Current_Balance"]
            bal_after = (bal_before + total_return_val).quantize(Decimal("0.01"))
            virt_after = (wallet["Virtual_Credit_Balance"] + total_return_val).quantize(Decimal("0.01"))

            cursor.execute(
                """
                INSERT INTO Client_Wallet_Transactions (
                    Wallet_ID, Client_ID, Transaction_Type, Amount,
                    Balance_Before, Balance_After, Source_Document_Type,
                    Source_Document_ID, Authorized_By_User_ID,
                    Affects_Physical_Caisse, Transaction_Notes
                ) VALUES (%s, %s, 'RETURN_VIRTUAL_CREDIT', %s, %s, %s, 'BON_RETOUR', %s, %s, FALSE, %s)
                """,
                (
                    wallet["Wallet_ID"],
                    int(client_id),
                    total_return_val,
                    bal_before,
                    bal_after,
                    return_bond_id,
                    int(received_by_user_id),
                    f"Versement Virtuel sur Bon de Retour {ret_num}",
                ),
            )
            wallet_tx_id = cursor.lastrowid

            cursor.execute(
                """
                UPDATE Client_Wallets
                SET Current_Balance = %s,
                    Virtual_Credit_Balance = %s,
                    Total_Lifetime_Credited = COALESCE(Total_Lifetime_Credited, 0.00) + %s,
                    Last_Transaction_At = CURRENT_TIMESTAMP
                WHERE Wallet_ID = %s
                """,
                (bal_after, virt_after, total_return_val, wallet["Wallet_ID"]),
            )

            cursor.execute(
                """
                UPDATE Return_Bonds
                SET Wallet_Credit_Transaction_ID = %s
                WHERE Return_Bond_ID = %s
                """,
                (wallet_tx_id, return_bond_id),
            )

            conn.commit()
            return {
                "success": True,
                "return_bond_id": return_bond_id,
                "return_bond_number": ret_num,
                "wallet_transaction_id": wallet_tx_id,
                "credited_virtual_amount": float(total_return_val),
                "new_wallet_balance": float(bal_after),
                "physical_till_delta": 0.0,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error processing Bon de Retour: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def reschedule_delivery(
        self,
        order_id: int,
        new_datetime: str,
        reason: str = "",
        notes: str = "",
        user_id: int = 1,
        return_stock_now: bool = False,
        transporter_id: Optional[int] = None,
        transporter_name: Optional[str] = None,
        transporter_phone: Optional[str] = None,
        keep_transporter: bool = True,
        delivery_address: Optional[str] = None,
        delivery_phone: Optional[str] = None,
        delivery_cost_payer: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Reschedule a delivery on an existing bon (e.g. client unreachable / absent):
        - Updates Delivery_Requested_At, sets Delivery_Schedule_Type='SCHEDULED',
          and appends a dated trace line to Delivery_Notes.
        - If return_stock_now=True and the bon was already dispatched, restores
          serialized & non-serialized stock back to Inventory_Batches, marks active
          Delivery_Exit_Bonds as 'CANCELLED', resets Quantity_Dispatched=0,
          re-reserves Theoretical_Reserved_Qty, and returns the order status to
          the matching *_PENDING_DISPATCH queue so it can be re-scanned on the new date.
        - Optionally updates or clears the assigned transporter.
        - Logs a DELIVERY_RESCHEDULED event in the bon history.
        """
        new_dt_str = str(new_datetime or "").strip()
        if not new_dt_str:
            raise ValueError("Une nouvelle date de livraison est requise.")
        if len(new_dt_str) == 10:
            new_dt_str = f"{new_dt_str} 09:00:00"
        elif len(new_dt_str) == 16:
            new_dt_str = f"{new_dt_str}:00"
        try:
            parsed_dt = datetime.strptime(new_dt_str[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            raise ValueError(f"Format de date/heure invalide: '{new_dt_str}'.")

        reason_clean = str(reason or "").strip() or "Report de livraison"
        notes_clean = str(notes or "").strip()
        actor_uid = int(user_id or 1)

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_transporter_schema(cursor, conn)
            if hasattr(self, "_ensure_delivery_details_schema"):
                self._ensure_delivery_details_schema(cursor)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Bond_Type, Status,
                       Delivery_Notes, Delivery_Requested_At, Delivery_Schedule_Type,
                       Delivery_Address, Delivery_Phone, Delivery_Cost_Payer,
                       Transporter_ID, Transporter_Name, Transporter_Phone
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError(f"Bon #{order_id} introuvable.")

            order_num = str(order.get("Order_Number") or f"#{order_id}")
            old_status = str(order.get("Status") or "").upper()
            if old_status in ("CANCELLED", "REJECTED"):
                raise ValueError(f"Impossible de reporter un bon annulé/rejeté ({order_num}).")

            bond_type = str(order.get("Bond_Type") or "").upper()
            next_status = old_status
            returned_units = 0
            cancelled_exit_count = 0

            if return_stock_now and old_status in ("COMPLETED", "DISPATCHED_PENDING_COD", "PARTIALLY_DISPATCHED"):
                cursor.execute(
                    "SELECT Invoice_ID FROM Sales_Invoices WHERE Order_ID = %s AND Status != 'Cancelled'",
                    (int(order_id),),
                )
                inv_ids = [int(r["Invoice_ID"]) for r in (cursor.fetchall() or [])]

                returned_serial_counts: Dict[int, int] = {}
                if inv_ids:
                    placeholders = ", ".join(["%s"] * len(inv_ids))
                    cursor.execute(
                        f"""
                        SELECT Serial_ID, Serial_Number, Product_ID, Batch_ID, Status
                        FROM Product_Serials
                        WHERE Original_Sales_Invoice_ID IN ({placeholders})
                          AND Status = 'SOLD_DISPATCHED'
                        FOR UPDATE
                        """,
                        tuple(inv_ids),
                    )
                    for s_row in (cursor.fetchall() or []):
                        pid = int(s_row["Product_ID"])
                        bid = int(s_row["Batch_ID"])
                        cursor.execute(
                            "UPDATE Product_Serials SET Status = 'IN_STOCK', Original_Sales_Invoice_ID = NULL WHERE Serial_ID = %s",
                            (s_row["Serial_ID"],),
                        )
                        cursor.execute(
                            "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + 1 WHERE Batch_ID = %s",
                            (bid,),
                        )
                        try:
                            cursor.execute(
                                "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                                (pid,),
                            )
                            stk_after = int((cursor.fetchone() or {}).get("Total_Stock") or 0)
                            cursor.execute(
                                """
                                INSERT INTO Stock_Movement_Log (
                                    Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                    Notes, User_ID, Transaction_Date, Stock_After
                                ) VALUES (%s, %s, 'Sale_Return', 1, 'Pièce', %s, %s, NOW(), %s)
                                """,
                                (
                                    pid,
                                    bid,
                                    f"Report livraison {order_num} - S/N: {s_row['Serial_Number']} ({reason_clean})",
                                    actor_uid,
                                    stk_after,
                                ),
                            )
                        except Exception as log_err:
                            logger.warning(f"Could not log serial return for reschedule {order_num}: {log_err}")
                        returned_serial_counts[pid] = returned_serial_counts.get(pid, 0) + 1
                        returned_units += 1

                cursor.execute(
                    """
                    SELECT Line_ID, Product_ID, Quantity_Ordered, COALESCE(Quantity_Dispatched, 0) AS Quantity_Dispatched
                    FROM Sales_Order_Lines_Theoretical
                    WHERE Order_ID = %s
                    """,
                    (int(order_id),),
                )
                for line in (cursor.fetchall() or []):
                    pid = int(line["Product_ID"])
                    q_ord = int(line.get("Quantity_Ordered") or 0)
                    q_disp = int(line.get("Quantity_Dispatched") or 0)
                    if q_disp <= 0 and old_status in ("COMPLETED", "DISPATCHED_PENDING_COD"):
                        q_disp = q_ord
                    unrestored_disp = max(0, q_disp - returned_serial_counts.get(pid, 0))
                    if unrestored_disp > 0:
                        cursor.execute(
                            """
                            SELECT Batch_ID FROM Inventory_Batches
                            WHERE Product_ID = %s
                            ORDER BY Batch_ID DESC
                            LIMIT 1
                            FOR UPDATE
                            """,
                            (pid,),
                        )
                        b_row = cursor.fetchone()
                        if b_row:
                            bid = int(b_row["Batch_ID"])
                            cursor.execute(
                                "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + %s WHERE Batch_ID = %s",
                                (unrestored_disp, bid),
                            )
                            try:
                                cursor.execute(
                                    "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                                    (pid,),
                                )
                                stk_after = int((cursor.fetchone() or {}).get("Total_Stock") or 0)
                                cursor.execute(
                                    """
                                    INSERT INTO Stock_Movement_Log (
                                        Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                                        Notes, User_ID, Transaction_Date, Stock_After
                                    ) VALUES (%s, %s, 'Sale_Return', %s, 'Pièce', %s, %s, NOW(), %s)
                                    """,
                                    (
                                        pid,
                                        bid,
                                        unrestored_disp,
                                        f"Report livraison {order_num} ({reason_clean})",
                                        actor_uid,
                                        stk_after,
                                    ),
                                )
                            except Exception as log_err:
                                logger.warning(f"Could not log qty return for reschedule {order_num}: {log_err}")
                            # Re-reserve returned units so they remain allocated for this bon
                            try:
                                cursor.execute(
                                    "UPDATE Inventory_Batches SET Theoretical_Reserved_Qty = COALESCE(Theoretical_Reserved_Qty, 0) + %s WHERE Batch_ID = %s",
                                    (unrestored_disp, bid),
                                )
                            except Exception:
                                pass
                        returned_units += unrestored_disp

                    cursor.execute(
                        "UPDATE Sales_Order_Lines_Theoretical SET Quantity_Dispatched = 0 WHERE Line_ID = %s",
                        (int(line["Line_ID"]),),
                    )

                cursor.execute(
                    """
                    UPDATE Delivery_Exit_Bonds
                    SET Exit_Status = 'CANCELLED'
                    WHERE Order_ID = %s AND Exit_Status = 'VALIDATED_EXIT'
                    """,
                    (int(order_id),),
                )
                cancelled_exit_count = int(cursor.rowcount or 0)

                if bond_type in ("BON_LIVRAISON", "PAIEMENT_LIVRAISON", "PL"):
                    next_status = "APPROVED_LIVRAISON_PENDING_DISPATCH"
                elif bond_type in ("CREDIT", "BON_CREDIT", "CR"):
                    next_status = "APPROVED_CREDIT_PENDING_DISPATCH"
                else:
                    next_status = "PAID_PENDING_DISPATCH"

            # Optional address, phone & cost payer updates
            old_addr = str(order.get("Delivery_Address") or "").strip()
            new_addr = old_addr
            if delivery_address is not None:
                cand_addr = str(delivery_address).strip()
                new_addr = cand_addr if cand_addr else old_addr

            old_phone = str(order.get("Delivery_Phone") or "").strip()
            new_phone = old_phone
            if delivery_phone is not None:
                cand_phone = str(delivery_phone).strip()
                new_phone = cand_phone if cand_phone else old_phone

            old_payer = str(order.get("Delivery_Cost_Payer") or "CLIENT").upper()
            new_payer = old_payer
            if delivery_cost_payer:
                cand_payer = str(delivery_cost_payer).strip().upper()
                if cand_payer in ("CLIENT", "MAGASIN"):
                    new_payer = cand_payer

            # Append dated trace line to Delivery_Notes
            stamp = datetime.now().strftime("%d/%m %H:%M")
            new_disp = parsed_dt.strftime("%d/%m/%Y %H:%M")
            trace_parts = [f"[{stamp}] Report: {reason_clean} → {new_disp}"]
            if new_addr != old_addr:
                trace_parts.append(f"Adresse: {old_addr or '—'} → {new_addr}")
            if new_phone != old_phone:
                trace_parts.append(f"Tél: {old_phone or '—'} → {new_phone}")
            if new_payer != old_payer:
                trace_parts.append(f"Transport: {old_payer} → {new_payer}")
            if return_stock_now and returned_units > 0:
                trace_parts.append(f"Retour stock ({returned_units} u.)")
            if notes_clean:
                trace_parts.append(notes_clean)
            trace_line = " | ".join(trace_parts)

            existing_notes = str(order.get("Delivery_Notes") or "").strip()
            # Rescheduling (Reporter) clears Urgent, prior client-called, and [MONTER_MAGASIN] tags
            # so the order displays cleanly as Scheduled delivery and stops the basement alarm.
            cleaned_lines = [
                ln.strip()
                for ln in existing_notes.splitlines()
                if ln.strip()
                and "[URGENT]" not in ln
                and "[CLIENT_APPELÉ]" not in ln
                and "[MONTER_MAGASIN]" not in ln
            ]
            existing_notes = "\n".join(cleaned_lines).strip()
            merged_notes = f"{existing_notes}\n{trace_line}" if existing_notes else trace_line

            # Transporter update
            new_tid = order.get("Transporter_ID")
            new_tname = order.get("Transporter_Name")
            new_tphone = order.get("Transporter_Phone")
            if not keep_transporter:
                if transporter_id or transporter_name:
                    t_res = self._resolve_transporter_locked(
                        cursor,
                        transporter_id=transporter_id,
                        transporter_name=transporter_name,
                        transporter_phone=transporter_phone,
                    )
                    new_tid = t_res.get("transporter_id")
                    new_tname = t_res.get("transporter_name")
                    new_tphone = t_res.get("transporter_phone")
                else:
                    new_tid = None
                    new_tname = None
                    new_tphone = None

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = %s,
                    Delivery_Mode = 'WITH_DELIVERY',
                    Delivery_Schedule_Type = 'SCHEDULED',
                    Delivery_Requested_At = %s,
                    Delivery_Address = %s,
                    Delivery_Phone = %s,
                    Delivery_Cost_Payer = %s,
                    Delivery_Notes = %s,
                    Transporter_ID = %s,
                    Transporter_Name = %s,
                    Transporter_Phone = %s,
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (
                    next_status,
                    parsed_dt.strftime("%Y-%m-%d %H:%M:%S"),
                    new_addr or None,
                    new_phone or None,
                    new_payer,
                    merged_notes,
                    new_tid,
                    new_tname,
                    new_tphone,
                    int(order_id),
                ),
            )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order_num,
                event_type="DELIVERY_RESCHEDULED",
                old_value=str(order.get("Delivery_Requested_At") or old_status),
                new_value=parsed_dt.strftime("%Y-%m-%d %H:%M:%S"),
                summary=trace_line,
                user_id=actor_uid,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order_num,
                "status": next_status,
                "delivery_requested_at": parsed_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "delivery_address": new_addr,
                "delivery_phone": new_phone,
                "delivery_cost_payer": new_payer,
                "returned_units": returned_units,
                "cancelled_exit_count": cancelled_exit_count,
                "transporter_id": new_tid,
                "transporter_name": new_tname or "",
                "transporter_phone": new_tphone or "",
                "trace_line": trace_line,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error rescheduling delivery for order #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def update_delivery_details(
        self,
        order_id: int,
        delivery_address: Optional[str] = None,
        delivery_phone: Optional[str] = None,
        delivery_cost_payer: Optional[str] = None,
        transporter_id: Optional[int] = None,
        transporter_name: Optional[str] = None,
        transporter_phone: Optional[str] = None,
        keep_transporter: bool = True,
        notes: str = "",
        user_id: int = 1,
        is_urgent: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Update delivery address, phone, cost payer, transporter, and notes without changing schedule/stock."""
        notes_clean = str(notes or "").strip()
        actor_uid = int(user_id or 1)
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_transporter_schema(cursor, conn)
            if hasattr(self, "_ensure_delivery_details_schema"):
                self._ensure_delivery_details_schema(cursor)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Status,
                       Delivery_Notes, Delivery_Address, Delivery_Phone, Delivery_Cost_Payer,
                       Transporter_ID, Transporter_Name, Transporter_Phone
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError(f"Bon #{order_id} introuvable.")
            order_num = str(order.get("Order_Number") or f"#{order_id}")

            old_addr = str(order.get("Delivery_Address") or "").strip()
            new_addr = str(delivery_address).strip() if delivery_address is not None and str(delivery_address).strip() else old_addr

            old_phone = str(order.get("Delivery_Phone") or "").strip()
            new_phone = str(delivery_phone).strip() if delivery_phone is not None and str(delivery_phone).strip() else old_phone

            old_payer = str(order.get("Delivery_Cost_Payer") or "CLIENT").upper()
            new_payer = old_payer
            if delivery_cost_payer and str(delivery_cost_payer).strip().upper() in ("CLIENT", "MAGASIN"):
                new_payer = str(delivery_cost_payer).strip().upper()

            new_tid = order.get("Transporter_ID")
            new_tname = order.get("Transporter_Name")
            new_tphone = order.get("Transporter_Phone")
            if not keep_transporter:
                if transporter_id or transporter_name:
                    t_res = self._resolve_transporter_locked(
                        cursor,
                        transporter_id=transporter_id,
                        transporter_name=transporter_name,
                        transporter_phone=transporter_phone,
                    )
                    new_tid = t_res.get("transporter_id")
                    new_tname = t_res.get("transporter_name")
                    new_tphone = t_res.get("transporter_phone")
                else:
                    new_tid = None
                    new_tname = None
                    new_tphone = None

            stamp = datetime.now().strftime("%d/%m %H:%M")
            parts = [f"[{stamp}] Modification livraison"]
            if new_addr != old_addr:
                parts.append(f"Adresse: {old_addr or '—'} → {new_addr}")
            if new_phone != old_phone:
                parts.append(f"Tél: {old_phone or '—'} → {new_phone}")
            if new_payer != old_payer:
                parts.append(f"Transport: {old_payer} → {new_payer}")
            if str(new_tname or "") != str(order.get("Transporter_Name") or ""):
                parts.append(f"Transp.: {order.get('Transporter_Name') or '—'} → {new_tname or '—'}")
            if notes_clean:
                parts.append(notes_clean)
            trace_line = " | ".join(parts)

            existing_notes = str(order.get("Delivery_Notes") or "").strip()
            # Converting to delivery clears [MONTER_MAGASIN] so basement alarm stops ringing
            n_lines = [
                ln.strip()
                for ln in existing_notes.splitlines()
                if ln.strip() and "[MONTER_MAGASIN]" not in ln
            ]
            if is_urgent is not None:
                n_lines = [ln for ln in n_lines if "[URGENT]" not in ln]
                if is_urgent:
                    n_lines.insert(0, "[URGENT]")
            existing_notes = "\n".join(n_lines).strip()
            merged_notes = f"{existing_notes}\n{trace_line}" if existing_notes else trace_line

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Delivery_Mode = 'WITH_DELIVERY',
                    Delivery_Address = %s,
                    Delivery_Phone = %s,
                    Delivery_Cost_Payer = %s,
                    Delivery_Notes = %s,
                    Transporter_ID = %s,
                    Transporter_Name = %s,
                    Transporter_Phone = %s,
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (new_addr or None, new_phone or None, new_payer, merged_notes, new_tid, new_tname, new_tphone, int(order_id)),
            )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order_num,
                event_type="DELIVERY_MODIFIED",
                old_value=old_addr,
                new_value=new_addr,
                summary=trace_line,
                user_id=actor_uid,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order_num,
                "delivery_address": new_addr,
                "delivery_phone": new_phone,
                "delivery_cost_payer": new_payer,
                "trace_line": trace_line,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error updating delivery details for order #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def mark_delivery_delivered(
        self,
        order_id: int,
        delivered_at: str,
        notes: str = "",
        user_id: int = 1,
        is_urgent: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Manually record that an order was delivered to the client (no schema change)."""
        dt_str = str(delivered_at or "").strip()
        if not dt_str:
            parsed_dt = datetime.now()
        else:
            if len(dt_str) == 10:
                dt_str = f"{dt_str} 12:00:00"
            elif len(dt_str) == 16:
                dt_str = f"{dt_str}:00"
            parsed_dt = datetime.strptime(dt_str[:19], "%Y-%m-%d %H:%M:%S")

        notes_clean = str(notes or "").strip()
        actor_uid = int(user_id or 1)
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            if hasattr(self, "_ensure_delivery_details_schema"):
                self._ensure_delivery_details_schema(cursor)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Status, Delivery_Notes
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError(f"Bon #{order_id} introuvable.")
            order_num = str(order.get("Order_Number") or f"#{order_id}")
            st_up = str(order.get("Status") or "").upper()
            if st_up not in ("COMPLETED", "DISPATCHED_PENDING_COD"):
                raise ValueError(
                    f"Impossible de marquer le bon {order_num} comme délivré : la marchandise n'a pas encore quitté le magasin ({st_up})."
                )

            disp_dt = parsed_dt.strftime("%d/%m/%Y %H:%M")
            parts = [f"[DÉLIVRÉ] Livré manuellement le {disp_dt}"]
            if notes_clean:
                parts.append(notes_clean)
            trace_line = " | ".join(parts)

            existing_notes = str(order.get("Delivery_Notes") or "").strip()
            # Converting to delivery clears [MONTER_MAGASIN] so basement alarm stops ringing
            n_lines = [
                ln.strip()
                for ln in existing_notes.splitlines()
                if ln.strip() and "[MONTER_MAGASIN]" not in ln
            ]
            if is_urgent is not None:
                n_lines = [ln for ln in n_lines if "[URGENT]" not in ln]
                if is_urgent:
                    n_lines.insert(0, "[URGENT]")
            existing_notes = "\n".join(n_lines).strip()
            merged_notes = f"{existing_notes}\n{trace_line}" if existing_notes else trace_line

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Delivery_Notes = %s,
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (merged_notes, int(order_id)),
            )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order_num,
                event_type="DELIVERY_DELIVERED",
                old_value=str(order.get("Status") or ""),
                new_value=f"DELIVERED ({disp_dt})",
                summary=trace_line,
                user_id=actor_uid,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order_num,
                "delivered_at": parsed_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "trace_line": trace_line,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error marking delivery delivered for order #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def set_bring_up_to_shop(
        self,
        order_id: int,
        enabled: bool = True,
        user_id: int = 1,
    ) -> Dict[str, Any]:
        """Flag/unflag a bon so the downstairs warehouse brings it up to the shop."""
        tag = "[MONTER_MAGASIN]"
        actor_uid = int(user_id or 1)
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            if hasattr(self, "_ensure_delivery_details_schema"):
                self._ensure_delivery_details_schema(cursor)
            self._safe_start_transaction(conn)
            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Delivery_Notes
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError(f"Bon #{order_id} introuvable.")
            order_num = str(order.get("Order_Number") or f"#{order_id}")
            existing = str(order.get("Delivery_Notes") or "").strip()
            lines = [ln.strip() for ln in existing.splitlines() if ln.strip() and tag not in ln]
            if enabled:
                lines.append(tag)
            merged = "\n".join(lines).strip()
            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Delivery_Notes = %s,
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (merged or None, int(order_id)),
            )
            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order_num,
                event_type="BRING_UP_FLAGGED" if enabled else "BRING_UP_CLEARED",
                old_value="YES" if (tag in existing) else "NO",
                new_value="YES" if enabled else "NO",
                summary="À monter au magasin (du sous-sol)" if enabled else "Retiré de 'À monter au magasin'",
                user_id=actor_uid,
            )
            conn.commit()
            return {"success": True, "order_id": int(order_id), "bring_up": bool(enabled)}
        except Exception as err:
            conn.rollback()
            logger.error(f"Error setting bring-up flag for order #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def set_delivery_urgent_flag(
        self,
        order_id: int,
        enabled: bool,
        user_id: int = 1,
    ) -> Dict[str, Any]:
        """Toggle [URGENT] flag in Delivery_Notes without touching schedule or schema."""
        actor_uid = int(user_id or 1)
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            if hasattr(self, "_ensure_delivery_details_schema"):
                self._ensure_delivery_details_schema(cursor)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Status, Delivery_Notes, Delivery_Cost_Payer
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError(f"Bon #{order_id} introuvable.")
            order_num = str(order.get("Order_Number") or f"#{order_id}")
            old_payer = str(order.get("Delivery_Cost_Payer") or "").strip().upper()
            existing = str(order.get("Delivery_Notes") or "").strip()
            lines = [ln.strip() for ln in existing.splitlines() if ln.strip() and "[URGENT]" not in ln]
            if enabled:
                lines.insert(0, "[URGENT]")
            merged = "\n".join(lines).strip()
            # Golden rule: URGENT delivery is ALWAYS paid by the customer (CLIENT) — no exceptions!
            if enabled:
                cursor.execute(
                    """
                    UPDATE Sales_Orders_Theoretical
                    SET Delivery_Notes = %s,
                        Delivery_Cost_Payer = 'CLIENT',
                        Updated_At = NOW()
                    WHERE Order_ID = %s
                    """,
                    (merged or None, int(order_id)),
                )
            else:
                cursor.execute(
                    """
                    UPDATE Sales_Orders_Theoretical
                    SET Delivery_Notes = %s,
                        Updated_At = NOW()
                    WHERE Order_ID = %s
                    """,
                    (merged or None, int(order_id)),
                )
            summary_txt = "🚨 مستعجل — Urgent (التوصيل على الزبون)" if enabled else "إلغاء حالة مستعجل"
            if enabled and old_payer == "MAGASIN":
                summary_txt += " [MAGASIN → CLIENT]"
            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order_num,
                event_type="DELIVERY_URGENT" if enabled else "DELIVERY_URGENT_CLEARED",
                old_value="YES" if ("[URGENT]" in existing) else "NO",
                new_value="YES" if enabled else "NO",
                summary=summary_txt,
                user_id=actor_uid,
            )
            conn.commit()
            return {"success": True, "order_id": int(order_id), "urgent": bool(enabled)}
        except Exception as err:
            conn.rollback()
            logger.error(f"Error setting urgent flag for order #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def mark_delivery_client_called(
        self,
        order_id: int,
        is_urgent: bool = False,
        user_id: int = 1,
        delivery_address: Optional[str] = None,
        delivery_phone: Optional[str] = None,
        delivery_cost_payer: Optional[str] = None,
        scheduled_datetime: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Mark delivery order as client-called (ready to dispatch), optionally URGENT."""
        actor_uid = int(user_id or 1)
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            if hasattr(self, "_ensure_delivery_details_schema"):
                self._ensure_delivery_details_schema(cursor)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Bond_Type, Status, Delivery_Mode, Delivery_Schedule_Type,
                       Delivery_Requested_At, Delivery_Address, Delivery_Phone, Delivery_Cost_Payer, Delivery_Notes
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError(f"Bon #{order_id} introuvable.")
            order_num = str(order.get("Order_Number") or f"#{order_id}")
            st_up = str(order.get("Status") or "").upper()
            old_btype = str(order.get("Bond_Type") or "").upper()
            if st_up == "CANCELLED":
                raise ValueError(f"Action non disponible pour le bon annulé {order_num}.")
            if "[DÉLIVRÉ]" in str(order.get("Delivery_Notes") or ""):
                raise ValueError(f"Le bon {order_num} est déjà délivré au client.")

            new_btype = old_btype
            new_status = st_up
            converted_v_to_pl = False
            if old_btype == "BON_VERSEMENT":
                # Keep Order_Number and ALL existing data untouched; only convert type V -> PL and queue for Sortie Magasin
                new_btype = "BON_LIVRAISON"
                new_status = "APPROVED_LIVRAISON_PENDING_DISPATCH"
                converted_v_to_pl = True

            old_dmode = str(order.get("Delivery_Mode") or "").upper()
            new_dmode = "WITH_DELIVERY"
            old_sched = str(order.get("Delivery_Schedule_Type") or "").upper()
            new_sched = "DATETIME" if old_sched in ("", "ON_CALL", "ON_STORE_CALL") else old_sched
            now_dt = datetime.now()
            req_at = order.get("Delivery_Requested_At")
            if scheduled_datetime:
                dt_s = str(scheduled_datetime).strip()
                if len(dt_s) == 16:
                    dt_s = f"{dt_s}:00"
                try:
                    req_at = datetime.strptime(dt_s[:19], "%Y-%m-%d %H:%M:%S")
                except Exception:
                    req_at = now_dt
            elif not req_at or old_sched in ("", "ON_CALL", "ON_STORE_CALL"):
                req_at = now_dt

            existing_notes = str(order.get("Delivery_Notes") or "").strip()
            lines = [
                ln.strip()
                for ln in existing_notes.splitlines()
                if ln.strip()
                and "[URGENT]" not in ln
                and "[CLIENT_APPELÉ]" not in ln
                and "[MONTER_MAGASIN]" not in ln
            ]
            if is_urgent:
                lines.insert(0, "[URGENT]")
            tag_label = "URGENT — " if is_urgent else ""
            conv_note = " (V → PL)" if converted_v_to_pl else ""
            lines.append(f"[CLIENT_APPELÉ] {tag_label}Client a appelé le {now_dt.strftime('%d/%m/%Y %H:%M')}{conv_note}")
            merged_notes = "\n".join(lines).strip()

            new_addr = (
                str(delivery_address).strip()
                if delivery_address is not None
                else str(order.get("Delivery_Address") or "").strip()
            )
            new_phone = (
                str(delivery_phone).strip()
                if delivery_phone is not None
                else str(order.get("Delivery_Phone") or "").strip()
            )
            raw_payer = (
                str(delivery_cost_payer).strip().upper()
                if delivery_cost_payer is not None
                else str(order.get("Delivery_Cost_Payer") or "CLIENT").strip().upper()
            )
            new_payer = raw_payer if raw_payer in ("CLIENT", "MAGASIN") else "CLIENT"

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Bond_Type = %s,
                    Status = %s,
                    Delivery_Mode = %s,
                    Delivery_Schedule_Type = %s,
                    Delivery_Requested_At = %s,
                    Delivery_Address = %s,
                    Delivery_Phone = %s,
                    Delivery_Cost_Payer = %s,
                    Delivery_Notes = %s,
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (
                    new_btype,
                    new_status,
                    new_dmode,
                    new_sched,
                    req_at,
                    new_addr or None,
                    new_phone or None,
                    new_payer,
                    merged_notes,
                    int(order_id),
                ),
            )
            summary_txt = (
                "🚨 مستعجل — Urgent (تحويل V → PL، نفس رقم البون)"
                if (converted_v_to_pl and is_urgent)
                else (
                    "📞 اتصل الزبون — تحويل V → PL (نفس رقم البون)"
                    if converted_v_to_pl
                    else ("🚨 مستعجل — Urgent (جاهز للخروج)" if is_urgent else "📞 اتصل الزبون — جاهز للخروج")
                )
            )
            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order_num,
                event_type="DELIVERY_URGENT" if is_urgent else "CLIENT_CALLED",
                old_value=f"{old_btype}/{old_dmode or 'NONE'}",
                new_value=f"{new_btype}/{new_dmode}",
                summary=summary_txt,
                user_id=actor_uid,
            )
            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order_num,
                "bond_type": new_btype,
                "converted_v_to_pl": converted_v_to_pl,
                "is_urgent": bool(is_urgent),
                "delivery_schedule_type": new_sched,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error marking client called for order #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()


