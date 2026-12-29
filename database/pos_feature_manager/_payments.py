# database/pos_feature_manager/_payments.py

from decimal import Decimal, ROUND_HALF_UP

MONEY_QUANTUM = Decimal("0.01")
PAYMENT_METHODS = ("Cash", "Card", "Transfer", "Versement", "Other", "Credit", "BaridiMob", "TPE", "CCP")

def money(value):
    return Decimal(str(value or 0)).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)

class POSPaymentsMixin:
    """Validation et normalisation des paiements multi-moyens et limites de crédit POS."""
