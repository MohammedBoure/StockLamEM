# database/client_manager/_activity.py

import logging


class ClientActivityMixin:
    """Vue 360° des Bons, articles expédiés, portefeuille et historique des paiements d'un client."""

    @staticmethod
    def _empty_client_activity_response() -> dict:
        return {
            "client": {},
            "wallet": {
                "current_balance": 0.0,
                "real_deposit_balance": 0.0,
                "virtual_credit_balance": 0.0,
            },
            "bons": [],
            "payments": [],
            "summary": {
                "total_bons": 0,
                "active_bons_count": 0,
                "past_bons_count": 0,
                "cancelled_bons_count": 0,
                "unpaid_bons_count": 0,
                "total_billed": 0.0,
                "total_paid": 0.0,
                "total_remaining": 0.0,
                "total_products_lines": 0,
                "total_units": 0.0,
                "payments_count": 0,
                "wallet_balance": 0.0,
            },
        }

    def get_client_bons_and_payments(self, client_id: int) -> dict:
        """
        Fetches a complete 360-degree view of a client's Bons (active/current, past/completed,
        and cancelled), the products inside every Bon (including dispatched qty & serials),
        and the client's complete payment history with statuses.
        """
        empty_res = self._empty_client_activity_response()
        if not client_id:
            return empty_res

        cid = int(client_id)
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                # 1. Client basic info
                cursor.execute("SELECT * FROM Clients WHERE Client_ID = %s", (cid,))
                client = cursor.fetchone() or {}
                if client:
                    client = self._ensure_code_on_row(dict(client))

                # 2. Client wallet (optional table)
                wallet = {
                    "current_balance": 0.0,
                    "real_deposit_balance": 0.0,
                    "virtual_credit_balance": 0.0,
                }
                try:
                    cursor.execute(
                        """
                        SELECT Current_Balance,
                               COALESCE(Real_Deposit_Balance, 0.00) AS Real_Deposit_Balance,
                               COALESCE(Virtual_Credit_Balance, 0.00) AS Virtual_Credit_Balance
                        FROM Client_Wallets
                        WHERE Client_ID = %s
                        """,
                        (cid,),
                    )
                    w_row = cursor.fetchone()
                    if w_row:
                        wallet = {
                            "current_balance": float(w_row.get("Current_Balance") or 0.0),
                            "real_deposit_balance": float(w_row.get("Real_Deposit_Balance") or 0.0),
                            "virtual_credit_balance": float(w_row.get("Virtual_Credit_Balance") or 0.0),
                        }
                except Exception:
                    pass

                bons: list = []
                bons_by_invoice: dict = {}
                bons_by_order: dict = {}
                order_ids: list = []
                standalone_inv_ids: list = []

                # 3. Bons from Sales_Orders_Theoretical (all statuses: current, completed, cancelled)
                try:
                    cursor.execute(
                        """
                        SELECT
                            o.Order_ID, o.Order_Number, o.Client_ID,
                            o.Bond_Type, o.Total_Amount_HT, o.Total_Amount_TTC,
                            o.Status AS Order_Status, o.Payment_Method_Requested,
                            o.Order_Date, o.Delivery_Address, o.Delivery_Phone,
                            o.Delivery_Notes, o.Cancellation_Reason,
                            i.Invoice_ID, i.Invoice_No, i.Invoice_Date,
                            i.Status AS Invoice_Status, i.Payment_Method,
                            COALESCE(i.Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                            COALESCE(i.Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                            COALESCE(i.Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet
                        FROM Sales_Orders_Theoretical o
                        LEFT JOIN Sales_Invoices i
                            ON i.Invoice_ID = (
                                SELECT i2.Invoice_ID
                                FROM Sales_Invoices i2
                                WHERE i2.Order_ID = o.Order_ID
                                ORDER BY (i2.Status = 'Cancelled') ASC, i2.Invoice_ID DESC
                                LIMIT 1
                            )
                        WHERE o.Client_ID = %s
                        ORDER BY o.Order_Date DESC, o.Order_ID DESC
                        LIMIT 400
                        """,
                        (cid,),
                    )
                    order_rows = cursor.fetchall() or []
                except Exception as ord_err:
                    logging.debug(f"Sales_Orders_Theoretical query skipped: {ord_err}")
                    order_rows = []

                # 4. Standalone / legacy Sales_Invoices without an Order_ID
                try:
                    cursor.execute(
                        """
                        SELECT
                            i.Invoice_ID, i.Invoice_No, i.Invoice_Date, i.Sale_Type,
                            i.Status AS Invoice_Status, i.Bond_Settlement_Type,
                            i.Payment_Method, i.Total_Amount_TTC,
                            COALESCE(i.Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                            COALESCE(i.Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                            COALESCE(i.Amount_Paid_Wallet, 0.00) AS Amount_Paid_Wallet
                        FROM Sales_Invoices i
                        WHERE i.Client_ID = %s
                          AND i.Order_ID IS NULL
                          AND COALESCE(i.Invoice_No, '') NOT LIKE 'DEV-%%'
                          AND COALESCE(i.Invoice_No, '') NOT LIKE 'BC-%%'
                        ORDER BY i.Invoice_Date DESC, i.Invoice_ID DESC
                        LIMIT 400
                        """,
                        (cid,),
                    )
                    standalone_rows = cursor.fetchall() or []
                except Exception as inv_err:
                    logging.debug(f"Standalone Sales_Invoices query skipped: {inv_err}")
                    standalone_rows = []

                # 5. Fetch all Client_Payments for this client in one query
                cp_rows = []
                try:
                    cursor.execute(
                        """
                        SELECT
                            cp.Payment_ID, cp.Invoice_ID, cp.Payment_Date,
                            cp.Amount, cp.Payment_Method, cp.Reference, cp.Notes,
                            i.Invoice_No, i.Status AS Invoice_Status, i.Order_ID,
                            o.Order_Number, o.Bond_Type
                        FROM Client_Payments cp
                        LEFT JOIN Sales_Invoices i ON cp.Invoice_ID = i.Invoice_ID
                        LEFT JOIN Sales_Orders_Theoretical o ON i.Order_ID = o.Order_ID
                        WHERE cp.Client_ID = %s
                        ORDER BY cp.Payment_Date DESC, cp.Payment_ID DESC
                        """,
                        (cid,),
                    )
                    cp_rows = cursor.fetchall() or []
                except Exception as cp_err:
                    logging.debug(f"Client_Payments query skipped: {cp_err}")

                cp_by_invoice: dict = {}
                for cp in cp_rows:
                    inv_id = cp.get("Invoice_ID")
                    if inv_id:
                        cp_by_invoice.setdefault(int(inv_id), []).append(cp)

                # 6. Fetch POS_Sale_Payments for this client's invoices in one query
                pos_rows = []
                try:
                    cursor.execute(
                        """
                        SELECT
                            p.Payment_ID, p.Invoice_ID, p.Payment_Method, p.Amount, p.Reference,
                            i.Invoice_No, i.Invoice_Date, i.Status AS Invoice_Status,
                            i.Order_ID,
                            COALESCE(i.Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                            COALESCE(i.Amount_Paid_Card, 0.00) AS Amount_Paid_Card
                        FROM POS_Sale_Payments p
                        JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
                        WHERE i.Client_ID = %s
                          AND COALESCE(p.Payment_Method, '') != 'Credit'
                        ORDER BY i.Invoice_Date DESC, p.Payment_ID DESC
                        """,
                        (cid,),
                    )
                    pos_rows = cursor.fetchall() or []
                except Exception as pos_err:
                    logging.debug(f"POS_Sale_Payments query skipped: {pos_err}")

                pos_by_invoice: dict = {}
                for pr in pos_rows:
                    inv_id = pr.get("Invoice_ID")
                    if inv_id:
                        pos_by_invoice.setdefault(int(inv_id), []).append(pr)

                # Build normalized Bon dicts for theoretical orders
                for row in order_rows:
                    oid = int(row["Order_ID"])
                    order_ids.append(oid)
                    inv_id = int(row["Invoice_ID"]) if row.get("Invoice_ID") else None
                    ord_status = str(row.get("Order_Status") or "CONFIRMED_PENDING_PAYMENT").upper()
                    inv_status = str(row.get("Invoice_Status") or "")
                    is_cancelled = (ord_status == "CANCELLED") or (inv_status.lower() == "cancelled")

                    total_ttc = round(float(row.get("Total_Amount_TTC") or 0.0), 2)
                    paid_cash = float(row.get("Amount_Paid_Cash") or 0.0)
                    paid_card = float(row.get("Amount_Paid_Card") or 0.0)
                    paid_wallet = float(row.get("Amount_Paid_Wallet") or 0.0)
                    initial_cash_card = round(paid_cash + paid_card, 2)

                    sub_entries = cp_by_invoice.get(inv_id, []) if inv_id else []
                    sub_paid = round(sum(float(x.get("Amount") or 0.0) for x in sub_entries), 2)

                    # Only count POS_Sale_Payments if invoice didn't already record Amount_Paid_Cash/Card
                    pos_paid = 0.0
                    if inv_id and initial_cash_card <= 0.009:
                        pos_paid = round(
                            sum(float(x.get("Amount") or 0.0) for x in pos_by_invoice.get(inv_id, [])), 2
                        )

                    total_paid = round(initial_cash_card + paid_wallet + sub_paid + pos_paid, 2)
                    remaining = 0.0 if is_cancelled else max(0.0, round(total_ttc - total_paid, 2))

                    if is_cancelled:
                        pay_state = "CANCELLED"
                    elif total_ttc > 0.0 and remaining <= 0.01:
                        pay_state = "PAID"
                    elif total_paid > 0.01:
                        pay_state = "PARTIAL"
                    else:
                        pay_state = "UNPAID"

                    is_current = (not is_cancelled) and (ord_status != "COMPLETED" or remaining > 0.01)
                    bon_key = f"ORD-{oid}"
                    bon_number = str(row.get("Order_Number") or row.get("Invoice_No") or bon_key)
                    bon_date = str(row.get("Order_Date") or row.get("Invoice_Date") or "")[:10]

                    bon_dict = {
                        "bon_key": bon_key,
                        "order_id": oid,
                        "invoice_id": inv_id,
                        "bon_number": bon_number,
                        "invoice_no": str(row.get("Invoice_No") or ""),
                        "bon_date": bon_date,
                        "bond_type": str(row.get("Bond_Type") or "BON_C").upper(),
                        "workflow_status": "CANCELLED" if is_cancelled else ord_status,
                        "is_current": is_current,
                        "is_cancelled": is_cancelled,
                        "total_ttc": total_ttc,
                        "total_paid": total_paid,
                        "remaining_amount": remaining,
                        "payment_state": pay_state,
                        "payment_method": str(
                            row.get("Payment_Method") or row.get("Payment_Method_Requested") or ""
                        ),
                        "delivery_address": str(row.get("Delivery_Address") or ""),
                        "delivery_phone": str(row.get("Delivery_Phone") or ""),
                        "cancellation_reason": str(row.get("Cancellation_Reason") or ""),
                        "amount_paid_cash": round(paid_cash, 2),
                        "amount_paid_card": round(paid_card, 2),
                        "amount_paid_wallet": round(paid_wallet, 2),
                        "products": [],
                        "payments": [],
                    }
                    bons.append(bon_dict)
                    bons_by_order[oid] = bon_dict
                    if inv_id:
                        bons_by_invoice[inv_id] = bon_dict

                # Build normalized Bon dicts for standalone invoices (no Order_ID)
                bond_type_map = {
                    "BON_C_CASH": "BON_C",
                    "BON_CREDIT": "BON_CREDIT",
                    "BON_LIVRAISON": "BON_LIVRAISON",
                    "BON_VERSEMENT": "BON_VERSEMENT",
                }
                for row in standalone_rows:
                    inv_id = int(row["Invoice_ID"])
                    standalone_inv_ids.append(inv_id)
                    inv_status = str(row.get("Invoice_Status") or "Validated")
                    is_cancelled = inv_status.lower() == "cancelled"
                    total_ttc = round(float(row.get("Total_Amount_TTC") or 0.0), 2)
                    paid_cash = float(row.get("Amount_Paid_Cash") or 0.0)
                    paid_card = float(row.get("Amount_Paid_Card") or 0.0)
                    paid_wallet = float(row.get("Amount_Paid_Wallet") or 0.0)
                    initial_cash_card = round(paid_cash + paid_card, 2)

                    sub_paid = round(
                        sum(float(x.get("Amount") or 0.0) for x in cp_by_invoice.get(inv_id, [])), 2
                    )
                    pos_entries = pos_by_invoice.get(inv_id, []) if initial_cash_card <= 0.009 else []
                    pos_paid = round(sum(float(x.get("Amount") or 0.0) for x in pos_entries), 2)

                    total_paid = round(initial_cash_card + paid_wallet + sub_paid + pos_paid, 2)
                    remaining = 0.0 if is_cancelled else max(0.0, round(total_ttc - total_paid, 2))

                    if is_cancelled:
                        pay_state, wf_status = "CANCELLED", "CANCELLED"
                    elif total_ttc > 0.0 and remaining <= 0.01:
                        pay_state, wf_status = "PAID", "COMPLETED"
                    elif total_paid > 0.01:
                        pay_state, wf_status = "PARTIAL", "PARTIAL_PAYMENT"
                    else:
                        pay_state, wf_status = "UNPAID", "CONFIRMED_PENDING_PAYMENT"

                    is_current = (not is_cancelled) and (remaining > 0.01 or inv_status == "Draft")
                    bon_key = f"INV-{inv_id}"
                    inv_no = str(row.get("Invoice_No") or f"FAC-{inv_id}")
                    bond_st = str(row.get("Bond_Settlement_Type") or "").upper()
                    btype = bond_type_map.get(
                        bond_st,
                        "INVOICE_WHOLESALE" if str(row.get("Sale_Type") or "") == "Wholesale" else "INVOICE_POS",
                    )

                    bon_dict = {
                        "bon_key": bon_key,
                        "order_id": None,
                        "invoice_id": inv_id,
                        "bon_number": inv_no,
                        "invoice_no": inv_no,
                        "bon_date": str(row.get("Invoice_Date") or "")[:10],
                        "bond_type": btype,
                        "workflow_status": wf_status,
                        "is_current": is_current,
                        "is_cancelled": is_cancelled,
                        "total_ttc": total_ttc,
                        "total_paid": total_paid,
                        "remaining_amount": remaining,
                        "payment_state": pay_state,
                        "payment_method": str(row.get("Payment_Method") or ""),
                        "delivery_address": "",
                        "delivery_phone": "",
                        "cancellation_reason": "",
                        "amount_paid_cash": round(paid_cash, 2),
                        "amount_paid_card": round(paid_card, 2),
                        "amount_paid_wallet": round(paid_wallet, 2),
                        "products": [],
                        "payments": [],
                    }
                    bons.append(bon_dict)
                    bons_by_invoice[inv_id] = bon_dict

                # 7. Batch-fetch products for all theoretical orders
                if order_ids:
                    placeholders = ", ".join(["%s"] * len(order_ids))
                    serials_map: dict = {}
                    try:
                        cursor.execute(
                            f"""
                            SELECT deb.Order_ID, ps.Product_ID,
                                   GROUP_CONCAT(ps.Serial_Number SEPARATOR ', ') AS Dispatched_Serials
                            FROM Delivery_Exit_Bonds deb
                            JOIN Delivery_Exit_Serials des ON deb.Exit_Bond_ID = des.Exit_Bond_ID
                            JOIN Product_Serials ps ON des.Serial_ID = ps.Serial_ID
                            WHERE deb.Order_ID IN ({placeholders})
                            GROUP BY deb.Order_ID, ps.Product_ID
                            """,
                            tuple(order_ids),
                        )
                        for sr in cursor.fetchall() or []:
                            serials_map[(int(sr["Order_ID"]), int(sr["Product_ID"]))] = str(
                                sr.get("Dispatched_Serials") or ""
                            )
                    except Exception:
                        pass

                    try:
                        cursor.execute(
                            f"""
                            SELECT
                                l.Line_ID, l.Order_ID, l.Product_ID,
                                COALESCE(p.Product_Name, CONCAT('Produit #', l.Product_ID)) AS Product_Name,
                                COALESCE(p.Brand_Mark, '') AS Brand_Mark,
                                COALESCE(l.Requested_Color, p.Color_Finish, '') AS Color_Finish,
                                COALESCE(p.Barcode, '') AS Barcode,
                                COALESCE(p.Manuf_Cat_No, '') AS Primary_Ref,
                                l.Quantity_Ordered, l.Quantity_Dispatched,
                                l.Unit_Price_TTC, l.Line_Total_TTC
                            FROM Sales_Order_Lines_Theoretical l
                            LEFT JOIN Products_Master p ON l.Product_ID = p.Product_ID
                            WHERE l.Order_ID IN ({placeholders})
                            ORDER BY l.Order_ID ASC, l.Line_ID ASC
                            """,
                            tuple(order_ids),
                        )
                        for ln in cursor.fetchall() or []:
                            oid = int(ln["Order_ID"])
                            pid = int(ln.get("Product_ID") or 0)
                            bon = bons_by_order.get(oid)
                            if bon is not None:
                                bon["products"].append(
                                    {
                                        "product_id": pid,
                                        "product_name": str(ln.get("Product_Name") or ""),
                                        "brand_mark": str(ln.get("Brand_Mark") or ""),
                                        "color_finish": str(ln.get("Color_Finish") or ""),
                                        "barcode": str(ln.get("Barcode") or ""),
                                        "primary_ref": str(ln.get("Primary_Ref") or ""),
                                        "qty_ordered": float(ln.get("Quantity_Ordered") or 0.0),
                                        "qty_dispatched": float(ln.get("Quantity_Dispatched") or 0.0),
                                        "unit_price_ttc": round(float(ln.get("Unit_Price_TTC") or 0.0), 2),
                                        "line_total_ttc": round(float(ln.get("Line_Total_TTC") or 0.0), 2),
                                        "serials": serials_map.get((oid, pid), ""),
                                    }
                                )
                    except Exception as ln_err:
                        logging.debug(f"Order lines batch fetch error: {ln_err}")

                # 8. Batch-fetch products for standalone invoices (or orders without theoretical lines)
                inv_ids_needing_details = list(standalone_inv_ids)
                for b in bons:
                    if b["invoice_id"] and not b["products"] and b["invoice_id"] not in inv_ids_needing_details:
                        inv_ids_needing_details.append(b["invoice_id"])

                if inv_ids_needing_details:
                    placeholders = ", ".join(["%s"] * len(inv_ids_needing_details))
                    try:
                        cursor.execute(
                            f"""
                            SELECT
                                sd.Invoice_ID, sd.Product_ID,
                                COALESCE(p.Product_Name, CONCAT('Produit #', sd.Product_ID)) AS Product_Name,
                                COALESCE(p.Brand_Mark, '') AS Brand_Mark,
                                COALESCE(p.Color_Finish, '') AS Color_Finish,
                                COALESCE(p.Barcode, '') AS Barcode,
                                COALESCE(p.Manuf_Cat_No, '') AS Primary_Ref,
                                sd.Qty_Sold, sd.Unit_Price_HT, sd.TVA_Percent, sd.Line_Total_TTC
                            FROM Sales_Details sd
                            LEFT JOIN Products_Master p ON sd.Product_ID = p.Product_ID
                            WHERE sd.Invoice_ID IN ({placeholders})
                            ORDER BY sd.Invoice_ID ASC, sd.Detail_ID ASC
                            """,
                            tuple(inv_ids_needing_details),
                        )
                        for sd in cursor.fetchall() or []:
                            inv_id = int(sd["Invoice_ID"])
                            bon = bons_by_invoice.get(inv_id)
                            if bon is not None:
                                qty = float(sd.get("Qty_Sold") or 0.0)
                                line_ttc = round(float(sd.get("Line_Total_TTC") or 0.0), 2)
                                unit_ttc = (
                                    round(line_ttc / qty, 2)
                                    if qty > 0
                                    else round(
                                        float(sd.get("Unit_Price_HT") or 0.0)
                                        * (1.0 + float(sd.get("TVA_Percent") or 0.0) / 100.0),
                                        2,
                                    )
                                )
                                bon["products"].append(
                                    {
                                        "product_id": int(sd.get("Product_ID") or 0),
                                        "product_name": str(sd.get("Product_Name") or ""),
                                        "brand_mark": str(sd.get("Brand_Mark") or ""),
                                        "color_finish": str(sd.get("Color_Finish") or ""),
                                        "barcode": str(sd.get("Barcode") or ""),
                                        "primary_ref": str(sd.get("Primary_Ref") or ""),
                                        "qty_ordered": qty,
                                        "qty_dispatched": qty,
                                        "unit_price_ttc": unit_ttc,
                                        "line_total_ttc": line_ttc,
                                        "serials": "",
                                    }
                                )
                    except Exception as sd_err:
                        logging.debug(f"Sales_Details batch fetch error: {sd_err}")

                # 9. Build unified, deduplicated complete payments list & link to each bon
                all_payments: list = []

                for b in bons:
                    inv_id = b["invoice_id"]
                    bon_pay_status = (
                        "CANCELLED"
                        if b["is_cancelled"]
                        else ("PAID" if b["payment_state"] == "PAID" else "PARTIAL")
                    )
                    init_cash_card = round(b["amount_paid_cash"] + b["amount_paid_card"], 2)
                    if init_cash_card > 0.009:
                        method = b["payment_method"] or (
                            "Cash" if b["amount_paid_cash"] >= b["amount_paid_card"] else "BaridiMob"
                        )
                        p_entry = {
                            "payment_date": b["bon_date"],
                            "bon_key": b["bon_key"],
                            "bon_number": b["bon_number"],
                            "invoice_no": b["invoice_no"],
                            "order_id": b["order_id"],
                            "invoice_id": inv_id,
                            "bond_type": b["bond_type"],
                            "source_type": "BON_INITIAL",
                            "payment_method": method,
                            "reference": b["invoice_no"] or b["bon_number"],
                            "amount": init_cash_card,
                            "status": bon_pay_status,
                            "notes": "",
                        }
                        b["payments"].append(p_entry)
                        all_payments.append(p_entry)

                    if b["amount_paid_wallet"] > 0.009:
                        w_entry = {
                            "payment_date": b["bon_date"],
                            "bon_key": b["bon_key"],
                            "bon_number": b["bon_number"],
                            "invoice_no": b["invoice_no"],
                            "order_id": b["order_id"],
                            "invoice_id": inv_id,
                            "bond_type": b["bond_type"],
                            "source_type": "WALLET_DEDUCTION",
                            "payment_method": "Portefeuille",
                            "reference": b["invoice_no"] or b["bon_number"],
                            "amount": b["amount_paid_wallet"],
                            "status": bon_pay_status,
                            "notes": "",
                        }
                        b["payments"].append(w_entry)
                        all_payments.append(w_entry)

                    # Pure POS payments when invoice did not record Amount_Paid_Cash/Card
                    if inv_id and init_cash_card <= 0.009:
                        for pr in pos_by_invoice.get(inv_id, []):
                            amt = round(float(pr.get("Amount") or 0.0), 2)
                            if amt <= 0.009:
                                continue
                            p_entry = {
                                "payment_date": str(pr.get("Invoice_Date") or b["bon_date"])[:10],
                                "bon_key": b["bon_key"],
                                "bon_number": b["bon_number"],
                                "invoice_no": b["invoice_no"],
                                "order_id": b["order_id"],
                                "invoice_id": inv_id,
                                "bond_type": b["bond_type"],
                                "source_type": "POS_PAYMENT",
                                "payment_method": str(pr.get("Payment_Method") or "Cash"),
                                "reference": str(
                                    pr.get("Reference") or b["invoice_no"] or f"POS-{pr.get('Payment_ID')}"
                                ),
                                "amount": amt,
                                "status": bon_pay_status,
                                "notes": "",
                            }
                            b["payments"].append(p_entry)
                            all_payments.append(p_entry)

                # Subsequent Client_Payments (linked to a bon OR global client settlement)
                for cp in cp_rows:
                    amt = round(float(cp.get("Amount") or 0.0), 2)
                    if amt <= 0.009:
                        continue
                    inv_id = int(cp["Invoice_ID"]) if cp.get("Invoice_ID") else None
                    linked_bon = bons_by_invoice.get(inv_id) if inv_id else None
                    if linked_bon is not None:
                        p_status = (
                            "CANCELLED"
                            if linked_bon["is_cancelled"]
                            else ("PAID" if linked_bon["payment_state"] == "PAID" else "PARTIAL")
                        )
                        bon_key = linked_bon["bon_key"]
                        bon_number = linked_bon["bon_number"]
                        btype = linked_bon["bond_type"]
                        oid = linked_bon["order_id"]
                    else:
                        inv_st = str(cp.get("Invoice_Status") or "")
                        p_status = "CANCELLED" if inv_st.lower() == "cancelled" else "PAID"
                        bon_key = None
                        bon_number = str(cp.get("Order_Number") or cp.get("Invoice_No") or "")
                        btype = str(cp.get("Bond_Type") or "")
                        oid = int(cp["Order_ID"]) if cp.get("Order_ID") else None

                    cp_entry = {
                        "payment_date": str(cp.get("Payment_Date") or "")[:10],
                        "bon_key": bon_key,
                        "bon_number": bon_number,
                        "invoice_no": str(cp.get("Invoice_No") or ""),
                        "order_id": oid,
                        "invoice_id": inv_id,
                        "bond_type": btype,
                        "source_type": "CLIENT_PAYMENT",
                        "payment_method": str(cp.get("Payment_Method") or "Cash"),
                        "reference": str(cp.get("Reference") or bon_number or f"REG-{cp.get('Payment_ID')}"),
                        "amount": amt,
                        "status": p_status,
                        "notes": str(cp.get("Notes") or ""),
                    }
                    if linked_bon is not None:
                        linked_bon["payments"].append(cp_entry)
                    all_payments.append(cp_entry)

                # Wallet versements / credits / refunds (excluding SALES_PURCHASE_DEBIT already tied to bon)
                try:
                    cursor.execute(
                        """
                        SELECT Transaction_ID, Transaction_Type, Amount, Balance_After,
                               Source_Document_Type, Source_Document_ID, Transaction_Notes, Created_At
                        FROM Client_Wallet_Transactions
                        WHERE Client_ID = %s
                          AND Transaction_Type != 'SALES_PURCHASE_DEBIT'
                        ORDER BY Transaction_ID DESC
                        LIMIT 200
                        """,
                        (cid,),
                    )
                    for wt in cursor.fetchall() or []:
                        amt = round(float(wt.get("Amount") or 0.0), 2)
                        if amt <= 0.009:
                            continue
                        raw_type = str(wt.get("Transaction_Type") or "")
                        if raw_type == "CASH_DISBURSEMENT_REFUND":
                            src_type, w_status = "WALLET_REFUND", "REFUND"
                        elif raw_type == "REAL_CASH_VERSEMENT":
                            src_type, w_status = "WALLET_DEPOSIT", "WALLET_CREDIT"
                        else:
                            src_type, w_status = "WALLET_CREDIT", "WALLET_CREDIT"
                        all_payments.append(
                            {
                                "payment_date": str(wt.get("Created_At") or "")[:10],
                                "bon_key": None,
                                "bon_number": "",
                                "invoice_no": "",
                                "order_id": None,
                                "invoice_id": None,
                                "bond_type": "",
                                "source_type": src_type,
                                "payment_method": "Portefeuille",
                                "reference": f"WLT-{wt.get('Transaction_ID')}",
                                "amount": amt,
                                "status": w_status,
                                "notes": str(wt.get("Transaction_Notes") or ""),
                            }
                        )
                except Exception:
                    pass

                # Sort bons and payments newest first
                bons.sort(
                    key=lambda x: (x.get("bon_date") or "", x.get("order_id") or x.get("invoice_id") or 0),
                    reverse=True,
                )
                all_payments.sort(
                    key=lambda x: (x.get("payment_date") or "", x.get("reference") or ""),
                    reverse=True,
                )

                non_cancelled = [b for b in bons if not b["is_cancelled"]]
                active_bons = [b for b in non_cancelled if b["is_current"]]
                past_bons = [b for b in non_cancelled if not b["is_current"]]
                cancelled_bons = [b for b in bons if b["is_cancelled"]]
                unpaid_bons = [b for b in non_cancelled if b["remaining_amount"] > 0.01]

                total_billed = round(sum(b["total_ttc"] for b in non_cancelled), 2)
                total_paid_bons = round(sum(b["total_paid"] for b in non_cancelled), 2)
                total_remaining = round(sum(b["remaining_amount"] for b in non_cancelled), 2)
                total_products_lines = sum(len(b["products"]) for b in non_cancelled)
                total_units = round(
                    sum(float(p.get("qty_ordered") or 0.0) for b in non_cancelled for p in b["products"]),
                    2,
                )
                valid_payments_count = sum(1 for p in all_payments if p["status"] != "CANCELLED")

                return {
                    "client": client,
                    "wallet": wallet,
                    "bons": bons,
                    "payments": all_payments,
                    "summary": {
                        "total_bons": len(bons),
                        "active_bons_count": len(active_bons),
                        "past_bons_count": len(past_bons),
                        "cancelled_bons_count": len(cancelled_bons),
                        "unpaid_bons_count": len(unpaid_bons),
                        "total_billed": total_billed,
                        "total_paid": total_paid_bons,
                        "total_remaining": total_remaining,
                        "total_products_lines": total_products_lines,
                        "total_units": total_units,
                        "payments_count": valid_payments_count,
                        "wallet_balance": wallet["current_balance"],
                    },
                }
        except Exception as e:
            logging.error(f"Error fetching client bons and payments for client #{cid}: {e}", exc_info=True)
            return empty_res
