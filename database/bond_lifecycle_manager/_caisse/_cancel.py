# database/bond_lifecycle_manager/_caisse/_cancel.py

import sys
from decimal import Decimal
from typing import Any, Dict, Optional

from .._common import (
    logger,
)

class CaisseCancelMixin:
    """Caisse order cancellation and financial reversal helpers."""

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
            if current_status == "DISPATCHED_PENDING_COD":
                raise ValueError(
                    f"Le bon '{order.get('Order_Number')}' est déjà sorti physiquement (DISPATCHED_PENDING_COD). "
                    "Utilisez l'annulation Sortie & Retour Stock (cancel_completed_dispatch_bon_and_return_stock)."
                )
            if current_status != "CONFIRMED_PENDING_PAYMENT":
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
                tr_code, _, _ = sys.modules[__package__].next_sequential_code(cursor, "Treasury_Movements", "Movement_Code", "TR-OUT")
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
