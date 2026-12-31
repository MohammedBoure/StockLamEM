# -*- coding: utf-8 -*-
"""Retranslation and responsive viewport layout mixin for BonPaymentsWorkspaceWidget."""

import time

import shiboken6
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QBoxLayout

from i18n import is_rtl, tr
from ui.async_loader import is_sync_test_mode



class _WorkspaceLayoutI18nMixin:
    """Handles retranslate_ui, responsive KPI grid, progressive column hiding, and resize/show hooks."""

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        title_txt = tr(self._title_key) if self._title_key else self._title_text
        subtitle_txt = tr(self._subtitle_key) if self._subtitle_key else self._subtitle_text
        self.lbl_title.setText(title_txt)
        self.lbl_subtitle.setText(subtitle_txt)

        self.btn_refresh.setText(tr("versement.workspace.btn_refresh"))
        self.btn_refresh.setToolTip(tr("versement.workspace.btn_refresh_tip"))

        self.lbl_kpi_count_title.setText(tr("versement.workspace.kpi_count"))
        self.lbl_kpi_total_title.setText(tr("versement.workspace.kpi_total"))
        self.lbl_kpi_paid_title.setText(tr("versement.workspace.kpi_paid"))
        self.lbl_kpi_rem_title.setText(tr("versement.workspace.kpi_rem"))

        self.txt_search.setPlaceholderText(tr("versement.workspace.search_placeholder"))
        if hasattr(self, "cbo_transporter_filter"):
            self.cbo_transporter_filter.blockSignals(True)
            for idx_t in range(self.cbo_transporter_filter.count()):
                val = self.cbo_transporter_filter.itemData(idx_t)
                if val == "__ALL__":
                    self.cbo_transporter_filter.setItemText(idx_t, tr("versement.workspace.filter_all_transporters"))
                elif val == "__NONE__":
                    self.cbo_transporter_filter.setItemText(idx_t, tr("versement.workspace.filter_no_transporter"))
            self.cbo_transporter_filter.blockSignals(False)
        if hasattr(self, "cbo_stock_filter"):
            self.cbo_stock_filter.blockSignals(True)
            _stock_keys = {
                "__ALL__": "desks.caisse.unified.filter_stock_all",
                "PENDING": "desks.caisse.unified.stock_pending",
                "PARTIAL": "desks.caisse.unified.stock_partial_short",
                "DISPATCHED": "desks.caisse.unified.stock_dispatched",
            }
            for idx_s in range(self.cbo_stock_filter.count()):
                val = self.cbo_stock_filter.itemData(idx_s)
                if val in _stock_keys:
                    self.cbo_stock_filter.setItemText(idx_s, tr(_stock_keys[val]))
            self.cbo_stock_filter.blockSignals(False)
        if hasattr(self, "chk_date_filter"):
            self.chk_date_filter.setText(tr("desks.caisse.recent_bons.filter_date_chk"))
            self.lbl_date_from.setText(tr("desks.caisse.recent_bons.filter_date_from"))
            self.lbl_date_to.setText(tr("desks.caisse.recent_bons.filter_date_to"))
            self.btn_reset_filters.setText(tr("versement.workspace.btn_empty_reset"))
        col3_header = (
            tr("versement.workspace.col_transporter")
            if self.bond_type == "BON_LIVRAISON"
            else (tr("desks.caisse.unified.col_stock_delivery") if self.bond_type == "ALL" else tr("versement.workspace.col_invoice"))
        )

        self.bons_table.setHorizontalHeaderLabels(
            [
                tr("versement.workspace.col_bon_num"),
                tr("desks.caisse.unified.col_type"),
                tr("versement.workspace.col_date"),
                tr("versement.workspace.col_client"),
                col3_header,
                tr("versement.workspace.col_total_ttc"),
                tr("versement.workspace.col_paid"),
                tr("versement.workspace.col_rem"),
                tr("versement.workspace.col_status"),
                tr("versement.workspace.col_payments"),
                tr("versement.workspace.col_actions"),
            ]
        )
        for col_idx, align in (
            (5, Qt.AlignRight | Qt.AlignVCenter),
            (6, Qt.AlignRight | Qt.AlignVCenter),
            (7, Qt.AlignRight | Qt.AlignVCenter),
            (8, Qt.AlignCenter),
            (9, Qt.AlignCenter),
            (10, Qt.AlignCenter),
        ):
            hdr_it = self.bons_table.horizontalHeaderItem(col_idx)
            if hdr_it is not None:
                hdr_it.setTextAlignment(align)
        if self.bond_type != "ALL":
            self.bons_table.setColumnHidden(1, True)
        if self.read_only:
            self.bons_table.setColumnHidden(10, True)
        self._refresh_transporter_filter_options()
        self.es_title.setText(tr("versement.workspace.empty_title"))
        self.es_desc.setText(tr("versement.workspace.empty_desc"))
        self.btn_empty_reset.setText(tr("versement.workspace.btn_empty_reset"))
        self.lbl_hints.setText("" if self.read_only else tr("versement.workspace.footer_hints"))
        if self.read_only:
            self.lbl_hints.setVisible(False)

        self._update_kpis()
        self._populate_table()

    def _apply_kpi_grid_layout(self, two_by_two: bool) -> None:
        if self._kpi_is_grid_2x2 is two_by_two:
            return
        self._kpi_is_grid_2x2 = two_by_two
        for card in self._kpi_cards:
            self.kpi_grid.removeWidget(card)
        for col in range(4):
            self.kpi_grid.setColumnStretch(col, 0)
        if two_by_two:
            positions = [(0, 0), (0, 1), (1, 0), (1, 1)]
            for idx, (r, c) in enumerate(positions):
                self.kpi_grid.addWidget(self._kpi_cards[idx], r, c)
            self.kpi_grid.setColumnStretch(0, 1)
            self.kpi_grid.setColumnStretch(1, 1)
        else:
            for idx, card in enumerate(self._kpi_cards):
                self.kpi_grid.addWidget(card, 0, idx)
                self.kpi_grid.setColumnStretch(idx, 1)

    def _apply_responsive_layout(self) -> None:
        """Adapts KPI grid, toolbar wrapping, chrome density, and visible table columns to viewport size."""
        w = self.width()
        h = self.height()
        if w <= 0 or h <= 0:
            return

        compact_h = h < 680
        narrow_w = w < 880

        self._root_layout.setContentsMargins(
            10 if narrow_w else 16,
            8 if compact_h else 14,
            10 if narrow_w else 16,
            8 if compact_h else 14,
        )
        self._root_layout.setSpacing(8 if (compact_h or narrow_w) else 10)
        self._hdr_lay.setContentsMargins(
            12 if narrow_w else 14,
            7 if compact_h else 10,
            12 if narrow_w else 14,
            7 if compact_h else 10,
        )
        self.lbl_subtitle.setVisible(not (compact_h or narrow_w))
        self.lbl_hints.setVisible(w >= 1120)

        card_h = 58 if compact_h else 72
        for card in self._kpi_cards:
            card.setFixedHeight(card_h)

        self._apply_kpi_grid_layout(two_by_two=(w < 860))
        self._tb_lay.setDirection(QBoxLayout.TopToBottom if w < 900 else QBoxLayout.LeftToRight)

        self._adjust_table_columns()

    def _adjust_table_columns(self) -> None:
        """Prioritizes full visibility of Client Name (col 2) by hiding secondary columns when space is tight."""
        if not hasattr(self, "bons_table") or self.bons_table is None:
            return
        vp_w = self.bons_table.viewport().width()
        if vp_w <= 0:
            return

        # Progressive disclosure of secondary columns so Client Name (col 3) always has generous width
        hide_order = [9, 2, 6, 5] if self.bond_type in ("BON_LIVRAISON", "ALL") else [4, 9, 2, 6, 5]
        if self.bond_type == "BON_LIVRAISON":
            self.bons_table.setColumnHidden(4, False)
        elif self.bond_type == "ALL":
            self.bons_table.setColumnHidden(4, vp_w < 1180)  # Stock / Livraison
        else:
            self.bons_table.setColumnHidden(4, vp_w < 1380)  # Facture
        self.bons_table.setColumnHidden(9, vp_w < 1300)  # Paiements
        self.bons_table.setColumnHidden(2, vp_w < 1200)  # Date
        self.bons_table.setColumnHidden(6, vp_w < 1120)  # Payé
        self.bons_table.setColumnHidden(5, vp_w < 940)   # Total TTC (Reste remains visible)

        min_client_w = 220 if vp_w < 1080 else 260
        for sec_col in hide_order:
            other_w = sum(
                self.bons_table.columnWidth(c)
                for c in range(self.bons_table.columnCount())
                if c != 3 and not self.bons_table.isColumnHidden(c)
            )
            if vp_w - other_w >= min_client_w:
                break
            self.bons_table.setColumnHidden(sec_col, True)

        other_w = sum(
            self.bons_table.columnWidth(c)
            for c in range(self.bons_table.columnCount())
            if c != 3 and not self.bons_table.isColumnHidden(c)
        )
        # Ensure Client column is at least as wide as its content or min_client_w
        content_w = max(min_client_w, self.bons_table.sizeHintForColumn(3) + 16)
        target_client_w = max(content_w, vp_w - other_w)
        if self.bons_table.columnWidth(3) != target_client_w:
            self.bons_table.setColumnWidth(3, target_client_w)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is getattr(self, "bons_table", None) and event.type() == QEvent.Resize:
            self._adjust_table_columns()
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_responsive_layout()
        if (time.monotonic() - getattr(self, "_last_refresh_monotonic", 0.0)) >= 1.5:
            if is_sync_test_mode():
                self.refresh_bons()
            else:
                def _deferred_refresh():
                    if shiboken6.isValid(self):
                        self.refresh_bons()
                QTimer.singleShot(0, _deferred_refresh)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive_layout()
