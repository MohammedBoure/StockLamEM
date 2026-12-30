# database/bond_lifecycle_manager/_queries_payments/_payments_edit.py

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, Optional

from ...document_code_generator import (
    next_sequential_code,
)
from .._common import (
    logger,
)

class BondPaymentsEditMixin:
    """Bon payment edits, deletions, and money adjustments."""

    def update_bon_payment(
        self,
        order_id: int,
        entry_type: str,
        payment_id: Optional[int],
        new_amount: Decimal,
        payment_method: str = "Cash",
        payment_date: Optional[str] = None,
        notes: str = "",
        user_id: int = 1,
    ) -> Dict[str, Any]:
        """
        Modifies an existing payment entry on a Bon (either a Client_Payments installment
        or the initial cash/card payment on Sales_Invoices), recalculating remaining credit.
        """
        new_dec = Decimal(str(new_amount or "0.00")).quantize(Decimal("0.01"))
        if new_dec <= Decimal("0.00"):
            raise ValueError("Le montant modifié doit être strictement positif.")

        etype = (entry_type or "CLIENT_PAYMENT").strip().upper()
        pay_date_str = (payment_date or datetime.now().strftime("%Y-%m-%d")).strip()[:10]
        note_clean = (notes or "").strip()

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            norm_method = self._normalize_bon_payment_method(payment_method, cursor)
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
                raise ValueError("Bon introuvable.")

            cursor.execute(
                """
                SELECT Invoice_ID,
                       COALESCE(Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                       COALESCE(Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                       COALESCE(Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                LIMIT 1
                FOR UPDATE
                """,
                (int(order_id),),
            )
            inv = cursor.fetchone()
            if not inv:
                raise ValueError("Aucune facture associée à ce bon.")

            invoice_id = int(inv["Invoice_ID"])
            total_ttc = Decimal(str(order.get("Total_Amount_TTC") or "0.00")).quantize(Decimal("0.01"))
            bond_type = str(order.get("Bond_Type") or "BON_VERSEMENT").upper()
            init_cash_card = (
                Decimal(str(inv.get("Amount_Paid_Cash") or "0.00"))
                + Decimal(str(inv.get("Amount_Paid_Card") or "0.00"))
            ).quantize(Decimal("0.01"))
            init_wallet = Decimal(str(inv.get("Amount_Paid_Wallet") or "0.00")).quantize(Decimal("0.01"))

            cursor.execute(
                "SELECT COALESCE(SUM(Amount), 0.00) AS Sub_Total FROM Client_Payments WHERE Invoice_ID = %s",
                (invoice_id,),
            )
            sub_total = Decimal(str((cursor.fetchone() or {}).get("Sub_Total") or "0.00")).quantize(Decimal("0.01"))

            if etype == "CLIENT_PAYMENT":
                if not payment_id:
                    raise ValueError("Identifiant de paiement manquant.")
                cursor.execute(
                    "SELECT Payment_ID, Amount FROM Client_Payments WHERE Payment_ID = %s AND Invoice_ID = %s FOR UPDATE",
                    (int(payment_id), invoice_id),
                )
                target = cursor.fetchone()
                if not target:
                    raise ValueError("Paiement introuvable pour ce bon.")
                old_amt = Decimal(str(target.get("Amount") or "0.00")).quantize(Decimal("0.01"))
                other_paid = (init_cash_card + init_wallet + sub_total - old_amt).quantize(Decimal("0.01"))
                new_applied = new_dec
                cp_method = norm_method if norm_method in ("Espèce", "Chèque", "Virement", "Versement", "Autre", "CCP", "BaridiMob", "TPE") else "Espèce"
                cursor.execute(
                    """
                    UPDATE Client_Payments
                    SET Amount = %s, Payment_Method = %s, Payment_Date = %s, Notes = %s
                    WHERE Payment_ID = %s
                    """,
                    (new_applied, cp_method, pay_date_str, note_clean, int(payment_id)),
                )
                delta = (new_applied - old_amt).quantize(Decimal("0.01"))
                new_rem = max(Decimal("0.00"), (total_ttc - (other_paid + new_applied)).quantize(Decimal("0.01")))
                inv_status = "Paid" if new_rem <= Decimal("0.00") else "Partial"
                cursor.execute(
                    "UPDATE Sales_Invoices SET Amount_Remaining_Credit = %s, Status = %s WHERE Invoice_ID = %s",
                    (new_rem, inv_status, invoice_id),
                )
            elif etype == "INVOICE_INITIAL":
                old_amt = init_cash_card
                other_paid = (init_wallet + sub_total).quantize(Decimal("0.01"))
                new_applied = new_dec
                paid_cash_col = new_applied if norm_method in ("Cash", "Espèce") else Decimal("0.00")
                paid_card_col = new_applied if norm_method not in ("Cash", "Espèce") else Decimal("0.00")
                delta = (new_applied - old_amt).quantize(Decimal("0.01"))
                new_rem = max(Decimal("0.00"), (total_ttc - (other_paid + new_applied)).quantize(Decimal("0.01")))
                inv_status = "Paid" if new_rem <= Decimal("0.00") else "Partial"
                cursor.execute(
                    """
                    UPDATE Sales_Invoices
                    SET Amount_Paid_Cash = %s,
                        Amount_Paid_Card = %s,
                        Payment_Method = %s,
                        Amount_Remaining_Credit = %s,
                        Status = %s
                    WHERE Invoice_ID = %s
                    """,
                    (paid_cash_col, paid_card_col, norm_method, new_rem, inv_status, invoice_id),
                )
            else:
                raise ValueError("Ce type de paiement ne peut pas être modifié.")

            if bond_type != "BON_LIVRAISON" and delta != Decimal("0.00"):
                cursor.execute(
                    "UPDATE Clients SET Current_Debt = GREATEST(0.00, COALESCE(Current_Debt, 0.00) - %s) WHERE Client_ID = %s",
                    (delta, int(order["Client_ID"])),
                )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order.get("Order_Number"),
                event_type="PAYMENT_UPDATED",
                old_value=f"{old_amt} DA",
                new_value=f"{new_applied} DA ({norm_method})",
                summary=f"Paiement modifié : {old_amt} DA -> {new_applied} DA",
                user_id=user_id,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "invoice_id": invoice_id,
                "new_amount": float(new_applied),
                "remaining_amount": float(new_rem),
                "status": inv_status,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error updating payment on bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def delete_bon_payment(self, order_id: int, payment_id: int, user_id: int = 1) -> Dict[str, Any]:
        """Deletes a subsequent Client_Payments installment from a Bon and restores remaining balance."""
        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            self._safe_start_transaction(conn)

            cursor.execute(
                """
                SELECT Order_ID, Order_Number, Client_ID, Bond_Type, Total_Amount_TTC
                FROM Sales_Orders_Theoretical
                WHERE Order_ID = %s
                FOR UPDATE
                """,
                (int(order_id),),
            )
            order = cursor.fetchone()
            if not order:
                raise ValueError("Bon introuvable.")

            cursor.execute(
                """
                SELECT Invoice_ID,
                       COALESCE(Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                       COALESCE(Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                       COALESCE(Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                LIMIT 1
                FOR UPDATE
                """,
                (int(order_id),),
            )
            inv = cursor.fetchone()
            if not inv:
                raise ValueError("Facture associée introuvable.")
            invoice_id = int(inv["Invoice_ID"])

            cursor.execute(
                "SELECT Payment_ID, Amount FROM Client_Payments WHERE Payment_ID = %s AND Invoice_ID = %s FOR UPDATE",
                (int(payment_id), invoice_id),
            )
            target = cursor.fetchone()
            if not target:
                raise ValueError("Paiement introuvable.")

            old_amt = Decimal(str(target.get("Amount") or "0.00")).quantize(Decimal("0.01"))
            cursor.execute("DELETE FROM Client_Payments WHERE Payment_ID = %s", (int(payment_id),))

            cursor.execute(
                "SELECT COALESCE(SUM(Amount), 0.00) AS Sub_Total FROM Client_Payments WHERE Invoice_ID = %s",
                (invoice_id,),
            )
            sub_total = Decimal(str((cursor.fetchone() or {}).get("Sub_Total") or "0.00")).quantize(Decimal("0.01"))
            init_paid = (
                Decimal(str(inv.get("Amount_Paid_Cash") or "0.00"))
                + Decimal(str(inv.get("Amount_Paid_Card") or "0.00"))
                + Decimal(str(inv.get("Amount_Paid_Wallet") or "0.00"))
            ).quantize(Decimal("0.01"))
            total_ttc = Decimal(str(order.get("Total_Amount_TTC") or "0.00")).quantize(Decimal("0.01"))
            new_rem = max(Decimal("0.00"), (total_ttc - init_paid - sub_total).quantize(Decimal("0.01")))
            inv_status = "Paid" if new_rem <= Decimal("0.00") else "Partial"

            cursor.execute(
                "UPDATE Sales_Invoices SET Amount_Remaining_Credit = %s, Status = %s WHERE Invoice_ID = %s",
                (new_rem, inv_status, invoice_id),
            )

            bond_type = str(order.get("Bond_Type") or "BON_VERSEMENT").upper()
            if bond_type != "BON_LIVRAISON" and old_amt > Decimal("0.00"):
                cursor.execute(
                    "UPDATE Clients SET Current_Debt = COALESCE(Current_Debt, 0.00) + %s WHERE Client_ID = %s",
                    (old_amt, int(order["Client_ID"])),
                )

            self.log_bon_event(
                cursor,
                order_id=int(order_id),
                order_number=order.get("Order_Number"),
                event_type="PAYMENT_DELETED",
                old_value=f"{old_amt} DA",
                new_value=f"Reste: {new_rem} DA",
                summary=f"Paiement supprimé : -{old_amt} DA",
                user_id=user_id,
            )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "deleted_payment_id": int(payment_id),
                "remaining_amount": float(new_rem),
                "status": inv_status,
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error deleting payment #{payment_id} on bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()

    def record_bon_money_adjustment(
        self,
        order_id: int,
        user_id: int = 1,
        action: str = "REFUND_CAISSE",
        amount: Optional[Decimal] = None,
        payment_method: str = "Cash",
        reason: str = "",
        cash_session_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Explicitly settles or returns money from an active Bon without blocking stock edits:
        - action='REFUND_CAISSE': Records cash-out refund in Treasury_Movements + POS_Cash_Sessions
          and inserts an offsetting negative entry in Client_Payments.
        - action='CLIENT_AVOIR': Credits Client_Wallets (non-cash Avoir) and inserts an offsetting
          negative entry in Client_Payments.
        - action='NONE': Records that user deferred the surplus movement.
        """
        act = str(action or "NONE").strip().upper()
        if act == "NONE":
            return {"success": True, "order_id": int(order_id), "action": "NONE", "amount": 0.0}
        if act not in ("REFUND_CAISSE", "CLIENT_AVOIR"):
            raise ValueError(f"Action financière invalide : {action}")

        conn = self._get_connection()
        cursor = conn.cursor(dictionary=True)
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
                raise ValueError("Bon introuvable.")
            order_num = str(order.get("Order_Number") or f"#{order_id}")
            client_id = int(order.get("Client_ID") or 0)
            total_ttc = Decimal(str(order.get("Total_Amount_TTC") or "0.00")).quantize(Decimal("0.01"))

            cursor.execute(
                """
                SELECT Invoice_ID, Invoice_No, Cash_Session_ID,
                       COALESCE(Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                       COALESCE(Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                       COALESCE(Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet,
                       COALESCE(Amount_Remaining_Credit, 0.00) AS Amount_Remaining_Credit
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                ORDER BY Invoice_ID DESC
                LIMIT 1
                FOR UPDATE
                """,
                (int(order_id),),
            )
            inv = cursor.fetchone()
            if not inv:
                raise ValueError("Aucun règlement enregistré sur ce bon.")
            invoice_id = int(inv["Invoice_ID"])

            cursor.execute(
                "SELECT COALESCE(SUM(Amount), 0.00) AS SubTotal FROM Client_Payments WHERE Invoice_ID = %s",
                (invoice_id,),
            )
            sub_paid = Decimal(str((cursor.fetchone() or {}).get("SubTotal") or "0.00")).quantize(Decimal("0.01"))
            init_paid = (
                Decimal(str(inv.get("Amount_Paid_Cash") or "0.00"))
                + Decimal(str(inv.get("Amount_Paid_Card") or "0.00"))
                + Decimal(str(inv.get("Amount_Paid_Wallet") or "0.00"))
            ).quantize(Decimal("0.01"))
            total_paid = (init_paid + sub_paid).quantize(Decimal("0.01"))
            surplus_avail = max(Decimal("0.00"), (total_paid - total_ttc).quantize(Decimal("0.01")))

            if amount is None:
                adj_dec = surplus_avail if surplus_avail > Decimal("0.00") else total_paid
            else:
                adj_dec = Decimal(str(amount or "0.00")).quantize(Decimal("0.01"))

            if adj_dec <= Decimal("0.00"):
                raise ValueError("Le montant de l'opération doit être supérieur à 0 DA.")
            if adj_dec > total_paid + Decimal("0.01"):
                raise ValueError(
                    f"Montant demandé ({adj_dec} DA) supérieur au total encaissé ({total_paid} DA)."
                )
            adj_dec = min(adj_dec, total_paid).quantize(Decimal("0.01"))

            reason_clean = (reason or "").strip()
            cp_method = "Espèce" if act == "REFUND_CAISSE" else "Autre"
            ref_prefix = "REMB" if act == "REFUND_CAISSE" else "AVOIR"
            ref_code = f"{ref_prefix}-{order_id}-{int(datetime.now().timestamp())}"
            note_txt = (
                f"Remboursement Caisse ({reason_clean or order_num})"
                if act == "REFUND_CAISSE"
                else f"Transfert vers Avoir Client ({reason_clean or order_num})"
            )

            cursor.execute(
                """
                INSERT INTO Client_Payments (
                    Client_ID, Invoice_ID, Payment_Date, Amount,
                    Payment_Method, Reference, Notes, Created_By
                ) VALUES (%s, %s, CURDATE(), %s, %s, %s, %s, %s)
                """,
                (
                    client_id,
                    invoice_id,
                    -adj_dec,
                    cp_method,
                    ref_code,
                    note_txt,
                    int(user_id or 1),
                ),
            )

            new_total_paid = max(Decimal("0.00"), (total_paid - adj_dec).quantize(Decimal("0.01")))
            old_rem = Decimal(str(inv.get("Amount_Remaining_Credit") or "0.00")).quantize(Decimal("0.01"))
            new_rem = max(Decimal("0.00"), (total_ttc - new_total_paid).quantize(Decimal("0.01")))
            new_surplus = max(Decimal("0.00"), (new_total_paid - total_ttc).quantize(Decimal("0.01")))
            inv_status = "Paid" if new_rem <= Decimal("0.00") else ("Partial" if new_total_paid > Decimal("0.00") else "Validated")

            cursor.execute(
                "UPDATE Sales_Invoices SET Amount_Remaining_Credit = %s, Status = %s, Updated_At = NOW() WHERE Invoice_ID = %s",
                (new_rem, inv_status, invoice_id),
            )

            if str(order.get("Bond_Type") or "").upper() != "BON_LIVRAISON":
                debt_delta = (new_rem - old_rem).quantize(Decimal("0.01"))
                if debt_delta != Decimal("0.00") and client_id > 0:
                    cursor.execute(
                        "UPDATE Clients SET Current_Debt = GREATEST(0.00, COALESCE(Current_Debt, 0.00) + %s) WHERE Client_ID = %s",
                        (debt_delta, client_id),
                    )

            if act == "REFUND_CAISSE":
                norm_pm = self._normalize_bon_payment_method(payment_method, cursor)
                resolved_cs = self._resolve_cash_session_id(cursor, cash_session_id or inv.get("Cash_Session_ID"))
                if resolved_cs:
                    if norm_pm in ("Cash", "Espèce"):
                        cursor.execute(
                            "UPDATE POS_Cash_Sessions SET Expected_Cash = COALESCE(Expected_Cash, 0.00) - %s WHERE Cash_Session_ID = %s",
                            (adj_dec, int(resolved_cs)),
                        )
                    else:
                        cursor.execute(
                            "UPDATE POS_Cash_Sessions SET Expected_Card = COALESCE(Expected_Card, 0.00) - %s WHERE Cash_Session_ID = %s",
                            (adj_dec, int(resolved_cs)),
                        )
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
                        norm_pm,
                        adj_dec,
                        "Remboursement",
                        f"Remboursement sur Bon {order_num}" + (f" ({reason_clean})" if reason_clean else ""),
                        order_num[:120],
                        f"Ajustement manuel par User#{int(user_id or 1)}",
                        int(user_id or 1),
                    ),
                )
                self.log_bon_event(
                    cursor,
                    order_id=int(order_id),
                    order_number=order_num,
                    event_type="REFUND_CAISSE",
                    old_value=f"Encaissé: {total_paid} DA",
                    new_value=f"-{adj_dec} DA | Encaissé: {new_total_paid} DA",
                    summary=f"Remboursement Caisse : {adj_dec} DA ({norm_pm})",
                    user_id=user_id,
                )
            elif act == "CLIENT_AVOIR":
                if client_id <= 0:
                    raise ValueError("Impossible d'accorder un Avoir à un client inconnu.")
                wallet = self._get_or_create_wallet_locked(cursor, client_id)
                bal_before = wallet["Current_Balance"]
                bal_after = (bal_before + adj_dec).quantize(Decimal("0.01"))
                real_after = (wallet["Real_Deposit_Balance"] + adj_dec).quantize(Decimal("0.01"))
                cursor.execute(
                    "UPDATE Client_Wallets SET Current_Balance = %s, Real_Deposit_Balance = %s WHERE Wallet_ID = %s",
                    (bal_after, real_after, wallet["Wallet_ID"]),
                )
                cursor.execute(
                    """
                    INSERT INTO Client_Wallet_Transactions (
                        Wallet_ID, Client_ID, Transaction_Type, Amount,
                        Balance_Before, Balance_After, Source_Document_Type,
                        Source_Document_ID, Authorized_By_User_ID,
                        Affects_Physical_Caisse, Transaction_Notes
                    ) VALUES (%s, %s, 'ADMIN_ADJUSTMENT', %s, %s, %s, 'SALES_INVOICE', %s, %s, FALSE, %s)
                    """,
                    (
                        wallet["Wallet_ID"],
                        client_id,
                        adj_dec,
                        bal_before,
                        bal_after,
                        invoice_id,
                        int(user_id or 1),
                        f"Avoir suite modification Bon {order_num}",
                    ),
                )
                self.log_bon_event(
                    cursor,
                    order_id=int(order_id),
                    order_number=order_num,
                    event_type="TRANSFERRED_TO_AVOIR",
                    old_value=f"Solde client: {bal_before} DA",
                    new_value=f"+{adj_dec} DA Avoir | Solde client: {bal_after} DA",
                    summary=f"Surplus {adj_dec} DA transféré vers Avoir Client",
                    user_id=user_id,
                )

            conn.commit()
            return {
                "success": True,
                "order_id": int(order_id),
                "action": act,
                "amount": float(adj_dec),
                "total_paid": float(new_total_paid),
                "remaining_amount": float(new_rem),
                "surplus": float(new_surplus),
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error recording money adjustment on bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()
