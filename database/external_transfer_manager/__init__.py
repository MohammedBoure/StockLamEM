# database/external_transfer_manager/__init__.py
"""
External Transfer Manager package.
Organizes external transfer workflows into headers, details/FIFO, outbound sync, and returns.
"""

from ..stock_movement_log_manager import StockMovementLogManager
from ..system_logger import log_methods
from ._details import TransferDetailsMixin
from ._headers import TransferHeadersMixin
from ._outbound import TransferOutboundMixin
from ._returns import TransferReturnsMixin


@log_methods()
class ExternalTransferManager(
    TransferHeadersMixin,
    TransferDetailsMixin,
    TransferOutboundMixin,
    TransferReturnsMixin,
):
    _transfer_schema_checked = False
    """
    إدارة عمليات التحويل الخارجي للمنتجات (بيع، تبرع، تبادل).
    """

    def __init__(self, db_instance):
        self.db = db_instance
        self.movement_manager = StockMovementLogManager(db_instance)


__all__ = ["ExternalTransferManager"]
