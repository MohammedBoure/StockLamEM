# -*- coding: utf-8 -*-
"""
Unified read-only Bons Hub workspace grouping Versement, Paiement Livraison,
and Crédit as tabs for consultation and full filtering.
All write/mutation operations are centralized in Bureaux -> Caisse.
"""

from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTabWidget, QVBoxLayout, QWidget

from i18n import get_translator, is_rtl, tr
from ui.icons import get_duotone_icon
from ui.widgets.credit import CreditTab
from ui.widgets.paiement_livraison import PaiementLivraisonTab
from ui.widgets.versement import VersementTab


class BonsHubTab(QWidget):
    """Unified sidebar 'Bons' page containing Versement, Paiement Livraison, and Crédit as read-only tabs."""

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

        self.tabs = QTabWidget()
        self.tabs.setObjectName("BonsHubTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setStyleSheet(
            """
            QTabWidget#BonsHubTabs::pane {
                border: none;
                background-color: #F8FAFC;
            }
            QTabWidget#BonsHubTabs > QTabBar::tab {
                background-color: #FFFFFF;
                color: #475569;
                border: 1px solid #E2E8F0;
                border-bottom: none;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                padding: 9px 18px;
                margin-right: 4px;
                font-size: 13px;
                font-weight: 700;
            }
            QTabWidget#BonsHubTabs > QTabBar::tab:selected {
                background-color: #0E7471;
                color: #FFFFFF;
                border-color: #0E7471;
            }
            QTabWidget#BonsHubTabs > QTabBar::tab:hover:!selected {
                background-color: #F0FDFA;
                color: #0E7471;
            }
            """
        )

        self.versement_tab = VersementTab(
            self.data_manager,
            current_user=self.current_user,
            read_only=True,
            parent=self,
        )
        self.paiement_livraison_tab = PaiementLivraisonTab(
            self.data_manager,
            current_user=self.current_user,
            read_only=True,
            parent=self,
        )
        self.credit_tab = CreditTab(
            self.data_manager,
            current_user=self.current_user,
            read_only=True,
            parent=self,
        )

        self.tabs.addTab(self.versement_tab, get_duotone_icon("kpi_wallet", 16), tr("nav.versement"))
        self.tabs.addTab(self.paiement_livraison_tab, get_duotone_icon("truck_delivery", 16), tr("nav.paiement_livraison"))
        self.tabs.addTab(self.credit_tab, get_duotone_icon("shield_admin", 16), tr("nav.credit"))
        self.tabs.currentChanged.connect(self._on_tab_changed)

        layout.addWidget(self.tabs)

    def _on_tab_changed(self, index: int) -> None:
        w = self.tabs.widget(index)
        if w is not None and hasattr(w, "refresh_bons"):
            w.refresh_bons()

    def select_tab_by_key(self, key: str) -> None:
        key_l = str(key or "").strip().lower()
        target = {
            "versement": self.versement_tab,
            "paiement_livraison": self.paiement_livraison_tab,
            "livraison": self.paiement_livraison_tab,
            "credit": self.credit_tab,
        }.get(key_l)
        if target is not None:
            idx = self.tabs.indexOf(target)
            if idx >= 0:
                self.tabs.setCurrentIndex(idx)

    def refresh_data(self) -> None:
        cur = self.tabs.currentWidget()
        if cur is not None and hasattr(cur, "refresh_bons"):
            cur.refresh_bons()

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        idx_v = self.tabs.indexOf(self.versement_tab)
        if idx_v >= 0:
            self.tabs.setTabText(idx_v, tr("nav.versement"))
        idx_pl = self.tabs.indexOf(self.paiement_livraison_tab)
        if idx_pl >= 0:
            self.tabs.setTabText(idx_pl, tr("nav.paiement_livraison"))
        idx_cr = self.tabs.indexOf(self.credit_tab)
        if idx_cr >= 0:
            self.tabs.setTabText(idx_cr, tr("nav.credit"))
