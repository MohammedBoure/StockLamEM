# -*- coding: utf-8 -*-
"""ClientActivityWorkspace main widget composing modular mixins."""

import logging
from typing import Any, Dict, List, Optional

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget

from i18n import get_translator
from ui.async_loader import (
    attach_loading_bar,
    cancel_async,
    is_sync_test_mode,
    run_async,
    set_loading,
)
from ._data_and_bons import _ActivityDataBonsMixin
from ._pages_builder import _ActivityPagesBuilderMixin
from ._payments_view import _ActivityPaymentsViewMixin
from ._ui_builder import _ActivityUIBuilderMixin

logger = logging.getLogger(__name__)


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
        self._clients_loaded = False
        self._clients_loading = False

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
        self._loading_bar = attach_loading_bar(self)
        self._setup_shortcuts()
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if self.client_id is not None:
            if is_sync_test_mode():
                self._load_clients_combo()
                self.set_client(self.client_id)
            else:
                QTimer.singleShot(0, self._deferred_initial_load)

    def _deferred_initial_load(self) -> None:
        if not shiboken6.isValid(self):
            return
        if not self._clients_loaded and not self._clients_loading:
            self._load_clients_combo()
        if self.client_id is not None:
            self.refresh_data()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._clients_loaded and not self._clients_loading:
            if is_sync_test_mode():
                self._load_clients_combo()
            else:
                QTimer.singleShot(0, self._deferred_combo_load)

    def _deferred_combo_load(self) -> None:
        if shiboken6.isValid(self) and not self._clients_loaded and not self._clients_loading:
            self._load_clients_combo()

    def set_client(self, client_id: Optional[int]) -> None:
        if client_id is None:
            self.client_id = None
            cancel_async(self, "activity_data")
            set_loading(getattr(self, "_loading_bar", None), False)
            self._clear_view()
            return
        self.client_id = int(client_id)
        idx = self.cbo_client.findData(self.client_id)
        if idx >= 0:
            self.cbo_client.blockSignals(True)
            self.cbo_client.setCurrentIndex(idx)
            if self.cbo_client.lineEdit():
                self.cbo_client.lineEdit().setCursorPosition(0)
            self.cbo_client.blockSignals(False)
        elif not self._clients_loading:
            self._load_clients_combo()
        self.refresh_data()

    def refresh_data(self) -> None:
        if self.client_id is None or not self.client_manager:
            cancel_async(self, "activity_data")
            set_loading(getattr(self, "_loading_bar", None), False)
            self._clear_view()
            return

        cid = int(self.client_id)
        client_mgr = self.client_manager

        def _fetch():
            if hasattr(client_mgr, "get_client_bons_and_payments"):
                return client_mgr.get_client_bons_and_payments(cid) or {}
            return {}

        def _on_success(payload):
            self._payload = payload if isinstance(payload, dict) else {}
            self._all_bons = list(self._payload.get("bons") or [])
            self._all_payments = list(self._payload.get("payments") or [])

            self._update_client_meta()
            self._update_kpi_cards()
            self._update_section_and_filter_counts()
            self._populate_method_filter()
            self._apply_bons_filter()
            self._apply_payments_filter()

        def _on_error(exc):
            logger.error("Failed to load client activity for client_id=%s: %s", cid, exc, exc_info=True)

        run_async(
            self,
            "activity_data",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )
