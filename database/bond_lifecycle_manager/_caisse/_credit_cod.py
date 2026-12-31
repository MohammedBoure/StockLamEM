# database/bond_lifecycle_manager/_caisse/_credit_cod.py

import hashlib
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, Optional

from ...document_code_generator import (
    format_invoice_number,
)
from .._common import (
    SecurityViolationException,
    SplitPaymentMismatchException,
    _verify_password_secret,
    logger,
)

class CaisseCreditCodMixin:
    """Bon Credit supervisor authorization and Bon de Livraison COD settlements."""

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
            if str(res.get("Status") or "").upper() != "CONFIRMED_PENDING_PAYMENT":
                raise ValueError(
                    f"Order cannot be authorized for credit in current status: {res.get('Status')}"
                )

            converted_from = None
            if target_bond_type:
                converted_from = self._convert_order_bond_type_locked(
                    cursor, res, target_bond_type, cashier_user_id
                )

            total_ttc = Decimal(str(res["Total_Amount_TTC"])).quantize(Decimal("0.01"))
            dp_cash = Decimal(str(downpayment_cash or "0.00")).quantize(Decimal("0.01"))
            dp_wallet = Decimal(str(downpayment_wallet or "0.00")).quantize(Decimal("0.01"))
            if dp_cash < Decimal("0.00") or dp_wallet < Decimal("0.00"):
                raise ValueError("Downpayment amounts cannot be negative.")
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
                    ) VALUES (%s, %s, %s, CURDATE(), 'Validated', %s, %s, %s, %s, %s, %s, 'BON_CREDIT', %s, %s, %s)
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
                        "Cash" if dp_cash > Decimal("0.00") else norm_method,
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

            # 5. Update physical Caisse session if a downpayment was paid (route Cash vs Card/Electronic)
            if cash_session_id and dp_cash > Decimal("0.00"):
                if norm_method in ("Cash", "Espèce"):
                    cursor.execute(
                        """
                        UPDATE POS_Cash_Sessions
                        SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                        WHERE Cash_Session_ID = %s
                        """,
                        (dp_cash, int(cash_session_id)),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE POS_Cash_Sessions
                        SET Expected_Card = COALESCE(Expected_Card, 0.00) + %s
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
                SET Status = 'APPROVED_CREDIT_PENDING_DISPATCH',
                    Bond_Type = 'BON_CREDIT',
                    Updated_At = NOW()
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
            if str(order.get("Status") or "").upper() != "CONFIRMED_PENDING_PAYMENT":
                raise ValueError(
                    f"Order cannot be validated for delivery in current status: {order.get('Status')}"
                )

            converted_from = None
            if target_bond_type:
                converted_from = self._convert_order_bond_type_locked(
                    cursor, order, target_bond_type, cashier_user_id
                )

            cash_session_id = self._resolve_cash_session_id(cursor, cash_session_id)
            total_ttc = Decimal(str(order["Total_Amount_TTC"])).quantize(Decimal("0.01"))
            raw_in_cash = Decimal(str(advance_cash or "0.00")).quantize(Decimal("0.01"))
            raw_in_wallet = Decimal(str(advance_wallet or "0.00")).quantize(Decimal("0.01"))
            if raw_in_cash < Decimal("0.00") or raw_in_wallet < Decimal("0.00"):
                raise ValueError("Advance amounts cannot be negative.")
            adv_cash_raw = raw_in_cash
            adv_wallet_raw = raw_in_wallet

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
                if norm_method in ("Cash", "Espèce"):
                    cursor.execute(
                        """
                        UPDATE POS_Cash_Sessions
                        SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                        WHERE Cash_Session_ID = %s
                        """,
                        (adv_cash, int(cash_session_id)),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE POS_Cash_Sessions
                        SET Expected_Card = COALESCE(Expected_Card, 0.00) + %s
                        WHERE Cash_Session_ID = %s
                        """,
                        (adv_cash, int(cash_session_id)),
                    )

            next_order_status = (
                "PAID_PENDING_DISPATCH" if _fully_paid_at_caisse else "APPROVED_LIVRAISON_PENDING_DISPATCH"
            )
            next_bond_type = "BON_C" if _fully_paid_at_caisse else "BON_LIVRAISON"
            cursor.execute(
                """
                UPDATE Sales_Orders_Theoretical
                SET Status = %s,
                    Bond_Type = %s,
                    Delivery_Mode = 'WITH_DELIVERY',
                    Updated_At = NOW()
                WHERE Order_ID = %s
                """,
                (next_order_status, next_bond_type, int(order_id)),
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
                if norm_method in ("Cash", "Espèce"):
                    cursor.execute(
                        """
                        UPDATE POS_Cash_Sessions
                        SET Expected_Cash = COALESCE(Expected_Cash, 0.00) + %s
                        WHERE Cash_Session_ID = %s
                        """,
                        (applied, int(cash_session_id)),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE POS_Cash_Sessions
                        SET Expected_Card = COALESCE(Expected_Card, 0.00) + %s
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
