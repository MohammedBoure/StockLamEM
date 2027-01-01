# -*- coding: utf-8 -*-
"""
ui/widgets/versement/cheques_dialog.py
======================================
Clean, bilingual (AR/FR) Client Cheques tracking dialog (متابعة الشيكات / Suivi des Chèques):
  - Register a received cheque as EN_ATTENTE (no effect on physical cash drawer).
  - Encash as CASH (adds to Client_Wallets + open POS_Cash_Sessions.Expected_Cash).
  - Encash to BANK (adds to Client_Wallets only).
  - Reject cheque (leaves wallet & cash untouched).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.cheque_manager import ChequeManager
from i18n import is_rtl
from ui.formatting import format_money


def _fmt_da(val: Any) -> str:
    try:
        return f"{format_money(float(val or 0.0))} DA"
    except Exception:
        return "0 DA"


_STATUS_META = {
    "EN_ATTENTE": ("⏳ بانتظار الصرف", "#92400E", "#FEF3C7"),
    "ENCAISSE_CASH": ("💵 مصروف نقداً", "#065F46", "#D1FAE5"),
    "ENCAISSE_BANQUE": ("🏦 مُودَع بالبنك", "#1E40AF", "#DBEAFE"),
    "REJETE": ("✕ مرفوض", "#991B1B", "#FEE2E2"),
}


class ChequesDialog(QDialog):
    def __init__(
        self,
        data_manager: Any,
        cash_session_id: Optional[int] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.cash_session_id = cash_session_id
        self.mgr = ChequeManager(
            getattr(data_manager, "db", None),
            getattr(data_manager, "bonds", None),
        )
        self._active_status = "ALL"
        self._rows: List[Dict[str, Any]] = []
        self.setWindowTitle("متابعة الشيكات — Suivi des Chèques")
        self.resize(1040, 680)
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self._build_ui()
        self._load_clients()
        self.refresh_all()

    def _build_ui(self) -> None:
        self.setStyleSheet(
            """
            QDialog { background: #F8FAFC; }
            QFrame#Card {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QLineEdit, QComboBox, QDateEdit, QDoubleSpinBox {
                background: #F8FAFC;
                border: 1.5px solid #CBD5E1;
                border-radius: 7px;
                padding: 5px 8px;
                min-height: 28px;
                font-size: 12.5px;
            }
            QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QDoubleSpinBox:focus {
                border-color: #0D9488;
                background: #FFFFFF;
            }
            QTableWidget {
                background: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 8px;
                gridline-color: #E2E8F0;
                font-size: 12.5px;
            }
            QHeaderView::section {
                background: #0F172A;
                color: #FFFFFF;
                font-weight: 700;
                padding: 7px 6px;
                border: none;
            }
            """
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        title = QLabel("💳 متابعة الشيكات (Chèque → Espèces / Banque)")
        title.setStyleSheet("font-size: 17px; font-weight: 800; color: #0F172A;")
        hdr.addWidget(title)
        hdr.addStretch(1)
        btn_ref = QPushButton("🔄 تحديث")
        btn_ref.setCursor(Qt.PointingHandCursor)
        btn_ref.setStyleSheet(
            "QPushButton { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:7px; padding:6px 14px; font-weight:700; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        btn_ref.clicked.connect(self.refresh_all)
        hdr.addWidget(btn_ref)
        root.addLayout(hdr)

        # KPI Row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        self._kpis: Dict[str, QLabel] = {}
        for key, lbl, fg, bg in (
            ("EN_ATTENTE", "⏳ بانتظار الصرف", "#92400E", "#FEF3C7"),
            ("ENCAISSE_CASH", "💵 مصروف نقداً (كاش)", "#065F46", "#D1FAE5"),
            ("ENCAISSE_BANQUE", "🏦 مُودَع بالبنك", "#1E40AF", "#DBEAFE"),
            ("REJETE", "✕ مرفوض", "#991B1B", "#FEE2E2"),
        ):
            card = QFrame()
            card.setStyleSheet(f"QFrame {{ background:{bg}; border:1.5px solid {fg}; border-radius:10px; padding:6px; }}")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(10, 6, 10, 6)
            cv.setSpacing(2)
            t = QLabel(lbl)
            t.setStyleSheet(f"font-size:11.5px; font-weight:700; color:{fg}; border:none; background:transparent;")
            v = QLabel("0 DA (0)")
            v.setStyleSheet(f"font-size:15px; font-weight:900; color:{fg}; border:none; background:transparent;")
            cv.addWidget(t)
            cv.addWidget(v)
            self._kpis[key] = v
            kpi_row.addWidget(card, 1)
        root.addLayout(kpi_row)

        # Register New Cheque Card
        add_card = QFrame()
        add_card.setObjectName("Card")
        ag = QGridLayout(add_card)
        ag.setContentsMargins(12, 10, 12, 10)
        ag.setSpacing(8)

        lbl_add = QLabel("تسجيل شيك جديد (يُحفظ بانتظار الصرف — لا يدخل درج الكاش حتى يُصرف):")
        lbl_add.setStyleSheet("font-size:12px; font-weight:700; color:#0F766E;")
        ag.addWidget(lbl_add, 0, 0, 1, 6)

        self.cmb_client = QComboBox()
        self.cmb_client.setEditable(True)
        self.txt_number = QLineEdit()
        self.txt_number.setPlaceholderText("رقم الشيك (N° Chèque)")
        self.txt_bank = QLineEdit()
        self.txt_bank.setPlaceholderText("البنك (BNA / CPA / BDL / CCP...)")
        self.spn_amount = QDoubleSpinBox()
        self.spn_amount.setRange(0.0, 99999999.0)
        self.spn_amount.setDecimals(2)
        self.spn_amount.setSuffix(" DA")
        self.dt_due = QDateEdit()
        self.dt_due.setCalendarPopup(True)
        self.dt_due.setDate(QDate.currentDate())
        self.dt_due.setDisplayFormat("yyyy-MM-dd")
        self.txt_notes = QLineEdit()
        self.txt_notes.setPlaceholderText("ملاحظة اختيارية...")

        ag.addWidget(QLabel("الزبون:"), 1, 0)
        ag.addWidget(self.cmb_client, 1, 1)
        ag.addWidget(QLabel("رقم الشيك:"), 1, 2)
        ag.addWidget(self.txt_number, 1, 3)
        ag.addWidget(QLabel("البنك:"), 1, 4)
        ag.addWidget(self.txt_bank, 1, 5)

        ag.addWidget(QLabel("المبلغ:"), 2, 0)
        ag.addWidget(self.spn_amount, 2, 1)
        ag.addWidget(QLabel("الاستحقاق:"), 2, 2)
        ag.addWidget(self.dt_due, 2, 3)
        ag.addWidget(self.txt_notes, 2, 4)

        btn_add = QPushButton("➕ تسجيل الشيك")
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.setStyleSheet(
            "QPushButton { background:#0D9488; color:#FFFFFF; border:none; border-radius:7px; padding:7px 14px; font-weight:800; }"
            "QPushButton:hover { background:#0F766E; }"
        )
        btn_add.clicked.connect(self._on_register)
        ag.addWidget(btn_add, 2, 5)
        root.addWidget(add_card)

        # Filter + Search Bar
        fbar = QHBoxLayout()
        fbar.setSpacing(6)
        self._filter_btns: Dict[str, QPushButton] = {}
        for key, lbl in (
            ("ALL", "الكل"),
            ("EN_ATTENTE", "بانتظار الصرف"),
            ("ENCAISSE_CASH", "مصروف نقداً"),
            ("ENCAISSE_BANQUE", "مُودَع بالبنك"),
            ("REJETE", "مرفوض"),
        ):
            b = QPushButton(lbl)
            b.setCheckable(True)
            b.setChecked(key == "ALL")
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:14px; padding:5px 12px; font-weight:700; font-size:12px; }"
                "QPushButton:checked { background:#0F172A; color:#FFFFFF; border-color:#0F172A; }"
            )
            b.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self._filter_btns[key] = b
            fbar.addWidget(b)
        fbar.addStretch(1)
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("🔍 بحث برقم الشيك أو الزبون أو البنك...")
        self.txt_search.setFixedWidth(260)
        self.txt_search.textChanged.connect(self.refresh_all)
        fbar.addWidget(self.txt_search)
        root.addLayout(fbar)

        # Table
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "الرقم", "الزبون", "رقم الشيك", "البنك", "المبلغ", "الاستحقاق", "الحالة / ملاحظات"
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hdr_v = self.table.horizontalHeader()
        hdr_v.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr_v.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr_v.setSectionResizeMode(6, QHeaderView.Stretch)
        root.addWidget(self.table, 1)

        # Action Bar
        abar = QHBoxLayout()
        abar.setSpacing(8)
        self.btn_cash = QPushButton("💵 صرف نقداً (كاش) — يدخل الصندوق")
        self.btn_bank = QPushButton("🏦 إيداع بالبنك — بدون كاش")
        self.btn_reject = QPushButton("✕ رفض الشيك")
        for b, bg, hov in (
            (self.btn_cash, "#059669", "#047857"),
            (self.btn_bank, "#2563EB", "#1D4ED8"),
            (self.btn_reject, "#DC2626", "#B91C1C"),
        ):
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ background:{bg}; color:#FFFFFF; border:none; border-radius:8px; padding:8px 16px; font-weight:800; font-size:12.5px; }}"
                f"QPushButton:hover {{ background:{hov}; }}"
                f"QPushButton:disabled {{ background:#CBD5E1; color:#64748B; }}"
            )
            abar.addWidget(b)
        self.btn_cash.clicked.connect(lambda: self._on_encash("CASH"))
        self.btn_bank.clicked.connect(lambda: self._on_encash("BANQUE"))
        self.btn_reject.clicked.connect(self._on_reject)
        abar.addStretch(1)
        btn_close = QPushButton("إغلاق")
        btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; padding:8px 18px; font-weight:700; }"
        )
        btn_close.clicked.connect(self.accept)
        abar.addWidget(btn_close)
        root.addLayout(abar)

    def _load_clients(self) -> None:
        self.cmb_client.clear()
        db = getattr(self.data_manager, "db", None)
        if not db:
            return
        try:
            with db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                try:
                    cur.execute("SELECT Client_ID, Client_Name FROM Clients ORDER BY Client_Name ASC")
                    for c in (cur.fetchall() or []):
                        self.cmb_client.addItem(f"{c['Client_Name']} (#{c['Client_ID']})", int(c["Client_ID"]))
                finally:
                    cur.close()
        except Exception:
            pass

    def _set_filter(self, key: str) -> None:
        self._active_status = key
        for k, b in self._filter_btns.items():
            b.setChecked(k == key)
        self.refresh_all()

    def _selected_cheque(self) -> Optional[Dict[str, Any]]:
        row = self.table.currentRow()
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def refresh_all(self) -> None:
        summary = self.mgr.get_summary()
        for k, lbl in self._kpis.items():
            s = summary.get(k) or {"count": 0, "total": 0.0}
            lbl.setText(f"{_fmt_da(s['total'])}  ({s['count']})")

        self._rows = self.mgr.list_cheques(status=self._active_status, search=self.txt_search.text())
        self.table.setRowCount(len(self._rows))
        for i, r in enumerate(self._rows):
            st = str(r.get("Status") or "EN_ATTENTE").upper()
            st_txt, st_fg, st_bg = _STATUS_META.get(st, (st, "#334155", "#F1F5F9"))
            notes = str(r.get("Notes") or "").strip()
            vals = [
                f"#{r['Cheque_ID']}",
                str(r.get("Client_Name") or f"#{r['Client_ID']}"),
                str(r.get("Cheque_Number") or ""),
                str(r.get("Bank_Name") or "—"),
                _fmt_da(r.get("Amount") or 0),
                str(r.get("Due_Date") or "")[:10],
                f"{st_txt}  •  {notes}" if notes else st_txt,
            ]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if c in (0, 2, 4, 5):
                    it.setTextAlignment(Qt.AlignCenter)
                if c == 6:
                    it.setForeground(Qt.black)
                    from PySide6.QtGui import QColor
                    it.setBackground(QColor(st_bg))
                    it.setForeground(QColor(st_fg))
                self.table.setItem(i, c, it)
        self.table.resizeRowsToContents()

    def _on_register(self) -> None:
        cid = self.cmb_client.currentData()
        if not cid:
            QMessageBox.warning(self, "تنبيه", "يرجى اختيار الزبون أولاً.")
            return
        try:
            self.mgr.register_cheque(
                client_id=int(cid),
                cheque_number=self.txt_number.text(),
                bank_name=self.txt_bank.text(),
                amount=self.spn_amount.value(),
                due_date=self.dt_due.date().toString("yyyy-MM-dd"),
                notes=self.txt_notes.text(),
            )
            self.txt_number.clear()
            self.txt_bank.clear()
            self.spn_amount.setValue(0.0)
            self.txt_notes.clear()
            self.refresh_all()
        except Exception as err:
            QMessageBox.warning(self, "خطأ", str(err))

    def _can_encash_cash(self) -> bool:
        """Allow admin, '*', or users with tab_desk_caisse/perm_cheques_encash; block read-only/sales roles."""
        user = getattr(self.data_manager, "current_user", None) or {}
        role = str(user.get("Role") or user.get("role") or "").strip().lower()
        if role in ("admin", "administrateur", "owner", "superadmin", ""):
            return True
        perms_raw = user.get("Permissions") or user.get("permissions") or set()
        if isinstance(perms_raw, str):
            import json as _json
            try:
                perms = set(_json.loads(perms_raw))
            except Exception:
                perms = set()
        elif isinstance(perms_raw, (list, tuple, set)):
            perms = set(perms_raw)
        else:
            perms = set()
        if "*" in perms or "admin" in perms or "perm_cheques_encash" in perms or "tab_desk_caisse" in perms:
            return True
        return False

    def _on_encash(self, target: str) -> None:
        ch = self._selected_cheque()
        if not ch:
            QMessageBox.information(self, "تنبيه", "اختر شيكاً من الجدول أولاً.")
            return
        if str(ch.get("Status") or "").upper() != "EN_ATTENTE":
            QMessageBox.information(self, "تنبيه", "هذا الشيك تمت معالجته مسبقاً.")
            return
        if target == "CASH" and not self._can_encash_cash():
            QMessageBox.warning(
                self,
                "صلاحية غير كافية",
                "صرف الشيك نقداً (كاش) متاح فقط للمدير أو الكاشير المخوّل.",
            )
            return
        lbl = "نقداً (كاش — يدخل الصندوق)" if target == "CASH" else "إيداع بنكي (بدون المساس بالكاش)"
        reply = QMessageBox.question(
            self,
            "تأكيد صرف الشيك",
            f"هل تريد صرف الشيك #{ch['Cheque_Number']} بمبلغ {_fmt_da(ch['Amount'])}\nإلى: {lbl}؟",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
        try:
            self.mgr.encash_cheque(
                cheque_id=int(ch["Cheque_ID"]),
                target=target,
                cashier_user_id=uid,
                cash_session_id=self.cash_session_id,
            )
            self.refresh_all()
        except Exception as err:
            QMessageBox.warning(self, "خطأ", str(err))

    def _on_reject(self) -> None:
        ch = self._selected_cheque()
        if not ch:
            QMessageBox.information(self, "تنبيه", "اختر شيكاً من الجدول أولاً.")
            return
        if str(ch.get("Status") or "").upper() != "EN_ATTENTE":
            QMessageBox.information(self, "تنبيه", "هذا الشيك تمت معالجته مسبقاً.")
            return
        reason, ok = QInputDialog.getText(self, "رفض الشيك", "سبب الرفض (اختياري):")
        if not ok:
            return
        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
        try:
            self.mgr.reject_cheque(int(ch["Cheque_ID"]), reason=reason, user_id=uid)
            self.refresh_all()
        except Exception as err:
            QMessageBox.warning(self, "خطأ", str(err))
