# -*- coding: utf-8 -*-

"""Route card rendering mixin for RoutePlannerDialog."""

from __future__ import annotations

from typing import Any, Dict
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)
from i18n import is_rtl, tr
from ui.formatting import format_money

class _RoutePlannerCardsMixin:
    """Route card and BE slip route card builders for RoutePlannerDialog."""

    def _build_be_slip_route_card(self, slip: Dict[str, Any], merged_with_route: bool = False) -> QFrame:
        is_urg = bool(int(slip.get("Is_Urgent") or 0))
        fee_da = int(slip.get("Driver_Fee_DA") or 0)
        stage = str(slip.get("Driver_Stage") or "WAITING").upper()

        if stage == "ON_THE_WAY":
            bg, br, fg = "#E0F2FE", "#0284C7", "#0C4A6E"
            st_lbl = tr("desks.route_planner.cards.be_stage_on_way")
        elif stage == "ACCEPTED":
            bg, br, fg = "#FEF3C7", "#D97706", "#78350F"
            st_lbl = tr("desks.route_planner.cards.be_stage_accepted")
        elif is_urg:
            bg, br, fg = "#FEF2F2", "#DC2626", "#7F1D1D"
            st_lbl = tr("desks.route_planner.cards.be_stage_urgent_wait")
        elif merged_with_route:
            bg, br, fg = "#D1FAE5", "#059669", "#064E3B"
            st_lbl = tr("desks.route_planner.cards.be_stage_merged")
        else:
            bg, br, fg = "#ECFDF5", "#059669", "#064E3B"
            st_lbl = tr("desks.route_planner.cards.be_stage_wait")

        from PySide6.QtWidgets import QSizePolicy
        card = QFrame()
        card.setObjectName("BeWallCard")
        card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        card.setStyleSheet(
            "QFrame#BeWallCard { background:#FFFFFF; border:3px solid #0F172A; border-radius:14px; }"
            "QLabel { border:none; background:transparent; }"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(7)

        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        title_txt = (
            tr("desks.route_planner.cards.be_title_urgent", ref=slip.get("Slip_Ref"))
            if is_urg
            else tr("desks.route_planner.cards.be_title_normal", ref=slip.get("Slip_Ref"))
        )
        lbl_t = QLabel(title_txt)
        lbl_t.setStyleSheet(f"font-size:14.5px; font-weight:900; color:{fg};")
        hdr.addWidget(lbl_t)
        hdr.addStretch()

        if is_urg:
            lbl_fee = QLabel(
                tr("desks.route_planner.cards.driver_fee_badge", fee=f"{fee_da:,}".replace(",", " "))
            )
            lbl_fee.setStyleSheet(
                "background:#DC2626; color:#FFFFFF; border-radius:6px; padding:4px 10px; font-size:12px; font-weight:800;"
            )
            hdr.addWidget(lbl_fee)
        lbl_st = QLabel(st_lbl)
        lbl_st.setStyleSheet(
            f"background:{bg}; color:{fg}; border:1px solid {br}; border-radius:6px; "
            "padding:4px 10px; font-size:11.5px; font-weight:800;"
        )
        hdr.addWidget(lbl_st)
        lay.addLayout(hdr)

        # Clean structured 2-row summary instead of one cramped blob line
        meta_row = QHBoxLayout()
        meta_row.setSpacing(16)
        lbl_src = QLabel(tr("desks.route_planner.cards.be_source_html", source=slip.get("Source_Short") or "—"))
        lbl_src.setStyleSheet("font-size:12.5px; color:#1E293B;")
        lbl_drv = QLabel(tr("desks.route_planner.cards.be_driver_html", driver=slip.get("Driver_Name") or "—"))
        lbl_drv.setStyleSheet("font-size:12.5px; color:#1E293B;")
        meta_row.addWidget(lbl_src)
        meta_row.addWidget(lbl_drv)
        if slip.get("Pickup_OTP"):
            lbl_otp = QLabel(tr("desks.route_planner.cards.be_otp_html", otp=slip.get("Pickup_OTP")))
            meta_row.addWidget(lbl_otp)
        meta_row.addStretch()
        lay.addLayout(meta_row)

        items_txt = "   •   ".join(f"<b>{it.get('name')}</b> ×{it.get('qty')}" for it in (slip.get("items") or []))
        items_box = QLabel(tr("desks.route_planner.cards.be_items_html", items=items_txt or "—"))
        items_box.setWordWrap(True)
        items_box.setStyleSheet(
            "background:#F8FAFC; border:1px solid #E2E8F0; border-radius:7px; padding:7px 10px; font-size:12.5px; color:#0F172A;"
        )
        lay.addWidget(items_box)

        bot = QHBoxLayout()
        bot.addStretch()
        btn_wa = QPushButton(tr("desks.route_planner.cards.btn_wa_approved_driver"))
        btn_wa.setFixedHeight(32)
        btn_wa.setCursor(Qt.PointingHandCursor)
        btn_wa.setStyleSheet(
            "QPushButton { background:#DCFCE7; color:#166534; border:1.5px solid #16A34A; "
            "border-radius:7px; padding:0 12px; font-size:11.5px; font-weight:800; }"
            "QPushButton:hover { background:#BBF7D0; }"
        )
        btn_wa.clicked.connect(lambda _=False, sl=slip: self._send_be_slip_whatsapp(sl))
        bot.addWidget(btn_wa)
        lay.addLayout(bot)
        return card

    def _send_be_slip_whatsapp(self, slip: Dict[str, Any]) -> None:
        from urllib.parse import quote
        from PySide6.QtWidgets import QApplication
        is_urg = bool(int(slip.get("Is_Urgent") or 0))
        fee_da = int(slip.get("Driver_Fee_DA") or 0)
        title_key = (
            "desks.route_planner.cards.wa_be_title_urgent"
            if is_urg
            else "desks.route_planner.cards.wa_be_title_normal"
        )
        lines = [
            tr(title_key, ref=slip.get("Slip_Ref")),
            tr(
                "desks.route_planner.cards.wa_be_source",
                source=slip.get("Source_Short"),
                address=slip.get("Source_Address") or "",
            ),
            tr("desks.route_planner.cards.wa_be_driver", driver=slip.get("Driver_Name") or "—"),
        ]
        if is_urg:
            lines.append(tr("desks.route_planner.cards.wa_be_fee", fee=fee_da))
        if slip.get("Pickup_OTP"):
            lines.append(tr("desks.route_planner.cards.wa_be_otp", otp=slip.get("Pickup_OTP")))
        lines.append(tr("desks.route_planner.cards.wa_be_items_hdr"))
        for it in slip.get("items") or []:
            lines.append(f"  • {it.get('name')} ×{it.get('qty')}")
        msg = "\n".join(lines)
        QApplication.clipboard().setText(msg)

        drv_id = slip.get("Driver_ID")
        raw_phone = ""
        for t in self._transporters:
            if drv_id and int(t.get("Transporter_ID") or 0) == int(drv_id):
                raw_phone = str(t.get("Phone") or "")
                break
        digits = "".join(ch for ch in raw_phone if ch.isdigit())
        if digits.startswith("0") and len(digits) == 10:
            digits = "213" + digits[1:]
        elif not digits.startswith("213"):
            digits = ""
        QDesktopServices.openUrl(QUrl(f"https://wa.me/{digits}?text={quote(msg)}" if digits else f"https://wa.me/?text={quote(msg)}"))

    def _build_route_card(self, route_idx: int, route: Dict[str, Any]) -> QFrame:
        from PySide6.QtWidgets import QSizePolicy
        card = QFrame()
        card.setObjectName("RouteWallCard")
        card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        card.setStyleSheet(
            "QFrame#RouteWallCard { background:#FFFFFF; border:3px solid #0F172A; border-radius:14px; }"
            "QLabel { border:none; background:transparent; }"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(8)

        # Single crisp top header row (title + stop count + COD badge)
        top_hdr = QHBoxLayout()
        top_hdr.setSpacing(10)
        urg_prefix = "🚨 " if route["has_urgent"] else "🚚 "
        lbl_r = QLabel(
            tr(
                "desks.route_planner.cards.route_title",
                prefix=urg_prefix,
                idx=route_idx,
                corridor=route["corridor_label"],
            )
        )
        lbl_r.setWordWrap(False)
        lbl_r.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        lbl_r.setStyleSheet(
            f"background:{route['bg']}; color:{route['color']}; border-radius:7px; "
            "padding:4px 12px; font-size:13.5px; font-weight:900;"
        )
        top_hdr.addWidget(lbl_r)
        top_hdr.addStretch(1)

        lbl_meta = QLabel(tr("desks.route_planner.cards.stops_badge", count=route["unique_stops"]))
        lbl_meta.setStyleSheet(
            "background:#F1F5F9; color:#1E293B; border:1px solid #CBD5E1; border-radius:7px; "
            "padding:5px 10px; font-size:12px; font-weight:800;"
        )
        top_hdr.addWidget(lbl_meta)

        if route["cod_total"] > 0.01:
            lbl_cod = QLabel(
                tr("desks.route_planner.cards.cod_due_badge", amount=format_money(route["cod_total"]))
            )
            lbl_cod.setStyleSheet(
                "background:#FEE2E2; color:#991B1B; border:1px solid #FCA5A5; border-radius:7px; "
                "padding:5px 10px; font-size:12px; font-weight:800;"
            )
            top_hdr.addWidget(lbl_cod)
        else:
            lbl_cod = QLabel(tr("desks.route_planner.cards.cod_paid_badge"))
            lbl_cod.setStyleSheet(
                "background:#DCFCE7; color:#065F46; border:1px solid #86EFAC; border-radius:7px; "
                "padding:5px 10px; font-size:12px; font-weight:800;"
            )
            top_hdr.addWidget(lbl_cod)
        lay.addLayout(top_hdr)

        pickup_srcs = route.get("pickup_sources") or []
        if pickup_srcs:
            lbl_map = {
                "JIJEL_CASINO": tr("desks.route_planner.cards.pickup_jijel"),
                "ETS_KENIOUA": tr("desks.route_planner.cards.pickup_kenioua"),
            }
            p_tags = "  +  ".join(lbl_map.get(str(s).upper(), str(s)) for s in pickup_srcs)
            lbl_pk = QLabel(tr("desks.route_planner.cards.pickup_banner", sources=p_tags))
            lbl_pk.setStyleSheet(
                "background:#FEF3C7; color:#92400E; border:1px solid #F59E0B; "
                "border-radius:7px; padding:5px 12px; font-size:12px; font-weight:800;"
            )
            lay.addWidget(lbl_pk)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(int(route["fill_pct"]))
        bar.setVisible(False)
        lay.addWidget(bar)

        orders = route["orders"]
        tbl = QTableWidget(len(orders), 9)
        tbl.setHorizontalHeaderLabels([
            tr("desks.route_planner.cards.hdr_stop"),
            tr("desks.route_planner.cards.hdr_load"),
            tr("desks.route_planner.cards.hdr_zone"),
            tr("desks.route_planner.cards.hdr_bon"),
            tr("desks.route_planner.cards.hdr_client"),
            tr("desks.route_planner.cards.hdr_address"),
            tr("desks.route_planner.cards.hdr_products"),
            tr("desks.route_planner.cards.hdr_payment"),
            tr("desks.route_planner.cards.hdr_pts"),
        ])
        tbl.verticalHeader().setVisible(False)
        tbl.verticalHeader().setDefaultSectionSize(72)
        tbl.horizontalHeader().setFixedHeight(38)
        tbl.setAlternatingRowColors(True)
        tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        tbl.setWordWrap(True)
        tbl.setFixedHeight(min(520, 44 + len(orders) * 74))
        tbl.setStyleSheet(
            "QTableWidget { background:#FFFFFF; alternate-background-color:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; font-size:12.5px; }"
            "QTableWidget::item { padding:6px 8px; border-bottom:1px solid #E2E8F0; }"
            "QHeaderView::section { background:#F1F5F9; color:#0F172A; font-weight:900; font-size:12px; padding:6px; border:none; border-bottom:2px solid #CBD5E1; }"
        )
        hh = tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Fixed)
        tbl.setColumnWidth(2, 125)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        hh.setSectionResizeMode(5, QHeaderView.Stretch)
        hh.setSectionResizeMode(6, QHeaderView.Stretch)
        hh.setSectionResizeMode(7, QHeaderView.Fixed)
        tbl.setColumnWidth(7, 185)
        hh.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        # Hide internal technical columns (LIFO load order & volume points) for maximum clarity
        tbl.setColumnHidden(1, True)
        tbl.setColumnHidden(8, True)

        for r_i, o in enumerate(orders):
            grp_tag = tr("desks.route_planner.cards.grouped_tag") if o.get("_is_grouped") else ""
            it_stop = QTableWidgetItem(
                tr("desks.route_planner.cards.stop_cell", seq=o["_stop_seq"], tag=grp_tag)
            )
            it_stop.setTextAlignment(Qt.AlignCenter)
            it_stop.setFont(QFont("Segoe UI", 10, QFont.Bold))
            tbl.setItem(r_i, 0, it_stop)

            it_load = QTableWidgetItem(tr("desks.route_planner.cards.load_cell", seq=o["_load_seq"]))
            it_load.setTextAlignment(Qt.AlignCenter)
            it_load.setForeground(QColor("#6D28D9"))
            it_load.setFont(QFont("Segoe UI", 10, QFont.Bold))
            tbl.setItem(r_i, 1, it_load)

            z_lbl = str(o.get("_zone_label") or "")
            if o.get("_is_topup"):
                z_lbl = tr("desks.route_planner.cards.topup_tag", zone=z_lbl)
            it_z = QTableWidgetItem(z_lbl)
            it_z.setTextAlignment(Qt.AlignCenter)
            if o.get("_is_topup"):
                it_z.setForeground(QColor("#0F766E"))
                it_z.setFont(QFont("Segoe UI", 9, QFont.Bold))
            tbl.setItem(r_i, 2, it_z)

            ord_no = str(o.get("Order_Number") or "")
            is_u = "[URGENT]" in str(o.get("Delivery_Notes") or "")
            it_no = QTableWidgetItem(f"🚨 {ord_no}" if is_u else ord_no)
            it_no.setTextAlignment(Qt.AlignCenter)
            it_no.setFont(QFont("Segoe UI", 10, QFont.Bold))
            if is_u:
                it_no.setForeground(QColor("#DC2626"))
            tbl.setItem(r_i, 3, it_no)

            cli = str(o.get("Client_Name") or "")
            tel = str(o.get("Delivery_Phone") or o.get("Client_Phone") or "").strip()
            tbl.setItem(r_i, 4, QTableWidgetItem(f"{cli}\n☎ {tel}" if tel else cli))
            tbl.setItem(r_i, 5, QTableWidgetItem(str(o.get("Delivery_Address") or "—")))

            # Detailed remaining products list
            p_parts = []
            for ln in (o.get("lines") or []):
                rem_q = max(0, int(ln.get("Quantity_Ordered") or 0) - int(ln.get("Quantity_Dispatched") or 0))
                if rem_q > 0:
                    p_parts.append(f"{ln.get('Product_Name') or ''} ×{rem_q}")
            p_txt = " • ".join(p_parts) if p_parts else "—"
            it_prods = QTableWidgetItem(p_txt)
            it_prods.setToolTip("\n".join(p_parts))
            tbl.setItem(r_i, 6, it_prods)

            # Payment + scheduled time + payer
            b_type = str(o.get("Bond_Type") or "").upper()
            payer = (
                tr("desks.route_planner.cards.payer_store")
                if str(o.get("Delivery_Cost_Payer") or "").upper() == "MAGASIN"
                else tr("desks.route_planner.cards.payer_client")
            )
            has_cod_due = False
            if b_type == "BON_LIVRAISON":
                tot_ttc = float(o.get("Total_Amount_TTC") or 0.0)
                paid = float(o.get("Amount_Paid_Total") or o.get("Deposit_Paid") or 0.0)
                rem_amt = max(0.0, tot_ttc - paid)
                if rem_amt > 0.01:
                    pay_line = tr("desks.route_planner.cards.pay_pl_due", amount=format_money(rem_amt))
                    has_cod_due = True
                else:
                    pay_line = tr("desks.route_planner.cards.pay_pl_paid")
            else:
                pay_line = tr("desks.route_planner.cards.pay_pc_paid")
            d_req = str(o.get("Delivery_Requested_At") or "").strip()[:16]
            if len(d_req) >= 16 and "-" in d_req[:10]:
                # Format cleanly as "DD/MM HH:MM" so both DAY and TIME are always visible
                dt_part = f"{d_req[8:10]}/{d_req[5:7]} {d_req[11:16]}"
            elif len(d_req) >= 16:
                dt_part = d_req
            elif len(d_req) >= 10 and "-" in d_req[:10]:
                dt_part = f"{d_req[8:10]}/{d_req[5:7]}"
            else:
                dt_part = ""
            meta_txt = (
                tr("desks.route_planner.cards.meta_transport", pay_line=pay_line, payer=payer)
                + (f"\n\u2066{dt_part}\u2069" if dt_part else "")
            )
            it_meta = QTableWidgetItem(meta_txt)
            it_meta.setTextAlignment(Qt.AlignCenter)
            if has_cod_due:
                it_meta.setForeground(QColor("#B91C1C"))
                it_meta.setFont(QFont("Segoe UI", 9, QFont.Bold))
            else:
                it_meta.setForeground(QColor("#047857"))
                it_meta.setFont(QFont("Segoe UI", 9, QFont.Bold))
            tbl.setItem(r_i, 7, it_meta)

            it_pts = QTableWidgetItem(f"{o['_vol_pts']}")
            it_pts.setTextAlignment(Qt.AlignCenter)
            it_pts.setFont(QFont("Segoe UI", 10, QFont.Bold))
            tbl.setItem(r_i, 8, it_pts)

        tbl.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tbl.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tbl.resizeRowsToContents()
        total_rows_h = 0
        for r_i in range(len(orders)):
            h_cur = max(38, tbl.rowHeight(r_i) + 2)
            tbl.setRowHeight(r_i, h_cur)
            total_rows_h += h_cur
        hdr_h = tbl.horizontalHeader().height() or 34
        tbl.setFixedHeight(hdr_h + total_rows_h + 4)

        lay.addWidget(tbl)

        # Live transport profitability & driver settlement calculator bar (2 clean rows, never clips)
        prof_bar = QFrame()
        prof_bar.setStyleSheet(
            "QFrame { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; }"
            "QLabel { border:none; background:transparent; font-size:12px; font-weight:700; color:#334155; }"
            "QSpinBox { min-height:32px; min-width:118px; border:1.5px solid #CBD5E1; border-radius:7px; "
            "padding:0 10px; background:#FFFFFF; color:#0F172A; font-size:12.5px; font-weight:800; }"
            "QSpinBox:focus { border-color:#0D9488; }"
            "QSpinBox::up-button, QSpinBox::down-button { width:18px; border:none; background:transparent; }"
        )
        pb_outer = QVBoxLayout(prof_bar)
        pb_outer.setContentsMargins(10, 7, 10, 7)
        pb_outer.setSpacing(6)

        pb = QHBoxLayout()
        pb.setSpacing(8)

        cli_cnt = int(route.get("client_paid_count") or 0)
        str_cnt = int(route.get("store_paid_count") or 0)
        auto_drv_cost = int(route.get("default_driver_cost") or 1200)
        auto_fee_each = int(route.get("default_client_fee") or 800)

        lbl_drv_auto = QLabel(
            tr("desks.route_planner.cards.driver_fee_badge", fee=format_money(auto_drv_cost))
        )
        lbl_drv_auto.setStyleSheet(
            "background:#F0FDFA; color:#0F766E; border:1.5px solid #99F6E4; "
            "border-radius:6px; padding:5px 12px; font-size:13px; font-weight:900;"
        )
        pb.addWidget(lbl_drv_auto)

        lbl_fee_auto = QLabel(
            tr("desks.route_planner.cards.fee_auto_label", cli_cnt=cli_cnt, str_cnt=str_cnt)
        )
        lbl_fee_auto.setVisible(False)
        pb.addWidget(lbl_fee_auto)

        pb.addStretch()
        lbl_locked_badge = QLabel(tr("desks.route_planner.cards.badge_auto"))
        lbl_locked_badge.setVisible(False)
        pb.addWidget(lbl_locked_badge)
        lbl_net = QLabel("")
        lbl_net.setAlignment(Qt.AlignCenter)
        pb.addWidget(lbl_net)
        pb_outer.addLayout(pb)

        lbl_settle = QLabel("")
        lbl_settle.setVisible(False)
        pb_outer.addWidget(lbl_settle)

        lbl_auto_formula = QLabel(str(route.get("driver_formula") or ""))
        lbl_auto_formula.setVisible(False)
        pb_outer.addWidget(lbl_auto_formula)

        def _current_drv_cost() -> int:
            return auto_drv_cost

        if hasattr(self, "_route_driver_getters"):
            self._route_driver_getters.append(_current_drv_cost)

        def _update_grand_driver_total() -> None:
            if "drv_total" in self._kpi_labels and hasattr(self, "_route_driver_getters"):
                grand = sum(fn() for fn in self._route_driver_getters)
                self._kpi_labels["drv_total"].setText(f"\u2066{format_money(grand)} DA\u2069")

        def _parse_caisse_transport_total() -> tuple[int, int]:
            import re as _re
            tot_tag = 0
            cnt_tag = 0
            for _o in route.get("orders") or []:
                m = _re.search(r"\[TRANSPORT_FEE:(\d+)\]", str(_o.get("Delivery_Notes") or ""))
                if m:
                    tot_tag += int(m.group(1))
                    cnt_tag += 1
            return tot_tag, cnt_tag

        def _recalc_profit() -> None:
            drv_cost = auto_drv_cost
            fee_each = auto_fee_each
            caisse_tot, caisse_cnt = _parse_caisse_transport_total()
            if caisse_cnt > 0:
                untagged_cnt = max(0, cli_cnt - caisse_cnt)
                collected_fees = caisse_tot + (untagged_cnt * fee_each)
                src_tag = tr("desks.route_planner.cards.src_caisse_tag")
            else:
                collected_fees = cli_cnt * fee_each
                src_tag = ""
            net = collected_fees - drv_cost
            km_tag = ""
            if net > 0:
                lbl_net.setText(
                    tr("desks.route_planner.cards.profit_positive", net=format_money(net), src=src_tag, km=km_tag)
                )
                lbl_net.setStyleSheet(
                    "background:#D1FAE5; color:#065F46; border:1px solid #6EE7B7; "
                    "border-radius:6px; padding:4px 10px; font-size:12px; font-weight:800;"
                )
            elif net == 0:
                lbl_net.setText(
                    tr("desks.route_planner.cards.profit_even", src=src_tag, km=km_tag)
                )
                lbl_net.setStyleSheet(
                    "background:#DBEAFE; color:#1E40AF; border:1px solid #93C5FD; "
                    "border-radius:6px; padding:4px 10px; font-size:12px; font-weight:800;"
                )
            else:
                lbl_net.setText(
                    tr("desks.route_planner.cards.profit_loss", net=format_money(net), km=km_tag)
                )
                lbl_net.setStyleSheet(
                    "background:#FEE2E2; color:#991B1B; border:1px solid #FCA5A5; "
                    "border-radius:6px; padding:4px 10px; font-size:12px; font-weight:800;"
                )
            if route["cod_total"] > 0.01:
                to_hand_in = route["cod_total"] - drv_cost
                lbl_settle.setText(
                    tr(
                        "desks.route_planner.cards.caisse_settle",
                        drv_cost=format_money(drv_cost),
                        net=format_money(to_hand_in),
                    )
                )
                lbl_settle.setVisible(True)
            else:
                lbl_settle.setText("")
                lbl_settle.setVisible(False)
            _update_grand_driver_total()

        _recalc_profit()
        lay.addWidget(prof_bar)

        bot_wrap = QVBoxLayout()
        bot_wrap.setSpacing(6)
        lbl_hint = QLabel(tr("desks.route_planner.cards.load_hint"))
        lbl_hint.setWordWrap(True)
        lbl_hint.setStyleSheet("font-size:11px; color:#64748B; font-weight:600;")
        bot_wrap.addWidget(lbl_hint)

        bot = QHBoxLayout()
        bot.setSpacing(8)
        bot.addStretch()

        cmb_tr = QComboBox()
        cmb_tr.setMinimumWidth(175)
        cmb_tr.addItem(tr("desks.route_planner.cards.driver_placeholder"), None)
        for t in self._transporters:
            tname = str(t.get("Full_Name") or "").strip()
            tphone = str(t.get("Phone") or "").strip()
            if tname:
                badge = "🛡️ " if int(t.get("Is_Warehouse_Approved") or 0) else ""
                disp = f"{badge}{tname} ({tphone})" if tphone else f"{badge}{tname}"
                cmb_tr.addItem(disp, t)
        bot.addWidget(cmb_tr)

        btn_publish = QPushButton(tr("desks.route_planner.cards.btn_publish"))
        btn_publish.setFixedHeight(34)
        btn_publish.setCursor(Qt.PointingHandCursor)
        btn_publish.setToolTip(tr("desks.route_planner.cards.btn_publish_tip"))
        btn_publish.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; "
            "border-radius:7px; padding:0 12px; font-weight:800; font-size:11.5px; }"
            "QPushButton:hover { background:#115E59; }"
        )
        btn_publish.clicked.connect(
            lambda _=False, idx=route_idx, r=route: self._publish_route_to_driver_portal(idx, r)
        )
        bot.addWidget(btn_publish)

        btn_wa = QPushButton(tr("desks.route_planner.cards.btn_wa"))
        btn_wa.setFixedHeight(34)
        btn_wa.setCursor(Qt.PointingHandCursor)
        btn_wa.setToolTip(tr("desks.route_planner.cards.btn_wa_tip"))
        btn_wa.setStyleSheet(
            "QPushButton { background:#DCFCE7; color:#166534; border:1.5px solid #86EFAC; "
            "border-radius:7px; padding:0 12px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#BBF7D0; border-color:#16A34A; }"
        )
        btn_wa.clicked.connect(
            lambda _=False, idx=route_idx, r=route, c=cmb_tr: self._send_route_whatsapp(idx, r, c)
        )
        bot.addWidget(btn_wa)

        btn_pdf = QPushButton(tr("desks.route_planner.cards.btn_pdf"))
        btn_pdf.setFixedHeight(34)
        btn_pdf.setCursor(Qt.PointingHandCursor)
        btn_pdf.setStyleSheet(
            "QPushButton { background:#F8FAFC; color:#0F172A; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 12px; font-size:12px; font-weight:700; }"
            "QPushButton:hover { background:#E2E8F0; }"
        )
        btn_pdf.clicked.connect(
            lambda _=False, idx=route_idx, r=route, c=cmb_tr: self._export_route_pdf(idx, r, c)
        )
        bot.addWidget(btn_pdf)

        btn_assign = QPushButton(tr("desks.route_planner.cards.btn_assign"))
        btn_assign.setFixedHeight(34)
        btn_assign.setCursor(Qt.PointingHandCursor)
        btn_assign.setStyleSheet(
            "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 14px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#0A5C59; }"
        )
        btn_assign.clicked.connect(
            lambda _=False, r=route, c=cmb_tr: self._assign_route_driver(r, c)
        )
        bot.addWidget(btn_assign)
        # Track which slips were auto-assigned to avoid attaching the same slip twice across routes
        if not hasattr(self, "_auto_attached_slip_ids"):
            self._auto_attached_slip_ids = set()
        if route_idx == 1:
            self._auto_attached_slip_ids = set()

        # Smart automatic attachment of pending non-urgent Warehouse Pickup Slips (DEM-...)
        if getattr(self, "_pending_be_slips", None):
            corr_txt = (str(route.get("corridor_key") or "") + " " + str(route.get("corridor_label") or "")).upper()
            matched_normal = []
            for _sl in self._pending_be_slips:
                _sid = int(_sl.get("Slip_ID") or 0)
                if _sid in self._auto_attached_slip_ids:
                    continue
                if int(_sl.get("Is_Urgent") or 0):
                    continue  # Urgent slips stay independent (do not delay them behind normal deliveries)
                _src = str(_sl.get("Source_Code") or "ETS_KENIOUA").upper()
                if _src == "JIJEL_CASINO":
                    if any(k in corr_txt for k in ("JIJEL", "جيجل", "AOUANA", "العوانة")):
                        matched_normal.append(_sl)
                else:
                    # ETS Kenioua is in Taher -> pick up on the RETURN leg (or inside a Taher route)
                    if any(k in corr_txt for k in ("TAHER", "الطاهير", "LOCAL")) or route_idx == 1:
                        matched_normal.append(_sl)

            auto_list = matched_normal
            if auto_list:
                for _sl in auto_list:
                    self._auto_attached_slip_ids.add(int(_sl.get("Slip_ID") or 0))
                route["_attached_be_slips"] = list(auto_list)
                # Pre-select the assigned approved driver if available
                first_drv_id = auto_list[0].get("Driver_ID")
                if first_drv_id:
                    for _ci in range(1, cmb_tr.count()):
                        _td = cmb_tr.itemData(_ci)
                        if isinstance(_td, dict) and int(_td.get("Transporter_ID") or 0) == int(first_drv_id):
                            cmb_tr.setCurrentIndex(_ci)
                            break
                savings_da = sum(
                    1000 if str(s.get("Source_Code") or "").upper() == "JIJEL_CASINO" else 400
                    for s in auto_list
                )
                detail_txts = " ، ".join(
                    f"{s.get('Slip_Ref')} (🛡️ {s.get('Driver_Name') or '—'}: "
                    + "، ".join(f"{it.get('name')}×{it.get('qty')}" for it in (s.get("items") or []))
                    + ")"
                    for s in auto_list
                )
                chk_txt = tr(
                    "desks.route_planner.cards.be_merged_chk",
                    details=detail_txts,
                    savings=f"{savings_da:,}".replace(",", " "),
                )
                # Also add a prominent, unmistakable green banner INSIDE the route card itself
                pk_card = QFrame()
                accent_side = "border-right" if is_rtl() else "border-left"
                pk_card.setStyleSheet(
                    f"QFrame {{ background:#ECFDF5; border:2px solid #059669; {accent_side}:6px solid #059669; border-radius:9px; }}"
                    "QLabel { border:none; background:transparent; }"
                )
                pk_lay = QVBoxLayout(pk_card)
                pk_lay.setContentsMargins(14, 10, 14, 10)
                pk_lay.setSpacing(4)
                pk_title = QLabel(
                    tr(
                        "desks.route_planner.cards.be_merged_banner",
                        savings=f"{savings_da:,}".replace(",", " "),
                    )
                )
                pk_title.setStyleSheet("color:#065F46; font-size:13.5px; font-weight:900;")
                pk_lay.addWidget(pk_title)
                for _s in auto_list:
                    _its = "  •  ".join(f"<b>{it.get('name')}</b> ×{it.get('qty')}" for it in (_s.get("items") or []))
                    _line = QLabel(
                        f"<b>{_s.get('Slip_Ref')}</b>  |  📍 {_s.get('Source_Short') or '—'}  |  "
                        f"🛡️ {_s.get('Driver_Name') or '—'}  |  📦 {_its or '—'}"
                    )
                    _line.setWordWrap(True)
                    _line.setStyleSheet("color:#064E3B; font-size:12.5px;")
                    pk_lay.addWidget(_line)
                lay.addWidget(pk_card)
            else:
                non_urgent = [s for s in self._pending_be_slips if not int(s.get("Is_Urgent") or 0)]
                auto_attach = non_urgent or list(self._pending_be_slips)
                route["_attached_be_slips"] = list(auto_attach)
                n_sl = len(auto_attach)
                chk_txt = tr("desks.route_planner.cards.be_attach_chk", count=n_sl)

            chk_be = QCheckBox(chk_txt)
            chk_be.setChecked(True)
            chk_be.setCursor(Qt.PointingHandCursor)
            chk_be.setStyleSheet(
                "QCheckBox { background:#ECFDF5; color:#065F46; border:1px solid #6EE7B7; "
                "border-radius:6px; padding:5px 8px; font-size:11.5px; font-weight:800; }"
                "QCheckBox:checked { background:#BBF7D0; border:1.5px solid #059669; }"
            )
            chk_be.toggled.connect(
                lambda checked, r=route, al=(auto_list or list(self._pending_be_slips)): r.__setitem__(
                    "_attached_be_slips", list(al) if checked else []
                )
            )
            chk_be.setVisible(False)
            bot_wrap.addWidget(chk_be)

        bot_wrap.addLayout(bot)
        lay.addLayout(bot_wrap)

        return card
