# -*- coding: utf-8 -*-
"""
ui/widgets/drh/drh_tab.py
=========================
Isolated DRH & Pointeuse standalone sidebar page (ID 25):
  - Supports BOTH Hourly and Monthly employees.
  - ON/OFF module toggle in the header.
  - 3 clean tabs:
      1. العمال / Employés (add/manage employees, CNAS, Pointeuse ID, linked sales user)
      2. الحضور والبصمة / Pointeuse (manual entry + USB/CSV import)
      3. الرواتب والكاس والأوراق / Paie, Caisse & Paperasse (auto calc + Cash_Out + PDFs)
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from database.drh_manager import DRHManager
from i18n import is_rtl
from ui.formatting import format_money_ltr
from .drh_pdf_export import (
    export_attestation_travail_pdf,
    export_fiche_de_paie_pdf,
    export_recu_paiement_pdf,
)


class DRHTab(QWidget):
    """Isolated DRH, Pointeuse (CSV/USB), Hourly/Monthly Payroll & Caisse payout page."""

    def __init__(self, data_manager: Any = None, current_user: Optional[Dict[str, Any]] = None, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or {}
        self.db = getattr(data_manager, "db", None)
        self.mgr = DRHManager(self.db) if self.db else None
        self._payroll_cache: List[Dict[str, Any]] = []
        self._zk_timer = QTimer(self)
        self._zk_timer.timeout.connect(lambda: self._sync_zkteco(silent=True))
        # Auto-refresh visible RH data every 30s (skips if user is actively typing in an input)
        self._auto_refresh_timer = QTimer(self)
        self._auto_refresh_timer.timeout.connect(self._auto_refresh_if_visible)
        self._auto_refresh_timer.start(30_000)
        self._init_ui()
        self.refresh_data()

    def _init_ui(self) -> None:
        rtl = is_rtl()
        self.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Header with ON/OFF toggle
        hdr = QFrame()
        hdr.setStyleSheet("QFrame { background:#0F172A; border-radius:12px; } QLabel { border:none; background:transparent; }")
        h_lay = QHBoxLayout(hdr)
        h_lay.setContentsMargins(18, 14, 18, 14)
        t_box = QVBoxLayout()
        t_lbl = QLabel("👥 الموارد البشرية" if rtl else "👥 RH")
        t_lbl.setStyleSheet("color:#FFFFFF; font-size:18px; font-weight:900;")
        s_lbl = QLabel(
            "الموظفون • الحضور • الرواتب • العمولات"
            if rtl
            else "Employés • Présence • Paie • Commissions"
        )
        s_lbl.setStyleSheet("color:#CBD5E1; font-size:12px;")
        t_box.addWidget(t_lbl)
        t_box.addWidget(s_lbl)
        h_lay.addLayout(t_box, 1)

        btn_ref = QPushButton("🔄 تحديث" if rtl else "🔄 Actualiser")
        btn_ref.setFixedHeight(34)
        btn_ref.setCursor(Qt.PointingHandCursor)
        btn_ref.setStyleSheet("QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:8px; padding:0 14px; font-weight:800; }")
        btn_ref.clicked.connect(self.refresh_data)
        h_lay.addWidget(btn_ref)
        root.addWidget(hdr)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(
            "QTabBar::tab { padding:8px 18px; font-weight:800; font-size:12.5px; }"
            "QTabBar::tab:selected { color:#0F766E; border-bottom:2.5px solid #0F766E; }"
        )

        # --- Tab 1: Employees ---
        tab_emp = QWidget()
        e_lay = QVBoxLayout(tab_emp)
        e_lay.setSpacing(10)

        add_e = QFrame()
        add_e.setStyleSheet("QFrame { background:#F8FAFC; border:1px solid #CBD5E1; border-radius:10px; } QLabel { border:none; background:transparent; }")
        ae_v = QVBoxLayout(add_e)
        ae_v.setContentsMargins(12, 10, 12, 10)
        ae_v.setSpacing(8)
        ae_r1 = QHBoxLayout()
        ae_r1.setSpacing(8)
        ae_r2 = QHBoxLayout()
        ae_r2.setSpacing(8)
        self.txt_emp_name = QLineEdit()
        self.txt_emp_name.setPlaceholderText("اسم العامل" if rtl else "Nom complet")
        self.txt_emp_name.setFixedHeight(32)
        self.txt_emp_job = QLineEdit()
        self.txt_emp_job.setPlaceholderText("المنصب" if rtl else "Poste")
        self.txt_emp_job.setFixedHeight(32)
        self.txt_emp_phone = QLineEdit()
        self.txt_emp_phone.setPlaceholderText("الهاتف" if rtl else "Téléphone")
        self.txt_emp_phone.setFixedHeight(32)
        self.cbo_pay_type = QComboBox()
        self.cbo_pay_type.addItem("شهري (Mensuel)" if rtl else "Mensuel", "MONTHLY")
        self.cbo_pay_type.addItem("بالساعة (Horaire)" if rtl else "Horaire", "HOURLY")
        self.cbo_pay_type.setFixedHeight(32)
        self.spn_rate = QDoubleSpinBox()
        self.spn_rate.setRange(0, 10000000)
        self.spn_rate.setSuffix(" DA")
        self.spn_rate.setFixedHeight(32)
        self.spn_rate.setToolTip("الأجر الشهري أو سعر الساعة" if rtl else "Salaire mensuel ou taux horaire")
        self.txt_pt_id = QLineEdit()
        self.txt_pt_id.setPlaceholderText("ID البصمة" if rtl else "ID Pointeuse")
        self.txt_pt_id.setFixedHeight(32)
        self.txt_cnas = QLineEdit()
        self.txt_cnas.setPlaceholderText("رقم CNAS" if rtl else "N° CNAS")
        self.txt_cnas.setFixedHeight(32)
        btn_add_emp = QPushButton("➕ إضافة عامل" if rtl else "➕ Ajouter employé")
        btn_add_emp.setFixedHeight(32)
        btn_add_emp.setStyleSheet("QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; padding:0 16px; font-weight:800; }")
        btn_add_emp.clicked.connect(self._add_employee)

        ae_r1.addWidget(self.txt_emp_name, 2)
        ae_r1.addWidget(self.txt_emp_job, 1)
        ae_r1.addWidget(self.txt_emp_phone, 1)
        ae_r2.addWidget(self.cbo_pay_type, 1)
        ae_r2.addWidget(self.spn_rate, 1)
        ae_r2.addWidget(self.txt_pt_id, 1)
        ae_r2.addWidget(self.txt_cnas, 1)
        ae_r2.addWidget(btn_add_emp)
        ae_v.addLayout(ae_r1)
        ae_v.addLayout(ae_r2)
        e_lay.addWidget(add_e)

        self.tbl_emp = QTableWidget(0, 7)
        self.tbl_emp.setAlternatingRowColors(True)
        self.tbl_emp.verticalHeader().setVisible(False)
        self.tbl_emp.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_emp.setHorizontalHeaderLabels(
            ["#", "الاسم", "المنصب", "النظام", "الأجر / الساعة", "ID البصمة", "الحالة"]
            if rtl
            else ["#", "Nom", "Poste", "Type", "Salaire / Taux", "ID Pointeuse", "Statut"]
        )
        eh = self.tbl_emp.horizontalHeader()
        eh.setSectionResizeMode(1, QHeaderView.Stretch)
        for ci in (0, 2, 3, 4, 5, 6):
            eh.setSectionResizeMode(ci, QHeaderView.ResizeToContents)
        e_lay.addWidget(self.tbl_emp, 1)
        self.tabs.addTab(tab_emp, "الموظفون" if rtl else "Employés")

        # --- Tab 2: Attendance & Pointeuse ---
        tab_att = QWidget()
        a_lay = QVBoxLayout(tab_att)
        a_lay.setSpacing(10)

        # ZKTeco LAN Auto-Sync Settings Card
        zk_card = QFrame()
        zk_card.setStyleSheet("QFrame { background:#ECFDF5; border:1px solid #6EE7B7; border-radius:10px; } QLabel { border:none; background:transparent; }")
        zk_lay = QHBoxLayout(zk_card)
        zk_lay.setContentsMargins(12, 8, 12, 8)
        zk_lay.setSpacing(8)
        self.txt_zk_ip = QLineEdit()
        self.txt_zk_ip.setPlaceholderText("192.168.1.201")
        self.txt_zk_ip.setFixedWidth(130)
        self.spn_zk_port = QSpinBox()
        self.spn_zk_port.setRange(1, 65535)
        self.spn_zk_port.setValue(4370)
        self.spn_zk_port.setFixedWidth(72)
        self.spn_zk_min = QSpinBox()
        self.spn_zk_min.setRange(1, 180)
        self.spn_zk_min.setValue(15)
        self.spn_zk_min.setSuffix(" د" if rtl else " min")
        self.spn_zk_min.setFixedWidth(78)
        self.chk_zk_auto = QCheckBox("مزامنة تلقائية" if rtl else "Auto-Sync")
        self.chk_zk_auto.setStyleSheet("font-weight:800; color:#065F46;")
        btn_zk_save = QPushButton("💾 حفظ" if rtl else "💾 Enreg.")
        btn_zk_save.setFixedHeight(30)
        btn_zk_save.setStyleSheet("QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:6px; padding:0 10px; font-weight:800; }")
        btn_zk_save.clicked.connect(self._save_zk_settings)
        btn_zk_sync = QPushButton("🔄 سحب الآن (ZKTeco)" if rtl else "🔄 Sync ZKTeco")
        btn_zk_sync.setFixedHeight(30)
        btn_zk_sync.setStyleSheet("QPushButton { background:#059669; color:#FFFFFF; border:none; border-radius:6px; padding:0 10px; font-weight:800; }")
        btn_zk_sync.clicked.connect(lambda: self._sync_zkteco(silent=False))
        self.lbl_zk_last = QLabel("")
        self.lbl_zk_last.setStyleSheet("color:#065F46; font-size:11px; font-weight:700;")

        for w in (
            QLabel("<b>" + ("البصمة LAN:" if rtl else "Pointeuse LAN:") + "</b>"),
            QLabel("IP:"), self.txt_zk_ip,
            QLabel("Port:"), self.spn_zk_port,
            self.chk_zk_auto, self.spn_zk_min,
            btn_zk_save, btn_zk_sync, self.lbl_zk_last,
        ):
            zk_lay.addWidget(w)
        zk_lay.addStretch()
        a_lay.addWidget(zk_card)

        top_att = QFrame()
        top_att.setStyleSheet("QFrame { background:#F8FAFC; border:1px solid #CBD5E1; border-radius:10px; } QLabel { border:none; background:transparent; }")
        ta_lay = QHBoxLayout(top_att)
        ta_lay.setContentsMargins(12, 10, 12, 10)
        ta_lay.setSpacing(8)
        self.cbo_att_emp = QComboBox()
        self.cbo_att_emp.setMinimumWidth(180)
        self.txt_att_date = QLineEdit(date.today().isoformat())
        self.txt_att_date.setFixedWidth(105)
        self.txt_att_in = QLineEdit("08:00")
        self.txt_att_in.setFixedWidth(72)
        self.txt_att_out = QLineEdit("17:00")
        self.txt_att_out.setFixedWidth(72)
        btn_save_att = QPushButton("✓ تسجيل الحضور" if rtl else "✓ Enregistrer")
        btn_save_att.setFixedHeight(32)
        btn_save_att.setStyleSheet("QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; padding:0 12px; font-weight:800; }")
        btn_save_att.clicked.connect(self._record_attendance)
        btn_import_csv = QPushButton("📥 استيراد ملف البصمة (CSV/USB)" if rtl else "📥 Importer CSV Pointeuse")
        btn_import_csv.setFixedHeight(32)
        btn_import_csv.setStyleSheet("QPushButton { background:#B45309; color:#FFFFFF; border:none; border-radius:7px; padding:0 12px; font-weight:800; }")
        btn_import_csv.clicked.connect(self._import_csv)

        for w in (self.cbo_att_emp, QLabel("📅"), self.txt_att_date, QLabel("دخول:" if rtl else "Entrée:"), self.txt_att_in, QLabel("خروج:" if rtl else "Sortie:"), self.txt_att_out, btn_save_att, btn_import_csv):
            ta_lay.addWidget(w)
        ta_lay.addStretch()
        a_lay.addWidget(top_att)

        self.tbl_att = QTableWidget(0, 7)
        self.tbl_att.setAlternatingRowColors(True)
        self.tbl_att.verticalHeader().setVisible(False)
        self.tbl_att.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_att.setHorizontalHeaderLabels(
            ["التاريخ", "العامل", "الدخول", "الخروج", "الساعات", "الإضافي", "المصدر"]
            if rtl
            else ["Date", "Employé", "Entrée", "Sortie", "Heures", "Sup.", "Source"]
        )
        ah = self.tbl_att.horizontalHeader()
        ah.setSectionResizeMode(1, QHeaderView.Stretch)
        for ci in (0, 2, 3, 4, 5, 6):
            ah.setSectionResizeMode(ci, QHeaderView.ResizeToContents)
        a_lay.addWidget(self.tbl_att, 1)
        self.tabs.addTab(tab_att, "الحضور" if rtl else "Présence")

        # --- Tab 3: Payroll, Caisse Payout & Paperasse ---
        tab_pay = QWidget()
        p_lay = QVBoxLayout(tab_pay)
        p_lay.setSpacing(10)

        p_top = QHBoxLayout()
        p_top.addWidget(QLabel("<b>" + ("الفترة (YYYY-MM):" if rtl else "Période (YYYY-MM) :") + "</b>"))
        self.txt_period = QLineEdit(date.today().strftime("%Y-%m"))
        self.txt_period.setFixedWidth(95)
        self.txt_period.returnPressed.connect(self.refresh_data)
        p_top.addWidget(self.txt_period)
        btn_calc = QPushButton("🔄 حساب الرواتب" if rtl else "🔄 Calculer Paie")
        btn_calc.setFixedHeight(32)
        btn_calc.setStyleSheet("QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; padding:0 12px; font-weight:800; }")
        btn_calc.clicked.connect(self.refresh_data)
        p_top.addWidget(btn_calc)
        p_top.addStretch()
        p_lay.addLayout(p_top)

        self.tbl_pay = QTableWidget(0, 10)
        self.tbl_pay.setAlternatingRowColors(True)
        self.tbl_pay.verticalHeader().setVisible(False)
        self.tbl_pay.verticalHeader().setDefaultSectionSize(46)
        self.tbl_pay.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_pay.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_pay.setStyleSheet(
            "QTableWidget { background:#FFFFFF; alternate-background-color:#F8FAFC; border:1px solid #CBD5E1; "
            "border-radius:8px; font-size:13px; color:#0F172A; gridline-color:#E2E8F0; }"
            "QTableWidget::item { padding:4px 8px; }"
            "QHeaderView::section { background:#0F172A; color:#FFFFFF; font-size:12.5px; font-weight:800; "
            "padding:8px 6px; border:none; }"
        )
        self.tbl_pay.setHorizontalHeaderLabels(
            ["العامل", "النظام", "الساعات", "الأساسي", "الإضافي", "مكافآت", "السلف", "الصافي للدفع", "صرف من الكاس", "أوراق PDF"]
            if rtl
            else ["Employé", "Type", "Heures", "Base", "Sup.", "Primes", "Avances", "Net à payer", "Payer Caisse", "Paperasse"]
        )
        ph = self.tbl_pay.horizontalHeader()
        ph.setSectionResizeMode(0, QHeaderView.Stretch)
        for ci in range(1, 8):
            ph.setSectionResizeMode(ci, QHeaderView.ResizeToContents)
        ph.setSectionResizeMode(8, QHeaderView.Fixed)
        ph.setSectionResizeMode(9, QHeaderView.Fixed)
        self.tbl_pay.setColumnWidth(8, 150)
        self.tbl_pay.setColumnWidth(9, 150)
        p_lay.addWidget(self.tbl_pay, 1)
        self.tabs.addTab(tab_pay, "الرواتب" if rtl else "Paie")

        # --- Tab 4: Unified Points & Product Primes ---
        from ui.widgets.employee_points import EmployeePointsTab
        self.points_tab = EmployeePointsTab(
            data_manager=self.data_manager,
            current_user=self.current_user,
            parent=self,
            embedded=True,
        )
        self.tabs.addTab(self.points_tab, "العمولات" if rtl else "Commissions")
        # Auto-refresh immediately whenever user switches tabs (inside RH or inside Commissions)
        self.tabs.currentChanged.connect(lambda _i: self.refresh_data())
        if hasattr(self.points_tab, "tabs"):
            self.points_tab.tabs.currentChanged.connect(lambda _i: self.refresh_data())

        root.addWidget(self.tabs, 1)

    def _auto_refresh_if_visible(self) -> None:
        if not self.isVisible():
            return
        fw = self.focusWidget()
        if isinstance(fw, (QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox)):
            return
        self.refresh_data()

    def refresh_data(self) -> None:
        if not self.mgr:
            return
        rtl = is_rtl()
        st = self.mgr.get_settings()
        if hasattr(self, "txt_zk_ip"):
            if not self.txt_zk_ip.hasFocus():
                self.txt_zk_ip.setText(st.get("pointeuse_ip") or "")
            self.spn_zk_port.setValue(int(st.get("pointeuse_port") or 4370))
            self.spn_zk_min.setValue(int(st.get("pointeuse_sync_minutes") or 15))
            self.chk_zk_auto.setChecked(bool(st.get("pointeuse_auto_sync")))
            last_s = str(st.get("pointeuse_last_sync_at") or "")
            self.lbl_zk_last.setText((f"آخر سحب: {last_s}" if rtl else f"Dernière sync : {last_s}") if last_s else "")
            if bool(st.get("pointeuse_auto_sync")) and st.get("pointeuse_ip"):
                interval_ms = max(60_000, int(st.get("pointeuse_sync_minutes") or 15) * 60_000)
                if not self._zk_timer.isActive() or self._zk_timer.interval() != interval_ms:
                    self._zk_timer.start(interval_ms)
            else:
                self._zk_timer.stop()

        # Employees
        emps = self.mgr.list_employees(only_active=False)
        self.tbl_emp.setRowCount(0)
        cur_eid = self.cbo_att_emp.currentData()
        self.cbo_att_emp.clear()
        for idx, e in enumerate(emps):
            self.tbl_emp.insertRow(idx)
            self.tbl_emp.setRowHeight(idx, 36)
            eid = int(e["Emp_ID"])
            active = bool(int(e.get("Is_Active") or 0))
            if active:
                self.cbo_att_emp.addItem(str(e["Full_Name"]), eid)
            pt = str(e.get("Pay_Type") or "MONTHLY")
            rate_val = float(e.get("Hourly_Rate_DA") or 0) if pt == "HOURLY" else float(e.get("Monthly_Salary_DA") or 0)
            rate_txt = f"{format_money_ltr(rate_val)}/h" if pt == "HOURLY" else format_money_ltr(rate_val)
            for c, val in enumerate([str(eid), str(e["Full_Name"]), str(e.get("Job_Title") or "—"), "بالساعة" if pt == "HOURLY" else "شهري", rate_txt, str(e.get("Pointeuse_User_ID") or "—")]):
                it = QTableWidgetItem(val)
                it.setTextAlignment(Qt.AlignCenter if c != 1 else (Qt.AlignVCenter | Qt.AlignLeft))
                self.tbl_emp.setItem(idx, c, it)
            btn_tog = QPushButton(("نشط" if rtl else "Actif") if active else ("متوقف" if rtl else "Inactif"))
            btn_tog.setMinimumHeight(28)
            btn_tog.setStyleSheet(
                "QPushButton { background:#DCFCE7; color:#065F46; border:1px solid #6EE7B7; font-size:12.5px; font-weight:800; border-radius:7px; padding:4px 14px; }"
                if active
                else "QPushButton { background:#F1F5F9; color:#475569; border:1px solid #CBD5E1; font-size:12.5px; font-weight:800; border-radius:7px; padding:4px 14px; }"
            )
            btn_tog.clicked.connect(lambda _c=False, emp_i=eid, st_a=active: (self.mgr.toggle_employee(emp_i, not st_a), self.refresh_data()))
            self.tbl_emp.setCellWidget(idx, 6, btn_tog)
        if cur_eid is not None:
            ix = self.cbo_att_emp.findData(cur_eid)
            if ix >= 0:
                self.cbo_att_emp.setCurrentIndex(ix)

        # Attendance
        ym = self.txt_period.text().strip()[:7] or date.today().strftime("%Y-%m")
        att_rows = self.mgr.list_attendance(ym)
        self.tbl_att.setRowCount(0)
        for idx, a in enumerate(att_rows):
            self.tbl_att.insertRow(idx)
            self.tbl_att.setRowHeight(idx, 34)
            for c, val in enumerate([
                str(a.get("Work_Date") or ""),
                str(a.get("Full_Name") or ""),
                str(a.get("Check_In") or "")[:5],
                str(a.get("Check_Out") or "")[:5],
                f"{float(a.get('Worked_Hours') or 0):.2f} h",
                f"{float(a.get('Overtime_Hours') or 0):.2f} h",
                str(a.get("Source") or ""),
            ]):
                it = QTableWidgetItem(val)
                it.setTextAlignment(Qt.AlignCenter if c != 1 else (Qt.AlignVCenter | Qt.AlignLeft))
                self.tbl_att.setItem(idx, c, it)

        if hasattr(self, "points_tab") and self.points_tab is not None:
            try:
                self.points_tab.refresh_data()
            except Exception:
                pass
        # Payroll
        self._payroll_cache = self.mgr.compute_monthly_payroll(ym)
        self.tbl_pay.setRowCount(0)
        bold = QFont("Segoe UI", 9.5, QFont.Bold)
        for idx, pr in enumerate(self._payroll_cache):
            self.tbl_pay.insertRow(idx)
            self.tbl_pay.setRowHeight(idx, 40)
            for c, val in enumerate([
                pr["full_name"],
                "ساعي" if pr["pay_type"] == "HOURLY" else "شهري",
                f"{pr['total_hours']:.1f}h",
                format_money_ltr(pr["base_pay_da"]),
                format_money_ltr(pr["overtime_pay_da"]),
                format_money_ltr(pr["points_bonus_da"]),
                format_money_ltr(pr["advances_da"]),
                format_money_ltr(pr["net_to_pay_da"]),
            ]):
                it = QTableWidgetItem(val)
                it.setTextAlignment(Qt.AlignCenter if c != 0 else (Qt.AlignVCenter | Qt.AlignLeft))
                if c in (0, 7):
                    it.setFont(bold)
                if c == 7:
                    it.setForeground(QColor("#065F46" if pr["net_to_pay_da"] > 0 else "#94A3B8"))
                self.tbl_pay.setItem(idx, c, it)

            self.tbl_pay.setRowHeight(idx, 46)
            pay_wrap = QWidget()
            pw_lay = QHBoxLayout(pay_wrap)
            pw_lay.setContentsMargins(4, 5, 4, 5)
            pw_lay.setSpacing(6)
            btn_adv = QPushButton("سلفة" if rtl else "Avance")
            btn_adv.setMinimumHeight(30)
            btn_adv.setCursor(Qt.PointingHandCursor)
            btn_adv.setStyleSheet("QPushButton { background:#FEF3C7; color:#92400E; font-size:12px; font-weight:800; border:1px solid #F59E0B; border-radius:6px; padding:3px 10px; } QPushButton:hover { background:#FDE68A; }")
            btn_adv.clicked.connect(lambda _c=False, r=pr: self._pay_worker(r, "ADVANCE"))
            btn_sal = QPushButton("صرف" if rtl else "Payer")
            btn_sal.setMinimumHeight(30)
            btn_sal.setCursor(Qt.PointingHandCursor)
            btn_sal.setStyleSheet("QPushButton { background:#059669; color:#FFFFFF; font-size:12px; font-weight:800; border:none; border-radius:6px; padding:3px 12px; } QPushButton:hover { background:#047857; }")
            btn_sal.clicked.connect(lambda _c=False, r=pr: self._pay_worker(r, "SALARY"))
            pw_lay.addWidget(btn_adv)
            pw_lay.addWidget(btn_sal)
            self.tbl_pay.setCellWidget(idx, 8, pay_wrap)

            pdf_wrap = QWidget()
            pdf_lay = QHBoxLayout(pdf_wrap)
            pdf_lay.setContentsMargins(4, 5, 4, 5)
            pdf_lay.setSpacing(6)
            btn_fp = QPushButton("Paie")
            btn_fp.setMinimumHeight(30)
            btn_fp.setCursor(Qt.PointingHandCursor)
            btn_fp.setStyleSheet("QPushButton { background:#E0F2FE; color:#0369A1; font-size:12px; font-weight:800; border:1px solid #7DD3FC; border-radius:6px; padding:3px 10px; } QPushButton:hover { background:#BAE6FD; }")
            btn_fp.clicked.connect(lambda _c=False, r=pr: export_fiche_de_paie_pdf(r, ym))
            btn_att = QPushButton("Attest.")
            btn_att.setMinimumHeight(30)
            btn_att.setCursor(Qt.PointingHandCursor)
            btn_att.setStyleSheet("QPushButton { background:#F1F5F9; color:#1E293B; font-size:12px; font-weight:800; border:1px solid #CBD5E1; border-radius:6px; padding:3px 10px; } QPushButton:hover { background:#E2E8F0; }")
            btn_att.clicked.connect(lambda _c=False, r=pr: export_attestation_travail_pdf(r["full_name"], r["job_title"], r["hire_date"], r["cnas_number"]))
            pdf_lay.addWidget(btn_fp)
            pdf_lay.addWidget(btn_att)
            self.tbl_pay.setCellWidget(idx, 9, pdf_wrap)

    def _add_employee(self) -> None:
        if not self.mgr:
            return
        name = self.txt_emp_name.text().strip()
        if not name:
            QMessageBox.warning(self, "تنبيه", "يرجى إدخال اسم العامل.")
            return
        pt = str(self.cbo_pay_type.currentData() or "MONTHLY")
        val = float(self.spn_rate.value() or 0.0)
        self.mgr.add_employee(
            full_name=name,
            phone=self.txt_emp_phone.text().strip(),
            job_title=self.txt_emp_job.text().strip(),
            pay_type=pt,
            hourly_rate_da=val if pt == "HOURLY" else 0.0,
            monthly_salary_da=val if pt == "MONTHLY" else 0.0,
            pointeuse_user_id=self.txt_pt_id.text().strip(),
            cnas_number=self.txt_cnas.text().strip(),
        )
        for le in (self.txt_emp_name, self.txt_emp_job, self.txt_emp_phone, self.txt_pt_id, self.txt_cnas):
            le.clear()
        self.spn_rate.setValue(0.0)
        self.refresh_data()

    def _record_attendance(self) -> None:
        if not self.mgr or self.cbo_att_emp.currentIndex() < 0:
            return
        eid = int(self.cbo_att_emp.currentData() or 0)
        if eid <= 0:
            return
        worked = self.mgr.record_attendance(
            emp_id=eid,
            work_date=self.txt_att_date.text().strip(),
            check_in=self.txt_att_in.text().strip(),
            check_out=self.txt_att_out.text().strip(),
            source="MANUAL",
        )
        QMessageBox.information(self, "تم التسجيل", f"تم تسجيل {worked:.2f} ساعة عمل.")
        self.refresh_data()

    def _save_zk_settings(self) -> None:
        if not self.mgr:
            return
        self.mgr.update_pointeuse_settings(
            ip=self.txt_zk_ip.text().strip(),
            port=self.spn_zk_port.value(),
            auto_sync=self.chk_zk_auto.isChecked(),
            sync_minutes=self.spn_zk_min.value(),
        )
        QMessageBox.information(self, "تم الحفظ", "تم حفظ إعدادات جهاز البصمة والمزامنة التلقائية.")
        self.refresh_data()

    def _sync_zkteco(self, silent: bool = False) -> None:
        if not self.mgr:
            return
        ip = self.txt_zk_ip.text().strip()
        if silent and not ip:
            return
        try:
            res = self.mgr.sync_from_zkteco(ip=ip, port=self.spn_zk_port.value())
            if not silent:
                QMessageBox.information(
                    self,
                    "مزامنة مكتملة",
                    f"تم سحب {res['raw_punches']} بصمة من {res['host']}:{res['port']}\nوتحديث {res['imported']} يوم عمل بنجاح.",
                )
            self.refresh_data()
        except Exception as exc:
            if not silent:
                QMessageBox.warning(self, "تعذّر الاتصال بجهاز البصمة", str(exc))

    def _import_csv(self) -> None:
        if not self.mgr:
            return
        path, _ = QFileDialog.getOpenFileName(self, "استيراد ملف البصمة CSV", "", "CSV Files (*.csv *.txt)")
        if not path:
            return
        res = self.mgr.import_pointeuse_csv(path)
        QMessageBox.information(self, "استيراد مكتمل", f"تم استيراد: {res['imported']} يوم\nتم تخطي: {res['skipped']}")
        self.refresh_data()

    def _pay_worker(self, pr: Dict[str, Any], kind: str) -> None:
        if not self.mgr:
            return
        ym = self.txt_period.text().strip()[:7] or date.today().strftime("%Y-%m")
        default_amt = float(pr["net_to_pay_da"]) if kind == "SALARY" else 5000.0
        lbl = "سلفة من لاكاس" if kind == "ADVANCE" else "صرف راتب من لاكاس"
        amt, ok = QInputDialog.getDouble(self, lbl, f"{pr['full_name']} — المبلغ (DA):", max(0.0, default_amt), 0.0, 10000000.0, 2)
        if not ok or amt <= 0:
            return
        try:
            uid = int(self.current_user.get("User_ID") or 1)
            res = self.mgr.pay_from_caisse(pr["emp_id"], kind, amt, ym, created_by=uid)
            export_recu_paiement_pdf(
                emp_name=res["emp_name"],
                pay_kind_label=lbl,
                amount_da=res["amount_da"],
                period_ym=ym,
                reference=res["reference"],
                open_after=True,
            )
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "تعذّر الصرف", str(exc))
