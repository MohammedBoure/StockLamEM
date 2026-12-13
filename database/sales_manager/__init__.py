# database/sales_manager/__init__.py
"""
Sales Manager package.
Splits sales workflow into schema/helpers, wholesale documents, and sales/profit queries.
"""

from ..stock_movement_log_manager import StockMovementLogManager
from ..system_logger import log_methods
from ._queries import SalesQueriesMixin
from ._schema_helpers import SalesSchemaHelpersMixin
from ._wholesale import SalesWholesaleMixin


@log_methods()
class SalesManager(
    SalesSchemaHelpersMixin,
    SalesWholesaleMixin,
    SalesQueriesMixin,
):
    """إدارة فواتير المبيعات وتفاصيلها (Sales Invoices & Details)."""

    def __init__(self, db_instance):
        self.db = db_instance
        self.stock_movement_log = StockMovementLogManager(db_instance)
        self._ensure_sales_pos_schema()


__all__ = ["SalesManager"]
