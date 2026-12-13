# database/reception_log_manager/__init__.py
"""
Reception Log Manager package.
Splits warehouse reception logic into helpers/schema, headers, lines, and queries.
"""

from ..stock_movement_log_manager import StockMovementLogManager
from ..system_logger import log_methods
from ._headers import ReceptionHeadersMixin
from ._helpers import ReceptionHelpersMixin
from ._lines import ReceptionLinesMixin
from ._queries import ReceptionQueriesMixin


@log_methods()
class ReceptionLogManager(
    ReceptionHelpersMixin,
    ReceptionHeadersMixin,
    ReceptionLinesMixin,
    ReceptionQueriesMixin,
):
    """
    إدارة عمليات جدول سجلات الاستلام (Reception_Log) وعمليات الاستلام المخزني.
    """

    def __init__(self, db_instance):
        self.db = db_instance
        self.stock_movement_log = StockMovementLogManager(db_instance)


__all__ = ["ReceptionLogManager"]
