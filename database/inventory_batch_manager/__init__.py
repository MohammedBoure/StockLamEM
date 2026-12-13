# database/inventory_batch_manager/__init__.py
"""
Inventory Batch Manager package.
Splits batch management into barcode helpers, reception/quick-add, stock operations, and queries/pricing.
"""

from ..system_logger import log_methods
from ._barcode import BatchBarcodeMixin
from ._queries_pricing import BatchQueriesPricingMixin
from ._reception import BatchReceptionMixin
from ._stock_ops import BatchStockOpsMixin


@log_methods()
class InventoryBatchManager(
    BatchBarcodeMixin,
    BatchReceptionMixin,
    BatchStockOpsMixin,
    BatchQueriesPricingMixin,
):
    """
    إدارة عمليات جدول دفعات المخزون (Inventory_Batches).
    """

    def __init__(self, db_instance):
        from ..stock_movement_log_manager import StockMovementLogManager

        self.db = db_instance
        self.stock_movement_log = StockMovementLogManager(db_instance)


__all__ = ["InventoryBatchManager"]
