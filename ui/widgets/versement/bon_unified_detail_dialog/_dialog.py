# -*- coding: utf-8 -*-
"""BonUnifiedDetailDialog main class composing modular mixins."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QWidget

from i18n import get_translator, is_rtl
from ..bon_payments_dialogs import _resolve_bonds_manager
from ._actions import _UnifiedBonActionsMixin
from ._header_and_i18n import _UnifiedBonHeaderI18nMixin
from ._money_and_history import _UnifiedBonMoneyHistoryMixin
from ._products_editor import _UnifiedBonProductsEditorMixin
from ._state import _UnifiedBonStateMixin
from ._ui_builder import _UnifiedBonUIBuilderMixin


class BonUnifiedDetailDialog(
    _UnifiedBonStateMixin,
    _UnifiedBonUIBuilderMixin,
    _UnifiedBonHeaderI18nMixin,
    _UnifiedBonProductsEditorMixin,
    _UnifiedBonMoneyHistoryMixin,
    _UnifiedBonActionsMixin,
    QDialog,
):
    """Unified 3-Tab Card for any Bon (Order, Caisse, Dispatch, Money, History)."""

    def __init__(
        self,
        data_manager: Any,
        bon_data: Dict[str, Any],
        current_user: Optional[Dict[str, Any]] = None,
        read_only: bool = False,
        initial_tab: int = 0,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._bonds_mgr = _resolve_bonds_manager(data_manager)
        self.bon_data = dict(bon_data or {})
        self.current_user = current_user or (getattr(data_manager, "current_user", None) or {})
        self.order_id = int(self.bon_data.get("Order_ID") or 0)
        self.read_only = bool(read_only)
        self._initial_tab = max(0, min(2, int(initial_tab)))
        self.has_changes = False
        self.was_deleted = False

        self._order_full: Dict[str, Any] = {}
        self._pay_summary: Dict[str, Any] = {}
        self._payments: List[Dict[str, Any]] = []
        self._history_rows: List[Dict[str, Any]] = []
        self._catalog_items: List[Dict[str, Any]] = []
        self._filtered_catalog: List[Dict[str, Any]] = []
        self._bon_lines: List[Dict[str, Any]] = []
        self._clients_list: List[Dict[str, Any]] = []

        self._total_paid = 0.0
        self._ord_num = str(self.bon_data.get("Order_Number") or f"#{self.order_id}")

        self.setModal(True)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowFlags(
            self.windowFlags()
            | Qt.Window
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )
        from PySide6.QtWidgets import QApplication
        _scr = QApplication.primaryScreen()
        _ref_w, _ref_h = 1240, 660
        if self.parent() is not None and hasattr(self.parent(), "window"):
            _pw = self.parent().window()
            if _pw is not None and _pw.width() >= 900 and _pw.height() >= 580:
                _ref_w = min(_ref_w, max(900, _pw.width() - 40))
                _ref_h = min(_ref_h, max(540, _pw.height() - 40))
        if _scr is not None:
            _ag = _scr.availableGeometry()
            _w = min(_ag.width() - 24, _ref_w)
            _h = min(_ag.height() - 32, _ref_h)
            self.setGeometry(
                _ag.x() + (_ag.width() - _w) // 2,
                _ag.y() + (_ag.height() - _h) // 2,
                _w,
                _h,
            )
        else:
            self.resize(_ref_w, _ref_h)
        self.setMinimumSize(760, 480)

        self._load_catalog_and_clients()
        self._init_ui()
        self._reload_bon_state()
        self.tabs.setCurrentIndex(self._initial_tab)
        self.retranslate_ui()
        self.setUpdatesEnabled(False)
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.updatesEnabled():
            if self.layout() is not None:
                self.layout().activate()
            self.setUpdatesEnabled(True)
            self.repaint()
