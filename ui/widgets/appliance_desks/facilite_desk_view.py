# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/facilite_desk_view.py
================================================
Modern 4th Operational Desk: البيع بالتقسيط (Facilité CCP Commercial / Business Cashless).

Inspired by leading Algerian installment systems (التاج الأخضر style):
- Connected directly to Clients & Products_Master (Stock)
- Et-Taj El-Akhdar overdue guard (warns before opening a new file for a late client)
- Live smart calculator with Apport %, fixed markup (halal/civil-law clear price),
  and 30% monthly debt-ratio safety indicator
- Auto-generated monthly schedule (Échéancier) with real-time overdue detection
- 1-click installment collection (full/partial + CCP reference)
- 1-click Arabic RTL Contract & Échéancier PDF export
- 1-click monthly CCP deduction batch export (CSV) for Business Cashless workflow
- 1-click friendly WhatsApp reminder for overdue/upcoming installments
"""

from __future__ import annotations

import csv
from datetime import date
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from PySide6.QtCore import QDate, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.installment_manager import (
    InstallmentManager,
    calculate_installment_plan,
    validate_ccp_account,
)
from ui.formatting import format_money
from ui.theme_tokens import (
    BRAND_TEAL,
    BRAND_TEAL_ALT,
    BRAND_TEAL_TINT,
    CLEAN_TABLE_QSS,
    COMBO_QSS,
    FILTER_CHIP_QSS,
    INPUT_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
    TEXT_MUTED,
    TEXT_PRIMARY,
    fit_dialog_to_screen,
)
from ui.widgets.appliance_desks.facilite_pdf_export import (
    export_ccp_autorisation_pdf,
    export_ccp_cancellation_pdf,
    export_facilite_contract_pdf,
    export_mise_en_demeure_pdf,
)


class NewFaciliteDossierDialog(QDialog):
    """Wizard-like dialog to open a new CCP Commercial installment dossier."""

    def __init__(
        self,
        data_manager: Any,
        manager: InstallmentManager,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.data_manager = data_manager
        self.manager = manager
        self.created_result: Optional[Dict[str, Any]] = None
        self._clients: List[Dict[str, Any]] = []
        self._products: List[Dict[str, Any]] = []

        self.setObjectName("NewFaciliteDossierDialog")
        self.setWindowTitle("➕ ملف بيع بالتقسيط جديد — CCP Commercial Business Cashless")
        self.setLayoutDirection(Qt.RightToLeft)
        self.resize(980, 740)
        self.setMinimumSize(820, 580)
        self.setStyleSheet(
            "QDialog#NewFaciliteDossierDialog { background:#F3F6FA; color:#0F172A; }"
            "QLabel { background:transparent; border:none; font-size:12.5px; color:#1E293B; }"
            "QGroupBox { background:#FFFFFF; border:1px solid #D8E1EC; border-radius:10px; "
            "margin-top:16px; padding-top:14px; font-weight:800; color:#0F766E; }"
            "QGroupBox::title { subcontrol-origin:margin; subcontrol-position:top right; "
            "margin-right:16px; padding:0 10px; }"
        )
        self._load_master_data()
        self._init_ui()
        self._recalc()
        fit_dialog_to_screen(self, center=True)

    def _load_master_data(self) -> None:
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                self._clients = self.data_manager.clients.get_all_clients() or []
            except Exception:
                self._clients = []
        if self.data_manager and hasattr(self.data_manager, "products"):
            try:
                self._products = self.data_manager.products.get_all_products() or []
            except Exception:
                self._products = []

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # Legal notice strip
        note = QFrame()
        note.setStyleSheet(
            "QFrame { background:#FFFBEB; border:1.5px solid #FCD34D; border-radius:8px; }"
            "QLabel { color:#92400E; font-weight:700; font-size:11.5px; }"
        )
        nl = QHBoxLayout(note)
        nl.setContentsMargins(10, 6, 10, 6)
        nl.addWidget(QLabel("⚖️ حماية قانونية: سعر إجمالي ثابت وواضح + حساب CCP تجاري + عقد موقع وCNI/كفيل — بدون «شيك ضمان على بياض»."))
        root.addWidget(note)

        # Overdue client alert banner
        self.overdue_banner = QLabel("")
        self.overdue_banner.setVisible(False)
        self.overdue_banner.setStyleSheet(
            "background:#FEF2F2; color:#991B1B; border:1.5px solid #FCA5A5; "
            "border-radius:8px; padding:7px 12px; font-size:12px; font-weight:800;"
        )
        root.addWidget(self.overdue_banner)

        cols = QHBoxLayout()
        cols.setSpacing(12)

        # Right column: Client + CCP + Guarantor
        left_col = QVBoxLayout()
        grp_cli = QGroupBox("1. بيانات الزبون وحساب CCP")
        f_cli = QFormLayout(grp_cli)
        f_cli.setSpacing(8)

        self.cmb_client = QComboBox()
        self.cmb_client.setStyleSheet(COMBO_QSS)
        self.cmb_client.addItem("— اختر من قائمة الزبائن أو اكتب بالأسفل —", None)
        for c in self._clients:
            nm = str(c.get("Client_Name") or "").strip()
            ph = str(c.get("Phone") or "").strip()
            self.cmb_client.addItem(f"{nm} ({ph})" if ph else nm, c)
        self.cmb_client.currentIndexChanged.connect(self._on_client_picked)
        f_cli.addRow("الزبون:", self.cmb_client)

        self.txt_cli_name = QLineEdit(); self.txt_cli_name.setStyleSheet(INPUT_QSS)
        self.txt_cli_phone = QLineEdit(); self.txt_cli_phone.setStyleSheet(INPUT_QSS)
        self.txt_cli_cni = QLineEdit(); self.txt_cli_cni.setStyleSheet(INPUT_QSS); self.txt_cli_cni.setPlaceholderText("رقم بطاقة التعريف الوطنية")
        self.txt_cli_addr = QLineEdit(); self.txt_cli_addr.setStyleSheet(INPUT_QSS)
        f_cli.addRow("الاسم الكامل:", self.txt_cli_name)
        f_cli.addRow("الهاتف:", self.txt_cli_phone)
        f_cli.addRow("رقم CNI:", self.txt_cli_cni)
        f_cli.addRow("العنوان:", self.txt_cli_addr)

        ccp_row = QHBoxLayout()
        self.txt_ccp = QLineEdit(); self.txt_ccp.setStyleSheet(INPUT_QSS); self.txt_ccp.setPlaceholderText("رقم حساب CCP")
        self.txt_ccp_key = QLineEdit(); self.txt_ccp_key.setStyleSheet(INPUT_QSS); self.txt_ccp_key.setFixedWidth(72); self.txt_ccp_key.setPlaceholderText("Clé")
        self.btn_auto_key = QPushButton("حساب")
        self.btn_auto_key.setFixedHeight(32)
        self.btn_auto_key.setCursor(Qt.PointingHandCursor)
        self.btn_auto_key.setToolTip("حساب مفتاح الـ CCP وتوليد الـ RIP آلياً")
        self.btn_auto_key.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_auto_key.clicked.connect(self._auto_fill_ccp_key)
        ccp_row.addWidget(self.txt_ccp, 1)
        ccp_row.addWidget(self.txt_ccp_key)
        ccp_row.addWidget(self.btn_auto_key)
        f_cli.addRow("حساب CCP:", ccp_row)

        self.lbl_ccp_status = QLabel("أدخل رقم حساب CCP للتحقق من المفتاح وتوليد RIP تلقائياً")
        self.lbl_ccp_status.setWordWrap(True)
        self.lbl_ccp_status.setStyleSheet(f"font-size:11px; font-weight:700; color:{TEXT_MUTED};")
        f_cli.addRow("", self.lbl_ccp_status)
        self.txt_ccp.textChanged.connect(self._validate_ccp_live)
        self.txt_ccp_key.textChanged.connect(self._validate_ccp_live)

        self.txt_employer = QLineEdit(); self.txt_employer.setStyleSheet(INPUT_QSS); self.txt_employer.setPlaceholderText("مثال: تربية / صحة / متقاعد / خاص")
        self.spn_income = QDoubleSpinBox(); self.spn_income.setRange(0, 5000000); self.spn_income.setSingleStep(5000); self.spn_income.setSuffix(" DA"); self.spn_income.setStyleSheet(INPUT_QSS)
        self.spn_income.valueChanged.connect(self._recalc)
        f_cli.addRow("جهة العمل:", self.txt_employer)
        f_cli.addRow("الدخل الشهري:", self.spn_income)
        left_col.addWidget(grp_cli)

        grp_g = QGroupBox("2. الكفيل / الضامن (موصى به للمبالغ الكبيرة)")
        f_g = QFormLayout(grp_g)
        f_g.setSpacing(7)
        self.txt_g_name = QLineEdit(); self.txt_g_name.setStyleSheet(INPUT_QSS)
        self.txt_g_phone = QLineEdit(); self.txt_g_phone.setStyleSheet(INPUT_QSS)
        self.txt_g_cni = QLineEdit(); self.txt_g_cni.setStyleSheet(INPUT_QSS)
        f_g.addRow("اسم الكفيل:", self.txt_g_name)
        f_g.addRow("هاتف الكفيل:", self.txt_g_phone)
        f_g.addRow("CNI الكفيل:", self.txt_g_cni)
        left_col.addWidget(grp_g)
        cols.addLayout(left_col, 1)

        # Left column: Product + Smart Calculator
        right_col = QVBoxLayout()
        grp_p = QGroupBox("3. السلعة والشروط المالية")
        f_p = QFormLayout(grp_p)
        f_p.setSpacing(8)

        self.cmb_product = QComboBox()
        self.cmb_product.setStyleSheet(COMBO_QSS)
        self.cmb_product.addItem("— اختر من المخزون أو اكتب بالأسفل —", None)
        for p in self._products:
            pn = str(p.get("Product_Name") or "").strip()
            self.cmb_product.addItem(pn, p)
        self.cmb_product.currentIndexChanged.connect(self._on_product_picked)
        f_p.addRow("المنتج:", self.cmb_product)

        self.txt_prod_name = QLineEdit(); self.txt_prod_name.setStyleSheet(INPUT_QSS)
        self.txt_serial = QLineEdit(); self.txt_serial.setStyleSheet(INPUT_QSS); self.txt_serial.setPlaceholderText("اختياري")
        self.spn_qty = QSpinBox(); self.spn_qty.setRange(1, 50); self.spn_qty.setValue(1); self.spn_qty.setStyleSheet(INPUT_QSS)
        self.spn_qty.valueChanged.connect(self._recalc)
        f_p.addRow("التسمية:", self.txt_prod_name)
        f_p.addRow("N° Série:", self.txt_serial)
        f_p.addRow("الكمية:", self.spn_qty)

        self.spn_cash = QDoubleSpinBox(); self.spn_cash.setRange(0, 10000000); self.spn_cash.setSingleStep(1000); self.spn_cash.setValue(60000); self.spn_cash.setSuffix(" DA"); self.spn_cash.setStyleSheet(INPUT_QSS)
        self.spn_markup = QDoubleSpinBox(); self.spn_markup.setRange(0, 100); self.spn_markup.setSingleStep(1); self.spn_markup.setValue(15); self.spn_markup.setSuffix(" %"); self.spn_markup.setStyleSheet(INPUT_QSS)
        self.spn_apport = QDoubleSpinBox(); self.spn_apport.setRange(0, 10000000); self.spn_apport.setSingleStep(1000); self.spn_apport.setValue(15000); self.spn_apport.setSuffix(" DA"); self.spn_apport.setStyleSheet(INPUT_QSS)
        self.cmb_months = QComboBox(); self.cmb_months.setStyleSheet(COMBO_QSS)
        for m in (3, 6, 9, 12, 18):
            self.cmb_months.addItem(f"{m} أشهر" if m <= 10 else f"{m} شهراً", m)
        self.cmb_months.setCurrentIndex(1)  # 6 months default
        self.spn_due_day = QSpinBox(); self.spn_due_day.setRange(1, 28); self.spn_due_day.setValue(25); self.spn_due_day.setStyleSheet(INPUT_QSS)
        self.dt_start = QDateEdit(QDate.currentDate()); self.dt_start.setCalendarPopup(True); self.dt_start.setDisplayFormat("yyyy-MM-dd"); self.dt_start.setLayoutDirection(Qt.LeftToRight); self.dt_start.setStyleSheet(INPUT_QSS)
        self.cmb_mode = QComboBox(); self.cmb_mode.setStyleSheet(COMBO_QSS)
        self.cmb_mode.addItem("🏦 اقتطاع CCP تجاري (Business Cashless)", "CCP_PRELEVEMENT")
        self.cmb_mode.addItem("📲 تحويل CCP / BaridiMob شهري", "CCP_VIREMENT")
        self.cmb_mode.addItem("💵 دفع نقدي شهري في المحل", "CASH_MENSUEL")

        for w in (self.spn_cash, self.spn_markup, self.spn_apport):
            w.valueChanged.connect(self._recalc)
        self.cmb_months.currentIndexChanged.connect(self._recalc)

        f_p.addRow("سعر الكاش:", self.spn_cash)
        f_p.addRow("زيادة التقسيط (ثابتة):", self.spn_markup)
        f_p.addRow("الدفعة الأولى (Apport):", self.spn_apport)
        f_p.addRow("مدة التقسيط:", self.cmb_months)
        f_p.addRow("يوم الاستحقاق:", self.spn_due_day)
        f_p.addRow("تاريخ البداية:", self.dt_start)
        f_p.addRow("طريقة التحصيل:", self.cmb_mode)
        right_col.addWidget(grp_p)

        # Live summary card
        self.sum_box = QFrame()
        self.sum_box.setStyleSheet(
            "QFrame { background:#F0FDFA; border:1.5px solid #5EEAD4; border-radius:10px; }"
            "QLabel { border:none; background:transparent; color:#0F172A; font-weight:800; font-size:13px; }"
        )
        sl = QVBoxLayout(self.sum_box)
        sl.setContentsMargins(14, 10, 14, 10)
        sl.setSpacing(4)
        self.lbl_sum_total = QLabel("")
        self.lbl_sum_monthly = QLabel("")
        self.lbl_sum_risk = QLabel("")
        self.lbl_sum_monthly.setStyleSheet("font-size:16px; font-weight:900; color:#0F766E;")
        sl.addWidget(self.lbl_sum_total)
        sl.addWidget(self.lbl_sum_monthly)
        sl.addWidget(self.lbl_sum_risk)
        right_col.addWidget(self.sum_box)
        cols.addLayout(right_col, 1)

        root.addLayout(cols, 1)

        # Footer buttons
        foot = QHBoxLayout()
        foot.addStretch(1)
        btn_cancel = QPushButton("إلغاء")
        btn_cancel.setFixedHeight(38)
        btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("✅ إنشاء الملف وتوليد جدول الأقساط")
        btn_save.setFixedHeight(38)
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.setStyleSheet(PRIMARY_CTA_QSS)
        btn_save.clicked.connect(self._on_save)
        foot.addWidget(btn_cancel)
        foot.addWidget(btn_save)
        root.addLayout(foot)

    def _on_client_picked(self) -> None:
        c = self.cmb_client.currentData()
        if not isinstance(c, dict):
            self.overdue_banner.setVisible(False)
            return
        self.txt_cli_name.setText(str(c.get("Client_Name") or ""))
        self.txt_cli_phone.setText(str(c.get("Phone") or ""))
        self.txt_cli_addr.setText(str(c.get("Address") or c.get("City") or ""))
        # Et-Taj El-Akhdar overdue guard
        chk = self.manager.check_client_overdue(c.get("Client_ID"), str(c.get("Phone") or ""))
        if chk.get("has_overdue"):
            self.overdue_banner.setText(
                f"⚠ تحذير: هذا الزبون لديه {chk['count']} قسط متأخر بقيمة \u2066{format_money(chk['amount'])} DA\u2069 "
                f"في الملفات ({', '.join(chk['dossiers'])}) — يُنصح بعدم فتح ملف جديد قبل التسوية!"
            )
            self.overdue_banner.setVisible(True)
        else:
            self.overdue_banner.setVisible(False)

    def _on_product_picked(self) -> None:
        p = self.cmb_product.currentData()
        if not isinstance(p, dict):
            return
        self.txt_prod_name.setText(str(p.get("Product_Name") or ""))
        price = float(p.get("Selling_Price_Retail") or p.get("Default_Sale_Price") or p.get("Selling_Price") or 0.0)
        if price > 0:
            self.spn_cash.setValue(price)

    def _recalc(self) -> None:
        base_cash = self.spn_cash.value() * self.spn_qty.value()
        plan = calculate_installment_plan(
            cash_price=base_cash,
            markup_pct=self.spn_markup.value(),
            apport=self.spn_apport.value(),
            months_count=int(self.cmb_months.currentData() or 6),
            monthly_income=self.spn_income.value(),
        )
        self.lbl_sum_total.setText(
            f"الإجمالي بالتقسيط: \u2066{format_money(plan['total_facilite'])} DA\u2069   •   "
            f"الدفعة الأولى: \u2066{plan['apport_pct']}%\u2069   •   "
            f"الباقي: \u2066{format_money(plan['remaining'])} DA\u2069"
        )
        self.lbl_sum_monthly.setText(
            f"القسط الشهري: \u2066{format_money(plan['monthly_installment'])} DA\u2069 × {plan['months_count']} أشهر"
        )
        risk = plan["risk_level"]
        if risk == "SAFE":
            self.lbl_sum_risk.setText(f"✅ آمن — نسبة القسط من الدخل: {plan['debt_ratio_pct']}% (≤ 30%)")
            self.lbl_sum_risk.setStyleSheet("color:#047857; font-size:12px; font-weight:800;")
        elif risk == "WARN":
            self.lbl_sum_risk.setText(f"⚠ مرتفع — نسبة القسط من الدخل: {plan['debt_ratio_pct']}% (يُنصح بكفيل أو رفع Apport)")
            self.lbl_sum_risk.setStyleSheet("color:#B45309; font-size:12px; font-weight:800;")
        elif risk == "DANGER":
            self.lbl_sum_risk.setText(f"🚨 خطر — نسبة القسط من الدخل: {plan['debt_ratio_pct']}% (> 40% — ارفع الدفعة الأولى أو المدة!)")
            self.lbl_sum_risk.setStyleSheet("color:#DC2626; font-size:12px; font-weight:800;")
        else:
            tip = " (⚠ يُنصح بدفعة أولى 20% على الأقل)" if plan["apport_pct"] < 20 else ""
            self.lbl_sum_risk.setText(f"أدخل الدخل الشهري لفحص قاعدة الأمان 30%{tip}")
            self.lbl_sum_risk.setStyleSheet("color:#475569; font-size:11.5px; font-weight:700;")

    def _validate_ccp_live(self) -> None:
        acc = self.txt_ccp.text().strip()
        key = self.txt_ccp_key.text().strip()
        if not acc:
            self.lbl_ccp_status.setText("أدخل رقم حساب CCP للتحقق من المفتاح وتوليد RIP تلقائياً")
            self.lbl_ccp_status.setStyleSheet(f"font-size:11px; font-weight:700; color:{TEXT_MUTED};")
            return
        res = validate_ccp_account(acc, key)
        self.lbl_ccp_status.setText(res["message"])
        if res["valid"] and key:
            self.lbl_ccp_status.setStyleSheet("font-size:11px; font-weight:800; color:#059669;")
        elif res["valid"]:
            self.lbl_ccp_status.setStyleSheet("font-size:11px; font-weight:700; color:#0F766E;")
        else:
            self.lbl_ccp_status.setStyleSheet("font-size:11px; font-weight:800; color:#DC2626;")

    def _auto_fill_ccp_key(self) -> None:
        res = validate_ccp_account(self.txt_ccp.text().strip(), "")
        if res.get("expected_key"):
            self.txt_ccp_key.setText(res["expected_key"])
        self._validate_ccp_live()

    def _on_save(self) -> None:
        cli_name = self.txt_cli_name.text().strip()
        prod_name = self.txt_prod_name.text().strip()
        if not cli_name:
            QMessageBox.warning(self, "بيانات ناقصة", "يرجى إدخال اسم الزبون.")
            return
        if not prod_name:
            QMessageBox.warning(self, "بيانات ناقصة", "يرجى اختيار أو كتابة اسم المنتج.")
            return
        ccp_acc = self.txt_ccp.text().strip()
        ccp_key = self.txt_ccp_key.text().strip()
        if ccp_acc:
            ccp_check = validate_ccp_account(ccp_acc, ccp_key)
            if not ccp_check["valid"]:
                ans = QMessageBox.warning(
                    self,
                    "تنبيه مفتاح CCP / RIP",
                    f"{ccp_check['message']}\n\nهل تريد المتابعة رغم ذلك؟",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if ans != QMessageBox.Yes:
                    return
        c = self.cmb_client.currentData()
        p = self.cmb_product.currentData()
        data = {
            "client_id": c.get("Client_ID") if isinstance(c, dict) else None,
            "client_name": cli_name,
            "client_phone": self.txt_cli_phone.text().strip(),
            "client_cni": self.txt_cli_cni.text().strip(),
            "client_address": self.txt_cli_addr.text().strip(),
            "ccp_account": self.txt_ccp.text().strip(),
            "ccp_key": self.txt_ccp_key.text().strip(),
            "employer": self.txt_employer.text().strip(),
            "monthly_income": self.spn_income.value(),
            "guarantor_name": self.txt_g_name.text().strip(),
            "guarantor_phone": self.txt_g_phone.text().strip(),
            "guarantor_cni": self.txt_g_cni.text().strip(),
            "product_id": p.get("Product_ID") if isinstance(p, dict) else None,
            "product_name": prod_name,
            "serial_number": self.txt_serial.text().strip(),
            "quantity": self.spn_qty.value(),
            "cash_price": self.spn_cash.value() * self.spn_qty.value(),
            "markup_pct": self.spn_markup.value(),
            "apport": self.spn_apport.value(),
            "months_count": int(self.cmb_months.currentData() or 6),
            "due_day": self.spn_due_day.value(),
            "start_date": self.dt_start.date().toString("yyyy-MM-dd"),
            "payment_mode": str(self.cmb_mode.currentData() or "CCP_PRELEVEMENT"),
        }
        try:
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            self.created_result = self.manager.create_dossier(data, user_id=uid)
            QMessageBox.information(
                self,
                "تم إنشاء ملف التقسيط",
                f"✅ تم إنشاء الملف {self.created_result['dossier_number']} وتوليد جدول الأقساط بنجاح.",
            )
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))


class FaciliteDeskWidget(QWidget):
    """4th Operational Desk tab inside Bureaux: البيع بالتقسيط (CCP Commercial)."""

    def __init__(self, data_manager: Any = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.data_manager = data_manager
        self.manager = InstallmentManager(getattr(data_manager, "db", None))
        self._dossiers: List[Dict[str, Any]] = []
        self._selected_dossier: Optional[Dict[str, Any]] = None
        self._selected_installments: List[Dict[str, Any]] = []
        self._status_filter = "ALL"

        self.setObjectName("FaciliteDeskWidget")
        self.setLayoutDirection(Qt.RightToLeft)
        self._init_ui()
        self.refresh_data()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 4)
        root.setSpacing(10)

        # KPI Strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_remaining = self._make_kpi("إجمالي المبالغ المتبقية", "0 DA", BRAND_TEAL_ALT, BRAND_TEAL_TINT, "#99F6E4")
        self.kpi_overdue = self._make_kpi("الأقساط المتأخرة (الخطر)", "0 DA", "#DC2626", "#FEF2F2", "#FCA5A5")
        self.kpi_active = self._make_kpi("الملفات النشطة", "0", "#1D4ED8", "#EFF6FF", "#BFDBFE")
        self.kpi_paid = self._make_kpi("الملفات المخلّصة", "0", "#059669", "#ECFDF5", "#6EE7B7")
        for c in (self.kpi_remaining, self.kpi_overdue, self.kpi_active, self.kpi_paid):
            kpi_row.addWidget(c, 1)
        root.addLayout(kpi_row)

        # Toolbar
        tb = QHBoxLayout()
        tb.setSpacing(8)
        self.txt_search = QLineEdit()
        self.txt_search.setFixedHeight(34)
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.setStyleSheet(INPUT_QSS)
        self.txt_search.setPlaceholderText("ابحث بالاسم، رقم الملف، الهاتف، أو رقم CCP...")
        self.txt_search.textChanged.connect(self._render_dossiers)
        tb.addWidget(self.txt_search, 1)

        self._fgroup = QButtonGroup(self)
        self._fgroup.setExclusive(True)
        for code, lbl in (
            ("ALL", "الكل"),
            ("OVERDUE", "⚠ متأخر"),
            ("ACTIVE", "نشط"),
            ("PAID_OFF", "✓ مخلّص"),
        ):
            b = QPushButton(lbl)
            b.setCheckable(True)
            b.setChecked(code == "ALL")
            b.setFixedHeight(34)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(FILTER_CHIP_QSS)
            b.clicked.connect(lambda _=False, c=code: self._set_filter(c))
            self._fgroup.addButton(b)
            tb.addWidget(b)

        btn_reconcile = QPushButton("📥 مطابقة كشف CCP")
        btn_reconcile.setFixedHeight(34)
        btn_reconcile.setCursor(Qt.PointingHandCursor)
        btn_reconcile.setToolTip("استيراد ملف النتائج الراجع من بريد الجزائر (CSV) ومطابقة الأقساط المدفوعة والمرفوضة تلقائياً")
        btn_reconcile.setStyleSheet(SLATE_OUTLINE_QSS)
        btn_reconcile.clicked.connect(self._import_ccp_reconciliation_csv)
        tb.addWidget(btn_reconcile)

        btn_csv = QPushButton("📤 دفعة اقتطاع CCP")
        btn_csv.setFixedHeight(34)
        btn_csv.setCursor(Qt.PointingHandCursor)
        btn_csv.setToolTip("تصدير ملف CSV لجميع الأقساط المستحقة لهذا الشهر لإرساله لبريد الجزائر (Business Cashless)")
        btn_csv.setStyleSheet(SLATE_OUTLINE_QSS)
        btn_csv.clicked.connect(self._export_ccp_batch_csv)
        tb.addWidget(btn_csv)

        btn_new = QPushButton("➕ ملف تقسيط جديد")
        btn_new.setFixedHeight(34)
        btn_new.setCursor(Qt.PointingHandCursor)
        btn_new.setStyleSheet(PRIMARY_CTA_QSS)
        btn_new.clicked.connect(self._open_new_dossier_dialog)
        tb.addWidget(btn_new)
        root.addLayout(tb)

        # Split view: Dossiers (top) + Selected Échéancier (bottom)
        splitter = QSplitter(Qt.Vertical)

        self.tbl_dossiers = QTableWidget(0, 9)
        self.tbl_dossiers.setHorizontalHeaderLabels([
            "رقم الملف",
            "الزبون والهاتف",
            "حساب CCP",
            "المنتج",
            "الإجمالي",
            "الباقي",
            "المتأخر",
            "القسط القادم",
            "الحالة",
        ])
        self.tbl_dossiers.setStyleSheet(CLEAN_TABLE_QSS)
        self.tbl_dossiers.verticalHeader().setVisible(False)
        self.tbl_dossiers.verticalHeader().setDefaultSectionSize(42)
        self.tbl_dossiers.horizontalHeader().setFixedHeight(36)
        self.tbl_dossiers.setAlternatingRowColors(True)
        self.tbl_dossiers.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_dossiers.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_dossiers.setSelectionMode(QAbstractItemView.SingleSelection)
        hd = self.tbl_dossiers.horizontalHeader()
        hd.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(1, QHeaderView.Stretch)
        hd.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(3, QHeaderView.Stretch)
        for col in (4, 5, 6, 7, 8):
            hd.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.tbl_dossiers.itemSelectionChanged.connect(self._on_dossier_selected)
        splitter.addWidget(self.tbl_dossiers)

        # Bottom detail frame: Échéancier
        det = QFrame()
        det.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #D8E1EC; border-radius:10px; }"
            "QLabel { border:none; background:transparent; }"
        )
        dl = QVBoxLayout(det)
        dl.setContentsMargins(12, 8, 12, 8)
        dl.setSpacing(6)

        dh = QHBoxLayout()
        self.lbl_det_title = QLabel("اختر ملف تقسيط لعرض جدول الأقساط (Échéancier)")
        self.lbl_det_title.setStyleSheet(f"font-size:13.5px; font-weight:800; color:{BRAND_TEAL_ALT};")
        dh.addWidget(self.lbl_det_title, 1)

        self.btn_wa_remind = QPushButton("💬 تذكير WhatsApp")
        self.btn_wa_remind.setFixedHeight(32)
        self.btn_wa_remind.setEnabled(False)
        self.btn_wa_remind.setCursor(Qt.PointingHandCursor)
        self.btn_wa_remind.setStyleSheet(
            "QPushButton { background:#DCFCE7; color:#166534; border:1px solid #86EFAC; "
            "border-radius:7px; padding:0 12px; font-weight:800; font-size:11.5px; }"
            "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#E2E8F0; }"
        )
        self.btn_wa_remind.clicked.connect(self._send_whatsapp_reminder)
        dh.addWidget(self.btn_wa_remind)

        self.btn_auth_pdf = QPushButton("📄 ترخيص اقتطاع CCP")
        self.btn_auth_pdf.setFixedHeight(32)
        self.btn_auth_pdf.setEnabled(False)
        self.btn_auth_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_auth_pdf.setToolTip("طباعة وثيقة الترخيص بالاقتطاع الشهري من CCP مع رقم RIP")
        self.btn_auth_pdf.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_auth_pdf.clicked.connect(self._export_autorisation_pdf)
        dh.addWidget(self.btn_auth_pdf)

        self.btn_swap_serial = QPushButton("🔄 تبديل الجهاز")
        self.btn_swap_serial.setFixedHeight(32)
        self.btn_swap_serial.setEnabled(False)
        self.btn_swap_serial.setCursor(Qt.PointingHandCursor)
        self.btn_swap_serial.setToolTip("استبدال جهاز معيب تحت الضمان وتغيير الرقم التسلسلي (N° Série) مع استمرار عقد التقسيط")
        self.btn_swap_serial.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_swap_serial.clicked.connect(self._open_swap_serial_dialog)
        dh.addWidget(self.btn_swap_serial)

        self.btn_cancel_dossier = QPushButton("🚫 إلغاء وإيقاف CCP")
        self.btn_cancel_dossier.setFixedHeight(32)
        self.btn_cancel_dossier.setEnabled(False)
        self.btn_cancel_dossier.setCursor(Qt.PointingHandCursor)
        self.btn_cancel_dossier.setToolTip("إلغاء الملف بعد إرجاع المنتج وإيقاف الاقتطاعات المستقبلية مع طباعة وثيقة الإلغاء PDF")
        self.btn_cancel_dossier.setStyleSheet(
            "QPushButton { background:#F1F5F9; color:#475569; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 10px; font-weight:800; font-size:11.5px; }"
            "QPushButton:disabled { background:#F8FAFC; color:#CBD5E1; border-color:#E2E8F0; }"
        )
        self.btn_cancel_dossier.clicked.connect(self._open_cancel_dossier_dialog)
        dh.addWidget(self.btn_cancel_dossier)

        self.btn_early_settle = QPushButton("✅ تسوية مسبقة")
        self.btn_early_settle.setFixedHeight(32)
        self.btn_early_settle.setEnabled(False)
        self.btn_early_settle.setCursor(Qt.PointingHandCursor)
        self.btn_early_settle.setToolTip("تسديد كامل الأقساط المتبقية دفعة واحدة وإغلاق الملف كـ مخلّص (مع خصم اختياري)")
        self.btn_early_settle.setStyleSheet(
            "QPushButton { background:#ECFDF5; color:#065F46; border:1px solid #6EE7B7; "
            "border-radius:7px; padding:0 10px; font-weight:800; font-size:11.5px; }"
            "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#E2E8F0; }"
        )
        self.btn_early_settle.clicked.connect(self._open_early_settlement_dialog)
        dh.addWidget(self.btn_early_settle)

        self.btn_notice_pdf = QPushButton("⚠️ إعذار متأخر PDF")
        self.btn_notice_pdf.setFixedHeight(32)
        self.btn_notice_pdf.setEnabled(False)
        self.btn_notice_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_notice_pdf.setToolTip("طباعة إعذار رسمي بالتسديد للأقساط المتأخرة (Mise en demeure)")
        self.btn_notice_pdf.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#991B1B; border:1px solid #FCA5A5; "
            "border-radius:7px; padding:0 10px; font-weight:800; font-size:11.5px; }"
            "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#E2E8F0; }"
        )
        self.btn_notice_pdf.clicked.connect(self._export_mise_en_demeure_pdf)
        dh.addWidget(self.btn_notice_pdf)

        self.btn_pdf = QPushButton("🖨️ عقد وجدول الأقساط PDF")
        self.btn_pdf.setFixedHeight(32)
        self.btn_pdf.setEnabled(False)
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_pdf.clicked.connect(self._export_contract_pdf)
        dh.addWidget(self.btn_pdf)
        dl.addLayout(dh)

        self.tbl_inst = QTableWidget(0, 7)
        self.tbl_inst.setHorizontalHeaderLabels([
            "القسط",
            "تاريخ الاستحقاق",
            "المبلغ المطلوب",
            "المدفوع",
            "الحالة",
            "مرجع CCP / الوصل",
            "إجراء",
        ])
        self.tbl_inst.setStyleSheet(CLEAN_TABLE_QSS)
        self.tbl_inst.verticalHeader().setVisible(False)
        self.tbl_inst.verticalHeader().setDefaultSectionSize(42)
        self.tbl_inst.horizontalHeader().setFixedHeight(34)
        self.tbl_inst.setAlternatingRowColors(True)
        self.tbl_inst.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hi = self.tbl_inst.horizontalHeader()
        for col in (0, 1, 2, 3, 4):
            hi.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        hi.setSectionResizeMode(5, QHeaderView.Stretch)
        hi.setSectionResizeMode(6, QHeaderView.Fixed)
        self.tbl_inst.setColumnWidth(6, 150)
        dl.addWidget(self.tbl_inst, 1)

        splitter.addWidget(det)
        splitter.setSizes([320, 260])
        root.addWidget(splitter, 1)

    def _make_kpi(self, title: str, val: str, fg: str, bg: str, br: str) -> QFrame:
        f = QFrame()
        f.setStyleSheet(
            f"QFrame {{ background:{bg}; border:1.5px solid {br}; border-radius:10px; }}"
            "QLabel { border:none; background:transparent; }"
        )
        v = QVBoxLayout(f)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(2)
        lt = QLabel(title); lt.setStyleSheet(f"font-size:11.5px; font-weight:700; color:{fg};")
        lv = QLabel(val); lv.setObjectName("v"); lv.setStyleSheet(f"font-size:18px; font-weight:900; color:{fg};")
        v.addWidget(lt); v.addWidget(lv)
        return f

    def _set_filter(self, code: str) -> None:
        self._status_filter = code
        self._render_dossiers()

    def refresh_data(self) -> None:
        try:
            self._dossiers = self.manager.get_dossiers() or []
        except Exception:
            self._dossiers = []
        tot_rem = sum(float(d.get("Reste_Total") or 0.0) for d in self._dossiers if d.get("Status") != "CANCELLED")
        tot_ov = sum(float(d.get("Overdue_Amount") or 0.0) for d in self._dossiers if d.get("Status") != "CANCELLED")
        cnt_act = sum(1 for d in self._dossiers if str(d.get("Status") or "") == "ACTIVE")
        cnt_paid = sum(1 for d in self._dossiers if str(d.get("Status") or "") == "PAID_OFF")
        self.kpi_remaining.findChild(QLabel, "v").setText(f"\u2066{format_money(tot_rem)} DA\u2069")
        self.kpi_overdue.findChild(QLabel, "v").setText(f"\u2066{format_money(tot_ov)} DA\u2069")
        self.kpi_active.findChild(QLabel, "v").setText(str(cnt_act))
        self.kpi_paid.findChild(QLabel, "v").setText(str(cnt_paid))
        self._render_dossiers()

    def _render_dossiers(self) -> None:
        q = self.txt_search.text().strip().lower()
        shown = []
        for d in self._dossiers:
            ov = int(d.get("Overdue_Count") or 0)
            st = str(d.get("Status") or "")
            if self._status_filter == "OVERDUE" and ov <= 0:
                continue
            if self._status_filter == "ACTIVE" and st != "ACTIVE":
                continue
            if self._status_filter == "PAID_OFF" and st != "PAID_OFF":
                continue
            if q:
                blob = f"{d.get('Dossier_Number','')} {d.get('Client_Name','')} {d.get('Client_Phone','')} {d.get('CCP_Account','')} {d.get('Product_Name','')}".lower()
                if q not in blob:
                    continue
            shown.append(d)

        self.tbl_dossiers.setRowCount(0)
        for ri, d in enumerate(shown):
            self.tbl_dossiers.insertRow(ri)
            it0 = QTableWidgetItem(str(d.get("Dossier_Number") or ""))
            it0.setData(Qt.UserRole, d)
            it0.setTextAlignment(Qt.AlignCenter)
            it0.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.tbl_dossiers.setItem(ri, 0, it0)

            ph = str(d.get("Client_Phone") or "")
            cli = str(d.get("Client_Name") or "")
            self.tbl_dossiers.setItem(ri, 1, QTableWidgetItem(f"{cli} ({ph})" if ph else cli))

            ccp = str(d.get("CCP_Account") or "—")
            key = str(d.get("CCP_Key") or "")
            it_ccp = QTableWidgetItem(f"{ccp}/{key}" if key else ccp)
            it_ccp.setTextAlignment(Qt.AlignCenter)
            self.tbl_dossiers.setItem(ri, 2, it_ccp)

            self.tbl_dossiers.setItem(ri, 3, QTableWidgetItem(str(d.get("Product_Name") or "")))

            it_tot = QTableWidgetItem(f"\u2066{format_money(float(d.get('Total_Facilite_TTC') or 0))} DA\u2069")
            it_tot.setTextAlignment(Qt.AlignCenter)
            self.tbl_dossiers.setItem(ri, 4, it_tot)

            it_rem = QTableWidgetItem(f"\u2066{format_money(float(d.get('Reste_Total') or 0))} DA\u2069")
            it_rem.setTextAlignment(Qt.AlignCenter)
            it_rem.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.tbl_dossiers.setItem(ri, 5, it_rem)

            ov_cnt = int(d.get("Overdue_Count") or 0)
            ov_amt = float(d.get("Overdue_Amount") or 0.0)
            it_ov = QTableWidgetItem(
                f"⚠ {ov_cnt} (\u2066{format_money(ov_amt)} DA\u2069)" if ov_cnt > 0 else "—"
            )
            it_ov.setTextAlignment(Qt.AlignCenter)
            it_ov.setForeground(QColor("#DC2626" if ov_cnt > 0 else "#94A3B8"))
            self.tbl_dossiers.setItem(ri, 6, it_ov)

            nd = str(d.get("Next_Due_Date") or "—")[:10]
            it_nd = QTableWidgetItem(nd)
            it_nd.setTextAlignment(Qt.AlignCenter)
            self.tbl_dossiers.setItem(ri, 7, it_nd)

            st = str(d.get("Status") or "ACTIVE")
            if st == "PAID_OFF":
                st_lbl, st_col = "✓ مخلّص", "#059669"
            elif st == "CANCELLED":
                st_lbl, st_col = "🚫 ملغى", "#64748B"
            elif ov_cnt > 0:
                st_lbl, st_col = "⚠ متأخر", "#DC2626"
            else:
                st_lbl, st_col = "نشط", "#1D4ED8"
            it_st = QTableWidgetItem(st_lbl)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setForeground(QColor(st_col))
            it_st.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.tbl_dossiers.setItem(ri, 8, it_st)

        if shown:
            self.tbl_dossiers.selectRow(0)
        else:
            self._selected_dossier = None
            self._selected_installments = []
            self.tbl_inst.setRowCount(0)
            self.lbl_det_title.setText("لا توجد ملفات تقسيط حالياً — اضغط «➕ ملف تقسيط جديد» للبدء.")
            self.btn_pdf.setEnabled(False)
            self.btn_auth_pdf.setEnabled(False)
            self.btn_notice_pdf.setEnabled(False)
            self.btn_swap_serial.setEnabled(False)
            self.btn_cancel_dossier.setEnabled(False)
            self.btn_early_settle.setEnabled(False)
            self.btn_wa_remind.setEnabled(False)

    def _on_dossier_selected(self) -> None:
        rows = self.tbl_dossiers.selectionModel().selectedRows()
        if not rows:
            return
        d = self.tbl_dossiers.item(rows[0].row(), 0).data(Qt.UserRole)
        if not isinstance(d, dict):
            return
        self._selected_dossier = d
        oid = int(d["Dossier_ID"])
        self._selected_installments = self.manager.get_installments(oid) or []
        has_overdue = any(
            str(i.get("Effective_Status") or "").upper() == "OVERDUE"
            for i in self._selected_installments
        )
        d_status = str(d.get("Status") or "ACTIVE").upper()
        is_active = d_status == "ACTIVE"
        has_unpaid = is_active and any(
            str(i.get("Status") or "").upper() not in ("PAID", "CANCELLED")
            for i in self._selected_installments
        )
        self.lbl_det_title.setText(
            f"جدول أقساط الملف {d['Dossier_Number']} — {d['Client_Name']} ({d['Product_Name']})"
        )
        self.btn_pdf.setEnabled(True)
        self.btn_auth_pdf.setEnabled(True)
        self.btn_notice_pdf.setEnabled(has_overdue and is_active)
        self.btn_swap_serial.setEnabled(is_active)
        self.btn_cancel_dossier.setEnabled(is_active)
        self.btn_early_settle.setEnabled(has_unpaid)
        self.btn_wa_remind.setEnabled(is_active)
        self._render_installments()

    def _render_installments(self) -> None:
        self.tbl_inst.setRowCount(0)
        for ri, inst in enumerate(self._selected_installments):
            self.tbl_inst.insertRow(ri)
            it0 = QTableWidgetItem(f"#{inst['Installment_No']}")
            it0.setTextAlignment(Qt.AlignCenter)
            it0.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.tbl_inst.setItem(ri, 0, it0)

            it_due = QTableWidgetItem(str(inst.get("Due_Date") or "")[:10])
            it_due.setTextAlignment(Qt.AlignCenter)
            self.tbl_inst.setItem(ri, 1, it_due)

            due = float(inst.get("Amount_Due") or 0.0)
            paid = float(inst.get("Amount_Paid") or 0.0)
            rem = max(0.0, due - paid)
            it_amt = QTableWidgetItem(f"\u2066{format_money(due)} DA\u2069")
            it_amt.setTextAlignment(Qt.AlignCenter)
            self.tbl_inst.setItem(ri, 2, it_amt)

            it_pd = QTableWidgetItem(f"\u2066{format_money(paid)} DA\u2069")
            it_pd.setTextAlignment(Qt.AlignCenter)
            it_pd.setForeground(QColor("#059669" if paid > 0 else "#64748B"))
            self.tbl_inst.setItem(ri, 3, it_pd)

            eff = str(inst.get("Effective_Status") or inst.get("Status") or "PENDING")
            days_late = int(inst.get("Days_Late") or 0)
            if eff == "PAID":
                lbl, col = "✓ مدفوع", "#059669"
            elif eff == "OVERDUE":
                lbl, col = f"⚠ متأخر ({days_late} يوم)", "#DC2626"
            elif eff == "PARTIAL":
                lbl, col = f"جزئي (باقي {format_money(rem)} DA)", "#B45309"
            else:
                lbl, col = "قادم", "#475569"
            it_st = QTableWidgetItem(lbl)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setForeground(QColor(col))
            it_st.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.tbl_inst.setItem(ri, 4, it_st)

            self.tbl_inst.setItem(ri, 5, QTableWidgetItem(str(inst.get("CCP_Ref") or "—")))

            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(6, 4, 6, 4)
            wl.setAlignment(Qt.AlignCenter)
            btn_pay = QPushButton("✓ مدفوع" if eff == "PAID" else "تحصيل القسط")
            btn_pay.setFixedHeight(30)
            btn_pay.setEnabled(eff != "PAID")
            btn_pay.setCursor(Qt.PointingHandCursor)
            btn_pay.setStyleSheet(PRIMARY_CTA_QSS if eff != "PAID" else SLATE_OUTLINE_QSS)
            if eff != "PAID":
                btn_pay.clicked.connect(lambda _=False, row=inst: self._collect_installment(row))
            wl.addWidget(btn_pay)
            self.tbl_inst.setCellWidget(ri, 6, wrap)

    def _collect_installment(self, inst: Dict[str, Any]) -> None:
        due = float(inst.get("Amount_Due") or 0.0)
        paid = float(inst.get("Amount_Paid") or 0.0)
        rem = max(0.0, round(due - paid, 2))
        amt, ok = QInputDialog.getDouble(
            self,
            f"تحصيل القسط #{inst['Installment_No']}",
            f"المبلغ المتبقي لهذا القسط: {format_money(rem)} DA\nأدخل المبلغ المحصّل:",
            rem,
            1.0,
            rem,
            0,
        )
        if not ok:
            return
        ref, ok_r = QInputDialog.getText(
            self,
            "مرجع CCP / الوصل",
            "رقم عملية CCP أو الوصل (اختياري):",
        )
        if not ok_r:
            return
        try:
            mode = str((self._selected_dossier or {}).get("Payment_Mode") or "CCP_PRELEVEMENT")
            res = self.manager.record_payment(
                installment_id=int(inst["Installment_ID"]),
                amount=amt,
                payment_method=mode,
                ccp_ref=ref.strip(),
            )
            msg = f"✅ تم تحصيل {format_money(amt)} DA للقسط #{inst['Installment_No']}."
            if res.get("dossier_paid_off"):
                msg += "\n🎉 مبروك! تم تسديد كامل الملف وإغلاقه بنجاح."
            QMessageBox.information(self, "تم التحصيل", msg)
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _open_new_dossier_dialog(self) -> None:
        dlg = NewFaciliteDossierDialog(self.data_manager, self.manager, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self.refresh_data()

    def _open_swap_serial_dialog(self) -> None:
        if not self._selected_dossier:
            return
        d = self._selected_dossier
        old_sn = str(d.get("Serial_Number") or "—")
        new_sn, ok = QInputDialog.getText(
            self,
            f"استبدال الجهاز — {d['Dossier_Number']}",
            f"الرقم التسلسلي الحالي: {old_sn}\nأدخل الرقم التسلسلي الجديد (N° Série) للجهاز البديل:",
        )
        if not ok or not new_sn.strip():
            return
        reason, ok2 = QInputDialog.getText(
            self,
            "سبب الاستبدال",
            "سبب تبديل الجهاز (يُحفظ في سجل الملف):",
            text="عيب مصنعي / استبدال تحت الضمان",
        )
        if not ok2:
            return
        try:
            res = self.manager.replace_dossier_serial(
                int(d["Dossier_ID"]),
                new_serial=new_sn.strip(),
                reason=reason.strip(),
            )
            QMessageBox.information(
                self,
                "تم تبديل الجهاز",
                f"✅ تم تحديث الرقم التسلسلي للملف {res['dossier_number']} بنجاح:\n"
                f"القديم: {res['old_serial']} ← الجديد: {res['new_serial']}\n\n"
                f"عقد التقسيط وجدول اقتطاع CCP مستمران بدون أي تغيير.",
            )
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _open_cancel_dossier_dialog(self) -> None:
        if not self._selected_dossier:
            return
        d = self._selected_dossier
        paid_insts = sum(float(i.get("Amount_Paid") or 0.0) for i in self._selected_installments)
        suggested_refund = float(d.get("Apport_Amount") or 0.0) + paid_insts

        dlg = QDialog(self)
        dlg.setWindowTitle(f"إلغاء ملف وإيقاف اقتطاع CCP — {d['Dossier_Number']}")
        dlg.setLayoutDirection(Qt.RightToLeft)
        dlg.setMinimumWidth(430)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)

        warn = QLabel(
            f"<b>تحذير:</b> سيتم إلغاء الملف <b>{d['Dossier_Number']}</b> وإيقاف جميع الأقساط القادمة في دفعات CCP.<br/>"
            f"<b>تذكير:</b> الماغازيني يسترجع الجهاز إلى <b>SAV/المعيب</b>، والكاشير يُرجع المبلغ من <b>La Caisse</b>."
        )
        warn.setWordWrap(True)
        warn.setStyleSheet(
            "background:#FEF2F2; color:#991B1B; border:1px solid #FCA5A5; border-radius:8px; padding:10px; font-size:12px;"
        )
        lay.addWidget(warn)

        form = QFormLayout()
        txt_reason = QLineEdit()
        txt_reason.setStyleSheet(INPUT_QSS)
        txt_reason.setText("إرجاع منتج معيب لعدم توفر بديل")
        form.addRow("سبب الإلغاء:", txt_reason)

        spn_ref = QDoubleSpinBox()
        spn_ref.setRange(0, 10000000)
        spn_ref.setSingleStep(500)
        spn_ref.setSuffix(" DA")
        spn_ref.setValue(suggested_refund)
        spn_ref.setStyleSheet(INPUT_QSS)
        form.addRow("المبلغ المسترجع للزبون:", spn_ref)
        lay.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch()
        b_no = QPushButton("تراجع")
        b_no.setStyleSheet(SLATE_OUTLINE_QSS)
        b_no.setFixedHeight(34)
        b_no.clicked.connect(dlg.reject)
        b_yes = QPushButton("🚫 تأكيد الإلغاء وطباعة الوثيقة")
        b_yes.setStyleSheet(
            "QPushButton { background:#DC2626; color:#FFFFFF; border:none; border-radius:8px; "
            "padding:0 14px; font-weight:800; font-size:12px; }"
        )
        b_yes.setFixedHeight(34)
        b_yes.clicked.connect(dlg.accept)
        btns.addWidget(b_no)
        btns.addWidget(b_yes)
        lay.addLayout(btns)

        if dlg.exec() != QDialog.Accepted:
            return
        try:
            res = self.manager.cancel_dossier_and_stop_ccp(
                int(d["Dossier_ID"]),
                reason=txt_reason.text().strip(),
                refund_amount=spn_ref.value(),
            )
            export_ccp_cancellation_pdf(
                d,
                refund_amount=res["refund_amount"],
                reason=res["reason"],
                parent=self,
                open_after=True,
            )
            QMessageBox.information(
                self,
                "تم إلغاء الملف",
                f"تم إلغاء الملف {res['dossier_number']} وإيقاف {res['cancelled_installments']} قسط قادم.\n"
                f"المبلغ المسجّل للاسترجاع من لاكيس: {format_money(res['refund_amount'])} DA.",
            )
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _open_early_settlement_dialog(self) -> None:
        if not self._selected_dossier:
            return
        d = self._selected_dossier
        unpaid = [i for i in self._selected_installments if str(i.get("Status") or "").upper() != "PAID"]
        if not unpaid:
            QMessageBox.information(self, "ملف مخلّص", "هذا الملف مسدد بالكامل بالفعل.")
            return
        gross_rem = sum(
            max(0.0, float(i.get("Amount_Due") or 0.0) - float(i.get("Amount_Paid") or 0.0))
            for i in unpaid
        )

        dlg = QDialog(self)
        dlg.setWindowTitle(f"تسوية مسبقة وإغلاق الملف — {d['Dossier_Number']}")
        dlg.setLayoutDirection(Qt.RightToLeft)
        dlg.setMinimumWidth(420)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)

        lbl = QLabel(
            f"<b>الزبون:</b> {d['Client_Name']}<br/>"
            f"<b>عدد الأقساط المتبقية:</b> {len(unpaid)} قسط<br/>"
            f"<b>إجمالي المتبقي:</b> \u2066{format_money(gross_rem)} DA\u2069"
        )
        lbl.setStyleSheet(
            "background:#F0FDFA; border:1px solid #99F6E4; border-radius:8px; padding:10px; font-size:12.5px;"
        )
        lay.addWidget(lbl)

        form = QFormLayout()
        spn_disc = QDoubleSpinBox()
        spn_disc.setRange(0, gross_rem)
        spn_disc.setSingleStep(500)
        spn_disc.setSuffix(" DA")
        spn_disc.setMinimumHeight(36)
        spn_disc.setStyleSheet(
            INPUT_QSS
            + " QDoubleSpinBox { padding-left: 24px; padding-right: 10px; font-weight: 700; }"
        )
        form.addRow("خصم تسوية مسبقة (اختياري):", spn_disc)

        cmb_method = QComboBox()
        cmb_method.setStyleSheet(COMBO_QSS)
        cmb_method.addItem("💵 دفع نقدي في المحل", "CASH_MENSUEL")
        cmb_method.addItem("🏦 تحويل CCP / BaridiMob", "CCP_VIREMENT")
        cmb_method.addItem("🏛️ اقتطاع CCP تجاري", "CCP_PRELEVEMENT")
        form.addRow("طريقة التسديد:", cmb_method)

        txt_ref = QLineEdit()
        txt_ref.setStyleSheet(INPUT_QSS)
        txt_ref.setPlaceholderText("رقم الوصل أو مرجع CCP (اختياري)")
        form.addRow("المرجع / الوصل:", txt_ref)

        lbl_net = QLabel(f"الصافي المطلوب تحصيله الآن: \u2066{format_money(gross_rem)} DA\u2069")
        lbl_net.setStyleSheet("font-size:14px; font-weight:900; color:#059669; padding:4px 0;")
        spn_disc.valueChanged.connect(
            lambda v: lbl_net.setText(f"الصافي المطلوب تحصيله الآن: \u2066{format_money(max(0.0, gross_rem - v))} DA\u2069")
        )
        lay.addLayout(form)
        lay.addWidget(lbl_net)

        btns = QHBoxLayout()
        btns.addStretch()
        b_cancel = QPushButton("إلغاء")
        b_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        b_cancel.setFixedHeight(34)
        b_cancel.clicked.connect(dlg.reject)
        b_ok = QPushButton("✅ تأكيد التسوية وإغلاق الملف")
        b_ok.setStyleSheet(PRIMARY_CTA_QSS)
        b_ok.setFixedHeight(34)
        b_ok.clicked.connect(dlg.accept)
        btns.addWidget(b_cancel)
        btns.addWidget(b_ok)
        lay.addLayout(btns)

        if dlg.exec() != QDialog.Accepted:
            return
        try:
            res = self.manager.settle_dossier_early(
                int(d["Dossier_ID"]),
                payment_method=str(cmb_method.currentData() or "CASH_MENSUEL"),
                ccp_ref=txt_ref.text().strip(),
                discount_amount=spn_disc.value(),
                notes="إغلاق مبكر بطلب الزبون",
            )
            QMessageBox.information(
                self,
                "تم إغلاق الملف بنجاح",
                f"🎉 تم تسديد وإغلاق الملف {res['dossier_number']} بالكامل!\n"
                f"• الأقساط المغلقة: {res['installments_settled']}\n"
                f"• الخصم: {format_money(res['discount'])} DA\n"
                f"• الصافي المحصّل: {format_money(res['net_collected'])} DA",
            )
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _export_contract_pdf(self) -> None:
        if not self._selected_dossier:
            return
        export_facilite_contract_pdf(
            self._selected_dossier,
            self._selected_installments,
            parent=self,
            open_after=True,
        )

    def _export_autorisation_pdf(self) -> None:
        if not self._selected_dossier:
            return
        export_ccp_autorisation_pdf(
            self._selected_dossier,
            parent=self,
            open_after=True,
        )

    def _export_mise_en_demeure_pdf(self) -> None:
        if not self._selected_dossier:
            return
        overdue = [
            i for i in self._selected_installments
            if str(i.get("Effective_Status") or "").upper() == "OVERDUE"
        ]
        if not overdue:
            QMessageBox.information(self, "لا توجد متأخرات", "هذا الملف لا يحتوي على أقساط متأخرة حالياً.")
            return
        export_mise_en_demeure_pdf(
            self._selected_dossier,
            overdue,
            parent=self,
            open_after=True,
        )

    def _import_ccp_reconciliation_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "استيراد كشف نتائج اقتطاع بريد الجزائر (CSV)",
            "",
            "CSV Files (*.csv *.txt);;All Files (*.*)",
        )
        if not path:
            return
        content = ""
        for enc in ("utf-8-sig", "utf-8", "cp1256", "latin-1"):
            try:
                with open(path, "r", encoding=enc) as f:
                    content = f.read()
                break
            except UnicodeDecodeError:
                continue
        if not content.strip():
            QMessageBox.warning(self, "ملف فارغ", "تعذر قراءة بيانات من الملف المحدد.")
            return
        sample = content.splitlines()[0]
        delim = ";" if sample.count(";") >= sample.count(",") else ","
        rows = list(csv.DictReader(content.splitlines(), delimiter=delim))
        if not rows:
            QMessageBox.warning(self, "ملف غير صالح", "لم يتم العثور على أسطر صالحة للمطابقة.")
            return
        summary = self.manager.reconcile_ccp_results_rows(rows)
        self.refresh_data()
        preview = "\n".join(summary["details"][:12])
        if len(summary["details"]) > 12:
            preview += f"\n... و{len(summary['details']) - 12} سطر آخر"
        QMessageBox.information(
            self,
            "تقرير المطابقة التلقائية CCP",
            f"✅ أقساط مدفوعة ومطابقة: {summary['matched_paid']} ({format_money(summary['total_amount_paid'])} DA)\n"
            f"⚠ أقساط مرفوضة مسجّلة: {summary['matched_rejected']}\n"
            f"⏭ مدفوعة مسبقاً: {summary['skipped_already_paid']}\n"
            f"❓ غير مطابقة: {summary['unmatched']}\n\n"
            f"{preview}",
        )

    def _send_whatsapp_reminder(self) -> None:
        if not self._selected_dossier:
            return
        d = self._selected_dossier
        phone = "".join(ch for ch in str(d.get("Client_Phone") or "") if ch.isdigit())
        if phone.startswith("0") and len(phone) == 10:
            phone = "213" + phone[1:]
        nxt = next((i for i in self._selected_installments if str(i.get("Status") or "") != "PAID"), None)
        if not nxt:
            QMessageBox.information(self, "لا يوجد قسط متبقي", "هذا الملف مسدد بالكامل.")
            return
        rem = max(0.0, float(nxt["Amount_Due"]) - float(nxt["Amount_Paid"]))
        st_word = "المتأخر" if str(nxt.get("Effective_Status") or "") == "OVERDUE" else "القادم"
        txt = (
            f"السلام عليكم {d.get('Client_Name')},\n"
            f"تذكير لطيف بخصوص القسط {st_word} (#{nxt['Installment_No']}) للملف {d['Dossier_Number']} ({d['Product_Name']}):\n"
            f"• المبلغ: {format_money(rem)} DA\n"
            f"• تاريخ الاستحقاق: {str(nxt['Due_Date'])[:10]}\n"
            f"شكراً لثقتكم."
        )
        url = f"https://wa.me/{phone}?text={quote(txt)}" if phone else f"https://wa.me/?text={quote(txt)}"
        QDesktopServices.openUrl(QUrl(url))

    def _export_ccp_batch_csv(self) -> None:
        ym = date.today().strftime("%Y-%m")
        rows = self.manager.get_monthly_ccp_batch(ym) or []
        if not rows:
            QMessageBox.information(self, "لا توجد أقساط", f"لا توجد أقساط مستحقة للتصدير لشهر {ym}.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "تصدير دفعة اقتطاع CCP (Business Cashless)",
            f"CCP_Batch_{ym}.csv",
            "CSV Files (*.csv)",
        )
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Dossier", "Client", "Phone", "CNI", "CCP_Account", "CCP_Key", "Mode", "Installment_No", "Due_Date", "Amount_DA"])
            for r in rows:
                w.writerow([
                    r.get("Dossier_Number", ""),
                    r.get("Client_Name", ""),
                    r.get("Client_Phone", ""),
                    r.get("Client_CNI", ""),
                    r.get("CCP_Account", ""),
                    r.get("CCP_Key", ""),
                    r.get("Payment_Mode", ""),
                    r.get("Installment_No", ""),
                    str(r.get("Due_Date", ""))[:10],
                    f"{float(r.get('Amount_To_Deduct') or 0.0):.2f}",
                ])
        QMessageBox.information(self, "تم التصدير", f"✅ تم تصدير {len(rows)} قسط مستحق لشهر {ym} إلى:\n{path}")
