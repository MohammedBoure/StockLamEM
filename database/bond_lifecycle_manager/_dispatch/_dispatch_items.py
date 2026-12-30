# database/bond_lifecycle_manager/_dispatch/_dispatch_items.py

import hashlib
import random
import time
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

import mysql.connector

from ...serial_tracking_manager import SerialTrackingManager
from .._common import (
    SecurityViolationException,
    StateCollisionException,
    _verify_password_secret,
    logger,
)

class DispatchItemsMixin:
    """Item-level dispatch validation and gate exit creation."""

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
        revision_code: Optional[str] = None,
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
                if hasattr(self, "_ensure_fulfillment_source_schema"):
                    self._ensure_fulfillment_source_schema(cursor, conn)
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
                    SELECT Order_ID, Order_Number, Status, Bond_Type, Client_ID,
                           Current_Revision_Code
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
                cur_rev_code = str(order_row.get("Current_Revision_Code") or "").strip()
                if cur_rev_code and not force_admin_exit:
                    provided_rev = str(revision_code or "").strip()
                    if not provided_rev or provided_rev != cur_rev_code:
                        raise SecurityViolationException(
                            "Code de révision à 6 chiffres invalide ou manquant : veuillez scanner la dernière version imprimée du bon."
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
                    qty_ord = int(line.get("Quantity_Ordered") or 0)
                    qty_disp = int(line.get("Quantity_Dispatched") or 0)
                    if qty_disp >= qty_ord:
                        raise StateCollisionException(
                            f"Sur-sortie refusée : la ligne #{line_id} est déjà entièrement sortie ({qty_disp}/{qty_ord})."
                        )

                    line_src = str(line.get("Fulfillment_Source") or "TAHER").strip().upper()
                    is_external_source = line_src != "TAHER"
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
                        if line_src == "JIJEL_CASINO":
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
                            SET Quantity_Current = GREATEST(0, CAST(Quantity_Current AS SIGNED) - 1),
                                Theoretical_Reserved_Qty = GREATEST(0, CAST(COALESCE(Theoretical_Reserved_Qty, 1) AS SIGNED) - 1)
                            WHERE Batch_ID = %s AND Quantity_Current > 0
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
                        if batch_id is None and not is_forced_item:
                            raise ValueError(
                                f"Stock physique insuffisant pour le produit #{prod_id} (aucun lot disponible)."
                            )
                        if batch_id is not None:
                            cursor.execute(
                                """
                                UPDATE Inventory_Batches
                                SET Quantity_Current = GREATEST(0, CAST(Quantity_Current AS SIGNED) - 1),
                                    Theoretical_Reserved_Qty = GREATEST(0, CAST(COALESCE(Theoretical_Reserved_Qty, 1) AS SIGNED) - 1)
                                WHERE Batch_ID = %s AND Quantity_Current > 0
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
