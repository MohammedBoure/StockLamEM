# -*- coding: utf-8 -*-

"""NewFaciliteDossierDialog for opening CCP Commercial installment dossiers."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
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
    COMBO_QSS,
    INPUT_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
    TEXT_MUTED,
    fit_dialog_to_screen,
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
