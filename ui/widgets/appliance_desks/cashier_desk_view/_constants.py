# -*- coding: utf-8 -*-
"""Shared constants and helper functions for CashierDeskWidget."""

import logging
import sys
from typing import Any, Dict, Optional

from PySide6.QtWidgets import QWidget

from ..caisse_recent_bons_hub import print_bon_directly

logger = logging.getLogger(__name__)

_BON_SHORT_CODES = {
    "BON_C": "PC",
    "BON_CREDIT": "CR",
    "BON_LIVRAISON": "PL",
    "BON_VERSEMENT": "V",
}

_PAYMENT_METHOD_TOOLTIP_KEYS = {
    "Cash": "desks.caisse.desk.pm_cash_tooltip",
    "BaridiMob": "desks.caisse.desk.pm_baridimob_tooltip",
    "TPE": "desks.caisse.desk.pm_tpe_tooltip",
    "CCP": "desks.caisse.desk.pm_ccp_tooltip",
}


def _resolve_active_cash_session_id(data_manager: Any, user_id: Optional[int] = None) -> Optional[int]:
    """Returns the active POS_Cash_Sessions.Cash_Session_ID if open, else None."""
    if data_manager is not None and hasattr(data_manager, "cash_sessions"):
        try:
            sess = data_manager.cash_sessions.get_any_open_session(user_id=user_id)
            if isinstance(sess, dict) and sess.get("Cash_Session_ID"):
                return int(sess["Cash_Session_ID"])
        except Exception:
            pass
    return None


def _call_pkg_print_bon_directly(
    data_manager: Any,
    bon: Dict[str, Any],
    parent_widget: Optional[QWidget] = None,
) -> Optional[str]:
    """Dispatch through the package attribute so unittest.mock.patch works cleanly."""
    pkg = sys.modules.get(__package__) if __package__ else None
    fn = getattr(pkg, "print_bon_directly", print_bon_directly)
    return fn(data_manager, bon, parent_widget=parent_widget)
