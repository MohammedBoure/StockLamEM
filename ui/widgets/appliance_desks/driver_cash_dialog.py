# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/driver_cash_dialog.py
================================================
Clean, modern dialog to track pending cash held by independent drivers on
dispatched Paiement à la livraison (PL / BL) bons, with 1-click settlement
into La Caisse.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui.theme_tokens import (
    BRAND_TEAL,
    BRAND_TEAL_ALT,
    BRAND_TEAL_TINT,
    CARD_BG,
    CLEAN_TABLE_QSS,
    FILTER_CHIP_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
    TEXT_MUTED,
    TEXT_PRIMARY,
    fit_dialog_to_screen,
)
from ui.formatting import format_money


def _resolve_active_session_id(data_manager: Any) -> Optional[int]:
    """Best-effort resolution of an active cash session ID for COD settlement."""
    if not data_manager:
        return None
    for attr in ("cash_session_id", "active_cash_session_id"):
        val = getattr(data_manager, attr, None)
        if val:
            return int(val)
    if hasattr(data_manager, "cash") and hasattr(data_manager.cash, "get_open_session"):
        try:
            uid = int((getattr(data_manager, "current_user", None) or {}).get("User_ID") or 1)
            s = data_manager.cash.get_open_session(uid)
            if isinstance(s, dict) and (s.get("Session_ID") or s.get("session_id")):
                return int(s.get("Session_ID") or s.get("session_id"))
        except Exception:
            pass
    if hasattr(data_manager, "bonds") and hasattr(data_manager.bonds, "get_open_cash_session"):
        try:
            s = data_manager.bonds.get_open_cash_session()
            if isinstance(s, dict) and (s.get("Session_ID") or s.get("session_id")):
                return int(s.get("Session_ID") or s.get("session_id"))
        except Exception:
            pass
    return 1


