# -*- coding: utf-8 -*-
"""
Dedicated Caisse Recent Bons & Instant Printing Hub package.

Provides a crystal-clear visual hub for all 4 Bon types (BON_C / PC,
BON_CREDIT / CR, BON_LIVRAISON / PL, BON_VERSEMENT / Versement), daily Caisse
session status & open/close dialogs, full-width browsing, and 1-click printing.
"""

from PySide6.QtWidgets import QMessageBox

from ..bon_pdf_export import export_order_bon_to_pdf
from ._cards import _BonTypeCard, _CaisseIndicatorCard
from ._constants import (
    BON_TYPE_ORDER,
    BON_TYPE_SHORT_CODES,
    BON_TYPE_THEME,
    _PENDING_STATUSES,
    _fmt_money_rtl,
    logger,
    print_bon_directly,
)
from ._delegates import _RecentBadgeDelegate, _RecentTextDelegate
from ._hub import CaisseRecentBonsHub
from ._session_dialogs import _CashSessionsHistoryDialog, _CloseCaisseDialog, _OpenCaisseDialog

__all__ = [
    "BON_TYPE_ORDER",
    "BON_TYPE_SHORT_CODES",
    "BON_TYPE_THEME",
    "CaisseRecentBonsHub",
    "QMessageBox",
    "_BonTypeCard",
    "_CaisseIndicatorCard",
    "_CashSessionsHistoryDialog",
    "_CloseCaisseDialog",
    "_OpenCaisseDialog",
    "_PENDING_STATUSES",
    "_RecentBadgeDelegate",
    "_RecentTextDelegate",
    "_fmt_money_rtl",
    "export_order_bon_to_pdf",
    "logger",
    "print_bon_directly",
]
