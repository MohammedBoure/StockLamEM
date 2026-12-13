# database/client_manager/__init__.py

from ..system_logger import log_methods
from ._activity import ClientActivityMixin
from ._balances import ClientBalancesMixin
from ._crud import ClientCrudMixin, generate_unique_client_code
from ._debts import ClientDebtsMixin
from ._ledger import ClientLedgerMixin


@log_methods()
class ClientManager(
    ClientCrudMixin,
    ClientBalancesMixin,
    ClientLedgerMixin,
    ClientDebtsMixin,
    ClientActivityMixin,
):
    """إدارة عمليات جدول العملاء (Clients) — الإدارة، الأرصدة، الكشف، الديون ونشاط الوصلات."""

    def __init__(self, db_instance):
        self.db = db_instance


__all__ = ["ClientManager", "generate_unique_client_code"]
