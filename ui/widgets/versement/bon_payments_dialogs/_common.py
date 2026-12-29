# -*- coding: utf-8 -*-
"""Shared payment-method constants and BondLifecycleManager resolver."""

from typing import Any

PAYMENT_METHODS = [
    ("Cash", "Caisse / Cash", "pay_cash"),
    ("BaridiMob", "BaridiMob", "pay_baridimob"),
    ("TPE", "TPE", "pay_tpe"),
    ("CCP", "CCP", "pay_ccp"),
]


def _resolve_bonds_manager(data_manager: Any):
    if data_manager is None:
        return None
    mgr = getattr(data_manager, "bonds", None)
    if mgr is not None:
        return mgr
    db = getattr(data_manager, "db", None)
    if db is not None:
        try:
            from database.bond_lifecycle_manager import BondLifecycleManager

            return BondLifecycleManager(db)
        except Exception:
            return None
    return None
