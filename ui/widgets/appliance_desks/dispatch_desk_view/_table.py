# -*- coding: utf-8 -*-

"""Table population and transporter cache mixin for DispatchDeskWidget."""

import qtawesome as qta
from typing import Any, Dict, List
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from i18n import is_rtl, tr
from ui.async_loader import is_sync_test_mode
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ui.widgets.appliance_desks._theme import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS


def _format_compact_date(raw_dt: Any) -> str:
    """Format YYYY-MM-DD HH:mm[:ss] compactly as MM-DD HH:mm to save horizontal table width."""
    s = str(raw_dt or "").strip()
    if len(s) >= 16 and s[4] == "-" and s[7] == "-":
        return s[5:16]
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[5:10]
    return s[:16]


def _clean_display_glyphs(text: Any) -> str:
    """Strip glyphs known to render as tofu boxes under Cairo/Windows fallback fonts."""
    s = str(text or "")
    for ch in ("✓", "⚠", "⏳", "⏰", "🚨", "🛡️", "🛡", "🔥", "🛢", "📥", "📤", "👁️", "👁", "⛔", "🟢", "🟡", "🔴", "🚚", "⬆", "✅", "←", "↩", "🔒", "\ufe0f"):
        if ch in s:
            s = s.replace(ch, "")
    return " ".join(s.split()).strip()


