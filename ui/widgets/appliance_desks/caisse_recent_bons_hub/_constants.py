# -*- coding: utf-8 -*-
"""Shared constants, theme metadata, and print helpers for CaisseRecentBonsHub."""

import logging
import os
import re
import sys
import tempfile
from typing import Any, Dict, Optional

from PySide6.QtWidgets import QWidget

from i18n import is_rtl
from ui.formatting import format_money
from ..bon_pdf_export import export_order_bon_to_pdf

logger = logging.getLogger("StockLam.UI.CaisseRecentBonsHub")

_UI_SYMBOL_RE = re.compile(r"[\U0001F000-\U0001FAFF\u2300-\u27BF\u25A0-\u25FF\uFE0F\u2190-\u21FF]+")


def _strip_ui_symbols(text: str) -> str:
    """Removes pictographs, arrows, and triangle glyphs that risk tofu rendering across fonts."""
    cleaned = _UI_SYMBOL_RE.sub("", str(text or ""))
    return " ".join(cleaned.split()).strip()

BON_TYPE_ORDER = ("BON_C", "BON_LIVRAISON", "BON_VERSEMENT", "BON_CREDIT")

BON_TYPE_SHORT_CODES: Dict[str, str] = {
    "BON_C": "PC",
    "BON_LIVRAISON": "PL",
    "BON_VERSEMENT": "V",
    "BON_CREDIT": "CR",
    "BON_ENTREE": "BE",
}

BON_TYPE_THEME: Dict[str, Dict[str, str]] = {
    "BON_C": {
        "accent": "#0F766E",
        "bg": "#F0FDFA",
        "border": "#99F6E4",
        "pill_bg": "#DCFCE7",
        "pill_fg": "#15803D",
        "pill_bc": "#BBF7D0",
        "icon": "payment",
        "title_key": "desks.caisse.recent_bons.card_bon_c_title",
    },
    "BON_LIVRAISON": {
        "accent": "#0284C7",
        "bg": "#F0F9FF",
        "border": "#BAE6FD",
        "pill_bg": "#E0F2FE",
        "pill_fg": "#0369A1",
        "pill_bc": "#BAE6FD",
        "icon": "truck_delivery",
        "title_key": "desks.caisse.recent_bons.card_bon_livraison_title",
    },
    "BON_VERSEMENT": {
        "accent": "#4F46E5",
        "bg": "#EEF2FF",
        "border": "#C7D2FE",
        "pill_bg": "#EEF2FF",
        "pill_fg": "#4338CA",
        "pill_bc": "#C7D2FE",
        "icon": "kpi_wallet",
        "title_key": "desks.caisse.recent_bons.card_bon_versement_title",
    },
    "BON_CREDIT": {
        "accent": "#B45309",
        "bg": "#FFFBEB",
        "border": "#FDE68A",
        "pill_bg": "#FEF3C7",
        "pill_fg": "#B45309",
        "pill_bc": "#FDE68A",
        "icon": "shield_admin",
        "title_key": "desks.caisse.recent_bons.card_bon_credit_title",
    },
    "BON_ENTREE": {
        "accent": "#0369A1",
        "bg": "#F0F9FF",
        "border": "#7DD3FC",
        "pill_bg": "#E0F2FE",
        "pill_fg": "#0369A1",
        "pill_bc": "#7DD3FC",
        "icon": "procurement",
        "title_key": "desks.caisse.recent_bons.card_bon_entree_title",
    },
}

_PENDING_STATUSES = {
    "CONFIRMED_PENDING_PAYMENT",
    "DISPATCHED_PENDING_COD",
    "PARTIALLY_DISPATCHED",
}


def _fmt_money_rtl(amount: float, unit: str = "DA") -> str:
    formatted = format_money(amount)
    if is_rtl():
        return f"\u2066{formatted} {unit}\u2069"
    return f"{formatted} {unit}"


def print_bon_directly(data_manager: Any, bon: Dict[str, Any], parent_widget: Optional[QWidget] = None) -> Optional[str]:
    """Generate a temporary PDF for `bon` and immediately open it for 1-click printing."""
    order_num = str(bon.get("Order_Number") or f"BON-{bon.get('Order_ID') or 0}")
    safe_num = "".join(c for c in order_num if c.isalnum() or c in ("-", "_")).strip() or "Bon"
    tmp_path = os.path.join(tempfile.gettempdir(), f"StockLam_{safe_num}.pdf")
    return export_order_bon_to_pdf(data_manager, bon, parent_widget=parent_widget, output_path=tmp_path)


def _call_pkg_print_bon_directly(
    data_manager: Any,
    bon: Dict[str, Any],
    parent_widget: Optional[QWidget] = None,
) -> Optional[str]:
    """Dispatch through the package attribute so unittest.mock.patch works cleanly."""
    pkg = sys.modules.get(__package__) if __package__ else None
    fn = getattr(pkg, "print_bon_directly", print_bon_directly)
    return fn(data_manager, bon, parent_widget=parent_widget)
