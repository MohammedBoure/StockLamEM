# database/bond_lifecycle_manager/_caisse/_cash_versement.py

from decimal import Decimal
from typing import Any, Dict, Optional

from ...document_code_generator import (
    format_invoice_number,
)
from .._common import (
    SplitPaymentMismatchException,
    logger,
)

class CaisseCashVersementMixin:
    """Bon C (Cash) and Bon Versement validations."""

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
                "SELECT Invoice_ID, Invoice_No FROM Sales_Invoices WHERE Order_ID = %s OR Invoice_No = %s ORDER BY Invoice_ID DESC LIMIT 1",
                (int(order_id), invoice_num),
            )
            _existing_inv = cursor.fetchone()
            if isinstance(_existing_inv, dict) and _existing_inv.get("Invoice_ID"):
                invoice_id = int(_existing_inv["Invoice_ID"])
                invoice_num = str(_existing_inv["Invoice_No"] or invoice_num)
                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Client_ID = %s,
                        Status = 'Paid',
                        Total_Amount_HT = %s,
                        Total_TVA = %s,
                        Total_Amount_TTC = %s,
                        Cash_Session_ID = COALESCE(%s, Cash_Session_ID),
                        Payment_Method = %s,
                        Bond_Settlement_Type = 'BON_C_CASH',
                        Amount_Paid_Cash = %s,
                        Amount_Paid_Card = %s,
                        Amount_Paid_Wallet = %s,
                        Amount_Remaining_Credit = 0.00
                    WHERE Invoice_ID = %s
                    """,
                    (
                        int(order["Client_ID"]),
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(cash_session_id) if cash_session_id else None,
                        norm_method,
                        net_cash_retained,
                        card_applied,
                        wallet_applied,
                        invoice_id,
                    ),
                )
            else:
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
                SET Status = 'PAID_PENDING_DISPATCH',
                    Bond_Type = 'BON_C',
                    Updated_At = NOW()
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
                "bond_type": "BON_C",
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
            wallet_dec_raw = Decimal(str(amount_paid_wallet or "0.00")).quantize(Decimal("0.01"))
            if cash_dec < Decimal("0.00") or wallet_dec_raw < Decimal("0.00"):
                raise ValueError("Les montants saisis ne peuvent pas être négatifs.")

            wallet_dec = min(wallet_dec_raw, total_ttc).quantize(Decimal("0.01"))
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
                "SELECT Invoice_ID, Invoice_No FROM Sales_Invoices WHERE Order_ID = %s OR Invoice_No = %s ORDER BY Invoice_ID DESC LIMIT 1",
                (int(order_id), invoice_num),
            )
            _existing_vrs = cursor.fetchone()
            if isinstance(_existing_vrs, dict) and _existing_vrs.get("Invoice_ID"):
                invoice_id = int(_existing_vrs["Invoice_ID"])
                invoice_num = str(_existing_vrs["Invoice_No"] or invoice_num)
                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Client_ID = %s,
                        Status = %s,
                        Total_Amount_HT = %s,
                        Total_TVA = %s,
                        Total_Amount_TTC = %s,
                        Cash_Session_ID = COALESCE(%s, Cash_Session_ID),
                        Payment_Method = %s,
                        Bond_Settlement_Type = 'BON_VERSEMENT',
                        Amount_Paid_Cash = %s,
                        Amount_Paid_Card = %s,
                        Amount_Paid_Wallet = %s,
                        Amount_Remaining_Credit = %s
                    WHERE Invoice_ID = %s
                    """,
                    (
                        int(order["Client_ID"]),
                        inv_status,
                        total_ht,
                        total_tva,
                        total_ttc,
                        int(cash_session_id) if cash_session_id else None,
                        norm_method,
                        paid_cash_col,
                        paid_card_col,
                        wallet_dec,
                        remaining_credit,
                        invoice_id,
                    ),
                )
            else:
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
                if norm_method in ("Cash", "Espèce"):
                    cursor.execute(
                        """
                        UPDATE POS_Cash_Sessions
                        SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                        WHERE Cash_Session_ID = %s
                        """,
                        (net_cash_retained, int(cash_session_id)),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE POS_Cash_Sessions
                        SET Expected_Card = COALESCE(Expected_Card, 0.00) + %s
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

            synced_bond_type = "BON_VERSEMENT" if remaining_credit > Decimal("0.00") else "BON_C"
            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = 'COMPLETED',
                    Bond_Type = %s,
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (synced_bond_type, int(order_id)),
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
                "bond_type": synced_bond_type,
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
