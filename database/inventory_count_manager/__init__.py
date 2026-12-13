# database/inventory_count_manager/__init__.py
"""
Inventory Count Manager package.
Organizes physical count workflows into base helpers/schema, sessions, and counting/apply/export.
"""

from ..stock_movement_log_manager import StockMovementLogManager
from ..system_logger import log_methods
from ._base import CountBaseMixin
from ._counting import CountCountingAndApplyMixin
from ._sessions import CountSessionsMixin


@log_methods()
class InventoryCountManager(
    CountBaseMixin,
    CountSessionsMixin,
    CountCountingAndApplyMixin,
):
    """Manage physical inventory count sessions, scans, review, and application."""

    _schema_checked = False

    def __init__(self, db_instance):
        self.db = db_instance
        self.stock_movement_log = StockMovementLogManager(db_instance)
        self._ensure_schema()


__all__ = ["InventoryCountManager"]
