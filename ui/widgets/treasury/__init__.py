# -*- coding: utf-8 -*-
"""Dedicated Treasury & Financial Movements workspace package (Page 19)."""

from .treasury_accounts_dialog import TreasuryAccountsDialog
from .treasury_dialogs import (
    TreasuryMovementDetailsDialog,
    TreasuryOperationDialog,
    TreasuryTransferDialog,
    _resolve_treasury_manager,
)
from .treasury_tab import TreasuryTab

__all__ = [
    "TreasuryTab",
    "TreasuryAccountsDialog",
    "TreasuryOperationDialog",
    "TreasuryTransferDialog",
    "TreasuryMovementDetailsDialog",
    "_resolve_treasury_manager",
]
