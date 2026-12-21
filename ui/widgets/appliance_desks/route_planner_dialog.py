# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/route_planner_dialog.py
==================================================
Clean dialog showing optimized Harbin delivery routes departing from
Taher Centre Ville (الطاهير — وسط المدينة) for up to 3 drivers.
Allows one-click driver assignment for an entire route.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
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
        self.setWindowTitle("تنظيم جولات التوصيل — الانطلاق من الطاهير (وسط المدينة)")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(940, 620)
        self.setStyleSheet(
            "QDialog#RoutePlannerDialog { background:#F8FAFC; }"
            "QLabel { color:#0F172A; }"
            "QComboBox { min-height:34px; border:1px solid #CBD5E1; border-radius:6px; "
            "padding:0 10px; background:#FFFFFF; color:#0F172A; font-weight:700; }"
        )
        self._init_ui()
        self._rebuild_routes()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Header controls
        hdr = QFrame()
        hdr.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; }"
        )
        h_lay = QHBoxLayout(hdr)
        h_lay.setContentsMargins(14, 10, 14, 10)
        h_lay.setSpacing(12)

        lbl_title = QLabel("🚚 جولات هاربين المقترحة  •  نقطة الانطلاق : الطاهير (وسط المدينة)")
        lbl_title.setStyleSheet("font-size:14px; font-weight:800; color:#0F766E; border:none;")
        h_lay.addWidget(lbl_title, 1)

        lbl_cap = QLabel("سعة الهاربين :")
        lbl_cap.setStyleSheet("font-size:12px; font-weight:700; color:#334155; border:none;")
        self.cmb_cap = QComboBox()
        for pts in (6, 8, 10, 12):
            self.cmb_cap.addItem(f"{pts} نقاط", float(pts))
        self.cmb_cap.setCurrentIndex(1)  # 8 pts default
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

        root.addWidget(hdr)

        self.lbl_summary = QLabel("")
        self.lbl_summary.setStyleSheet("font-size:12px; font-weight:700; color:#475569; padding:0 4px;")
        root.addWidget(self.lbl_summary)

        # Scroll area for route cards
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("QScrollArea { border:none; background:transparent; }")
        self.cards_host = QWidget()
        self.cards_host.setStyleSheet("background:transparent;")
        self.cards_lay = QVBoxLayout(self.cards_host)
        self.cards_lay.setContentsMargins(0, 0, 0, 0)
        self.cards_lay.setSpacing(12)
        self.scroll.setWidget(self.cards_host)
        root.addWidget(self.scroll, 1)

        # Footer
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

    def _rebuild_routes(self) -> None:
        self._clear_cards()
        cap = float(self.cmb_cap.currentData() or DEFAULT_HARBIN_CAPACITY_PTS)
        max_drv = int(self.cmb_drivers.currentData() or DEFAULT_DRIVER_COUNT)
        plan = build_harbin_routes(self._orders, truck_capacity_pts=cap, max_drivers=max_drv)
        routes = plan["routes"]
        overflow = plan["unassigned_orders"]

        self.lbl_summary.setText(
            f"إجمالي الطلبيات الجاهزة للتوصيل : {plan['total_ready']}  •  "
            f"الجولات المقترحة : {len(routes)}  •  "
            f"تنتظر جولة لاحقة : {len(overflow)}"
        )

        if not routes:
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

        for idx, route in enumerate(routes, start=1):
            self.cards_lay.addWidget(self._build_route_card(idx, route))

        if overflow:
            names = ", ".join(str(o.get("Order_Number") or "") for o in overflow)
            lbl_ov = QLabel(
                f"⚠ طلبيات بقيت للجولة القادمة (امتلاء الهاربين / عدد السائقين): {names}"
            )
            lbl_ov.setWordWrap(True)
            lbl_ov.setStyleSheet(
                "background:#FFFBEB; color:#B45309; border:1px solid #FCD34D; "
                "border-radius:8px; padding:10px 12px; font-size:12px; font-weight:700;"
            )
            self.cards_lay.addWidget(lbl_ov)

        self.cards_lay.addStretch()

    def _build_route_card(self, route_idx: int, route: Dict[str, Any]) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background:#FFFFFF; border:1.5px solid {route['border']}; border-radius:10px; }}"
            "QLabel { border:none; background:transparent; }"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        # Card header
        top = QHBoxLayout()
        top.setSpacing(10)
        urg_prefix = "🚨 " if route["has_urgent"] else ""
        lbl_r = QLabel(f"{urg_prefix}الجولة {route_idx} — {route['corridor_label']}")
        lbl_r.setStyleSheet(
            f"background:{route['bg']}; color:{route['color']}; border-radius:6px; "
            "padding:4px 10px; font-size:12.5px; font-weight:800;"
        )
        top.addWidget(lbl_r)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(int(route["fill_pct"]))
        bar.setFormat(f"الهـاربين : {route['used_pts']}/{route['capacity_pts']} نقطة ({route['fill_pct']}%)")
        bar.setFixedHeight(24)
        bar.setMinimumWidth(200)
        bar.setStyleSheet(
            "QProgressBar { border:1px solid #CBD5E1; border-radius:6px; background:#F1F5F9; "
            "text-align:center; font-size:11px; font-weight:800; color:#0F172A; }"
            f"QProgressBar::chunk {{ background:{route['color']}; border-radius:5px; }}"
        )
        top.addWidget(bar)
        top.addStretch()

        if route["cod_total"] > 0.01:
            lbl_cod = QLabel(f"تحصيل PL : {format_money(route['cod_total'])} DA")
            lbl_cod.setStyleSheet(
                "background:#FEF2F2; color:#B91C1C; border-radius:6px; padding:4px 10px; "
                "font-size:12px; font-weight:800;"
            )
            top.addWidget(lbl_cod)
        lay.addLayout(top)

        # Orders table (Delivery order + LIFO load order)
        orders = route["orders"]
        tbl = QTableWidget(len(orders), 6)
        tbl.setHorizontalHeaderLabels([
            "ترتيب التوصيل",
            "ترتيب التحميل",
            "رقم البون",
            "الزبون والهاتف",
            "العنوان",
            "الحجم (نقاط)",
        ])
        tbl.verticalHeader().setVisible(False)
        tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        tbl.setFixedHeight(min(220, 36 + len(orders) * 34))
        hh = tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)

        for r_i, o in enumerate(orders):
            it_stop = QTableWidgetItem(f"محطة {o['_stop_seq']}")
            it_stop.setTextAlignment(Qt.AlignCenter)
            it_stop.setFont(QFont("Segoe UI", 9, QFont.Bold))
            tbl.setItem(r_i, 0, it_stop)

            it_load = QTableWidgetItem(f"يُحمَّل #{o['_load_seq']}")
            it_load.setTextAlignment(Qt.AlignCenter)
            it_load.setForeground(QColor("#6D28D9"))
            it_load.setFont(QFont("Segoe UI", 9, QFont.Bold))
            tbl.setItem(r_i, 1, it_load)

            ord_no = str(o.get("Order_Number") or "")
            is_u = "[URGENT]" in str(o.get("Delivery_Notes") or "")
            it_no = QTableWidgetItem(f"🚨 {ord_no}" if is_u else ord_no)
            it_no.setTextAlignment(Qt.AlignCenter)
            it_no.setFont(QFont("Segoe UI", 9, QFont.Bold))
            if is_u:
                it_no.setForeground(QColor("#DC2626"))
            tbl.setItem(r_i, 2, it_no)

            cli = str(o.get("Client_Name") or "")
            tel = str(o.get("Delivery_Phone") or o.get("Client_Phone") or "").strip()
            tbl.setItem(r_i, 3, QTableWidgetItem(f"{cli} ({tel})" if tel else cli))
            tbl.setItem(r_i, 4, QTableWidgetItem(str(o.get("Delivery_Address") or "—")))

            it_pts = QTableWidgetItem(f"{o['_vol_pts']}")
            it_pts.setTextAlignment(Qt.AlignCenter)
            it_pts.setFont(QFont("Segoe UI", 9, QFont.Bold))
            tbl.setItem(r_i, 5, it_pts)

        lay.addWidget(tbl)

        # Assign driver bar
        bot = QHBoxLayout()
        bot.setSpacing(10)
        lbl_hint = QLabel("💡 التحميل بالعكس: #1 يوضع في عمق الشاحنة (الأبعد) حتى يُفرّغ القريب أولاً.")
        lbl_hint.setStyleSheet("font-size:11px; color:#64748B; font-weight:600;")
        bot.addWidget(lbl_hint, 1)

        cmb_tr = QComboBox()
        cmb_tr.setMinimumWidth(210)
        cmb_tr.addItem("— اختر السائق —", None)
        for t in self._transporters:
            tname = str(t.get("Full_Name") or "").strip()
            tphone = str(t.get("Phone") or "").strip()
            if tname:
                cmb_tr.addItem(f"{tname} ({tphone})" if tphone else tname, t)
        bot.addWidget(cmb_tr)

        btn_assign = QPushButton("اعتماد وتعيين السائق للجولة")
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
        lay.addLayout(bot)

        return card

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
        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)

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
