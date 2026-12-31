# -*- coding: utf-8 -*-
"""Data refresh and KPI/table rendering mixin for TreasuryTab."""

import logging
from typing import Any, Dict, List

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QTableWidgetItem, QWidget

from i18n import tr
from ui.async_loader import is_sync_test_mode, run_async, set_loading
from ui.formatting import format_money, format_money_ltr
from ui.icons import get_duotone_icon
from ..treasury_dialogs import PAYMENT_METHOD_TILES, _resolve_treasury_manager
from ui.widgets.payment_account_selector import fetch_treasury_accounts


logger = logging.getLogger("StockLam.UI.TreasuryTab")


class _TreasuryRenderingMixin:
    """Loads treasury snapshots and renders KPI cards, journal rows, and summary rows."""

    def refresh_data(self) -> None:
        if self._treasury_mgr is None:
            self._treasury_mgr = _resolve_treasury_manager(self.data_manager)

        # Capture all Qt widget filter state on the main thread BEFORE spawning worker.
        start_d, end_d = self._active_date_range()
        search_q = (self.txt_search.text() or "").strip()
        active_method = self._active_method
        active_direction = self._active_direction
        mgr = self._treasury_mgr
        dm = self.data_manager

        def _fetch() -> tuple:
            snap: Any = None
            if mgr is not None and hasattr(mgr, "get_treasury_snapshot"):
                try:
                    snap = mgr.get_treasury_snapshot(
                        start_date=start_d,
                        end_date=end_d,
                        payment_method=active_method,
                        direction=active_direction,
                        search=search_q,
                    )
                except Exception as exc:
                    logger.error(f"Failed loading treasury snapshot: {exc}")
                    snap = None

            if not isinstance(snap, dict):
                snap = {
                    "total_balance": 0.0,
                    "balances_by_method": {m: 0.0 for m, _, _ in PAYMENT_METHOD_TILES},
                    "balances_by_account": {m: 0.0 for m, _, _ in PAYMENT_METHOD_TILES},
                    "accounts": [],
                    "method_summaries": [],
                    "account_summaries": [],
                    "movements": [],
                    "total_count": 0,
                    "filtered_count": 0,
                    "period_in": 0.0,
                    "period_out": 0.0,
                    "period_net": 0.0,
                }

            accounts = list(snap.get("accounts") or [])
            if not accounts:
                accounts = fetch_treasury_accounts(dm, active_only=True)
            return snap, accounts

        def _on_success(payload: tuple) -> None:
            snap, accounts = payload
            self._snapshot = snap
            self._sync_method_chip_modes(accounts)
            self._render_kpis()
            self._render_journal_table()
            self._summary_dirty = True
            if is_sync_test_mode() or (
                hasattr(self, "tabs") and self.tabs.currentWidget() is getattr(self, "page_summary", None)
            ):
                self._render_summary_table()

        def _on_loading(active: bool) -> None:
            set_loading(getattr(self, "_loading_bar", None), active)

        run_async(
            self,
            "treasury_snapshot",
            _fetch,
            _on_success,
            on_loading=_on_loading,
        )

    @staticmethod
    def _nz(val: Any) -> float:
        """Normalizes negative zero / sub-cent values so -0,00 DA never renders."""
        v = float(val or 0.0)
        return 0.0 if abs(v) < 0.005 else v

    def _render_kpis(self) -> None:
        tot = self._nz(self._snapshot.get("total_balance"))
        self.lbl_bal_total.setText(f"{format_money(tot)} DA")
        self.lbl_bal_total.setStyleSheet(
            f"font-size: 17px; font-weight: 800; color: {'#DC2626' if tot < -0.01 else '#0E7471'};"
        )
        by_m = self._snapshot.get("balances_by_method") or {}
        for code, lbl in self._balance_labels.items():
            val = self._nz(by_m.get(code, 0.0))
            lbl.setText(f"{format_money(val)} DA")
            lbl.setStyleSheet(
                f"font-size: 17px; font-weight: 800; color: {'#DC2626' if val < -0.01 else '#0F172A'};"
            )

        pin = self._nz(self._snapshot.get("period_in"))
        pout = self._nz(self._snapshot.get("period_out"))
        pnet = self._nz(self._snapshot.get("period_net"))
        self.lbl_period_in.setText(tr("treasury.period_in_fmt", amount=format_money(pin)))
        self.lbl_period_out.setText(tr("treasury.period_out_fmt", amount=format_money(pout)))
        net_sign = "+" if pnet > 0.01 else ""
        net_col = "#0E7471" if pnet >= -0.01 else "#DC2626"
        self.lbl_period_net.setText(tr("treasury.period_net_fmt", sign=net_sign, amount=format_money(pnet)))
        self.lbl_period_net.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {net_col};")

        fcount = len(self._snapshot.get("movements") or [])
        tcount = int(self._snapshot.get("total_count") or fcount)
        self.lbl_footer_info.setText(tr("treasury.footer_count", fcount=fcount, tcount=tcount))

    def _render_journal_table(self) -> None:
        movs: List[Dict[str, Any]] = list(self._snapshot.get("movements") or [])
        self.table.setUpdatesEnabled(False)
        try:
            self._render_journal_table_body(movs)
        finally:
            self.table.setUpdatesEnabled(True)
        self._adjust_table_columns()

    def _render_journal_table_body(self, movs: List[Dict[str, Any]]) -> None:
        self.table.setRowCount(0)
        has_rows = len(movs) > 0
        self.table.setVisible(has_rows)
        self.empty_state.setVisible(not has_rows)

        bold = QFont()
        bold.setBold(True)

        for r_idx, mov in enumerate(movs):
            self.table.insertRow(r_idx)
            self.table.setRowHeight(r_idx, 44)

            ts = str(mov.get("timestamp") or "")[:16]
            ref = str(mov.get("reference") or mov.get("movement_code") or "—")
            direction = str(mov.get("direction") or "IN").upper()
            is_trf = bool(mov.get("is_transfer"))
            dir_code = "TRANSFER" if is_trf else ("IN" if direction == "IN" else "OUT")
            dir_text = tr(f"treasury.dir_badge_{dir_code}")
            pm = str(mov.get("payment_method") or "Cash")
            pm_display = str(mov.get("payment_account_name") or pm)
            cat = str(mov.get("category") or "—")
            reason = str(mov.get("reason") or "")
            cp = str(mov.get("counterparty") or "").strip()
            motif_txt = f"{reason}  •  {cp}" if cp and cp != "—" else reason
            amt = float(mov.get("amount") or 0.0)
            bal = float(mov.get("display_balance_after") or 0.0)
            op = str(mov.get("operator") or tr("treasury.default_operator"))

            it_dt = QTableWidgetItem(ts)
            it_dt.setTextAlignment(Qt.AlignCenter)
            it_dt.setForeground(QColor("#475569"))

            it_ref = QTableWidgetItem(ref)
            it_ref.setFont(bold)

            it_dir = QTableWidgetItem(dir_text)
            it_dir.setData(Qt.UserRole, dir_code)
            it_dir.setTextAlignment(Qt.AlignCenter)

            it_pm = QTableWidgetItem(pm_display)
            it_pm.setTextAlignment(Qt.AlignCenter)
            it_pm.setFont(bold)

            it_cat = QTableWidgetItem(cat)
            it_motif = QTableWidgetItem(motif_txt)

            amt_clean = self._nz(amt)
            bal_clean = self._nz(bal)
            sign = ("+" if direction == "IN" else "-") if amt_clean > 0.0 else ""
            it_amt = QTableWidgetItem(format_money_ltr(amt_clean, "DA", prefix=sign))
            it_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_amt.setFont(bold)
            it_amt.setForeground(QColor("#16A34A" if direction == "IN" else "#DC2626"))

            it_bal = QTableWidgetItem(format_money_ltr(bal_clean, "DA"))
            it_bal.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_bal.setFont(bold)
            it_bal.setForeground(QColor("#DC2626" if bal < -0.01 else "#0F172A"))

            it_op = QTableWidgetItem(op)
            it_op.setForeground(QColor("#475569"))

            row_tip = tr(
                "treasury.row_tooltip",
                ts=ts,
                pm=pm_display,
                cat=cat,
                motif=motif_txt,
                sign=sign,
                amount=format_money(amt),
            )
            for c_idx, item in enumerate((it_dt, it_ref, it_dir, it_pm, it_cat, it_motif, it_amt, it_bal, it_op)):
                item.setToolTip(row_tip)
                self.table.setItem(r_idx, c_idx, item)

            # Action cell
            act_w = QWidget()
            act_w.setStyleSheet("background: transparent;")
            a_lay = QHBoxLayout(act_w)
            a_lay.setContentsMargins(6, 4, 8, 4)
            a_lay.setSpacing(5)

            btn_det = QPushButton(tr("treasury.btn_details"))
            btn_det.setObjectName("BtnTreasuryRowDet")
            btn_det.setFixedHeight(26)
            btn_det.setCursor(Qt.PointingHandCursor)
            btn_det.setStyleSheet(
                """
                QPushButton#BtnTreasuryRowDet {
                    background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 5px;
                    color: #334155; font-size: 11px; font-weight: 600; padding: 0 7px;
                    min-height: 24px; max-height: 26px;
                }
                QPushButton#BtnTreasuryRowDet:hover { background: #F8FAFC; border-color: #94A3B8; }
                """
            )
            btn_det.clicked.connect(lambda _=False, m=mov: self._open_details(m))

            btn_void = QPushButton(tr("treasury.btn_void"))
            btn_void.setObjectName("BtnTreasuryRowVoid")
            btn_void.setFixedHeight(26)
            btn_void.setCursor(Qt.PointingHandCursor)
            is_manual = bool(mov.get("is_manual")) and mov.get("movement_id") is not None
            btn_void.setEnabled(is_manual)
            btn_void.setToolTip(
                tr("treasury.btn_void_manual_tip", code=mov.get("movement_code"))
                if is_manual
                else tr("treasury.btn_void_locked_tip")
            )
            btn_void.setStyleSheet(
                """
                QPushButton#BtnTreasuryRowVoid {
                    background: #FFFFFF; border: 1px solid #FECACA; border-radius: 5px;
                    color: #DC2626; font-size: 11px; font-weight: 600; padding: 0 7px;
                    min-height: 24px; max-height: 26px;
                }
                QPushButton#BtnTreasuryRowVoid:hover:enabled { background: #FEF2F2; border-color: #DC2626; }
                QPushButton#BtnTreasuryRowVoid:disabled {
                    background: #F1F5F9; color: #475569; border: 1px solid #CBD5E1;
                }
                """
            )
            btn_void.clicked.connect(lambda _=False, m=mov: self._cancel_manual_movement(m))

            a_lay.addWidget(btn_det)
            a_lay.addWidget(btn_void)
            self.table.setCellWidget(r_idx, 9, act_w)

    def _on_treasury_subtab_changed(self, _idx: int) -> None:
        if hasattr(self, "tabs") and self.tabs.currentWidget() is getattr(self, "page_summary", None):
            if getattr(self, "_summary_dirty", True) or self.summary_table.rowCount() == 0:
                self._render_summary_table()

    def _render_summary_table(self) -> None:
        self._summary_dirty = False
        summaries: List[Dict[str, Any]] = list(
            self._snapshot.get("account_summaries")
            or self._snapshot.get("method_summaries")
            or []
        )
        if not summaries:
            summaries = [
                {
                    "payment_method": code,
                    "account_code": code,
                    "account_name": code,
                    "balance": 0.0,
                    "today_in": 0.0,
                    "today_out": 0.0,
                    "month_in": 0.0,
                    "month_out": 0.0,
                    "count": 0,
                }
                for code, _, _ in PAYMENT_METHOD_TILES
            ]

        self.summary_table.setRowCount(0)
        bold = QFont()
        bold.setBold(True)
        icon_map = {code: ic for code, _, ic in PAYMENT_METHOD_TILES}

        tot_bal = tot_tin = tot_tout = tot_min = tot_mout = 0.0
        tot_cnt = 0

        for idx, ms in enumerate(summaries):
            self.summary_table.insertRow(idx)
            self.summary_table.setRowHeight(idx, 52)
            ptype = str(ms.get("payment_method") or ms.get("account_type") or "Cash")
            code = str(ms.get("account_code") or ptype)
            disp_name = str(ms.get("account_name") or code)
            num_hint = str(ms.get("account_number") or "").strip()
            if num_hint:
                disp_name = f"{disp_name} ({num_hint})"
            bal = float(ms.get("balance") or 0.0)
            tin = float(ms.get("today_in") or 0.0)
            tout = float(ms.get("today_out") or 0.0)
            min_v = float(ms.get("month_in") or 0.0)
            mout_v = float(ms.get("month_out") or 0.0)
            cnt = int(ms.get("count") or 0)

            tot_bal += bal
            tot_tin += tin
            tot_tout += tout
            tot_min += min_v
            tot_mout += mout_v
            tot_cnt += cnt

            it_m = QTableWidgetItem(disp_name)
            it_m.setData(Qt.UserRole, code)
            it_m.setIcon(get_duotone_icon(icon_map.get(ptype, "pay_cash"), 18))
            it_m.setFont(bold)

            bal_c = self._nz(bal)
            tin_c = self._nz(tin)
            tout_c = self._nz(tout)
            min_c = self._nz(min_v)
            mout_c = self._nz(mout_v)

            it_bal = QTableWidgetItem(format_money_ltr(bal_c, "DA"))
            it_bal.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_bal.setFont(bold)
            it_bal.setForeground(QColor("#DC2626" if bal_c < -0.01 else "#0E7471"))

            it_tin = QTableWidgetItem(format_money_ltr(tin_c, "DA", prefix="+" if tin_c > 0 else ""))
            it_tin.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tin.setForeground(QColor("#16A34A"))

            it_tout = QTableWidgetItem(format_money_ltr(tout_c, "DA", prefix="-" if tout_c > 0 else ""))
            it_tout.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tout.setForeground(QColor("#DC2626"))

            it_min = QTableWidgetItem(format_money_ltr(min_c, "DA", prefix="+" if min_c > 0 else ""))
            it_min.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

            it_mout = QTableWidgetItem(format_money_ltr(mout_c, "DA", prefix="-" if mout_c > 0 else ""))
            it_mout.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

            it_cnt = QTableWidgetItem(str(cnt))
            it_cnt.setTextAlignment(Qt.AlignCenter)

            for c_idx, item in enumerate((it_m, it_bal, it_tin, it_tout, it_min, it_mout, it_cnt)):
                self.summary_table.setItem(idx, c_idx, item)

            op_w = QWidget()
            op_w.setStyleSheet("background: transparent;")
            op_lay = QHBoxLayout(op_w)
            op_lay.setContentsMargins(4, 4, 4, 4)
            op_lay.setSpacing(6)

            b_in = QPushButton(tr("treasury.btn_entry"))
            b_in.setObjectName("BtnTreasurySumIn")
            b_in.setFixedHeight(28)
            b_in.setCursor(Qt.PointingHandCursor)
            b_in.setStyleSheet(
                "QPushButton#BtnTreasurySumIn { background: #0E7471; color: #FFFFFF; border: none; border-radius: 5px; font-size: 11px; font-weight: 700; padding: 0 10px; min-height: 26px; max-height: 28px; }"
            )
            b_in.clicked.connect(lambda _=False, m=code: self.open_operation_dialog("IN", default_method=m))

            b_out = QPushButton(tr("treasury.btn_exit"))
            b_out.setObjectName("BtnTreasurySumOut")
            b_out.setFixedHeight(28)
            b_out.setCursor(Qt.PointingHandCursor)
            b_out.setStyleSheet(
                "QPushButton#BtnTreasurySumOut { background: #FFFFFF; color: #DC2626; border: 1px solid #DC2626; border-radius: 5px; font-size: 11px; font-weight: 700; padding: 0 10px; min-height: 26px; max-height: 28px; }"
            )
            b_out.clicked.connect(lambda _=False, m=code: self.open_operation_dialog("OUT", default_method=m))

            op_lay.addWidget(b_in)
            op_lay.addWidget(b_out)
            self.summary_table.setCellWidget(idx, 7, op_w)

        # Total row
        tot_idx = self.summary_table.rowCount()
        self.summary_table.insertRow(tot_idx)
        self.summary_table.setRowHeight(tot_idx, 46)
        tb_c = self._nz(tot_bal)
        tti_c = self._nz(tot_tin)
        tto_c = self._nz(tot_tout)
        tmi_c = self._nz(tot_min)
        tmo_c = self._nz(tot_mout)
        total_cells = [
            (tr("treasury.sum_total_row"), Qt.AlignLeft | Qt.AlignVCenter, "#0F172A"),
            (format_money_ltr(tb_c, "DA"), Qt.AlignRight | Qt.AlignVCenter, "#0E7471"),
            (format_money_ltr(tti_c, "DA", prefix="+" if tti_c > 0 else ""), Qt.AlignRight | Qt.AlignVCenter, "#16A34A"),
            (format_money_ltr(tto_c, "DA", prefix="-" if tto_c > 0 else ""), Qt.AlignRight | Qt.AlignVCenter, "#DC2626"),
            (format_money_ltr(tmi_c, "DA", prefix="+" if tmi_c > 0 else ""), Qt.AlignRight | Qt.AlignVCenter, "#0F172A"),
            (format_money_ltr(tmo_c, "DA", prefix="-" if tmo_c > 0 else ""), Qt.AlignRight | Qt.AlignVCenter, "#0F172A"),
            (str(tot_cnt), Qt.AlignCenter, "#0F172A"),
            ("—", Qt.AlignCenter, "#64748B"),
        ]
        for c_idx, (txt, al, col_hex) in enumerate(total_cells):
            it = QTableWidgetItem(txt)
            it.setTextAlignment(al)
            it.setFont(bold)
            it.setForeground(QColor(col_hex))
            it.setBackground(QColor("#F1F5F9"))
            self.summary_table.setItem(tot_idx, c_idx, it)
