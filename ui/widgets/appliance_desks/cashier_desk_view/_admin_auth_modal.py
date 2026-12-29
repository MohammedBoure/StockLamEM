# -*- coding: utf-8 -*-
"""Dual-custody supervisor authentication modal for privileged Caisse actions."""

from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from .._theme import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS

class AdminAuthModal(QDialog):
    """Dual-custody supervisor authentication dialog required to authorize a Bon Crédit."""

    def __init__(
        self,
        client_name: str,
        requested_amount: float,
        prior_debt: float = 0.0,
        credit_limit: float = 500000.0,
        data_manager=None,
        parent=None,
        window_title: Optional[str] = None,
        header_title: Optional[str] = None,
        amount_label: Optional[str] = None,
        confirm_text: Optional[str] = None,
        show_credit_limit: bool = True,
    ):
        super().__init__(parent)
        self.resize(480, 410 if show_credit_limit else 360)
        self.setMinimumSize(360, 300)
        self.setStyleSheet("""
            QDialog {
                background-color: #FFFFFF;
                color: #1E293B;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        self.data_manager = data_manager
        self._client_name = client_name
        self._requested_amount = requested_amount
        self._prior_debt = prior_debt
        self._credit_limit = credit_limit
        self._window_title_override = window_title
        self._header_title_override = header_title
        self._amount_label_override = amount_label
        self._confirm_text_override = confirm_text
        self._show_credit_limit = bool(show_credit_limit)
        self.approved = False
        self.admin_user_id = 1
        self.admin_secret = ""
        self._init_ui(client_name, requested_amount, prior_debt, credit_limit)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self, client_name: str, amount: float, prior_debt: float, credit_limit: float) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        header_row = QHBoxLayout()
        header_row.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(get_duotone_icon("shield_admin", 22).pixmap(22, 22))
        header_row.addWidget(ic)
        self.lbl_warn = QLabel()
        self.lbl_warn.setStyleSheet("font-size: 14px; font-weight: 800; color: #0E7471;")
        header_row.addWidget(self.lbl_warn)
        header_row.addStretch()
        layout.addLayout(header_row)

        info_card = QFrame()
        info_card.setObjectName("AdminCreditSummaryCard")
        info_card.setStyleSheet("""
            QFrame#AdminCreditSummaryCard {
                background-color: #F8FAFC;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        info_form = QFormLayout(info_card)
        info_form.setContentsMargins(14, 10, 14, 10)
        info_form.setSpacing(6)
        self.lbl_info_client_cap = QLabel()
        self.lbl_info_client_val = QLabel()
        info_form.addRow(self.lbl_info_client_cap, self.lbl_info_client_val)
        self.lbl_info_credit_cap = QLabel()
        self.lbl_info_credit_val = QLabel()
        info_form.addRow(self.lbl_info_credit_cap, self.lbl_info_credit_val)
        self.lbl_info_limit_cap = QLabel()
        self.lbl_info_limit_val = QLabel()
        info_form.addRow(self.lbl_info_limit_cap, self.lbl_info_limit_val)
        # Hide financial rows (0.00 DA / credit limit) for non-financial Admin prompts (e.g. sound / PC config)
        if not self._show_credit_limit and float(amount or 0.0) == 0.0:
            self.lbl_info_credit_cap.setVisible(False)
            self.lbl_info_credit_val.setVisible(False)
            self.lbl_info_limit_cap.setVisible(False)
            self.lbl_info_limit_val.setVisible(False)
            self.lbl_info_client_cap.setText(tr("desks.caisse.admin_auth.lbl_operation"))
        layout.addWidget(info_card)

        self.lbl_admin_user = QLabel()
        self.lbl_admin_user.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        layout.addWidget(self.lbl_admin_user)
        self.txt_admin_user = QLineEdit("admin")
        self.txt_admin_user.setFixedHeight(36)
        layout.addWidget(self.txt_admin_user)

        self.lbl_admin_pin = QLabel()
        self.lbl_admin_pin.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        layout.addWidget(self.lbl_admin_pin)
        self.txt_pin = QLineEdit()
        self.txt_pin.setFixedHeight(36)
        self.txt_pin.setEchoMode(QLineEdit.Password)
        layout.addWidget(self.txt_pin)

        layout.addStretch()

        btn_box = QHBoxLayout()
        btn_box.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { min-height: 38px; padding: 0 14px; }")
        self.btn_cancel.setFixedHeight(40)
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel)

        self.btn_auth = QPushButton()
        self.btn_auth.setIcon(get_duotone_icon("shield_admin_white", 16))
        self.btn_auth.setIconSize(QSize(16, 16))
        self.btn_auth.setCursor(Qt.PointingHandCursor)
        self.btn_auth.setStyleSheet(PRIMARY_CTA_QSS + "QPushButton { min-height: 38px; padding: 0 16px; }")
        self.btn_auth.setFixedHeight(40)
        self.btn_auth.clicked.connect(self._verify_credentials)
        btn_box.addWidget(self.btn_auth)

        layout.addLayout(btn_box)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(
            self._window_title_override or tr("desks.caisse.admin_auth.window_title")
        )
        self.lbl_warn.setText(
            self._header_title_override or tr("desks.caisse.admin_auth.header_title")
        )
        is_non_financial = (not self._show_credit_limit) and float(self._requested_amount or 0.0) == 0.0
        self.lbl_info_client_cap.setText(
            tr("desks.caisse.admin_auth.lbl_operation")
            if is_non_financial or "إغلاق" in str(self._client_name)
            else tr("desks.caisse.admin_auth.lbl_client")
        )
        self.lbl_info_client_val.setText(f"<b style='font-size:13.5px; color:#0F172A;'>{self._client_name}</b>")
        self.lbl_info_credit_cap.setVisible(not is_non_financial)
        self.lbl_info_credit_val.setVisible(not is_non_financial)
        self.lbl_info_credit_cap.setText(
            self._amount_label_override or tr("desks.caisse.admin_auth.lbl_credit_requested")
        )
        amt_txt = f"{format_money(self._requested_amount)} DA"
        self.lbl_info_credit_val.setText(
            f"<bdi dir='ltr' style='direction:ltr; unicode-bidi:isolate; color:#DC2626; font-size:16px; font-weight:900; font-family:Consolas,Segoe UI,monospace;'>\u2066{amt_txt}\u2069</bdi>"
        )
        show_limit = self._show_credit_limit and not is_non_financial
        self.lbl_info_limit_cap.setVisible(show_limit)
        self.lbl_info_limit_val.setVisible(show_limit)
        self.lbl_info_limit_cap.setText(tr("desks.caisse.admin_auth.lbl_encours_limit"))
        self.lbl_info_limit_val.setText(
            f"<bdi dir='ltr' style='direction:ltr; unicode-bidi:isolate; font-size:13px; font-weight:800; color:#0F172A;'>"
            + tr(
                "desks.caisse.admin_auth.encours_limit_val",
                prior=f"\u2066{format_money(self._prior_debt)}\u2069",
                limit=f"\u2066{format_money(self._credit_limit)}\u2069",
            )
            + "</bdi>"
        )
        self.lbl_admin_user.setText(tr("desks.caisse.admin_auth.lbl_admin_user"))
        self.lbl_admin_pin.setText(tr("desks.caisse.admin_auth.lbl_admin_pin"))
        self.txt_pin.setPlaceholderText(tr("desks.caisse.admin_auth.pin_placeholder"))
        self.btn_cancel.setText(tr("desks.caisse.admin_auth.btn_cancel"))
        self.btn_auth.setText(
            self._confirm_text_override or tr("desks.caisse.admin_auth.btn_auth")
        )

    def _verify_credentials(self) -> None:
        secret = self.txt_pin.text().strip()
        username = self.txt_admin_user.text().strip() or "admin"
        if not secret:
            QMessageBox.warning(
                self,
                tr("desks.caisse.admin_auth.msg_required_title"),
                tr("desks.caisse.admin_auth.msg_required_body"),
            )
            return

        if self.data_manager and hasattr(self.data_manager, "users"):
            user = self.data_manager.users.authenticate(username, secret)
            from ui.navigation_permissions import has_permission
            _role_up = str((user or {}).get("Role") or (user or {}).get("Role_Name") or "").strip().lower()
            _is_admin_role = _role_up in ("admin", "superadmin", "administrator")
            if user and (
                (not self._show_credit_limit and _is_admin_role)
                or has_permission(user, "tab_desk_credit_auth")
                or has_permission(user, "CREDIT_ADMIN_AUTHORIZE")
                or (not self._show_credit_limit and has_permission(user, "tab_desk_dispatch_force_auth"))
            ):
                self.approved = True
                self.admin_user_id = int(user.get("User_ID") or 1)
                self.admin_secret = secret
                self.accept()
                return

        if not self._show_credit_limit:
            denied_msg = (
                "كلمة المرور أو اسم المستخدم غير صحيح، أو الحساب ليس بصلاحية الأدمن."
                if is_rtl()
                else "Identifiants invalides ou compte sans droits Administrateur."
            )
        else:
            denied_msg = tr("desks.caisse.admin_auth.msg_denied_body")
        QMessageBox.critical(
            self,
            tr("desks.caisse.admin_auth.msg_denied_title"),
            denied_msg,
        )
