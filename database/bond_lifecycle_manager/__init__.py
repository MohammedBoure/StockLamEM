# database/bond_lifecycle_manager/__init__.py
"""
Bond Lifecycle & Multi-Desk Operational Workflow Manager package.
Splits the workflow cleanly into focused mixins while preserving full API compatibility.
"""

from ._caisse import BondCaisseMixin
from ._common import (
    BondLifecycleBaseMixin,
    SecurityViolationException,
    SplitPaymentMismatchException,
    StateCollisionException,
    _verify_password_secret,
    logger,
)
from ._dispatch import BondDispatchMixin
from ._history import BondHistoryMixin
from ._order_desk import BondOrderDeskMixin
from ._queries_payments import BondQueriesAndPaymentsMixin
from ._wallet import BondWalletMixin


class BondLifecycleManager(
    BondLifecycleBaseMixin,
    BondHistoryMixin,
    BondOrderDeskMixin,
    BondWalletMixin,
    BondCaisseMixin,
    BondDispatchMixin,
    BondQueriesAndPaymentsMixin,
):
    """Orchestrates Order Desk, Caisse Settlement, Client Wallets, and Dispatch Exit Bonds."""

    def __init__(self, db_instance):
        self.db = db_instance
        self._enum_schema_verified = False
        self._transporter_schema_verified = False
        self._bon_history_schema_verified = False


TheoreticalSalesService = BondLifecycleManager
CashierSettlementService = BondLifecycleManager
DispatchService = BondLifecycleManager

__all__ = [
    "BondLifecycleManager",
    "TheoreticalSalesService",
    "CashierSettlementService",
    "DispatchService",
    "StateCollisionException",
    "SplitPaymentMismatchException",
    "SecurityViolationException",
    "_verify_password_secret",
    "logger",
]
