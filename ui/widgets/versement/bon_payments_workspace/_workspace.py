# -*- coding: utf-8 -*-
"""BonPaymentsWorkspaceWidget main class composing modular mixins."""

import time
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QWidget

from i18n import get_translator
from ui.async_loader import attach_loading_bar, is_sync_test_mode
from ..bon_payments_dialogs import _resolve_bonds_manager
from ._actions import _WorkspaceActionsMixin
from ._data_and_filters import _WorkspaceDataFiltersMixin
from ._layout_and_i18n import _WorkspaceLayoutI18nMixin
from ._table_renderer import _WorkspaceTableRendererMixin
from ._ui_builder import _WorkspaceUIBuilderMixin


class BonPaymentsWorkspaceWidget(
    _WorkspaceUIBuilderMixin,
    _WorkspaceLayoutI18nMixin,
    _WorkspaceDataFiltersMixin,
    _WorkspaceTableRendererMixin,
    _WorkspaceActionsMixin,
    QWidget,
):
    """
    Organized Bon payment management workspace:
    - Summary metrics strip (Bons count, Total TTC, Total Paid, Remaining Due)
    - Fast live search + status chips (Tous / Reste à payer / Soldés)
    - Structured QTableWidget listing all bons with direct '+ Versement' & 'Modifier'
      buttons on every row.
    """

    paymentUpdated = Signal(int)

    def __init__(
        self,
        data_manager: Any = None,
        current_user: Optional[Dict[str, Any]] = None,
        bond_type: str = "BON_VERSEMENT",
        title: str = "Gestion des Bons de Versement",
        subtitle: str = "Suivi des bons de versement, ajout et modification directe des paiements",
        icon_name: str = "kpi_wallet",
        add_button_text: str = "Versement",
        add_dialog_title: str = "Ajouter un Versement",
        manage_dialog_title: str = "Gérer les Versements du Bon",
        title_key: Optional[str] = None,
        subtitle_key: Optional[str] = None,
        add_button_key: Optional[str] = None,
        add_dialog_title_key: Optional[str] = None,
        manage_dialog_title_key: Optional[str] = None,
        read_only: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or {}
        self.bond_type = (bond_type or "BON_VERSEMENT").strip().upper()
        self.read_only = bool(read_only)
        self._title_text = title
        self._subtitle_text = subtitle
        self._icon_name = icon_name
        self._add_button_text = add_button_text
        self._add_dialog_title = add_dialog_title
        self._manage_dialog_title = manage_dialog_title
        self._title_key = title_key
        self._subtitle_key = subtitle_key
        self._add_button_key = add_button_key
        self._add_dialog_title_key = add_dialog_title_key
        self._manage_dialog_title_key = manage_dialog_title_key

        self._bonds_mgr = _resolve_bonds_manager(data_manager)
        self._all_bons: List[Dict[str, Any]] = []
        self._filtered_bons: List[Dict[str, Any]] = []
        self._active_status_filter = "ALL"
        self._last_refresh_monotonic = 0.0
        self._last_sync_sig: Optional[str] = None
        self._loading_bar = None

        self._init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self.refresh_bons()
        else:
            self._last_refresh_monotonic = time.monotonic()
            QTimer.singleShot(0, self.refresh_bons)

        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(8_000)
        self._sync_timer.timeout.connect(self._poll_sync_updates)
        self._sync_timer.start()
