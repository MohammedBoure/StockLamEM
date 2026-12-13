# database/pos_feature_manager/__init__.py
"""Extended POS persistence and business helpers.

The original GstockSW4 sales tables remain the source of truth for invoices,
details and stock. This manager adds idempotent schema checks and multi-tender
payment / credit validation helpers.
"""

from ..stock_movement_log_manager import StockMovementLogManager
from ._payments import MONEY_QUANTUM, PAYMENT_METHODS, POSPaymentsMixin, money
from ._schema import POSSchemaMixin


class POSFeatureManager(POSSchemaMixin, POSPaymentsMixin):
    """Persistence services for multi-tender POS and related workflows."""

    def __init__(self, db_instance):
        self.db = db_instance
        self.stock_movement_log = StockMovementLogManager(db_instance)
        self.ensure_schema()


__all__ = ["POSFeatureManager", "MONEY_QUANTUM", "PAYMENT_METHODS", "money"]
