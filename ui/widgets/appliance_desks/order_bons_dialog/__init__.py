# -*- coding: utf-8 -*-

"""
Minimal, clean dialogs package for viewing, editing, and exporting Order Desk Bons
(Today's Bons + all unclosed Bon de Livraison vouchers).
"""

from ._bons_dialog import OrderDeskBonsDialog
from ._constants import BOND_TYPE_LABEL_KEYS, STATUS_LABEL_KEYS, logger
from ._details_dialog import OrderBonDetailsDialog
from ._edit_dialog import OrderBonEditDialog

__all__ = [
    "logger",
    "BOND_TYPE_LABEL_KEYS",
    "STATUS_LABEL_KEYS",
    "OrderBonEditDialog",
    "OrderBonDetailsDialog",
    "OrderDeskBonsDialog",
]
