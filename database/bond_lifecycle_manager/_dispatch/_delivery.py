# database/bond_lifecycle_manager/_dispatch/_delivery.py

from datetime import datetime
from typing import Any, Dict, Optional

from .._common import (
    logger,
)

class DispatchDeliveryMixin:
    """Delivery completion, bring-up-to-shop, urgency, and client call flags."""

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
        allow_type_conversion: bool = True,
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
            needs_caisse_approval = False
            if old_btype == "BON_VERSEMENT":
                if allow_type_conversion:
                    # Keep Order_Number and ALL existing data untouched; only convert type V -> PL and queue for Sortie Magasin
                    new_btype = "BON_LIVRAISON"
                    new_status = "APPROVED_LIVRAISON_PENDING_DISPATCH"
                    converted_v_to_pl = True
                else:
                    # SECURITY: Remote customer QR portal must NEVER convert V -> PL or push unpaid bon to Sortie Magasin.
                    needs_caisse_approval = True

            old_dmode = str(order.get("Delivery_Mode") or "").upper()
            new_dmode = old_dmode if needs_caisse_approval and old_dmode else "WITH_DELIVERY"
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
            conv_note = " (V → PL)" if converted_v_to_pl else (" (طلب توصيل عن بُعد — بانتظار موافقة الصندوق)" if needs_caisse_approval else "")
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
            if converted_v_to_pl:
                # Keep Sales_Invoices in sync with V -> PL conversion so Caisse/COD/Dispatch agree 100%
                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Bond_Settlement_Type = 'BON_LIVRAISON',
                        Delivery_Status = CASE
                            WHEN COALESCE(Delivery_Status, 'NONE') IN ('', 'NONE') THEN 'PENDING_DISPATCH'
                            ELSE Delivery_Status
                        END,
                        Updated_At = NOW()
                    WHERE Order_ID = %s AND Status != 'Cancelled'
                    """,
                    (int(order_id),),
                )
            summary_txt = (
                "🚨 مستعجل — Urgent (تحويل V → PL، نفس رقم البون)"
                if (converted_v_to_pl and is_urgent)
                else (
                    "📞 اتصل الزبون — تحويل V → PL (نفس رقم البون)"
                    if converted_v_to_pl
                    else (
                        "📩 طلب توصيل من الزبون عن بُعد — بانتظار موافقة الصندوق (لم يُحوّل إلى PL)"
                        if needs_caisse_approval
                        else ("🚨 مستعجل — Urgent (جاهز للخروج)" if is_urgent else "📞 اتصل الزبون — جاهز للخروج")
                    )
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
