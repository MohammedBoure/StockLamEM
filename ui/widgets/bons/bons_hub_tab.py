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
from PySide6.QtWidgets import QHeaderView, QVBoxLayout, QWidget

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
        self._configure_hub_table()
        layout.addWidget(self.workspace)

    def _configure_hub_table(self) -> None:
        """Keep all 10 read-only ledger columns visible/scrollable at 1300x700 (no silent hiding)."""
        ws = self.workspace
        for d_edit in (getattr(ws, "date_from", None), getattr(ws, "date_to", None)):
            if d_edit is not None:
                d_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
                d_edit.setDisplayFormat("yyyy-MM-dd")
                d_edit.setMinimumWidth(132)
        if hasattr(ws, "chk_date_filter"):
            ws.chk_date_filter.toggled.connect(self._sync_date_tooltips)
        self._sync_date_tooltips()

        tbl = getattr(ws, "bons_table", None)
        if tbl is None:
            return
        hdr = tbl.horizontalHeader()
        hdr.setMinimumSectionSize(52)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)  # N° Bon
        hdr.setSectionResizeMode(1, QHeaderView.Fixed)             # Type
        tbl.setColumnWidth(1, 56)
        hdr.setSectionResizeMode(2, QHeaderView.Interactive)       # Date
        tbl.setColumnWidth(2, 118)
        hdr.setSectionResizeMode(3, QHeaderView.Interactive)       # Client
        tbl.setColumnWidth(3, 145)
        hdr.setSectionResizeMode(4, QHeaderView.Interactive)       # Stock / Delivery
        tbl.setColumnWidth(4, 122)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)  # Total TTC
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)  # Paid
        hdr.setSectionResizeMode(7, QHeaderView.ResizeToContents)  # Remaining
        hdr.setSectionResizeMode(8, QHeaderView.Fixed)             # Status
        tbl.setColumnWidth(8, 96)
        hdr.setSectionResizeMode(9, QHeaderView.Fixed)             # Payments count
        tbl.setColumnWidth(9, 74)
        tbl.setColumnHidden(10, True)  # Actions hidden in read-only hub

        ws._adjust_table_columns = self._adjust_hub_columns
        self._adjust_hub_columns()

    def _adjust_hub_columns(self) -> None:
        """Keep all 10 data columns visible and expand Client column to fill spare viewport width."""
        tbl = getattr(self.workspace, "bons_table", None)
        if tbl is None:
            return
        for col in range(10):
            if tbl.isColumnHidden(col):
                tbl.setColumnHidden(col, False)
        tbl.setColumnHidden(10, True)
        vp_w = tbl.viewport().width()
        if vp_w <= 0:
            return
        other_w = sum(tbl.columnWidth(c) for c in range(10) if c != 3)
        target_client_w = max(145, vp_w - other_w - 2)
        if tbl.columnWidth(3) != target_client_w:
            tbl.setColumnWidth(3, target_client_w)

    def _sync_date_tooltips(self) -> None:
        ws = self.workspace
        chk = getattr(ws, "chk_date_filter", None)
        enabled = bool(chk.isChecked()) if chk is not None else False
        tip = "" if enabled else (
            "فعّل خيار التصفية بالتاريخ لتعديل هذه الفترة"
            if is_rtl()
            else "Cochez le filtre par date pour activer cette plage"
        )
        for d_edit in (getattr(ws, "date_from", None), getattr(ws, "date_to", None)):
            if d_edit is not None:
                d_edit.setToolTip(tip)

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
        self._sync_date_tooltips()
        self._adjust_hub_columns()
