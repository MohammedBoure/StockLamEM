# database/bond_lifecycle_manager/_caisse.py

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


class BondCaisseMixin:
    """Caisse Desk settlements, credit authorization, and cancellations."""

    # =========================================================================
    # 3. CAISSE DESK SETTLEMENTS (Bon C, Bon Crédit, Bon de Livraison, Bon de Retour)
    # =========================================================================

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

    def validate_bon_c_cash(
        self,
        order_id: int,
        cashier_user_id: int,
        cash_session_id: int,
        amount_paid_cash: Decimal,
        amount_paid_card: Decimal = Decimal("0.00"),
        amount_paid_wallet: Decimal = Decimal("0.00"),
        payment_method: str = "Cash",
        wallet_source: str = "AUTO",
        target_bond_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validates a Bon C (بيع مباشر) at the Caisse Desk.
        Supports pure cash or multi-tender split (Cash + Card + Client Wallet).
        Transitions order to PAID_PENDING_DISPATCH.
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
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
                raise ValueError("Order not found.")
            if order["Status"] != "CONFIRMED_PENDING_PAYMENT":
                raise ValueError(f"Order cannot be paid in current status: {order['Status']}")

            converted_from = None
            if target_bond_type:
                converted_from = self._convert_order_bond_type_locked(
                    cursor, order, target_bond_type, cashier_user_id
                )

            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            total_ttc = Decimal(str(order["Total_Amount_TTC"])).quantize(Decimal("0.01"))
            cash_dec = Decimal(str(amount_paid_cash or "0.00")).quantize(Decimal("0.01"))
            card_dec = Decimal(str(amount_paid_card or "0.00")).quantize(Decimal("0.01"))
            wallet_dec = Decimal(str(amount_paid_wallet or "0.00")).quantize(Decimal("0.01"))

            total_tendered = (cash_dec + card_dec + wallet_dec).quantize(Decimal("0.01"))
            if total_tendered < total_ttc:
                raise SplitPaymentMismatchException(
                    f"Paid amount ({total_tendered} DA) is less than total TTC ({total_ttc} DA)."
                )

            # Allocate tenders strictly without overcharging electronic/card or wallet beyond total TTC:
            # 1) Wallet (Avoir) up to total_ttc
            # 2) Card/Electronic (BaridiMob/TPE/CCP) up to remaining after wallet (no cash change on card)
            # 3) Cash up to remaining after card; any excess cash is returned as change_due
            wallet_applied = min(max(Decimal("0.00"), wallet_dec), total_ttc)
            rem_after_wallet = max(Decimal("0.00"), (total_ttc - wallet_applied).quantize(Decimal("0.01")))
            card_applied = min(max(Decimal("0.00"), card_dec), rem_after_wallet)
            rem_after_card = max(Decimal("0.00"), (rem_after_wallet - card_applied).quantize(Decimal("0.01")))
            net_cash_retained = min(max(Decimal("0.00"), cash_dec), rem_after_card)
            change_due = max(Decimal("0.00"), (cash_dec - net_cash_retained).quantize(Decimal("0.01")))

            invoice_num = format_invoice_number("FAC-C", order_id)
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
            total_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))

            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
            cursor.execute(
                """
                INSERT INTO Sales_Invoices (
                    Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                    Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                    Created_By, Cash_Session_ID, Payment_Method,
                    Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Card,
                    Amount_Paid_Wallet, Amount_Remaining_Credit
                ) VALUES (%s, %s, %s, CURDATE(), 'Paid', %s, %s, %s, %s, %s, %s, 'BON_C_CASH', %s, %s, %s, 0.00)
                """,
                (
                    invoice_num,
                    int(order_id),
                    int(order["Client_ID"]),
                    total_ht,
                    total_tva,
                    total_ttc,
                    int(cashier_user_id),
                    int(cash_session_id) if cash_session_id else None,
                    norm_method,
                    net_cash_retained,
                    card_applied,
                    wallet_applied,
                ),
            )
            invoice_id = cursor.lastrowid

            # Debit client wallet if wallet balance was applied
            if wallet_applied > Decimal("0.00"):
                self._debit_client_wallet_locked(
                    cursor,
                    int(order["Client_ID"]),
                    wallet_applied,
                    invoice_id,
                    int(cashier_user_id),
                    f"Déduction portefeuille sur Bon C #{invoice_num}",
                    wallet_source=wallet_source,
                )

            # Update physical cash session for net cash retained / card applied
            if cash_session_id and (net_cash_retained > Decimal("0.00") or card_applied > Decimal("0.00")):
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s,
                        Expected_Card = COALESCE(Expected_Card, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (net_cash_retained, card_applied, int(cash_session_id)),
                )

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'PAID_PENDING_DISPATCH', Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order.get("Order_Number"),
                event_type="SETTLED_FULL",
                old_value="CONFIRMED_PENDING_PAYMENT",
                new_value=f"PAID_PENDING_DISPATCH ({total_ttc} DA)",
                summary=f"Paiement complet validé en Caisse : {net_cash_retained + card_applied + wallet_applied} DA ({norm_method})",
                user_id=cashier_user_id,
            )

            conn.commit()
            return {
                "success": True,
                "invoice_id": invoice_id,
                "invoice_number": invoice_num,
                "net_cash_retained": float(net_cash_retained),
                "card_retained": float(card_applied),
                "wallet_debited": float(wallet_applied),
                "change_due": float(change_due),
                "bond_type": order.get("Bond_Type") or "BON_C",
                "converted_from": converted_from,
                "status": "PAID_PENDING_DISPATCH",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error validating Bon C: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def validate_bon_versement(
        self,
        order_id: int,
        cashier_user_id: int,
        cash_session_id: int,
        amount_paid_cash: Decimal,
        amount_paid_wallet: Decimal = Decimal("0.00"),
        payment_method: str = "Cash",
        wallet_source: str = "AUTO",
        target_bond_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validates a Bon Versement created at Order Desk by recording the versement
        amount strictly entered at Caisse. Updates client debt if a remainder exists
        and marks the order COMPLETED without forwarding it to Sortie Magasin (Dispatch).
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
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
                raise ValueError("Order not found.")
            if order["Status"] != "CONFIRMED_PENDING_PAYMENT":
                raise ValueError(f"Order cannot be settled in current status: {order['Status']}")

            converted_from = None
            if target_bond_type:
                converted_from = self._convert_order_bond_type_locked(
                    cursor, order, target_bond_type, cashier_user_id
                )

            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            total_ttc = Decimal(str(order["Total_Amount_TTC"])).quantize(Decimal("0.01"))
            cash_dec = Decimal(str(amount_paid_cash or "0.00")).quantize(Decimal("0.01"))
            wallet_dec = Decimal(str(amount_paid_wallet or "0.00")).quantize(Decimal("0.01"))

            total_tendered = (cash_dec + wallet_dec).quantize(Decimal("0.01"))
            if total_tendered <= Decimal("0.00"):
                raise ValueError("Le montant du versement saisi en caisse doit être supérieur à 0 DA.")

            change_due = max(Decimal("0.00"), (total_tendered - total_ttc).quantize(Decimal("0.01")))
            net_cash_retained = max(Decimal("0.00"), (cash_dec - change_due).quantize(Decimal("0.01")))
            applied_total = min(total_ttc, total_tendered)
            remaining_credit = max(Decimal("0.00"), (total_ttc - applied_total).quantize(Decimal("0.01")))

            inv_status = "Paid" if remaining_credit <= Decimal("0.00") else "Partial"
            invoice_num = format_invoice_number("FAC-VRS", order_id)
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
            total_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))

            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
            paid_cash_col = net_cash_retained if norm_method == "Cash" else Decimal("0.00")
            paid_card_col = net_cash_retained if norm_method != "Cash" else Decimal("0.00")
            cursor.execute(
                """
                INSERT INTO Sales_Invoices (
                    Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                    Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                    Created_By, Cash_Session_ID, Payment_Method,
                    Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Card,
                    Amount_Paid_Wallet, Amount_Remaining_Credit
                ) VALUES (%s, %s, %s, CURDATE(), %s, %s, %s, %s, %s, %s, %s, 'BON_VERSEMENT', %s, %s, %s, %s)
                """,
                (
                    invoice_num,
                    int(order_id),
                    int(order["Client_ID"]),
                    inv_status,
                    total_ht,
                    total_tva,
                    total_ttc,
                    int(cashier_user_id),
                    int(cash_session_id) if cash_session_id else None,
                    norm_method,
                    paid_cash_col,
                    paid_card_col,
                    wallet_dec,
                    remaining_credit,
                ),
            )
            invoice_id = cursor.lastrowid

            if wallet_dec > Decimal("0.00"):
                self._debit_client_wallet_locked(
                    cursor,
                    int(order["Client_ID"]),
                    wallet_dec,
                    invoice_id,
                    int(cashier_user_id),
                    f"Déduction portefeuille sur Bon Versement #{invoice_num}",
                    wallet_source=wallet_source,
                )

            if cash_session_id and net_cash_retained > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (net_cash_retained, int(cash_session_id)),
                )

            if remaining_credit > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE Clients
                    SET Current_Debt = COALESCE(Current_Debt, 0.00) + %s
                    WHERE Client_ID = %s
                    """,
                    (remaining_credit, int(order["Client_ID"])),
                )

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'COMPLETED', Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order.get("Order_Number"),
                event_type="SETTLED_PARTIAL" if remaining_credit > Decimal("0.00") else "SETTLED_FULL",
                old_value="CONFIRMED_PENDING_PAYMENT",
                new_value=f"Payé: {applied_total} DA | Reste: {remaining_credit} DA",
                summary=f"Versement initial en Caisse : {applied_total} DA ({norm_method})",
                user_id=cashier_user_id,
            )

            conn.commit()
            return {
                "success": True,
                "invoice_id": invoice_id,
                "invoice_number": invoice_num,
                "net_cash_retained": float(net_cash_retained),
                "wallet_debited": float(wallet_dec),
                "remaining_credit": float(remaining_credit),
                "change_due": float(change_due),
                "bond_type": order.get("Bond_Type") or "BON_VERSEMENT",
                "converted_from": converted_from,
                "status": "COMPLETED",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error validating Bon Versement: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def authorize_bon_credit(
        self,
        order_id: int,
        cashier_user_id: int,
        cash_session_id: int,
        admin_user_id: int,
        admin_pin_or_pwd: str,
        admin_notes: str = "Accord superviseur Bon Crédit",
        terminal_ip: str = "127.0.0.1",
        downpayment_cash: Decimal = Decimal("0.00"),
        downpayment_wallet: Decimal = Decimal("0.00"),
        installments_count: int = 1,
        wallet_source: str = "AUTO",
        payment_method: str = "Cash",
        target_bond_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Authorizes a Bon Crédit (بيع بالأجل) at the Caisse Desk.
        - Requires Administrator authentication (password/PIN verified against Admin user record).
        - Supports partial advance payment in Caisse (downpayment_cash / downpayment_wallet) OR 100% credit.
        - Enforces Client Credit_Limit ceiling against (Current_Debt + Remaining_Credit).
        - Logs immutable audit trail in Sales_Invoices_Credit_Approvals.
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
            self._safe_start_transaction(conn)

            # 1. Verify Admin user & password/PIN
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
                raise SecurityViolationException("Provided user is not an active Administrator.")

            perms_raw = admin.get("Permissions") or {}
            if isinstance(perms_raw, str):
                import json
                try:
                    perms_raw = json.loads(perms_raw)
                except Exception:
                    perms_raw = {}

            role_low = str(admin.get("Role") or "").strip().lower()
            has_credit_auth_perm = bool(
                role_low in ("admin", "administrateur", "superadmin")
                or (
                    isinstance(perms_raw, dict)
                    and (
                        perms_raw.get("tab_desk_credit_auth")
                        or perms_raw.get("CREDIT_ADMIN_AUTHORIZE")
                        or perms_raw.get("admin")
                        or perms_raw.get("*")
                    )
                )
            )
            if not has_credit_auth_perm:
                raise SecurityViolationException(
                    "Frontline cashiers are denied Bon Crédit authorization authority. Permission required."
                )

            stored_pwd = admin.get("Password") or admin.get("Password_Hash") or ""
            if not _verify_password_secret(admin_pin_or_pwd, stored_pwd):
                raise SecurityViolationException("Invalid Administrator password or PIN.")

            # 2. Lock Order & Client Record (SELECT ... FOR UPDATE)
            cursor.execute(
                """
                SELECT o.Order_ID, o.Order_Number, o.Client_ID, o.Bond_Type, o.Total_Amount_TTC, o.Status,
                       c.Credit_Limit, COALESCE(c.Current_Debt, 0.00) AS Current_Debt
                FROM Sales_Orders_Theoretical o
                JOIN Clients c ON o.Client_ID = c.Client_ID
                WHERE o.Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            res = cursor.fetchone()
            if not res:
                raise ValueError("Order or Client not found.")

            converted_from = None
            if target_bond_type:
                converted_from = self._convert_order_bond_type_locked(
                    cursor, res, target_bond_type, cashier_user_id
                )

            total_ttc = Decimal(str(res["Total_Amount_TTC"])).quantize(Decimal("0.01"))
            dp_cash = Decimal(str(downpayment_cash or "0.00")).quantize(Decimal("0.01"))
            dp_wallet = Decimal(str(downpayment_wallet or "0.00")).quantize(Decimal("0.01"))
            total_downpayment = (dp_cash + dp_wallet).quantize(Decimal("0.01"))

            if total_downpayment > total_ttc:
                raise SplitPaymentMismatchException("Downpayment cannot exceed order Total TTC.")

            remaining_credit = (total_ttc - total_downpayment).quantize(Decimal("0.01"))
            prior_debt = Decimal(str(res["Current_Debt"])).quantize(Decimal("0.01"))
            credit_limit = Decimal(str(res["Credit_Limit"])).quantize(Decimal("0.01"))
            new_total_debt = (prior_debt + remaining_credit).quantize(Decimal("0.01"))

            if credit_limit > Decimal("0.00") and new_total_debt > credit_limit:
                raise ValueError(
                    f"Credit ceiling exceeded. Limit: {credit_limit}, Prior Debt: {prior_debt}, "
                    f"Requested Credit: {remaining_credit}, New Total Debt: {new_total_debt}"
                )

            # 3. Create Bon Crédit Invoice
            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            inv_num = format_invoice_number("FAC-CR", order_id)
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
            total_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))
            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
            if dp_cash > Decimal("0.00") and norm_method != "Cash":
                cursor.execute(
                    """
                    INSERT INTO Sales_Invoices (
                        Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                        Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                        Created_By, Cash_Session_ID, Payment_Method,
                        Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Card,
                        Amount_Paid_Wallet, Amount_Remaining_Credit
                    ) VALUES (%s, %s, %s, CURDATE(), 'Validated', %s, %s, %s, %s, %s, %s, 'BON_CREDIT', 0.00, %s, %s, %s)
                    """,
                    (
                        inv_num,
                        int(order_id),
                        int(res["Client_ID"]),
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(cashier_user_id),
                        int(cash_session_id) if cash_session_id else None,
                        norm_method,
                        dp_cash,
                        dp_wallet,
                        remaining_credit,
                    ),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO Sales_Invoices (
                        Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                        Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                        Created_By, Cash_Session_ID, Payment_Method,
                        Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Wallet,
                        Amount_Remaining_Credit
                    ) VALUES (%s, %s, %s, CURDATE(), 'Validated', %s, %s, %s, %s, %s, 'Other', 'BON_CREDIT', %s, %s, %s)
                    """,
                    (
                        inv_num,
                        int(order_id),
                        int(res["Client_ID"]),
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(cashier_user_id),
                        int(cash_session_id) if cash_session_id else None,
                        dp_cash,
                        dp_wallet,
                        remaining_credit,
                    ),
                )
            invoice_id = cursor.lastrowid

            # 4. Debit wallet if downpayment_wallet > 0
            if dp_wallet > Decimal("0.00"):
                self._debit_client_wallet_locked(
                    cursor,
                    int(res["Client_ID"]),
                    dp_wallet,
                    invoice_id,
                    int(cashier_user_id),
                    f"Acompte portefeuille sur Bon Crédit #{inv_num}",
                    wallet_source=wallet_source,
                )

            # 5. Update physical Caisse session if cash downpayment was paid
            if cash_session_id and dp_cash > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (dp_cash, int(cash_session_id)),
                )

            # 6. Record immutable Admin Approval Audit Log
            auth_hash = hashlib.sha256(
                f"{order_id}:{admin_user_id}:{remaining_credit}:{datetime.now().isoformat()}".encode("utf-8")
            ).hexdigest()
            cursor.execute(
                """
                INSERT INTO Sales_Invoices_Credit_Approvals (
                    Invoice_ID, Order_ID, Client_ID, Admin_User_ID,
                    Authorization_Code_Hash, Client_Prior_Debt, Client_Credit_Limit,
                    Approved_Credit_Amount, Downpayment_Amount, Admin_Notes, Terminal_IP
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    invoice_id,
                    int(order_id),
                    int(res["Client_ID"]),
                    int(admin_user_id),
                    auth_hash,
                    prior_debt,
                    credit_limit,
                    remaining_credit,
                    total_downpayment,
                    admin_notes,
                    terminal_ip,
                ),
            )

            # 7. Update Client Outstanding Debt
            cursor.execute(
                """
                UPDATE Clients
                SET Current_Debt = COALESCE(Current_Debt, 0.00) + %s
                WHERE Client_ID = %s
                """,
                (remaining_credit, int(res["Client_ID"])),
            )

            # 8. Generate Payment Schedule Installments
            if remaining_credit > Decimal("0.00") and installments_count >= 1:
                inst_count = max(1, int(installments_count))
                base_inst = (remaining_credit / inst_count).quantize(Decimal("0.01"))
                allocated = Decimal("0.00")
                for idx in range(1, inst_count + 1):
                    amt = (remaining_credit - allocated) if idx == inst_count else base_inst
                    allocated += amt
                    due_dt = (date.today() + timedelta(days=30 * idx)).isoformat()
                    cursor.execute(
                        """
                        INSERT INTO Client_Payment_Schedules (
                            Invoice_ID, Client_ID, Installment_Number, Due_Date, Amount_Due, Status
                        ) VALUES (%s, %s, %s, %s, %s, 'PENDING')
                        """,
                        (invoice_id, int(res["Client_ID"]), idx, due_dt, amt),
                    )

            # 9. Advance Order to Dispatch Queue
            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'APPROVED_CREDIT_PENDING_DISPATCH', Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=res.get("Order_Number"),
                event_type="CREDIT_APPROVED",
                old_value=str(res.get("Status") or "CONFIRMED_PENDING_PAYMENT"),
                new_value=f"Acompte: {total_downpayment} DA | Crédit: {remaining_credit} DA",
                summary=f"Crédit autorisé ({remaining_credit} DA) • {admin_notes or ''}".strip(),
                user_id=admin_user_id or cashier_user_id,
            )

            conn.commit()
            return {
                "success": True,
                "invoice_id": invoice_id,
                "invoice_number": inv_num,
                "approved_credit_amount": float(remaining_credit),
                "downpayment_paid": float(total_downpayment),
                "new_client_debt": float(new_total_debt),
                "bond_type": res.get("Bond_Type") or "BON_CREDIT",
                "converted_from": converted_from,
                "status": "APPROVED_CREDIT_PENDING_DISPATCH",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error authorizing Bon Crédit: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def validate_bon_livraison_advance(
        self,
        order_id: int,
        cashier_user_id: int,
        cash_session_id: Optional[int],
        advance_cash: Decimal = Decimal("0.00"),
        advance_wallet: Decimal = Decimal("0.00"),
        wallet_source: str = "AUTO",
        payment_method: str = "Cash",
        target_bond_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validates a Bon de Livraison (سند توصيل مع الدفع عند الاستلام) at the Caisse before dispatch.
        Allows recording an optional advance deposit (تسبيق مالي) in Caisse, unlocking the order for Dispatch,
        with the remaining balance to be settled upon delivery return.
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._ensure_bond_enum_schema(cursor, conn)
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
                raise ValueError("Order not found.")

            converted_from = None
            if target_bond_type:
                converted_from = self._convert_order_bond_type_locked(
                    cursor, order, target_bond_type, cashier_user_id
                )

            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            total_ttc = Decimal(str(order["Total_Amount_TTC"])).quantize(Decimal("0.01"))
            adv_cash_raw = max(Decimal("0.00"), Decimal(str(advance_cash or "0.00")).quantize(Decimal("0.01")))
            adv_wallet_raw = max(Decimal("0.00"), Decimal(str(advance_wallet or "0.00")).quantize(Decimal("0.01")))

            # Cap wallet deduction at order Total TTC, and compute change due if cash tendered exceeds remaining TTC
            adv_wallet = min(adv_wallet_raw, total_ttc).quantize(Decimal("0.01"))
            max_cash_needed = max(Decimal("0.00"), (total_ttc - adv_wallet).quantize(Decimal("0.01")))
            change_due = max(Decimal("0.00"), (adv_cash_raw - max_cash_needed).quantize(Decimal("0.01")))
            adv_cash = min(adv_cash_raw, max_cash_needed).quantize(Decimal("0.01"))
            total_advance = (adv_cash + adv_wallet).quantize(Decimal("0.01"))

            remaining_cod = max(Decimal("0.00"), (total_ttc - total_advance).quantize(Decimal("0.01")))
            # If client paid 100% at Caisse, automatically convert PL -> PC (preserving WITH_DELIVERY)!
            _fully_paid_at_caisse = total_ttc > Decimal("0.00") and remaining_cod == Decimal("0.00")
            if _fully_paid_at_caisse and str(order.get("Bond_Type") or "").upper() == "BON_LIVRAISON":
                _conv_prev = self._convert_order_bond_type_locked(cursor, order, "BON_C", cashier_user_id)
                if _conv_prev and not converted_from:
                    converted_from = _conv_prev
                order["Bond_Type"] = "BON_C"
            _eff_prefix = "FAC-C" if _fully_paid_at_caisse else "BL-LIV"
            _eff_settlement = "BON_C_CASH" if _fully_paid_at_caisse else "BON_LIVRAISON"
            inv_num = format_invoice_number(_eff_prefix, order_id)
            total_ht = (total_ttc / Decimal("1.19")).quantize(Decimal("0.01"))
            total_tva = (total_ttc - total_ht).quantize(Decimal("0.01"))
            inv_status = "Paid" if remaining_cod == Decimal("0.00") else "Validated"
            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
            if adv_cash > Decimal("0.00") and norm_method != "Cash":
                cursor.execute(
                    """
                    INSERT INTO Sales_Invoices (
                        Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                        Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                        Created_By, Cash_Session_ID, Payment_Method,
                        Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Card,
                        Amount_Paid_Wallet, Amount_Remaining_Credit, Delivery_Status
                    ) VALUES (%s, %s, %s, CURDATE(), %s, %s, %s, %s, %s, %s, %s, %s, 0.00, %s, %s, %s, 'PENDING_DISPATCH')
                    """,
                    (
                        inv_num,
                        int(order_id),
                        int(order["Client_ID"]),
                        inv_status,
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(cashier_user_id),
                        int(cash_session_id) if cash_session_id else None,
                        norm_method,
                        _eff_settlement,
                        adv_cash,
                        adv_wallet,
                        remaining_cod,
                    ),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO Sales_Invoices (
                        Invoice_No, Order_ID, Client_ID, Invoice_Date, Status,
                        Total_Amount_HT, Total_TVA, Total_Amount_TTC,
                        Created_By, Cash_Session_ID, Payment_Method,
                        Bond_Settlement_Type, Amount_Paid_Cash, Amount_Paid_Wallet,
                        Amount_Remaining_Credit, Delivery_Status
                    ) VALUES (%s, %s, %s, CURDATE(), %s, %s, %s, %s, %s, %s, 'Cash', %s, %s, %s, %s, 'PENDING_DISPATCH')
                    """,
                    (
                        inv_num,
                        int(order_id),
                        int(order["Client_ID"]),
                        inv_status,
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(cashier_user_id),
                        int(cash_session_id) if cash_session_id else None,
                        _eff_settlement,
                        total_ttc,
                        int(cashier_user_id),
                        int(cash_session_id) if cash_session_id else None,
                        adv_cash,
                        adv_wallet,
                        remaining_cod,
                    ),
                )
            invoice_id = cursor.lastrowid

            if adv_wallet > Decimal("0.00"):
                self._debit_client_wallet_locked(
                    cursor,
                    int(order["Client_ID"]),
                    adv_wallet,
                    invoice_id,
                    int(cashier_user_id),
                    f"Avance portefeuille sur Bon de Livraison #{inv_num}",
                    wallet_source=wallet_source,
                )

            if cash_session_id and adv_cash > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (adv_cash, int(cash_session_id)),
                )

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'APPROVED_LIVRAISON_PENDING_DISPATCH',
                    Delivery_Mode = 'WITH_DELIVERY',
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order.get("Order_Number"),
                event_type="LIVRAISON_VALIDATED",
                old_value=str(order.get("Status") or "CONFIRMED_PENDING_PAYMENT"),
                new_value=f"Avance: {total_advance} DA | COD restant: {remaining_cod} DA",
                summary=f"Bon Livraison validé en Caisse ({norm_method})",
                user_id=cashier_user_id,
            )

            conn.commit()
            return {
                "success": True,
                "invoice_id": invoice_id,
                "invoice_number": inv_num,
                "advance_paid": float(total_advance),
                "change_due": float(change_due),
                "remaining_on_delivery": float(remaining_cod),
                "bond_type": order.get("Bond_Type") or "BON_LIVRAISON",
                "converted_from": converted_from,
                "status": "PAID_PENDING_DISPATCH" if _fully_paid_at_caisse else "APPROVED_LIVRAISON_PENDING_DISPATCH",
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error validating Bon de Livraison advance: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def settle_bon_livraison_cod(
        self,
        invoice_id: int,
        cashier_user_id: int,
        cash_session_id: Optional[int],
        collected_cash: Decimal,
        payment_method: str = "Cash",
    ) -> Dict[str, Any]:
        """
        Completes the remaining payment of a Bon de Livraison after delivery to the customer (استكمال الباقي بعد التوصيل).
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Invoice_ID, Order_ID, Client_ID, Amount_Paid_Cash, Amount_Remaining_Credit
                FROM Sales_Invoices
                WHERE Invoice_ID = %s
                FOR UPDATE
                """,
                (int(invoice_id),),
            )
            inv = cursor.fetchone()
            if not inv:
                raise ValueError("Delivery invoice not found.")

            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            rem_due = Decimal(str(inv.get("Amount_Remaining_Credit") or "0.00")).quantize(Decimal("0.01"))
            cash_in = Decimal(str(collected_cash)).quantize(Decimal("0.01"))
            if cash_in <= Decimal("0.00"):
                raise ValueError("Le montant encaissé doit être supérieur à zéro.")

            applied = min(cash_in, rem_due) if rem_due > Decimal("0.00") else Decimal("0.00")
            new_rem = max(Decimal("0.00"), (rem_due - applied).quantize(Decimal("0.01")))
            is_fully_paid = (new_rem <= Decimal("0.00"))
            inv_status = "Paid" if is_fully_paid else "Partial"
            deliv_status = "DELIVERED_PAID" if is_fully_paid else "PARTIALLY_PAID"

            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
            if norm_method == "Cash":
                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Status = %s,
                        Amount_Paid_Cash = COALESCE(Amount_Paid_Cash, 0.00) + %s,
                        Amount_Remaining_Credit = %s,
                        Delivery_Status = %s
                    WHERE Invoice_ID = %s
                    """,
                    (inv_status, applied, new_rem, deliv_status, int(invoice_id)),
                )
            else:
                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Status = %s,
                        Amount_Paid_Card = COALESCE(Amount_Paid_Card, 0.00) + %s,
                        Payment_Method = %s,
                        Amount_Remaining_Credit = %s,
                        Delivery_Status = %s
                    WHERE Invoice_ID = %s
                    """,
                    (inv_status, applied, norm_method, new_rem, deliv_status, int(invoice_id)),
                )

            if cash_session_id and applied > Decimal("0.00"):
                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (applied, int(cash_session_id)),
                )

            if inv.get("Order_ID"):
                ord_id_int = int(inv["Order_ID"])
                if is_fully_paid:
                    cursor.execute(
                        """
                        SELECT
                            COALESCE(SUM(Quantity_Ordered), 0) AS Qty_Ordered,
                            COALESCE(SUM(Quantity_Dispatched), 0) AS Qty_Dispatched
                        FROM Sales_Order_Lines_Theoretical
                        WHERE Order_ID = %s
                        """,
                        (ord_id_int,),
                    )
                    line_tot = cursor.fetchone() or {}
                    qty_ord_tot = int(line_tot.get("Qty_Ordered") or 0)
                    qty_disp_tot = int(line_tot.get("Qty_Dispatched") or 0)
                    if qty_ord_tot <= 0 or qty_disp_tot >= qty_ord_tot:
                        next_ord_status = "COMPLETED"
                    elif qty_disp_tot > 0:
                        next_ord_status = "PARTIALLY_DISPATCHED"
                    else:
                        next_ord_status = "PAID_PENDING_DISPATCH"
                    cursor.execute(
                        """
                        UPDATE Sales_Orders_Theoretical
                        SET Status = %s,
                            Bond_Type = CASE WHEN Bond_Type = 'BON_LIVRAISON' THEN 'BON_C' ELSE Bond_Type END,
                            Updated_At = NOW()
                        WHERE Order_ID = %s
                        """,
                        (next_ord_status, ord_id_int),
                    )
                else:
                    cursor.execute(
                        "UPDATE Sales_Orders_Theoretical SET Updated_At = NOW() WHERE Order_ID = %s",
                        (ord_id_int,),
                    )
                cursor.execute(
                    "SELECT Order_Number FROM Sales_Orders_Theoretical WHERE Order_ID = %s LIMIT 1",
                    (int(inv["Order_ID"]),),
                )
                o_num_row = cursor.fetchone() or {}
                self.log_bon_event(
                    cursor,
                    order_id=int(inv["Order_ID"]),
                    order_number=o_num_row.get("Order_Number"),
                    event_type="PAYMENT_RECEIVED",
                    new_value=f"+{applied} DA ({norm_method})",
                    summary=(
                        f"Règlement COD livraison complété ({applied} DA)"
                        if is_fully_paid
                        else f"Paiement partiel COD ({applied} DA, reste {new_rem} DA)"
                    ),
                    user_id=cashier_user_id,
                )

            conn.commit()
            return {
                "success": True,
                "invoice_id": int(invoice_id),
                "settled_cod_amount": float(applied),
                "remaining_due": float(new_rem),
                "is_fully_paid": is_fully_paid,
                "delivery_status": deliv_status,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error settling Bon de Livraison COD: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def cancel_or_remove_caisse_order(
        self,
        order_id: int,
        user_id: int = 1,
        reason: str = "Annulation / Retrait Caisse",
    ) -> Dict[str, Any]:
        """
        Cancels and removes an order pending in Caisse ('CONFIRMED_PENDING_PAYMENT' or 'DISPATCHED_PENDING_COD'),
        releases the reserved theoretical stock on Inventory_Batches, and marks the order status as 'CANCELLED'.
        """
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True) if hasattr(conn, "cursor") else None
        try:
            self._safe_start_transaction(conn)

            # 1. Lock and inspect order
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
                raise ValueError(f"Order #{order_id} not found.")

            current_status = str(order.get("Status") or "")
            if current_status not in ("CONFIRMED_PENDING_PAYMENT", "DISPATCHED_PENDING_COD"):
                raise ValueError(
                    f"Cannot cancel order '{order.get('Order_Number')}' in current status: {current_status}. "
                    "Only pending Caisse orders can be removed or cancelled."
                )

            # 2. Retrieve order lines
            cursor.execute(
                """
                SELECT Line_ID, Product_ID, Quantity_Ordered
                FROM Sales_Order_Lines_Theoretical
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )
            lines = cursor.fetchall() or []

            # 3. Release theoretical reservations on active batches
            for line in lines:
                prod_id = int(line["Product_ID"])
                qty_to_release = int(line["Quantity_Ordered"])
                if qty_to_release <= 0:
                    continue

                cursor.execute(
                    """
                    SELECT Batch_ID, COALESCE(Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty
                    FROM Inventory_Batches
                    WHERE Product_ID = %s AND Theoretical_Reserved_Qty > 0
                    ORDER BY Batch_ID DESC
                    FOR UPDATE
                    """,
                    (prod_id,),
                )
                batches = cursor.fetchall() or []
                remaining = qty_to_release
                for b in batches:
                    res_qty = int(b["Theoretical_Reserved_Qty"])
                    alloc = min(remaining, res_qty)
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Theoretical_Reserved_Qty = GREATEST(0, Theoretical_Reserved_Qty - %s)
                        WHERE Batch_ID = %s
                        """,
                        (alloc, b["Batch_ID"]),
                    )
                    remaining -= alloc
                    if remaining <= 0:
                        break

            # 4. Set order Status to CANCELLED
            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'CANCELLED', Cancellation_Reason = %s, Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (reason, int(order_id)),
            )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order.get("Order_Number"),
                event_type="CANCELLED",
                old_value=current_status,
                new_value="CANCELLED",
                summary=f"Annulation en Caisse : {reason}",
                user_id=user_id,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order.get("Order_Number"),
                "status": "CANCELLED",
                "message": f"Order {order.get('Order_Number')} successfully cancelled and removed from Caisse.",
            }
        except Exception as err:
            if hasattr(conn, "rollback"):
                conn.rollback()
            logger.error(f"Failed to cancel/remove caisse order #{order_id}: {err}")
            raise
        finally:
            if cursor:
                cursor.close()
            if getattr(self, "db", None) is not None and hasattr(self.db, "get_raw_connection"):
                conn.close()

    def _reverse_order_financials_locked(
        self,
        cursor,
        order_id: int,
        order_row: Dict[str, Any],
        user_id: int,
        admin_user_id: Optional[int],
        reason: str,
        refund_method: str = "Cash",
    ) -> Decimal:
        """Cancels non-cancelled invoices for order_id and records an offsetting OUT refund movement."""
        cursor.execute(
            """
            SELECT
                i.Invoice_ID, i.Invoice_No, i.Cash_Session_ID, i.Payment_Method,
                COALESCE(i.Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                COALESCE(i.Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                COALESCE(i.Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet
            FROM Sales_Invoices i
            WHERE i.Order_ID = %s AND i.Status != 'Cancelled'
            FOR UPDATE
            """,
            (int(order_id),),
        )
        invoices = cursor.fetchall() or []
        total_cash_card_refund = Decimal("0.00")
        total_wallet_refund = Decimal("0.00")
        order_num = str(order_row.get("Order_Number") or f"#{order_id}")
        client_id = int(order_row.get("Client_ID") or 1)
        actor_uid = int(admin_user_id or user_id or 1)

        for inv in invoices:
            inv_id = int(inv["Invoice_ID"])
            paid_cash = Decimal(str(inv.get("Amount_Paid_Cash") or "0.00")).quantize(Decimal("0.01"))
            paid_card = Decimal(str(inv.get("Amount_Paid_Card") or "0.00")).quantize(Decimal("0.01"))
            paid_wallet = Decimal(str(inv.get("Amount_Paid_Wallet") or "0.00")).quantize(Decimal("0.01"))

            cursor.execute(
                "SELECT COALESCE(SUM(Amount), 0.00) AS SubTotal FROM Client_Payments WHERE Invoice_ID = %s",
                (inv_id,),
            )
            sub_row = cursor.fetchone() or {}
            sub_paid = Decimal(str(sub_row.get("SubTotal") or "0.00")).quantize(Decimal("0.01"))

            inv_cash_refund = paid_cash + sub_paid
            total_cash_card_refund += inv_cash_refund + paid_card
            total_wallet_refund += paid_wallet

            cursor.execute(
                "UPDATE Sales_Invoices SET Status = 'Cancelled' WHERE Invoice_ID = %s",
                (inv_id,),
            )

            cs_id = inv.get("Cash_Session_ID")
            if cs_id and (inv_cash_refund > Decimal("0.00") or paid_card > Decimal("0.00")):
                try:
                    cursor.execute(
                        """
                        UPDATE POS_Cash_Sessions
                        SET Expected_Cash = COALESCE(Expected_Cash, 0.00) - %s,
                            Expected_Card = COALESCE(Expected_Card, 0.00) - %s
                        WHERE Cash_Session_ID = %s
                        """,
                        (inv_cash_refund, paid_card, int(cs_id)),
                    )
                except Exception as cs_err:
                    logger.debug(f"POS_Cash_Sessions decrement skipped: {cs_err}")

        if total_wallet_refund > Decimal("0.00") and client_id > 0:
            try:
                wallet = self._get_or_create_wallet_locked(cursor, client_id)
                bal_before = wallet["Current_Balance"]
                bal_after = (bal_before + total_wallet_refund).quantize(Decimal("0.01"))
                real_after = (wallet["Real_Deposit_Balance"] + total_wallet_refund).quantize(Decimal("0.01"))
                cursor.execute(
                    """
                    UPDATE Client_Wallets
                    SET Current_Balance = %s, Real_Deposit_Balance = %s
                    WHERE Wallet_ID = %s
                    """,
                    (bal_after, real_after, wallet["Wallet_ID"]),
                )
                cursor.execute(
                    """
                    INSERT INTO Client_Wallet_Transactions (
                        Wallet_ID, Client_ID, Transaction_Type, Amount,
                        Balance_Before, Balance_After, Source_Document_Type,
                        Source_Document_ID, Authorized_By_User_ID,
                        Affects_Physical_Caisse, Transaction_Notes
                    ) VALUES (%s, %s, 'DEPOSIT_IN', %s, %s, %s, 'ANNULATION', %s, %s, FALSE, %s)
                    """,
                    (
                        wallet["Wallet_ID"],
                        client_id,
                        total_wallet_refund,
                        bal_before,
                        bal_after,
                        int(order_id),
                        actor_uid,
                        f"Remboursement portefeuille sur annulation {order_num}",
                    ),
                )
            except Exception as wal_err:
                logger.warning(f"Wallet refund reversal failed for order #{order_id}: {wal_err}")

        if total_cash_card_refund > Decimal("0.00"):
            method_norm = str(refund_method or "Cash").strip()
            if method_norm.upper() == "CASH":
                method_norm = "Cash"
            reason_clean = (reason or "Annulation client / retour caisse").strip()
            try:
                tr_code, _, _ = next_sequential_code(cursor, "Treasury_Movements", "Movement_Code", "TR-OUT")
                cursor.execute(
                    """
                    INSERT INTO Treasury_Movements (
                        Movement_Code, Direction, Operation_Type, Payment_Method,
                        Amount, Category, Reason, Reference, Notes, Movement_Date, Created_By
                    ) VALUES (%s, 'OUT', 'REFUND', %s, %s, %s, %s, %s, %s, NOW(), %s)
                    """,
                    (
                        tr_code,
                        method_norm,
                        total_cash_card_refund,
                        "Remboursement",
                        f"Annulation & Remboursement {order_num} ({reason_clean})"[:255],
                        order_num[:120],
                        f"Validé par Admin#{actor_uid}",
                        actor_uid,
                    ),
                )
            except Exception as tr_err:
                logger.warning(f"Could not insert Treasury_Movements refund for {order_num}: {tr_err}")

        return (total_cash_card_refund + total_wallet_refund).quantize(Decimal("0.01"))

    def cancel_paid_caisse_bon_and_refund(
        self,
        order_id: int,
        user_id: int = 1,
        admin_user_id: Optional[int] = None,
        reason: str = "",
        refund_method: str = "Cash",
    ) -> Dict[str, Any]:
        """
        Video 6: Soft-cancels a paid Caisse bon (never hard-deletes audit records),
        releases un-dispatched theoretical reservations, cancels active Sales_Invoices,
        and logs an offsetting OUT REFUND movement in Treasury/Caisse.
        """
        reason_clean = str(reason or "").strip() or "Annulation & Remboursement Caisse"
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
            if str(order.get("Status") or "").upper() == "CANCELLED":
                raise ValueError(f"Le bon '{order.get('Order_Number')}' est déjà annulé.")

            cursor.execute(
                """
                SELECT Line_ID, Product_ID, Quantity_Ordered, COALESCE(Quantity_Dispatched, 0) AS Quantity_Dispatched
                FROM Sales_Order_Lines_Theoretical
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )
            lines = cursor.fetchall() or []
            for line in lines:
                dispatched = int(line.get("Quantity_Dispatched") or 0)
                if dispatched > 0:
                    raise ValueError(
                        f"Le bon '{order.get('Order_Number')}' possède déjà {dispatched} article(s) sortis du magasin. "
                        "Utilisez l'annulation avec retour stock depuis Sortie Magasin."
                    )

            for line in lines:
                prod_id = int(line["Product_ID"])
                qty_to_release = int(line["Quantity_Ordered"] or 0)
                if qty_to_release <= 0:
                    continue
                cursor.execute(
                    """
                    SELECT Batch_ID, COALESCE(Theoretical_Reserved_Qty, 0) AS Theoretical_Reserved_Qty
                    FROM Inventory_Batches
                    WHERE Product_ID = %s AND Theoretical_Reserved_Qty > 0
                    ORDER BY Batch_ID DESC
                    FOR UPDATE
                    """,
                    (prod_id,),
                )
                remaining = qty_to_release
                for b in (cursor.fetchall() or []):
                    alloc = min(remaining, int(b["Theoretical_Reserved_Qty"]))
                    cursor.execute(
                        """
                        UPDATE Inventory_Batches
                        SET Theoretical_Reserved_Qty = GREATEST(0, Theoretical_Reserved_Qty - %s)
                        WHERE Batch_ID = %s
                        """,
                        (alloc, b["Batch_ID"]),
                    )
                    remaining -= alloc
                    if remaining <= 0:
                        break

            refunded_amount = self._reverse_order_financials_locked(
                cursor,
                order_id=int(order_id),
                order_row=order,
                user_id=user_id,
                admin_user_id=admin_user_id,
                reason=reason_clean,
                refund_method=refund_method,
            )

            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'CANCELLED', Cancellation_Reason = %s, Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (reason_clean[:255], int(order_id)),
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order.get("Order_Number"),
                "status": "CANCELLED",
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

