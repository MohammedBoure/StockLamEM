# -*- coding: utf-8 -*-
"""
Unified Read-Only Bons Hub (`BonsHubTab`)
Presents a single consolidated, filterable Bons Ledger for consultation
(replacing legacy 3-tab separation of Versement / Paiement Livraison / Crédit).
Double-click opens the read-only Unified Bon Card with full event history.
All write/mutation operations remain centralized in Bureaux -> Caisse.
"""

from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from i18n import get_translator, is_rtl, tr
from ui.widgets.versement.bon_payments_workspace import BonPaymentsWorkspaceWidget


class BonsHubTab(QWidget):
    """Unified sidebar 'Bons' page showing a single read-only ledger with full filters."""

    def __init__(
        self,
        data_manager: Any = None,
        current_user: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or {}
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        self.setObjectName("BonsHubTab")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.workspace = BonPaymentsWorkspaceWidget(
            data_manager=self.data_manager,
            bond_type="ALL",
            title_key="desks.caisse.unified.bons_hub_title",
            subtitle_key="desks.caisse.unified.bons_hub_subtitle",
            add_dialog_title_key="versement.add_dialog_title",
            manage_dialog_title_key="versement.manage_dialog_title",
            current_user=self.current_user,
            read_only=True,
            parent=self,
        )
        layout.addWidget(self.workspace)

    def select_tab_by_key(self, key: str) -> None:
        """Backward-compatible helper preserving legacy navigation hooks."""
        self.refresh_data()

    def refresh_data(self) -> None:
        if hasattr(self.workspace, "refresh_bons"):
            self.workspace.refresh_bons()

    def retranslate_ui(self) -> None:
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        if hasattr(self.workspace, "retranslate_ui"):
            self.workspace.retranslate_ui()
