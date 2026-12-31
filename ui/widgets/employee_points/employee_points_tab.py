# -*- coding: utf-8 -*-
"""
ui/widgets/employee_points/employee_points_tab.py
=================================================
Standalone sidebar page (ID 24): Employee Points & Price-Conditional Product Bonus Rules.
  - Tab 1: Leaderboard (TODAY / MONTH / YEAR / ALL) — Seller points + Bonus points + Cashier points.
  - Tab 2: Bonus Rules & Settings — add/toggle/delete Min_Price_TTC product rewards & edit point rates.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from database.employee_points_manager import EmployeePointsManager
from i18n import is_rtl
from ui.formatting import format_money_ltr


class EmployeePointsTab(QWidget):
    """Employee sales & cashier points dashboard + price-conditional product bonus rules."""

    def __init__(
        self,
        data_manager: Any = None,
        current_user: Optional[Dict[str, Any]] = None,
        parent=None,
        embedded: bool = False,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or {}
        self._embedded = bool(embedded)
        self.db = getattr(data_manager, "db", None)
        self.mgr = EmployeePointsManager(self.db) if self.db else None
        self._period = "MONTH"
        self._init_ui()
        self.refresh_data()

    def _init_ui(self) -> None:
        rtl = is_rtl()
        self.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
        root = QVBoxLayout(self)
        if self._embedded:
            root.setContentsMargins(4, 6, 4, 4)
            root.setSpacing(8)
        else:
            root.setContentsMargins(18, 16, 18, 16)
            root.setSpacing(12)

        # Header
        hdr = QFrame()
        hdr.setStyleSheet("QFrame { background:#0F172A; border-radius:12px; } QLabel { border:none; background:transparent; }")
        h_lay = QHBoxLayout(hdr)
        h_lay.setContentsMargins(18, 14, 18, 14)
        title_box = QVBoxLayout()
        t_lbl = QLabel("🏆 النقاط والمكافآت" if rtl else "🏆 Points & Primes Employés")
        t_lbl.setStyleSheet("color:#FFFFFF; font-size:18px; font-weight:900;")
        s_lbl = QLabel(
            "نقاط المبيعات النهائية (بعد خصم الإرجاع) + نقاط الكاس + مكافآت المنتجات المشروطة بالسعر"
            if rtl
            else "Points ventes nettes (retours déduits) + Points caisse + Primes produits conditionnées au prix"
        )
        s_lbl.setStyleSheet("color:#CBD5E1; font-size:12px;")
        title_box.addWidget(t_lbl)
        title_box.addWidget(s_lbl)
        h_lay.addLayout(title_box, 1)

        btn_refresh = QPushButton("🔄 تحديث" if rtl else "🔄 Actualiser")
        btn_refresh.setFixedHeight(36)
        btn_refresh.setCursor(Qt.PointingHandCursor)
        btn_refresh.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:8px; "
            "padding:0 16px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        btn_refresh.clicked.connect(self.refresh_data)
        h_lay.addWidget(btn_refresh)
        if self._embedded:
            hdr.setVisible(False)
        root.addWidget(hdr)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(
            "QTabBar::tab { padding:8px 18px; font-weight:800; font-size:12.5px; }"
            "QTabBar::tab:selected { color:#0F766E; border-bottom:2.5px solid #0F766E; }"
        )

        # --- Tab 1: Leaderboard ---
        tab_lb = QWidget()
        lb_lay = QVBoxLayout(tab_lb)
        lb_lay.setSpacing(10)

        p_row = QHBoxLayout()
        p_row.setSpacing(8)
        self._period_btns: Dict[str, QPushButton] = {}
        for code, lbl in [
            ("TODAY", "اليوم" if rtl else "Aujourd'hui"),
            ("MONTH", "هذا الشهر" if rtl else "Ce mois"),
            ("YEAR", "هذا العام" if rtl else "Cette année"),
            ("ALL", "الكل" if rtl else "Tout"),
        ]:
            b = QPushButton(lbl)
            b.setCheckable(True)
            b.setFixedHeight(34)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=code: self._set_period(k))
            self._period_btns[code] = b
            p_row.addWidget(b)
        p_row.addStretch()
        self.lbl_rate_info = QLabel()
        self.lbl_rate_info.setStyleSheet("color:#475569; font-size:11.5px; font-weight:700;")
        p_row.addWidget(self.lbl_rate_info)
        lb_lay.addLayout(p_row)

        self.tbl_lb = QTableWidget(0, 10)
        self.tbl_lb.setAlternatingRowColors(True)
        self.tbl_lb.verticalHeader().setVisible(False)
        self.tbl_lb.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_lb.setHorizontalHeaderLabels(
            ["#", "الموظف", "الدور", "البونات", "صافي المبيعات", "نقاط البيع", "مكافآت المنتجات", "تحصيل الكاس", "نقاط الكاس", "إجمالي النقاط"]
            if rtl
            else ["#", "Employé", "Rôle", "Bons", "Ventes nettes", "Pts vente", "Primes prod.", "Encaissé caisse", "Pts caisse", "TOTAL PTS"]
        )
        hh = self.tbl_lb.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        for ci in (0, 2, 3, 4, 5, 6, 7, 8, 9):
            hh.setSectionResizeMode(ci, QHeaderView.ResizeToContents)
        lb_lay.addWidget(self.tbl_lb, 1)
        self.tabs.addTab(tab_lb, "🥇 ترتيب النقاط والأداء" if rtl else "🥇 Classement & Points")

        # --- Tab 2: Bonus Rules & Settings ---
        tab_rules = QWidget()
        r_lay = QVBoxLayout(tab_rules)
        r_lay.setSpacing(12)

        # Settings card
        set_card = QFrame()
        set_card.setStyleSheet("QFrame { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:10px; } QLabel { border:none; background:transparent; }")
        sc_lay = QHBoxLayout(set_card)
        sc_lay.setContentsMargins(14, 10, 14, 10)
        sc_lay.setSpacing(14)

        self.spn_s_rate = QDoubleSpinBox()
        self.spn_s_rate.setRange(10, 1000000)
        self.spn_s_rate.setSuffix(" DA = 1 pt")
        self.spn_s_rate.setFixedHeight(32)
        self.spn_c_rate = QDoubleSpinBox()
        self.spn_c_rate.setRange(10, 1000000)
        self.spn_c_rate.setSuffix(" DA = 1 pt")
        self.spn_c_rate.setFixedHeight(32)
        sc_lay.addWidget(QLabel("<b>" + ("البائع:" if rtl else "Vendeur :") + "</b>"))
        sc_lay.addWidget(self.spn_s_rate)
        sc_lay.addWidget(QLabel("<b>" + ("الكاشير:" if rtl else "Caissier :") + "</b>"))
        sc_lay.addWidget(self.spn_c_rate)
        sc_lay.addStretch()
        btn_save_set = QPushButton("💾 حفظ النسبة" if rtl else "💾 Enregistrer")
        btn_save_set.setFixedHeight(34)
        btn_save_set.setStyleSheet("QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:8px; padding:0 14px; font-weight:800; }")
        btn_save_set.clicked.connect(self._save_settings)
        sc_lay.addWidget(btn_save_set)
        r_lay.addWidget(set_card)

        # Add rule card
        add_card = QFrame()
        add_card.setStyleSheet("QFrame { background:#FFFBEB; border:1px solid #FCD34D; border-radius:10px; } QLabel { border:none; background:transparent; }")
        ac_lay = QHBoxLayout(add_card)
        ac_lay.setContentsMargins(14, 10, 14, 10)
        ac_lay.setSpacing(10)

        self.cbo_prod = QComboBox()
        self.cbo_prod.setMinimumWidth(220)
        self.cbo_prod.setFixedHeight(32)
        self.spn_min_price = QDoubleSpinBox()
        self.spn_min_price.setRange(0, 10000000)
        self.spn_min_price.setSuffix(" DA")
        self.spn_min_price.setFixedHeight(32)
        self.spn_bonus_pts = QDoubleSpinBox()
        self.spn_bonus_pts.setRange(0, 10000)
        self.spn_bonus_pts.setSuffix(" pts")
        self.spn_bonus_pts.setFixedHeight(32)
        self.spn_bonus_da = QDoubleSpinBox()
        self.spn_bonus_da.setRange(0, 1000000)
        self.spn_bonus_da.setSuffix(" DA")
        self.spn_bonus_da.setFixedHeight(32)
        self.txt_note = QLineEdit()
        self.txt_note.setPlaceholderText("ملاحظة (اختياري)" if rtl else "Note (optionnel)")
        self.txt_note.setFixedHeight(32)

        btn_add_rule = QPushButton("➕ إضافة قاعدة" if rtl else "➕ Ajouter")
        btn_add_rule.setFixedHeight(34)
        btn_add_rule.setStyleSheet("QPushButton { background:#B45309; color:#FFFFFF; border:none; border-radius:8px; padding:0 14px; font-weight:800; }")
        btn_add_rule.clicked.connect(self._add_rule)

        ac_lay.addWidget(QLabel("<b>" + ("المنتج:" if rtl else "Produit:") + "</b>"))
        ac_lay.addWidget(self.cbo_prod, 1)
        ac_lay.addWidget(QLabel("<b>" + ("أدنى سعر:" if rtl else "Prix min:") + "</b>"))
        ac_lay.addWidget(self.spn_min_price)
        ac_lay.addWidget(QLabel("<b>" + ("نقاط:" if rtl else "Pts:") + "</b>"))
        ac_lay.addWidget(self.spn_bonus_pts)
        ac_lay.addWidget(QLabel("<b>" + ("مكافأة DA:" if rtl else "Prime DA:") + "</b>"))
        ac_lay.addWidget(self.spn_bonus_da)
        ac_lay.addWidget(self.txt_note)
        ac_lay.addWidget(btn_add_rule)
        r_lay.addWidget(add_card)

        # Rules table
        self.tbl_rules = QTableWidget(0, 7)
        self.tbl_rules.setAlternatingRowColors(True)
        self.tbl_rules.verticalHeader().setVisible(False)
        self.tbl_rules.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_rules.setHorizontalHeaderLabels(
            ["#", "المنتج", "أدنى سعر TTC", "المكافأة (نقاط)", "المكافأة (DA)", "الحالة", "حذف"]
            if rtl
            else ["#", "Produit", "Prix min TTC", "Bonus (pts)", "Prime (DA)", "Statut", "Suppr."]
        )
        rh = self.tbl_rules.horizontalHeader()
        rh.setSectionResizeMode(1, QHeaderView.Stretch)
        for ci in (0, 2, 3, 4, 5, 6):
            rh.setSectionResizeMode(ci, QHeaderView.ResizeToContents)
        r_lay.addWidget(self.tbl_rules, 1)
        self.tabs.addTab(tab_rules, "🎯 مكافآت المنتجات وإعدادات النقاط" if rtl else "🎯 Primes Produits & Réglages")

        root.addWidget(self.tabs, 1)
        self._apply_period_styles()

    def _apply_period_styles(self) -> None:
        act = "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:8px; padding:0 14px; font-weight:800; }"
        idle = "QPushButton { background:#F1F5F9; color:#334155; border:1px solid #CBD5E1; border-radius:8px; padding:0 14px; font-weight:700; }"
        for k, b in self._period_btns.items():
            b.setChecked(k == self._period)
            b.setStyleSheet(act if k == self._period else idle)

    def _set_period(self, period: str) -> None:
        self._period = period
        self._apply_period_styles()
        self.refresh_data()

    def refresh_data(self) -> None:
        if not self.mgr:
            return
        data = self.mgr.compute_leaderboard(self._period)
        st = data["settings"]
        self.spn_s_rate.setValue(st["seller_da_per_point"])
        self.spn_c_rate.setValue(st["cashier_da_per_point"])
        self.lbl_rate_info.setText(
            f"البائع: 1 pt / {st['seller_da_per_point']:,.0f} DA  •  الكاشير: 1 pt / {st['cashier_da_per_point']:,.0f} DA"
            if is_rtl()
            else f"Vendeur : 1 pt / {st['seller_da_per_point']:,.0f} DA  •  Caissier : 1 pt / {st['cashier_da_per_point']:,.0f} DA"
        )

        rows = data["rows"]
        self.tbl_lb.setRowCount(0)
        bold = QFont("Segoe UI", 10, QFont.Bold)
        medals = {0: "🥇 1", 1: "🥈 2", 2: "🥉 3"}
        for idx, r in enumerate(rows):
            self.tbl_lb.insertRow(idx)
            self.tbl_lb.setRowHeight(idx, 38)
            vals = [
                medals.get(idx, str(idx + 1)),
                r["name"],
                r["role"],
                str(r["orders_count"]),
                format_money_ltr(r["net_sales_da"]),
                f"{r['sales_pts']:.1f}",
                f"+{r['bonus_pts']:.1f} ({format_money_ltr(r['bonus_da'])})" if r["bonus_pts"] or r["bonus_da"] else "—",
                format_money_ltr(r["net_collected_da"]),
                f"{r['cashier_pts']:.1f}",
                f"{r['total_pts']:.1f}",
            ]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setTextAlignment(Qt.AlignCenter if c != 1 else (Qt.AlignVCenter | Qt.AlignLeft))
                if c in (0, 1, 9):
                    it.setFont(bold)
                if c == 9:
                    it.setForeground(QColor("#0F766E" if r["total_pts"] > 0 else "#94A3B8"))
                self.tbl_lb.setItem(idx, c, it)

        # Populate product dropdown once
        if self.cbo_prod.count() == 0:
            for p in self.mgr.list_products_for_rules():
                self.cbo_prod.addItem(str(p["Product_Name"]), int(p["Product_ID"]))

        # Populate bonus rules table
        rules = self.mgr.list_bonus_rules()
        self.tbl_rules.setRowCount(0)
        for idx, rl in enumerate(rules):
            self.tbl_rules.insertRow(idx)
            self.tbl_rules.setRowHeight(idx, 36)
            rid = int(rl["Rule_ID"])
            active = bool(int(rl.get("Is_Active") or 0))
            for c, txt in enumerate([
                str(rid),
                str(rl.get("Product_Name") or ""),
                format_money_ltr(float(rl.get("Min_Price_TTC") or 0)),
                f"{float(rl.get('Bonus_Points') or 0):.1f}",
                format_money_ltr(float(rl.get("Bonus_DA") or 0)),
            ]):
                it = QTableWidgetItem(txt)
                it.setTextAlignment(Qt.AlignCenter if c != 1 else (Qt.AlignVCenter | Qt.AlignLeft))
                self.tbl_rules.setItem(idx, c, it)

            btn_tog = QPushButton(("نشط" if is_rtl() else "Actif") if active else ("متوقف" if is_rtl() else "Off"))
            btn_tog.setMinimumHeight(28)
            btn_tog.setStyleSheet(
                "QPushButton { background:#DCFCE7; color:#065F46; border:1px solid #6EE7B7; font-size:12.5px; font-weight:800; border-radius:7px; padding:4px 14px; }"
                if active
                else "QPushButton { background:#F1F5F9; color:#475569; border:1px solid #CBD5E1; font-size:12.5px; font-weight:800; border-radius:7px; padding:4px 14px; }"
            )
            btn_tog.clicked.connect(lambda _c=False, r_id=rid, cur_a=active: self._toggle_rule(r_id, not cur_a))
            self.tbl_rules.setCellWidget(idx, 5, btn_tog)

            btn_del = QPushButton("🗑")
            btn_del.setStyleSheet("background:#FEE2E2; color:#991B1B; font-weight:800; border-radius:6px; padding:3px 8px;")
            btn_del.clicked.connect(lambda _c=False, r_id=rid: self._delete_rule(r_id))
            self.tbl_rules.setCellWidget(idx, 6, btn_del)

    def _save_settings(self) -> None:
        if not self.mgr:
            return
        self.mgr.update_settings(self.spn_s_rate.value(), self.spn_c_rate.value())
        QMessageBox.information(self, "تم الحفظ" if is_rtl() else "Enregistré", "تم تحديث نسب النقاط بنجاح." if is_rtl() else "Barème des points mis à jour.")
        self.refresh_data()

    def _add_rule(self) -> None:
        if not self.mgr or self.cbo_prod.currentIndex() < 0:
            return
        pid = int(self.cbo_prod.currentData() or 0)
        if pid <= 0:
            return
        self.mgr.add_bonus_rule(
            product_id=pid,
            min_price_ttc=self.spn_min_price.value(),
            bonus_points=self.spn_bonus_pts.value(),
            bonus_da=self.spn_bonus_da.value(),
            notes=self.txt_note.text().strip(),
        )
        self.txt_note.clear()
        self.refresh_data()

    def _toggle_rule(self, rule_id: int, new_state: bool) -> None:
        if self.mgr:
            self.mgr.toggle_bonus_rule(rule_id, new_state)
            self.refresh_data()

    def _delete_rule(self, rule_id: int) -> None:
        if self.mgr:
            self.mgr.delete_bonus_rule(rule_id)
            self.refresh_data()
