# database/treasury_manager/__init__.py
"""
Treasury & Multi-Method Cashbook Manager package (Trésorerie & Flux Financiers).
Organizes schema/connection, accounts management, movements/transfers, and snapshots.
"""

from ._accounts import TreasuryAccountsMixin
from ._common import (
    CANONICAL_PAYMENT_METHODS,
    DEFAULT_TREASURY_ACCOUNTS,
    ENTRY_CATEGORIES,
    EXIT_CATEGORIES,
    MANAGED_MULTI_ACCOUNT_TYPES,
    TreasuryBaseMixin,
    _METHOD_ALIASES,
    _to_decimal,
    _to_iso_datetime,
    logger,
    normalize_treasury_method,
)
from ._movements import TreasuryMovementsMixin
from ._snapshot import TreasurySnapshotMixin


class TreasuryManager(
    TreasuryBaseMixin,
    TreasuryAccountsMixin,
    TreasuryMovementsMixin,
    TreasurySnapshotMixin,
):
    """Manages treasury accounts by payment method and the unified financial ledger."""

    _schema_checked = False

    def __init__(self, db_instance):
        self.db = db_instance
        self._ensure_schema()


__all__ = [
    "TreasuryManager",
    "CANONICAL_PAYMENT_METHODS",
    "MANAGED_MULTI_ACCOUNT_TYPES",
    "DEFAULT_TREASURY_ACCOUNTS",
    "_METHOD_ALIASES",
    "ENTRY_CATEGORIES",
    "EXIT_CATEGORIES",
    "normalize_treasury_method",
    "_to_decimal",
    "_to_iso_datetime",
    "logger",
]
