# -*- coding: utf-8 -*-
"""Localization, responsive layout, and filter controls mixin for TreasuryTab."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, QEvent, QObject, QSize, Qt

from i18n import is_rtl, tr
from ui.async_loader import is_sync_test_mode
from ui.formatting import format_money_ltr
from ui.icons import get_duotone_icon
from ui.widgets.payment_account_selector import format_account_label



class _TreasuryFiltersLayoutMixin:
    """Handles retranslate_ui, responsive KPI grid/columns, period/direction/method/account filters."""

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_title.setText(tr("treasury.title"))
        self.lbl_subtitle.setText(tr("treasury.subtitle"))

        self.btn_entry.setText(tr("treasury.btn_entry"))
        self.btn_entry.setToolTip(tr("treasury.btn_entry_tip"))
        self.btn_exit.setText(tr("treasury.btn_exit"))
        self.btn_exit.setToolTip(tr("treasury.btn_exit_tip"))
        self.btn_transfer.setText(tr("treasury.btn_transfer"))
        self.btn_transfer.setToolTip(tr("treasury.btn_transfer_tip"))
        self.btn_accounts.setText(tr("treasury.btn_accounts"))
        self.btn_accounts.setToolTip(tr("treasury.btn_accounts_tip"))
        self.btn_export.setText(tr("treasury.btn_export"))
        self.btn_export.setToolTip(tr("treasury.btn_export_tip"))
        self.btn_refresh.setText(tr("treasury.btn_refresh"))
        self.btn_refresh.setToolTip(tr("treasury.btn_refresh_tip"))

        self.lbl_bal_total_title.setText(tr("treasury.card_total"))
        self.lbl_bal_cash_title.setText(tr("treasury.card_cash"))
        self.lbl_bal_baridimob_title.setText(tr("treasury.card_baridimob"))
        self.lbl_bal_tpe_title.setText(tr("treasury.card_tpe"))
        self.lbl_bal_ccp_title.setText(tr("treasury.card_ccp"))

        j_idx = self.tabs.indexOf(self.page_journal)
        if j_idx >= 0:
            self.tabs.setTabText(j_idx, tr("treasury.tab_journal"))
        s_idx = self.tabs.indexOf(self.page_summary)
        if s_idx >= 0:
            self.tabs.setTabText(s_idx, tr("treasury.tab_summary"))

        self.txt_search.setPlaceholderText(tr("treasury.search_placeholder"))
        period_keys = [
            "treasury.period_all",
            "treasury.period_today",
            "treasury.period_week",
            "treasury.period_month",
            "treasury.period_custom",
        ]
        for i, k in enumerate(period_keys):
            if i < self.cbo_period.count():
                self.cbo_period.setItemText(i, tr(k))
        self.lbl_from.setText(tr("treasury.lbl_from"))
        self.lbl_to.setText(tr("treasury.lbl_to"))

        self.btn_dir_all.setText(tr("treasury.dir_all"))
        self.btn_dir_in.setText(tr("treasury.dir_in"))
        self.btn_dir_out.setText(tr("treasury.dir_out"))
        self.btn_dir_trf.setText(tr("treasury.dir_trf"))

        for code, key in (
            ("ALL", "treasury.method_all"),
            ("Cash", "treasury.method_Cash"),
            ("BaridiMob", "treasury.method_BaridiMob"),
            ("TPE", "treasury.method_TPE"),
            ("CCP", "treasury.method_CCP"),
        ):
            if code in self.method_filter_buttons:
                self.method_filter_buttons[code].setText(tr(key))

        if hasattr(self, "cbo_account_filter") and self.cbo_account_filter.count() > 0:
            self.cbo_account_filter.blockSignals(True)
            for idx_acc in range(self.cbo_account_filter.count()):
                if self.cbo_account_filter.itemData(idx_acc) == "ALL":
                    self.cbo_account_filter.setItemText(idx_acc, tr("treasury.account_filter_all"))
            self.cbo_account_filter.blockSignals(False)

        self.table.setHorizontalHeaderLabels(
            [
                tr("treasury.col_dt"),
                tr("treasury.col_ref"),
                tr("treasury.col_dir"),
                tr("treasury.col_mode"),
                tr("treasury.col_cat"),
                tr("treasury.col_motif"),
                tr("treasury.col_amount"),
                tr("treasury.col_balance"),
                tr("treasury.col_operator"),
                tr("treasury.col_actions"),
            ]
        )
        self.es_title.setText(tr("treasury.empty_title"))
        self.es_desc.setText(tr("treasury.empty_desc"))
        self.btn_empty_reset.setText(tr("treasury.btn_empty_reset"))
        self.lbl_hints.setText(tr("treasury.footer_hints"))

        self.summary_table.setHorizontalHeaderLabels(
            [
                tr("treasury.sum_col_mode"),
                tr("treasury.sum_col_balance"),
                tr("treasury.sum_col_today_in"),
                tr("treasury.sum_col_today_out"),
                tr("treasury.sum_col_month_in"),
                tr("treasury.sum_col_month_out"),
                tr("treasury.sum_col_count"),
                tr("treasury.sum_col_ops"),
            ]
        )

        self._render_kpis()
        self._render_journal_table()
        self._summary_dirty = True
        if is_sync_test_mode() or (
            hasattr(self, "tabs") and self.tabs.currentWidget() is getattr(self, "page_summary", None)
        ):
            self._render_summary_table()

    def _apply_kpi_grid(self, compact: bool) -> None:
        if self._kpi_compact_grid is compact:
            return
        self._kpi_compact_grid = compact
        for card in self._kpi_cards:
            self.kpi_grid.removeWidget(card)
        for col in range(5):
            self.kpi_grid.setColumnStretch(col, 0)
        if compact:
            positions = [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1)]
            for idx, (r, c) in enumerate(positions):
                self.kpi_grid.addWidget(self._kpi_cards[idx], r, c)
            for col in range(3):
                self.kpi_grid.setColumnStretch(col, 1)
        else:
            for idx, card in enumerate(self._kpi_cards):
                self.kpi_grid.addWidget(card, 0, idx)
                self.kpi_grid.setColumnStretch(idx, 1)

    def _apply_responsive_layout(self) -> None:
        w = self.width()
        h = self.height()
        if w <= 0 or h <= 0:
            return
        compact_h = h < 680
        narrow_w = w < 1020
        self._apply_kpi_grid(compact=narrow_w)
        self.lbl_subtitle.setVisible(not (compact_h or narrow_w))
        self.lbl_hints.setVisible(w >= 1100)
        for card in self._kpi_cards:
            card.setFixedHeight(62 if compact_h else 74)
        self._adjust_table_columns()

    def _adjust_table_columns(self) -> None:
        if not hasattr(self, "table") or self.table is None:
            return
        vp_w = self.table.viewport().width()
        if vp_w <= 0:
            return
        self.table.setColumnHidden(8, vp_w < 1180)  # Opérateur
        self.table.setColumnHidden(4, vp_w < 1020)  # Origine / Catégorie
        self.table.setColumnHidden(1, vp_w < 860)   # Référence
        other_w = sum(
            self.table.columnWidth(c)
            for c in range(self.table.columnCount())
            if c != 5 and not self.table.isColumnHidden(c)
        )
        target_reason_w = max(125, vp_w - other_w - 4)
        if self.table.columnWidth(5) != target_reason_w:
            self.table.setColumnWidth(5, target_reason_w)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is getattr(self, "table", None) and event.type() == QEvent.Resize:
            self._adjust_table_columns()
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_responsive_layout()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive_layout()

    def _active_date_range(self) -> tuple[Optional[str], Optional[str]]:
        mode = str(self.cbo_period.currentData() or "ALL")
        today = QDate.currentDate()
        if mode == "TODAY":
            d = today.toString("yyyy-MM-dd")
            return d, d
        if mode == "WEEK":
            return today.addDays(-6).toString("yyyy-MM-dd"), today.toString("yyyy-MM-dd")
        if mode == "MONTH":
            return today.toString("yyyy-MM-01"), today.toString("yyyy-MM-dd")
        if mode == "CUSTOM":
            return self.dt_from.date().toString("yyyy-MM-dd"), self.dt_to.date().toString("yyyy-MM-dd")
        return None, None

    def _on_period_changed(self) -> None:
        is_custom = str(self.cbo_period.currentData() or "ALL") == "CUSTOM"
        self.custom_dates_box.setVisible(is_custom)
        self.refresh_data()

    def _set_direction_filter(self, code: str) -> None:
        self._active_direction = code
        self.refresh_data()

    def _sync_method_chip_modes(self, accounts: List[Dict[str, Any]]) -> None:
        ccp_accts = [a for a in accounts if a.get("Account_Type") == "CCP"]
        tpe_accts = [a for a in accounts if a.get("Account_Type") == "TPE"]
        has_multi = len(ccp_accts) > 1 or len(tpe_accts) > 1

        # Rewire TPE / CCP chips cleanly so clicking 'CCP' when >1 CCPs exist shows all CCPs (TYPE:CCP),
        # while individual CCP pills / combo allow isolating each CCP strictly separately.
        tpe_target = "TYPE:TPE" if len(tpe_accts) > 1 else "TPE"
        ccp_target = "TYPE:CCP" if len(ccp_accts) > 1 else "CCP"
        for code, target in (("TPE", tpe_target), ("CCP", ccp_target)):
            btn = self.method_filter_buttons.get(code)
            if btn is not None:
                try:
                    btn.clicked.disconnect()
                except Exception:
                    pass
                btn.clicked.connect(lambda _=False, t=target: self._set_method_filter(t))

        # Populate compact per-account selector + clickable pill bar ONLY when >1 CCP or >1 TPE exists
        self.cbo_account_filter.blockSignals(True)
        self.cbo_account_filter.clear()
        self.cbo_account_filter.addItem(tr("treasury.account_filter_all"), "ALL")
        for acc in accounts:
            acode = str(acc.get("Account_Code") or "")
            bal = float((self._snapshot.get("balances_by_account") or {}).get(acode, 0.0) or 0.0)
            self.cbo_account_filter.addItem(format_account_label(acc, show_number=False, balance=bal), acode)
        idx = self.cbo_account_filter.findData(self._active_method)
        if idx >= 0:
            self.cbo_account_filter.setCurrentIndex(idx)
        else:
            self.cbo_account_filter.setCurrentIndex(0)
        self.cbo_account_filter.blockSignals(False)
        self.cbo_account_filter.setVisible(has_multi)

        while self._account_pills_layout.count():
            item = self._account_pills_layout.takeAt(0)
            w = item.widget() if item else None
            if w is not None:
                if w in self._account_pills_group.buttons():
                    self._account_pills_group.removeButton(w)
                w.deleteLater()
        self._account_pill_buttons.clear()

        if has_multi:
            multi_accounts = [a for a in accounts if a.get("Account_Type") in ("CCP", "TPE")]
            balances_acc = self._snapshot.get("balances_by_account") or {}
            icon_by_type = {"CCP": "pay_ccp", "TPE": "pay_tpe"}
            for acc in multi_accounts:
                acode = str(acc.get("Account_Code") or "")
                atype = str(acc.get("Account_Type") or "CCP")
                bal = float(balances_acc.get(acode, 0.0) or 0.0)
                pill = self._create_chip(
                    f" {acc.get('Account_Name') or acode}  •  {format_money_ltr(bal, 'DA')}",
                    acode,
                    self._account_pills_group,
                    self._set_method_filter,
                    checked=(self._active_method == acode),
                )
                pill.setIcon(get_duotone_icon(icon_by_type.get(atype, "pay_ccp"), 14))
                pill.setIconSize(QSize(14, 14))
                self._account_pill_buttons[acode] = pill
                self._account_pills_layout.addWidget(pill)
        self.account_pills_bar.setVisible(has_multi)

    def _on_account_combo_changed(self) -> None:
        code = str(self.cbo_account_filter.currentData() or "ALL")
        self._set_method_filter(code)

    def _on_summary_row_double_clicked(self, row: int, _col: int) -> None:
        it = self.summary_table.item(row, 0)
        code = it.data(Qt.UserRole) if it else None
        if code:
            self._set_method_filter(str(code))
            self.tabs.setCurrentWidget(self.page_journal)

    def _set_method_filter(self, code: str) -> None:
        self._active_method = code
        if code in self.method_filter_buttons:
            self.method_filter_buttons[code].setChecked(True)
        elif code == "TYPE:TPE" and "TPE" in self.method_filter_buttons:
            self.method_filter_buttons["TPE"].setChecked(True)
        elif code == "TYPE:CCP" and "CCP" in self.method_filter_buttons:
            self.method_filter_buttons["CCP"].setChecked(True)
        if code in self._account_pill_buttons:
            self._account_pill_buttons[code].setChecked(True)
        else:
            checked = self._account_pills_group.checkedButton()
            if checked is not None:
                self._account_pills_group.setExclusive(False)
                checked.setChecked(False)
                self._account_pills_group.setExclusive(True)
        self.refresh_data()

    def _on_filter_changed(self) -> None:
        if is_sync_test_mode() or not hasattr(self, "_filter_debounce_timer"):
            self.refresh_data()
        else:
            self._filter_debounce_timer.start()

    def _reset_filters(self) -> None:
        self._active_direction = "ALL"
        self._active_method = "ALL"
        self.btn_dir_all.setChecked(True)
        self.method_filter_buttons["ALL"].setChecked(True)
        checked_pill = self._account_pills_group.checkedButton()
        if checked_pill is not None:
            self._account_pills_group.setExclusive(False)
            checked_pill.setChecked(False)
            self._account_pills_group.setExclusive(True)
        self.cbo_period.blockSignals(True)
        self.cbo_period.setCurrentIndex(0)
        self.cbo_period.blockSignals(False)
        self.custom_dates_box.setVisible(False)
        self.cbo_account_filter.blockSignals(True)
        self.cbo_account_filter.setCurrentIndex(0)
        self.cbo_account_filter.blockSignals(False)
        self.txt_search.blockSignals(True)
        self.txt_search.clear()
        self.txt_search.blockSignals(False)
        self.refresh_data()
        self.txt_search.setFocus()
