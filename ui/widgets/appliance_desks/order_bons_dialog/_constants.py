# -*- coding: utf-8 -*-

"""Logger and translation label key maps for Order Desk bons dialogs."""

import logging

logger = logging.getLogger("StockLam.UI.OrderBonsDialog")


BOND_TYPE_LABEL_KEYS = {
    "BON_C": "desks.order_bons.bond_type_bon_c",
    "BON_CREDIT": "desks.order_bons.bond_type_bon_credit",
    "BON_LIVRAISON": "desks.order_bons.bond_type_bon_livraison",
    "BON_VERSEMENT": "desks.order_bons.bond_type_bon_versement",
}

STATUS_LABEL_KEYS = {
    "CONFIRMED_PENDING_PAYMENT": "desks.order_bons.status_CONFIRMED_PENDING_PAYMENT",
    "PAID_PENDING_DISPATCH": "desks.order_bons.status_PAID_PENDING_DISPATCH",
    "APPROVED_CREDIT_PENDING_DISPATCH": "desks.order_bons.status_APPROVED_CREDIT_PENDING_DISPATCH",
    "APPROVED_LIVRAISON_PENDING_DISPATCH": "desks.order_bons.status_APPROVED_LIVRAISON_PENDING_DISPATCH",
    "PARTIALLY_DISPATCHED": "desks.order_bons.status_PARTIALLY_DISPATCHED",
    "DISPATCHED_PENDING_COD": "desks.order_bons.status_DISPATCHED_PENDING_COD",
    "COMPLETED": "desks.order_bons.status_COMPLETED",
    "CANCELLED": "desks.order_bons.status_CANCELLED",
}
