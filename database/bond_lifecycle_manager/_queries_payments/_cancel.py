# database/bond_lifecycle_manager/_queries_payments/_cancel.py

from decimal import Decimal
from typing import Any, Dict, Optional

from ...document_code_generator import (
    next_sequential_code,
)
from .._common import (
    logger,
)

class BondCancelUnifiedMixin:
    """Unified bon cancellation/deletion and return stock logging."""

    @staticmethod
    def _insert_return_stock_log_locked(
        cursor,
        product_id: int,
        batch_id: Optional[int],
        movement_type: str,
        qty_change: int,
        notes: str,
        user_id: int,
    ) -> None:
        """Records a stock return or defective return movement into Stock_Movement_Log."""
        try:
            cursor.execute(
                "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                (int(product_id),),
            )
            stk_after = int((cursor.fetchone() or {}).get("Total_Stock") or 0)
            cursor.execute(
                """
                INSERT INTO Stock_Movement_Log (
                    Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                    Notes, User_ID, Transaction_Date, Stock_After
                ) VALUES (%s, %s, %s, %s, 'Pièce', %s, %s, NOW(), %s)
                """,
                (int(product_id), batch_id, movement_type, int(qty_change), notes, int(user_id or 1), stk_after),
            )
        except Exception as log_err:
            logger.debug(f"Stock_Movement_Log return log skipped: {log_err}")

    def cancel_or_delete_bon_unified(
        self,
        order_id: int,
        user_id: int = 1,
        money_action: str = "NONE",
        refund_method: str = "Cash",
        reason: str = "",
        return_condition: str = "GOOD",
    ) -> Dict[str, Any]:
        """
        Soft-deletes (Status = 'CANCELLED') any Bon regardless of state (no Admin PIN needed):
        - Restores dispatched serials & units to physical stock ('IN_STOCK' when return_condition='GOOD'),
          or marks serials 'SCRAPPED' & logs 'Waste' without incrementing sellable stock when 'DEFECTIVE'.
        - Releases all remaining un-dispatched theoretical reservations.
        - Reverses client debt related to unpaid invoice balances.
        - Handles already-paid funds strictly per user choice:
          'REFUND_CAISSE' (Treasury OUT + cash session decrement),
          'CLIENT_AVOIR' (credit Client_Wallets without cash-out), or
          'NONE' (cancel without touching Caisse / Avoir now).
        - Logs full audit trail in Bon_History_Log and Stock_Movement_Log.
        """
        act = str(money_action or "NONE").strip().upper()
        if act not in ("NONE", "REFUND_CAISSE", "CLIENT_AVOIR"):
            act = "NONE"
        ret_cond = "DEFECTIVE" if str(return_condition or "GOOD").strip().upper() == "DEFECTIVE" else "GOOD"
        reason_clean = str(reason or "").strip() or "Suppression du bon"
        actor_uid = int(user_id or 1)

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
                raise ValueError(f"Bon #{order_id} introuvable.")
            if str(order.get("Status") or "").upper() == "CANCELLED":
                raise ValueError("Ce bon est déjà annulé/supprimé.")

            order_num = str(order.get("Order_Number") or f"#{order_id}")
            client_id = int(order.get("Client_ID") or 0)
            old_status = str(order.get("Status") or "")

            # 1. Inspect active invoices
            cursor.execute(
                """
                SELECT Invoice_ID, Invoice_No, Cash_Session_ID,
                       COALESCE(Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                       COALESCE(Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                       COALESCE(Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet,
                       COALESCE(Amount_Remaining_Credit, 0.00) AS Amount_Remaining_Credit
                FROM Sales_Invoices
                WHERE Order_ID = %s AND Status != 'Cancelled'
                FOR UPDATE
                """,
                (int(order_id),),
            )
            invoices = cursor.fetchall() or []
            inv_ids = [int(r["Invoice_ID"]) for r in invoices]

            # 2. Return dispatched serials + physical stock
            returned_serial_counts: Dict[int, int] = {}
            returned_units = 0
            if inv_ids:
                placeholders = ", ".join(["%s"] * len(inv_ids))
                cursor.execute(
                    f"""
                    SELECT Serial_ID, Serial_Number, Product_ID, Batch_ID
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
                    if ret_cond == "DEFECTIVE":
                        cursor.execute(
                            "UPDATE Product_Serials SET Status = 'SCRAPPED', Original_Sales_Invoice_ID = NULL WHERE Serial_ID = %s",
                            (s_row["Serial_ID"],),
                        )
                        self._insert_return_stock_log_locked(
                            cursor, pid, bid, "Waste", 0,
                            f"Suppression Bon {order_num} - Retour défectueux S/N: {s_row.get('Serial_Number') or ''} ({reason_clean})",
                            actor_uid,
                        )
                    else:
                        cursor.execute(
                            "UPDATE Product_Serials SET Status = 'IN_STOCK', Original_Sales_Invoice_ID = NULL WHERE Serial_ID = %s",
                            (s_row["Serial_ID"],),
                        )
                        cursor.execute(
                            "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + 1 WHERE Batch_ID = %s",
                            (bid,),
                        )
                        self._insert_return_stock_log_locked(
                            cursor, pid, bid, "Sale_Return", 1,
                            f"Suppression Bon {order_num} - Retour S/N: {s_row.get('Serial_Number') or ''}",
                            actor_uid,
                        )
                    returned_serial_counts[pid] = returned_serial_counts.get(pid, 0) + 1
                    returned_units += 1

            cursor.execute(
                """
                SELECT Line_ID, Product_ID, Quantity_Ordered,
                       COALESCE(Quantity_Dispatched, 0) AS Quantity_Dispatched,
                       COALESCE(Fulfillment_Source, 'TAHER') AS Fulfillment_Source
                FROM Sales_Order_Lines_Theoretical
                WHERE Order_ID = %s
                """,
                (int(order_id),),
            )
            had_jijel_pull = False
            for line in (cursor.fetchall() or []):
                line_src = str(line.get("Fulfillment_Source") or "TAHER").strip().upper()
                if line_src != "TAHER":
                    # External-source items (محل جيجل كنيوة / مخزن بوشرقة) never touched Taher stock or reservations!
                    if line_src == "JIJEL_CASINO":
                        had_jijel_pull = True
                    continue
                pid = int(line["Product_ID"])
                q_ord = int(line.get("Quantity_Ordered") or 0)
                q_disp = int(line.get("Quantity_Dispatched") or 0)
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
                    bid = int(b_row["Batch_ID"]) if b_row else None
                    if ret_cond == "DEFECTIVE":
                        self._insert_return_stock_log_locked(
                            cursor, pid, bid, "Waste", 0,
                            f"Suppression Bon {order_num} - Retour défectueux ({unrestored_disp} u.) ({reason_clean})",
                            actor_uid,
                        )
                    else:
                        if bid:
                            cursor.execute(
                                "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + %s WHERE Batch_ID = %s",
                                (unrestored_disp, bid),
                            )
                        self._insert_return_stock_log_locked(
                            cursor, pid, bid, "Sale_Return", unrestored_disp,
                            f"Suppression Bon {order_num} - Retour stock",
                            actor_uid,
                        )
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

            # Mark any auto-logged Magasin Jijel pull for this cancelled order as [ANNULÉ] so JijelBalance stays accurate
            if had_jijel_pull:
                try:
                    cursor.execute(
                        """
                        UPDATE Reception_Log r
                        JOIN Suppliers s ON r.Supplier_ID = s.Supplier_ID
                        SET r.Variance_Notes = CONCAT('[ANNULÉ] ', COALESCE(r.Variance_Notes, '')),
                            r.Status = 'Variance Detected'
                        WHERE (LOWER(TRIM(s.Supplier_Name)) = 'magasin jijel' OR s.Supplier_Name LIKE '%جيجل%')
                          AND r.Supplier_Invoice_Ref = %s
                          AND COALESCE(r.Variance_Notes, '') NOT LIKE '%[ANNULÉ]%'
                        """,
                        (order_num,),
                    )
                except Exception as j_err:
                    logger.warning(f"Could not mark Jijel Reception_Log pull cancelled for {order_num}: {j_err}")

            # 3. Compute paid & debt totals and cancel invoices
            total_paid_cash_card = Decimal("0.00")
            total_paid_wallet = Decimal("0.00")
            total_rem_debt = Decimal("0.00")
            last_cs_id = None
            for inv in invoices:
                inv_id = int(inv["Invoice_ID"])
                if inv.get("Cash_Session_ID"):
                    last_cs_id = int(inv["Cash_Session_ID"])
                paid_cash = Decimal(str(inv.get("Amount_Paid_Cash") or "0.00")).quantize(Decimal("0.01"))
                paid_card = Decimal(str(inv.get("Amount_Paid_Card") or "0.00")).quantize(Decimal("0.01"))
                paid_wallet = Decimal(str(inv.get("Amount_Paid_Wallet") or "0.00")).quantize(Decimal("0.01"))
                total_rem_debt += Decimal(str(inv.get("Amount_Remaining_Credit") or "0.00")).quantize(Decimal("0.01"))

                cursor.execute(
                    "SELECT COALESCE(SUM(Amount), 0.00) AS SubTotal FROM Client_Payments WHERE Invoice_ID = %s",
                    (inv_id,),
                )
                sub_paid = Decimal(str((cursor.fetchone() or {}).get("SubTotal") or "0.00")).quantize(Decimal("0.01"))
                total_paid_cash_card += paid_cash + paid_card + sub_paid
                total_paid_wallet += paid_wallet
                cursor.execute("UPDATE Sales_Invoices SET Status = 'Cancelled' WHERE Invoice_ID = %s", (inv_id,))

            if total_rem_debt > Decimal("0.00") and client_id > 0 and str(order.get("Bond_Type") or "").upper() != "BON_LIVRAISON":
                cursor.execute(
                    "UPDATE Clients SET Current_Debt = GREATEST(0.00, COALESCE(Current_Debt, 0.00) - %s) WHERE Client_ID = %s",
                    (total_rem_debt, client_id),
                )

            total_paid_all = max(Decimal("0.00"), (total_paid_cash_card + total_paid_wallet).quantize(Decimal("0.01")))
            handled_amount = Decimal("0.00")
            if total_paid_all > Decimal("0.00"):
                if act == "REFUND_CAISSE":
                    handled_amount = total_paid_all
                    norm_pm = self._normalize_bon_payment_method(refund_method, cursor)
                    _pm_low = str(norm_pm or "").strip().lower()
                    _is_cash_refund = any(k in _pm_low for k in ("cash", "esp", "كاش", "نقد", "صندوق")) or not _pm_low
                    if _is_cash_refund:
                        resolved_cs = self._resolve_cash_session_id(cursor, last_cs_id)
                        if resolved_cs:
                            cursor.execute(
                                "UPDATE POS_Cash_Sessions SET Expected_Cash = COALESCE(Expected_Cash, 0.00) - %s WHERE Cash_Session_ID = %s",
                                (handled_amount, int(resolved_cs)),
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
                            handled_amount,
                            "Remboursement",
                            f"Annulation & Remboursement {order_num} ({reason_clean})"[:255],
                            order_num[:120],
                            f"Suppression unifiée par User#{actor_uid}",
                            actor_uid,
                        ),
                    )
                elif act == "CLIENT_AVOIR" and client_id > 0:
                    handled_amount = total_paid_all
                    wallet = self._get_or_create_wallet_locked(cursor, client_id)
                    bal_before = wallet["Current_Balance"]
                    bal_after = (bal_before + handled_amount).quantize(Decimal("0.01"))
                    real_after = (wallet["Real_Deposit_Balance"] + handled_amount).quantize(Decimal("0.01"))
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
                        ) VALUES (%s, %s, 'ADMIN_ADJUSTMENT', %s, %s, %s, 'MANUAL_OVERRIDE', %s, %s, FALSE, %s)
                        """,
                        (
                            wallet["Wallet_ID"],
                            client_id,
                            handled_amount,
                            bal_before,
                            bal_after,
                            int(order_id),
                            actor_uid,
                            f"Avoir suite suppression Bon {order_num}",
                        ),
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
                event_type="CANCELLED",
                old_value=f"{old_status} | Encaissé: {total_paid_all} DA",
                new_value=f"CANCELLED | Choix argent: {act} ({handled_amount} DA)",
                summary=f"Suppression du bon : retour stock {returned_units} u. • Argent: {act} ({handled_amount} DA) • {reason_clean}",
                user_id=actor_uid,
            )

            conn.commit()
            try:
                from database.money_audit_manager import log_money_event
                log_money_event(
                    "CANCELLATION",
                    f"إلغاء / حذف بون ({act})",
                    severity="ALERT" if float(handled_amount or 0) > 0 else "WARN",
                    ref_doc=order_num,
                    client_or_entity=f"Client #{client_id}",
                    amount_before=float(total_paid_all or 0),
                    amount_after=float(handled_amount or 0),
                    details=f"استرجاع: {returned_units} قطعة | السبب: {reason_clean}",
                    user_id=actor_uid,
                    db=self.db,
                )
            except Exception:
                pass
            return {
                "success": True,
                "order_id": int(order_id),
                "order_number": order_num,
                "status": "CANCELLED",
                "returned_units": returned_units,
                "money_action": act,
                "handled_amount": float(handled_amount),
            }
        except Exception as err:
            conn.rollback()
            logger.error(f"Error unified-deleting bon #{order_id}: {err}")
            raise
        finally:
            cursor.close()
            if hasattr(self.db, "get_raw_connection"):
                conn.close()
