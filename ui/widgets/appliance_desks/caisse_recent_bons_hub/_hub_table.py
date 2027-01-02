# -*- coding: utf-8 -*-
"""Filtering, KPI card refresh, and table rendering mixin for CaisseRecentBonsHub."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QTableWidgetItem, QWidget

from i18n import is_rtl, tr
from ui.async_loader import is_sync_test_mode
from ui.icons import get_duotone_icon
from ._constants import (
    BON_TYPE_ORDER,
    BON_TYPE_SHORT_CODES,
    BON_TYPE_THEME,
    _PENDING_STATUSES,
    _fmt_money_rtl,
    _strip_ui_symbols,
)


class _HubTableMixin:
    """Handles filtering, card counters, table population, and selection state."""

    def _is_pending(self, bon: Dict[str, Any]) -> bool:
        st = str(bon.get("Status") or "").upper()
        rem = float(bon.get("Amount_Remaining_Credit") or 0.0)
        btype = str(bon.get("Bond_Type") or "BON_C").upper()
        if st in _PENDING_STATUSES:
            return True
        if btype == "BON_LIVRAISON" and st != "COMPLETED" and rem > 0.01:
            return True
        return False

    def _update_type_cards(self) -> None:
        for btype, card in self.type_cards.items():
            subset = [b for b in self._all_bons if str(b.get("Bond_Type") or "BON_C").upper() == btype]
            total_ttc = sum(float(b.get("Total_Amount_TTC") or 0.0) for b in subset)
            pending_n = sum(1 for b in subset if self._is_pending(b))
            done_n = len(subset) - pending_n
            rem_sum = sum(float(b.get("Amount_Remaining_Credit") or 0.0) for b in subset)

            card.lbl_title.setText(tr(BON_TYPE_THEME[btype]["title_key"]))
            card.lbl_count.setText(tr("desks.caisse.recent_bons.card_count_label", count=len(subset)))
            card.lbl_total.setText(_fmt_money_rtl(total_ttc, "DA"))
            if btype in ("BON_VERSEMENT", "BON_LIVRAISON") and rem_sum > 0.01:
                card.lbl_sub.setText(tr("desks.caisse.recent_bons.card_sub_remaining", amount=_fmt_money_rtl(rem_sum, "DA")))
            else:
                card.lbl_sub.setText(tr("desks.caisse.recent_bons.card_sub_pending", pending=pending_n, done=done_n))

        self.btn_show_all_types.setText(tr("desks.caisse.recent_bons.btn_show_all", count=len(self._all_bons)))

    def _apply_filters(self) -> None:
        q = self.txt_search.text().strip().lower()
        date_active = hasattr(self, "chk_date_filter") and self.chk_date_filter.isChecked()
        d_from_str = self.date_from.date().toString("yyyy-MM-dd") if date_active else ""
        d_to_str = self.date_to.date().toString("yyyy-MM-dd") if date_active else ""
        if date_active and d_from_str > d_to_str:
            d_from_str, d_to_str = d_to_str, d_from_str

        type_scoped: List[Dict[str, Any]] = []
        date_scoped: List[Dict[str, Any]] = []
        for b in self._all_bons:
            b_type = str(b.get("Bond_Type") or "BON_C").upper()
            if date_active:
                dt_raw = str(b.get("Order_Date") or "").strip()[:10]
                if not dt_raw or dt_raw < d_from_str or dt_raw > d_to_str:
                    continue
            date_scoped.append(b)
            is_ent = bool(b.get("is_entry_trace"))
            if self._dir_filter == "SORTIE" and is_ent:
                continue
            if self._dir_filter == "ENTREE" and not is_ent:
                continue
            if self._active_type != "ALL" and b_type != self._active_type:
                continue
            type_scoped.append(b)

        # Update Sortie / Entrée quick pill counts
        if hasattr(self, "btn_dir_sortie") and hasattr(self, "btn_dir_entree"):
            cnt_ent = sum(1 for x in date_scoped if x.get("is_entry_trace"))
            cnt_srt = len(date_scoped) - cnt_ent
            self.btn_dir_sortie.setText(tr("desks.caisse.recent_bons.dir_sortie", count=cnt_srt))
            self.btn_dir_entree.setText(tr("desks.caisse.recent_bons.dir_entree", count=cnt_ent))

        # Update PC / PL / V / CR type filter pill counts
        if hasattr(self, "_type_filter_btns"):
            self._type_filter_btns["ALL"].setText(
                tr("desks.caisse.desk.type_filter_all", count=len(date_scoped))
            )
            for btype in BON_TYPE_ORDER:
                cnt_t = sum(1 for x in date_scoped if str(x.get("Bond_Type") or "BON_C").upper() == btype)
                self._type_filter_btns[btype].setText(
                    tr("desks.caisse.desk.type_chip_fmt", code=BON_TYPE_SHORT_CODES[btype], count=cnt_t)
                )

        # Update status pill counts within active scope
        cnt_all = len(type_scoped)
        cnt_surplus = sum(1 for b in type_scoped if float(b.get("Amount_Surplus") or 0.0) > 0.01)
        cnt_pend = sum(
            1 for b in type_scoped
            if float(b.get("Amount_Remaining_Credit") or 0.0) > 0.01 or self._is_pending(b)
        )
        cnt_done = max(0, cnt_all - cnt_pend - cnt_surplus)
        self._status_btns["ALL"].setText(tr("desks.caisse.recent_bons.status_all", count=cnt_all))
        self._status_btns["PENDING"].setText(tr("desks.caisse.recent_bons.status_pending", count=cnt_pend))
        if "SURPLUS" in self._status_btns:
            self._status_btns["SURPLUS"].setText(tr("desks.caisse.unified.filter_surplus", count=cnt_surplus))
        self._status_btns["DONE"].setText(tr("desks.caisse.recent_bons.status_done", count=cnt_done))

        # Section banner
        if self._active_type == "ALL":
            self.lbl_section_banner.setText(tr("desks.caisse.recent_bons.banner_all", count=cnt_all))
            self.lbl_section_banner.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        else:
            theme = BON_TYPE_THEME[self._active_type]
            t_title = tr(theme["title_key"])
            self.lbl_section_banner.setText(tr("desks.caisse.recent_bons.banner_type", title=t_title, count=cnt_all))
            self.lbl_section_banner.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {theme['accent']};")

        filtered: List[Dict[str, Any]] = []
        for b in type_scoped:
            surplus_val = float(b.get("Amount_Surplus") or 0.0)
            rem_val = float(b.get("Amount_Remaining_Credit") or 0.0)
            is_p = (rem_val > 0.01) or self._is_pending(b)
            if self._status_filter == "PENDING" and not is_p:
                continue
            if self._status_filter == "SURPLUS" and surplus_val <= 0.01:
                continue
            if self._status_filter == "DONE" and (is_p or surplus_val > 0.01):
                continue
            if q:
                fields = [
                    b.get("Order_Number") or "",
                    b.get("Supplier_BL_Ref") or "",
                    b.get("Invoice_No") or "",
                    b.get("Client_Name") or "",
                    b.get("Client_Phone") or "",
                    b.get("Delivery_Address") or "",
                    b.get("Delivery_Phone") or "",
                    b.get("Items_Summary") or "",
                ]
                for ln in b.get("lines") or []:
                    fields.extend([ln.get("Product_Name") or "", ln.get("Brand_Mark") or "", ln.get("Barcode") or ""])
                if q not in " ".join(str(x) for x in fields).lower():
                    continue
            filtered.append(b)

        self._filtered_bons = filtered
        self._render_table()

    def _render_table(self) -> None:
        self.table.setUpdatesEnabled(False)
        try:
            self._render_table_body()
        finally:
            self.table.setUpdatesEnabled(True)

    def _render_table_body(self) -> None:
        self.table.setRowCount(0)
        if not self._filtered_bons:
            has_any = bool(self._all_bons)
            self.lbl_empty_title.setText(
                tr("desks.caisse.recent_bons.empty_title") if has_any else tr("desks.caisse.recent_bons.empty_no_bons")
            )
            self.lbl_empty_sub.setText(tr("desks.caisse.recent_bons.empty_sub") if has_any else "")
            self.lbl_empty_sub.setVisible(has_any)
            self.btn_empty_reset.setVisible(has_any)
            self.table_stack.setCurrentWidget(self.empty_box)
            self.lbl_footer.setText(
                tr("desks.caisse.recent_bons.footer", shown=0, total=len(self._all_bons), amount=_fmt_money_rtl(0.0, "DA"))
            )
            self._sync_toolbar_selection_state()
            return

        self.table_stack.setCurrentWidget(self.table)
        # Reuse batched Return_Bonds lookup computed off the UI thread in refresh_bons();
        # only fall back inline when a unit test populates _filtered_bons directly.
        cached_returns = getattr(self, "_returns_by_oid", None)
        if isinstance(cached_returns, dict):
            returns_by_oid: Dict[int, float] = cached_returns
        elif is_sync_test_mode() and hasattr(self, "_fetch_return_totals_by_oid"):
            returns_by_oid = self._fetch_return_totals_by_oid(self.data_manager, self._filtered_bons)
        else:
            returns_by_oid = {}

        for row_idx, bon in enumerate(self._filtered_bons):
            self.table.insertRow(row_idx)

            # 0. Bon Number (compact monospace pill badge, keep Order_ID in item UserRole)
            is_trace = bool(bon.get("is_entry_trace"))
            is_wh_trace = is_trace and str(bon.get("Entry_Source") or "").upper() == "WAREHOUSE"
            bon_num_str = str(bon.get("Order_Number") or "")
            it_no = QTableWidgetItem("")
            it_no.setData(Qt.UserRole, bon.get("Order_ID"))
            it_no.setToolTip(bon_num_str)
            self.table.setItem(row_idx, 0, it_no)
            no_lbl = QLabel(bon_num_str)
            no_lbl.setAlignment(Qt.AlignCenter)
            no_lbl.setLayoutDirection(Qt.LeftToRight)
            no_lbl.setToolTip(bon_num_str)
            if is_wh_trace:
                no_lbl.setStyleSheet(
                    "QLabel { background:#DCFCE7; color:#047857; border:1px solid #6EE7B7; "
                    "border-radius:6px; padding:2px 6px; font-family:'Consolas','Segoe UI',monospace; "
                    "font-size:11px; font-weight:800; }"
                )
            elif is_trace:
                no_lbl.setStyleSheet(
                    "QLabel { background:#E0F2FE; color:#0369A1; border:1px solid #7DD3FC; "
                    "border-radius:6px; padding:2px 6px; font-family:'Consolas','Segoe UI',monospace; "
                    "font-size:11px; font-weight:800; }"
                )
            else:
                no_lbl.setStyleSheet(
                    "QLabel { background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
                    "border-radius:6px; padding:2px 6px; font-family:'Consolas','Segoe UI',monospace; "
                    "font-size:11.5px; font-weight:800; }"
                )
            no_wrap = QWidget()
            no_wrap.setStyleSheet("background: transparent;")
            no_lay = QHBoxLayout(no_wrap)
            no_lay.setContentsMargins(3, 3, 3, 3)
            no_lay.setAlignment(Qt.AlignCenter)
            no_lay.addWidget(no_lbl)
            self.table.setCellWidget(row_idx, 0, no_wrap)

            # 1. Bon Type pill (PC / PL / V / CR / BE)
            b_type = str(bon.get("Bond_Type") or "BON_C").upper()
            b_short = BON_TYPE_SHORT_CODES.get(b_type, b_type)
            it_type = QTableWidgetItem(b_short)
            it_type.setData(Qt.UserRole + 1, b_type)
            it_type.setToolTip(
                tr("desks.caisse.recent_bons.trace_type_tip")
                if is_trace
                else tr(BON_TYPE_THEME.get(b_type, {}).get("title_key", f"desks.caisse.bond_types.{b_type}"))
            )
            self.table.setItem(row_idx, 1, it_type)

            # 2. Compact Date (MM-DD HH:mm, full timestamp in tooltip)
            raw_dt = str(bon.get("Order_Date") or "").strip()
            dt_str = raw_dt[5:16] if (len(raw_dt) >= 16 and raw_dt[4] == "-") else raw_dt[:16]
            it_dt = QTableWidgetItem(f"\u2066{dt_str}\u2069" if dt_str else "")
            it_dt.setToolTip(raw_dt[:19])
            it_dt.setTextAlignment(Qt.AlignCenter)
            it_dt.setForeground(QColor("#0369A1" if is_trace else "#475569"))
            self.table.setItem(row_idx, 2, it_dt)

            if is_trace:
                # Strictly read-only trace row (no payment/credit/cash impact)
                it_pay_st = QTableWidgetItem(_strip_ui_symbols(tr("desks.caisse.recent_bons.trace_only_badge")))
                it_pay_st.setData(Qt.UserRole + 1, "PAY_PAID")
                it_pay_st.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
                self.table.setItem(row_idx, 3, it_pay_st)

                sup_label = str(bon.get("Supplier_Name") or bon.get("Client_Name") or "")
                it_cli = QTableWidgetItem(sup_label)
                it_cli.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
                it_cli.setForeground(QColor("#0C4A6E"))
                it_cli.setToolTip(f"{sup_label}\n{bon.get('Items_Summary') or ''}")
                self.table.setItem(row_idx, 4, it_cli)

                qty_in = int(bon.get("Total_Qty") or 0)
                it_tot = QTableWidgetItem(tr("desks.caisse.recent_bons.trace_qty_fmt", qty=qty_in))
                it_tot.setTextAlignment(Qt.AlignCenter)
                it_tot.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
                it_tot.setForeground(QColor("#0369A1"))
                self.table.setItem(row_idx, 5, it_tot)

                it_paid = QTableWidgetItem("—")
                it_paid.setTextAlignment(Qt.AlignCenter)
                it_paid.setForeground(QColor("#94A3B8"))
                self.table.setItem(row_idx, 6, it_paid)

                it_rem = QTableWidgetItem("—")
                it_rem.setTextAlignment(Qt.AlignCenter)
                it_rem.setForeground(QColor("#94A3B8"))
                self.table.setItem(row_idx, 7, it_rem)

                it_st = QTableWidgetItem(_strip_ui_symbols(tr("desks.caisse.recent_bons.trace_stock_in")))
                it_st.setData(Qt.UserRole + 1, "STOCK_DELIVERED")
                it_st.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
                self.table.setItem(row_idx, 8, it_st)

                act_box = QWidget()
                act_box.setStyleSheet("background: transparent;")
                a_lay = QHBoxLayout(act_box)
                a_lay.setContentsMargins(3, 0, 3, 0)
                a_lay.setAlignment(Qt.AlignCenter)
                btn_view_tr = QPushButton(_strip_ui_symbols(tr("desks.caisse.recent_bons.btn_view_trace")))
                btn_view_tr.setObjectName("BtnRecentBonRowTrace")
                btn_view_tr.setIcon(get_duotone_icon("eye_open", 13))
                btn_view_tr.setIconSize(QSize(13, 13))
                btn_view_tr.setCursor(Qt.PointingHandCursor)
                btn_view_tr.setFixedHeight(26)
                btn_view_tr.setMinimumWidth(72)
                btn_view_tr.setStyleSheet(
                    "QPushButton#BtnRecentBonRowTrace { background:#E0F2FE; color:#0369A1; border:1.5px solid #38BDF8; "
                    "border-radius:6px; padding:0 6px; font-size:10.5px; font-weight:800; }"
                    "QPushButton#BtnRecentBonRowTrace:hover { background:#0284C7; color:#FFFFFF; }"
                )
                btn_view_tr.clicked.connect(lambda _=False, b=bon: self._open_entry_trace_dialog(b))
                a_lay.addWidget(btn_view_tr)
                self.table.setCellWidget(row_idx, 9, act_box)
                continue

            tot = float(bon.get("Total_Amount_TTC") or 0.0)
            paid = float(
                bon.get("Amount_Paid_So_Far")
                if bon.get("Amount_Paid_So_Far") is not None
                else (bon.get("Total_Paid") or 0.0)
            )
            raw_rem = (
                bon.get("Amount_Remaining_Credit")
                if bon.get("Amount_Remaining_Credit") is not None
                else bon.get("Remaining_Amount")
            )
            rem = max(0.0, float(raw_rem)) if raw_rem is not None else max(0.0, round(tot - paid, 2))
            if paid <= 0.01 and tot > 0.01 and rem <= 0.01:
                rem = round(tot, 2)
            surplus = float(
                bon.get("Amount_Surplus")
                if bon.get("Amount_Surplus") is not None
                else (
                    bon.get("Surplus_Amount")
                    if bon.get("Surplus_Amount") is not None
                    else max(0.0, paid - tot)
                )
            )

            # 3. Financial Status pill (modern short emoji-free badges — NEVER mark paid==0 as PAID!)
            if surplus > 0.01:
                p_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.pay_pill_surplus"))
                p_code = "PAY_SURPLUS"
            elif rem <= 0.01 and tot > 0.0 and paid > 0.01:
                p_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.pay_pill_paid"))
                p_code = "PAY_PAID"
            elif paid > 0.01:
                p_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.pay_pill_partial"))
                p_code = "PAY_PARTIAL"
            else:
                p_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.pay_pill_unpaid"))
                p_code = "PAY_UNPAID"
            it_pay_st = QTableWidgetItem(p_lbl)
            it_pay_st.setData(Qt.UserRole + 1, p_code)
            it_pay_st.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.table.setItem(row_idx, 3, it_pay_st)

            # 4. Client (products summary kept in tooltip)
            lines = bon.get("lines") or []
            cname = str(bon.get("Client_Name") or "")
            cphone = str(bon.get("Client_Phone") or "").strip()
            clabel = f"{cname} ({cphone})" if cphone else cname
            it_cli = QTableWidgetItem(clabel)
            it_cli.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            if lines:
                prod_lines_tip = "\n".join(
                    f"• {ln.get('Product_Name', '')} (x{int(float(ln.get('Quantity_Ordered') or 0))})"
                    for ln in lines
                )
                it_cli.setToolTip(f"{clabel}\n{prod_lines_tip}")
            else:
                it_cli.setToolTip(clabel)
            self.table.setItem(row_idx, 4, it_cli)

            # 5. Total TTC
            it_tot = QTableWidgetItem(_fmt_money_rtl(tot, "DA"))
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.table.setItem(row_idx, 5, it_tot)

            # 6. Paid
            it_paid = QTableWidgetItem(_fmt_money_rtl(paid, "DA"))
            it_paid.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_paid.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            it_paid.setForeground(QColor("#059669" if paid > 0.01 else "#94A3B8"))
            self.table.setItem(row_idx, 6, it_paid)

            # 7. Solde (Reste / Surplus)
            if surplus > 0.01:
                it_rem = QTableWidgetItem(f"+{_fmt_money_rtl(surplus, 'DA')}")
                it_rem.setForeground(QColor("#1D4ED8"))
            else:
                it_rem = QTableWidgetItem(_fmt_money_rtl(rem, "DA"))
                it_rem.setForeground(QColor("#DC2626" if rem > 0.01 else "#64748B"))
            it_rem.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_rem.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.table.setItem(row_idx, 7, it_rem)

            # 8. Stock Status pill (modern short crisp emoji-free wording)
            raw_st = str(bon.get("Status") or "CONFIRMED_PENDING_PAYMENT").upper()
            q_ord = int(bon.get("Qty_Ordered_Total") or sum(int(ln.get("Quantity_Ordered") or 0) for ln in lines))
            q_disp = int(bon.get("Qty_Dispatched_Total") or sum(int(ln.get("Quantity_Dispatched") or 0) for ln in lines))
            d_notes_str = str(bon.get("Delivery_Notes") or "")
            d_mode_up = str(bon.get("Delivery_Mode") or "").upper()
            is_delivered_bon = "[DÉLIVRÉ]" in d_notes_str
            if q_ord > 0 and q_disp >= q_ord:
                if is_delivered_bon:
                    st_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.stock_pill_delivered"))
                    st_code = "STOCK_DELIVERED"
                elif d_mode_up == "WITH_DELIVERY":
                    st_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.stock_pill_in_delivery"))
                    st_code = "STOCK_IN_DELIVERY"
                else:
                    st_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.stock_pill_dispatched"))
                    st_code = "STOCK_DISPATCHED"
            elif q_disp > 0 or raw_st == "PARTIALLY_DISPATCHED":
                st_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.stock_pill_partial", disp=q_disp, total=q_ord))
                st_code = "STOCK_PARTIAL"
            else:
                d_sched_up = str(bon.get("Delivery_Schedule_Type") or "").upper()
                b_type_up = str(bon.get("Bond_Type") or "").upper()
                is_deliv = (d_mode_up == "WITH_DELIVERY" or b_type_up == "BON_LIVRAISON")
                if is_deliv and "[URGENT]" in d_notes_str:
                    st_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.stock_pill_urgent"))
                    st_code = "STOCK_URGENT"
                elif is_deliv and "[CLIENT_APPELÉ]" in d_notes_str:
                    st_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.stock_pill_ready"))
                    st_code = "STOCK_READY_CALLED"
                elif is_deliv and d_sched_up == "ON_CALL":
                    st_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.stock_pill_wait_call"))
                    st_code = "STOCK_WAIT_CALL"
                else:
                    st_lbl = _strip_ui_symbols(tr("desks.caisse.recent_bons.stock_pill_pending"))
                    st_code = "STOCK_PENDING"
            _ret_amt = float(returns_by_oid.get(int(bon.get("Order_ID") or 0), 0.0))
            _ret_tip = ""
            if _ret_amt > 0.01:
                _ord_tot_v = float(bon.get("Total_Amount_TTC") or 0.0)
                _lines_tot_v = sum(
                    max(1, int(l.get("Quantity_Ordered") or 1)) * float(l.get("Unit_Price_TTC") or 0.0)
                    for l in lines
                )
                _is_ret_total = (
                    (_lines_tot_v > 0.0 and _ret_amt >= _lines_tot_v - 0.01)
                    or (_ord_tot_v > 0.0 and _ret_amt >= _ord_tot_v - 0.01)
                )
                if _is_ret_total:
                    st_lbl = "مُرجَع بالكامل" if is_rtl() else "Retourné complet"
                    st_code = "STOCK_RETURN_TOTAL"
                else:
                    st_lbl = "مُرجَع جزئياً" if is_rtl() else "Retourné partiel"
                    st_code = "STOCK_RETURN_PARTIAL"
                _ret_tip = f"{st_lbl} — {_fmt_money_rtl(_ret_amt, 'DA')}"
            it_st = QTableWidgetItem(st_lbl)
            it_st.setData(Qt.UserRole + 1, st_code)
            if _ret_tip:
                it_st.setToolTip(_ret_tip)
            it_st.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.table.setItem(row_idx, 8, it_st)

            # 9. Single unified Actions button opening all possible operations for this bon
            act_box = QWidget()
            act_box.setObjectName("RecentBonPrintCell")
            act_box.setStyleSheet("QWidget#RecentBonPrintCell { background: transparent; }")
            a_lay = QHBoxLayout(act_box)
            a_lay.setContentsMargins(3, 0, 3, 0)
            a_lay.setSpacing(3)
            a_lay.setAlignment(Qt.AlignCenter)

            btn_act = QPushButton(_strip_ui_symbols(tr("desks.caisse.recent_bons.btn_row_actions")))
            btn_act.setObjectName("BtnRecentBonRowActions")
            btn_act.setIcon(get_duotone_icon("settings", 12))
            btn_act.setIconSize(QSize(12, 12))
            btn_act.setCursor(Qt.PointingHandCursor)
            btn_act.setFixedHeight(28)
            btn_act.setMinimumWidth(72)
            btn_act.setStyleSheet("""
                QPushButton#BtnRecentBonRowActions {
                    background-color: #F0FDFA;
                    color: #0F766E;
                    border: 1.5px solid #0E7471;
                    border-radius: 6px;
                    padding: 0 6px;
                    font-size: 10.5px;
                    font-weight: 700;
                }
                QPushButton#BtnRecentBonRowActions:hover {
                    background-color: #0E7471;
                    color: #FFFFFF;
                }
                QPushButton#BtnRecentBonRowActions:pressed {
                    background-color: #0A5C59;
                    color: #FFFFFF;
                }
            """)
            btn_act.clicked.connect(lambda _=False, b=bon, btn=btn_act: self._open_bon_actions_menu(b, btn))
            a_lay.addWidget(btn_act)

            self.table.setCellWidget(row_idx, 9, act_box)

        shown_tot = sum(
            float(b.get("Total_Amount_TTC") or 0.0)
            for b in self._filtered_bons
            if not b.get("is_entry_trace")
        )
        self.lbl_footer.setText(
            tr(
                "desks.caisse.recent_bons.footer",
                shown=len(self._filtered_bons),
                total=len(self._all_bons),
                amount=_fmt_money_rtl(shown_tot, "DA"),
            )
        )
        self.table.selectRow(0)
        self.table.setCurrentCell(0, 0)
        self._sync_toolbar_selection_state()

    def _selected_bon(self) -> Optional[Dict[str, Any]]:
        row = self.table.currentRow()
        if row < 0:
            sel = self.table.selectionModel()
            rows = sel.selectedRows() if sel else []
            if rows:
                row = rows[0].row()
        if 0 <= row < len(self._filtered_bons):
            return self._filtered_bons[row]
        return None

    def _sync_toolbar_selection_state(self) -> None:
        sel_bon = self._selected_bon()
        has_sel = sel_bon is not None
        _st_up = str((sel_bon or {}).get("Status") or (sel_bon or {}).get("Order_Status") or "").strip().upper()
        _can_print = has_sel and _st_up not in ("CONFIRMED_PENDING_PAYMENT", "DRAFT", "PENDING_PAYMENT", "PENDING")
        self.btn_print_selected.setEnabled(_can_print)
        self.btn_save_pdf.setEnabled(_can_print)
        self.btn_view_items.setEnabled(has_sel)
        if has_sel and not _can_print:
            _tip = "🔒 لا يمكن طباعة البون قبل تأكيد الدفع في الصندوق (Pending Caisse)."
        else:
            _tip = "" if has_sel else tr("desks.caisse.recent_bons.btn_print_disabled_tip")
        self.btn_print_selected.setToolTip(_tip)
        self.btn_save_pdf.setToolTip(_tip)
        self.btn_view_items.setToolTip("" if has_sel else tr("desks.caisse.recent_bons.btn_items_disabled_tip"))
