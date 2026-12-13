# database/pos_feature_manager/_payments.py

from decimal import Decimal, ROUND_HALF_UP


MONEY_QUANTUM = Decimal("0.01")
PAYMENT_METHODS = ("Cash", "Card", "Transfer", "Versement", "Other", "Credit", "BaridiMob", "TPE", "CCP")


def money(value):
    return Decimal(str(value or 0)).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


class POSPaymentsMixin:
    """Validation et normalisation des paiements multi-moyens et limites de crédit POS."""

    @staticmethod
    def normalize_payment_lines(total, payment_lines, client_id=None):
        total = money(total)
        if total < 0:
            return False, [], "Montant total invalide."
        if not payment_lines:
            return False, [], "Aucun moyen de paiement fourni."

        normalized = []
        applied_total = Decimal("0.00")
        for raw in payment_lines:
            method = str(raw.get("method") or raw.get("Payment_Method") or "Cash")
            if method not in PAYMENT_METHODS:
                return False, [], f"Moyen de paiement invalide: {method}"
            amount = money(raw.get("amount") or raw.get("Amount"))
            tendered = money(raw.get("tendered") or raw.get("Tendered_Amount") or amount)
            if amount <= 0:
                return False, [], "Le montant d'un paiement doit être positif."
            if tendered < amount:
                return False, [], "Le montant remis est inférieur au montant à payer."
            if method == "Credit" and not client_id:
                return False, [], "Le paiement à crédit nécessite un client."
            change = money(tendered - amount) if method == "Cash" else Decimal("0.00")
            normalized.append({
                "method": method,
                "amount": amount,
                "tendered": tendered,
                "change": change,
                "reference": str(raw.get("reference") or raw.get("Reference") or "").strip() or None,
            })
            applied_total += amount

        if money(applied_total) != total:
            return False, [], f"Paiements incomplets: {money(applied_total)} / {total} DA"
        return True, normalized, ""

    @staticmethod
    def validate_credit_limit(cursor, client_id, credit_amount):
        amount = money(credit_amount)
        if amount <= 0:
            return True, {"Credit_Limit": Decimal("0.00"), "Credit_Balance": Decimal("0.00")}
        if not client_id:
            return False, {"message": "Le crédit nécessite un client."}
        cursor.execute("SELECT Credit_Limit FROM Clients WHERE Client_ID = %s FOR UPDATE", (client_id,))
        client = cursor.fetchone() or {}
        limit = money(client.get("Credit_Limit"))
        if limit <= 0:
            return True, {"Credit_Limit": limit, "Credit_Balance": Decimal("0.00"), "Available_Credit": None}
        cursor.execute(
            """
            SELECT COALESCE(SUM(p.Amount), 0) AS Credit_Sales
            FROM POS_Sale_Payments p
            JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
            WHERE i.Client_ID = %s
              AND i.Status IN ('Validated', 'Paid')
              AND p.Payment_Method = 'Credit'
            """,
            (client_id,),
        )
        credit_sales = money((cursor.fetchone() or {}).get("Credit_Sales"))
        cursor.execute("SELECT COALESCE(SUM(Amount), 0) AS Settled FROM Client_Payments WHERE Client_ID = %s", (client_id,))
        settled = money((cursor.fetchone() or {}).get("Settled"))
        balance = max(Decimal("0.00"), credit_sales - settled)
        available = max(Decimal("0.00"), limit - balance)
        if balance + amount > limit:
            return False, {
                "message": f"Limite de crédit dépassée. Disponible: {available:.2f} DA.",
                "Credit_Limit": limit,
                "Credit_Balance": balance,
                "Available_Credit": available,
            }
        return True, {
            "Credit_Limit": limit,
            "Credit_Balance": balance,
            "Available_Credit": available,
        }
