# -*- coding: utf-8 -*-
"""Client selector synchronization, KPI updates, and Bons/Products filtering & rendering."""

import logging
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QCompleter, QFrame, QLabel, QPushButton, QTableWidgetItem

from i18n import tr
from ui.async_loader import run_async
from ._delegates import _fmt_money_rtl_safe, _fmt_qty

logger = logging.getLogger("ui.widgets.clients.client_activity_workspace")


class _ActivityDataBonsMixin:
    """Handles client combo sync, KPI cards, bons filtering/rendering, and bon detail inspection."""

    def _load_clients_combo(self) -> None:
        client_mgr = self.client_manager
        self._clients_loading = True

        def _fetch():
            if client_mgr and hasattr(client_mgr, "get_all_clients"):
                return client_mgr.get_all_clients() or []
            return []

        def _on_success(clients):
            self._clients_loaded = True
            self._clients_loading = False
            self.cbo_client.blockSignals(True)
            self.cbo_client.clear()

            sel_idx = -1
            for idx, c in enumerate(clients or []):
                cid = int(c.get("Client_ID") or 0)
                cname = str(c.get("Client_Name") or f"#{cid}").strip()
                phone = str(c.get("Phone") or "").strip()
                code = str(c.get("Client_Code") or "").strip()
                suffix = " • ".join(p for p in (code, phone) if p)
                label = f"{cname} ({suffix})" if suffix else cname
                self.cbo_client.addItem(label, cid)
                if self.client_id is not None and cid == self.client_id:
                    sel_idx = idx

            completer = QCompleter(self.cbo_client.model(), self.cbo_client)
            completer.setFilterMode(Qt.MatchContains)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            self.cbo_client.setCompleter(completer)

            if sel_idx >= 0:
                self.cbo_client.setCurrentIndex(sel_idx)
                if self.cbo_client.lineEdit():
                    self.cbo_client.lineEdit().setCursorPosition(0)
            else:
                self.cbo_client.setCurrentIndex(-1)
            self.cbo_client.blockSignals(False)

        def _on_error(err):
            self._clients_loading = False
            logger.debug(f"Could not load clients combo in ClientActivityWorkspace: {err}")

        run_async(self, "activity_clients_combo", _fetch, _on_success, on_error=_on_error)

    def _on_client_combo_changed(self, idx: int) -> None:
        cid = self.cbo_client.itemData(idx)
        if cid is None:
            return
        self.client_id = int(cid)
        self._selected_bon_key = None
        self.refresh_data()

    def _clear_view(self) -> None:
        self._payload = {}
        self._all_bons = []
        self._filtered_bons = []
        self._all_payments = []
        self._filtered_payments = []
        self._selected_bon_key = None

        self.lbl_client_meta.setText(tr("clients.activity.meta_empty"))
        cur = tr("clients.tab.currency")
        self._set_kpi(self.card_active, "0", "")
        self._set_kpi(self.card_billed, _fmt_money_rtl_safe(0.0, cur), "")
        self._set_kpi(self.card_paid, _fmt_money_rtl_safe(0.0, cur), "")
        self._set_kpi(self.card_remaining, _fmt_money_rtl_safe(0.0, cur), "")
        self._update_section_and_filter_counts()

        self.bons_table.setRowCount(0)
        self._show_empty(self.bons_empty, tr("clients.activity.empty_no_client_title"), tr("clients.activity.empty_no_client_sub"), show_reset=False)
        self.bons_stack.setCurrentWidget(self.bons_empty)
        self.lbl_bons_footer.setText("")

        self.payments_table.setRowCount(0)
        self._show_empty(self.payments_empty, tr("clients.activity.empty_no_client_title"), tr("clients.activity.empty_no_client_sub"), show_reset=False)
        self.payments_stack.setCurrentWidget(self.payments_empty)
        self.lbl_payments_footer.setText("")

        self._render_bon_detail(None)

    def _set_kpi(self, card: QFrame, val: str, sub: str, val_color: Optional[str] = None) -> None:
        v_lbl = card.findChild(QLabel, "kpi_val")
        s_lbl = card.findChild(QLabel, "kpi_sub")
        if v_lbl:
            v_lbl.setText(val)
            if val_color:
                v_lbl.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {val_color};")
        if s_lbl:
            s_lbl.setText(sub)

    def _update_client_meta(self) -> None:
        c = self._payload.get("client") or {}
        if not c:
            self.lbl_client_meta.setText(tr("clients.activity.meta_empty"))
            return
        cur = tr("clients.tab.currency")
        parts = []
        if c.get("Phone"):
            parts.append(tr("clients.activity.meta_phone", val=c["Phone"]))
        if c.get("City"):
            parts.append(tr("clients.activity.meta_city", val=c["City"]))
        raw_tier = str(c.get("Price_Tier") or "Prix_1")
        tier = tr(f"clients.tab.tiers.{raw_tier}", default=raw_tier)
        parts.append(tr("clients.activity.meta_tier", val=tier))
        limit_val = float(c.get("Credit_Limit") or 0.0)
        limit_str = _fmt_money_rtl_safe(limit_val, cur) if limit_val > 0 else tr("clients.tab.unlimited")
        parts.append(tr("clients.activity.meta_limit", val=limit_str))
        self.lbl_client_meta.setText("  |  ".join(parts))

    def _update_kpi_cards(self) -> None:
        s = self._payload.get("summary") or {}
        cur = tr("clients.tab.currency")

        active_n = int(s.get("active_bons_count") or 0)
        past_n = int(s.get("past_bons_count") or 0)
        total_n = int(s.get("total_bons") or 0)
        self._set_kpi(
            self.card_active,
            str(active_n),
            tr("clients.activity.kpi_active_sub", total=total_n, past=past_n),
            "#0F766E" if active_n > 0 else "#475569",
        )

        billed = float(s.get("total_billed") or 0.0)
        lines_n = int(s.get("total_products_lines") or 0)
        units_n = _fmt_qty(float(s.get("total_units") or 0.0))
        self._set_kpi(
            self.card_billed,
            _fmt_money_rtl_safe(billed, cur),
            tr("clients.activity.kpi_billed_sub", lines=lines_n, units=units_n),
        )

        paid = float(s.get("total_paid") or 0.0)
        pay_cnt = int(s.get("payments_count") or 0)
        self._set_kpi(
            self.card_paid,
            _fmt_money_rtl_safe(paid, cur),
            tr("clients.activity.kpi_paid_sub", count=pay_cnt),
        )

        rem = float(s.get("total_remaining") or 0.0)
        wallet_bal = float(s.get("wallet_balance") or 0.0)
        unpaid_n = int(s.get("unpaid_bons_count") or 0)
        if wallet_bal > 0.01:
            rem_sub = tr("clients.activity.kpi_remaining_sub_wallet", wallet=_fmt_money_rtl_safe(wallet_bal, cur))
        elif unpaid_n > 0:
            rem_sub = tr("clients.activity.kpi_remaining_sub_unpaid", count=unpaid_n)
        else:
            rem_sub = tr("clients.activity.kpi_remaining_sub_settled")
        rem_color = "#DC2626" if rem > 0.01 else "#16A34A"
        self._set_kpi(self.card_remaining, _fmt_money_rtl_safe(rem, cur), rem_sub, rem_color)

    def _update_section_and_filter_counts(self) -> None:
        self.btn_seg_bons.setText(tr("clients.activity.seg_bons", count=len(self._all_bons)).replace("&", "&&"))
        self.btn_seg_payments.setText(tr("clients.activity.seg_payments", count=len(self._all_payments)).replace("&", "&&"))

        cnt_all = len(self._all_bons)
        cnt_cur = sum(1 for b in self._all_bons if b.get("is_current"))
        cnt_past = sum(1 for b in self._all_bons if not b.get("is_current") and not b.get("is_cancelled"))
        cnt_unpaid = sum(1 for b in self._all_bons if not b.get("is_cancelled") and float(b.get("remaining_amount") or 0) > 0.01)
        cnt_canc = sum(1 for b in self._all_bons if b.get("is_cancelled"))

        self._bon_filter_btns["ALL"].setText(tr("clients.activity.filter_all", count=cnt_all))
        self._bon_filter_btns["CURRENT"].setText(tr("clients.activity.filter_current", count=cnt_cur))
        self._bon_filter_btns["PAST"].setText(tr("clients.activity.filter_past", count=cnt_past))
        self._bon_filter_btns["UNPAID"].setText(tr("clients.activity.filter_unpaid", count=cnt_unpaid))
        self._bon_filter_btns["CANCELLED"].setText(tr("clients.activity.filter_cancelled", count=cnt_canc))

        p_all = len(self._all_payments)
        p_paid = sum(1 for p in self._all_payments if p.get("status") == "PAID")
        p_part = sum(1 for p in self._all_payments if p.get("status") == "PARTIAL")
        p_wlt = sum(1 for p in self._all_payments if p.get("status") == "WALLET_CREDIT")
        p_canc = sum(1 for p in self._all_payments if p.get("status") in ("CANCELLED", "REFUND"))

        self._pay_filter_btns["ALL"].setText(tr("clients.activity.pay_filter_all", count=p_all))
        self._pay_filter_btns["PAID"].setText(tr("clients.activity.pay_filter_paid", count=p_paid))
        self._pay_filter_btns["PARTIAL"].setText(tr("clients.activity.pay_filter_partial", count=p_part))
        self._pay_filter_btns["WALLET"].setText(tr("clients.activity.pay_filter_wallet", count=p_wlt))
        self._pay_filter_btns["CANCELLED"].setText(tr("clients.activity.pay_filter_cancelled", count=p_canc))

    def _populate_method_filter(self) -> None:
        current = self.cbo_pay_method.currentData() or "ALL"
        methods = sorted({str(p.get("payment_method") or "").strip() for p in self._all_payments if p.get("payment_method")})
        self.cbo_pay_method.blockSignals(True)
        self.cbo_pay_method.clear()
        self.cbo_pay_method.addItem(tr("clients.activity.method_all"), "ALL")
        for m in methods:
            self.cbo_pay_method.addItem(m, m)
        idx = self.cbo_pay_method.findData(current)
        self.cbo_pay_method.setCurrentIndex(idx if idx >= 0 else 0)
        self.cbo_pay_method.blockSignals(False)

    def _on_section_switched(self, idx: int) -> None:
        self.section_stack.setCurrentIndex(idx)

    def _on_bon_scope_clicked(self, btn: QPushButton) -> None:
        self._bon_scope_filter = str(btn.property("scope_key") or "ALL")
        self._apply_bons_filter()

    def _reset_bons_filters(self) -> None:
        self.bons_search.clear()
        self._bon_scope_filter = "ALL"
        self._bon_filter_btns["ALL"].setChecked(True)
        self.cbo_bon_type.setCurrentIndex(0)
        self._apply_bons_filter()

    def _bon_status_code_and_label(self, b: Dict[str, Any]) -> tuple:
        if b.get("is_cancelled"):
            return "CANCELLED", tr("clients.activity.wf_status.CANCELLED")
        wf = str(b.get("workflow_status") or "COMPLETED").upper()
        if wf == "COMPLETED" and float(b.get("remaining_amount") or 0.0) > 0.01:
            return "COMPLETED_OPEN", tr("clients.activity.wf_status.COMPLETED_OPEN")
        known = {
            "CONFIRMED_PENDING_PAYMENT",
            "PAID_PENDING_DISPATCH",
            "APPROVED_CREDIT_PENDING_DISPATCH",
            "APPROVED_LIVRAISON_PENDING_DISPATCH",
            "PARTIALLY_DISPATCHED",
            "DISPATCHED_PENDING_COD",
            "PARTIAL_PAYMENT",
            "COMPLETED",
        }
        code = wf if wf in known else ("COMPLETED" if not b.get("is_current") else "CONFIRMED_PENDING_PAYMENT")
        return code, tr(f"clients.activity.wf_status.{code}")

    def _apply_bons_filter(self) -> None:
        if self.client_id is None:
            return
        q = self.bons_search.text().strip().lower()
        scope = self._bon_scope_filter
        sel_type = self.cbo_bon_type.currentData() or "ALL"

        filtered: List[Dict[str, Any]] = []
        for b in self._all_bons:
            if scope == "CURRENT" and not b.get("is_current"):
                continue
            if scope == "PAST" and (b.get("is_current") or b.get("is_cancelled")):
                continue
            if scope == "UNPAID" and (b.get("is_cancelled") or float(b.get("remaining_amount") or 0.0) <= 0.01):
                continue
            if scope == "CANCELLED" and not b.get("is_cancelled"):
                continue
            if sel_type != "ALL" and b.get("bond_type") != sel_type:
                continue

            if q:
                # Search across bon number, invoice number, delivery address, AND every product inside the bon
                fields = [
                    b.get("bon_number") or "",
                    b.get("invoice_no") or "",
                    b.get("delivery_address") or "",
                    b.get("bond_type") or "",
                ]
                for p in b.get("products") or []:
                    fields.extend([
                        p.get("product_name") or "",
                        p.get("brand_mark") or "",
                        p.get("color_finish") or "",
                        p.get("barcode") or "",
                        p.get("primary_ref") or "",
                        p.get("serials") or "",
                    ])
                if q not in " ".join(str(x) for x in fields).lower():
                    continue

            filtered.append(b)

        self._filtered_bons = filtered
        self._render_bons_table()

    def _render_bons_table(self) -> None:
        cur = tr("clients.tab.currency")
        self.bons_table.setRowCount(0)

        if not self._filtered_bons:
            has_any = bool(self._all_bons)
            self._show_empty(
                self.bons_empty,
                tr("clients.activity.empty_bons_title") if has_any else tr("clients.activity.empty_no_bons_yet"),
                tr("clients.activity.empty_bons_sub") if has_any else "",
                show_reset=has_any,
            )
            self.bons_stack.setCurrentWidget(self.bons_empty)
            self.lbl_bons_footer.setText(
                tr("clients.activity.footer_bons", shown=0, total=len(self._all_bons), amount=_fmt_money_rtl_safe(0.0, cur))
            )
            self._render_bon_detail(None)
            return

        self.bons_stack.setCurrentWidget(self.bons_table)
        select_row = 0

        for row_idx, b in enumerate(self._filtered_bons):
            self.bons_table.insertRow(row_idx)
            if self._selected_bon_key and b["bon_key"] == self._selected_bon_key:
                select_row = row_idx

            # 0. Bon Number
            it_no = QTableWidgetItem(b["bon_number"])
            it_no.setData(Qt.UserRole, b["bon_key"])
            it_no.setTextAlignment(Qt.AlignCenter)
            it_no.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_no.setForeground(QColor("#64748B" if b["is_cancelled"] else "#0E7471"))
            self.bons_table.setItem(row_idx, 0, it_no)

            # 1. Date
            it_dt = QTableWidgetItem(b.get("bon_date") or "-")
            it_dt.setTextAlignment(Qt.AlignCenter)
            self.bons_table.setItem(row_idx, 1, it_dt)

            # 2. Type badge
            btype = b.get("bond_type") or "INVOICE_POS"
            type_label = tr(f"clients.activity.bon_types.{btype}")
            it_type = QTableWidgetItem(type_label)
            it_type.setData(Qt.UserRole + 1, btype)
            self.bons_table.setItem(row_idx, 2, it_type)

            # 3. Products summary
            prods = b.get("products") or []
            if prods:
                tot_q = sum(float(p.get("qty_ordered") or 0.0) for p in prods)
                prod_txt = tr("clients.activity.items_count", lines=len(prods), qty=_fmt_qty(tot_q))
            else:
                prod_txt = tr("clients.activity.items_none")
            it_prod = QTableWidgetItem(prod_txt)
            it_prod.setTextAlignment(Qt.AlignCenter)
            it_prod.setForeground(QColor("#334155" if prods else "#94A3B8"))
            self.bons_table.setItem(row_idx, 3, it_prod)

            # 4. Total TTC
            it_tot = QTableWidgetItem(_fmt_money_rtl_safe(b["total_ttc"], cur))
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.bons_table.setItem(row_idx, 4, it_tot)

            # 5. Paid
            it_paid = QTableWidgetItem(_fmt_money_rtl_safe(b["total_paid"], cur))
            it_paid.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_paid.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            it_paid.setForeground(QColor("#16A34A" if b["total_paid"] > 0.01 else "#94A3B8"))
            self.bons_table.setItem(row_idx, 5, it_paid)

            # 6. Remaining
            rem = float(b["remaining_amount"] or 0.0)
            it_rem = QTableWidgetItem(_fmt_money_rtl_safe(rem, cur))
            it_rem.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_rem.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_rem.setForeground(QColor("#DC2626" if rem > 0.01 else "#64748B"))
            self.bons_table.setItem(row_idx, 6, it_rem)

            # 7. Bon workflow status (Current vs Past vs Cancelled)
            wf_code, wf_label = self._bon_status_code_and_label(b)
            it_wf = QTableWidgetItem(wf_label)
            it_wf.setData(Qt.UserRole + 1, wf_code)
            self.bons_table.setItem(row_idx, 7, it_wf)

            # 8. Payment status
            pst = b.get("payment_state") or "UNPAID"
            it_pst = QTableWidgetItem(tr(f"clients.activity.pay_status.{pst}"))
            it_pst.setData(Qt.UserRole + 1, pst)
            self.bons_table.setItem(row_idx, 8, it_pst)

        shown_total = sum(b["total_ttc"] for b in self._filtered_bons if not b["is_cancelled"])
        self.lbl_bons_footer.setText(
            tr(
                "clients.activity.footer_bons",
                shown=len(self._filtered_bons),
                total=len(self._all_bons),
                amount=_fmt_money_rtl_safe(shown_total, cur),
            )
        )

        self.bons_table.selectRow(select_row)
        self._render_bon_detail(self._filtered_bons[select_row])

    def _on_bon_selected(self) -> None:
        row = self.bons_table.currentRow()
        if 0 <= row < len(self._filtered_bons):
            bon = self._filtered_bons[row]
            self._selected_bon_key = bon["bon_key"]
            self._render_bon_detail(bon)
        else:
            self._render_bon_detail(None)

    def _on_bon_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._filtered_bons):
            bon = self._filtered_bons[row]
            oid = int(bon.get("order_id") or bon.get("Order_ID") or 0)
            if oid <= 0:
                return
            from ui.widgets.versement.bon_unified_detail_dialog import BonUnifiedDetailDialog

            payload = {
                "Order_ID": oid,
                "Order_Number": bon.get("bon_number") or bon.get("Order_Number"),
                "Client_ID": bon.get("client_id") or bon.get("Client_ID") or self._active_client_id,
                "Client_Name": (self._client_info or {}).get("Client_Name") or "",
                "Total_Amount_TTC": bon.get("total_ttc") or 0.0,
                "Amount_Paid_So_Far": bon.get("total_paid") or 0.0,
            }
            dlg = BonUnifiedDetailDialog(
                data_manager=self.data_manager,
                bon_data=payload,
                current_user=getattr(self.data_manager, "current_user", None) or {},
                read_only=True,
                initial_tab=2,
                parent=self,
            )
            dlg.exec()

    def _render_bon_detail(self, bon: Optional[Dict[str, Any]]) -> None:
        cur = tr("clients.tab.currency")
        if not bon:
            self.lbl_det_title.setText(tr("clients.activity.detail_title_none"))
            self.lbl_det_meta.setText("")
            self.lbl_det_progress.setText("")
            self.bar_det_progress.setValue(0)
            self.bar_det_progress.setVisible(False)
            self.lbl_det_products.setText(tr("clients.activity.detail_products_title", count=0))
            self.lbl_det_payments.setText(tr("clients.activity.detail_payments_title", count=0))
            self.products_table.setRowCount(0)
            self.products_stack.setCurrentWidget(self.lbl_products_empty)
            self.bon_pay_table.setRowCount(0)
            self.bon_pay_stack.setCurrentWidget(self.lbl_bon_pay_empty)
            return

        self.lbl_det_title.setText(tr("clients.activity.detail_bon_header", bon_no=bon["bon_number"]))
        meta_parts = []
        btype = bon.get("bond_type") or "INVOICE_POS"
        meta_parts.append(tr(f"clients.activity.bon_types.{btype}"))
        if bon.get("invoice_no") and bon["invoice_no"] != bon["bon_number"]:
            meta_parts.append(tr("clients.activity.detail_invoice_ref", inv=bon["invoice_no"]))
        if bon.get("delivery_address"):
            meta_parts.append(tr("clients.activity.detail_delivery", addr=bon["delivery_address"]))
        if bon.get("is_cancelled") and bon.get("cancellation_reason"):
            meta_parts.append(tr("clients.activity.detail_cancel_reason", reason=bon["cancellation_reason"]))
        self.lbl_det_meta.setText("  •  ".join(meta_parts))

        tot = float(bon.get("total_ttc") or 0.0)
        paid = float(bon.get("total_paid") or 0.0)
        pct = 0 if tot <= 0.01 else min(100, int(round((paid / tot) * 100)))
        self.bar_det_progress.setVisible(not bon.get("is_cancelled"))
        self.bar_det_progress.setValue(pct)
        self.lbl_det_progress.setText(
            tr(
                "clients.activity.detail_progress",
                pct=pct,
                paid=_fmt_money_rtl_safe(paid, cur),
                total=_fmt_money_rtl_safe(tot, cur),
            )
            if not bon.get("is_cancelled")
            else tr("clients.activity.wf_status.CANCELLED")
        )

        # Render Products Table
        prods = bon.get("products") or []
        self.lbl_det_products.setText(tr("clients.activity.detail_products_title", count=len(prods)))
        self.products_table.setRowCount(0)
        if not prods:
            self.products_stack.setCurrentWidget(self.lbl_products_empty)
        else:
            self.products_stack.setCurrentWidget(self.products_table)
            for idx, p in enumerate(prods):
                self.products_table.insertRow(idx)
                name = str(p.get("product_name") or "")
                brand = str(p.get("brand_mark") or "").strip()
                if brand and brand.lower() not in name.lower():
                    name = f"{brand} — {name}"
                it_name = QTableWidgetItem(name)
                it_name.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
                self.products_table.setItem(idx, 0, it_name)

                ref_bits = [
                    x
                    for x in (
                        p.get("primary_ref") or p.get("barcode"),
                        p.get("color_finish") if str(p.get("color_finish") or "").lower() not in ("", "standard", "-") else "",
                        f"S/N: {p['serials']}" if p.get("serials") else "",
                    )
                    if x
                ]
                it_ref = QTableWidgetItem(" • ".join(ref_bits) if ref_bits else "-")
                it_ref.setForeground(QColor("#475569"))
                self.products_table.setItem(idx, 1, it_ref)

                q_ord = float(p.get("qty_ordered") or 0.0)
                q_disp = float(p.get("qty_dispatched") or 0.0)
                it_qty = QTableWidgetItem(f"{_fmt_qty(q_disp)} / {_fmt_qty(q_ord)}")
                it_qty.setTextAlignment(Qt.AlignCenter)
                it_qty.setFont(QFont("Segoe UI", 9, QFont.Bold))
                it_qty.setForeground(QColor("#16A34A" if q_disp >= q_ord and q_ord > 0 else "#D97706"))
                self.products_table.setItem(idx, 2, it_qty)

                it_pu = QTableWidgetItem(_fmt_money_rtl_safe(float(p.get("unit_price_ttc") or 0.0), cur))
                it_pu.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.products_table.setItem(idx, 3, it_pu)

                it_lt = QTableWidgetItem(_fmt_money_rtl_safe(float(p.get("line_total_ttc") or 0.0), cur))
                it_lt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it_lt.setFont(QFont("Segoe UI", 9, QFont.Bold))
                it_lt.setForeground(QColor("#0E7471"))
                self.products_table.setItem(idx, 4, it_lt)

        # Render Bon-Specific Payments Table
        bpays = bon.get("payments") or []
        self.lbl_det_payments.setText(tr("clients.activity.detail_payments_title", count=len(bpays)))
        self.bon_pay_table.setRowCount(0)
        if not bpays:
            self.bon_pay_stack.setCurrentWidget(self.lbl_bon_pay_empty)
        else:
            self.bon_pay_stack.setCurrentWidget(self.bon_pay_table)
            for idx, bp in enumerate(bpays):
                self.bon_pay_table.insertRow(idx)
                it_d = QTableWidgetItem(bp.get("payment_date") or "-")
                it_d.setTextAlignment(Qt.AlignCenter)
                self.bon_pay_table.setItem(idx, 0, it_d)

                it_m = QTableWidgetItem(str(bp.get("payment_method") or "-"))
                self.bon_pay_table.setItem(idx, 1, it_m)

                it_a = QTableWidgetItem(_fmt_money_rtl_safe(float(bp.get("amount") or 0.0), cur))
                it_a.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it_a.setFont(QFont("Segoe UI", 9, QFont.Bold))
                it_a.setForeground(QColor("#16A34A" if bp.get("status") != "CANCELLED" else "#94A3B8"))
                self.bon_pay_table.setItem(idx, 2, it_a)

                st = str(bp.get("status") or "PAID")
                it_s = QTableWidgetItem(tr(f"clients.activity.pay_status.{st}"))
                it_s.setData(Qt.UserRole + 1, st)
                self.bon_pay_table.setItem(idx, 3, it_s)
