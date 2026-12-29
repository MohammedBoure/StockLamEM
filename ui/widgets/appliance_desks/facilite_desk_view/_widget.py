# -*- coding: utf-8 -*-

"""Main FaciliteDeskWidget composing UI and action mixins."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget
from database.installment_manager import InstallmentManager
from i18n import get_translator, is_rtl
from ._actions import _FaciliteDeskActionsMixin
from ._ui import _FaciliteDeskUiMixin

class FaciliteDeskWidget(
    _FaciliteDeskUiMixin,
    _FaciliteDeskActionsMixin,
    QWidget,
):
    """Full modern workspace for البيع بالتقسيط (CCP Commercial / Business Cashless)."""

    def __init__(self, data_manager: Any = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.data_manager = data_manager
        self.manager = InstallmentManager(getattr(data_manager, "db", None))
        self._dossiers: List[Dict[str, Any]] = []
        self._selected_dossier: Optional[Dict[str, Any]] = None
        self._selected_installments: List[Dict[str, Any]] = []
        self._status_filter = "ALL"

        self.setObjectName("FaciliteDeskWidget")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        )
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_data()
