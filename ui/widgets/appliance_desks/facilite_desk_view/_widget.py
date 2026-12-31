# -*- coding: utf-8 -*-

"""Main FaciliteDeskWidget composing UI and action mixins."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget
from database.installment_manager import InstallmentManager
from i18n import get_translator, is_rtl
from ui.async_loader import attach_loading_bar, is_sync_test_mode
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
        self._manager: Optional[InstallmentManager] = None
        self._dossiers: List[Dict[str, Any]] = []
        self._selected_dossier: Optional[Dict[str, Any]] = None
        self._selected_installments: List[Dict[str, Any]] = []
        self._status_filter = "ALL"
        self._loading_bar = None

        self.setObjectName("FaciliteDeskWidget")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        )
        self._init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self.refresh_data()
        else:
            QTimer.singleShot(0, self.refresh_data)

    @property
    def manager(self) -> InstallmentManager:
        """Lazily initialize InstallmentManager so DDL checks never block __init__ on the UI thread."""
        if self._manager is None:
            self._manager = InstallmentManager(getattr(self.data_manager, "db", None))
        return self._manager

    @manager.setter
    def manager(self, value: Optional[InstallmentManager]) -> None:
        self._manager = value
