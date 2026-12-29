# database/bond_lifecycle_manager/_caisse/_conversion.py

from typing import Any, Dict, List, Optional

from .._common import (
    logger,
)

class CaisseConversionMixin:
    """Bond type conversion and driver route synchronization."""

    def _sync_driver_routes_for_order_locked(
        self,
        cursor,
        order_id: int,
        order_number: str = "",
    ) -> None:
        """
        Keeps Driver_Routes_Board (OPEN / CLAIMED) synchronized whenever an order
        changes bond type, delivery mode, status, or amount.
        Never hard-deletes route rows — preserves full audit trace.
        """
        try:
            import json as _json

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Bond_Type, Delivery_Mode, Status,
                       Total_Amount_TTC, Delivery_Address, Delivery_Phone,
                       Delivery_Requested_At, Delivery_Notes
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )
            ord_row = cursor.fetchone()
            if not ord_row:
                return
            onum = str(ord_row.get("Order_Number") or order_number or "").strip()
            if not onum:
                return
            dmode = str(ord_row.get("Delivery_Mode") or "WITHOUT_DELIVERY").strip().upper()
            st = str(ord_row.get("Status") or "").strip().upper()
            btype = str(ord_row.get("Bond_Type") or "BON_C").strip().upper()
            should_remove = (
                dmode != "WITH_DELIVERY"
                or st in ("CANCELLED", "REFUNDED", "VOIDED", "COMPLETED", "RETURNED")
            )

            cursor.execute(
                """
                SELECT Route_ID, Status, Private_Stops_JSON
                FROM Driver_Routes_Board
                WHERE Status IN ('OPEN', 'CLAIMED')
                """
            )
            board_rows = cursor.fetchall() or []
            for br in board_rows:
                raw_json = br.get("Private_Stops_JSON") or "[]"
                try:
                    stops = _json.loads(raw_json)
                except Exception:
                    continue
                if not isinstance(stops, list):
                    continue
                changed = False
                new_stops: List[Dict[str, Any]] = []
                for s in stops:
                    if not isinstance(s, dict):
                        new_stops.append(s)
                        continue
                    if str(s.get("order_number") or "").strip() == onum:
                        if should_remove:
                            changed = True
                            continue
                        s_upd = dict(s)
                        s_upd["bond_type"] = btype
                        s_upd["delivery_mode"] = dmode
                        s_upd["status"] = st
                        s_upd["total_ttc"] = float(ord_row.get("Total_Amount_TTC") or 0.0)
                        if ord_row.get("Delivery_Address") is not None:
                            s_upd["address"] = str(ord_row.get("Delivery_Address") or "")
                        if ord_row.get("Delivery_Phone") is not None:
                            s_upd["phone"] = str(ord_row.get("Delivery_Phone") or "")
                        if s_upd != s:
                            changed = True
                        new_stops.append(s_upd)
                    else:
                        new_stops.append(s)
                if changed:
                    if not new_stops:
                        cursor.execute(
                            """
                            UPDATE Driver_Routes_Board
                            SET Private_Stops_JSON = %s,
                                Stops_Count = 0,
                                Status = 'CANCELLED'
                            WHERE Route_ID = %s
                            """,
                            (_json.dumps([], ensure_ascii=False), int(br["Route_ID"])),
                        )
                    else:
                        cursor.execute(
                            """
                            UPDATE Driver_Routes_Board
                            SET Private_Stops_JSON = %s,
                                Stops_Count = %s
                            WHERE Route_ID = %s
                            """,
                            (_json.dumps(new_stops, ensure_ascii=False), len(new_stops), int(br["Route_ID"])),
                        )
        except Exception as sync_err:
            logger.debug(f"Route board sync skipped for order #{order_id}: {sync_err}")

    def _convert_order_bond_type_locked(
        self,
        cursor,
        order_row: Dict[str, Any],
        target_bond_type: Optional[str],
        cashier_user_id: int,
        reason: str = "",
        delivery_mode: Optional[str] = None,
    ) -> Optional[str]:
        """
        Atomically converts ANY non-cancelled order's Bond_Type (PC, PC+L, PL, V, CR)
        while preserving products, stock reservations/movements, payments, and full audit trace.
        Automatically synchronizes Driver_Routes_Board when delivery mode or type changes.
        Returns the previous Bond_Type (or previous mode) if converted, else None.
        """
        if not target_bond_type:
            return None
        raw_target = str(target_bond_type).strip().upper()
        norm_deliv: Optional[str] = (
            str(delivery_mode).strip().upper() if delivery_mode else None
        )
        # Support composite shorthand "BON_C__WITH_DELIVERY" / "PC+L"
        if raw_target in ("BON_C__WITH_DELIVERY", "PC+L"):
            norm_target = "BON_C"
            norm_deliv = "WITH_DELIVERY"
        elif raw_target == "PC":
            norm_target = "BON_C"
            if norm_deliv is None:
                norm_deliv = "WITHOUT_DELIVERY"
        elif raw_target == "PL":
            norm_target = "BON_LIVRAISON"
            norm_deliv = "WITH_DELIVERY"
        elif raw_target == "V":
            norm_target = "BON_VERSEMENT"
        elif raw_target == "CR":
            norm_target = "BON_CREDIT"
        else:
            norm_target = raw_target

        if norm_target not in ("BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT"):
            raise ValueError(f"Type de bon cible invalide : {target_bond_type}")

        prev_type = str(order_row.get("Bond_Type") or "BON_C").strip().upper()
        prev_deliv = str(order_row.get("Delivery_Mode") or "WITHOUT_DELIVERY").strip().upper()
        if norm_target == "BON_LIVRAISON":
            new_deliv = "WITH_DELIVERY"
        elif norm_deliv in ("WITH_DELIVERY", "WITHOUT_DELIVERY"):
            new_deliv = norm_deliv
        else:
            new_deliv = prev_deliv

        if prev_type == norm_target and prev_deliv == new_deliv:
            return None

        status = str(order_row.get("Status") or "").strip().upper()
        if status in ("CANCELLED", "VOIDED", "REFUNDED"):
            raise ValueError(
                f"Conversion impossible : ce bon est annulé ({status})."
            )

        pay_req_map = {
            "BON_C": "CASH",
            "BON_CREDIT": "CREDIT",
            "BON_LIVRAISON": "LIVRAISON_COD",
            "BON_VERSEMENT": "VERSEMENT",
        }
        new_pay_req = pay_req_map.get(norm_target, "CASH")
        old_order_num = str(order_row.get("Order_Number") or "").strip()
        note_clean = str(reason or "").strip()

        cursor.execute(
            """
            UPDATE Sales_Orders_Theoretical
            SET Bond_Type = %s,
                Payment_Method_Requested = %s,
                Delivery_Mode = %s,
                Updated_At = NOW()
            WHERE Order_ID = %s
            """,
            (norm_target, new_pay_req, new_deliv, int(order_row["Order_ID"])),
        )
        old_desc = f"{prev_type}|{prev_deliv}"
        new_desc = f"{norm_target}|{new_deliv}"
        self.log_bon_event(
            cursor,
            order_id=int(order_row["Order_ID"]),
            order_number=old_order_num,
            event_type="MODE_CHANGED",
            old_value=old_desc,
            new_value=new_desc,
            summary=(
                f"Conversion de bon ({old_desc} -> {new_desc}) | Statut conservé: {status}"
                + (f" : {note_clean}" if note_clean else "")
            ),
            user_id=cashier_user_id,
        )
        self._sync_driver_routes_for_order_locked(
            cursor,
            order_id=int(order_row["Order_ID"]),
            order_number=old_order_num,
        )
        order_row["Delivery_Mode"] = new_deliv
        order_row["Bond_Type"] = norm_target
        order_row["Payment_Method_Requested"] = new_pay_req
        return prev_type

    def convert_caisse_bon_type(
        self,
        order_id: int,
        target_bond_type: str,
        cashier_user_id: int,
        reason: str = "",
        delivery_mode: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Converts any non-cancelled order to another Bond_Type/Delivery_Mode while keeping full trace and route sync."""
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Client_ID, Bond_Type, Delivery_Mode, Total_Amount_TTC, Status
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Order not found.")

            prev_type = self._convert_order_bond_type_locked(
                cursor,
                order,
                target_bond_type,
                cashier_user_id,
                reason=reason,
                delivery_mode=delivery_mode,
            )
            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order.get("Order_Number"),
                "previous_bond_type": prev_type or order.get("Bond_Type"),
                "bond_type": order.get("Bond_Type"),
                "delivery_mode": order.get("Delivery_Mode"),
                "converted": bool(prev_type),
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error converting bon #{order_id} to {target_bond_type}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()
