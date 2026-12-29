# -*- coding: utf-8 -*-
"""
Cashier Desk UI package (Bureau Caisse & Règlements - مكتب الصندوق).

Implements financial settlements and liquidity safeguards for all Caisse bond flows:
1. Bon C: Confirm payment in cash / client wallet and unlock Dispatch.
2. Bon Crédit: Supervisor PIN/password override (AdminAuthModal), partial advance or credit.
3. Bon de Livraison: Optional advance payment before dispatch and COD settlement after delivery.
4. Versement: Real cash/non-cash deposit into Client Wallet.
5. Bon de Retour: Return processing crediting Versement Virtuel with zero cash drawer drain.
"""

from PySide6.QtWidgets import QMessageBox

from ..caisse_recent_bons_hub import CaisseRecentBonsHub, print_bon_directly
from ..order_desk_view import TABLE_STYLE
from ._admin_auth_modal import AdminAuthModal
from ._constants import (
    _BON_SHORT_CODES,
    _PAYMENT_METHOD_TOOLTIP_KEYS,
    _resolve_active_cash_session_id,
    logger,
)
from ._desk import CashierDeskWidget
from ._order_articles_dialog import OrderArticlesDialog
from ._return_and_wallet_dialogs import BonRetourDialog, ClientWalletDialog
from ._versement_dialog import VersementDialog

__all__ = [
    "AdminAuthModal",
    "BonRetourDialog",
    "CaisseRecentBonsHub",
    "CashierDeskWidget",
    "ClientWalletDialog",
    "OrderArticlesDialog",
    "QMessageBox",
    "TABLE_STYLE",
    "VersementDialog",
    "_BON_SHORT_CODES",
    "_PAYMENT_METHOD_TOOLTIP_KEYS",
    "_resolve_active_cash_session_id",
    "logger",
    "print_bon_directly",
]
