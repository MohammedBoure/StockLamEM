# -*- coding: utf-8 -*-
"""ClientActivityWorkspace main widget composing modular mixins."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from i18n import get_translator
from ._data_and_bons import _ActivityDataBonsMixin
from ._pages_builder import _ActivityPagesBuilderMixin
from ._payments_view import _ActivityPaymentsViewMixin
from ._ui_builder import _ActivityUIBuilderMixin


class ClientActivityWorkspace(
    _ActivityUIBuilderMixin,
    _ActivityPagesBuilderMixin,
    _ActivityDataBonsMixin,
    _ActivityPaymentsViewMixin,
    QWidget,
):
    """
    Professional 360-degree client view inside ClientsTab showing:
    - All Bons (Current/Active, Past/Completed, Cancelled)
    - Products inside each Bon (with ordered/dispatched quantities, prices, refs, serials)
    - Complete Payments History & Payment Statuses across all sources
    """

    def __init__(self, data_manager: Any, client_id: Optional[int] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.client_manager = getattr(data_manager, "clients", None)
        self.client_id: Optional[int] = int(client_id) if client_id is not None else None

        self._payload: Dict[str, Any] = {}
        self._all_bons: List[Dict[str, Any]] = []
        self._filtered_bons: List[Dict[str, Any]] = []
        self._all_payments: List[Dict[str, Any]] = []
        self._filtered_payments: List[Dict[str, Any]] = []
        self._selected_bon_key: Optional[str] = None

        self._bon_scope_filter = "ALL"
        self._pay_status_filter = "ALL"
        self._initialized = False

        self.setObjectName("ClientActivityWorkspace")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("""
            QWidget#ClientActivityWorkspace {
                background-color: #F8FAFC;
            }
            QWidget#ClientActivityWorkspace QSplitter::handle {
                background-color: transparent;
            }
            QWidget#ClientActivityWorkspace QSplitter::handle:hover {
                background-color: #CBD5E1;
                border-radius: 2px;
            }
        """)
        self._init_ui()
        self._setup_shortcuts()
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._load_clients_combo()
        if self.client_id is not None:
            self.set_client(self.client_id)

    def set_client(self, client_id: Optional[int]) -> None:
        if client_id is None:
            self.client_id = None
            self._clear_view()
            return
        self.client_id = int(client_id)
        idx = self.cbo_client.findData(self.client_id)
        if idx < 0:
            self._load_clients_combo()
            idx = self.cbo_client.findData(self.client_id)
        if idx >= 0:
            self.cbo_client.blockSignals(True)
            self.cbo_client.setCurrentIndex(idx)
            if self.cbo_client.lineEdit():
                self.cbo_client.lineEdit().setCursorPosition(0)
            self.cbo_client.blockSignals(False)
        self.refresh_data()

    def refresh_data(self) -> None:
        if self.client_id is None or not self.client_manager:
            self._clear_view()
            return

        if hasattr(self.client_manager, "get_client_bons_and_payments"):
            self._payload = self.client_manager.get_client_bons_and_payments(self.client_id) or {}
        else:
            self._payload = {}

        self._all_bons = list(self._payload.get("bons") or [])
        self._all_payments = list(self._payload.get("payments") or [])

        self._update_client_meta()
        self._update_kpi_cards()
        self._update_section_and_filter_counts()
        self._populate_method_filter()
        self._apply_bons_filter()
        self._apply_payments_filter()
