# -*- coding: utf-8 -*-
"""TreasuryTab main widget composing modular mixins."""

from typing import Any, Dict, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QPushButton, QWidget

from i18n import get_translator
from ..treasury_dialogs import PAYMENT_METHOD_TILES, _resolve_treasury_manager
from ._actions import _TreasuryActionsMixin
from ._filters_and_layout import _TreasuryFiltersLayoutMixin
from ._rendering import _TreasuryRenderingMixin
from ._ui_builder import _TreasuryUIBuilderMixin


class TreasuryTab(
    _TreasuryUIBuilderMixin,
    _TreasuryFiltersLayoutMixin,
    _TreasuryRenderingMixin,
    _TreasuryActionsMixin,
    QWidget,
):
    """Main Trésorerie page for live multi-method balances, full journal, and Entrée/Sortie."""

    movementRecorded = Signal()
    accountsUpdated = Signal()

    def __init__(
        self,
        data_manager: Any = None,
        current_user: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or (getattr(data_manager, "current_user", None) or {})
        self._treasury_mgr = _resolve_treasury_manager(data_manager)

        self._snapshot: Dict[str, Any] = {
            "total_balance": 0.0,
            "balances_by_method": {m: 0.0 for m, _, _ in PAYMENT_METHOD_TILES},
            "balances_by_account": {m: 0.0 for m, _, _ in PAYMENT_METHOD_TILES},
            "accounts": [],
            "method_summaries": [],
            "account_summaries": [],
            "movements": [],
            "total_count": 0,
            "filtered_count": 0,
            "period_in": 0.0,
            "period_out": 0.0,
            "period_net": 0.0,
        }
        self._account_pills_group = QButtonGroup(self)
        self._account_pills_group.setExclusive(True)
        self._account_pill_buttons: Dict[str, QPushButton] = {}
        self._active_direction = "ALL"
        self._active_method = "ALL"

        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_data()