class DriverCashTrackingDialog(QDialog):
    """Track every PL / BL bon with remaining balance owed by drivers."""

    def __init__(self, data_manager: Any = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.data_manager = data_manager
        self._rows: List[Dict[str, Any]] = []
        self._selected_driver: str = "__ALL__"
        self.settled_any = False

        self.setObjectName("DriverCashTrackingDialog")
        self.setWindowTitle("💰 متابعة أموال السائقين — وصولات الدفع عند الاستلام (PL)")
        self.setLayoutDirection(Qt.RightToLeft)
        self.resize(1220, 680)
        self.setMinimumSize(860, 500)
        self.setStyleSheet(
            "QDialog#DriverCashTrackingDialog { background:#F3F6FA; color:#0F172A; }"
            "QDialog#DriverCashTrackingDialog QLabel { border:none; background:transparent; }"
        )

        self._init_ui()
        self.refresh_data()
        fit_dialog_to_screen(self, center=True)

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Header
        hdr = QFrame()
        hdr.setObjectName("DrvCashHeader")
        hdr.setStyleSheet(
            "QFrame#DrvCashHeader { background:#FFFFFF; border:1px solid #D8E1EC; border-radius:12px; }"
            "QFrame#DrvCashHeader QLabel { border:none; background:transparent; }"
        )
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(16, 12, 16, 12)
        hl.setSpacing(12)

        title_v = QVBoxLayout()
        title_v.setSpacing(2)
        lbl_t = QLabel("💰 متابعة أموال السائقين (PL / الدفع عند الاستلام)")
        lbl_t.setStyleSheet(f"font-size:17px; font-weight:900; color:{BRAND_TEAL_ALT};")
        lbl_s = QLabel("تُظهر هذه الشاشة كل بون PL مازال فيه مبلغ غير مسلّم للكاشير — اضغط «استلمت المبلغ» فور تسليم السائق.")
        lbl_s.setStyleSheet(f"font-size:12px; color:{TEXT_MUTED};")
        title_v.addWidget(lbl_t)
        title_v.addWidget(lbl_s)
        hl.addLayout(title_v, 1)

        self.cmb_method = QComboBox()
        self.cmb_method.setFixedHeight(34)
        self.cmb_method.addItems(["Cash", "BaridiMob", "CCP", "TPE"])
        self.cmb_method.setToolTip("طريقة الاستلام عند تسوية المبلغ في الصندوق")
        self.cmb_method.setStyleSheet(
            "QComboBox { background:#F8FAFC; border:1px solid #CBD5E1; border-radius:8px; "
            "padding:4px 10px; font-weight:700; font-size:12px; }"
        )
        lbl_m = QLabel("طريقة الدفع:")
        lbl_m.setStyleSheet("font-size:12px; font-weight:700; color:#334155;")
        hl.addWidget(lbl_m)
        hl.addWidget(self.cmb_method)

        btn_pay_drv = QPushButton("💸 دفع أجرة السائق (Décharge)")
        btn_pay_drv.setObjectName("BtnCaissePayDriverDecharge")
        btn_pay_drv.setFixedHeight(34)
        btn_pay_drv.setCursor(Qt.PointingHandCursor)
        btn_pay_drv.setToolTip("حساب ودفع أجرة السائق أوتوماتيكياً من Décharge Transport & Livraison")
        btn_pay_drv.setStyleSheet(
            "QPushButton#BtnCaissePayDriverDecharge { background:#FFFBEB; color:#B45309; "
            "border:1.5px solid #F59E0B; border-radius:8px; padding:0 14px; font-size:12px; font-weight:800; }"
            "QPushButton#BtnCaissePayDriverDecharge:hover { background:#FEF3C7; border-color:#D97706; }"
        )
        btn_pay_drv.clicked.connect(self._pay_driver_decharge_auto)
        hl.addWidget(btn_pay_drv)

        btn_ref = QPushButton("🔄 تحديث")
        btn_ref.setFixedHeight(34)
        btn_ref.setCursor(Qt.PointingHandCursor)
        btn_ref.setStyleSheet(SLATE_OUTLINE_QSS)
        btn_ref.clicked.connect(self.refresh_data)
        hl.addWidget(btn_ref)
        root.addWidget(hdr)

        # KPI Strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_total = self._make_kpi("إجمالي المبالغ المعلقة عند السائقين", "0 DA", "#DC2626", "#FEF2F2", "#FCA5A5")
        self.kpi_dispatched = self._make_kpi("خرجت مع السائق (بانتظار التسليم)", "0 DA", "#B45309", "#FFFBEB", "#FCD34D")
        self.kpi_bons = self._make_kpi("عدد الوصولات المعلقة", "0", BRAND_TEAL_ALT, BRAND_TEAL_TINT, "#99F6E4")
        self.kpi_drivers = self._make_kpi("عدد السائقين المعنيين", "0", "#1D4ED8", "#EFF6FF", "#BFDBFE")
        for card in (self.kpi_total, self.kpi_dispatched, self.kpi_bons, self.kpi_drivers):
            kpi_row.addWidget(card, 1)
        root.addLayout(kpi_row)

        # Driver filter pills
        self.filter_wrap = QWidget()
        self.filter_lay = QHBoxLayout(self.filter_wrap)
        self.filter_lay.setContentsMargins(0, 0, 0, 0)
        self.filter_lay.setSpacing(6)
        self._drv_group = QButtonGroup(self)
        self._drv_group.setExclusive(True)
        root.addWidget(self.filter_wrap)

        # Table
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels([
            "رقم البون",
            "السائق",
            "الزبون والهاتف",
            "العنوان",
            "المجموع TTC",
            "المدفوع مسبقاً",
            "المبلغ عند السائق",
            "الحالة",
            "إجراء",
        ])
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.horizontalHeader().setFixedHeight(38)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        hdr_v = self.table.horizontalHeader()
        hdr_v.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr_v.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr_v.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr_v.setSectionResizeMode(3, QHeaderView.Stretch)
        hdr_v.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr_v.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr_v.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hdr_v.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hdr_v.setSectionResizeMode(8, QHeaderView.Fixed)
        self.table.setColumnWidth(8, 168)
        root.addWidget(self.table, 1)

        # Footer
        foot = QHBoxLayout()
        self.lbl_empty = QLabel("✅ ممتاز! لا توجد أي مبالغ معلقة عند السائقين حالياً.")
        self.lbl_empty.setStyleSheet("font-size:13px; font-weight:800; color:#047857;")
        self.lbl_empty.setVisible(False)
        foot.addWidget(self.lbl_empty)
        foot.addStretch(1)
        btn_close = QPushButton("إغلاق")
        btn_close.setFixedHeight(34)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setStyleSheet(SLATE_OUTLINE_QSS)
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        root.addLayout(foot)

    def _make_kpi(self, title: str, value: str, fg: str, bg: str, border: str) -> QFrame:
        f = QFrame()
        f.setStyleSheet(
            f"QFrame {{ background:{bg}; border:1.5px solid {border}; border-radius:10px; }}"
            "QFrame QLabel { border:none; background:transparent; }"
        )
        v = QVBoxLayout(f)
        v.setContentsMargins(12, 9, 12, 9)
        v.setSpacing(2)
        lt = QLabel(title)
        lt.setStyleSheet(f"font-size:11.5px; font-weight:700; color:{fg};")
        lv = QLabel(value)
        lv.setObjectName("kpiVal")
        lv.setStyleSheet(f"font-size:19px; font-weight:900; color:{fg};")
        v.addWidget(lt)
        v.addWidget(lv)
        return f

    def refresh_data(self) -> None:
        orders: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "bonds"):
            try:
                orders = self.data_manager.bonds.get_dispatch_order_queue(include_completed=True) or []
            except Exception:
                orders = []

        rows: List[Dict[str, Any]] = []
        for o in orders:
            bt = str(o.get("Bond_Type") or "").upper()
            st = str(o.get("Status") or "").upper()
            if bt != "BON_LIVRAISON" or st == "CANCELLED":
                continue
            oid = int(o.get("Order_ID") or 0)
            tot = float(o.get("Total_Amount_TTC") or o.get("Total_TTC") or 0.0)
            paid = float(o.get("Amount_Paid_Total") or 0.0)
            rem = max(0.0, round(tot - paid, 2))
            if oid and hasattr(self.data_manager, "bonds") and hasattr(self.data_manager.bonds, "get_bon_payments"):
                try:
                    info = self.data_manager.bonds.get_bon_payments(oid)
                    if isinstance(info, dict):
                        bon_info = info.get("bon") if isinstance(info.get("bon"), dict) else info
                        paid = float(bon_info.get("Total_Paid") or bon_info.get("total_paid") or bon_info.get("paid_total") or paid)
                        if "Remaining_Amount" in bon_info:
                            rem = max(0.0, float(bon_info.get("Remaining_Amount") or 0.0))
                        else:
                            rem = max(0.0, round(tot - paid, 2))
                except Exception:
                    pass
            if rem <= 0.01:
                continue

            item = dict(o)
            item["_total"] = tot
            item["_paid"] = paid
            item["_remaining"] = rem
            item["_driver_key"] = str(o.get("Transporter_Name") or "").strip() or "غير معيّن"
            item["_is_dispatched"] = st in ("COMPLETED", "DISPATCHED_PENDING_COD", "PARTIALLY_DISPATCHED")
            rows.append(item)

        self._rows = rows
        self._rebuild_driver_chips()
        self._update_kpis()
        self._render_table()

    def _update_kpis(self) -> None:
        total_rem = sum(r["_remaining"] for r in self._rows)
        dispatched_rem = sum(r["_remaining"] for r in self._rows if r["_is_dispatched"])
        drivers = {r["_driver_key"] for r in self._rows if r["_driver_key"] != "غير معيّن"}
        self.kpi_total.findChild(QLabel, "kpiVal").setText(f"\u2066{format_money(total_rem)} DA\u2069")
        self.kpi_dispatched.findChild(QLabel, "kpiVal").setText(f"\u2066{format_money(dispatched_rem)} DA\u2069")
        self.kpi_bons.findChild(QLabel, "kpiVal").setText(str(len(self._rows)))
        self.kpi_drivers.findChild(QLabel, "kpiVal").setText(str(len(drivers)))

    def _rebuild_driver_chips(self) -> None:
        while self.filter_lay.count():
            it = self.filter_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                self._drv_group.removeButton(w) if isinstance(w, QPushButton) else None
                w.deleteLater()

        totals_by_drv: Dict[str, float] = {}
        for r in self._rows:
            dk = r["_driver_key"]
            totals_by_drv[dk] = totals_by_drv.get(dk, 0.0) + r["_remaining"]

        chips = [("__ALL__", f"الكل ({len(self._rows)})")]
        for dk, amt in sorted(totals_by_drv.items(), key=lambda x: -x[1]):
            chips.append((dk, f"🚚 {dk}: \u2066{format_money(amt)} DA\u2069"))

        valid_keys = {k for k, _ in chips}
        if self._selected_driver not in valid_keys:
            self._selected_driver = "__ALL__"

        for key, label in chips:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(key == self._selected_driver)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(32)
            btn.setStyleSheet(FILTER_CHIP_QSS)
            btn.clicked.connect(lambda _=False, k=key: self._on_select_driver(k))
            self._drv_group.addButton(btn)
            self.filter_lay.addWidget(btn)
        self.filter_lay.addStretch(1)

    def _on_select_driver(self, key: str) -> None:
        self._selected_driver = key
        self._render_table()

    def _render_table(self) -> None:
        shown = [
            r for r in self._rows
            if self._selected_driver == "__ALL__" or r["_driver_key"] == self._selected_driver
        ]
        self.table.setRowCount(0)
        self.lbl_empty.setVisible(len(shown) == 0)

        for row_idx, r in enumerate(shown):
            self.table.insertRow(row_idx)
            self.table.setRowHeight(row_idx, 48)

            it_num = QTableWidgetItem(str(r.get("Order_Number") or ""))
            it_num.setTextAlignment(Qt.AlignCenter)
            it_num.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.table.setItem(row_idx, 0, it_num)

            it_drv = QTableWidgetItem(r["_driver_key"])
            it_drv.setTextAlignment(Qt.AlignCenter)
            it_drv.setForeground(QColor("#0F766E" if r["_driver_key"] != "غير معيّن" else "#94A3B8"))
            self.table.setItem(row_idx, 1, it_drv)

            cli = str(r.get("Client_Name") or "").strip()
            ph = str(r.get("Delivery_Phone") or r.get("Client_Phone") or "").strip()
            it_cli = QTableWidgetItem(f"{cli} ({ph})" if ph else cli)
            self.table.setItem(row_idx, 2, it_cli)

            addr_txt = str(r.get("Delivery_Address") or "—")
            it_addr = QTableWidgetItem(f"\u2066{addr_txt}\u2069" if addr_txt != "—" else "—")
            it_addr.setToolTip(addr_txt)
            it_addr.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row_idx, 3, it_addr)

            it_tot = QTableWidgetItem(f"\u2066{format_money(r['_total'])} DA\u2069")
            it_tot.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row_idx, 4, it_tot)

            it_paid = QTableWidgetItem(f"\u2066{format_money(r['_paid'])} DA\u2069")
            it_paid.setTextAlignment(Qt.AlignCenter)
            it_paid.setForeground(QColor("#047857"))
            self.table.setItem(row_idx, 5, it_paid)

            it_rem = QTableWidgetItem(f"\u2066{format_money(r['_remaining'])} DA\u2069")
            it_rem.setTextAlignment(Qt.AlignCenter)
            it_rem.setForeground(QColor("#DC2626"))
            it_rem.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.table.setItem(row_idx, 6, it_rem)

            notes = str(r.get("Delivery_Notes") or "")
            if "[RETOUR_MAGASIN]" in notes:
                st_txt, st_col = "↩ عاد للمحل", "#B45309"
            elif "[DÉLIVRÉ]" in notes:
                st_txt, st_col = "✓ وصل (ينتظر المال)", "#DC2626"
            elif r["_is_dispatched"]:
                st_txt, st_col = "🚚 خرج مع السائق", "#1D4ED8"
            else:
                st_txt, st_col = "⏳ لم يخرج بعد", "#64748B"
            it_st = QTableWidgetItem(st_txt)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setForeground(QColor(st_col))
            it_st.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(row_idx, 7, it_st)

            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(6, 4, 6, 4)
            wl.setAlignment(Qt.AlignCenter)
            btn_settle = QPushButton("✓ استلمت المبلغ")
            btn_settle.setFixedHeight(32)
            btn_settle.setCursor(Qt.PointingHandCursor)
            inv_id = r.get("Invoice_ID")
            if inv_id and r["_is_dispatched"]:
                btn_settle.setStyleSheet(PRIMARY_CTA_QSS)
                btn_settle.clicked.connect(lambda _=False, row=r: self._settle_row(row))
            else:
                btn_settle.setEnabled(False)
                btn_settle.setToolTip("لا يمكن تسوية المال قبل خروج البون من Sortie Magasin.")
                btn_settle.setStyleSheet(SLATE_OUTLINE_QSS)
            wl.addWidget(btn_settle)
            self.table.setCellWidget(row_idx, 8, wrap)

    def _pay_driver_decharge_auto(self) -> None:
        """Auto-calculate unpaid driver route payout + failed-attempt fees inside La Caisse and record in Décharge Transport."""
        import re
        from datetime import datetime as _dt
        from PySide6.QtWidgets import QInputDialog
        from ui.widgets.appliance_desks.taher_route_optimizer import build_harbin_routes

        if not self.data_manager or not hasattr(self.data_manager, "bonds") or not hasattr(self.data_manager, "decharges"):
            QMessageBox.warning(self, "تنبيه", "نظام الوصولات أو Décharges غير متاح حالياً.")
            return

        try:
            all_orders = self.data_manager.bonds.get_dispatch_order_queue(include_completed=True) or []
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))
            return

        # 1) Regular unpaid deliveries assigned to a driver
        unpaid_by_driver: Dict[str, List[Dict[str, Any]]] = {}
        # 2) Unpaid failed-attempt tags [ATTEMPT_DUE:200 — Driver Name]
        attempts_by_driver: Dict[str, List[Dict[str, Any]]] = {}
        attempt_re = re.compile(r"\[ATTEMPT_DUE:(\d+)\s*—\s*([^\]]+)\]")

        for o in all_orders:
            st = str(o.get("Status") or "").upper()
            notes = str(o.get("Delivery_Notes") or "")
            d_mode = str(o.get("Delivery_Mode") or "").upper()
            drv_name = str(o.get("Transporter_Name") or "").strip()

            for m in attempt_re.finditer(notes):
                a_amt = int(m.group(1))
                a_drv = m.group(2).strip()
                if a_drv and a_amt > 0:
                    attempts_by_driver.setdefault(a_drv, []).append({
                        "order": o,
                        "amount": a_amt,
                        "raw_tag": m.group(0),
                    })

            if st == "CANCELLED" or d_mode != "WITH_DELIVERY" or not drv_name or "[DRV_PAID:" in notes:
                continue
            if "[RETOUR_MAGASIN]" in notes and "[ATTEMPT_DUE:" not in notes:
                # Returned before dispatch or cancelled attempt -> handled separately / 0 DA
                continue
            unpaid_by_driver.setdefault(drv_name, []).append(o)

        all_drivers = sorted(set(unpaid_by_driver.keys()) | set(attempts_by_driver.keys()))
        if not all_drivers:
            QMessageBox.information(
                self,
                "لا توجد مستحقات غير مدفوعة",
                "✅ كل السائقين الذين لديهم طلبيات معيّنة قد تم دفعهم مسبقاً أو لا توجد طلبيات معيّنة حالياً.",
            )
            return

        default_idx = all_drivers.index(self._selected_driver) if self._selected_driver in all_drivers else 0
        drv_name, ok = QInputDialog.getItem(
            self,
            "💸 دفع أجرة السائق (Décharge Transport)",
            "اختر السائق الذي تريد حساب ودفع مستحقاته تلقائياً:",
            all_drivers,
            default_idx,
            False,
        )
        if not ok or not drv_name:
            return

        drv_orders = [o for o in unpaid_by_driver.get(drv_name, []) if "[RETOUR_MAGASIN]" not in str(o.get("Delivery_Notes") or "")]
        drv_attempts = attempts_by_driver.get(drv_name, [])

        route_total = 0
        formulas_list: List[str] = []
        if drv_orders:
            pricing_copies = []
            for _o in drv_orders:
                _cp = dict(_o)
                _cp["Status"] = "PAID_PENDING_DISPATCH"
                _cp["Is_Completed"] = False
                _cp["Delivery_Notes"] = (
                    str(_cp.get("Delivery_Notes") or "")
                    .replace("[MONTER_MAGASIN]", "")
                    .replace("[DÉLIVRÉ]", "")
                )
                _cp["Delivery_Schedule_Type"] = "DATETIME"
                pricing_copies.append(_cp)
            plan = build_harbin_routes(pricing_copies, truck_capacity_pts=99.0, max_drivers=10)
            routes = plan.get("routes") or []
            route_total = int(sum(float(r.get("default_driver_cost") or 0.0) for r in routes))
            formulas_list.extend(str(r.get("driver_formula") or "") for r in routes if r.get("driver_formula"))

        attempt_total = sum(int(a["amount"]) for a in drv_attempts)
        if drv_attempts:
            formulas_list.append(f"محاولات فاشلة (عاد للمحل): {len(drv_attempts)} × 200 = {attempt_total} DA")

        auto_total = route_total + attempt_total
        if auto_total <= 0:
            auto_total = 600

        ord_nums_set = {
            str(o.get("Order_Number") or "")
            for o in (drv_orders + [a["order"] for a in drv_attempts])
            if o.get("Order_Number")
        }
        ord_nums = sorted(ord_nums_set)
        ref_str = ", ".join(ord_nums)[:60]
        formulas = " | ".join(formulas_list)

        import re as _re
        caisse_transport_total = 0
        caisse_transport_cnt = 0
        for _o in drv_orders:
            _m = _re.search(r"\[TRANSPORT_FEE:(\d+)\]", str(_o.get("Delivery_Notes") or ""))
            if _m:
                caisse_transport_total += int(_m.group(1))
                caisse_transport_cnt += 1
        est_net = caisse_transport_total - auto_total
        if caisse_transport_cnt > 0:
            net_lbl = f"+{format_money(est_net)} DA ✅ ربح للمحل" if est_net >= 0 else f"{format_money(est_net)} DA ⚠ دعم من المحل"
            caisse_line = (
                f"• النقل المحصّل في لا كيس ({caisse_transport_cnt} بون): {format_money(caisse_transport_total)} DA\n"
                f"• صافي فرق النقل المتوقع: {net_lbl}\n"
            )
        else:
            caisse_line = "• النقل المحصّل في لا كيس: غير مسجّل بعد على هذه الوصولات\n"

        # Clean payout confirmation dialog with optional Admin-approved adjustment (+/-)
        from PySide6.QtWidgets import QButtonGroup, QComboBox as _QCombo, QLineEdit as _QLine, QSpinBox as _QSpin

        adj_dlg = QDialog(self)
        adj_dlg.setWindowTitle(f"تأكيد ودفع أجرة السائق — {drv_name}")
        adj_dlg.setLayoutDirection(Qt.RightToLeft)
        adj_dlg.setMinimumWidth(470)
        adj_lay = QVBoxLayout(adj_dlg)
        adj_lay.setContentsMargins(16, 14, 16, 14)
        adj_lay.setSpacing(10)

        summary_lbl = QLabel(
            f"<b>السائق:</b> {drv_name}<br/>"
            f"<b>الوصولات ({len(ord_nums)}):</b> {ref_str}<br/>"
            f"<b>الحساب الآلي:</b> {formulas}<br/>"
            + caisse_line.replace("\n", "<br/>")
        )
        summary_lbl.setWordWrap(True)
        summary_lbl.setStyleSheet(
            "background:#F8FAFC; border:1px solid #CBD5E1; border-radius:8px; padding:10px; font-size:12px;"
        )
        adj_lay.addWidget(summary_lbl)

        adj_hdr = QLabel("🔐 تعديل يدوي على الأجرة (يتطلب موافقة الأدمن إذا تغيّر المبلغ):")
        adj_hdr.setStyleSheet("font-size:12px; font-weight:800; color:#0F766E;")
        adj_lay.addWidget(adj_hdr)

        pill_row = QHBoxLayout()
        pill_row.setSpacing(5)
        spn_adj = _QSpin()
        spn_adj.setRange(-20000, 20000)
        spn_adj.setSingleStep(100)
        spn_adj.setSuffix(" DA")
        spn_adj.setValue(0)
        spn_adj.setFixedHeight(32)

        for delta in (-300, -200, 0, 200, 300, 500):
            lbl_p = "0 (متفق)" if delta == 0 else (f"+{delta}" if delta > 0 else f"{delta}")
            pb = QPushButton(lbl_p)
            pb.setFixedHeight(30)
            pb.setCursor(Qt.PointingHandCursor)
            col = "#065F46" if delta > 0 else ("#991B1B" if delta < 0 else "#0F766E")
            bg = "#ECFDF5" if delta > 0 else ("#FEF2F2" if delta < 0 else "#F0FDFA")
            br = "#6EE7B7" if delta > 0 else ("#FCA5A5" if delta < 0 else "#99F6E4")
            pb.setStyleSheet(
                f"QPushButton {{ background:{bg}; color:{col}; border:1px solid {br}; "
                f"border-radius:6px; font-size:11.5px; font-weight:800; padding:0 6px; }}"
            )
            pb.clicked.connect(lambda _=False, v=delta: spn_adj.setValue(v))
            pill_row.addWidget(pb, 1)
        adj_lay.addLayout(pill_row)

        adj_ctrl = QHBoxLayout()
        adj_ctrl.addWidget(QLabel("قيمة التعديل:"))
        adj_ctrl.addWidget(spn_adj, 1)
        adj_lay.addLayout(adj_ctrl)

        reason_wrap = QWidget()
        rw_lay = QVBoxLayout(reason_wrap)
        rw_lay.setContentsMargins(0, 0, 0, 0)
        rw_lay.setSpacing(4)
        cmb_reason = _QCombo()
        cmb_reason.addItems([
            "طريق واعرة / حفر",
            "انتظار طويل عند الزبون",
            "مسافة إضافية / تحويل عنوان",
            "تأخير / خصم مخالفة",
            "سبب آخر…",
        ])
        cmb_reason.setFixedHeight(30)
        txt_custom_reason = _QLine()
        txt_custom_reason.setPlaceholderText("اكتب سبب التعديل بالتفصيل (إجباري)…")
        txt_custom_reason.setFixedHeight(30)
        txt_custom_reason.setVisible(False)
        cmb_reason.currentTextChanged.connect(lambda t: txt_custom_reason.setVisible(t == "سبب آخر…"))
        rw_lay.addWidget(QLabel("سبب التعديل (إجباري للتعديل):"))
        rw_lay.addWidget(cmb_reason)
        rw_lay.addWidget(txt_custom_reason)
        reason_wrap.setVisible(False)
        adj_lay.addWidget(reason_wrap)

        lbl_final_pay = QLabel(f"الإجمالي النهائي للدفع: \u2066{format_money(auto_total)} DA\u2069")
        lbl_final_pay.setStyleSheet(
            "background:#F0FDFA; color:#0F766E; border:1.5px solid #99F6E4; "
            "border-radius:8px; padding:8px; font-size:14px; font-weight:900; qproperty-alignment:AlignCenter;"
        )
        adj_lay.addWidget(lbl_final_pay)

        def _refresh_adj_ui(v: int) -> None:
            new_tot = max(0, auto_total + int(v))
            reason_wrap.setVisible(int(v) != 0)
            if int(v) == 0:
                lbl_final_pay.setText(f"الإجمالي النهائي للدفع: \u2066{format_money(new_tot)} DA\u2069")
                lbl_final_pay.setStyleSheet(
                    "background:#F0FDFA; color:#0F766E; border:1.5px solid #99F6E4; "
                    "border-radius:8px; padding:8px; font-size:14px; font-weight:900; qproperty-alignment:AlignCenter;"
                )
            else:
                sgn = f"+{v}" if v > 0 else f"{v}"
                lbl_final_pay.setText(
                    f"الإجمالي بعد التعديل ({sgn} DA): \u2066{format_money(new_tot)} DA\u2069 — 🔒 يتطلب الأدمن"
                )
                lbl_final_pay.setStyleSheet(
                    "background:#FFFBEB; color:#92400E; border:1.5px solid #FCD34D; "
                    "border-radius:8px; padding:8px; font-size:13px; font-weight:900; qproperty-alignment:AlignCenter;"
                )

        spn_adj.valueChanged.connect(_refresh_adj_ui)

        btns_row = QHBoxLayout()
        btns_row.addStretch()
        b_cancel = QPushButton("إلغاء")
        b_cancel.setFixedHeight(34)
        b_cancel.clicked.connect(adj_dlg.reject)
        b_ok = QPushButton("💸 تأكيد الدفع")
        b_ok.setFixedHeight(34)
        b_ok.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:8px; "
            "padding:0 16px; font-weight:800; font-size:12.5px; }"
        )
        b_ok.clicked.connect(adj_dlg.accept)
        btns_row.addWidget(b_cancel)
        btns_row.addWidget(b_ok)
        adj_lay.addLayout(btns_row)

        if adj_dlg.exec() != QDialog.Accepted:
            return

        adj_delta = int(spn_adj.value())
        final_amount = max(0, auto_total + adj_delta)
        if final_amount <= 0:
            return

        adj_note = ""
        approved_by = None
        if adj_delta != 0:
            picked_r = cmb_reason.currentText().strip()
            if picked_r == "سبب آخر…":
                picked_r = txt_custom_reason.text().strip()
                if not picked_r:
                    QMessageBox.warning(self, "السبب إجباري", "يرجى كتابة سبب تعديل أجرة السائق.")
                    return
            from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
            auth_dlg = AdminAuthModal(
                client_name=f"السائق: {drv_name} ({picked_r})",
                requested_amount=float(final_amount),
                data_manager=self.data_manager,
                parent=self,
                window_title="موافقة الأدمن — تعديل أجرة السائق",
                header_title=f"تعديل أجرة الجولة ({adj_delta:+d} DA) يتطلب موافقة الأدمن",
                amount_label="المبلغ النهائي للدفع",
                confirm_text="مصادقة وتأكيد",
                show_credit_limit=False,
            )
            if auth_dlg.exec() != QDialog.Accepted:
                QMessageBox.information(self, "تم الإلغاء", "لم تتم المصادقة من الأدمن — لم يُسجّل أي دفع.")
                return
            approved_by = int(getattr(auth_dlg, "admin_user_id", 1) or 1)
            adj_note = f" | الأساسي: {auto_total} DA | تعديل (موافقة أدمن #{approved_by}): {adj_delta:+d} DA ({picked_r})"

        try:
            method = self.cmb_method.currentText() or "Cash"
            types = self.data_manager.decharges.get_all_types() or []
            transport_type = next(
                (t for t in types if "transport" in str(t.get("Type_Name") or "").lower() or "livraison" in str(t.get("Type_Name") or "").lower()),
                None,
            )
            type_id = int(transport_type["Type_ID"]) if transport_type else 4
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            reason = f"أجرة توصيل السائق {drv_name} ({len(ord_nums)} بون)"
            final_net = caisse_transport_total - int(final_amount)
            net_note = (
                f" | محصّل لا كيس: {caisse_transport_total} DA | الصافي: {final_net:+d} DA"
                if caisse_transport_cnt > 0
                else ""
            )
            notes = f"{formulas} | الوصولات: {ref_str}{net_note}{adj_note}".strip(" |")

            res = self.data_manager.decharges.create_decharge(
                type_id=type_id,
                payment_method=method,
                amount=float(final_amount),
                reason=reason,
                beneficiary=drv_name,
                reference=ref_str,
                notes=notes,
                user_id=uid,
            )
            stamp = _dt.now().strftime("%d/%m %H:%M")
            paid_tag = f"[{stamp}] [DRV_PAID:{final_amount} DA — {drv_name}]"
            with self.data_manager.db.get_db_connection() as conn:
                cur = conn.cursor()
                # Mark delivered orders as paid
                for o in drv_orders:
                    oid = int(o.get("Order_ID") or 0)
                    if oid > 0:
                        cur.execute(
                            "UPDATE Sales_Orders_Theoretical "
                            "SET Delivery_Notes = CONCAT(COALESCE(Delivery_Notes, ''), %s) "
                            "WHERE Order_ID = %s",
                            (f"\n{paid_tag}", oid),
                        )
                # Convert [ATTEMPT_DUE:...] -> [ATTEMPT_PAID:...] so it's never paid twice AND tomorrow's driver stays clean
                for a in drv_attempts:
                    ao = a["order"]
                    aoid = int(ao.get("Order_ID") or 0)
                    if aoid > 0:
                        cur.execute(
                            "SELECT Delivery_Notes FROM Sales_Orders_Theoretical WHERE Order_ID = %s",
                            (aoid,),
                        )
                        row_n = cur.fetchone()
                        cur_n = str((row_n[0] if row_n else "") or "")
                        paid_att = a["raw_tag"].replace("[ATTEMPT_DUE:", "[ATTEMPT_PAID:")
                        new_n = cur_n.replace(a["raw_tag"], paid_att)
                        cur.execute(
                            "UPDATE Sales_Orders_Theoretical SET Delivery_Notes = %s WHERE Order_ID = %s",
                            (new_n, aoid),
                        )
                conn.commit()
                cur.close()

            self.settled_any = True
            dech_no = str((res or {}).get("decharge_number") or (res or {}).get("Decharge_ID") or "")
            QMessageBox.information(
                self,
                "تم الدفع بنجاح",
                f"✅ تم دفع {format_money(final_amount)} DA للسائق {drv_name} ({method})\n"
                f"وتسجيلها تلقائياً في Décharge → Transport & Livraison"
                + (f" ({dech_no})" if dech_no else "") + ".",
            )
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "تعذّر تسجيل الدفع", str(exc))

    def _settle_row(self, row: Dict[str, Any]) -> None:
        ord_no = str(row.get("Order_Number") or "")
        rem = float(row["_remaining"])
        drv = str(row["_driver_key"])
        inv_id = int(row.get("Invoice_ID") or 0)
        method = self.cmb_method.currentText() or "Cash"

        if not inv_id:
            QMessageBox.warning(self, "تنبيه", "هذا البون لا يحتوي على فاتورة خروج بعد.")
            return

        ans = QMessageBox.question(
            self,
            "تأكيد استلام المبلغ من السائق",
            f"هل استلمت فعلاً مبلغ:\n\n"
            f"• المبلغ: {format_money(rem)} DA\n"
            f"• البون: {ord_no}\n"
            f"• السائق: {drv}\n"
            f"• طريقة الدفع: {method}\n\n"
            "سيتم تسجيل المبلغ مباشرةً في الصندوق (La Caisse).",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ans != QMessageBox.Yes:
            return

        try:
            from datetime import datetime as _dt
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            sess_id = _resolve_active_session_id(self.data_manager)
            self.data_manager.bonds.settle_bon_livraison_cod(
                invoice_id=inv_id,
                cashier_user_id=uid,
                cash_session_id=sess_id,
                collected_cash=Decimal(f"{rem:.2f}"),
                payment_method=method,
            )
            # Automatically mark the PL order as delivered in Sortie Magasin when cashier receives the cash
            oid = int(row.get("Order_ID") or 0)
            stamp_iso = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
            stamp_lbl = _dt.now().strftime("%d/%m %H:%M")
            auto_note = f"[{stamp_lbl}] [DÉLIVRÉ] تلقائياً عند استلام مبلغ PL من السائق ({drv})"
            if oid:
                delivered_ok = False
                if hasattr(self.data_manager.bonds, "mark_delivery_delivered"):
                    try:
                        self.data_manager.bonds.mark_delivery_delivered(
                            order_id=oid,
                            delivered_at=stamp_iso,
                            notes=auto_note,
                            user_id=uid,
                        )
                        delivered_ok = True
                    except Exception:
                        delivered_ok = False
                if (not delivered_ok) and hasattr(self.data_manager, "db"):
                    try:
                        with self.data_manager.db.get_db_connection() as conn:
                            cur = conn.cursor()
                            cur.execute(
                                "SELECT Status, Delivery_Notes FROM Sales_Orders_Theoretical WHERE Order_ID = %s",
                                (oid,),
                            )
                            cur_row = cur.fetchone()
                            cur_st = str((cur_row[0] if cur_row else "") or "").upper()
                            raw_n = str((cur_row[1] if cur_row else "") or "")
                            cleaned = raw_n.replace("[RETOUR_MAGASIN]", "").strip()
                            new_n = f"{cleaned}\n{auto_note}".strip() if cleaned else auto_note
                            # settle_bon_livraison_cod may flip Status to PAID_PENDING_DISPATCH; restore COMPLETED
                            # since the driver already took the goods out and returned with the cash!
                            if cur_st == "PAID_PENDING_DISPATCH" and row.get("_is_dispatched"):
                                cur.execute(
                                    "UPDATE Sales_Orders_Theoretical SET Status = 'COMPLETED', Delivery_Notes = %s WHERE Order_ID = %s",
                                    (new_n, oid),
                                )
                            else:
                                cur.execute(
                                    "UPDATE Sales_Orders_Theoretical SET Delivery_Notes = %s WHERE Order_ID = %s",
                                    (new_n, oid),
                                )
                            conn.commit()
                            cur.close()
                    except Exception:
                        pass
            self.settled_any = True
            QMessageBox.information(
                self,
                "تمت التسوية والتسليم بنجاح",
                f"✅ تم تسجيل {format_money(rem)} DA للبون {ord_no} في الصندوق ({method}).\n"
                "✓ كما تم تحديث حالة البون في Sortie Magasin تلقائياً إلى: وصل للزبون.",
            )
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "تعذّرت التسوية", str(exc))
