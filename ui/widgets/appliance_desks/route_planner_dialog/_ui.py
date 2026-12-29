# -*- coding: utf-8 -*-

"""UI setup and route list rebuilding mixin for RoutePlannerDialog."""

from __future__ import annotations

from typing import Any, Dict, List
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from i18n import is_rtl, tr
from ui.formatting import format_money
from ui.widgets.appliance_desks.taher_route_optimizer import (
    DEFAULT_DRIVER_COUNT,
    DEFAULT_HARBIN_CAPACITY_PTS,
    build_harbin_routes,
    can_fit_employee_car,
)

class _RoutePlannerUiMixin:
    """UI construction, period filtering, paid amount enrichment, and route rebuilding."""

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        hdr = QFrame()
        hdr.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; }"
        )
        h_lay = QHBoxLayout(hdr)
        h_lay.setContentsMargins(12, 8, 12, 8)
        h_lay.setSpacing(10)

        self._lbl_title = QLabel(tr("desks.route_planner.header_title"))
        self._lbl_title.setWordWrap(True)
        self._lbl_title.setStyleSheet("font-size:14.5px; font-weight:900; color:#0F766E; border:none;")
        h_lay.addWidget(self._lbl_title, 1)

        self.lbl_live_sync = QLabel(tr("desks.route_planner.live_sync_auto"))
        self.lbl_live_sync.setStyleSheet(
            "background:#ECFDF5; color:#065F46; border:1px solid #6EE7B7; "
            "border-radius:10px; padding:4px 10px; font-size:11px; font-weight:800;"
        )
        h_lay.addWidget(self.lbl_live_sync)

        self._lbl_cap = QLabel(tr("desks.route_planner.lbl_capacity"))
        self._lbl_cap.setStyleSheet("font-size:12px; font-weight:700; color:#334155; border:none;")
        self.cmb_cap = QComboBox()
        for pts in (8, 10, 12, 14, 16, 20):
            self.cmb_cap.addItem(tr("desks.route_planner.capacity_pts", pts=pts), float(pts))
        self.cmb_cap.setCurrentIndex(3)  # Default 14 pts (max profitable stacking)
        self.cmb_cap.currentIndexChanged.connect(self._rebuild_routes)
        h_lay.addWidget(self._lbl_cap)
        h_lay.addWidget(self.cmb_cap)

        self._lbl_drv = QLabel(tr("desks.route_planner.lbl_drivers"))
        self._lbl_drv.setStyleSheet("font-size:12px; font-weight:700; color:#334155; border:none;")
        self.cmb_drivers = QComboBox()
        for n in (1, 2, 3, 4, 5):
            self.cmb_drivers.addItem(f"{n}", n)
        self.cmb_drivers.setCurrentIndex(DEFAULT_DRIVER_COUNT - 1)
        self.cmb_drivers.currentIndexChanged.connect(self._rebuild_routes)
        h_lay.addWidget(self._lbl_drv)
        h_lay.addWidget(self.cmb_drivers)

        self._lbl_per = QLabel(tr("desks.route_planner.lbl_period"))
        self._lbl_per.setStyleSheet("font-size:12px; font-weight:700; color:#334155; border:none;")
        self.cmb_period = QComboBox()
        self.cmb_period.addItem(tr("desks.route_planner.period_all"), "ALL")
        self.cmb_period.addItem(tr("desks.route_planner.period_morning"), "MORNING")
        self.cmb_period.addItem(tr("desks.route_planner.period_afternoon"), "AFTERNOON")
        self.cmb_period.currentIndexChanged.connect(self._rebuild_routes)
        h_lay.addWidget(self._lbl_per)
        h_lay.addWidget(self.cmb_period)

        root.addWidget(hdr)

        # Big clear KPI summary strip
        self.kpi_row = QHBoxLayout()
        self.kpi_row.setSpacing(10)
        self._kpi_labels: Dict[str, QLabel] = {}
        self._kpi_title_labels: Dict[str, QLabel] = {}
        for k, key, fg, bg, br in (
            ("ready", "desks.route_planner.kpi_ready", "#0F766E", "#F0FDFA", "#5EEAD4"),
            ("routes", "desks.route_planner.kpi_routes", "#1D4ED8", "#EFF6FF", "#93C5FD"),
            ("pts", "desks.route_planner.kpi_pts", "#6D28D9", "#F5F3FF", "#C4B5FD"),
            ("drv_total", "desks.route_planner.kpi_drv_total", "#065F46", "#ECFDF5", "#6EE7B7"),
            ("cod", "desks.route_planner.kpi_cod", "#B91C1C", "#FEF2F2", "#FCA5A5"),
            ("overflow", "desks.route_planner.kpi_overflow", "#B45309", "#FFFBEB", "#FCD34D"),
        ):
            box = QFrame()
            box.setStyleSheet(
                f"QFrame {{ background:{bg}; border:1.5px solid {br}; border-radius:9px; }}"
                "QLabel { border:none; background:transparent; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 6, 10, 6)
            bl.setSpacing(2)
            t_lbl = QLabel(tr(key))
            t_lbl.setStyleSheet(f"font-size:11px; font-weight:700; color:{fg};")
            v_lbl = QLabel("—")
            v_lbl.setStyleSheet(f"font-size:15px; font-weight:900; color:{fg};")
            bl.addWidget(t_lbl)
            bl.addWidget(v_lbl)
            self._kpi_title_labels[k] = t_lbl
            self._kpi_labels[k] = v_lbl
            self.kpi_row.addWidget(box, 1)
        root.addLayout(self.kpi_row)

        self.lbl_summary = QLabel("")
        self.lbl_summary.setVisible(False)
        root.addWidget(self.lbl_summary)

        # Live banner showing pending Warehouse Pickup Slips (DEM-...) inside Route Planner
        self.be_slips_banner = QFrame()
        self.be_slips_banner.setVisible(False)
        self.be_slips_banner.setStyleSheet(
            "QFrame { background:#ECFDF5; border:1.5px solid #10B981; border-radius:9px; }"
            "QLabel { border:none; background:transparent; color:#064E3B; }"
        )
        bsl = QVBoxLayout(self.be_slips_banner)
        bsl.setContentsMargins(12, 8, 12, 8)
        bsl.setSpacing(4)
        self.lbl_be_slips_banner = QLabel("")
        self.lbl_be_slips_banner.setWordWrap(True)
        self.lbl_be_slips_banner.setStyleSheet("font-size:12px; font-weight:800; color:#064E3B;")
        bsl.addWidget(self.lbl_be_slips_banner)
        root.addWidget(self.be_slips_banner)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setStyleSheet(
            "QScrollArea { border:none; background:transparent; }"
            "QScrollBar:vertical {"
            "  background: #E2E8F0; width: 14px; margin: 2px 0 2px 0; border-radius: 7px;"
            "}"
            "QScrollBar::handle:vertical {"
            "  background: #0F766E; min-height: 48px; border-radius: 7px;"
            "}"
            "QScrollBar::handle:vertical:hover { background: #115E59; }"
            "QScrollBar::handle:vertical:pressed { background: #134E4A; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }"
        )
        self.cards_host = QWidget()
        self.cards_host.setStyleSheet("background:transparent;")
        self.cards_lay = QVBoxLayout(self.cards_host)
        self.cards_lay.setContentsMargins(6, 8, 6, 12)
        self.cards_lay.setSpacing(16)
        self.cards_lay.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.cards_host)
        root.addWidget(self.scroll, 1)

        foot = QHBoxLayout()
        foot.addStretch()
        self._btn_close = QPushButton(tr("desks.route_planner.btn_close"))
        self._btn_close.setFixedHeight(36)
        self._btn_close.setCursor(Qt.PointingHandCursor)
        self._btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 18px; font-size:12.5px; font-weight:700; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        self._btn_close.clicked.connect(self.accept)
        foot.addWidget(self._btn_close)
        root.addLayout(foot)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        )
        self.setWindowTitle(tr("desks.route_planner.window_title"))
        self._lbl_title.setText(tr("desks.route_planner.header_title"))
        if getattr(self, "_last_sync_hms", None):
            self.lbl_live_sync.setText(
                tr("desks.route_planner.live_sync_time", time=self._last_sync_hms)
            )
        else:
            self.lbl_live_sync.setText(tr("desks.route_planner.live_sync_auto"))

        self._lbl_cap.setText(tr("desks.route_planner.lbl_capacity"))
        self.cmb_cap.blockSignals(True)
        for i in range(self.cmb_cap.count()):
            pts = int(float(self.cmb_cap.itemData(i) or 0))
            self.cmb_cap.setItemText(i, tr("desks.route_planner.capacity_pts", pts=pts))
        self.cmb_cap.blockSignals(False)

        self._lbl_drv.setText(tr("desks.route_planner.lbl_drivers"))
        self._lbl_per.setText(tr("desks.route_planner.lbl_period"))
        period_keys = {
            "ALL": "desks.route_planner.period_all",
            "MORNING": "desks.route_planner.period_morning",
            "AFTERNOON": "desks.route_planner.period_afternoon",
        }
        self.cmb_period.blockSignals(True)
        for i in range(self.cmb_period.count()):
            code = str(self.cmb_period.itemData(i) or "")
            if code in period_keys:
                self.cmb_period.setItemText(i, tr(period_keys[code]))
        self.cmb_period.blockSignals(False)

        for k, key in (
            ("ready", "desks.route_planner.kpi_ready"),
            ("routes", "desks.route_planner.kpi_routes"),
            ("pts", "desks.route_planner.kpi_pts"),
            ("drv_total", "desks.route_planner.kpi_drv_total"),
            ("cod", "desks.route_planner.kpi_cod"),
            ("overflow", "desks.route_planner.kpi_overflow"),
        ):
            lbl = self._kpi_title_labels.get(k)
            if lbl is not None:
                lbl.setText(tr(key))

        self._btn_close.setText(tr("desks.route_planner.btn_close"))
        self._rebuild_routes()

    def _clear_cards(self) -> None:
        while self.cards_lay.count():
            item = self.cards_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _enrich_paid_amounts(self) -> List[Dict[str, Any]]:
        """Populate real Amount_Paid_Total from Bon payments so PL COD totals are 100% accurate."""
        enriched: List[Dict[str, Any]] = []
        bonds_mgr = getattr(self.data_manager, "bonds", None) if self.data_manager else None
        for o in self._orders:
            o_copy = dict(o)
            if (
                str(o_copy.get("Bond_Type") or "").upper() == "BON_LIVRAISON"
                and o_copy.get("Amount_Paid_Total") is None
                and bonds_mgr is not None
                and hasattr(bonds_mgr, "get_bon_payments")
            ):
                try:
                    oid = int(o_copy.get("Order_ID") or 0)
                    if oid > 0:
                        res_p = bonds_mgr.get_bon_payments(oid)
                        if isinstance(res_p, dict):
                            bon_d = res_p.get("bon") if isinstance(res_p.get("bon"), dict) else res_p
                            o_copy["Amount_Paid_Total"] = float(
                                bon_d.get("Total_Paid") or bon_d.get("total_paid") or 0.0
                            )
                        elif isinstance(res_p, list):
                            o_copy["Amount_Paid_Total"] = sum(
                                float(p.get("Amount") or p.get("Amount_Paid") or 0.0) for p in res_p
                            )
                        else:
                            o_copy["Amount_Paid_Total"] = 0.0
                except Exception:
                    o_copy["Amount_Paid_Total"] = 0.0
            enriched.append(o_copy)
        return enriched

    def _filter_orders_by_period(self, orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        period = str(self.cmb_period.currentData() or "ALL") if hasattr(self, "cmb_period") else "ALL"
        if period == "ALL":
            return orders
        out: List[Dict[str, Any]] = []
        for o in orders:
            notes = str(o.get("Delivery_Notes") or "")
            # Urgent orders always stay visible in both shifts so they are never missed
            if "[URGENT]" in notes:
                out.append(o)
                continue
            d_req = str(o.get("Delivery_Requested_At") or "").strip()
            hour = None
            if len(d_req) >= 13 and ":" in d_req[11:16]:
                try:
                    hour = int(d_req[11:13])
                except Exception:
                    hour = None
            if period == "MORNING" and (hour is None or hour < 13):
                out.append(o)
            elif period == "AFTERNOON" and (hour is not None and hour >= 13):
                out.append(o)
        return out

    def _rebuild_routes(self) -> None:
        self._clear_cards()
        self._pending_be_slips: List[Dict[str, Any]] = []
        try:
            from database.warehouse_slip_manager import list_slips
            db_obj = getattr(self.data_manager, "db", None)
            self._pending_be_slips = list_slips(limit=30, only_pending=True, db=db_obj)
        except Exception:
            self._pending_be_slips = []
        if hasattr(self, "be_slips_banner"):
            # Keep slips neatly inside their unified route card (avoid triple duplication)
            self.be_slips_banner.setVisible(False)
        cap = float(self.cmb_cap.currentData() or DEFAULT_HARBIN_CAPACITY_PTS)
        max_drv = int(self.cmb_drivers.currentData() or DEFAULT_DRIVER_COUNT)
        enriched = self._filter_orders_by_period(self._enrich_paid_amounts())
        plan = build_harbin_routes(enriched, truck_capacity_pts=cap, max_drivers=max_drv)
        routes = plan["routes"]
        overflow = plan["unassigned_orders"]

        self._route_driver_getters: List[Any] = []
        tot_pts = round(sum(float(r["used_pts"]) for r in routes), 1)
        tot_cod = sum(float(r["cod_total"]) for r in routes)
        tot_drv = sum(float(r.get("default_driver_cost") or 0.0) for r in routes)
        self._kpi_labels["ready"].setText(tr("desks.route_planner.kpi_ready_val", count=plan["total_ready"]))
        self._kpi_labels["routes"].setText(tr("desks.route_planner.kpi_routes_val", count=len(routes)))
        self._kpi_labels["pts"].setText(tr("desks.route_planner.kpi_pts_val", pts=tot_pts))
        if "drv_total" in self._kpi_labels:
            self._kpi_labels["drv_total"].setText(f"\u2066{format_money(tot_drv)} DA\u2069")
        self._kpi_labels["cod"].setText(f"\u2066{format_money(tot_cod)} DA\u2069")
        self._kpi_labels["overflow"].setText(tr("desks.route_planner.kpi_overflow_val", count=len(overflow)))

        # Live strip showing routes already CLAIMED by drivers via /driver portal
        try:
            db = getattr(self.data_manager, "db", None) if self.data_manager is not None else None
            if db is not None:
                with db.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    cur.execute(
                        """
                        SELECT Route_Code, Corridor_Label, Claimed_By_Name, Claimed_By_Phone, Driver_Fee_DA
                        FROM Driver_Routes_Board
                        WHERE Status = 'CLAIMED'
                        ORDER BY Claimed_At DESC
                        LIMIT 10
                        """
                    )
                    claimed_rows = cur.fetchall() or []
                if claimed_rows:
                    lines_txt = [
                        tr(
                            "desks.route_planner.claimed_line",
                            code=r.get("Route_Code"),
                            driver=r.get("Claimed_By_Name"),
                            phone=r.get("Claimed_By_Phone") or "",
                            corridor=r.get("Corridor_Label"),
                            fee=f"{int(r.get('Driver_Fee_DA') or 0):,}".replace(",", " "),
                        )
                        for r in claimed_rows
                    ]
                    lbl_claimed = QLabel(
                        f"<div style='font-size:12.5px;font-weight:900;color:#065F46;margin-bottom:4px;'>"
                        f"{tr('desks.route_planner.claimed_title', count=len(claimed_rows))}</div>"
                        + "<br/>".join(lines_txt)
                    )
                    lbl_claimed.setWordWrap(True)
                    lbl_claimed.setStyleSheet(
                        "background:#ECFDF5; color:#065F46; border:1.5px solid #6EE7B7; "
                        "border-radius:8px; padding:10px 14px; font-size:12px;"
                    )
                    self.cards_lay.addWidget(lbl_claimed)
        except Exception:
            pass

        self._auto_attached_slip_ids = set()
        for idx, route in enumerate(routes, start=1):
            self.cards_lay.addWidget(self._build_route_card(idx, route))

        # Show standalone card ONLY for slips NOT already merged inside a route card
        # (prevents showing the exact same pickup slip 2-3 times on screen!)
        all_pending_slips = getattr(self, "_pending_be_slips", None) or []
        for sl in all_pending_slips:
            is_merged = int(sl.get("Slip_ID") or 0) in self._auto_attached_slip_ids
            if not is_merged:
                self.cards_lay.addWidget(self._build_be_slip_route_card(sl, merged_with_route=False))

        if not routes and not all_pending_slips:
            lbl_empty = QLabel(tr("desks.route_planner.empty_state"))
            lbl_empty.setAlignment(Qt.AlignCenter)
            lbl_empty.setStyleSheet(
                "background:#FFFFFF; border:1px dashed #CBD5E1; border-radius:10px; "
                "padding:40px; font-size:13px; font-weight:700; color:#64748B;"
            )
            self.cards_lay.addWidget(lbl_empty)
            self.cards_lay.addStretch()
            return

        if overflow:
            names = ", ".join(str(o.get("Order_Number") or "") for o in overflow)
            car_ov = [str(o.get("Order_Number") or "") for o in overflow if can_fit_employee_car(o)]
            is_morning_ov = (
                hasattr(self, "cmb_period") and str(self.cmb_period.currentData() or "").upper() == "MORNING"
            )
            ov_txt = tr("desks.route_planner.overflow_warning", names=names)
            if car_ov and not is_morning_ov:
                ov_txt += tr("desks.route_planner.overflow_car_note", names=", ".join(car_ov))
            lbl_ov = QLabel(ov_txt)
            lbl_ov.setWordWrap(True)
            lbl_ov.setStyleSheet(
                "background:#FFFBEB; color:#B45309; border:1px solid #FCD34D; "
                "border-radius:8px; padding:10px 12px; font-size:12px; font-weight:700;"
            )
            self.cards_lay.addWidget(lbl_ov)

        self.cards_lay.addStretch()
