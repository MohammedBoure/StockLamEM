# database/client_manager/_debts.py

import logging
from datetime import datetime
from ._balances import _BALANCE_JOINS_SQL

# Reusable SQL expression calculating paid amount on an invoice alias `i`
_INVOICE_PAID_EXPR_SQL = """(
    COALESCE((SELECT SUM(pp.Amount) FROM POS_Sale_Payments pp WHERE pp.Invoice_ID = i.Invoice_ID AND pp.Payment_Method != 'Credit'), 0)
    + CASE
        WHEN NOT EXISTS (SELECT 1 FROM POS_Sale_Payments pp2 WHERE pp2.Invoice_ID = i.Invoice_ID)
        THEN COALESCE(i.Amount_Paid_Cash, 0) + COALESCE(i.Amount_Paid_Card, 0) + COALESCE(i.Amount_Paid_Wallet, 0)
        ELSE 0
      END
    + COALESCE((SELECT SUM(cp.Amount) FROM Client_Payments cp WHERE cp.Invoice_ID = i.Invoice_ID), 0)
)"""

class ClientDebtsMixin:
    """Gestion des factures impayées, créances échues et analytique de recouvrement."""

    def get_debtor_clients_summary(
        self, min_debt: float = 0.0, filter_status: str = "Tous", search_term: str = None
    ) -> list:
        """
        Récupère la liste synthétique des clients débiteurs avec informations d'échéance,
        date de dernier règlement et classification de statut / badge :
        - 'Plafond Dépassé' : Solde > Plafond Crédit (avec Plafond > 0)
        - 'Alerte Retard' : Au moins une facture échue dépassée
        - 'Normal' : Solde > 0 dans les limites autorisées
        - 'Soldé' : Solde <= 0
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                today_str = datetime.now().strftime("%Y-%m-%d")

                query = f"""
                    SELECT 
                        c.Client_ID,
                        c.Client_Name,
                        c.Phone,
                        c.City,
                        COALESCE(c.Credit_Limit, 0.00) AS Credit_Limit,
                        COALESCE(c.Price_Tier, 'Prix_1') AS Price_Tier,
                        COALESCE(inv.total_invoiced, 0.00) AS total_invoiced,
                        COALESCE(pos_pay.pos_paid, 0.00) + COALESCE(cl_pay.client_paid, 0.00) AS total_paid,
                        COALESCE(cn.total_credit_notes, 0.00) AS total_credit_notes,
                        ROUND(
                            COALESCE(inv.total_invoiced, 0.00) 
                            - (COALESCE(pos_pay.pos_paid, 0.00) + COALESCE(cl_pay.client_paid, 0.00)) 
                            - COALESCE(cn.total_credit_notes, 0.00), 
                            2
                        ) AS Current_Balance,
                        last_pay.Last_Payment_Date,
                        COALESCE(overdue.Overdue_Count, 0) AS Overdue_Count,
                        COALESCE(unpaid.Unpaid_Count, 0) AS Unpaid_Count
                    FROM Clients c
                    {_BALANCE_JOINS_SQL}
                    LEFT JOIN (
                        SELECT Client_ID, MAX(Payment_Date) AS Last_Payment_Date
                        FROM Client_Payments
                        GROUP BY Client_ID
                    ) last_pay ON c.Client_ID = last_pay.Client_ID
                    LEFT JOIN (
                        SELECT Client_ID, COUNT(*) AS Overdue_Count
                        FROM (
                            SELECT i.Client_ID, i.Total_Amount_TTC - {_INVOICE_PAID_EXPR_SQL} AS Remaining_Balance
                            FROM Sales_Invoices i
                            WHERE i.Status NOT IN ('Cancelled', 'Draft', 'Paid')
                              AND i.Invoice_No NOT LIKE 'DEV-%'
                              AND i.Invoice_No NOT LIKE 'BC-%'
                              AND COALESCE(i.Due_Date, i.Invoice_Date) < %s
                              AND i.Client_ID IS NOT NULL
                        ) ov_sub
                        WHERE ov_sub.Remaining_Balance > 0.009
                        GROUP BY Client_ID
                    ) overdue ON c.Client_ID = overdue.Client_ID
                    LEFT JOIN (
                        SELECT Client_ID, COUNT(*) AS Unpaid_Count
                        FROM (
                            SELECT i.Client_ID, i.Total_Amount_TTC - {_INVOICE_PAID_EXPR_SQL} AS Remaining_Balance
                            FROM Sales_Invoices i
                            WHERE i.Status NOT IN ('Cancelled', 'Draft', 'Paid')
                              AND i.Invoice_No NOT LIKE 'DEV-%'
                              AND i.Invoice_No NOT LIKE 'BC-%'
                              AND i.Client_ID IS NOT NULL
                        ) unp_sub
                        WHERE unp_sub.Remaining_Balance > 0.009
                        GROUP BY Client_ID
                    ) unpaid ON c.Client_ID = unpaid.Client_ID
                    WHERE c.Deleted_At IS NULL
                    ORDER BY Current_Balance DESC, c.Client_Name ASC
                """
                cursor.execute(query, (today_str,))
                clients = cursor.fetchall()

                result = []
                for c in clients:
                    bal = float(c.get("Current_Balance") or 0.0)
                    limit = float(c.get("Credit_Limit") or 0.0)
                    has_overdue = int(c.get("Overdue_Count") or 0) > 0

                    if limit > 0 and bal > limit:
                        status_badge = "Plafond Dépassé"
                    elif has_overdue and bal > 0.009:
                        status_badge = "Alerte Retard"
                    elif bal > 0.009:
                        status_badge = "Normal"
                    else:
                        status_badge = "Soldé"

                    c["Status_Badge"] = status_badge

                    if min_debt > 0 and bal < min_debt:
                        continue
                    if filter_status == "Dépassant le Plafond" and status_badge != "Plafond Dépassé":
                        continue
                    elif filter_status == "En Retard / Échues" and status_badge != "Alerte Retard":
                        continue
                    elif filter_status == "Actifs" and bal <= 0.009:
                        continue
                    elif filter_status == "Soldés" and bal > 0.009:
                        continue

                    if search_term:
                        st = search_term.lower().strip()
                        c_name = str(c.get("Client_Name") or "").lower()
                        c_phone = str(c.get("Phone") or "").lower()
                        if st not in c_name and st not in c_phone:
                            continue

                    result.append(c)

                return result
        except Exception as e:
            logging.error(f"Error fetching debtor clients summary: {e}")
            return []
