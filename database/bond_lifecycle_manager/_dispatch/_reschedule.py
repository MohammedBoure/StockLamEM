# database/bond_lifecycle_manager/_dispatch/_reschedule.py

from datetime import datetime
from typing import Any, Dict, Optional

from .._common import (
    logger,
)

class DispatchRescheduleMixin:
    """Delivery rescheduling and editable delivery metadata."""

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
