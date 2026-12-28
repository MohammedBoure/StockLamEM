# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/route_planner_dialog.py
==================================================
Clean dialog showing optimized Harbin delivery routes departing from
Taher Centre Ville (الطاهير — وسط المدينة) for up to 3 drivers,
with neighborhood grouping, Top-Up tags, estimated duration, one-click
driver assignment, and Arabic RTL PDF Route & Loading Sheet export.
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui.formatting import format_money
from ui.widgets.appliance_desks.taher_route_optimizer import (
    DEFAULT_DRIVER_COUNT,
    DEFAULT_HARBIN_CAPACITY_PTS,
    build_harbin_routes,
    can_fit_employee_car,
)


class RoutePlannerDialog(QDialog):
    """Suggests best grouped Harbin routes per driver from Taher Centre Ville."""

    def __init__(
        self,
        orders: List[Dict[str, Any]],
        data_manager: Any,
        transporters: Optional[List[Dict[str, Any]]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._orders = list(orders or [])
        self.data_manager = data_manager
        self._transporters = list(transporters or [])
        self.any_assigned = False

        self.setObjectName("RoutePlannerDialog")
        self.setWindowTitle("تنظيم جولات الناقلين والتوصيل — الانطلاق من الطاهير (وسط المدينة)")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint | Qt.WindowMinimizeButtonHint)
        self.setMinimumSize(1024, 640)
        try:
            scr = parent.screen() if parent is not None else None
            if scr is None:
                from PySide6.QtGui import QGuiApplication
                scr = QGuiApplication.primaryScreen()
            avail = scr.availableGeometry() if scr is not None else None
            ref_w = max(int(avail.width()) if avail else 0, int(parent.width()) if parent else 0, 1440)
            ref_h = max(int(avail.height()) if avail else 0, int(parent.height()) if parent else 0, 860)
            self.resize(max(1280, ref_w - 20), max(760, ref_h - 32))
        except Exception:
            self.resize(1440, 860)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)
        self.setStyleSheet(
            "QDialog#RoutePlannerDialog { background:#F1F5F9; "
            "font-family:'Cairo','Tajawal','Segoe UI Variable','Segoe UI','Tahoma',sans-serif; }"
            "QDialog#RoutePlannerDialog QWidget { "
            "font-family:'Cairo','Tajawal','Segoe UI Variable','Segoe UI','Tahoma',sans-serif; }"
            "QLabel { color:#0F172A; }"
            "QComboBox { min-height:36px; border:1.5px solid #CBD5E1; border-radius:8px; "
            "padding:0 12px; background:#FFFFFF; color:#0F172A; font-size:13px; font-weight:700; }"
            "QComboBox:hover { border-color:#0F766E; }"
            "QTableWidget { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; "
            "gridline-color:#F1F5F9; font-size:12.5px; }"
            "QTableWidget::item { padding:5px 8px; border-bottom:1px solid #F1F5F9; }"
            "QTableWidget::item:selected { background:#F0FDFA; color:#0F172A; }"
            "QHeaderView::section { background:#F8FAFC; color:#475569; font-weight:800; "
            "font-size:12px; padding:7px 6px; border:none; border-bottom:2px solid #E2E8F0; }"
        )
        self._init_ui()
        self._last_sync_fingerprint: Optional[str] = self._compute_sync_fingerprint()
        self._rebuild_routes()
        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(5000)
        self._sync_timer.timeout.connect(self._poll_live_sync)
        self._sync_timer.start()

    def _compute_sync_fingerprint(self) -> Optional[str]:
        """Lightweight DB signature covering orders, bond types, delivery modes, routes & slips."""
        db_obj = getattr(self.data_manager, "db", None) if self.data_manager is not None else None
        if db_obj is None or not hasattr(db_obj, "get_db_connection"):
            return None
        try:
            with db_obj.get_db_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT COUNT(*),
                           COALESCE(MAX(Updated_At), ''),
                           COALESCE(SUM(Total_Amount_TTC), 0),
                           COALESCE(SUM(CASE WHEN Delivery_Mode = 'WITH_DELIVERY' THEN 1 ELSE 0 END), 0),
                           COALESCE(SUM(CASE WHEN Bond_Type = 'BON_LIVRAISON' THEN 1 ELSE 0 END), 0),
                           COALESCE(SUM(CASE WHEN Bond_Type = 'BON_C' THEN 1 ELSE 0 END), 0),
                           COALESCE(SUM(CASE WHEN Status = 'CANCELLED' THEN 1 ELSE 0 END), 0)
                    FROM Sales_Orders_Theoretical
                    """
                )
                r1 = cur.fetchone()
                r2 = ()
                try:
                    cur.execute(
                        "SELECT COUNT(*), COALESCE(SUM(Stops_Count), 0), "
                        "COALESCE(MAX(Claimed_At), ''), COALESCE(MAX(Published_At), ''), "
                        "COALESCE(SUM(CASE WHEN Status = 'CLAIMED' THEN 1 ELSE 0 END), 0), "
                        "COALESCE(SUM(CASE WHEN Status = 'CANCELLED' THEN 1 ELSE 0 END), 0) "
                        "FROM Driver_Routes_Board"
                    )
                    r2 = cur.fetchone() or ()
                except Exception:
                    r2 = ()
                return f"{r1}|{r2}"
        except Exception:
            return None

    def _poll_live_sync(self) -> None:
        fp = self._compute_sync_fingerprint()
        if not fp or fp == self._last_sync_fingerprint:
            return
        self._last_sync_fingerprint = fp
        bonds_mgr = getattr(self.data_manager, "bonds", None) if self.data_manager is not None else None
        if bonds_mgr is not None and hasattr(bonds_mgr, "get_dispatch_order_queue"):
            try:
                fresh = bonds_mgr.get_dispatch_order_queue(include_completed=True) or []
            except TypeError:
                fresh = bonds_mgr.get_dispatch_order_queue() or []
            except Exception:
                fresh = None
            if fresh is not None:
                self._orders = list(fresh)
        self._rebuild_routes()
        if hasattr(self, "lbl_live_sync"):
            now_hms = datetime.now().strftime("%H:%M:%S")
            self.lbl_live_sync.setText(f"🟢 متزامن • {now_hms}")

    def closeEvent(self, event) -> None:
        if hasattr(self, "_sync_timer") and self._sync_timer is not None:
            self._sync_timer.stop()
        super().closeEvent(event)

    def done(self, result: int) -> None:
        if hasattr(self, "_sync_timer") and self._sync_timer is not None:
            self._sync_timer.stop()
        super().done(result)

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

        lbl_title = QLabel("🚚 تنظيم جولات الناقلين والتوصيل  •  الطاهير (وسط المدينة)")
        lbl_title.setWordWrap(True)
        lbl_title.setStyleSheet("font-size:14.5px; font-weight:900; color:#0F766E; border:none;")
        h_lay.addWidget(lbl_title, 1)

        self.lbl_live_sync = QLabel("🟢 متزامن تلقائياً")
        self.lbl_live_sync.setStyleSheet(
            "background:#ECFDF5; color:#065F46; border:1px solid #6EE7B7; "
            "border-radius:10px; padding:4px 10px; font-size:11px; font-weight:800;"
        )
        h_lay.addWidget(self.lbl_live_sync)

        lbl_cap = QLabel("سعة المركبة :")
        lbl_cap.setStyleSheet("font-size:12px; font-weight:700; color:#334155; border:none;")
        self.cmb_cap = QComboBox()
        for pts in (8, 10, 12, 14, 16, 20):
            self.cmb_cap.addItem(f"{pts} نقاط", float(pts))
        self.cmb_cap.setCurrentIndex(3)  # Default 14 pts (max profitable stacking)
        self.cmb_cap.currentIndexChanged.connect(self._rebuild_routes)
        h_lay.addWidget(lbl_cap)
        h_lay.addWidget(self.cmb_cap)

        lbl_drv = QLabel("السائقون :")
        lbl_drv.setStyleSheet("font-size:12px; font-weight:700; color:#334155; border:none;")
        self.cmb_drivers = QComboBox()
        for n in (1, 2, 3, 4, 5):
            self.cmb_drivers.addItem(f"{n}", n)
        self.cmb_drivers.setCurrentIndex(DEFAULT_DRIVER_COUNT - 1)
        self.cmb_drivers.currentIndexChanged.connect(self._rebuild_routes)
        h_lay.addWidget(lbl_drv)
        h_lay.addWidget(self.cmb_drivers)

        lbl_per = QLabel("الفترة :")
        lbl_per.setStyleSheet("font-size:12px; font-weight:700; color:#334155; border:none;")
        self.cmb_period = QComboBox()
        self.cmb_period.addItem("كل اليوم", "ALL")
        self.cmb_period.addItem("🌅 الصباحية (08–12)", "MORNING")
        self.cmb_period.addItem("🌇 المسائية (13–21)", "AFTERNOON")
        self.cmb_period.currentIndexChanged.connect(self._rebuild_routes)
        h_lay.addWidget(lbl_per)
        h_lay.addWidget(self.cmb_period)

        root.addWidget(hdr)

        # Big clear KPI summary strip
        self.kpi_row = QHBoxLayout()
        self.kpi_row.setSpacing(10)
        self._kpi_labels: Dict[str, QLabel] = {}
        for k, title, fg, bg, br in (
            ("ready", "الطلبيات الجاهزة", "#0F766E", "#F0FDFA", "#5EEAD4"),
            ("routes", "جولات الناقلين", "#1D4ED8", "#EFF6FF", "#93C5FD"),
            ("pts", "مجموع الحجم", "#6D28D9", "#F5F3FF", "#C4B5FD"),
            ("drv_total", "مستحقات الناقلين (اليوم)", "#065F46", "#ECFDF5", "#6EE7B7"),
            ("cod", "مجموع تحصيل PL", "#B91C1C", "#FEF2F2", "#FCA5A5"),
            ("overflow", "لجولة لاحقة", "#B45309", "#FFFBEB", "#FCD34D"),
        ):
            box = QFrame()
            box.setStyleSheet(
                f"QFrame {{ background:{bg}; border:1.5px solid {br}; border-radius:9px; }}"
                "QLabel { border:none; background:transparent; }"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 6, 10, 6)
            bl.setSpacing(2)
            t_lbl = QLabel(title)
            t_lbl.setStyleSheet(f"font-size:11px; font-weight:700; color:{fg};")
            v_lbl = QLabel("—")
            v_lbl.setStyleSheet(f"font-size:15px; font-weight:900; color:{fg};")
            bl.addWidget(t_lbl)
            bl.addWidget(v_lbl)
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
        self.cards_lay.setContentsMargins(0, 0, 2, 0)
        self.cards_lay.setSpacing(12)
        self.scroll.setWidget(self.cards_host)
        root.addWidget(self.scroll, 1)

        foot = QHBoxLayout()
        foot.addStretch()
        btn_close = QPushButton("إغلاق")
        btn_close.setFixedHeight(36)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 18px; font-size:12.5px; font-weight:700; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        root.addLayout(foot)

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
            if self._pending_be_slips:
                parts = []
                for sl in self._pending_be_slips:
                    urg = f"🚨 مستعجل ({int(sl.get('Driver_Fee_DA') or 0)} DA) — " if int(sl.get("Is_Urgent") or 0) else ""
                    its = " ، ".join(f"{it.get('name')} ×{it.get('qty')}" for it in (sl.get("items") or []))
                    parts.append(
                        f"• {urg}{sl.get('Slip_Ref')}  |  {sl.get('Source_Short')}  |  "
                        f"🛡️ {sl.get('Driver_Name') or '—'}  |  {its}"
                    )
                self.lbl_be_slips_banner.setText(
                    f"📥 وصولات جلب سلعة منتظرة من المخزن ({len(self._pending_be_slips)}):\n" + "\n".join(parts)
                )
                self.be_slips_banner.setVisible(True)
            else:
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
        self._kpi_labels["ready"].setText(f"{plan['total_ready']} طلبية")
        self._kpi_labels["routes"].setText(f"{len(routes)} جولة")
        self._kpi_labels["pts"].setText(f"{tot_pts} نقطة")
        if "drv_total" in self._kpi_labels:
            self._kpi_labels["drv_total"].setText(f"\u2066{format_money(tot_drv)} DA\u2069")
        self._kpi_labels["cod"].setText(f"\u2066{format_money(tot_cod)} DA\u2069")
        self._kpi_labels["overflow"].setText(f"{len(overflow)} طلبية")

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
                        f"• <b>{r.get('Route_Code')}</b> — السائق: <b>{r.get('Claimed_By_Name')}</b> "
                        f"(<bdi dir='ltr'>{r.get('Claimed_By_Phone') or ''}</bdi>) — "
                        f"{r.get('Corridor_Label')} — <bdi dir='ltr'>{int(r.get('Driver_Fee_DA') or 0):,} DA</bdi>".replace(",", " ")
                        for r in claimed_rows
                    ]
                    lbl_claimed = QLabel(
                        f"<div style='font-size:12.5px;font-weight:900;color:#065F46;margin-bottom:4px;'>"
                        f"🟢 جولات قبلها السائقون الآن ({len(claimed_rows)}):</div>"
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

        # Show a vivid, unmistakable standalone card for EVERY pending BE slip
        # (both 🚨 Urgent 400 DA runs AND normal slips — noting which route it rides with!)
        all_pending_slips = getattr(self, "_pending_be_slips", None) or []
        for sl in all_pending_slips:
            is_merged = int(sl.get("Slip_ID") or 0) in self._auto_attached_slip_ids
            self.cards_lay.addWidget(self._build_be_slip_route_card(sl, merged_with_route=is_merged))

        if not routes and not all_pending_slips:
            lbl_empty = QLabel(
                "لا توجد طلبيات جاهزة للتوصيل حالياً.\n"
                "(الطّلبيات «حتى يتصل العميل» أو «طلع للمحل» لا تدخل في الجولات حتى تصبح جاهزة.)"
            )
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
            ov_txt = f"⚠ طلبيات لم يجد لها ناقل هاربين (أولوية الهاربين مكتملة): {names}"
            if car_ov and not is_morning_ov:
                ov_txt += f"\n🚗 مناسبة لسيارة عامل (بعد غلق المحل فقط — لا يوجد ناقل متاح): {', '.join(car_ov)}"
            lbl_ov = QLabel(ov_txt)
            lbl_ov.setWordWrap(True)
            lbl_ov.setStyleSheet(
                "background:#FFFBEB; color:#B45309; border:1px solid #FCD34D; "
                "border-radius:8px; padding:10px 12px; font-size:12px; font-weight:700;"
            )
            self.cards_lay.addWidget(lbl_ov)

        self.cards_lay.addStretch()

    def _build_be_slip_route_card(self, slip: Dict[str, Any], merged_with_route: bool = False) -> QFrame:
        is_urg = bool(int(slip.get("Is_Urgent") or 0))
        fee_da = int(slip.get("Driver_Fee_DA") or 0)
        stage = str(slip.get("Driver_Stage") or "WAITING").upper()

        if stage == "ON_THE_WAY":
            bg, br, fg = "#E0F2FE", "#0284C7", "#0C4A6E"
            st_lbl = "🚚 جاي في الطريق للمحل"
        elif stage == "ACCEPTED":
            bg, br, fg = "#FEF3C7", "#D97706", "#78350F"
            st_lbl = "🟡 قبلها السائق — متّجه للمخزن"
        elif is_urg:
            bg, br, fg = "#FEF2F2", "#DC2626", "#7F1D1D"
            st_lbl = "⏳ بانتظار انطلاق السائق المعتمد"
        elif merged_with_route:
            bg, br, fg = "#D1FAE5", "#059669", "#064E3B"
            st_lbl = "💰 في طريق الرجعة مع الجولة (توفير +400 DA)"
        else:
            bg, br, fg = "#ECFDF5", "#059669", "#064E3B"
            st_lbl = "⏳ بانتظار السائق المعتمد (أو الدمج)"

        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background:#FFFFFF; border:1px solid #CBD5E1; border-right:6px solid {br}; border-radius:10px; }}"
            "QLabel { border:none; background:transparent; }"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        title_txt = (
            f"🚨 سحب مستعجل من المخزن — {slip.get('Slip_Ref')}"
            if is_urg
            else f"📥 سحب من المخزن — {slip.get('Slip_Ref')}"
        )
        lbl_t = QLabel(title_txt)
        lbl_t.setStyleSheet(f"font-size:14.5px; font-weight:900; color:{fg};")
        hdr.addWidget(lbl_t)
        hdr.addStretch()

        if is_urg:
            lbl_fee = QLabel(f"أجرة السائق: \u2066{fee_da:,} DA\u2069".replace(",", " "))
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
        lbl_src = QLabel(f"📍 <b>المصدر:</b> {slip.get('Source_Short') or '—'}")
        lbl_src.setStyleSheet("font-size:12.5px; color:#1E293B;")
        lbl_drv = QLabel(f"🛡️ <b>السائق المعتمد:</b> {slip.get('Driver_Name') or '—'}")
        lbl_drv.setStyleSheet("font-size:12.5px; color:#1E293B;")
        meta_row.addWidget(lbl_src)
        meta_row.addWidget(lbl_drv)
        if slip.get("Pickup_OTP"):
            lbl_otp = QLabel(f"🔑 <b>رمز التسليم:</b> <span style='font-family:Consolas; font-size:13px; color:#0F766E;'>{slip.get('Pickup_OTP')}</span>")
            meta_row.addWidget(lbl_otp)
        meta_row.addStretch()
        lay.addLayout(meta_row)

        items_txt = "   •   ".join(f"<b>{it.get('name')}</b> ×{it.get('qty')}" for it in (slip.get("items") or []))
        items_box = QLabel(f"📦 <b>السلع:</b>  {items_txt or '—'}")
        items_box.setWordWrap(True)
        items_box.setStyleSheet(
            "background:#F8FAFC; border:1px solid #E2E8F0; border-radius:7px; padding:7px 10px; font-size:12.5px; color:#0F172A;"
        )
        lay.addWidget(items_box)

        bot = QHBoxLayout()
        bot.addStretch()
        btn_wa = QPushButton("💬 WhatsApp للسائق المعتمد")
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
        lines = [
            f"{'🚨 *مهمة مستعجلة للمخزن*' if is_urg else '📥 *مهمة سحب من المخزن*'} — {slip.get('Slip_Ref')}",
            f"📍 المصدر: {slip.get('Source_Short')} ({slip.get('Source_Address') or ''})",
            f"🛡️ السائق المعتمد: {slip.get('Driver_Name') or '—'}",
        ]
        if is_urg:
            lines.append(f"💰 أجرة الرحلة: {fee_da} DA")
        if slip.get("Pickup_OTP"):
            lines.append(f"🔑 رمز التسليم السري: {slip.get('Pickup_OTP')}")
        lines.append("📦 السلع المطلوبة:")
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
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background:#FFFFFF; border:1px solid #CBD5E1; border-right:6px solid {route['border']}; border-radius:10px; }}"
            "QLabel { border:none; background:transparent; }"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        # Single crisp top header row (title + stop count + COD badge)
        top_hdr = QHBoxLayout()
        top_hdr.setSpacing(10)
        urg_prefix = "🚨 " if route["has_urgent"] else "🚚 "
        lbl_r = QLabel(f"{urg_prefix}الجولة {route_idx}  —  {route['corridor_label']}")
        lbl_r.setWordWrap(True)
        lbl_r.setStyleSheet(
            f"background:{route['bg']}; color:{route['color']}; border-radius:7px; "
            "padding:6px 12px; font-size:13.5px; font-weight:900;"
        )
        top_hdr.addWidget(lbl_r, 1)

        lbl_meta = QLabel(f"📍 {route['unique_stops']} محطة")
        lbl_meta.setStyleSheet(
            "background:#F1F5F9; color:#1E293B; border:1px solid #CBD5E1; border-radius:7px; "
            "padding:5px 10px; font-size:12px; font-weight:800;"
        )
        top_hdr.addWidget(lbl_meta)

        if route["cod_total"] > 0.01:
            lbl_cod = QLabel(f"💰 تحصيل PL: \u2066{format_money(route['cod_total'])} DA\u2069")
            lbl_cod.setStyleSheet(
                "background:#FEE2E2; color:#991B1B; border:1px solid #FCA5A5; border-radius:7px; "
                "padding:5px 10px; font-size:12px; font-weight:800;"
            )
            top_hdr.addWidget(lbl_cod)
        else:
            lbl_cod = QLabel("✅ خالص (0 DA)")
            lbl_cod.setStyleSheet(
                "background:#DCFCE7; color:#065F46; border:1px solid #86EFAC; border-radius:7px; "
                "padding:5px 10px; font-size:12px; font-weight:800;"
            )
            top_hdr.addWidget(lbl_cod)
        lay.addLayout(top_hdr)

        pickup_srcs = route.get("pickup_sources") or []
        if pickup_srcs:
            lbl_map = {"JIJEL_CASINO": "📍 محل جيجل كنيوة", "ETS_KENIOUA": "🏭 مخزن بوشرقة"}
            p_tags = "  +  ".join(lbl_map.get(str(s).upper(), str(s)) for s in pickup_srcs)
            lbl_pk = QLabel(f"📦 محطة استلام قبل التسليم: {p_tags}")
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
            "المحطة",
            "التحميل",
            "الحي / المنطقة",
            "البون",
            "الزبون والهاتف",
            "العنوان",
            "المنتجات",
            "الدفع والموعد",
            "نقاط",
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
            grp_tag = "\n(مجمّع)" if o.get("_is_grouped") else ""
            it_stop = QTableWidgetItem(f"محطة {o['_stop_seq']}{grp_tag}")
            it_stop.setTextAlignment(Qt.AlignCenter)
            it_stop.setFont(QFont("Segoe UI", 10, QFont.Bold))
            tbl.setItem(r_i, 0, it_stop)

            it_load = QTableWidgetItem(f"يُحمَّل #{o['_load_seq']}")
            it_load.setTextAlignment(Qt.AlignCenter)
            it_load.setForeground(QColor("#6D28D9"))
            it_load.setFont(QFont("Segoe UI", 10, QFont.Bold))
            tbl.setItem(r_i, 1, it_load)

            z_lbl = str(o.get("_zone_label") or "")
            if o.get("_is_topup"):
                z_lbl = f"➕ تكملة\n{z_lbl}"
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
            payer = "المحل" if str(o.get("Delivery_Cost_Payer") or "").upper() == "MAGASIN" else "الزبون"
            has_cod_due = False
            if b_type == "BON_LIVRAISON":
                tot_ttc = float(o.get("Total_Amount_TTC") or 0.0)
                paid = float(o.get("Amount_Paid_Total") or o.get("Deposit_Paid") or 0.0)
                rem_amt = max(0.0, tot_ttc - paid)
                if rem_amt > 0.01:
                    pay_line = f"PL تحصيل: {format_money(rem_amt)} DA"
                    has_cod_due = True
                else:
                    pay_line = "خالص مسبقاً (0 DA تحصيل)"
            else:
                pay_line = "PC (خالص)"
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
            meta_txt = f"{pay_line}\nالنقل: {payer}" + (f"\n\u2066{dt_part}\u2069" if dt_part else "")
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

        tbl.verticalHeader().setDefaultSectionSize(72)
        for r_i in range(len(orders)):
            o = orders[r_i]
            has_extra_line = bool(o.get("_is_grouped") or o.get("_is_topup"))
            tbl.setRowHeight(r_i, 78 if has_extra_line else 70)
        total_rows_h = sum(tbl.rowHeight(r_i) for r_i in range(len(orders)))
        tbl.setFixedHeight(min(520, 44 + total_rows_h))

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

        lbl_drv_auto = QLabel(f"أجرة السائق: \u2066{format_money(auto_drv_cost)} DA\u2069")
        lbl_drv_auto.setStyleSheet(
            "background:#F0FDFA; color:#0F766E; border:1.5px solid #99F6E4; "
            "border-radius:6px; padding:5px 12px; font-size:13px; font-weight:900;"
        )
        pb.addWidget(lbl_drv_auto)

        lbl_fee_auto = QLabel(f"الزبائن ({cli_cnt} على الزبون / {str_cnt} على المحل)")
        lbl_fee_auto.setVisible(False)
        pb.addWidget(lbl_fee_auto)

        pb.addStretch()
        lbl_locked_badge = QLabel("✓ تلقائي")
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
                src_tag = " [من لا كيس]"
            else:
                collected_fees = cli_cnt * fee_each
                src_tag = ""
            net = collected_fees - drv_cost
            km_tag = ""
            if net > 0:
                lbl_net.setText(f"✅ ربح النقل: +{format_money(net)} DA{src_tag}{km_tag}")
                lbl_net.setStyleSheet(
                    "background:#D1FAE5; color:#065F46; border:1px solid #6EE7B7; "
                    "border-radius:6px; padding:4px 10px; font-size:12px; font-weight:800;"
                )
            elif net == 0:
                lbl_net.setText(f"⚖ متوازن: 0 DA{src_tag}{km_tag}")
                lbl_net.setStyleSheet(
                    "background:#DBEAFE; color:#1E40AF; border:1px solid #93C5FD; "
                    "border-radius:6px; padding:4px 10px; font-size:12px; font-weight:800;"
                )
            else:
                lbl_net.setText(f"⚠ خسارة: {format_money(net)} DA{km_tag} — يُنصح بتجميعة")
                lbl_net.setStyleSheet(
                    "background:#FEE2E2; color:#991B1B; border:1px solid #FCA5A5; "
                    "border-radius:6px; padding:4px 10px; font-size:12px; font-weight:800;"
                )
            if route["cod_total"] > 0.01:
                to_hand_in = route["cod_total"] - drv_cost
                lbl_settle.setText(
                    f"صافي تسوية الكاس (PL − السائق {format_money(drv_cost)} DA): \u2066{format_money(to_hand_in)} DA\u2069"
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
        lbl_hint = QLabel("💡 #1 يُحمَّل أولاً في مؤخرة المركبة (الأبعد) • ➕ تكملة = مضافة من الطاهير لاستغلال المساحة الفارغة.")
        lbl_hint.setWordWrap(True)
        lbl_hint.setStyleSheet("font-size:11px; color:#64748B; font-weight:600;")
        bot_wrap.addWidget(lbl_hint)

        bot = QHBoxLayout()
        bot.setSpacing(8)
        bot.addStretch()

        cmb_tr = QComboBox()
        cmb_tr.setMinimumWidth(175)
        cmb_tr.addItem("— اختر السائق —", None)
        for t in self._transporters:
            tname = str(t.get("Full_Name") or "").strip()
            tphone = str(t.get("Phone") or "").strip()
            if tname:
                badge = "🛡️ " if int(t.get("Is_Warehouse_Approved") or 0) else ""
                disp = f"{badge}{tname} ({tphone})" if tphone else f"{badge}{tname}"
                cmb_tr.addItem(disp, t)
        bot.addWidget(cmb_tr)

        btn_publish = QPushButton("📢 نشر للسائقين")
        btn_publish.setFixedHeight(34)
        btn_publish.setCursor(Qt.PointingHandCursor)
        btn_publish.setToolTip("نشر الجولة على بوابة السائقين (معلومات عامة فقط قبل القبول — أول سائق يقبلها يحجزها فوراً)")
        btn_publish.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; "
            "border-radius:7px; padding:0 12px; font-weight:800; font-size:11.5px; }"
            "QPushButton:hover { background:#115E59; }"
        )
        btn_publish.clicked.connect(
            lambda _=False, idx=route_idx, r=route: self._publish_route_to_driver_portal(idx, r)
        )
        bot.addWidget(btn_publish)

        btn_wa = QPushButton("💬 WhatsApp للسائق")
        btn_wa.setFixedHeight(34)
        btn_wa.setCursor(Qt.PointingHandCursor)
        btn_wa.setToolTip("نسخ ملخص الجولة وفتحه مباشرةً في WhatsApp لإرساله للسائق")
        btn_wa.setStyleSheet(
            "QPushButton { background:#DCFCE7; color:#166534; border:1.5px solid #86EFAC; "
            "border-radius:7px; padding:0 12px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#BBF7D0; border-color:#16A34A; }"
        )
        btn_wa.clicked.connect(
            lambda _=False, idx=route_idx, r=route, c=cmb_tr: self._send_route_whatsapp(idx, r, c)
        )
        bot.addWidget(btn_wa)

        btn_pdf = QPushButton("🖨️ ورقة الطريق PDF")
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

        btn_assign = QPushButton("اعتماد وتعيين السائق")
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
                chk_txt = (
                    f"📥 سحب مدمج مع الجولة (في طريق الرجعة): {detail_txts}  •  "
                    f"💰 توفير ترانسبور: +{savings_da:,} DA (0 DA زيادة)".replace(",", " ")
                )
                # Also add a prominent, unmistakable green banner INSIDE the route card itself
                pk_card = QFrame()
                pk_card.setStyleSheet(
                    "QFrame { background:#ECFDF5; border:2px solid #059669; border-right:6px solid #059669; border-radius:9px; }"
                    "QLabel { border:none; background:transparent; }"
                )
                pk_lay = QVBoxLayout(pk_card)
                pk_lay.setContentsMargins(14, 10, 14, 10)
                pk_lay.setSpacing(4)
                pk_title = QLabel(
                    f"📥 سحب سلعة مدمج مع هذه الجولة (في طريق الرجعة)   •   💰 توفير +{savings_da:,} DA".replace(",", " ")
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
                n_sl = len(self._pending_be_slips)
                chk_txt = (
                    f"📥 إرفاق وصولات جلب المخزون المنتظرة ({n_sl}) مع هذه الجولة "
                    "(المستعجل يبقى مستقلاً افتراضياً)"
                )

            chk_be = QCheckBox(chk_txt)
            chk_be.setChecked(bool(auto_list))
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
            bot_wrap.addWidget(chk_be)

        bot_wrap.addLayout(bot)
        lay.addLayout(bot_wrap)

        return card

    def _publish_route_to_driver_portal(self, route_idx: int, route: Dict[str, Any]) -> None:
        """Publish a route to the Driver Portal board (general info only until claimed)."""
        from PySide6.QtWidgets import QApplication
        from api.driver_portal import get_lan_ip, publish_route_to_board

        db_obj = getattr(self.data_manager, "db", None)
        if not db_obj:
            QMessageBox.warning(self, "تنبيه", "قاعدة البيانات غير متاحة حالياً.")
            return

        period_lbl = self.cmb_period.currentText() if hasattr(self, "cmb_period") else "كل اليوم"
        used_pts = float(route.get("used_pts") or 1.0)
        load_type = "شحنة خفيفة — توصيل سريع" if used_pts <= 3.0 else ("شحنة متوسطة — توصيل مجمّع" if used_pts <= 6.0 else "شحنة ثقيلة")

        private_stops = []
        for o in route.get("orders") or []:
            b_type = str(o.get("Bond_Type") or "").upper()
            if b_type == "BON_LIVRAISON":
                tot = float(o.get("Total_Amount_TTC") or 0.0)
                paid = float(o.get("Amount_Paid_Total") or o.get("Deposit_Paid") or 0.0)
                rem = max(0.0, tot - paid)
                pay_s = (
                    f"PL تحصيل: \u2066{format_money(rem)} DA\u2069"
                    if rem > 0.01
                    else "خالص مسبقاً (\u20660 DA\u2069)"
                )
            else:
                pay_s = "خالص (PC)"
            # PRIVACY: NEVER include CLIENT/MAGASIN payer or store transport fee!
            private_stops.append({
                "order_number": str(o.get("Order_Number") or ""),
                "zone": str(o.get("_zone_label") or ""),
                "address": str(o.get("Delivery_Address") or "—"),
                "client_name": str(o.get("Client_Name") or ""),
                "client_phone": str(o.get("Delivery_Phone") or o.get("Client_Phone") or "").strip(),
                "pay_label": pay_s,
            })

        try:
            res = publish_route_to_board(
                db_obj,
                corridor_label=str(route.get("corridor_label") or ""),
                period_label=period_lbl,
                stops_count=int(route.get("unique_stops") or len(private_stops) or 1),
                load_type=load_type,
                driver_fee_da=int(route.get("default_driver_cost") or 0),
                cod_total_da=float(route.get("cod_total") or 0.0),
                private_stops=private_stops,
            )
            url = f"http://{get_lan_ip()}:8787/driver"
            QApplication.clipboard().setText(url)
            drv_fee_int = int(route.get("default_driver_cost") or 0)
            drv_fee_disp = f"{drv_fee_int:,}".replace(",", " ")
            QMessageBox.information(
                self,
                "تم نشر الجولة للسائقين",
                f"✅ تم نشر الجولة بنجاح برمز: \u2066{res['route_code']}\u2069\n"
                f"• الأجرة الظاهرة للسائقين: \u2066{drv_fee_disp} DA\u2069\n"
                f"• رابط بوابة السائقين (تم نسخه للحافظة):\n\u2066{url}\u2069",
            )
        except Exception as exc:
            QMessageBox.warning(self, "خطأ في النشر", str(exc))

    def _send_route_whatsapp(self, route_idx: int, route: Dict[str, Any], cmb_tr: QComboBox) -> None:
        """Copy formatted Arabic route sheet to clipboard and open WhatsApp Web/App for the selected driver."""
        from urllib.parse import quote
        from PySide6.QtWidgets import QApplication

        period_lbl = self.cmb_period.currentText() if hasattr(self, "cmb_period") else "كل اليوم"
        lines = [
            f"🚚 *جولة {route_idx} — {route['corridor_label']}* ({period_lbl})",
            f"📍 الانطلاق: الطاهير وسط المدينة",
            f"📌 {route['unique_stops']} محطة • ⏱ ~{route['est_duration_min']} د • الحجم: {route['used_pts']}/{route['capacity_pts']} نقطة",
        ]
        if float(route.get("cod_total") or 0.0) > 0.01:
            lines.append(f"💰 *مجموع تحصيل PL: {format_money(route['cod_total'])} DA*")
        lines.append("──────────────")

        for o in route.get("orders") or []:
            ord_no = str(o.get("Order_Number") or "")
            cli = str(o.get("Client_Name") or "")
            tel = str(o.get("Delivery_Phone") or o.get("Client_Phone") or "").strip()
            addr = str(o.get("Delivery_Address") or "—").strip()
            zone = str(o.get("_zone_label") or "").strip()
            urg = " 🚨 مستعجل" if "[URGENT]" in str(o.get("Delivery_Notes") or "") else ""
            b_type = str(o.get("Bond_Type") or "").upper()
            if b_type == "BON_LIVRAISON":
                tot = float(o.get("Total_Amount_TTC") or 0.0)
                paid = float(o.get("Amount_Paid_Total") or o.get("Deposit_Paid") or 0.0)
                rem = max(0.0, tot - paid)
                pay_s = f"PL تحصيل: {format_money(rem)} DA" if rem > 0.01 else "خالص مسبقاً (0 DA تحصيل)"
            else:
                pay_s = "PC (خالص)"
            pickup_srcs = [str(s).upper() for s in (o.get("_pickup_sources") or [])]
            pickup_lbls = []
            if "ETS_KENIOUA" in pickup_srcs:
                pickup_lbls.append("مخزن بوشرقة")
            if "JIJEL_CASINO" in pickup_srcs:
                pickup_lbls.append("محل جيجل كنيوة")
            pickup_line = f"   📦 استلام قبل التسليم: {' + '.join(pickup_lbls)}" if pickup_lbls else ""
            lines.append(f"*{o['_stop_seq']}. {ord_no}*{urg} (تحميل #{o['_load_seq']})")
            if pickup_line:
                lines.append(pickup_line)
            lines.append(f"   📍 {zone + ' — ' if zone else ''}{addr}")
            lines.append(f"   👤 {cli}" + (f" • ☎ {tel}" if tel else ""))
            lines.append(f"   💳 {pay_s}")

        attached_be = route.get("_attached_be_slips") or []
        if attached_be:
            lines.append("──────────────")
            lines.append("📥 *في طريق الرجعة للمحل — سحب من المخزن (BE):*")
            for sl in attached_be:
                urg = f" 🚨 مستعجل ({int(sl.get('Driver_Fee_DA') or 0)} DA)" if int(sl.get("Is_Urgent") or 0) else ""
                its = " ، ".join(f"{it.get('name')} ×{it.get('qty')}" for it in (sl.get("items") or []))
                lines.append(f"• {sl.get('Slip_Ref')} — {sl.get('Source_Short')}{urg}: {its}")

        msg = "\n".join(lines)
        QApplication.clipboard().setText(msg)

        drv = cmb_tr.currentData()
        if (route.get("_attached_be_slips") or []) and isinstance(drv, dict):
            if not int(drv.get("Is_Warehouse_Approved") or 0):
                QMessageBox.warning(
                    self,
                    "🛡️ سائق غير معتمد",
                    f"الجولة تتضمن وصولات سحب من المخزن.\n"
                    f"لا يمكن إرسالها عبر WhatsApp للسائق غير المعتمد «{drv.get('Full_Name')}» — اختر سائقاً معتمداً (🛡️).",
                )
                return
        raw_phone = str((drv or {}).get("Phone") or "") if isinstance(drv, dict) else ""
        digits = "".join(ch for ch in raw_phone if ch.isdigit())
        if digits.startswith("0") and len(digits) == 10:
            digits = "213" + digits[1:]
        elif digits.startswith("213"):
            pass
        else:
            digits = ""

        wa_url = f"https://wa.me/{digits}?text={quote(msg)}" if digits else f"https://wa.me/?text={quote(msg)}"
        QDesktopServices.openUrl(QUrl(wa_url))
        QMessageBox.information(
            self,
            "تم تجهيز رسالة WhatsApp",
            "✅ تم نسخ تفاصيل الجولة إلى الحافظة وفتح WhatsApp.\n"
            + (f"المستلم: {drv.get('Full_Name')} ({raw_phone})" if digits else "اختر السائق من WhatsApp ثم اضغط إرسال."),
        )

    def _export_route_pdf(self, route_idx: int, route: Dict[str, Any], combo: QComboBox) -> None:
        sel = combo.currentData()
        drv_name = str(sel.get("Full_Name") or "").strip() if isinstance(sel, dict) else "غير معيّن"
        drv_phone = str(sel.get("Phone") or "").strip() if isinstance(sel, dict) else ""
        default_name = f"Feuille_Route_G{route_idx}_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "حفظ ورقة الطريق والتحميل (PDF)",
            os.path.join(os.path.expanduser("~"), "Desktop", default_name),
            "PDF Files (*.pdf)",
        )
        if not out_path:
            return

        import html as _html
        rows_html = []
        for o in route["orders"]:
            ord_no = _html.escape(str(o.get("Order_Number") or ""))
            cli = _html.escape(str(o.get("Client_Name") or ""))
            tel = _html.escape(str(o.get("Delivery_Phone") or o.get("Client_Phone") or "—"))
            addr = _html.escape(str(o.get("Delivery_Address") or "—"))
            zone = _html.escape(str(o.get("_zone_label") or ""))
            b_type = str(o.get("Bond_Type") or "").upper()
            if b_type == "BON_LIVRAISON":
                tot_ttc = float(o.get("Total_Amount_TTC") or 0.0)
                paid = float(o.get("Amount_Paid_Total") or o.get("Deposit_Paid") or 0.0)
                rem = max(0.0, tot_ttc - paid)
                pay_txt = f"PL — تحصيل {format_money(rem)} DA" if rem > 0.01 else "خالص مسبقاً (0 DA تحصيل)"
            else:
                pay_txt = "PC (خالص)"
            p_parts = []
            for ln in (o.get("lines") or []):
                rem_q = max(0, int(ln.get("Quantity_Ordered") or 0) - int(ln.get("Quantity_Dispatched") or 0))
                if rem_q > 0:
                    p_parts.append(f"{_html.escape(str(ln.get('Product_Name') or ''))} ×{rem_q}")
            pickup_srcs = [str(s).upper() for s in (o.get("_pickup_sources") or [])]
            if "ETS_KENIOUA" in pickup_srcs:
                p_parts.append("<b>[📦 استلام: مخزن بوشرقة]</b>")
            if "JIJEL_CASINO" in pickup_srcs:
                p_parts.append("<b>[📦 استلام: محل جيجل كنيوة]</b>")
            prods_txt = "<br/>".join(p_parts) if p_parts else "—"
            rows_html.append(
                f"<tr>"
                f"<td align='center'>☐</td>"
                f"<td align='center'><b>محطة {o['_stop_seq']}</b></td>"
                f"<td align='center'><b>#{o['_load_seq']}</b></td>"
                f"<td align='center'><b>{ord_no}</b></td>"
                f"<td>{zone}</td>"
                f"<td>{cli}<br/>{tel}</td>"
                f"<td>{addr}</td>"
                f"<td>{prods_txt}</td>"
                f"<td align='center'>{pay_txt}</td>"
                f"</tr>"
            )

        for sl in (route.get("_attached_be_slips") or []):
            sref = _html.escape(str(sl.get("Slip_Ref") or ""))
            src = _html.escape(str(sl.get("Source_Short") or ""))
            drv_n = _html.escape(str(sl.get("Driver_Name") or "—"))
            is_u = bool(int(sl.get("Is_Urgent") or 0))
            fee = int(sl.get("Driver_Fee_DA") or 0)
            its = "<br/>".join(
                f"{_html.escape(str(it.get('name') or ''))} ×{int(it.get('qty') or 1)}"
                for it in (sl.get("items") or [])
            )
            bg = "#FECACA" if is_u else "#BBF7D0"
            pay_s = f"🚨 مستعجل ({fee} DA)" if is_u else "دخول مخزن (BE)"
            rows_html.append(
                f"<tr style='background:{bg};'>"
                f"<td align='center'>☐</td>"
                f"<td align='center'><b>📥 BE</b></td>"
                f"<td align='center'>—</td>"
                f"<td align='center'><b>{sref}</b></td>"
                f"<td>{src}</td>"
                f"<td>🛡️ {drv_n}</td>"
                f"<td>{_html.escape(str(sl.get('Source_Address') or '—'))}</td>"
                f"<td>{its}</td>"
                f"<td align='center'><b>{pay_s}</b></td>"
                f"</tr>"
            )

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        html = f"""
        <html dir='rtl'>
        <body style='font-family: Cairo, Segoe UI, Arial; font-size: 9.5pt; color: #0F172A;'>
          <h2 style='margin:0; color:#0F766E;'>ورقة الطريق والتحميل — الجولة {route_idx}</h2>
          <p style='margin:4px 0;'>
            <b>نقطة الانطلاق:</b> الطاهير (وسط المدينة) &nbsp;|&nbsp;
            <b>المحور:</b> {route['corridor_label']} &nbsp;|&nbsp;
            <b>التاريخ:</b> {now_str}
          </p>
          <p style='margin:4px 0;'>
            <b>السائق:</b> {drv_name} {f'({drv_phone})' if drv_phone else ''} &nbsp;|&nbsp;
            <b>الامتلاء:</b> {route['used_pts']}/{route['capacity_pts']} نقطة ({route['fill_pct']}%) &nbsp;|&nbsp;
            <b>الوقت التقديري:</b> ~{route['est_duration_min']} دقيقة &nbsp;|&nbsp;
            <b>مجموع تحصيل PL:</b> {format_money(route['cod_total'])} DA
          </p>
          <table width='100%' border='1' cellspacing='0' cellpadding='5' style='border-collapse:collapse; margin-top:10px;'>
            <tr style='background:#E6F4F1;'>
              <th>تم</th><th>المحطة</th><th>التحميل</th><th>البون</th>
              <th>الحي / المنطقة</th><th>الزبون والهاتف</th><th>العنوان</th><th>المنتجات</th><th>الدفع</th>
            </tr>
            {''.join(rows_html)}
          </table>
          <p style='margin-top:10px; font-size:9pt; color:#475569;'>
            * التحميل بالعكس: القطعة رقم <b>#1</b> تُحمَّل أولاً في مؤخرة المركبة (الأبعد)، وآخر رقم عند الباب (الأقرب للطاهير).
          </p>
        </body>
        </html>
        """
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(out_path)
        doc = QTextDocument()
        doc.setHtml(html)
        doc.print_(printer)
        QDesktopServices.openUrl(QUrl.fromLocalFile(out_path))

    def _assign_route_driver(self, route: Dict[str, Any], combo: QComboBox) -> None:
        sel = combo.currentData()
        if not isinstance(sel, dict):
            QMessageBox.warning(self, "تنبيه", "الرجاء اختيار السائق أولاً.")
            return
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        tid = sel.get("Transporter_ID")
        tname = str(sel.get("Full_Name") or "").strip()
        tphone = str(sel.get("Phone") or "").strip()
        if (route.get("_attached_be_slips") or []) and not int(sel.get("Is_Warehouse_Approved") or 0):
            QMessageBox.warning(
                self,
                "🛡️ سائق غير معتمد",
                f"الجولة تتضمن وصولات سحب من المخزن.\n"
                f"لا يمكن تعيين السائق غير المعتمد «{tname}» — اختر سائقاً معتمداً (🛡️) أو أزل علامة الإرفاق.",
            )
            return
        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)

        # Guard against silently overwriting a route already CLAIMED by another driver on /driver
        db_obj = getattr(self.data_manager, "db", None)
        if db_obj and hasattr(db_obj, "get_db_connection"):
            try:
                import json as _json
                order_nums = {str(o.get("Order_Number") or "").strip() for o in route["orders"] if o.get("Order_Number")}
                with db_obj.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    cur.execute(
                        "SELECT Route_ID, Route_Code, Claimed_By_Name, Claimed_By_Phone, Private_Stops_JSON "
                        "FROM Driver_Routes_Board WHERE Status = 'CLAIMED'"
                    )
                    for cr in (cur.fetchall() or []):
                        try:
                            stops = _json.loads(cr.get("Private_Stops_JSON") or "[]")
                        except Exception:
                            stops = []
                        stop_nums = {str(s.get("order_number") or "").strip() for s in stops if isinstance(s, dict)}
                        if order_nums & stop_nums:
                            c_name = str(cr.get("Claimed_By_Name") or "").strip()
                            if c_name and c_name.lower() != tname.lower():
                                QMessageBox.warning(
                                    self,
                                    "🔒 جولة محجوزة عبر بوابة السائقين",
                                    f"هذه الجولة محجوزة حالياً ({cr.get('Route_Code')}) باسم السائق: {c_name}.\n"
                                    "لتغيير السائق، اسحب الجولة أولاً بموافقة Admin من شاشة Sortie Magasin.",
                                )
                                return
            except Exception:
                pass

        ok_cnt = 0
        for o in route["orders"]:
            oid = int(o.get("Order_ID") or 0)
            if not oid:
                continue
            try:
                self.data_manager.bonds.assign_transporter_to_bon(
                    order_id=oid,
                    transporter_id=tid,
                    transporter_name=tname,
                    transporter_phone=tphone,
                    user_id=uid,
                )
                ok_cnt += 1
            except Exception:
                pass
        if ok_cnt > 0:
            self.any_assigned = True
            QMessageBox.information(
                self,
                "تم تعيين الجولة",
                f"تم تعيين السائق «{tname}» لـ {ok_cnt} طلبية على محور:\n{route['corridor_label']}",
            )
