# database/client_manager/_ledger.py

import logging


class ClientLedgerMixin:
    """Relevé de compte chronologique et audit d'intégrité comptable client."""

    def get_client_ledger(self, client_id: int, start_date=None, end_date=None) -> dict:
        """
        Extrait l'historique complet chronologique pour le Relevé de Compte Client.
        Calcule le solde initial avant start_date, la liste des opérations (Débit, Crédit, Solde),
        et le solde final.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                # Récupérer infos client
                cursor.execute("SELECT * FROM Clients WHERE Client_ID = %s", (client_id,))
                client = cursor.fetchone() or {}

                # Solde initial antérieur à start_date
                initial_balance = 0.0
                if start_date:
                    cursor.execute(
                        """
                        SELECT 
                            (
                                SELECT COALESCE(SUM(Total_Amount_TTC), 0)
                                FROM Sales_Invoices
                                WHERE Client_ID = %s 
                                  AND Status NOT IN ('Cancelled', 'Draft') 
                                  AND Invoice_No NOT LIKE 'DEV-%'
                                  AND Invoice_No NOT LIKE 'BC-%'
                                  AND Invoice_Date < %s
                            ) - (
                                SELECT COALESCE(SUM(p.Amount), 0)
                                FROM POS_Sale_Payments p
                                JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
                                WHERE i.Client_ID = %s 
                                  AND i.Status NOT IN ('Cancelled', 'Draft') 
                                  AND i.Invoice_No NOT LIKE 'DEV-%'
                                  AND i.Invoice_No NOT LIKE 'BC-%'
                                  AND p.Payment_Method != 'Credit' 
                                  AND i.Invoice_Date < %s
                            ) - (
                                SELECT COALESCE(SUM(COALESCE(i2.Amount_Paid_Cash, 0) + COALESCE(i2.Amount_Paid_Card, 0) + COALESCE(i2.Amount_Paid_Wallet, 0)), 0)
                                FROM Sales_Invoices i2
                                WHERE i2.Client_ID = %s
                                  AND i2.Status NOT IN ('Cancelled', 'Draft')
                                  AND i2.Invoice_No NOT LIKE 'DEV-%'
                                  AND i2.Invoice_No NOT LIKE 'BC-%'
                                  AND NOT EXISTS (SELECT 1 FROM POS_Sale_Payments pp2 WHERE pp2.Invoice_ID = i2.Invoice_ID)
                                  AND i2.Invoice_Date < %s
                            ) - (
                                SELECT COALESCE(SUM(Amount), 0)
                                FROM Client_Payments
                                WHERE Client_ID = %s
                                  AND COALESCE(Payment_Method, '') != 'Versement'
                                  AND Payment_Date < %s
                            ) - (
                                SELECT COALESCE(SUM(Total_Amount_TTC), 0)
                                FROM Client_Credit_Notes
                                WHERE Client_ID = %s AND Status != 'Cancelled' AND Return_Date < %s
                            ) AS prior_balance
                        """,
                        (client_id, start_date, client_id, start_date, client_id, start_date, client_id, start_date, client_id, start_date),
                    )
                    row = cursor.fetchone()
                    initial_balance = float(row.get("prior_balance") or 0.0) if row else 0.0

                transactions = []

                # 1. Factures dans la période (avec numéro de bon quotidien Order_Number)
                inv_query = """
                    SELECT s.Invoice_ID, s.Invoice_No, s.Invoice_Date AS op_date, s.Total_Amount_TTC, s.Sale_Type, s.Status,
                           s.Bond_Settlement_Type, s.Amount_Paid_Cash, s.Amount_Paid_Card, s.Amount_Paid_Wallet,
                           o.Order_Number, o.Bond_Type,
                           EXISTS (
                               SELECT 1 FROM POS_Sale_Payments pp WHERE pp.Invoice_ID = s.Invoice_ID
                           ) AS has_pos_payments
                    FROM Sales_Invoices s
                    LEFT JOIN Sales_Orders_Theoretical o ON o.Order_ID = s.Order_ID
                    WHERE s.Client_ID = %s AND s.Status != 'Cancelled'
                """
                inv_params = [client_id]
                if start_date:
                    inv_query += " AND s.Invoice_Date >= %s"
                    inv_params.append(start_date)
                if end_date:
                    inv_query += " AND s.Invoice_Date <= %s"
                    inv_params.append(end_date)
                cursor.execute(inv_query, tuple(inv_params))
                for r in cursor.fetchall():
                    inv_no = r.get("Invoice_No") or f"FAC-{r['Invoice_ID']}"
                    ord_no = str(r.get("Order_Number") or "").strip()
                    ref = ord_no or inv_no
                    status_raw = r.get("Status") or "Validated"
                    is_quote_or_draft = (status_raw == "Draft") or inv_no.startswith("DEV-") or inv_no.startswith("BC-")
                    bond_st = str(r.get("Bond_Settlement_Type") or "").upper()
                    ord_bond_type = str(r.get("Bond_Type") or "").upper()

                    if ord_bond_type == "BON_C" or bond_st == "BON_C_CASH" or inv_no.startswith("FAC-BC-"):
                        label = "Paiement Complet (PC)"
                        doc_code = "BON_C"
                    elif ord_bond_type == "BON_CREDIT" or bond_st == "BON_CREDIT" or inv_no.startswith("FAC-BCR-"):
                        label = "Paiement à Crédit (CR)"
                        doc_code = "BON_CREDIT"
                    elif ord_bond_type == "BON_LIVRAISON" or bond_st == "BON_LIVRAISON" or inv_no.startswith("FAC-BL-") or inv_no.startswith("BL-"):
                        label = "Paiement à la Livraison (PL)"
                        doc_code = "BON_LIVRAISON"
                    elif (
                        ord_bond_type == "BON_VERSEMENT"
                        or bond_st == "BON_VERSEMENT"
                        or inv_no.startswith("FAC-VRS-")
                        or inv_no.startswith("4-VER")
                        or inv_no.startswith("4-VRS")
                    ):
                        label = "Versement"
                        doc_code = "BON_VERSEMENT"
                    elif inv_no.startswith("DEV-"):
                        label = "Devis"
                        doc_code = "DEVIS"
                    elif inv_no.startswith("BC-"):
                        label = "Bon de Commande (BC)"
                        doc_code = "BC"
                    elif r.get("Sale_Type") == "Wholesale":
                        label = "Facture (Vente Gros)"
                        doc_code = "WHOLESALE"
                    else:
                        label = "Facture (Vente POS)"
                        doc_code = "POS"

                    # Strict accounting segregation:
                    # Devis (DEV) and draft orders (BC) do NOT impact debt/solde
                    debit = 0.0 if is_quote_or_draft else float(r["Total_Amount_TTC"] or 0.0)
                    note_str = f"Statut: {status_raw} (Hors bilan)" if is_quote_or_draft else f"Statut: {status_raw}"

                    transactions.append(
                        {
                            "date": str(r["op_date"]),
                            "type": label,
                            "doc_code": doc_code,
                            "reference": ref,
                            "internal_ref": inv_no,
                            "order_number": ord_no,
                            "debit": debit,
                            "credit": 0.0,
                            "is_non_binding": is_quote_or_draft,
                            "raw_amount": float(r["Total_Amount_TTC"] or 0.0),
                            "notes": note_str,
                            "doc_id": r.get("Invoice_ID"),
                            "doc_category": "invoice",
                            "sale_type": r.get("Sale_Type"),
                            "status": status_raw,
                        }
                    )

                    # Si facture Bureaux avec paiement Caisse / Portefeuille enregistré UNIQUEMENT sur l'en-tête
                    # (évite le double comptage avec POS_Sale_Payments / LEGACY_BACKFILL)
                    has_pos_pay = bool(r.get("has_pos_payments"))
                    b_paid = (
                        float(r.get("Amount_Paid_Cash") or 0.0)
                        + float(r.get("Amount_Paid_Card") or 0.0)
                        + float(r.get("Amount_Paid_Wallet") or 0.0)
                    )
                    if not is_quote_or_draft and not has_pos_pay and b_paid > 0.009:
                        transactions.append(
                            {
                                "date": str(r["op_date"]),
                                "type": "Règlement Caisse (Bureaux)",
                                "doc_code": "PAYMENT",
                                "reference": ref,
                                "internal_ref": inv_no,
                                "order_number": ord_no,
                                "debit": 0.0,
                                "credit": round(b_paid, 2),
                                "notes": f"Encaissement sur {ref}",
                                "doc_id": r.get("Invoice_ID"),
                                "doc_category": "pos_payment",
                                "payment_method": "Cash",
                                "invoice_no": inv_no,
                            }
                        )

                # 2. Paiements au comptant lors de la vente dans la période
                pos_pay_query = """
                    SELECT p.Payment_ID, p.Payment_Method, p.Amount, p.Reference,
                           i.Invoice_No, i.Invoice_Date AS op_date, o.Order_Number
                    FROM POS_Sale_Payments p
                    JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
                    LEFT JOIN Sales_Orders_Theoretical o ON o.Order_ID = i.Order_ID
                    WHERE i.Client_ID = %s
                      AND i.Status NOT IN ('Cancelled', 'Draft')
                      AND i.Invoice_No NOT LIKE 'DEV-%'
                      AND i.Invoice_No NOT LIKE 'BC-%'
                      AND p.Payment_Method != 'Credit'
                """
                pos_pay_params = [client_id]
                if start_date:
                    pos_pay_query += " AND i.Invoice_Date >= %s"
                    pos_pay_params.append(start_date)
                if end_date:
                    pos_pay_query += " AND i.Invoice_Date <= %s"
                    pos_pay_params.append(end_date)
                cursor.execute(pos_pay_query, tuple(pos_pay_params))
                for r in cursor.fetchall():
                    raw_ref = str(r.get("Reference") or "").strip()
                    inv_no = str(r.get("Invoice_No") or "").strip()
                    ord_no = str(r.get("Order_Number") or "").strip()
                    is_legacy = raw_ref == "LEGACY_BACKFILL"
                    ref = ord_no or ((inv_no or raw_ref) if is_legacy else (raw_ref or inv_no or f"PAY-{r['Payment_ID']}"))
                    pay_note = (
                        f"Paiement direct sur {ref}" if is_legacy and ref else "Paiement direct à la vente"
                    )
                    transactions.append(
                        {
                            "date": str(r["op_date"]),
                            "type": f"Paiement Caisse ({r['Payment_Method']})",
                            "doc_code": "PAYMENT",
                            "reference": ref,
                            "internal_ref": inv_no or raw_ref,
                            "order_number": ord_no,
                            "debit": 0.0,
                            "credit": float(r["Amount"] or 0.0),
                            "notes": pay_note,
                            "doc_id": r.get("Payment_ID"),
                            "doc_category": "pos_payment",
                            "payment_method": r.get("Payment_Method"),
                            "invoice_no": inv_no or r.get("Invoice_No"),
                        }
                    )

                # 3. Règlements ultérieurs (Client_Payments hors dépôts portefeuille Versement)
                cl_pay_query = """
                    SELECT cp.Payment_ID, cp.Payment_Date AS op_date, cp.Amount, cp.Payment_Method,
                           cp.Reference, cp.Notes, i.Invoice_No, o.Order_Number
                    FROM Client_Payments cp
                    LEFT JOIN Sales_Invoices i ON i.Invoice_ID = cp.Invoice_ID
                    LEFT JOIN Sales_Orders_Theoretical o ON o.Order_ID = i.Order_ID
                    WHERE cp.Client_ID = %s AND COALESCE(cp.Payment_Method, '') != 'Versement'
                """
                cl_pay_params = [client_id]
                if start_date:
                    cl_pay_query += " AND cp.Payment_Date >= %s"
                    cl_pay_params.append(start_date)
                if end_date:
                    cl_pay_query += " AND cp.Payment_Date <= %s"
                    cl_pay_params.append(end_date)
                cursor.execute(cl_pay_query, tuple(cl_pay_params))
                for r in cursor.fetchall():
                    raw_ref = str(r.get("Reference") or f"REG-{r['Payment_ID']}").strip()
                    ord_no = str(r.get("Order_Number") or "").strip()
                    inv_no = str(r.get("Invoice_No") or "").strip()
                    ref = ord_no or inv_no or raw_ref
                    transactions.append(
                        {
                            "date": str(r["op_date"]),
                            "type": f"Règlement ({r.get('Payment_Method', 'Espèce')})",
                            "doc_code": "PAYMENT",
                            "reference": ref,
                            "internal_ref": raw_ref,
                            "order_number": ord_no,
                            "debit": 0.0,
                            "credit": float(r["Amount"] or 0.0),
                            "notes": r.get("Notes") or "",
                            "doc_id": r.get("Payment_ID"),
                            "doc_category": "client_payment",
                            "payment_method": r.get("Payment_Method"),
                        }
                    )

                # 4. Avoirs / Retours (Client_Credit_Notes)
                cn_query = """
                    SELECT Credit_Note_ID, Return_Date AS op_date, Total_Amount_TTC, Notes
                    FROM Client_Credit_Notes
                    WHERE Client_ID = %s AND Status != 'Cancelled'
                """
                cn_params = [client_id]
                if start_date:
                    cn_query += " AND Return_Date >= %s"
                    cn_params.append(start_date)
                if end_date:
                    cn_query += " AND Return_Date <= %s"
                    cn_params.append(end_date)
                cursor.execute(cn_query, tuple(cn_params))
                for r in cursor.fetchall():
                    transactions.append(
                        {
                            "date": str(r["op_date"]),
                            "type": "Avoir / Retour Produit",
                            "doc_code": "CREDIT_NOTE",
                            "reference": f"AVR-{r['Credit_Note_ID']}",
                            "internal_ref": f"AVR-{r['Credit_Note_ID']}",
                            "order_number": "",
                            "debit": 0.0,
                            "credit": float(r["Total_Amount_TTC"] or 0.0),
                            "notes": r.get("Notes") or "",
                            "doc_id": r.get("Credit_Note_ID"),
                            "doc_category": "credit_note",
                        }
                    )

                # Tri chronologique des transactions (débit avant crédit à date identique)
                transactions.sort(key=lambda x: (x["date"], 0 if x["debit"] > 0 else 1))

                # Calcul du solde progressif
                current_running = initial_balance
                for t in transactions:
                    current_running = round(current_running + t["debit"] - t["credit"], 2)
                    t["balance"] = current_running

                return {
                    "client": client,
                    "initial_balance": round(initial_balance, 2),
                    "transactions": transactions,
                    "final_balance": current_running,
                    "start_date": str(start_date) if start_date else None,
                    "end_date": str(end_date) if end_date else None,
                }

        except Exception as e:
            logging.error(f"Error generating ledger for client {client_id}: {e}")
            return {
                "client": {},
                "initial_balance": 0.0,
                "transactions": [],
                "final_balance": 0.0,
            }

    def audit_client_debt_balance(self, client_id: int) -> dict:
        """
        Audit d'intégrité comptable vérifiant la formule fondamentale :
        Solde Actuel = Total(Factures & BL Validés) - Total(Règlements) - Total(Avoirs Validés)
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    "SELECT Client_ID, Client_Name, Credit_Limit, Price_Tier FROM Clients WHERE Client_ID = %s",
                    (client_id,),
                )
                client = cursor.fetchone()
                if not client:
                    return {"client_id": client_id, "error": "Client introuvable", "is_balanced": False}

                # 1. Total Factures & BL validés (excluant Cancelled, Draft, DEV, BC)
                cursor.execute(
                    """
                    SELECT COALESCE(SUM(Total_Amount_TTC), 0) AS total_invoiced,
                           COUNT(*) AS count_invoices
                    FROM Sales_Invoices
                    WHERE Client_ID = %s 
                      AND Status NOT IN ('Cancelled', 'Draft')
                      AND Invoice_No NOT LIKE 'DEV-%'
                      AND Invoice_No NOT LIKE 'BC-%'
                    """,
                    (client_id,),
                )
                inv_res = cursor.fetchone() or {}
                total_invoiced = float(inv_res.get("total_invoiced") or 0.0)
                count_invoices = int(inv_res.get("count_invoices") or 0)

                # 2. Total Règlements Caisse POS + Bureaux
                cursor.execute(
                    """
                    SELECT (
                        COALESCE((
                            SELECT SUM(p.Amount)
                            FROM POS_Sale_Payments p
                            JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
                            WHERE i.Client_ID = %s
                              AND i.Status NOT IN ('Cancelled', 'Draft')
                              AND i.Invoice_No NOT LIKE 'DEV-%'
                              AND i.Invoice_No NOT LIKE 'BC-%'
                              AND p.Payment_Method != 'Credit'
                        ), 0)
                        + COALESCE((
                            SELECT SUM(COALESCE(i2.Amount_Paid_Cash, 0) + COALESCE(i2.Amount_Paid_Card, 0) + COALESCE(i2.Amount_Paid_Wallet, 0))
                            FROM Sales_Invoices i2
                            WHERE i2.Client_ID = %s
                              AND i2.Status NOT IN ('Cancelled', 'Draft')
                              AND i2.Invoice_No NOT LIKE 'DEV-%'
                              AND i2.Invoice_No NOT LIKE 'BC-%'
                              AND NOT EXISTS (SELECT 1 FROM POS_Sale_Payments pp2 WHERE pp2.Invoice_ID = i2.Invoice_ID)
                        ), 0)
                    ) AS pos_paid,
                    (
                        SELECT COUNT(*)
                        FROM POS_Sale_Payments p
                        JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
                        WHERE i.Client_ID = %s
                          AND i.Status NOT IN ('Cancelled', 'Draft')
                          AND i.Invoice_No NOT LIKE 'DEV-%'
                          AND i.Invoice_No NOT LIKE 'BC-%'
                          AND p.Payment_Method != 'Credit'
                    ) AS count_pos_payments
                    """,
                    (client_id, client_id, client_id),
                )
                pos_res = cursor.fetchone() or {}
                pos_paid = float(pos_res.get("pos_paid") or 0.0)
                count_pos = int(pos_res.get("count_pos_payments") or 0)

                # 3. Total Règlements Directs & Acomptes (Client_Payments hors dépôts portefeuille Versement)
                cursor.execute(
                    """
                    SELECT COALESCE(SUM(Amount), 0) AS client_paid,
                           COUNT(*) AS count_client_payments
                    FROM Client_Payments
                    WHERE Client_ID = %s
                      AND COALESCE(Payment_Method, '') != 'Versement'
                    """,
                    (client_id,),
                )
                cl_res = cursor.fetchone() or {}
                client_paid = float(cl_res.get("client_paid") or 0.0)
                count_cl_pay = int(cl_res.get("count_client_payments") or 0)

                total_paid = round(pos_paid + client_paid, 2)

                # 4. Total Avoirs / Retours (Client_Credit_Notes)
                cursor.execute(
                    """
                    SELECT COALESCE(SUM(Total_Amount_TTC), 0) AS total_credit_notes,
                           COUNT(*) AS count_credit_notes
                    FROM Client_Credit_Notes
                    WHERE Client_ID = %s AND Status != 'Cancelled'
                    """,
                    (client_id,),
                )
                cn_res = cursor.fetchone() or {}
                total_credit_notes = float(cn_res.get("total_credit_notes") or 0.0)
                count_cn = int(cn_res.get("count_credit_notes") or 0)

                expected_balance = round(total_invoiced - total_paid - total_credit_notes, 2)
                balance_data = self.get_client_balance(client_id)
                current_balance = float(balance_data.get("current_balance", 0.0))

                discrepancy = round(current_balance - expected_balance, 2)
                is_balanced = abs(discrepancy) < 0.005

                return {
                    "client_id": client_id,
                    "client_name": client.get("Client_Name", ""),
                    "credit_limit": float(client.get("Credit_Limit") or 0.0),
                    "price_tier": client.get("Price_Tier", "Prix_1"),
                    "is_balanced": is_balanced,
                    "current_balance": current_balance,
                    "expected_balance": expected_balance,
                    "discrepancy": discrepancy,
                    "total_invoiced": total_invoiced,
                    "count_invoices": count_invoices,
                    "total_paid": total_paid,
                    "pos_paid": pos_paid,
                    "client_paid": client_paid,
                    "count_payments": count_pos + count_cl_pay,
                    "total_credit_notes": total_credit_notes,
                    "count_credit_notes": count_cn,
                }
        except Exception as e:
            logging.error(f"Error auditing client debt balance for {client_id}: {e}", exc_info=True)
            return {
                "client_id": client_id,
                "error": str(e),
                "is_balanced": False,
            }