class _DispatchTableMixin:
    """Dispatch bons table rendering and transporters cache loading."""

    @staticmethod
    def _fetch_return_totals_by_oid(data_manager: Any, orders: List[Dict[str, Any]]) -> Dict[int, float]:
        """Single batched lookup for Return_Bonds per Order_ID (runs off the UI thread)."""
        returns_by_oid: Dict[int, float] = {}
        try:
            oids = [int(o.get("Order_ID") or 0) for o in orders if o.get("Order_ID")]
            db = getattr(data_manager, "db", None) if data_manager is not None else None
            if oids and db is not None:
                with db.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    try:
                        ph = ",".join(["%s"] * len(oids))
                        cur.execute(
                            f"""
                            SELECT si.Order_ID, COALESCE(SUM(rb.Total_Return_Value), 0) AS ret_tot
                            FROM Return_Bonds rb
                            INNER JOIN Sales_Invoices si ON si.Invoice_ID = rb.Original_Invoice_ID
                            WHERE si.Order_ID IN ({ph})
                            GROUP BY si.Order_ID
                            """,
                            tuple(oids),
                        )
                        for rr in (cur.fetchall() or []):
                            if isinstance(rr, dict) and rr.get("Order_ID") is not None:
                                returns_by_oid[int(rr["Order_ID"])] = float(rr.get("ret_tot") or 0.0)
                    finally:
                        cur.close()
        except Exception:
            returns_by_oid = {}
        return returns_by_oid

    @staticmethod
    def _fetch_transporters_raw(data_manager: Any) -> List[Dict[str, Any]]:
        """Pure-Python DB read of active transporters (safe on a background worker thread)."""
        transporters: List[Dict[str, Any]] = []
        if data_manager:
            if hasattr(data_manager, "bonds") and hasattr(data_manager.bonds, "get_transporters"):
                try:
                    transporters = data_manager.bonds.get_transporters(active_only=True) or []
                except Exception:
                    transporters = []
            elif hasattr(data_manager, "transporters") and hasattr(data_manager.transporters, "get_all_transporters"):
                try:
                    transporters = data_manager.transporters.get_all_transporters(only_active=True) or []
                except Exception:
                    transporters = []
        return list(transporters)

    def _populate_bons_table(self) -> None:
        self.table.setUpdatesEnabled(False)
        try:
            self._populate_bons_table_body()
        finally:
            self.table.setUpdatesEnabled(True)

    def _populate_bons_table_body(self) -> None:
        self.table.setRowCount(0)
        self._table_be_slips: List[Dict[str, Any]] = []
        show_be = not (hasattr(self, "btn_status_completed") and self.btn_status_completed.isChecked())
        # Filter pre-fetched Bon d'Entrée (BE) slips in memory (ZERO DB queries during table paint!)
        if show_be:
            status_sel = "ALL"
            if self._status_filter_group.checkedButton():
                status_sel = str(self._status_filter_group.checkedButton().property("status_code") or "ALL")
            cached_slips = getattr(self, "_cached_be_slips", None)
            if isinstance(cached_slips, list):
                if status_sel == "PENDING":
                    slips = [
                        s for s in cached_slips
                        if str(s.get("Status") or "PENDING").upper() == "PENDING"
                    ]
                    slips.sort(key=lambda s: (-int(s.get("Is_Urgent") or 0), -int(s.get("Slip_ID") or 0)))
                    self._table_be_slips = slips
                else:
                    self._table_be_slips = list(cached_slips)
            elif is_sync_test_mode():
                db_obj = getattr(self.data_manager, "db", None) if self.data_manager else None
                if db_obj is not None:
                    try:
                        from database.warehouse_slip_manager import list_slips
                        self._table_be_slips = list_slips(
                            limit=50,
                            only_pending=(status_sel == "PENDING"),
                            status_filter=("ARRIVED" if status_sel == "COMPLETED" else None),
                            db=db_obj,
                        )
                    except Exception:
                        self._table_be_slips = []

        be_offset = len(self._table_be_slips)
        has_rows = (be_offset + len(self._dispatch_orders)) > 0
        self.table.setVisible(has_rows)
        self.dispatch_empty_state.setVisible(not has_rows)

        # Reuse batched Return_Bonds lookup computed off the UI thread in refresh_dispatch_queue();
        # only fall back inline when a unit test populates _dispatch_orders directly.
        cached_returns = getattr(self, "_returns_by_oid", None)
        if isinstance(cached_returns, dict):
            returns_by_oid: Dict[int, float] = cached_returns
        elif is_sync_test_mode():
            returns_by_oid = self._fetch_return_totals_by_oid(self.data_manager, self._dispatch_orders)
        else:
            returns_by_oid = {}

        max_action_w = 155
        bold_font = QFont("Segoe UI", 9.5, QFont.Bold)

        for be_idx, slip in enumerate(self._table_be_slips):
            self.table.insertRow(be_idx)
            is_urg = bool(int(slip.get("Is_Urgent") or 0))
            fee_da = int(slip.get("Driver_Fee_DA") or 0)
            stage = str(slip.get("Driver_Stage") or "WAITING").upper()
            acc_t = str(slip.get("Driver_Accepted_At") or "")[11:16]
            way_t = str(slip.get("Driver_OnWay_At") or "")[11:16]

            be_status = str(slip.get("Status") or "PENDING").upper()
            if be_status in ("ARRIVED", "CONFIRMED"):
                done_t = str(slip.get("Updated_At") or slip.get("Created_At") or "")[11:16]
                bl_ref_s = str(slip.get("Warehouse_BL_Ref") or "").strip()
                row_bg_hex, row_border_hex = "#86EFAC", "#059669"
                fg_main = QColor("#065F46")
                status_txt = tr("desks.dispatch.be_status_arrived", time=done_t) + (f" ({bl_ref_s})" if bl_ref_s else "")
                status_fg = QColor("#065F46")
            elif be_status == "CANCELLED":
                row_bg_hex, row_border_hex = "#E2E8F0", "#94A3B8"
                fg_main = QColor("#475569")
                status_txt = tr("desks.dispatch.be_status_cancelled")
                status_fg = QColor("#475569")
            elif stage == "ON_THE_WAY":
                row_bg_hex, row_border_hex = "#BAE6FD", "#0284C7"
                fg_main = QColor("#0C4A6E")
                status_txt = tr("desks.dispatch.be_status_on_way_time", time=way_t) if way_t else tr("desks.dispatch.be_status_on_way")
                status_fg = QColor("#0369A1")
            elif stage == "ACCEPTED":
                row_bg_hex, row_border_hex = "#FDE68A", "#D97706"
                fg_main = QColor("#78350F")
                status_txt = tr("desks.dispatch.be_status_accepted_time", time=acc_t) if acc_t else tr("desks.dispatch.be_status_accepted")
                status_fg = QColor("#92400E")
            elif is_urg:
                row_bg_hex, row_border_hex = "#FECACA", "#DC2626"
                fg_main = QColor("#7F1D1D")
                status_txt = tr("desks.dispatch.be_status_wait_driver_urgent")
                status_fg = QColor("#7F1D1D")
            else:
                row_bg_hex, row_border_hex = "#FEE2E2", "#EF4444"
                fg_main = QColor("#991B1B")
                status_txt = tr("desks.dispatch.be_status_wait_driver")
                status_fg = QColor("#991B1B")

            row_bg = QColor(row_bg_hex)
            sref = str(slip.get("Slip_Ref") or "")
            items = slip.get("items") or []
            tot_q = sum(int(it.get("qty") or 0) for it in items)

            be_created_raw = str(slip.get("Created_At") or "")[:16]
            cells = [
                (sref, True, Qt.AlignCenter, fg_main),
                (_clean_display_glyphs(tr("desks.dispatch.be_col_type")), True, Qt.AlignCenter, fg_main),
                (tr("desks.dispatch.be_col_from", src=slip.get("Source_Short") or "—"), True, Qt.AlignVCenter | Qt.AlignRight, fg_main),
                (_format_compact_date(be_created_raw), True, Qt.AlignCenter, fg_main),
                (tr("desks.dispatch.be_col_items", lines=len(items), qty=tot_q), True, Qt.AlignCenter, fg_main),
                (f"{fee_da} DA" if is_urg else "—", True, Qt.AlignCenter, QColor("#991B1B") if is_urg else fg_main),
                (_clean_display_glyphs(tr("desks.dispatch.be_col_deliv_urgent") if is_urg else tr("desks.dispatch.be_col_deliv")), True, Qt.AlignCenter, QColor("#991B1B") if is_urg else fg_main),
                (str(slip.get("Driver_Name") or "—"), True, Qt.AlignCenter, fg_main),
                (_clean_display_glyphs(status_txt), True, Qt.AlignCenter, status_fg),
            ]
            for col_i, (txt, is_b, align, fg_c) in enumerate(cells):
                it = QTableWidgetItem(txt)
                it.setTextAlignment(align)
                it.setData(Qt.BackgroundRole, row_bg)
                it.setForeground(fg_c)
                if is_b:
                    it.setFont(bold_font)
                if col_i == 3 and be_created_raw:
                    it.setToolTip(be_created_raw)
                elif col_i in (2, 6, 7, 8):
                    it.setToolTip(txt)
                self.table.setItem(be_idx, col_i, it)

            aw = QWidget()
            aw.setStyleSheet(
                f"background-color: {row_bg_hex}; border-left: 4px solid {row_border_hex};"
            )
            al = QHBoxLayout(aw)
            al.setContentsMargins(4, 3, 4, 3)
            al.setSpacing(4)
            if be_status in ("ARRIVED", "CONFIRMED"):
                btn_in = QPushButton(_clean_display_glyphs(tr("desks.dispatch.be_btn_locked")))
                btn_in.setObjectName("BtnDispatchBeAction")
                btn_in.setIcon(get_duotone_icon("eye_open", 13))
                btn_in.setIconSize(QSize(13, 13))
                btn_in.setStyleSheet(
                    "QPushButton#BtnDispatchBeAction { background:#FFFFFF; color:#065F46; border:1.5px solid #059669; "
                    "border-radius:6px; padding:0 7px; font-size:11px; font-weight:800; }"
                    "QPushButton#BtnDispatchBeAction:hover { background:#DCFCE7; }"
                )
            elif be_status == "CANCELLED":
                btn_in = QPushButton(_clean_display_glyphs(tr("desks.dispatch.be_btn_cancelled")))
                btn_in.setObjectName("BtnDispatchBeAction")
                btn_in.setStyleSheet(
                    "QPushButton#BtnDispatchBeAction { background:#FFFFFF; color:#64748B; border:1px solid #94A3B8; "
                    "border-radius:6px; padding:0 7px; font-size:11px; font-weight:700; }"
                    "QPushButton#BtnDispatchBeAction:hover { background:#E2E8F0; }"
                )
            else:
                btn_in = QPushButton(_clean_display_glyphs(tr("desks.dispatch.be_btn_confirm_in")))
                btn_in.setObjectName("BtnDispatchBeAction")
                btn_in.setIcon(get_duotone_icon("check_white", 13))
                btn_in.setIconSize(QSize(13, 13))
                btn_bg = "#B91C1C" if is_urg else "#047857"
                btn_hv = "#991B1B" if is_urg else "#065F46"
                btn_in.setStyleSheet(
                    f"QPushButton#BtnDispatchBeAction {{ background:{btn_bg}; color:#FFFFFF; border:none; border-radius:6px; "
                    "padding:0 7px; font-size:11px; font-weight:800; }"
                    f"QPushButton#BtnDispatchBeAction:hover {{ background:{btn_hv}; }}"
                )
            btn_in.setFixedHeight(32)
            btn_in.setCursor(Qt.PointingHandCursor)
            sid = int(slip.get("Slip_ID") or 0)
            btn_in.clicked.connect(lambda _=False, x=sid: self._open_entree_magasin(initial_slip_id=x))
            al.addWidget(btn_in)
            self.table.setCellWidget(be_idx, 9, aw)
            hw = aw.sizeHint().width() + 8
            if hw > max_action_w:
                max_action_w = hw

        if show_be and hasattr(self, "btn_entree_magasin"):
            base_be = tr("desks.dispatch.btn_entree_magasin")
            self.btn_entree_magasin.setText(f"{base_be} ({be_offset})" if be_offset > 0 else base_be)
        elif hasattr(self, "_apply_entree_badge_ui"):
            self._apply_entree_badge_ui(int(getattr(self, "_pending_be_count", 0) or 0))

        for ord_idx, order in enumerate(self._dispatch_orders):
            row_idx = be_offset + ord_idx
            self.table.insertRow(row_idx)
            is_comp = self._is_order_completed(order)
            short_t = self._order_short_type(order)
            ord_num = str(order.get("Order_Number") or f"#{order.get('Order_ID', '')}")
            client_name = str(order.get("Client_Name") or tr("desks.dispatch.client_walkin"))
            d_mode_row = str(order.get("Delivery_Mode") or "").upper()
            d_phone_row = str(order.get("Delivery_Phone") or "").strip()
            phone = (d_phone_row if (d_mode_row == "WITH_DELIVERY" and d_phone_row) else str(order.get("Client_Phone") or d_phone_row or "")).strip()
            client_disp = f"{client_name} ({phone})" if phone else client_name
            date_full = str(order.get("Order_Date") or "")[:16]
            date_disp = _format_compact_date(date_full)

            lines = order.get("lines") or []
            total_units = sum(int(l.get("Quantity_Ordered") or 0) for l in lines)
            disp_units = sum(int(l.get("Quantity_Dispatched") or 0) for l in lines)
            if is_comp and disp_units == 0 and total_units > 0:
                disp_units = total_units
            articles_disp = tr("desks.dispatch.articles_fmt", disp=disp_units, total=total_units, refs=len(lines))
            total_ttc = float(order.get("Total_Amount_TTC") or 0.0)

            disp_ord_num = f"\u2066{ord_num}\u2069" if (is_rtl() and ord_num) else ord_num
            it_num = QTableWidgetItem(disp_ord_num)
            it_num.setFont(bold_font)
            it_num.setData(Qt.UserRole, order)
            self.table.setItem(row_idx, 0, it_num)

            it_type = QTableWidgetItem(short_t)
            it_type.setTextAlignment(Qt.AlignCenter)
            it_type.setFont(bold_font)
            type_colors = {"PC": "#0F766E", "PL": "#B45309", "CR": "#1D4ED8"}
            it_type.setForeground(QColor(type_colors.get(short_t, "#334155")))
            self.table.setItem(row_idx, 1, it_type)

            it_cli = QTableWidgetItem(client_disp)
            it_cli.setToolTip(client_disp)
            self.table.setItem(row_idx, 2, it_cli)

            it_date = QTableWidgetItem(f"\u2066{date_disp}\u2069" if date_disp else "")
            it_date.setTextAlignment(Qt.AlignCenter)
            it_date.setFont(QFont("Segoe UI", 8.5))
            it_date.setForeground(QColor("#475569"))
            if date_full:
                it_date.setToolTip(date_full)
            self.table.setItem(row_idx, 3, it_date)

            it_art = QTableWidgetItem(articles_disp)
            it_art.setTextAlignment(Qt.AlignCenter)
            it_art.setFont(QFont("Segoe UI", 8.5))
            if lines:
                tip_lines = []
                for ln in lines:
                    bc = str(ln.get("Barcode") or ln.get("Manuf_Cat_No") or "").strip()
                    pname = str(ln.get("Product_Name") or "").strip()
                    q_ord = int(ln.get("Quantity_Ordered") or 0)
                    tip_lines.append(f"[{bc}] {pname} × {q_ord}" if bc else f"{pname} × {q_ord}")
                it_art.setToolTip("\n".join(tip_lines))
            self.table.setItem(row_idx, 4, it_art)

            it_tot = QTableWidgetItem(f"\u2066{format_money(total_ttc)} DA\u2069")
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(row_idx, 5, it_tot)

            # Column 6: Delivery summary + full tooltip
            d_mode = str(order.get("Delivery_Mode") or "").upper()
            d_payer = str(order.get("Delivery_Cost_Payer") or "").upper()
            d_sched = str(order.get("Delivery_Schedule_Type") or "").upper()
            d_req = str(order.get("Delivery_Requested_At") or "")[:16]
            d_addr = str(order.get("Delivery_Address") or "").strip()
            d_phone = str(order.get("Delivery_Phone") or "").strip()
            d_notes = str(order.get("Delivery_Notes") or "").strip()
            is_bring_up = self._is_bring_up_order(order)
            deliv_bg = "#F1F5F9"
            deliv_border = "#CBD5E1"
            deliv_bold = True
            if d_mode == "WITH_DELIVERY":
                payer_lbl = tr("desks.order.delivery_payer_magasin") if d_payer == "MAGASIN" else tr("desks.order.delivery_payer_client")
                sched_lbl = (
                    tr("desks.order.delivery_on_call_short")
                    if d_sched == "ON_CALL"
                    else (
                        tr("desks.order.delivery_on_store_call_short")
                        if d_sched == "ON_STORE_CALL"
                        else (d_req or "")
                    )
                )
                parts = [tr("desks.order.btn_with_delivery"), payer_lbl]
                if is_bring_up:
                    parts.insert(0, tr("desks.dispatch.badge_bring_up"))
                if d_addr:
                    parts.append(d_addr)
                if sched_lbl:
                    parts.append(sched_lbl)
                if d_phone:
                    parts.append(d_phone)
                deliv_short = " • ".join(p for p in parts if p)
                tip_parts = list(parts)
                if is_bring_up:
                    tip_parts.insert(0, tr("desks.dispatch.badge_bring_up_tip"))
                if d_notes:
                    tip_parts.append(d_notes)
                deliv_tip = "\n".join(tip_parts)
                d_hhmm = d_req[11:16] if len(d_req) >= 16 and ":" in d_req[11:16] else ""
                d_day_label = ""
                d_is_overdue = False
                if len(d_req) >= 10 and d_req[4] == "-" and d_req[7] == "-":
                    try:
                        from datetime import date as _d_cls
                        _tgt = _d_cls.fromisoformat(d_req[:10])
                        _delta = (_tgt - _d_cls.today()).days
                        if _delta == 0:
                            d_day_label = f"{tr('desks.dispatch.day_today')} {d_hhmm}".strip()
                        elif _delta == 1:
                            d_day_label = f"{tr('desks.dispatch.day_tomorrow')} {d_hhmm}".strip()
                        elif _delta == 2:
                            d_day_label = f"{tr('desks.dispatch.day_after_tomorrow')} {d_hhmm}".strip()
                        elif _delta < 0:
                            d_day_label = f"{_tgt.strftime('%d/%m')} • {d_hhmm}".strip(" •")
                            d_is_overdue = True
                        else:
                            d_day_label = f"{_tgt.strftime('%d/%m')} • {d_hhmm}".strip(" •")
                    except Exception:
                        d_day_label = d_hhmm
                else:
                    d_day_label = d_hhmm
                _with_deliv = tr("desks.order.btn_with_delivery")
                if is_comp and self._is_delivery_delivered(order):
                    deliv_pill_text = f"{_with_deliv}\n{tr('desks.dispatch.pill_reached_client')}"
                    deliv_color = "#047857"
                    deliv_bg = "#D1FAE5"
                    deliv_border = "#6EE7B7"
                elif self._is_returned_to_shop(order):
                    deliv_pill_text = f"{_with_deliv}\n{tr('desks.dispatch.pill_returned_resched')}"
                    deliv_color = "#B45309"
                    deliv_bg = "#FEF3C7"
                    deliv_border = "#F59E0B"
                elif is_comp:
                    deliv_pill_text = f"{_with_deliv}\n{tr('desks.dispatch.pill_in_delivery')}"
                    deliv_color = "#1D4ED8"
                    deliv_bg = "#DBEAFE"
                    deliv_border = "#93C5FD"
                elif self._is_urgent_order(order):
                    deliv_pill_text = f"{_with_deliv}\n{tr('desks.dispatch.pill_urgent_now')}"
                    deliv_color = "#B91C1C"
                    deliv_bg = "#FEE2E2"
                    deliv_border = "#F87171"
                elif self._is_client_called_order(order):
                    _sub = tr("desks.dispatch.pill_ready_time", time=d_day_label) if d_day_label else tr("desks.dispatch.pill_ready_exit")
                    deliv_pill_text = f"{_with_deliv}\n{_sub}"
                    deliv_color = "#047857"
                    deliv_bg = "#D1FAE5"
                    deliv_border = "#6EE7B7"
                elif d_sched == "ON_CALL":
                    _sub = tr("desks.dispatch.pill_shop_on_call") if is_bring_up else tr("desks.dispatch.pill_wait_client_call")
                    deliv_pill_text = f"{_with_deliv} • {tr('desks.dispatch.pill_unscheduled')}\n{_sub}"
                    deliv_color = "#B45309"
                    deliv_bg = "#FEF3C7"
                    deliv_border = "#FCD34D"
                elif d_is_overdue and d_day_label:
                    deliv_pill_text = f"{_with_deliv} • {tr('desks.dispatch.pill_scheduled')}\n{tr('desks.dispatch.pill_overdue', time=d_day_label)}"
                    deliv_color = "#C2410C"
                    deliv_bg = "#FFEDD5"
                    deliv_border = "#FB923C"
                elif is_bring_up:
                    _sub = tr("desks.dispatch.pill_shop_time", time=d_day_label) if d_day_label else tr("desks.dispatch.pill_shop_delivery")
                    _tag = tr("desks.dispatch.pill_scheduled") if d_day_label else tr("desks.dispatch.pill_unscheduled")
                    deliv_pill_text = f"{_with_deliv} • {_tag}\n{_sub}"
                    deliv_color = "#6D28D9"
                    deliv_bg = "#EDE9FE"
                    deliv_border = "#C4B5FD"
                else:
                    if d_day_label:
                        deliv_pill_text = f"{_with_deliv} • {tr('desks.dispatch.pill_scheduled')}\n{d_day_label}"
                    else:
                        deliv_pill_text = f"{_with_deliv}\n{tr('desks.dispatch.pill_unscheduled')}"
                    deliv_color = "#0F766E"
                    deliv_bg = "#CCFBF1"
                    deliv_border = "#5EEAD4"
            elif is_bring_up:
                deliv_short = tr("desks.dispatch.badge_bring_up")
                deliv_pill_text = (
                    tr("desks.dispatch.pill_delivered_shop")
                    if (is_comp and self._is_delivery_delivered(order))
                    else deliv_short
                )
                deliv_tip = tr("desks.dispatch.badge_bring_up_tip")
                if is_comp and self._is_delivery_delivered(order):
                    deliv_color = "#047857"
                    deliv_bg = "#D1FAE5"
                    deliv_border = "#6EE7B7"
                else:
                    deliv_color = "#6D28D9"
                    deliv_bg = "#EDE9FE"
                    deliv_border = "#C4B5FD"
            else:
                # Never fall back to Clients.Address when Delivery_Mode != WITH_DELIVERY (Video 5 & 9)
                deliv_short = tr("desks.dispatch.sans_livraison")
                if is_comp:
                    deliv_pill_text = (
                        "تم التسليم • بدون توصيل" if is_rtl() else "Livré • Sans livraison"
                    )
                    deliv_tip = deliv_pill_text
                    deliv_color = "#047857"
                    deliv_bg = "#D1FAE5"
                    deliv_border = "#6EE7B7"
                    deliv_bold = True
                else:
                    deliv_pill_text = deliv_short
                    deliv_tip = tr("desks.dispatch.sans_livraison")
                    deliv_color = "#DC2626"
                    deliv_bg = "#FEF2F2"
                    deliv_border = "#FCA5A5"
                    deliv_bold = True
            it_deliv = QTableWidgetItem("")
            it_deliv.setTextAlignment(Qt.AlignCenter)
            if deliv_tip:
                it_deliv.setToolTip(deliv_tip)
            self.table.setItem(row_idx, 6, it_deliv)

            deliv_wrap = QWidget()
            deliv_wrap.setStyleSheet("background: transparent;")
            deliv_lay = QHBoxLayout(deliv_wrap)
            deliv_lay.setContentsMargins(2, 2, 2, 2)
            deliv_lay.setAlignment(Qt.AlignCenter)

            pill_frame = QFrame()
            pill_frame.setObjectName("DispatchDelivPill")
            pill_frame.setToolTip(deliv_tip)
            pill_frame.setStyleSheet(
                f"QFrame#DispatchDelivPill {{ background:{deliv_bg}; "
                f"border:1.5px solid {deliv_border}; border-radius:9px; padding:0px; }}"
                "QFrame#DispatchDelivPill QLabel { border:none; background:transparent; padding:0px; margin:0px; }"
            )
            pill_v = QVBoxLayout(pill_frame)
            pill_v.setContentsMargins(6, 3, 6, 3)
            pill_v.setSpacing(1)
            pill_v.setAlignment(Qt.AlignCenter)

            pill_entries = [
                (_clean_display_glyphs(ln), "BASE")
                for ln in str(deliv_pill_text or "").splitlines()
                if _clean_display_glyphs(ln)
            ]
            if "[BACS_GAZ_NATUREL]" in d_notes:
                pill_entries.append(("غاز طبيعي", "GAS_NAT"))
            elif "[BACS_BOUTEILLE]" in d_notes:
                pill_entries.append(("غاز القارورة", "GAS_BUT"))

            _ret_amt = float(returns_by_oid.get(int(order.get("Order_ID") or 0), 0.0))
            if _ret_amt > 0.01:
                _ord_tot_v = float(order.get("Total_Amount_TTC") or 0.0)
                _lines_tot_v = sum(
                    max(1, int(l.get("Quantity_Ordered") or 1)) * float(l.get("Unit_Price_TTC") or 0.0)
                    for l in lines
                )
                _is_ret_total = (
                    (_lines_tot_v > 0.0 and _ret_amt >= _lines_tot_v - 0.01)
                    or (_ord_tot_v > 0.0 and _ret_amt >= _ord_tot_v - 0.01)
                )
                if _is_ret_total:
                    deliv_bg, deliv_border, deliv_color = "#FEE2E2", "#DC2626", "#991B1B"
                    ret_lbl = "مُرجَع بالكامل" if is_rtl() else "Retourné complet"
                    pill_entries.append((ret_lbl, "RET_TOTAL"))
                else:
                    deliv_bg, deliv_border, deliv_color = "#FEF3C7", "#D97706", "#92400E"
                    ret_lbl = "مُرجَع جزئياً" if is_rtl() else "Retourné partiel"
                    pill_entries.append((ret_lbl, "RET_PARTIAL"))
                pill_frame.setStyleSheet(
                    f"QFrame#DispatchDelivPill {{ background:{deliv_bg}; "
                    f"border:2px solid {deliv_border}; border-radius:9px; padding:0px; }}"
                    "QFrame#DispatchDelivPill QLabel { border:none; background:transparent; padding:0px; margin:0px; }"
                )
                ret_tip_line = f"{ret_lbl} ({format_money(_ret_amt)} DA)"
                deliv_tip = f"{deliv_tip}\n{ret_tip_line}" if deliv_tip else ret_tip_line
                pill_frame.setToolTip(deliv_tip)
                it_deliv.setToolTip(deliv_tip)

            if not pill_entries:
                pill_entries = [("", "BASE")]
            for li, (ln_txt, ln_kind) in enumerate(pill_entries):
                sub_lbl = QLabel(ln_txt)
                sub_lbl.setAlignment(Qt.AlignCenter)
                sub_lbl.setMinimumHeight(15)
                sub_lbl.setToolTip(deliv_tip)
                if ln_kind == "GAS_NAT":
                    sub_lbl.setStyleSheet(
                        "color:#B45309; font-size:9.5px; font-weight:800;"
                    )
                elif ln_kind == "GAS_BUT":
                    sub_lbl.setStyleSheet(
                        "color:#0F766E; font-size:9.5px; font-weight:800;"
                    )
                elif ln_kind == "RET_TOTAL":
                    sub_lbl.setStyleSheet(
                        "color:#991B1B; font-size:10px; font-weight:900;"
                    )
                elif ln_kind == "RET_PARTIAL":
                    sub_lbl.setStyleSheet(
                        "color:#92400E; font-size:10px; font-weight:900;"
                    )
                elif len(pill_entries) == 1:
                    sub_lbl.setStyleSheet(
                        f"color:{deliv_color}; font-size:10.5px; font-weight:800;"
                    )
                elif len(ln_txt) > 22:
                    sub_lbl.setStyleSheet(
                        f"color:{deliv_color}; font-size:8.8px; font-weight:700;"
                    )
                elif li == 0:
                    sub_lbl.setStyleSheet(
                        f"color:{deliv_color}; font-size:10px; font-weight:800;"
                    )
                else:
                    sub_lbl.setStyleSheet(
                        f"color:{deliv_color}; font-size:10px; font-weight:700;"
                    )
                pill_v.addWidget(sub_lbl)

            deliv_lay.addWidget(pill_frame)
            self.table.setCellWidget(row_idx, 6, deliv_wrap)
            row_h = max(60, 18 * len(pill_entries) + 22)
            self.table.setRowHeight(row_idx, row_h)

            transporter_name = str(order.get("Transporter_Name") or "").strip()
            transporter_phone = str(order.get("Transporter_Phone") or "").strip()

            # Column 7: Clean text cell (only meaningful when Delivery_Mode == WITH_DELIVERY)
            if d_mode == "WITH_DELIVERY" and transporter_name:
                t_disp = f"{transporter_name} ({transporter_phone})" if transporter_phone else transporter_name
                t_color = "#0E7471"
            elif d_mode == "WITH_DELIVERY":
                t_disp = tr("desks.dispatch.transporter_unassigned")
                t_color = "#94A3B8"
            else:
                t_disp = "—"
                t_color = "#94A3B8"
            it_tr = QTableWidgetItem(t_disp)
            it_tr.setTextAlignment(Qt.AlignCenter)
            it_tr.setForeground(QColor(t_color))
            it_tr.setFont(QFont("Segoe UI", 9, QFont.Bold if (d_mode == "WITH_DELIVERY" and transporter_name) else QFont.Normal))
            if d_mode == "WITH_DELIVERY":
                tr_full_tip = f"{t_disp}\n{tr('desks.dispatch.transporter_click_tip')}" if transporter_name else tr("desks.dispatch.transporter_click_tip")
                it_tr.setToolTip(tr_full_tip)
            self.table.setItem(row_idx, 7, it_tr)

            if is_comp:
                exit_no = str(order.get("Exit_Bond_Number") or "")
                doc_tag = tr("desks.dispatch.doc_bon_rouge") if order.get("Exit_Doc_Type") == "BON_ROUGE" else tr("desks.dispatch.doc_bon_sortie")
                exit_part = f" ({exit_no})" if exit_no else ""
                if self._is_delivery_delivered(order):
                    st_text = f"{tr('desks.dispatch.status_delivered')}{exit_part}"
                    st_color = "#047857"
                elif d_mode == "WITH_DELIVERY":
                    st_text = f"{tr('desks.dispatch.pill_in_delivery')}{exit_part}"
                    st_color = "#1D4ED8"
                else:
                    st_text = tr("desks.dispatch.status_completed_fmt", doc_tag=doc_tag, exit_part=exit_part)
                    st_color = "#B91C1C" if order.get("Exit_Doc_Type") == "BON_ROUGE" else "#15803D"
            else:
                q_ord_tot = sum(int(ln.get("Quantity_Ordered") or 0) for ln in lines)
                q_disp_tot = sum(int(ln.get("Quantity_Dispatched") or 0) for ln in lines)
                if q_disp_tot > 0 or str(order.get("Status") or "").upper() == "PARTIALLY_DISPATCHED":
                    st_text = tr("desks.caisse.unified.dispatch_new_items", disp=q_disp_tot, tot=q_ord_tot)
                    st_color = "#B45309"
                else:
                    st_text = tr("desks.dispatch.status_pending")
                    st_color = "#D97706"

            st_clean = _clean_display_glyphs(st_text)
            it_st = QTableWidgetItem(st_clean)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_st.setForeground(QColor(st_color))
            if transporter_name:
                tr_tip = f"{transporter_name} ({transporter_phone})" if transporter_phone else transporter_name
                it_st.setToolTip(f"{st_clean}\n{tr('desks.dispatch_scan.transporter_assigned_badge', name=tr_tip)}")
            else:
                it_st.setToolTip(st_clean)
            self.table.setItem(row_idx, 8, it_st)

            # Calm semantic row tinting for completed bons (leaves red strictly for URGENT / full return / Bon Rouge)
            if is_comp and _ret_amt <= 0.01:
                if self._is_delivery_delivered(order) or d_mode != "WITH_DELIVERY":
                    _row_tint = QColor("#F0FDF4")  # soft emerald: delivered / completed
                else:
                    _row_tint = QColor("#EFF6FF")  # soft sky blue: out with driver
                for _cc in range(9):
                    _it_bg = self.table.item(row_idx, _cc)
                    if _it_bg is not None:
                        _it_bg.setBackground(_row_tint)

            # Action Button Cell
            cell_w = QWidget()
            cell_w.setStyleSheet("background: transparent;")
            cell_lay = QHBoxLayout(cell_w)
            cell_lay.setContentsMargins(1, 3, 1, 3)
            cell_lay.setSpacing(2)
            cell_lay.setAlignment(Qt.AlignCenter)

            if d_mode == "WITH_DELIVERY":
                btn_deliv_info = QPushButton()
                btn_deliv_info.setObjectName("BtnDispatchDelivInfo")
                btn_deliv_info.setIcon(get_duotone_icon("truck_delivery", 13))
                btn_deliv_info.setIconSize(QSize(13, 13))
                btn_deliv_info.setFixedSize(24, 28)
                btn_deliv_info.setCursor(Qt.PointingHandCursor)
                btn_deliv_info.setToolTip(tr("desks.dispatch.btn_delivery_info_tip"))
                btn_deliv_info.setStyleSheet(
                    "QPushButton#BtnDispatchDelivInfo { background:#FFFFFF; border:1px solid #CBD5E1; "
                    "border-radius:6px; padding:0px; min-width:24px; max-width:24px; min-height:28px; max-height:28px; }"
                    "QPushButton#BtnDispatchDelivInfo:hover { background:#F1F5F9; border-color:#94A3B8; }"
                )
                btn_deliv_info.clicked.connect(
                    lambda _=False, o=order: self._open_delivery_info(o)
                )
                cell_lay.addWidget(btn_deliv_info)

            if order.get("Order_ID"):
                already_deliv = self._is_delivery_delivered(order) if is_comp else False
                is_returned_shop = self._is_returned_to_shop(order) if is_comp else False
                if (not is_comp) or (is_returned_shop and not already_deliv):
                    btn_resched = QPushButton(tr("desks.dispatch.btn_modify"))
                    btn_resched.setObjectName("BtnDispatchReschedule")
                    btn_resched.setIcon(get_duotone_icon("edit", 11))
                    btn_resched.setIconSize(QSize(11, 11))
                    btn_resched.setFixedHeight(28)
                    btn_resched.setCursor(Qt.PointingHandCursor)
                    btn_resched.setToolTip(tr("desks.dispatch.btn_modify_tip"))
                    btn_resched.setStyleSheet(
                        "QPushButton#BtnDispatchReschedule { background:#EFF6FF; color:#1D4ED8; "
                        "border:1px solid #93C5FD; border-radius:6px; padding:0 4px; font-size:10px; font-weight:700; "
                        "min-height:26px; max-height:28px; }"
                        "QPushButton#BtnDispatchReschedule:hover { background:#DBEAFE; border-color:#2563EB; }"
                    )
                    btn_resched.clicked.connect(
                        lambda _=False, o=order, comp=is_comp: self._reschedule_delivery(o, is_completed=comp)
                    )
                    cell_lay.addWidget(btn_resched)

                if is_comp and d_mode == "WITH_DELIVERY":
                    deliv_trace = self._delivered_trace_line(order)
                    if already_deliv or not is_returned_shop:
                        btn_deliv_done = QPushButton(
                            tr("desks.dispatch.btn_delivered_done")
                            if already_deliv
                            else tr("desks.dispatch.btn_confirm_arrival")
                        )
                        btn_deliv_done.setObjectName("BtnDispatchDelivered")
                        btn_deliv_done.setIcon(
                            get_duotone_icon("check_white" if already_deliv else "check", 11)
                        )
                        btn_deliv_done.setIconSize(QSize(11, 11))
                        btn_deliv_done.setFixedHeight(28)
                        btn_deliv_done.setToolTip(deliv_trace or tr("desks.dispatch.delivered_manual_hint"))
                        if already_deliv:
                            btn_deliv_done.setEnabled(False)
                            btn_deliv_done.setCursor(Qt.ArrowCursor)
                            btn_deliv_done.setStyleSheet(
                                "QPushButton#BtnDispatchDelivered { background:#059669; color:#FFFFFF; "
                                "border:1px solid #047857; border-radius:6px; padding:0 5px; font-size:10.5px; font-weight:800; "
                                "min-height:26px; max-height:28px; }"
                                "QPushButton#BtnDispatchDelivered:disabled { background:#059669; color:#FFFFFF; "
                                "border:1px solid #047857; }"
                            )
                        else:
                            btn_deliv_done.setCursor(Qt.PointingHandCursor)
                            btn_deliv_done.setStyleSheet(
                                "QPushButton#BtnDispatchDelivered { background:#ECFDF5; color:#047857; "
                                "border:1px solid #6EE7B7; border-radius:6px; padding:0 5px; font-size:10.5px; font-weight:700; "
                                "min-height:26px; max-height:28px; }"
                                "QPushButton#BtnDispatchDelivered:hover { background:#D1FAE5; border-color:#059669; }"
                            )
                            btn_deliv_done.clicked.connect(
                                lambda _=False, o=order, comp=is_comp: self._mark_delivery_delivered(o, is_completed=comp)
                            )
                        cell_lay.addWidget(btn_deliv_done)

                    if not already_deliv and d_mode == "WITH_DELIVERY" and not is_returned_shop:
                        btn_ret_shop = QPushButton(tr("desks.dispatch.btn_return_shop"))
                        btn_ret_shop.setObjectName("BtnDispatchReturnShop")
                        btn_ret_shop.setIcon(get_duotone_icon("return_arrow", 11))
                        btn_ret_shop.setIconSize(QSize(11, 11))
                        btn_ret_shop.setFixedHeight(28)
                        btn_ret_shop.setCursor(Qt.PointingHandCursor)
                        btn_ret_shop.setToolTip(tr("desks.dispatch.btn_return_shop_tip"))
                        btn_ret_shop.setStyleSheet(
                            "QPushButton#BtnDispatchReturnShop { background:#FFFBEB; color:#B45309; "
                            "border:1px solid #FCD34D; border-radius:6px; padding:0 5px; font-size:10.5px; font-weight:800; "
                            "min-height:26px; max-height:28px; }"
                            "QPushButton#BtnDispatchReturnShop:hover { background:#FEF3C7; border-color:#D97706; }"
                        )
                        btn_ret_shop.clicked.connect(
                            lambda _=False, o=order: self._mark_returned_to_shop(o)
                        )
                        cell_lay.addWidget(btn_ret_shop)

            btn_open = QPushButton(tr("desks.dispatch.btn_view_pdf") if is_comp else tr("desks.dispatch.btn_scan_bon"))
            btn_open.setObjectName("BtnDispatchOpen")
            btn_open.setIcon(get_duotone_icon("print" if is_comp else "barcode_scan_white", 11))
            btn_open.setIconSize(QSize(11, 11))
            btn_open.setFixedHeight(28)
            btn_open.setCursor(Qt.PointingHandCursor)
            if is_comp:
                btn_open.setStyleSheet(
                    "QPushButton#BtnDispatchOpen { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
                    "border-radius:6px; padding:0 4px; font-size:10px; font-weight:700; min-height:26px; max-height:28px; }"
                    "QPushButton#BtnDispatchOpen:hover { background:#F1F5F9; border-color:#94A3B8; color:#0F172A; }"
                )
            else:
                btn_open.setStyleSheet(
                    "QPushButton#BtnDispatchOpen { background:#0D9488; color:#FFFFFF; border:1px solid #0F766E; "
                    "border-radius:6px; padding:0 4px; font-size:10px; font-weight:700; min-height:26px; max-height:28px; }"
                    "QPushButton#BtnDispatchOpen:hover { background:#0F766E; border-color:#115E59; }"
                )
            btn_open.clicked.connect(lambda _=False, o=order: self.open_bon_scan_dialog(o))
            cell_lay.addWidget(btn_open)

            self.table.setCellWidget(row_idx, 9, cell_w)
            hint_w = cell_w.sizeHint().width() + 12
            if hint_w > max_action_w:
                max_action_w = hint_w

        # Keep Status compact and Action dynamically sized so all 10 cols fit unclipped at 1300x700 (AR & FR)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(8, QHeaderView.Interactive)
        self.table.setColumnWidth(8, 88)
        self.table.setColumnWidth(9, min(max_action_w, 200) if not any(
            self._is_order_completed(o) and str(o.get("Delivery_Mode") or "").upper() == "WITH_DELIVERY"
            and not self._is_delivery_delivered(o) and not self._is_returned_to_shop(o)
            for o in self._dispatch_orders
        ) else max_action_w)

        if has_rows:
            self.table.selectRow(0)
            self.table.setCurrentCell(0, 0)
            self.table.scrollToTop()

    def _load_transporters_cache(self) -> None:
        self._transporters_cache = self._fetch_transporters_raw(self.data_manager)
