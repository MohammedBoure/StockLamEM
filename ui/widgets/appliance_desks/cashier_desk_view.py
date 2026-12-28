# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/cashier_desk_view.py
===============================================
Cashier Desk UI (Bureau Caisse & Règlements - مكتب الصندوق).
Implements financial settlements and liquidity safeguards for all Caisse bond flows:
1. Bon C (بيع مباشر): Confirm payment in cash / client wallet and unlock Dispatch.
2. Bon Crédit (أجل): Requires Admin password/PIN override (AdminAuthModal), supports partial advance or full debt.
3. Bon de Livraison (توصيل): Record optional advance payment before dispatch and settle remaining COD balance after delivery.
4. Versement (إيداع مالي): Record real cash deposit into Client Wallet (enters physical Caisse).
5. Bon de Retour (إرجاع): Process product return and credit Versement Virtuel into Client Wallet (0.00 DA cash till drain).
"""

import logging
import os
from decimal import Decimal
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QScroller,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.payment_account_selector import SubAccountPickerRow
from .caisse_recent_bons_hub import CaisseRecentBonsHub, print_bon_directly

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ui.widgets.appliance_desks._theme import (
    AMBER_OUTLINE_QSS,
    BOND_TYPE_BADGES,
    BORDER_CONTROL,
    BORDER_SUBTLE,
    BRAND_TEAL,
    BRAND_TEAL_BORDER,
    BRAND_TEAL_TINT,
    BUREAUX_TABLE_QSS,
    CANVAS_BG,
    CARD_BG,
    CHECKBOX_QSS,
    COMBO_QSS,
    DANGER_OUTLINE_QSS,
    DIALOG_BASE_QSS,
    FILTER_CHIP_QSS,
    INPUT_QSS,
    PRIMARY_CTA_QSS,
    SECONDARY_OUTLINE_QSS,
    SLATE_OUTLINE_QSS,
    SPLITTER_QSS,
    STATUS_DANGER,
    STATUS_DANGER_BG,
    STATUS_DANGER_BORDER,
    STATUS_INFO,
    STATUS_INFO_BG,
    STATUS_INFO_BORDER,
    STATUS_SUCCESS,
    STATUS_SUCCESS_BG,
    STATUS_SUCCESS_BORDER,
    STATUS_WARN,
    STATUS_WARN_BG,
    STATUS_WARN_BORDER,
    SUBTLE_BG,
    TEXT_BODY,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TOUCH_FILTER_CHIP_QSS,
    TOUCH_NUMPAD_ACCENT_BTN_QSS,
    TOUCH_NUMPAD_BTN_QSS,
)
from ui.widgets.appliance_desks.caisse_versement_flow_dialogs import (
    VersementAmountApplyDialog,
    VersementTypeChoiceDialog,
)
from ui.widgets.appliance_desks.order_desk_view import (
    OUTLINE_BTN_STYLE,
    PRIMARY_BTN_STYLE,
    SLATE_OUTLINE_BTN_STYLE,
    TABLE_STYLE,
)

logger = logging.getLogger(__name__)

_BON_SHORT_CODES = {
    "BON_C": "PC",
    "BON_CREDIT": "CR",
    "BON_LIVRAISON": "PL",
    "BON_VERSEMENT": "V",
}

_PAYMENT_METHOD_TOOLTIP_KEYS = {
    "Cash": "desks.caisse.desk.pm_cash_tooltip",
    "BaridiMob": "desks.caisse.desk.pm_baridimob_tooltip",
    "TPE": "desks.caisse.desk.pm_tpe_tooltip",
    "CCP": "desks.caisse.desk.pm_ccp_tooltip",
}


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
        if self._amount_label_override == "العملية" and float(amount or 0.0) == 0.0:
            self.lbl_info_credit_cap.setVisible(False)
            self.lbl_info_credit_val.setVisible(False)
            self.lbl_info_limit_cap.setVisible(False)
            self.lbl_info_limit_val.setVisible(False)
            self.lbl_info_client_cap.setText("العملية :")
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
        is_non_financial = self._amount_label_override == "العملية" and float(self._requested_amount or 0.0) == 0.0
        self.lbl_info_client_cap.setText("العملية :" if is_non_financial or "إغلاق" in str(self._client_name) else tr("desks.caisse.admin_auth.lbl_client"))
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


class BonRetourDialog(QDialog):
    """Dialog to process a Bon de Retour and issue a Versement Virtuel with zero cash drawer impact."""

    def __init__(self, data_manager=None, parent=None):
        super().__init__(parent)
        self.resize(520, 450)
        self.setMinimumSize(360, 340)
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
        self.result_data: Optional[Dict[str, Any]] = None
        self._serial_detected: Optional[Dict[str, str]] = None
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        banner_card = QFrame()
        banner_card.setObjectName("RetourFirewallBanner")
        banner_card.setStyleSheet("""
            QFrame#RetourFirewallBanner {
                background-color: #F8FAFC;
                border: none;
                border-left: 3px solid #0E7471;
                border-radius: 4px;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        b_layout = QVBoxLayout(banner_card)
        b_layout.setContentsMargins(12, 8, 12, 8)
        self.b_title = QLabel()
        self.b_title.setStyleSheet("font-size: 12px; font-weight: 800; color: #0E7471;")
        b_layout.addWidget(self.b_title)
        self.b_desc = QLabel()
        self.b_desc.setWordWrap(True)
        self.b_desc.setStyleSheet("font-size: 11px; color: #64748B;")
        b_layout.addWidget(self.b_desc)
        layout.addWidget(banner_card)

        form = QFormLayout()
        form.setSpacing(10)

        self.lbl_inv_id = QLabel()
        self.spn_inv = QSpinBox()
        self.spn_inv.setFixedHeight(34)
        self.spn_inv.setRange(1, 99999999)
        self.spn_inv.setValue(1)
        form.addRow(self.lbl_inv_id, self.spn_inv)

        self.lbl_client_id = QLabel()
        self.spn_client = QSpinBox()
        self.spn_client.setFixedHeight(34)
        self.spn_client.setRange(1, 99999999)
        self.spn_client.setValue(1)
        form.addRow(self.lbl_client_id, self.spn_client)

        self.lbl_serial = QLabel()
        self.txt_serial = QLineEdit()
        self.txt_serial.setFixedHeight(34)
        self.txt_serial.textChanged.connect(self._on_serial_changed)
        form.addRow(self.lbl_serial, self.txt_serial)

        self.lbl_serial_spacer = QLabel("")
        self.lbl_serial_info = QLabel()
        self.lbl_serial_info.setWordWrap(True)
        self.lbl_serial_info.setStyleSheet("font-size: 11px; color: #64748B;")
        form.addRow(self.lbl_serial_spacer, self.lbl_serial_info)

        self.lbl_condition = QLabel()
        self.cbo_condition = QComboBox()
        self.cbo_condition.setFixedHeight(34)
        self.cbo_condition.addItem("", "LIKE_NEW_RESTOCK")
        self.cbo_condition.addItem("", "DEFECTIVE_NEEDS_SAV")
        self.cbo_condition.addItem("", "SCRAP_TOTAL_LOSS")
        form.addRow(self.lbl_condition, self.cbo_condition)

        self.lbl_credit_val = QLabel()
        self.spn_val = QDoubleSpinBox()
        self.spn_val.setFixedHeight(34)
        self.spn_val.setRange(0.0, 10000000.0)
        self.spn_val.setDecimals(2)
        self.spn_val.setValue(45000.0)
        form.addRow(self.lbl_credit_val, self.spn_val)

        self.lbl_reason = QLabel()
        self.txt_reason = QLineEdit(tr("desks.caisse.bon_retour.default_reason"))
        self.txt_reason.setFixedHeight(34)
        form.addRow(self.lbl_reason, self.txt_reason)

        layout.addLayout(form)
        layout.addStretch()

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { min-height: 38px; padding: 0 14px; }")
        self.btn_cancel.setFixedHeight(40)
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_ok = QPushButton()
        self.btn_ok.setIcon(get_duotone_icon("return_arrow_white", 16))
        self.btn_ok.setIconSize(QSize(16, 16))
        self.btn_ok.setCursor(Qt.PointingHandCursor)
        self.btn_ok.setStyleSheet(PRIMARY_CTA_QSS + "QPushButton { min-height: 38px; padding: 0 16px; }")
        self.btn_ok.setFixedHeight(40)
        self.btn_ok.clicked.connect(self._process_return)
        btn_row.addWidget(self.btn_ok)
        layout.addLayout(btn_row)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.bon_retour.window_title"))
        self.b_title.setText(tr("desks.caisse.bon_retour.banner_title"))
        self.b_desc.setText(tr("desks.caisse.bon_retour.banner_desc"))
        self.lbl_inv_id.setText(tr("desks.caisse.bon_retour.lbl_inv_id"))
        self.lbl_client_id.setText(tr("desks.caisse.bon_retour.lbl_client_id"))
        self.lbl_serial.setText(tr("desks.caisse.bon_retour.lbl_serial"))
        self.txt_serial.setPlaceholderText(tr("desks.caisse.bon_retour.serial_placeholder"))
        if self._serial_detected:
            self.lbl_serial_info.setText(
                tr("desks.caisse.bon_retour.serial_info_detected", **self._serial_detected)
            )
        else:
            self.lbl_serial_info.setText(tr("desks.caisse.bon_retour.serial_info_default"))
        self.lbl_condition.setText(tr("desks.caisse.bon_retour.lbl_condition"))
        self.cbo_condition.setItemText(0, tr("desks.caisse.bon_retour.cond_like_new"))
        self.cbo_condition.setItemText(1, tr("desks.caisse.bon_retour.cond_defective"))
        self.cbo_condition.setItemText(2, tr("desks.caisse.bon_retour.cond_scrap"))
        self.lbl_credit_val.setText(tr("desks.caisse.bon_retour.lbl_credit_val"))
        self.spn_val.setSuffix(tr("desks.caisse.bon_retour.suffix_da"))
        self.lbl_reason.setText(tr("desks.caisse.bon_retour.lbl_reason"))
        self.btn_cancel.setText(tr("desks.caisse.bon_retour.btn_cancel"))
        self.btn_ok.setText(tr("desks.caisse.bon_retour.btn_confirm"))

    def _on_serial_changed(self, text: str) -> None:
        sn = (text or "").strip()
        if len(sn) < 3 or not self.data_manager or not hasattr(self.data_manager, "serials"):
            return
        try:
            details = self.data_manager.serials.get_serial_details(sn)
            if details and isinstance(details, dict):
                inv_id = details.get("Original_Sales_Invoice_ID")
                cid = details.get("Resolved_Client_ID") or details.get("Original_Client_ID")
                price = float(details.get("Selling_Price_TTC") or 0.0)
                if inv_id:
                    self.spn_inv.setValue(int(inv_id))
                if cid:
                    self.spn_client.setValue(int(cid))
                if price > 0:
                    self.spn_val.setValue(price)
                p_name = details.get("Product_Name") or tr("desks.caisse.bon_retour.default_product_name")
                c_name = details.get("Original_Client_Name") or tr(
                    "desks.caisse.bon_retour.default_client_name", id=cid or 1
                )
                inv_no = details.get("Original_Invoice_No") or f"#{inv_id or 1}"
                self._serial_detected = {"product": p_name, "client": c_name, "invoice": inv_no}
                self.lbl_serial_info.setText(
                    tr("desks.caisse.bon_retour.serial_info_detected", **self._serial_detected)
                )
        except Exception as err:
            logger.debug(f"Serial auto-lookup in BonRetourDialog skipped: {err}")

    def _process_return(self) -> None:
        sn = self.txt_serial.text().strip()
        if not sn:
            QMessageBox.warning(
                self,
                tr("desks.caisse.bon_retour.msg_missing_title"),
                tr("desks.caisse.bon_retour.msg_missing_body"),
            )
            return
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str((self._serial_detected or {}).get("client") or f"Client #{self.spn_client.value()}"),
            requested_amount=float(self.spn_val.value()),
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Bon de Retour",
            header_title="Validation Administrateur Requise (Retour Produit & Avoir)",
            amount_label="Valeur de retour :",
            confirm_text="Autoriser le retour",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        authorized_uid = int(getattr(modal, "admin_user_id", None) or 0)
        try:
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                uid = authorized_uid or int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                self.result_data = self.data_manager.bonds.process_bon_retour(
                    original_invoice_id=self.spn_inv.value(),
                    client_id=self.spn_client.value(),
                    received_by_user_id=uid,
                    return_reason=self.txt_reason.text().strip(),
                    returned_serials=[{
                        "serial_number": sn,
                        "inspection_condition": self.cbo_condition.currentData(),
                        "unit_credit_value": Decimal(str(self.spn_val.value())),
                    }],
                    verify_dispatched_on_invoice=False,
                )
            else:
                self.result_data = {
                    "success": True,
                    "return_bond_number": "BR-SIM-001",
                    "credited_virtual_amount": self.spn_val.value(),
                    "physical_till_delta": 0.0,
                }
            self.accept()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.caisse.bon_retour.msg_error_title"), str(err))


class ClientWalletDialog(QDialog):
    """
    Dialog allowing cashiers to view the Versement & Virtual Credit Wallet balance of any client.
    Displays:
    - Versement (Dépôt Espèces en Caisse)
    - Versement Virtuel (Avoirs Retours & SAV)
    - Total Portefeuille Disponible
    - Historique des transactions récentes
    """

    def __init__(self, data_manager=None, parent=None, default_client_id: Optional[int] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.default_client_id = default_client_id
        self.resize(700, 520)
        self.setMinimumSize(500, 380)
        self.setModal(True)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._load_clients()

    def _init_ui(self):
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
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        # Minimalist Header + Client Selector Row (no extra container frames)
        sel_layout = QHBoxLayout()
        sel_layout.setContentsMargins(0, 0, 0, 0)
        sel_layout.setSpacing(10)

        self.lbl_c = QLabel()
        self.lbl_c.setStyleSheet("font-weight: 700; color: #334155; font-size: 12px; border: none; background: transparent;")
        sel_layout.addWidget(self.lbl_c)

        self.cbo_clients = QComboBox()
        self.cbo_clients.setEditable(True)
        self.cbo_clients.setFixedHeight(34)
        self.cbo_clients.setStyleSheet("""
            QComboBox {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 4px;
                padding: 4px 10px;
                font-size: 12px;
                color: #1E293B;
            }
            QComboBox:focus {
                border: 1.5px solid #007572;
            }
            QComboBox::drop-down {
                border: none;
                width: 20px;
            }
        """)
        self.cbo_clients.currentIndexChanged.connect(self._on_client_selection_changed)
        sel_layout.addWidget(self.cbo_clients, 1)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 13))
        self.btn_refresh.setIconSize(QSize(13, 13))
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #007572;
                border: 1px solid #007572;
                font-weight: 700;
                font-size: 11px;
                padding: 0 12px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #E6F4F1; }
        """)
        self.btn_refresh.clicked.connect(self._refresh_client_wallet)
        sel_layout.addWidget(self.btn_refresh)

        layout.addLayout(sel_layout)

        # 3 Clean Scoped Metric KPI Cards (strictly scoped by objectName so QLabel children never get borders)
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(10)

        self.card_real = self._create_kpi_card(
            obj_name="WalletCardReal",
            title="",
            value="0.00 DA",
            accent_color="#007572",
            bg_color="#F0FDFA",
            border_color="#BCE3DC",
        )
        cards_layout.addWidget(self.card_real)

        self.card_virt = self._create_kpi_card(
            obj_name="WalletCardVirt",
            title="",
            value="0.00 DA",
            accent_color="#0284C7",
            bg_color="#F0F9FF",
            border_color="#BAE6FD",
        )
        cards_layout.addWidget(self.card_virt)

        self.card_tot = self._create_kpi_card(
            obj_name="WalletCardTot",
            title="",
            value="0.00 DA",
            accent_color="#0F172A",
            bg_color="#F8FAFC",
            border_color="#CBD5E1",
        )
        cards_layout.addWidget(self.card_tot)

        layout.addLayout(cards_layout)

        self.table_tx = QTableWidget()
        self.table_tx.setColumnCount(5)
        self.table_tx.setStyleSheet(TABLE_STYLE)
        self.table_tx.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_tx.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_tx.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table_tx.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table_tx.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table_tx.verticalHeader().setVisible(False)
        self.table_tx.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table_tx.setAlternatingRowColors(True)
        layout.addWidget(self.table_tx, 1)

        # Bottom close button
        btn_box = QHBoxLayout()
        btn_box.addStretch()

        self.btn_close = QPushButton()
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setFixedHeight(36)
        self.btn_close.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #475569;
                border: 1.5px solid #CBD5E1;
                font-weight: 700;
                font-size: 12px;
                padding: 0 20px;
                border-radius: 5px;
            }
            QPushButton:hover { background-color: #F1F5F9; border-color: #94A3B8; color: #1E293B; }
        """)
        self.btn_close.clicked.connect(self.accept)
        btn_box.addWidget(self.btn_close)
        layout.addLayout(btn_box)

    def _create_kpi_card(self, obj_name, title, value, accent_color, bg_color, border_color):
        card = QFrame()
        card.setObjectName(obj_name)
        card.setStyleSheet(f"""
            QFrame#{obj_name} {{
                background-color: {bg_color};
                border: 1px solid {border_color};
                border-radius: 6px;
            }}
            QFrame#{obj_name} QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        l = QVBoxLayout(card)
        l.setContentsMargins(12, 8, 12, 8)
        l.setSpacing(2)

        lbl_t = QLabel(title)
        lbl_t.setObjectName("lbl_kpi_title")
        lbl_t.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {accent_color}; border: none; background: transparent;")
        l.addWidget(lbl_t)

        lbl_v = QLabel(value)
        lbl_v.setObjectName("lbl_kpi_val")
        lbl_v.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {accent_color}; border: none; background: transparent;")
        l.addWidget(lbl_v)
        return card

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.wallet_dialog.window_title"))
        self.lbl_c.setText(tr("desks.caisse.wallet_dialog.lbl_client"))
        self.btn_refresh.setText(tr("desks.caisse.wallet_dialog.btn_refresh"))
        self.btn_close.setText(tr("desks.caisse.wallet_dialog.btn_close"))
        for card, key in (
            (self.card_real, "desks.caisse.wallet_dialog.card_real_title"),
            (self.card_virt, "desks.caisse.wallet_dialog.card_virt_title"),
            (self.card_tot, "desks.caisse.wallet_dialog.card_tot_title"),
        ):
            lbl_t = card.findChild(QLabel, "lbl_kpi_title")
            if lbl_t:
                lbl_t.setText(tr(key))
        self.table_tx.setHorizontalHeaderLabels([
            tr("desks.caisse.wallet_dialog.col_datetime"),
            tr("desks.caisse.wallet_dialog.col_type"),
            tr("desks.caisse.wallet_dialog.col_amount"),
            tr("desks.caisse.wallet_dialog.col_new_balance"),
            tr("desks.caisse.wallet_dialog.col_notes"),
        ])
        if self.cbo_clients.count() > 0:
            self._refresh_client_wallet()

    def _load_clients(self):
        clients = []
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                if hasattr(self.data_manager.clients, "get_all_clients"):
                    clients = self.data_manager.clients.get_all_clients() or []
                elif hasattr(self.data_manager.clients, "get_all_clients_with_balances"):
                    clients = self.data_manager.clients.get_all_clients_with_balances() or []
            except Exception as e:
                logger.error(f"Error loading clients: {e}")

        if not clients and self.default_client_id:
            clients = [{"Client_ID": self.default_client_id, "Client_Name": f"Client #{self.default_client_id}"}]

        self.cbo_clients.blockSignals(True)
        self.cbo_clients.clear()
        target_index = 0
        for idx, c in enumerate(clients):
            cid = c.get("Client_ID") or c.get("id") or (idx + 1)
            name = c.get("Client_Name") or f"Client #{cid}"
            phone = c.get("Phone") or ""
            disp = f"{name} (ID: {cid})" + (f" - {phone}" if phone else "")
            self.cbo_clients.addItem(disp, cid)
            if self.default_client_id and int(cid) == int(self.default_client_id):
                target_index = idx

        if self.cbo_clients.count() > 0:
            self.cbo_clients.setCurrentIndex(target_index)
        self.cbo_clients.blockSignals(False)

        self._refresh_client_wallet()

    def _on_client_selection_changed(self):
        self._refresh_client_wallet()

    def _refresh_client_wallet(self):
        cid = self.cbo_clients.currentData()
        if not cid:
            return

        wallet_info = {"current_balance": 0.0, "real_deposit_balance": 0.0, "virtual_credit_balance": 0.0}
        txs = []
        if self.data_manager and hasattr(self.data_manager, "bonds"):
            try:
                wallet_info = self.data_manager.bonds.get_client_wallet(int(cid))
                if hasattr(self.data_manager.bonds, "get_client_wallet_transactions"):
                    txs = self.data_manager.bonds.get_client_wallet_transactions(int(cid))
            except Exception as e:
                logger.error(f"Error fetching wallet details for client {cid}: {e}")

        real_val = float(wallet_info.get("real_deposit_balance", 0.0))
        virt_val = float(wallet_info.get("virtual_credit_balance", 0.0))
        tot_val = float(wallet_info.get("current_balance", 0.0))

        lbl_r = self.card_real.findChild(QLabel, "lbl_kpi_val")
        if lbl_r:
            lbl_r.setText(f"{format_money(real_val)} DA")

        lbl_v = self.card_virt.findChild(QLabel, "lbl_kpi_val")
        if lbl_v:
            lbl_v.setText(f"{format_money(virt_val)} DA")

        lbl_t = self.card_tot.findChild(QLabel, "lbl_kpi_val")
        if lbl_t:
            lbl_t.setText(f"{format_money(tot_val)} DA")

        # Populate Transactions Table
        self.table_tx.setRowCount(0)
        type_labels = {
            "REAL_CASH_VERSEMENT": tr("desks.caisse.wallet_dialog.tx_real_cash"),
            "RETURN_VIRTUAL_CREDIT": tr("desks.caisse.wallet_dialog.tx_return_virtual"),
            "SAV_IRREPARABLE_COMPENSATION": tr("desks.caisse.wallet_dialog.tx_sav_comp"),
            "SALES_PURCHASE_DEBIT": tr("desks.caisse.wallet_dialog.tx_sales_debit"),
            "ADMIN_ADJUSTMENT": tr("desks.caisse.wallet_dialog.tx_admin_adj"),
            "CASH_DISBURSEMENT_REFUND": tr("desks.caisse.wallet_dialog.tx_cash_refund"),
        }
        for tx in txs:
            row = self.table_tx.rowCount()
            self.table_tx.insertRow(row)

            dt = str(tx.get("Created_At") or "")[:19]
            self.table_tx.setItem(row, 0, QTableWidgetItem(dt))

            raw_t = str(tx.get("Transaction_Type") or "")
            it_type = QTableWidgetItem(type_labels.get(raw_t, raw_t))
            self.table_tx.setItem(row, 1, it_type)

            amt = float(tx.get("Amount") or 0.0)
            is_credit = raw_t in ("REAL_CASH_VERSEMENT", "RETURN_VIRTUAL_CREDIT", "SAV_IRREPARABLE_COMPENSATION")
            amt_str = f"{'+' if is_credit else '-'} {format_money(amt)} DA"
            it_amt = QTableWidgetItem(amt_str)
            it_amt.setForeground(QColor("#007572" if is_credit else "#DC2626"))
            it_amt.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table_tx.setItem(row, 2, it_amt)

            bal_after = float(tx.get("Balance_After") or 0.0)
            it_bal = QTableWidgetItem(f"{format_money(bal_after)} DA")
            it_bal.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table_tx.setItem(row, 3, it_bal)

            notes = str(tx.get("Transaction_Notes") or "")
            self.table_tx.setItem(row, 4, QTableWidgetItem(notes))


class OrderArticlesDialog(QDialog):
    """Dialogue affichant les détails complets des articles et produits d'un bon de commande."""

    def __init__(
        self,
        order_data: Dict[str, Any],
        parent: Optional[QWidget] = None,
        lines: Optional[List[Dict[str, Any]]] = None,
    ):
        super().__init__(parent)
        self.order_data = order_data or {}
        self.lines = lines if lines is not None else (self.order_data.get("lines") or [])
        self.setMinimumSize(580, 380)
        self.resize(860, 500)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        self.setStyleSheet("""
            QDialog {
                background-color: #F8FAFC;
            }
            QLabel {
                color: #1E293B;
                font-family: 'Segoe UI', -apple-system, sans-serif;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        # Header Info Card
        header_card = QFrame()
        header_card.setObjectName("OrderArticlesHeaderCard")
        header_card.setStyleSheet("""
            QFrame#OrderArticlesHeaderCard {
                background-color: #FFFFFF;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        h_layout = QHBoxLayout(header_card)
        h_layout.setContentsMargins(16, 12, 16, 12)
        h_layout.setSpacing(16)

        # Left Column: Order No, Client, Date
        v_left = QVBoxLayout()
        v_left.setSpacing(4)
        self.lbl_order_no = QLabel()
        self.lbl_order_no.setStyleSheet("font-size: 15px;")
        v_left.addWidget(self.lbl_order_no)

        self.lbl_client = QLabel()
        self.lbl_client.setStyleSheet("font-size: 12px; color: #334155;")
        v_left.addWidget(self.lbl_client)

        date_val = str(self.order_data.get("Order_Date") or "")
        self.lbl_date = QLabel()
        self.lbl_date.setStyleSheet("font-size: 11px; color: #64748B;")
        self.lbl_date.setVisible(bool(date_val))
        v_left.addWidget(self.lbl_date)

        h_layout.addLayout(v_left, 1)

        # Right Column: Type Badge, Total TTC, Status
        v_right = QVBoxLayout()
        v_right.setSpacing(4)
        v_right.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.lbl_total = QLabel()
        self.lbl_total.setStyleSheet("font-size: 16px;")
        self.lbl_total.setAlignment(Qt.AlignRight)
        v_right.addWidget(self.lbl_total)

        self.lbl_type = QLabel()
        self.lbl_type.setStyleSheet("""
            background-color: #E6F4F1;
            color: #0E7471;
            border: 1px solid #99D1C9;
            border-radius: 4px;
            padding: 2px 10px;
            font-size: 11px;
            font-weight: 700;
        """)
        self.lbl_type.setAlignment(Qt.AlignCenter)
        v_right.addWidget(self.lbl_type, 0, Qt.AlignRight)

        h_layout.addLayout(v_right)
        layout.addWidget(header_card)

        # Products Table (with inline 3-source dropdown inside Caisse only)
        self.table = QTableWidget(0, 9)
        self.table.setStyleSheet(TABLE_STYLE)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.horizontalHeader().setFixedHeight(36)
        self.table.setShowGrid(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeToContents)

        self._populate_lines()
        layout.addWidget(self.table, 1)

        # Bottom Bar
        b_row = QHBoxLayout()
        b_row.setSpacing(12)

        self.lbl_summary = QLabel()
        self.lbl_summary.setStyleSheet("font-size: 12px; color: #475569;")
        b_row.addWidget(self.lbl_summary)

        b_row.addStretch()

        self.btn_reprint_bon = QPushButton("🖨️ إعادة طباعة البون المحدّث")
        self.btn_reprint_bon.setCursor(Qt.PointingHandCursor)
        self.btn_reprint_bon.setStyleSheet(
            "QPushButton { background:#1D4ED8; color:white; border:none; border-radius:6px; "
            "padding:7px 14px; font-weight:700; font-size:12px; } "
            "QPushButton:hover { background:#1E40AF; }"
        )
        self.btn_reprint_bon.clicked.connect(self._on_reprint_updated_bon)
        b_row.addWidget(self.btn_reprint_bon)

        self.btn_close = QPushButton()
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setFixedHeight(34)
        self.btn_close.setStyleSheet("""
            QPushButton {
                background-color: #0E7471;
                color: #FFFFFF;
                border: 1px solid #005A57;
                border-radius: 4px;
                padding: 0 20px;
                font-weight: 700;
                font-size: 12px;
            }
            QPushButton:hover { background-color: #005A57; }
        """)
        self.btn_close.clicked.connect(self.accept)
        b_row.addWidget(self.btn_close)

        layout.addLayout(b_row)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        order_no = self.order_data.get("Order_Number") or f"#{self.order_data.get('Order_ID', '')}"
        self.setWindowTitle(tr("desks.caisse.articles_dialog.window_title", order_no=order_no))
        self.lbl_order_no.setText(tr("desks.caisse.articles_dialog.lbl_bon_no", order_no=order_no))

        client_name = self.order_data.get("Client_Name") or tr("desks.caisse.articles_dialog.default_client")
        client_phone = self.order_data.get("Client_Phone") or self.order_data.get("Delivery_Phone") or ""
        phone_txt = tr("desks.caisse.articles_dialog.phone_sep", phone=client_phone) if client_phone else ""
        self.lbl_client.setText(tr("desks.caisse.articles_dialog.lbl_client", client=client_name, phone=phone_txt))

        date_val = str(self.order_data.get("Order_Date") or "")
        if date_val:
            self.lbl_date.setText(tr("desks.caisse.articles_dialog.lbl_date", date=date_val[:16]))

        tot_ttc = float(self.order_data.get("Total_Amount_TTC") or 0.0)
        self.lbl_total.setText(tr("desks.caisse.articles_dialog.lbl_total_ttc", amount=format_money(tot_ttc)))

        btype = self.order_data.get("Bond_Type") or "BON_C"
        self.lbl_type.setText(tr(f"desks.caisse.bond_types.{btype}", default=btype))

        self.table.setHorizontalHeaderLabels([
            tr("desks.caisse.articles_dialog.col_index"),
            tr("desks.caisse.articles_dialog.col_ref"),
            tr("desks.caisse.articles_dialog.col_designation"),
            tr("desks.caisse.articles_dialog.col_brand"),
            tr("desks.caisse.articles_dialog.col_color"),
            tr("desks.caisse.articles_dialog.col_qty"),
            tr("desks.caisse.articles_dialog.col_unit_price"),
            tr("desks.caisse.articles_dialog.col_total_ttc"),
            "المصدر",
        ])

        nb_lines = len(self.lines)
        total_units = sum(int(l.get("Quantity_Ordered") or 0) for l in self.lines)
        self.lbl_summary.setText(
            tr("desks.caisse.articles_dialog.lbl_summary", lines=nb_lines, units=total_units)
        )
        self.btn_close.setText(tr("desks.caisse.articles_dialog.btn_close"))

    def _populate_lines(self) -> None:
        self.table.setRowCount(0)
        for idx, line in enumerate(self.lines, start=1):
            row = self.table.rowCount()
            self.table.insertRow(row)

            # 0: #
            it_idx = QTableWidgetItem(str(idx))
            it_idx.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 0, it_idx)

            # 1: Code / Réf / Code-barres
            bc_val = str(line.get("Barcode") or "").strip()
            m_ref = str(line.get("Primary_Ref") or line.get("Manuf_Cat_No") or "").strip()
            if bc_val and m_ref and bc_val != m_ref:
                ref_val = f"{bc_val}  |  {m_ref}"
            else:
                ref_val = bc_val or m_ref or str(line.get("Product_ID") or "")
            it_ref = QTableWidgetItem(ref_val)
            it_ref.setTextAlignment(Qt.AlignCenter)
            it_ref.setFont(QFont("Consolas", 9, QFont.Bold))
            if bc_val or m_ref:
                it_ref.setToolTip(f"{bc_val or '—'}" + (f" | {m_ref}" if m_ref and m_ref != bc_val else ""))
            self.table.setItem(row, 1, it_ref)

            # 2: Désignation Produit
            p_name = str(
                line.get("Product_Name")
                or tr("desks.caisse.articles_dialog.default_product", id=line.get("Product_ID", ""))
            )
            it_name = QTableWidgetItem(p_name)
            it_name.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.table.setItem(row, 2, it_name)

            # 3: Marque
            it_brand = QTableWidgetItem(str(line.get("Brand_Mark") or "-"))
            it_brand.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 3, it_brand)

            # 4: Couleur
            it_col = QTableWidgetItem(str(line.get("Color_Finish") or line.get("Requested_Color") or "-"))
            it_col.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 4, it_col)

            # 5: Qté
            qty = int(line.get("Quantity_Ordered") or 0)
            it_qty = QTableWidgetItem(str(qty))
            it_qty.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 5, it_qty)

            # 6: Prix Unitaire TTC
            pu = float(line.get("Unit_Price_TTC") or 0.0)
            it_pu = QTableWidgetItem(f"{format_money(pu)} DA")
            it_pu.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 6, it_pu)

            # 7: Total TTC
            ltot = float(line.get("Line_Total_TTC") or (pu * qty))
            it_tot = QTableWidgetItem(f"{format_money(ltot)} DA")
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 7, it_tot)

            # 8: Inline Fulfillment Source selector (TAHER / BOUCHERGA / JIJEL KENIOUA)
            line_id = int(line.get("Line_ID") or 0)
            curr_src = str(line.get("Fulfillment_Source") or "TAHER").strip().upper()
            cmb_src = QComboBox()
            cmb_src.addItem("🏪 محل الطاهير", "TAHER")
            cmb_src.addItem("🏭 مخزن بوشرقة", "ETS_KENIOUA")
            cmb_src.addItem("📍 محل جيجل كنيوة", "JIJEL_CASINO")
            c_idx = cmb_src.findData(curr_src)
            cmb_src.setCurrentIndex(c_idx if c_idx >= 0 else 0)
            self._style_source_combo(cmb_src, curr_src)
            cmb_src.setEnabled(line_id > 0 and int(line.get("Quantity_Dispatched") or 0) == 0)
            cmb_src.currentIndexChanged.connect(
                lambda _i, lid=line_id, cb=cmb_src, ln=line: self._on_line_source_changed(lid, cb, ln)
            )
            self.table.setCellWidget(row, 8, cmb_src)

    @staticmethod
    def _style_source_combo(cb: QComboBox, src_code: str) -> None:
        if src_code == "JIJEL_CASINO":
            bg, fg, bd = "#FEF3C7", "#92400E", "#F59E0B"
        elif src_code == "ETS_KENIOUA":
            bg, fg, bd = "#DBEAFE", "#1E40AF", "#3B82F6"
        else:
            bg, fg, bd = "#CCFBF1", "#0F766E", "#14B8A6"
        cb.setStyleSheet(
            f"QComboBox {{ background:{bg}; color:{fg}; border:1px solid {bd}; "
            f"border-radius:4px; padding:2px 6px; font-weight:700; font-size:11px; }}"
        )

    def _on_line_source_changed(self, line_id: int, cb: QComboBox, line: Dict[str, Any]) -> None:
        new_src = str(cb.currentData() or "TAHER")
        try:
            from database.base.database import Database
            with Database().get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(
                    "SELECT Product_ID, Quantity_Ordered, COALESCE(Quantity_Dispatched, 0) AS disp, "
                    "COALESCE(Fulfillment_Source, 'TAHER') AS old_src "
                    "FROM Sales_Order_Lines_Theoretical WHERE Line_ID = %s FOR UPDATE",
                    (int(line_id),),
                )
                row = cur.fetchone()
                if not row:
                    return
                if int(row["disp"] or 0) > 0:
                    QMessageBox.warning(self, "تغيير المصدر", "لا يمكن تغيير المصدر بعد خروج القطعة فعلياً.")
                    return
                old_src = str(row["old_src"] or "TAHER").upper()
                cur.execute(
                    "UPDATE Sales_Order_Lines_Theoretical SET Fulfillment_Source = %s WHERE Line_ID = %s",
                    (new_src, int(line_id)),
                )
                # Release Taher theoretical reservation if switched away from TAHER
                if old_src == "TAHER" and new_src != "TAHER":
                    rem = max(0, int(row["Quantity_Ordered"] or 0) - int(row["disp"] or 0))
                    if rem > 0:
                        cur.execute(
                            "SELECT Batch_ID, COALESCE(Theoretical_Reserved_Qty, 0) AS rq "
                            "FROM Inventory_Batches WHERE Product_ID = %s AND COALESCE(Theoretical_Reserved_Qty, 0) > 0 "
                            "ORDER BY Batch_ID DESC FOR UPDATE",
                            (int(row["Product_ID"]),),
                        )
                        for b in cur.fetchall() or []:
                            rel = min(rem, int(b["rq"] or 0))
                            if rel > 0:
                                cur.execute(
                                    "UPDATE Inventory_Batches SET Theoretical_Reserved_Qty = GREATEST(0, COALESCE(Theoretical_Reserved_Qty, 0) - %s) WHERE Batch_ID = %s",
                                    (rel, int(b["Batch_ID"])),
                                )
                                rem -= rel
                                if rem <= 0:
                                    break
                conn.commit()
            line["Fulfillment_Source"] = new_src
            self._style_source_combo(cb, new_src)
            self.lbl_summary.setText(f"✅ تم التحديث: {cb.currentText()} — اضغط « إعادة طباعة البون المحدّث »")
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _on_reprint_updated_bon(self) -> None:
        dm = getattr(self.parent(), "data_manager", None) if self.parent() is not None else None
        bon_copy = dict(self.order_data)
        bon_copy["lines"] = list(self.lines)
        bon_copy["items"] = list(self.lines)
        print_bon_directly(dm, bon_copy, parent_widget=self)


def _resolve_active_cash_session_id(data_manager: Any, user_id: Optional[int] = None) -> Optional[int]:
    """Returns the active POS_Cash_Sessions.Cash_Session_ID if open, else None."""
    if data_manager is not None and hasattr(data_manager, "cash_sessions"):
        try:
            sess = data_manager.cash_sessions.get_any_open_session(user_id=user_id)
            if isinstance(sess, dict) and sess.get("Cash_Session_ID"):
                return int(sess["Cash_Session_ID"])
        except Exception:
            pass
    return None


class VersementDialog(QDialog):
    """Dialogue modal d'enregistrement d'un versement espèces client (Caisse physique)."""

    def __init__(
        self,
        data_manager: Any = None,
        default_client_id: Optional[int] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.default_client_id = default_client_id
        self.result_data: Optional[Dict[str, Any]] = None
        self._wallet_info: Dict[str, Any] = {
            "current_balance": 0.0,
            "real_deposit_balance": 0.0,
            "virtual_credit_balance": 0.0,
        }
        self.resize(560, 640)
        self.setMinimumSize(460, 600)
        self._unpaid_bons: List[Dict[str, Any]] = []
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._load_clients()

    def _init_ui(self) -> None:
        self.setStyleSheet("""
            QDialog {
                background-color: #FFFFFF;
                color: #1E293B;
            }
            QLabel {
                border: none;
                background: transparent;
                font-family: 'Segoe UI', -apple-system, sans-serif;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)

        self.lbl_hdr_title = QLabel()
        self.lbl_hdr_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #007572;")
        layout.addWidget(self.lbl_hdr_title)

        # Client Selection Box
        self.lbl_client_title = QLabel()
        self.lbl_client_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        layout.addWidget(self.lbl_client_title)

        self.cbo_client = QComboBox()
        self.cbo_client.setEditable(True)
        self.cbo_client.setFixedHeight(36)
        self.cbo_client.setStyleSheet("""
            QComboBox {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 4px 10px;
                font-size: 12px;
                color: #1E293B;
            }
            QComboBox:focus {
                border-color: #007572;
            }
        """)
        self.cbo_client.currentIndexChanged.connect(self._on_client_changed)
        client_row = QHBoxLayout()
        client_row.setContentsMargins(0, 0, 0, 0)
        client_row.setSpacing(6)
        client_row.addWidget(self.cbo_client, 1)

        self.btn_quick_add_client = QPushButton(
            "➕ زبون جديد" if is_rtl() else "➕ Nouveau client"
        )
        self.btn_quick_add_client.setCursor(Qt.PointingHandCursor)
        self.btn_quick_add_client.setFixedHeight(36)
        self.btn_quick_add_client.setToolTip(
            "إضافة زبون جديد مباشرة دون مغادرة نافذة الإيداع"
            if is_rtl()
            else "Ajouter un nouveau client sans quitter cette fenêtre"
        )
        self.btn_quick_add_client.setStyleSheet(
            "QPushButton { background:#F0FDFA; color:#0F766E; border:1.5px solid #5EEAD4; "
            "border-radius:6px; padding:0 12px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#CCFBF1; border-color:#14B8A6; }"
        )
        self.btn_quick_add_client.clicked.connect(self._open_quick_add_client)
        client_row.addWidget(self.btn_quick_add_client)
        layout.addLayout(client_row)

        self.lbl_no_client_warn = QLabel()
        self.lbl_no_client_warn.setStyleSheet("font-size: 11px; color: #DC2626; font-weight: 600;")
        self.lbl_no_client_warn.setVisible(False)
        layout.addWidget(self.lbl_no_client_warn)

        # Current Client Wallet Balance Card (scoped by objectName)
        self.wallet_card = QFrame()
        self.wallet_card.setObjectName("VersementWalletCard")
        self.wallet_card.setStyleSheet("""
            QFrame#VersementWalletCard {
                background-color: #F0FDFA;
                border: 1px solid #BCE3DC;
                border-radius: 6px;
            }
            QFrame#VersementWalletCard QLabel { border: none; background: transparent; }
        """)
        w_layout = QVBoxLayout(self.wallet_card)
        w_layout.setContentsMargins(12, 8, 12, 8)
        w_layout.setSpacing(2)

        self.lbl_current_bal = QLabel("Solde Portefeuille Actuel : 0.00 DA")
        self.lbl_current_bal.setStyleSheet("font-size: 12px; font-weight: 700; color: #007572;")
        self.lbl_sub_bal = QLabel("Dépôt Espèces : 0.00 DA  |  Avoir Virtuel : 0.00 DA")
        self.lbl_sub_bal.setStyleSheet("font-size: 11px; color: #64748B;")
        w_layout.addWidget(self.lbl_current_bal)
        w_layout.addWidget(self.lbl_sub_bal)
        layout.addWidget(self.wallet_card)

        # Amount Input
        self.lbl_amt_title = QLabel()
        self.lbl_amt_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        layout.addWidget(self.lbl_amt_title)

        self.spin_amount = QDoubleSpinBox()
        self.spin_amount.setRange(1.0, 100000000.0)
        self.spin_amount.setDecimals(2)
        self.spin_amount.setValue(10000.0)
        self.spin_amount.setSingleStep(1000.0)
        self.spin_amount.setFixedHeight(38)
        self.spin_amount.setGroupSeparatorShown(True)
        self.spin_amount.setStyleSheet("""
            QDoubleSpinBox {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 4px 10px;
                font-size: 15px;
                font-weight: 800;
                color: #007572;
            }
            QDoubleSpinBox:focus {
                border-color: #007572;
            }
        """)
        self.spin_amount.valueChanged.connect(self._recalc_projected)
        layout.addWidget(self.spin_amount)

        # Payment Method Selector (Cash / BaridiMob / CIB / CCP / Bank / Chèque)
        lbl_meth = QLabel(
            "طريقة الدفع :" if is_rtl() else "Mode de paiement :"
        )
        lbl_meth.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        layout.addWidget(lbl_meth)

        self.cmb_method = QComboBox()
        self.cmb_method.setFixedHeight(36)
        _icon_map = {
            "cash": "💵",
            "baridimob": "📱",
            "tpe": "💳",
            "cib": "💳",
            "ccp": "📮",
            "bank": "🏦",
            "cheque": "🧾",
        }
        _loaded_treasury = False
        try:
            db_obj = getattr(self.data_manager, "db", None) if self.data_manager else None
            if db_obj and hasattr(db_obj, "get_db_connection"):
                with db_obj.get_db_connection() as _conn:
                    _cur = _conn.cursor(dictionary=True)
                    _cur.execute(
                        "SELECT Account_Code, Account_Type, Account_Name "
                        "FROM treasury_accounts WHERE Is_Active = 1 "
                        "ORDER BY Sort_Order ASC, Account_ID ASC"
                    )
                    _accs = _cur.fetchall() or []
                    _cur.close()
                for _a in _accs:
                    _atype = str(_a.get("Account_Type") or _a.get("Account_Code") or "").strip().lower()
                    _aname = str(_a.get("Account_Name") or _a.get("Account_Code") or "").strip()
                    _acode = str(_a.get("Account_Code") or _aname).strip()
                    _ico = _icon_map.get(_atype, "💳")
                    _val = "CASH" if _atype == "cash" else _aname
                    if _aname:
                        self.cmb_method.addItem(f"{_ico} {_aname}", _val)
                _loaded_treasury = self.cmb_method.count() > 0
        except Exception:
            _loaded_treasury = False
        if not _loaded_treasury:
            for _lbl, _code in (
                ("💵 Cash (Espèces)", "CASH"),
                ("📱 BaridiMob", "BaridiMob"),
                ("💳 TPE", "TPE"),
                ("📮 CCP", "CCP"),
            ):
                self.cmb_method.addItem(_lbl, _code)
        self.cmb_method.setStyleSheet(
            "QComboBox { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:6px; "
            "padding:0 10px; font-size:12.5px; font-weight:700; color:#0F172A; }"
            "QComboBox:focus { border-color:#007572; }"
        )
        layout.addWidget(self.cmb_method)

        # Single unified allocation choice: Keep in Portefeuille OR allocate to an unpaid Bon
        alloc_card = QFrame()
        alloc_card.setObjectName("VersementAllocCard")
        alloc_card.setMinimumHeight(76)
        alloc_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        alloc_card.setStyleSheet("""
            QFrame#VersementAllocCard {
                background-color: #F8FAFC;
                border: 1.5px solid #CBD5E1;
                border-radius: 7px;
            }
            QFrame#VersementAllocCard QLabel { border: none; background: transparent; }
        """)
        al_lay = QVBoxLayout(alloc_card)
        al_lay.setContentsMargins(10, 8, 10, 10)
        al_lay.setSpacing(6)

        lbl_alloc = QLabel(
            "أين يذهب المبلغ؟" if is_rtl() else "Affectation du versement :"
        )
        lbl_alloc.setStyleSheet("font-size: 12px; font-weight: 800; color: #0F172A;")
        al_lay.addWidget(lbl_alloc)

        self.cmb_alloc_bon = QComboBox()
        self.cmb_alloc_bon.setFixedHeight(36)
        self.cmb_alloc_bon.setStyleSheet(
            "QComboBox { background:#FFFFFF; border:1.5px solid #94A3B8; border-radius:6px; "
            "padding:0 10px; font-size:12px; font-weight:700; color:#0F172A; }"
            "QComboBox:focus { border-color:#007572; }"
        )
        self.cmb_alloc_bon.currentIndexChanged.connect(self._recalc_projected)
        al_lay.addWidget(self.cmb_alloc_bon)
        layout.addWidget(alloc_card)

        # Notes / Reference (optional compact field)
        self.lbl_notes_title = QLabel()
        self.lbl_notes_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        layout.addWidget(self.lbl_notes_title)

        self.txt_notes = QLineEdit(tr("desks.caisse.versement_dialog.default_notes"))
        self.txt_notes.setFixedHeight(34)
        self.txt_notes.setStyleSheet("""
            QLineEdit {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 4px 10px;
                font-size: 12px;
                color: #1E293B;
            }
            QLineEdit:focus {
                border-color: #007572;
            }
        """)
        layout.addWidget(self.txt_notes)

        # Projected Balance Preview
        self.lbl_projected = QLabel("Nouveau solde portefeuille après versement : 10 000.00 DA")
        self.lbl_projected.setStyleSheet("""
            font-size: 12px;
            font-weight: 700;
            color: #0F766E;
            padding: 4px 0;
        """)
        layout.addWidget(self.lbl_projected)

        self.chk_print_receipt = QCheckBox(
            "🖨️ طباعة وصل الفيرسمون تلقائياً بعد الحفظ"
            if is_rtl()
            else "🖨️ Imprimer le reçu de versement après validation"
        )
        self.chk_print_receipt.setChecked(True)
        self.chk_print_receipt.setCursor(Qt.PointingHandCursor)
        self.chk_print_receipt.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #334155;")
        layout.addWidget(self.chk_print_receipt)

        layout.addStretch()

        # Action Buttons
        btn_box = QHBoxLayout()
        btn_box.setSpacing(10)

        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(40)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #64748B;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                font-weight: 700;
                font-size: 12px;
                padding: 0 16px;
            }
            QPushButton:hover { background-color: #F1F5F9; }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel)

        self.btn_confirm = QPushButton()
        self.btn_confirm.setFixedHeight(40)
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet("""
            QPushButton {
                background-color: #007572;
                color: #FFFFFF;
                border: none;
                border-radius: 5px;
                font-weight: 800;
                font-size: 13px;
                padding: 0 20px;
            }
            QPushButton:hover { background-color: #005F5C; }
            QPushButton:disabled { background-color: #CBD5E1; color: #94A3B8; }
        """)
        self.btn_confirm.clicked.connect(self._on_confirm_versement)
        btn_box.addWidget(self.btn_confirm, 1)

        layout.addLayout(btn_box)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.versement_dialog.window_title"))
        self.lbl_hdr_title.setText(tr("desks.caisse.versement_dialog.header_title"))
        self.lbl_client_title.setText(tr("desks.caisse.versement_dialog.lbl_client"))
        self.lbl_no_client_warn.setText(tr("desks.caisse.versement_dialog.lbl_no_client_warn"))
        self.lbl_amt_title.setText(tr("desks.caisse.versement_dialog.lbl_amount"))
        self.spin_amount.setSuffix(tr("desks.caisse.versement_dialog.suffix_da"))
        self.lbl_notes_title.setText(tr("desks.caisse.versement_dialog.lbl_notes"))
        self.btn_cancel.setText(tr("desks.caisse.versement_dialog.btn_cancel"))
        self.btn_confirm.setText(tr("desks.caisse.versement_dialog.btn_confirm"))
        cur_tot = float(self._wallet_info.get("current_balance") or 0.0)
        cur_real = float(self._wallet_info.get("real_deposit_balance") or 0.0)
        cur_virt = float(self._wallet_info.get("virtual_credit_balance") or 0.0)
        self.lbl_current_bal.setText(
            tr("desks.caisse.versement_dialog.lbl_current_bal", amount=format_money(cur_tot))
        )
        self.lbl_sub_bal.setText(
            tr(
                "desks.caisse.versement_dialog.lbl_sub_bal",
                real=format_money(cur_real),
                virt=format_money(cur_virt),
            )
        )
        self._recalc_projected()

    def _load_clients(self) -> None:
        clients = []
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                if hasattr(self.data_manager.clients, "get_all_clients"):
                    clients = self.data_manager.clients.get_all_clients() or []
                elif hasattr(self.data_manager.clients, "get_all_clients_with_balances"):
                    clients = self.data_manager.clients.get_all_clients_with_balances() or []
            except Exception as err:
                logger.error(f"Error loading clients for versement: {err}")

        self.cbo_client.blockSignals(True)
        self.cbo_client.clear()

        if not clients:
            self.lbl_no_client_warn.setVisible(True)
            self.btn_confirm.setEnabled(False)
            self.cbo_client.blockSignals(False)
            return

        self.lbl_no_client_warn.setVisible(False)
        self.btn_confirm.setEnabled(True)

        target_idx = 0
        added_idx = 0
        for c in clients:
            cid = c.get("Client_ID") or c.get("id")
            if cid is None:
                continue
            name = str(c.get("Client_Name") or f"Client #{cid}")
            _nlow = name.strip().lower()
            if any(tok in _nlow for tok in ("comptoir", "passager", "عابر")):
                continue
            phone = c.get("Phone") or c.get("Phone_Number") or ""
            disp = f"{name} (ID: {cid})" + (f" - {phone}" if phone else "")
            self.cbo_client.addItem(disp, int(cid))
            if self.default_client_id and int(cid) == int(self.default_client_id):
                target_idx = added_idx
            added_idx += 1

        if added_idx == 0:
            self.lbl_no_client_warn.setVisible(True)
            self.btn_confirm.setEnabled(False)

        completer = QCompleter(self.cbo_client.model(), self.cbo_client)
        completer.setFilterMode(Qt.MatchContains)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.cbo_client.setCompleter(completer)

        if self.cbo_client.count() > 0:
            self.cbo_client.setCurrentIndex(target_idx)
        self.cbo_client.blockSignals(False)

        self._on_client_changed()

    def _open_quick_add_client(self) -> None:
        from .quick_client_dialog import QuickClientDialog
        dlg = QuickClientDialog(data_manager=self.data_manager, parent=self)
        if dlg.exec() == QDialog.Accepted and getattr(dlg, "created_client", None):
            new_cid = int(dlg.created_client.get("Client_ID") or 0)
            self._load_clients()
            if new_cid > 0:
                idx = self.cbo_client.findData(new_cid)
                if idx >= 0:
                    self.cbo_client.setCurrentIndex(idx)
                    self._on_client_changed()

    def _on_client_changed(self) -> None:
        cid = self.cbo_client.currentData()
        if not cid:
            self._wallet_info = {"current_balance": 0.0, "real_deposit_balance": 0.0, "virtual_credit_balance": 0.0}
            self.lbl_current_bal.setText(
                tr("desks.caisse.versement_dialog.lbl_current_bal", amount=format_money(0.0))
            )
            self.lbl_sub_bal.setText(
                tr(
                    "desks.caisse.versement_dialog.lbl_sub_bal",
                    real=format_money(0.0),
                    virt=format_money(0.0),
                )
            )
            self._recalc_projected()
            return

        if self.data_manager and hasattr(self.data_manager, "bonds"):
            try:
                self._wallet_info = self.data_manager.bonds.get_client_wallet(int(cid)) or {}
            except Exception as err:
                logger.error(f"Error fetching wallet for client #{cid}: {err}")
                self._wallet_info = {"current_balance": 0.0, "real_deposit_balance": 0.0, "virtual_credit_balance": 0.0}

        cur_tot = float(self._wallet_info.get("current_balance") or 0.0)
        cur_real = float(self._wallet_info.get("real_deposit_balance") or 0.0)
        cur_virt = float(self._wallet_info.get("virtual_credit_balance") or 0.0)

        self.lbl_current_bal.setText(
            tr("desks.caisse.versement_dialog.lbl_current_bal", amount=format_money(cur_tot))
        )
        self.lbl_sub_bal.setText(
            tr(
                "desks.caisse.versement_dialog.lbl_sub_bal",
                real=format_money(cur_real),
                virt=format_money(cur_virt),
            )
        )
        self._load_unpaid_bons_for_client(int(cid))
        self._recalc_projected()

    def _load_unpaid_bons_for_client(self, client_id: int) -> None:
        self._unpaid_bons = []
        if not hasattr(self, "cmb_alloc_bon"):
            return
        self.cmb_alloc_bon.blockSignals(True)
        self.cmb_alloc_bon.clear()
        self.cmb_alloc_bon.addItem(
            "💼 يبقى في Portefeuille (رصيد حر)"
            if is_rtl()
            else "💼 Garder dans le Portefeuille (solde libre)",
            None,
        )
        try:
            if self.data_manager and hasattr(self.data_manager, "bonds") and hasattr(self.data_manager.bonds, "get_caisse_recent_bons"):
                all_b = self.data_manager.bonds.get_caisse_recent_bons(limit=200) or []
                for b in all_b:
                    if int(b.get("Client_ID") or 0) != int(client_id):
                        continue
                    rem = float(b.get("Amount_Remaining_Credit") or 0.0)
                    st = str(b.get("Status") or "").upper()
                    if st == "CANCELLED" or rem <= 0.01:
                        continue
                    self._unpaid_bons.append(b)
                    b_num = str(b.get("Order_Number") or f"#{b.get('Order_ID')}")
                    self.cmb_alloc_bon.addItem(
                        f"🧾 {b_num}  •  Reste : {format_money(rem)} DA",
                        int(b.get("Order_ID") or 0),
                    )
        except Exception as err:
            logger.debug(f"Could not load client unpaid bons: {err}")
        self.cmb_alloc_bon.blockSignals(False)

    def _recalc_projected(self) -> None:
        amt = float(self.spin_amount.value())
        cur_tot = float(self._wallet_info.get("current_balance") or 0.0)
        sel_oid = self.cmb_alloc_bon.currentData() if hasattr(self, "cmb_alloc_bon") else None
        if sel_oid:
            bon = next((b for b in self._unpaid_bons if int(b.get("Order_ID") or 0) == int(sel_oid)), None)
            if bon is not None:
                rem = max(0.0, float(bon.get("Amount_Remaining_Credit") or 0.0))
                b_num = str(bon.get("Order_Number") or f"#{sel_oid}")
                pay_to_bon = min(amt, rem)
                surplus = max(0.0, amt - rem)
                if is_rtl():
                    self.lbl_projected.setText(
                        f"✅ {format_money(pay_to_bon)} DA تُسدّد {b_num}  •  {format_money(surplus)} DA تبقى في Portefeuille"
                    )
                else:
                    self.lbl_projected.setText(
                        f"✅ {format_money(pay_to_bon)} DA affectés à {b_num}  •  {format_money(surplus)} DA en Portefeuille"
                    )
                return
        proj = cur_tot + amt
        self.lbl_projected.setText(
            tr("desks.caisse.versement_dialog.lbl_projected", amount=format_money(proj))
        )

    def _on_confirm_versement(self) -> None:
        cid = self.cbo_client.currentData()
        if not cid:
            QMessageBox.warning(
                self,
                tr("desks.caisse.versement_dialog.msg_client_req_title"),
                tr("desks.caisse.versement_dialog.msg_client_req_body"),
            )
            return

        _sel_txt = str(self.cbo_client.currentText() or "").strip().lower()
        if any(tok in _sel_txt for tok in ("comptoir", "passager", "عابر")):
            QMessageBox.warning(
                self,
                "ممنوع للزبون العابر" if is_rtl() else "Interdit pour Client Comptoir",
                "لا يمكن تسجيل فيرسمون أو رصيد Portefeuille للزبون العابر (Client Comptoir).\nيرجى اختيار زبون مسجّل أو إضافة زبون جديد."
                if is_rtl()
                else "Impossible d'enregistrer un Versement ou un solde Portefeuille pour le Client Comptoir.\nVeuillez sélectionner ou ajouter un client identifié.",
            )
            return

        amt = Decimal(str(self.spin_amount.value())).quantize(Decimal("0.01"))
        if amt <= Decimal("0.00"):
            QMessageBox.warning(
                self,
                tr("desks.caisse.versement_dialog.msg_invalid_amt_title"),
                tr("desks.caisse.versement_dialog.msg_invalid_amt_body"),
            )
            return

        notes = self.txt_notes.text().strip() or tr("desks.caisse.versement_dialog.default_notes")

        pay_method = str(self.cmb_method.currentData() or "CASH") if hasattr(self, "cmb_method") else "CASH"
        try:
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                res = self.data_manager.bonds.record_real_versement(
                    client_id=int(cid),
                    amount_cash=amt,
                    cashier_user_id=uid,
                    cash_session_id=_resolve_active_cash_session_id(self.data_manager, uid),
                    notes=notes,
                    payment_method=pay_method,
                )
                sel_oid = self.cmb_alloc_bon.currentData() if hasattr(self, "cmb_alloc_bon") else None
                if sel_oid and hasattr(self.data_manager.bonds, "add_payment_to_bon"):
                    bon = next((b for b in self._unpaid_bons if int(b.get("Order_ID") or 0) == int(sel_oid)), None)
                    rem_dec = Decimal(str((bon or {}).get("Amount_Remaining_Credit") or amt)).quantize(Decimal("0.01"))
                    alloc_amt = min(amt, rem_dec) if rem_dec > Decimal("0.00") else amt
                    if alloc_amt > Decimal("0.00"):
                        self.data_manager.bonds.add_payment_to_bon(
                            order_id=int(sel_oid),
                            amount=alloc_amt,
                            payment_method=pay_method,
                            notes=f"[Portefeuille] {notes}",
                            user_id=uid,
                            cash_session_id=_resolve_active_cash_session_id(self.data_manager, uid),
                        )
                        res["allocated_order_id"] = int(sel_oid)
                        res["allocated_amount"] = float(alloc_amt)
                try:
                    from database.money_audit_manager import log_money_event
                    log_money_event(
                        "VERSEMENT",
                        f"إيداع محفظة زبون ({self.cmb_method.currentText() if hasattr(self, 'cmb_method') else pay_method})",
                        severity="INFO",
                        ref_doc=f"CLIENT#{cid}",
                        client_or_entity=self.cbo_client.currentText(),
                        amount_after=float(amt),
                        details=notes,
                        user_id=uid,
                    )
                except Exception:
                    pass
            else:
                cur_tot = float(self._wallet_info.get("current_balance") or 0.0)
                res = {
                    "success": True,
                    "client_id": int(cid),
                    "deposit_amount": float(amt),
                    "new_wallet_balance": cur_tot + float(amt),
                }

            if hasattr(self, "chk_print_receipt") and self.chk_print_receipt.isChecked():
                try:
                    from .versement_receipt_pdf import export_versement_receipt_pdf
                    sel_oid = res.get("allocated_order_id")
                    alloc_num = ""
                    if sel_oid:
                        bon = next((b for b in self._unpaid_bons if int(b.get("Order_ID") or 0) == int(sel_oid)), None)
                        alloc_num = str((bon or {}).get("Order_Number") or f"#{sel_oid}")
                    prev_bal = float(self._wallet_info.get("current_balance") or 0.0)
                    new_bal = float(res.get("new_wallet_balance") or (prev_bal + float(amt)))
                    export_versement_receipt_pdf(
                        client_name=self.cbo_client.currentText(),
                        client_id=int(cid),
                        amount=float(amt),
                        payment_method=pay_method,
                        prev_balance=prev_bal,
                        new_balance=new_bal,
                        notes=notes,
                        allocated_order_num=alloc_num,
                        allocated_amount=float(res.get("allocated_amount") or 0.0),
                        open_after=True,
                    )
                except Exception as pr_err:
                    logger.warning(f"Versement receipt PDF failed: {pr_err}")

            self.result_data = res
            self.accept()
        except Exception as err:
            logger.error(f"Error in versement dialog: {err}")
            QMessageBox.critical(self, tr("desks.caisse.versement_dialog.msg_error_title"), str(err))


class CashierDeskWidget(QWidget):
    """Cashier Desk (Caisse) console handling all Bond financial settlements, POS checkout UX, and Wallet operations."""

    orderSettled = Signal(str, str)
    queueUpdated = Signal()

    def __init__(self, data_manager=None, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self._orders_queue: List[Dict[str, Any]] = []
        self._selected_order: Optional[Dict[str, Any]] = None
        self._target_bond_type: Optional[str] = None
        self._active_type_filter: str = "ALL"
        self._current_remaining_due: float = 0.0
        self._remaining_after_payment: float = 0.0
        self._selected_payment_method: str = "Cash"
        self._custom_wallet_source: Optional[str] = None
        self._custom_wallet_amount: float = 0.0
        self.payment_method_buttons: Dict[str, QPushButton] = {}
        self.bon_mode_buttons: Dict[str, QPushButton] = {}
        self._wallet_info: Dict[str, Any] = {
            "current_balance": 0.0,
            "real_deposit_balance": 0.0,
            "virtual_credit_balance": 0.0,
        }
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_queue()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.refresh_accounts()
        QTimer.singleShot(0, self.focus_scan_input)

    def focus_scan_input(self) -> None:
        """Places keyboard focus on the barcode/bon scan field for rapid POS operation."""
        if hasattr(self, "txt_scan_bon") and self.txt_scan_bon is not None:
            self.txt_scan_bon.setFocus()
            if self.txt_scan_bon.text():
                self.txt_scan_bon.selectAll()

    def _can_do(self, perm_key: str) -> bool:
        """Check if current user has permission; defaults to True if user not set (dev/test)."""
        user = getattr(self.data_manager, "current_user", None)
        if not user:
            return True
        from ui.navigation_permissions import has_permission
        return has_permission(user, perm_key)

    def _init_ui(self) -> None:
        self.setObjectName("CashierDeskRoot")
        self.setStyleSheet(
            f"QWidget#CashierDeskRoot {{ background-color: {CANVAS_BG}; }}\n{CHECKBOX_QSS}"
        )

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(6, 4, 6, 6)
        root_layout.setSpacing(6)

        # Top Mode Switcher Row 1: Encaissement | Bons récents | Caisse + Dépôt Client
        mode_top_wrap = QVBoxLayout()
        mode_top_wrap.setContentsMargins(0, 0, 0, 0)
        mode_top_wrap.setSpacing(4)

        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(2, 0, 2, 0)
        mode_row.setSpacing(6)

        mode_track = QFrame()
        mode_track.setObjectName("CaisseModeTrack")
        mode_track.setStyleSheet("""
            QFrame#CaisseModeTrack {
                background-color: #F1F5F9;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
        """)
        mt_lay = QHBoxLayout(mode_track)
        mt_lay.setContentsMargins(3, 2, 3, 2)
        mt_lay.setSpacing(4)

        mode_btn_qss = """
            QPushButton#CaisseModeBtn {
                background-color: transparent;
                color: #475569;
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#CaisseModeBtn:hover:!checked {
                background-color: #E2E8F0;
                color: #0F172A;
            }
            QPushButton#CaisseModeBtn:checked {
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1px solid #CBD5E1;
            }
        """

        self._caisse_mode_group = QButtonGroup(self)
        self._caisse_mode_group.setExclusive(True)

        from ui.icons import get_colored_tile_icon
        self.btn_mode_queue = QPushButton()
        self.btn_mode_queue.setObjectName("CaisseModeBtn")
        self.btn_mode_queue.setIcon(get_colored_tile_icon("payment_white", bg_hex="#059669", size=64, fg_hex="#FFFFFF"))
        self.btn_mode_queue.setIconSize(QSize(18, 18))
        self.btn_mode_queue.setCheckable(True)
        self.btn_mode_queue.setChecked(True)
        self.btn_mode_queue.setCursor(Qt.PointingHandCursor)
        self.btn_mode_queue.setFixedHeight(30)
        self.btn_mode_queue.setStyleSheet(
            "QPushButton#CaisseModeBtn { background:transparent; color:#334155; border:1.5px solid transparent; "
            "border-radius:6px; padding:0 10px; font-size:12px; font-weight:800; }"
            "QPushButton#CaisseModeBtn:hover:!checked { background:#ECFDF5; color:#047857; border-color:#A7F3D0; }"
            "QPushButton#CaisseModeBtn:checked { background:#FFFFFF; color:#047857; border:1.5px solid #059669; }"
        )

        self.btn_mode_recent = QPushButton()
        self.btn_mode_recent.setObjectName("CaisseModeBtn")
        self.btn_mode_recent.setIcon(get_colored_tile_icon("print", bg_hex="#2563EB", size=64, fg_hex="#FFFFFF"))
        self.btn_mode_recent.setIconSize(QSize(18, 18))
        self.btn_mode_recent.setCheckable(True)
        self.btn_mode_recent.setCursor(Qt.PointingHandCursor)
        self.btn_mode_recent.setFixedHeight(30)
        self.btn_mode_recent.setStyleSheet(
            "QPushButton#CaisseModeBtn { background:transparent; color:#334155; border:1.5px solid transparent; "
            "border-radius:6px; padding:0 10px; font-size:12px; font-weight:800; }"
            "QPushButton#CaisseModeBtn:hover:!checked { background:#EFF6FF; color:#1D4ED8; border-color:#BFDBFE; }"
            "QPushButton#CaisseModeBtn:checked { background:#FFFFFF; color:#1D4ED8; border:1.5px solid #2563EB; }"
        )

        self.btn_mode_caisse_status = QPushButton()
        self.btn_mode_caisse_status.setObjectName("CaisseModeBtn")
        self.btn_mode_caisse_status.setIcon(get_colored_tile_icon("kpi_wallet", bg_hex="#7C3AED", size=64, fg_hex="#FFFFFF"))
        self.btn_mode_caisse_status.setIconSize(QSize(18, 18))
        self.btn_mode_caisse_status.setCheckable(True)
        self.btn_mode_caisse_status.setCursor(Qt.PointingHandCursor)
        self.btn_mode_caisse_status.setFixedHeight(30)
        self.btn_mode_caisse_status.setStyleSheet(
            "QPushButton#CaisseModeBtn { background:transparent; color:#334155; border:1.5px solid transparent; "
            "border-radius:6px; padding:0 10px; font-size:12px; font-weight:800; }"
            "QPushButton#CaisseModeBtn:hover:!checked { background:#F5F3FF; color:#6D28D9; border-color:#DDD6FE; }"
            "QPushButton#CaisseModeBtn:checked { background:#FFFFFF; color:#6D28D9; border:1.5px solid #7C3AED; }"
        )

        self._caisse_mode_group.addButton(self.btn_mode_queue, 0)
        self._caisse_mode_group.addButton(self.btn_mode_recent, 1)
        self._caisse_mode_group.addButton(self.btn_mode_caisse_status, 2)
        self._caisse_mode_group.idClicked.connect(self._on_caisse_mode_changed)

        mt_lay.addWidget(self.btn_mode_queue)
        mt_lay.addWidget(self.btn_mode_recent)
        mt_lay.addWidget(self.btn_mode_caisse_status)
        mode_row.addWidget(mode_track)
        mode_row.addStretch(1)

        # Row 2: Compact bilingual action toolbar (never crushes the mode tabs on 1366x705 / 1024x768)
        actions_row = FlowLayout(margin=2, h_spacing=6, v_spacing=4)

        self.btn_route_planner_caisse = QPushButton(
            "🗺️ جولات السائقين" if is_rtl() else "🗺️ Tournées"
        )
        self.btn_route_planner_caisse.setObjectName("BtnCaisseRoutePlanner")
        self.btn_route_planner_caisse.setCursor(Qt.PointingHandCursor)
        self.btn_route_planner_caisse.setFixedHeight(28)
        self.btn_route_planner_caisse.setStyleSheet("""
            QPushButton#BtnCaisseRoutePlanner {
                background-color: #F0FDFA;
                color: #0F766E;
                border: 1px solid #5EEAD4;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
                font-weight: 800;
            }
            QPushButton#BtnCaisseRoutePlanner:hover {
                background-color: #CCFBF1;
                border-color: #0F766E;
            }
        """)
        self.btn_route_planner_caisse.clicked.connect(self._open_route_planner_from_caisse)
        actions_row.addWidget(self.btn_route_planner_caisse)

        _cur_role = str(
            ((getattr(self.data_manager, "current_user", None) or {}).get("Role"))
            or ((getattr(self, "current_user", None) or {}).get("Role"))
            or ""
        ).strip().lower()

        self.btn_warehouse_tasks_caisse = QPushButton(
            "📋 مهام المخزن" if is_rtl() else "📋 Tâches dépôt",
            self,
        )
        self.btn_warehouse_tasks_caisse.setCursor(Qt.PointingHandCursor)
        self.btn_warehouse_tasks_caisse.setFixedHeight(28)
        self.btn_warehouse_tasks_caisse.setStyleSheet("""
            QPushButton {
                background-color: #FFFBEB;
                color: #92400E;
                border: 1px solid #FCD34D;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
                font-weight: 800;
            }
            QPushButton:hover { background-color: #FEF3C7; }
        """)
        self.btn_warehouse_tasks_caisse.clicked.connect(self._open_warehouse_tasks_from_caisse)
        actions_row.addWidget(self.btn_warehouse_tasks_caisse)
        self.btn_warehouse_tasks_caisse.setVisible(
            _cur_role in ("admin", "superadmin", "administrator", "manager", "")
        )

        self.btn_wh_slip_caisse = QPushButton(
            "📝 وصل جلب سلعة" if is_rtl() else "📝 Bon dépôt",
            self,
        )
        self.btn_wh_slip_caisse.setCursor(Qt.PointingHandCursor)
        self.btn_wh_slip_caisse.setFixedHeight(28)
        self.btn_wh_slip_caisse.setToolTip(
            "طباعة وصل شكلي لجلب سلعة من ETS Kenioua أو Magasin Jijel عبر سائق معتمد (🛡️) — لا يلمس الستوك"
            if is_rtl()
            else "Bons de transfert / retrait dépôt (sans impact stock)"
        )
        self.btn_wh_slip_caisse.setStyleSheet("""
            QPushButton {
                background-color: #EFF6FF;
                color: #1D4ED8;
                border: 1px solid #93C5FD;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
                font-weight: 800;
            }
            QPushButton:hover { background-color: #DBEAFE; }
        """)
        def _refresh_wh_slip_badge(force: bool = False):
            if not force and not self.isVisible():
                return
            try:
                from database.warehouse_slip_manager import count_pending_slips
                db_obj = getattr(self.data_manager, "db", None) if self.data_manager else None
                cnt = int(count_pending_slips(db=db_obj) or 0)
                if cnt > 0:
                    self.btn_wh_slip_caisse.setText(
                        f"🔴 وصولات المخزن ({cnt} لم تدخل)"
                        if is_rtl()
                        else f"🔴 Dépôt ({cnt} en attente)"
                    )
                    self.btn_wh_slip_caisse.setStyleSheet("""
                        QPushButton {
                            background-color: #FEE2E2;
                            color: #991B1B;
                            border: 1px solid #F87171;
                            border-radius: 6px;
                            padding: 0 10px;
                            font-size: 11.5px;
                            font-weight: 800;
                        }
                        QPushButton:hover { background-color: #FECACA; }
                    """)
                else:
                    self.btn_wh_slip_caisse.setText(
                        "🟢 وصولات المخزن (الكل دخل)"
                        if is_rtl()
                        else "🟢 Dépôt (OK)"
                    )
                    self.btn_wh_slip_caisse.setStyleSheet("""
                        QPushButton {
                            background-color: #DCFCE7;
                            color: #065F46;
                            border: 1px solid #4ADE80;
                            border-radius: 6px;
                            padding: 0 10px;
                            font-size: 11.5px;
                            font-weight: 800;
                        }
                        QPushButton:hover { background-color: #BBF7D0; }
                    """)
            except Exception:
                pass
        self._refresh_wh_slip_badge = _refresh_wh_slip_badge
        _refresh_wh_slip_badge(force=True)

        def _open_wh_slip_from_caisse():
            from ui.widgets.appliance_desks.warehouse_slip_dialog import WarehouseSlipDialog
            uid = getattr(self.data_manager, "current_user_id", None) if self.data_manager else None
            dlg = WarehouseSlipDialog(parent=self, data_manager=self.data_manager, user_id=uid)
            dlg.exec()
            _refresh_wh_slip_badge(force=True)
        self.btn_wh_slip_caisse.clicked.connect(_open_wh_slip_from_caisse)
        from PySide6.QtCore import QTimer as _QTimerWH
        self._wh_slip_badge_timer = _QTimerWH(self)
        self._wh_slip_badge_timer.setInterval(10000)
        self._wh_slip_badge_timer.timeout.connect(_refresh_wh_slip_badge)
        self._wh_slip_badge_timer.start()
        actions_row.addWidget(self.btn_wh_slip_caisse)

        self.btn_admin_drivers_map_caisse = QPushButton(
            "🛰️ تتبع الناقلين" if is_rtl() else "🛰️ Suivi livreurs",
            self,
        )
        self.btn_admin_drivers_map_caisse.setCursor(Qt.PointingHandCursor)
        self.btn_admin_drivers_map_caisse.setFixedHeight(28)
        self.btn_admin_drivers_map_caisse.setStyleSheet("""
            QPushButton {
                background-color: #ECFDF5;
                color: #065F46;
                border: 1px solid #6EE7B7;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
                font-weight: 800;
            }
            QPushButton:hover { background-color: #D1FAE5; }
        """)
        self.btn_admin_drivers_map_caisse.clicked.connect(self._open_admin_drivers_map_from_caisse)
        actions_row.addWidget(self.btn_admin_drivers_map_caisse)
        self.btn_admin_drivers_map_caisse.setVisible(
            _cur_role in ("admin", "superadmin", "administrator", "")
        )

        self.btn_new_wallet_versement = QPushButton()
        self.btn_new_wallet_versement.setObjectName("BtnNewWalletVersement")
        self.btn_new_wallet_versement.setIcon(get_duotone_icon("kpi_wallet", 14))
        self.btn_new_wallet_versement.setIconSize(QSize(14, 14))
        self.btn_new_wallet_versement.setCursor(Qt.PointingHandCursor)
        self.btn_new_wallet_versement.setFixedHeight(30)
        self.btn_new_wallet_versement.setStyleSheet("""
            QPushButton#BtnNewWalletVersement {
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1.5px solid #0E7471;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnNewWalletVersement:hover {
                background-color: #E6F4F1;
            }
            QPushButton#BtnNewWalletVersement:pressed {
                background-color: #CCFBF1;
            }
        """)
        self.btn_new_wallet_versement.clicked.connect(self._open_versement_dialog)
        mode_row.addWidget(self.btn_new_wallet_versement)

        mode_top_wrap.addLayout(mode_row)
        mode_top_wrap.addLayout(actions_row)
        root_layout.addLayout(mode_top_wrap)

        self.main_stack = QStackedWidget()

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setObjectName("CaisseMainSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStyleSheet(SPLITTER_QSS)

        # =====================================================================
        # 1. LEFT WORKSPACE: ORDER QUEUE + TYPE CHIPS + SCAN + UTILITY DOCK
        # =====================================================================
        left_panel = QFrame()
        left_panel.setObjectName("CaisseQueuePanel")
        left_panel.setMinimumWidth(340)
        left_panel.setStyleSheet(f"""
            QFrame#CaisseQueuePanel {{
                background-color: {CARD_BG};
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }}
            QFrame#CaisseQueuePanel QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        l_layout = QVBoxLayout(left_panel)
        l_layout.setContentsMargins(14, 14, 14, 14)
        l_layout.setSpacing(10)

        # 1a. Header Row
        top_q = QHBoxLayout()
        top_q.setSpacing(8)
        q_icon = QLabel()
        q_icon.setPixmap(get_duotone_icon("payment", 18).pixmap(18, 18))
        top_q.addWidget(q_icon)

        self.lbl_q = QLabel()
        self.lbl_q.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {TEXT_PRIMARY};")
        top_q.addWidget(self.lbl_q)

        self.lbl_queue_summary = QLabel()
        self.lbl_queue_summary.setStyleSheet(f"""
            background-color: {SUBTLE_BG};
            color: {TEXT_BODY};
            border: 1px solid {BORDER_SUBTLE};
            border-radius: 10px;
            padding: 2px 10px;
            font-size: 13px;
            font-weight: 700;
        """)
        top_q.addWidget(self.lbl_queue_summary)
        top_q.addStretch()

        self.btn_remove_bon = QPushButton()
        self.btn_remove_bon.setObjectName("BtnRemoveBon")
        self.btn_remove_bon.setIcon(get_duotone_icon("trash", 16))
        self.btn_remove_bon.setIconSize(QSize(16, 16))
        self.btn_remove_bon.setCursor(Qt.PointingHandCursor)
        self.btn_remove_bon.setFixedHeight(40)
        self.btn_remove_bon.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_remove_bon.clicked.connect(self._remove_selected_bon)
        self.btn_remove_bon.setVisible(False)
        top_q.addWidget(self.btn_remove_bon)
        l_layout.addLayout(top_q)

        # 1b. Quick Filter Chips + Barcode Scan Bar (Touch-Friendly)
        chips_row = FlowLayout(margin=0, h_spacing=6, v_spacing=6)
        self._caisse_filter_group = QButtonGroup(self)
        self._caisse_filter_group.setExclusive(True)

        self.btn_filter_all = QPushButton()
        self.btn_filter_bc = QPushButton()
        self.btn_filter_credit = QPushButton()
        self.btn_filter_bl = QPushButton()
        self.btn_filter_vrs = QPushButton()

        from ui.icons import get_colored_tile_icon
        _chip_specs = [
            (self.btn_filter_all, "ALL", "statement", "#334155", "#F1F5F9", "#0F172A"),
            (self.btn_filter_bc, "BON_C", "payment_white", "#059669", "#ECFDF5", "#065F46"),
            (self.btn_filter_credit, "BON_CREDIT", "shield_admin", "#D97706", "#FFFBEB", "#92400E"),
            (self.btn_filter_bl, "BON_LIVRAISON", "truck_delivery_white", "#2563EB", "#EFF6FF", "#1E40AF"),
            (self.btn_filter_vrs, "BON_VERSEMENT", "kpi_wallet", "#7C3AED", "#F5F3FF", "#5B21B6"),
        ]
        for btn, code, icon_k, accent_hex, soft_bg, fg_hex in _chip_specs:
            btn.setCheckable(True)
            btn.setFixedHeight(34)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(get_colored_tile_icon(icon_k, bg_hex=accent_hex, size=64, fg_hex="#FFFFFF"))
            btn.setIconSize(QSize(18, 18))
            btn.setStyleSheet(
                f"QPushButton {{ background:#FFFFFF; color:{fg_hex}; border:1.5px solid #CBD5E1; "
                f"border-radius:8px; font-size:11.5px; font-weight:800; padding:0 9px; }}"
                f"QPushButton:hover {{ background:{soft_bg}; border-color:{accent_hex}; }}"
                f"QPushButton:checked {{ background:{accent_hex}; color:#FFFFFF; border:1.5px solid {accent_hex}; }}"
            )
            btn.setProperty("filter_code", code)
            self._caisse_filter_group.addButton(btn)
            chips_row.addWidget(btn)

        self.btn_filter_all.setChecked(True)
        self._caisse_filter_group.buttonClicked.connect(self._on_type_chip_clicked)
        l_layout.addLayout(chips_row)

        scan_frame = QFrame()
        scan_frame.setObjectName("CaisseScanFrame")
        scan_frame.setStyleSheet(f"""
            QFrame#CaisseScanFrame {{
                background-color: {SUBTLE_BG};
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-radius: 6px;
            }}
            QFrame#CaisseScanFrame QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        scan_layout = QHBoxLayout(scan_frame)
        scan_layout.setContentsMargins(8, 6, 8, 6)
        scan_layout.setSpacing(8)

        sc_icon = QLabel()
        sc_icon.setPixmap(get_duotone_icon("barcode_scan", 16).pixmap(16, 16))
        scan_layout.addWidget(sc_icon)

        self.txt_scan_bon = QLineEdit()
        self.txt_scan_bon.setClearButtonEnabled(True)
        self.txt_scan_bon.setFixedHeight(42)
        self.txt_scan_bon.setStyleSheet(INPUT_QSS + "QLineEdit { font-size: 15px; }")
        self.txt_scan_bon.textChanged.connect(self._on_scan_text_changed)
        self.txt_scan_bon.returnPressed.connect(self._on_bon_scanned)
        scan_layout.addWidget(self.txt_scan_bon, 1)

        self.lbl_scan_type_badge = QLabel()
        self.lbl_scan_type_badge.setFixedHeight(34)
        self.lbl_scan_type_badge.setAlignment(Qt.AlignCenter)
        self.lbl_scan_type_badge.setStyleSheet(f"""
            background-color: {CARD_BG};
            color: {TEXT_BODY};
            border: 1px solid {BORDER_CONTROL};
            border-radius: 6px;
            padding: 2px 10px;
            font-size: 13px;
            font-weight: 700;
        """)
        scan_layout.addWidget(self.lbl_scan_type_badge)

        self.btn_scan_find = QPushButton()
        self.btn_scan_find.setIcon(get_duotone_icon("search", 16))
        self.btn_scan_find.setIconSize(QSize(16, 16))
        self.btn_scan_find.setCursor(Qt.PointingHandCursor)
        self.btn_scan_find.setFixedHeight(42)
        self.btn_scan_find.setStyleSheet(SECONDARY_OUTLINE_QSS + "QPushButton { font-size: 14px; padding: 0 14px; }")
        self.btn_scan_find.clicked.connect(self._on_bon_scanned)
        scan_layout.addWidget(self.btn_scan_find)

        self.btn_clear_scan = QPushButton()
        self.btn_clear_scan.setIcon(get_duotone_icon("refresh", 16))
        self.btn_clear_scan.setIconSize(QSize(16, 16))
        self.btn_clear_scan.setCursor(Qt.PointingHandCursor)
        self.btn_clear_scan.setFixedHeight(42)
        self.btn_clear_scan.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { font-size: 14px; padding: 0 12px; }")
        self.btn_clear_scan.clicked.connect(self._reset_scan_filter)
        scan_layout.addWidget(self.btn_clear_scan)

        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self._esc_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._esc_shortcut.activated.connect(self._reset_scan_filter)

        l_layout.addWidget(scan_frame)

        # 1c. Queue Table
        self.queue_table = QTableWidget(0, 5)
        if self.queue_table.horizontalHeaderItem(3) is not None:
            self.queue_table.horizontalHeaderItem(3).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.queue_table.setStyleSheet(
            BUREAUX_TABLE_QSS
            + "QTableWidget { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; }"
            "QTableWidget::item { border-bottom:1px solid #F1F5F9; padding:4px 8px; }"
            "QTableWidget::item:hover { background:#F8FAFC; }"
            "QTableWidget::item:selected { background:#F0FDFA; color:#0F172A; }"
            "QHeaderView::section { background:#F8FAFC; color:#475569; font-weight:800; "
            "font-size:12.5px; border:none; border-bottom:2px solid #E2E8F0; padding:6px 8px; }"
        )
        self.queue_table.verticalHeader().setVisible(False)
        self.queue_table.verticalHeader().setDefaultSectionSize(58)
        self.queue_table.horizontalHeader().setFixedHeight(42)
        self.queue_table.setShowGrid(False)
        self.queue_table.setAlternatingRowColors(False)
        self.queue_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.queue_table.setSelectionMode(QTableWidget.SingleSelection)
        self.queue_table.setEditTriggers(QTableWidget.NoEditTriggers)
        QScroller.grabGesture(self.queue_table.viewport(), QScroller.LeftMouseButtonGesture)

        qh = self.queue_table.horizontalHeader()
        qh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        qh.setSectionResizeMode(1, QHeaderView.Stretch)
        qh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        qh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        qh.setSectionResizeMode(4, QHeaderView.ResizeToContents)

        self.queue_table.itemSelectionChanged.connect(self._on_order_selected)
        self.queue_table.cellDoubleClicked.connect(self._on_table_cell_double_clicked)
        self.queue_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.queue_table.customContextMenuRequested.connect(self._on_queue_context_menu)
        l_layout.addWidget(self.queue_table, 1)

        # =====================================================================
        # 2. RIGHT WORKSPACE: POS CHECKOUT & VALIDATION CONSOLE
        # =====================================================================
        right_panel = QFrame()
        right_panel.setObjectName("CaisseSettlementPanel")
        right_panel.setMinimumWidth(380)
        right_panel.setStyleSheet(f"""
            QFrame#CaisseSettlementPanel {{
                background-color: {CARD_BG};
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }}
            QFrame#CaisseSettlementPanel QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        r_outer = QVBoxLayout(right_panel)
        r_outer.setContentsMargins(0, 0, 0, 0)
        r_outer.setSpacing(0)

        r_scroll = QScrollArea(right_panel)
        r_scroll.setWidgetResizable(True)
        r_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        r_scroll.setFrameShape(QFrame.NoFrame)
        r_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        QScroller.grabGesture(r_scroll.viewport(), QScroller.LeftMouseButtonGesture)
        r_content = QWidget()
        r_content.setStyleSheet("background: transparent;")
        r_layout = QVBoxLayout(r_content)
        r_layout.setContentsMargins(8, 4, 8, 4)
        r_layout.setSpacing(3)
        r_scroll.setWidget(r_content)
        r_outer.addWidget(r_scroll, 1)

        # 2a. Console Header (action buttons stay unclipped regardless of bon type badge length)
        s_hdr = QHBoxLayout()
        s_hdr.setSpacing(5)
        w_ic = QLabel()
        w_ic.setPixmap(get_duotone_icon("kpi_wallet", 18).pixmap(18, 18))
        s_hdr.addWidget(w_ic)
        self.lbl_settle = QLabel()
        self.lbl_settle.setVisible(False)
        s_hdr.addWidget(self.lbl_settle)
        s_hdr.addStretch()

        self.btn_view_articles = QPushButton()
        self.btn_view_articles.setIcon(get_duotone_icon("statement", 15))
        self.btn_view_articles.setIconSize(QSize(15, 15))
        self.btn_view_articles.setCursor(Qt.PointingHandCursor)
        self.btn_view_articles.setFixedHeight(32)
        self.btn_view_articles.setEnabled(False)
        self.btn_view_articles.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { font-size: 13px; padding: 0 7px; }")
        self.btn_view_articles.clicked.connect(self._show_order_articles_dialog)
        s_hdr.addWidget(self.btn_view_articles)

        self.btn_print_selected_bon = QPushButton()
        self.btn_print_selected_bon.setObjectName("BtnCaissePrintSelectedBon")
        self.btn_print_selected_bon.setIcon(get_duotone_icon("print", 15))
        self.btn_print_selected_bon.setIconSize(QSize(15, 15))
        self.btn_print_selected_bon.setCursor(Qt.PointingHandCursor)
        self.btn_print_selected_bon.setFixedHeight(32)
        self.btn_print_selected_bon.setEnabled(False)
        self.btn_print_selected_bon.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { font-size: 13px; padding: 0 7px; }")
        self.btn_print_selected_bon.clicked.connect(self._print_selected_queue_bon)
        s_hdr.addWidget(self.btn_print_selected_bon)
        r_layout.addLayout(s_hdr)

        # 2b. Flat Selected Order Band (houses the compact active bon type badge)
        self.selected_card = QFrame()
        self.selected_card.setObjectName("SelectedOrderSummaryCard")
        self.selected_card.setStyleSheet(f"""
            QFrame#SelectedOrderSummaryCard {{
                background-color: {SUBTLE_BG};
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-radius: 6px;
            }}
            QFrame#SelectedOrderSummaryCard QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        sel_layout = QVBoxLayout(self.selected_card)
        sel_layout.setContentsMargins(10, 6, 10, 6)
        sel_layout.setSpacing(3)

        self.lbl_order_type_pill = QLabel("")
        self.lbl_order_type_pill.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.lbl_order_type_pill.setVisible(False)
        sel_layout.addWidget(self.lbl_order_type_pill)

        self.lbl_selected_info = QLabel()
        self.lbl_selected_info.setWordWrap(True)
        self.lbl_selected_info.setStyleSheet(f"font-size: 14.5px; color: {TEXT_BODY}; line-height: 1.4;")
        sel_layout.addWidget(self.lbl_selected_info)

        self.chk_caisse_urgent = QCheckBox("Urgent — Priorité Sortie Magasin")
        self.chk_caisse_urgent.setObjectName("ChkCaisseUrgent")
        self.chk_caisse_urgent.setCursor(Qt.PointingHandCursor)
        self.chk_caisse_urgent.setVisible(False)
        self.chk_caisse_urgent.setStyleSheet(
            "QCheckBox#ChkCaisseUrgent { background:#FEF2F2; color:#DC2626; "
            "border:1px solid #FCA5A5; border-radius:6px; padding:4px 8px; font-size:13.5px; font-weight:800; }"
            "QCheckBox#ChkCaisseUrgent:checked { background:#DC2626; color:#FFFFFF; border-color:#B91C1C; }"
        )
        self.chk_caisse_urgent.toggled.connect(self._on_caisse_urgent_toggled)
        sel_layout.addWidget(self.chk_caisse_urgent)
        r_layout.addWidget(self.selected_card)

        # 2c. Customer Wallet Strip (Calm Minimalist Card)
        wallet_box = QFrame()
        self.wallet_box = wallet_box
        wallet_box.setObjectName("CustomerWalletCard")
        wallet_box.setStyleSheet(f"""
            QFrame#CustomerWalletCard {{
                background-color: {SUBTLE_BG};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 8px;
            }}
            QFrame#CustomerWalletCard QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        w_layout = QVBoxLayout(wallet_box)
        w_layout.setContentsMargins(10, 6, 10, 6)
        w_layout.setSpacing(4)

        w_header_row = QHBoxLayout()
        w_header_row.setSpacing(8)

        self.lbl_wallet_details = QLabel()
        self.lbl_wallet_details.setStyleSheet(f"font-size: 14px; color: {TEXT_PRIMARY}; font-weight: 600;")
        w_header_row.addWidget(self.lbl_wallet_details, 1)

        self.btn_inspect_wallet = QPushButton()
        self.btn_inspect_wallet.setIcon(get_duotone_icon("kpi_wallet", 16))
        self.btn_inspect_wallet.setIconSize(QSize(16, 16))
        self.btn_inspect_wallet.setCursor(Qt.PointingHandCursor)
        self.btn_inspect_wallet.setFixedHeight(38)
        self.btn_inspect_wallet.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { font-size: 13.5px; padding: 0 12px; }")
        self.btn_inspect_wallet.clicked.connect(self._show_client_wallet_dialog)
        self.btn_inspect_wallet.setVisible(False)
        w_header_row.addWidget(self.btn_inspect_wallet)
        w_layout.addLayout(w_header_row)

        wallet_actions_row = QHBoxLayout()
        wallet_actions_row.setContentsMargins(0, 0, 0, 0)
        wallet_actions_row.setSpacing(8)

        self.cb_wallet = QCheckBox()
        self.cb_wallet.setCursor(Qt.PointingHandCursor)
        self.cb_wallet.setMinimumHeight(38)
        self.cb_wallet.setStyleSheet(f"color: {BRAND_TEAL}; font-weight: 700; font-size: 14.5px;")
        self.cb_wallet.toggled.connect(self._on_wallet_checkbox_toggled)
        wallet_actions_row.addWidget(self.cb_wallet, 1)

        self.btn_use_versement = QPushButton()
        self.btn_use_versement.setObjectName("BtnCaisseUseVersement")
        self.btn_use_versement.setIcon(get_duotone_icon("kpi_wallet", 16))
        self.btn_use_versement.setIconSize(QSize(16, 16))
        self.btn_use_versement.setCursor(Qt.PointingHandCursor)
        self.btn_use_versement.setFixedHeight(40)
        self.btn_use_versement.setStyleSheet(
            SLATE_OUTLINE_QSS + "QPushButton { font-size: 14px; padding: 0 12px; }"
        )
        self.btn_use_versement.clicked.connect(self._open_use_versement_flow)
        wallet_actions_row.addWidget(self.btn_use_versement)
        w_layout.addLayout(wallet_actions_row)

        self.applied_versement_row = QWidget()
        applied_lay = QHBoxLayout(self.applied_versement_row)
        applied_lay.setContentsMargins(0, 0, 0, 0)
        applied_lay.setSpacing(6)
        self.lbl_applied_versement = QLabel("")
        self.lbl_applied_versement.setWordWrap(True)
        self.lbl_applied_versement.setStyleSheet(f"font-size: 13.5px; font-weight: 700; color: {STATUS_SUCCESS};")
        applied_lay.addWidget(self.lbl_applied_versement, 1)

        self.btn_clear_applied_versement = QPushButton("×")
        self.btn_clear_applied_versement.setCursor(Qt.PointingHandCursor)
        self.btn_clear_applied_versement.setFixedSize(32, 32)
        self.btn_clear_applied_versement.setStyleSheet(
            SLATE_OUTLINE_QSS + "QPushButton { padding: 0px; font-size: 18px; border-radius: 16px; }"
        )
        self.btn_clear_applied_versement.clicked.connect(self._clear_custom_versement)
        applied_lay.addWidget(self.btn_clear_applied_versement)
        self.applied_versement_row.setVisible(False)
        w_layout.addWidget(self.applied_versement_row)

        # Split row 50/50: Portefeuille Client | BIG Validate Payment Action Slot
        wallet_bring_row = QHBoxLayout()
        wallet_bring_row.setContentsMargins(0, 0, 0, 0)
        wallet_bring_row.setSpacing(8)
        wallet_bring_row.addWidget(wallet_box, 1)

        val_slot_frame = QFrame()
        val_slot_frame.setStyleSheet("QFrame { background: transparent; border: none; }")
        val_slot_lay = QVBoxLayout(val_slot_frame)
        val_slot_lay.setContentsMargins(0, 0, 0, 0)
        val_slot_lay.setSpacing(6)

        self.btn_val_bon_c = QPushButton()
        self.btn_val_bon_c.setIcon(get_duotone_icon("payment_white", 24))
        self.btn_val_bon_c.setIconSize(QSize(24, 24))
        self.btn_val_bon_c.setMinimumWidth(0)
        self.btn_val_bon_c.setMinimumHeight(54)
        self.btn_val_bon_c.setCursor(Qt.PointingHandCursor)
        self.btn_val_bon_c.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.btn_val_bon_c.setStyleSheet(
            "QPushButton { background:#059669; color:#FFFFFF; border:none; min-height:54px; "
            "font-size:14.5px; font-weight:900; padding:0 12px; border-radius:9px; }"
            "QPushButton:hover { background:#047857; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_val_bon_c.clicked.connect(self._finalize_bon_c)
        val_slot_lay.addWidget(self.btn_val_bon_c)

        self.btn_val_credit = QPushButton()
        self.btn_val_credit.setIcon(get_duotone_icon("shield_admin", 22))
        self.btn_val_credit.setIconSize(QSize(22, 22))
        self.btn_val_credit.setMinimumWidth(0)
        self.btn_val_credit.setMinimumHeight(54)
        self.btn_val_credit.setCursor(Qt.PointingHandCursor)
        self.btn_val_credit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.btn_val_credit.setStyleSheet(
            "QPushButton { background:#D97706; color:#FFFFFF; border:none; min-height:54px; "
            "font-size:14.5px; font-weight:900; padding:0 12px; border-radius:9px; }"
            "QPushButton:hover { background:#B45309; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_val_credit.clicked.connect(self._authorize_bon_credit)
        val_slot_lay.addWidget(self.btn_val_credit)

        self.btn_val_livraison = QPushButton()
        self.btn_val_livraison.setIcon(get_duotone_icon("truck_delivery_white", 20))
        self.btn_val_livraison.setIconSize(QSize(20, 20))
        self.btn_val_livraison.setMinimumWidth(0)
        self.btn_val_livraison.setMinimumHeight(40)
        self.btn_val_livraison.setCursor(Qt.PointingHandCursor)
        self.btn_val_livraison.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn_val_livraison.setStyleSheet(
            "QPushButton { background:#2563EB; color:#FFFFFF; border:none; min-height:40px; "
            "font-size:13px; font-weight:900; padding:0 12px; border-radius:8px; }"
            "QPushButton:hover { background:#1D4ED8; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_val_livraison.clicked.connect(self._handle_bon_livraison)
        val_slot_lay.addWidget(self.btn_val_livraison)

        self.btn_val_livraison_cod_later = QPushButton()
        self.btn_val_livraison_cod_later.setIcon(get_duotone_icon("truck_delivery", 18))
        self.btn_val_livraison_cod_later.setIconSize(QSize(18, 18))
        self.btn_val_livraison_cod_later.setMinimumWidth(0)
        self.btn_val_livraison_cod_later.setFixedHeight(34)
        self.btn_val_livraison_cod_later.setCursor(Qt.PointingHandCursor)
        self.btn_val_livraison_cod_later.setStyleSheet(
            "QPushButton { background:#EEF2FF; color:#3730A3; border:1.5px solid #6366F1; min-height:34px; "
            "font-size:12px; font-weight:800; padding:0 10px; border-radius:8px; }"
            "QPushButton:hover { background:#E0E7FF; }"
            "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#CBD5E1; }"
        )
        self.btn_val_livraison_cod_later.clicked.connect(self._handle_bon_livraison_cod_later)
        val_slot_lay.addWidget(self.btn_val_livraison_cod_later)

        wallet_bring_row.addWidget(val_slot_frame, 1)
        r_layout.addLayout(wallet_bring_row)

        # 2d. Clean Montant Hero Display + Live Reste & Change Readout
        hero_due_card = QFrame()
        hero_due_card.setObjectName("CaisseAmountHeroCard")
        hero_due_card.setStyleSheet(f"""
            QFrame#CaisseAmountHeroCard {{
                background-color: {SUBTLE_BG};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 8px;
            }}
            QFrame#CaisseAmountHeroCard QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        hero_outer = QVBoxLayout(hero_due_card)
        hero_outer.setContentsMargins(10, 4, 10, 4)
        hero_outer.setSpacing(4)

        hero_metrics_row = QHBoxLayout()
        hero_metrics_row.setSpacing(12)

        montant_col = QVBoxLayout()
        montant_col.setContentsMargins(0, 0, 0, 0)
        montant_col.setSpacing(2)
        self.lbl_montant_cap = QLabel()
        self.lbl_montant_cap.setStyleSheet(
            f"font-size: 13px; font-weight: 800; color: {TEXT_MUTED}; letter-spacing: 0.6px;"
        )
        montant_col.addWidget(self.lbl_montant_cap)

        self.lbl_total_montant = QLabel("0,00 DA")
        self.lbl_total_montant.setObjectName("LblCaisseTotalMontant")
        self.lbl_total_montant.setStyleSheet(
            f"font-size: 22px; font-weight: 900; color: {TEXT_PRIMARY};"
        )
        montant_col.addWidget(self.lbl_total_montant)
        hero_metrics_row.addLayout(montant_col, 1)

        reste_col = QVBoxLayout()
        reste_col.setContentsMargins(0, 0, 0, 0)
        reste_col.setSpacing(2)
        self.lbl_reste_cap = QLabel()
        self.lbl_reste_cap.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_reste_cap.setStyleSheet(
            f"font-size: 13px; font-weight: 800; color: {TEXT_MUTED}; letter-spacing: 0.6px;"
        )
        reste_col.addWidget(self.lbl_reste_cap)

        self.lbl_rem_due = QLabel("Reste : 0,00 DA")
        self.lbl_rem_due.setObjectName("LblCaisseResteDue")
        self.lbl_rem_due.setWordWrap(True)
        self.lbl_rem_due.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_rem_due.setStyleSheet(f"font-size: 17.5px; font-weight: 800; color: {STATUS_DANGER};")
        reste_col.addWidget(self.lbl_rem_due)
        hero_metrics_row.addLayout(reste_col, 1)

        hero_outer.addLayout(hero_metrics_row)

        self.lbl_change_due = QLabel("")
        self.lbl_change_due.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_change_due.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {STATUS_SUCCESS};")
        self.lbl_change_due.setVisible(False)
        hero_outer.addWidget(self.lbl_change_due)
        r_layout.addWidget(hero_due_card)

        # 2e. Visual Payment Method Strip (Icon Tiles) & Fast Cash Input
        self.lbl_m = QLabel()
        self.lbl_m.setVisible(False)

        self.payment_method_strip = QFrame()
        self.payment_method_strip.setObjectName("CaissePaymentMethodStrip")
        self.payment_method_strip.setStyleSheet(f"""
            QFrame#CaissePaymentMethodStrip {{
                background-color: {SUBTLE_BG};
                border: 1px solid #E2E8F0;
                border-radius: 6px;
            }}
            QFrame#CaissePaymentMethodStrip QPushButton {{
                background-color: {CARD_BG};
                color: {TEXT_BODY};
                border: 1.5px solid {BORDER_CONTROL};
                border-radius: 8px;
                padding: 3px 4px;
                font-size: 13px;
                font-weight: 700;
            }}
            QFrame#CaissePaymentMethodStrip QPushButton:hover {{
                border-color: {BRAND_TEAL};
                color: {BRAND_TEAL};
                background-color: #F0FDFA;
            }}
            QFrame#CaissePaymentMethodStrip QPushButton:checked {{
                background-color: {BRAND_TEAL_TINT};
                color: {BRAND_TEAL};
                border: 2px solid {BRAND_TEAL};
                font-weight: 800;
            }}
        """)
        pm_layout = QHBoxLayout(self.payment_method_strip)
        pm_layout.setContentsMargins(4, 4, 4, 4)
        pm_layout.setSpacing(4)

        self.payment_method_group = QButtonGroup(self)
        self.payment_method_group.setExclusive(True)
        for code, icon_name in [
            ("Cash", "pay_cash"),
            ("BaridiMob", "pay_baridimob"),
            ("TPE", "pay_tpe"),
            ("CCP", "pay_ccp"),
        ]:
            pm_btn = QPushButton()
            pm_btn.setObjectName(f"BtnPayMethod_{code}")
            pm_btn.setCheckable(True)
            pm_btn.setIcon(get_duotone_icon(icon_name, 17))
            pm_btn.setIconSize(QSize(17, 17))
            pm_btn.setMinimumWidth(0)
            pm_btn.setFixedHeight(44)
            pm_btn.setCursor(Qt.PointingHandCursor)
            pm_btn.setProperty("payment_code", code)
            self.payment_method_group.addButton(pm_btn)
            self.payment_method_buttons[code] = pm_btn
            pm_layout.addWidget(pm_btn, 1)

        self.payment_method_buttons["Cash"].setChecked(True)
        self._selected_payment_method = "Cash"
        self.payment_method_group.buttonClicked.connect(self._on_payment_method_clicked)
        r_layout.addWidget(self.payment_method_strip)

        self.sub_account_picker = SubAccountPickerRow(
            data_manager=self.data_manager,
            on_changed=self._on_sub_account_changed,
            parent=self,
        )
        self.sub_account_picker.sync_for_type("Cash")
        r_layout.addWidget(self.sub_account_picker)

        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)

        self.lbl_c = QLabel()
        self.lbl_c.setStyleSheet(f"font-size: 13.5px; font-weight: 700; color: {TEXT_BODY};")
        form.addWidget(self.lbl_c, 0, 0)

        cash_input_row = QHBoxLayout()
        cash_input_row.setContentsMargins(0, 0, 0, 0)
        cash_input_row.setSpacing(6)

        self.txt_cash = QLineEdit("0")
        self.txt_cash.setMinimumWidth(110)
        self.txt_cash.setFixedHeight(46)
        self.txt_cash.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.txt_cash.setStyleSheet(
            INPUT_QSS
            + f"QLineEdit {{ font-size: 22px; font-weight: 900; color: {TEXT_PRIMARY}; padding: 0 10px; border-radius: 9px; }}"
        )
        self.txt_cash.textChanged.connect(self._recalculate_amounts)
        self.txt_cash.returnPressed.connect(self._trigger_primary_validation)
        cash_input_row.addWidget(self.txt_cash, 1)

        self.btn_exact_cash = QPushButton()
        self.btn_exact_cash.setCursor(Qt.PointingHandCursor)
        self.btn_exact_cash.setFixedHeight(46)
        self.btn_exact_cash.setStyleSheet(
            SECONDARY_OUTLINE_QSS
            + "QPushButton { padding: 0 12px; font-size: 15px; font-weight: 800; border-radius: 9px; }"
        )
        self.btn_exact_cash.clicked.connect(self._fill_exact_amount)
        cash_input_row.addWidget(self.btn_exact_cash)

        self.btn_split_payment = QPushButton(
            "⚖️ مختلط\nCash+TPE" if is_rtl() else "⚖️ Mixte\nCash+TPE"
        )
        self.btn_split_payment.setCursor(Qt.PointingHandCursor)
        self.btn_split_payment.setFixedHeight(46)
        self.btn_split_payment.setToolTip(
            "دفع مختلط في عملية واحدة (مثلاً: 40 000 DA بالـ TPE والباقي تلقائياً Cash)"
            if is_rtl()
            else "Paiement mixte en une opération (ex: TPE + Cash)"
        )
        self.btn_split_payment.setStyleSheet(
            "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1.5px solid #93C5FD; "
            "border-radius:9px; padding:0 10px; font-size:13px; font-weight:800; }"
            "QPushButton:hover { background:#DBEAFE; border-color:#2563EB; }"
        )
        self.btn_split_payment.clicked.connect(self._open_split_payment_dialog)
        cash_input_row.addWidget(self.btn_split_payment)

        form.addLayout(cash_input_row, 0, 1)
        r_layout.addLayout(form)

        # Tactile Quick Cash Increment Chips (Algerian Dinar denominations, LTR BiDi-safe)
        self.quick_cash_buttons = []
        quick_cash_wrap = QWidget()
        quick_cash_wrap.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        quick_cash_row = QHBoxLayout(quick_cash_wrap)
        quick_cash_row.setContentsMargins(0, 2, 0, 2)
        quick_cash_row.setSpacing(4)
        _quick_chip_qss = f"""
            QPushButton {{
                background-color: #F0FDFA;
                color: {BRAND_TEAL};
                border: 1.5px solid #99F6E4;
                border-radius: 7px;
                font-size: 13px;
                font-weight: 800;
                padding: 0 4px;
            }}
            QPushButton:hover {{
                background-color: #CCFBF1;
                border-color: {BRAND_TEAL};
            }}
            QPushButton:pressed {{
                background-color: {BRAND_TEAL};
                color: #FFFFFF;
            }}
        """
        for label_txt, inc_val in [
            ("\u2066+1 000\u2069", 1000),
            ("\u2066+2 000\u2069", 2000),
            ("\u2066+5 000\u2069", 5000),
            ("\u2066+10 000\u2069", 10000),
        ]:
            qb = QPushButton(label_txt)
            qb.setCursor(Qt.PointingHandCursor)
            qb.setFocusPolicy(Qt.NoFocus)
            qb.setMinimumWidth(0)
            qb.setFixedHeight(34)
            qb.setStyleSheet(_quick_chip_qss)
            qb.clicked.connect(lambda _=False, v=inc_val: self._add_quick_cash(v))
            quick_cash_row.addWidget(qb, 1)
            self.quick_cash_buttons.append(qb)

        btn_clear_cash = QPushButton("C")
        btn_clear_cash.setCursor(Qt.PointingHandCursor)
        btn_clear_cash.setFocusPolicy(Qt.NoFocus)
        btn_clear_cash.setFixedHeight(34)
        btn_clear_cash.setFixedWidth(42)
        btn_clear_cash.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#DC2626; border:1.5px solid #FCA5A5; "
            "border-radius:7px; font-size:16px; font-weight:800; padding: 0; }"
            "QPushButton:hover { background:#FEE2E2; }"
            "QPushButton:pressed { background:#DC2626; color:#FFFFFF; }"
        )
        btn_clear_cash.clicked.connect(lambda: self.txt_cash.setText("0"))
        quick_cash_row.addWidget(btn_clear_cash)
        r_layout.addWidget(quick_cash_wrap)

        # Integrated Touch-Screen Numeric Keypad for 100% Touch POS operation
        self.touch_numpad_frame = QFrame()
        self.touch_numpad_frame.setObjectName("CaisseTouchNumpad")
        # Force LTR grid layout so 7-8-9 / 4-5-6 / 1-2-3 never mirror in Arabic RTL
        self.touch_numpad_frame.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.touch_numpad_frame.setStyleSheet(f"""
            QFrame#CaisseTouchNumpad {{
                background-color: {SUBTLE_BG};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 10px;
            }}
        """)
        numpad_grid = QGridLayout(self.touch_numpad_frame)
        numpad_grid.setContentsMargins(4, 4, 4, 4)
        numpad_grid.setSpacing(4)
        self.touch_numpad_buttons: List[QPushButton] = []
        _numpad_rows = [
            ("7", "8", "9", "⌫"),
            ("4", "5", "6", "C"),
            ("1", "2", "3", "✓"),
            ("0", "00", "000"),
        ]
        _numpad_digit_qss = f"""
            QPushButton {{
                background-color: #FFFFFF;
                color: {TEXT_PRIMARY};
                border: 1.5px solid #CBD5E1;
                border-radius: 7px;
                font-size: 20px;
                font-weight: 800;
                padding: 0;
            }}
            QPushButton:hover {{
                background-color: #F1F5F9;
                border-color: {BRAND_TEAL};
            }}
            QPushButton:pressed {{
                background-color: #E2E8F0;
            }}
        """
        _numpad_danger_qss = """
            QPushButton {
                background-color: #FEF2F2;
                color: #DC2626;
                border: 1.5px solid #FCA5A5;
                border-radius: 8px;
                font-size: 17px;
                font-weight: 800;
                padding: 0;
            }
            QPushButton:hover { background-color: #FEE2E2; border-color: #DC2626; }
            QPushButton:pressed { background-color: #DC2626; color: #FFFFFF; }
        """
        _numpad_ok_qss = f"""
            QPushButton {{
                background-color: {BRAND_TEAL};
                color: #FFFFFF;
                border: 1.5px solid {BRAND_TEAL};
                border-radius: 7px;
                font-size: 20px;
                font-weight: 800;
                padding: 0;
            }}
            QPushButton:hover {{ background-color: #005F5C; }}
            QPushButton:pressed {{ background-color: #004744; }}
        """
        _numpad_sub_qss = """
            QPushButton {
                background-color: #F1F5F9;
                color: #334155;
                border: 1.5px solid #CBD5E1;
                border-radius: 7px;
                font-size: 16px;
                font-weight: 800;
                padding: 0;
            }
            QPushButton:hover { background-color: #E2E8F0; }
            QPushButton:pressed { background-color: #CBD5E1; }
        """
        for r_idx, row_keys in enumerate(_numpad_rows):
            col_pos = 0
            for key_label in row_keys:
                kbtn = QPushButton(key_label)
                kbtn.setCursor(Qt.PointingHandCursor)
                kbtn.setFocusPolicy(Qt.NoFocus)
                kbtn.setMinimumSize(0, 38)
                kbtn.setMaximumHeight(68)
                kbtn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
                if key_label in {"⌫", "C"}:
                    kbtn.setStyleSheet(_numpad_danger_qss)
                elif key_label == "✓":
                    kbtn.setStyleSheet(_numpad_ok_qss)
                elif key_label in {"00", "000"}:
                    kbtn.setStyleSheet(_numpad_sub_qss)
                else:
                    kbtn.setStyleSheet(_numpad_digit_qss)
                kbtn.clicked.connect(
                    lambda _checked=False, k=key_label: self._on_touch_numpad_key(k)
                )
                col_span = 2 if key_label == "0" else 1
                numpad_grid.addWidget(kbtn, r_idx, col_pos, 1, col_span)
                col_pos += col_span
                self.touch_numpad_buttons.append(kbtn)
        self.touch_numpad_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        r_layout.addWidget(self.touch_numpad_frame, 1)

        # Pinned footer keeps bon mode switcher and primary CTA always visible without scrolling
        r_footer = QFrame(right_panel)
        r_footer.setObjectName("CaisseSettlementFooter")
        r_footer.setStyleSheet(f"""
            QFrame#CaisseSettlementFooter {{
                background-color: {CARD_BG};
                border: none;
                border-top: 1px solid {BORDER_SUBTLE};
            }}
        """)
        f_layout = QVBoxLayout(r_footer)
        f_layout.setContentsMargins(10, 8, 10, 10)
        f_layout.setSpacing(6)

        # 2e-bis. Dynamic Bon Mode Switcher (PC / PL / Versement / Crédit) without leaving Caisse
        self.bon_mode_strip = QFrame()
        self.bon_mode_strip.setObjectName("CaisseBonModeStrip")
        self.bon_mode_strip.setStyleSheet(f"""
            QFrame#CaisseBonModeStrip {{
                background-color: {SUBTLE_BG};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 6px;
            }}
            QFrame#CaisseBonModeStrip QLabel {{
                border: none;
                background: transparent;
            }}
            QFrame#CaisseBonModeStrip QPushButton {{
                background-color: {CARD_BG};
                color: {TEXT_BODY};
                border: 1.5px solid {BORDER_CONTROL};
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 12.5px;
                font-weight: 800;
            }}
            QFrame#CaisseBonModeStrip QPushButton:hover:!checked {{
                border-color: {BRAND_TEAL};
                color: {BRAND_TEAL};
                background-color: #F0FDFA;
            }}
            QFrame#CaisseBonModeStrip QPushButton:checked {{
                background-color: {BRAND_TEAL_TINT};
                color: {BRAND_TEAL};
                border: 1.5px solid {BRAND_TEAL};
                font-weight: 800;
            }}
        """)
        bm_outer = QVBoxLayout(self.bon_mode_strip)
        bm_outer.setContentsMargins(8, 5, 8, 5)
        bm_outer.setSpacing(0)

        self.lbl_bon_mode = QLabel()
        self.lbl_bon_mode.setVisible(False)

        bm_row = QHBoxLayout()
        bm_row.setContentsMargins(0, 0, 0, 0)
        bm_row.setSpacing(8)
        self.bon_mode_group = QButtonGroup(self)
        self.bon_mode_group.setExclusive(True)
        for b_code in ("BON_C", "BON_LIVRAISON", "BON_VERSEMENT", "BON_CREDIT"):
            m_btn = QPushButton()
            m_btn.setObjectName(f"BtnBonMode_{b_code}")
            m_btn.setCheckable(True)
            m_btn.setFixedHeight(34)
            m_btn.setCursor(Qt.PointingHandCursor)
            m_btn.setProperty("bon_mode_code", b_code)
            self.bon_mode_group.addButton(m_btn)
            self.bon_mode_buttons[b_code] = m_btn
            bm_row.addWidget(m_btn, 1)
        self.bon_mode_group.buttonClicked.connect(self._on_bon_mode_clicked)
        bm_outer.addLayout(bm_row)
        f_layout.addWidget(self.bon_mode_strip)

        # 2e-ter. Quick Transport Fee Selector (0..4000 DA pills + custom)
        self._transport_fee_da = 0
        self._transport_fee_btns: Dict[int, QPushButton] = {}
        self.transport_fee_strip = QFrame()
        self.transport_fee_strip.setObjectName("CaisseTransportFeeStrip")
        self.transport_fee_strip.setStyleSheet(
            "QFrame#CaisseTransportFeeStrip { background:#F0FDFA; border:1.5px solid #99F6E4; border-radius:9px; }"
            "QLabel { border:none; background:transparent; }"
        )
        tf_lay = QVBoxLayout(self.transport_fee_strip)
        tf_lay.setContentsMargins(8, 4, 8, 5)
        tf_lay.setSpacing(4)

        tf_hdr = QHBoxLayout()
        tf_hdr.setSpacing(6)
        lbl_tf_t = QLabel("🚚 النقل (Transport):")
        lbl_tf_t.setStyleSheet("font-size:14px; font-weight:800; color:#0F766E;")
        tf_hdr.addWidget(lbl_tf_t)
        tf_hdr.addStretch()
        self.lbl_transport_total = QLabel("بدون نقل (0 DA)")
        self.lbl_transport_total.setStyleSheet("font-size:13.5px; font-weight:800; color:#64748B;")
        tf_hdr.addWidget(self.lbl_transport_total)
        tf_lay.addLayout(tf_hdr)

        self._tf_pill_group = QButtonGroup(self)
        self._tf_pill_group.setExclusive(True)
        for row_vals in ((0, 500, 1000, 1500, 2000), (2500, 3000, 3500, 4000)):
            r_wrap = QWidget()
            r_wrap.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            r_h = QHBoxLayout(r_wrap)
            r_h.setContentsMargins(0, 0, 0, 0)
            r_h.setSpacing(5)
            for amt in row_vals:
                amt_lbl = "0 (مجاني)" if amt == 0 else f"{amt:,}".replace(",", " ")
                b = QPushButton(amt_lbl)
                b.setCheckable(True)
                b.setFixedHeight(32)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#0F766E; border:1.5px solid #99F6E4; "
                    "border-radius:7px; font-size:14.5px; font-weight:800; padding:0 4px; }"
                    "QPushButton:hover { background:#CCFBF1; }"
                    "QPushButton:checked { background:#0F766E; color:#FFFFFF; border-color:#0F766E; }"
                )
                b.clicked.connect(lambda _chk=False, v=amt: self._set_transport_fee(v))
                self._tf_pill_group.addButton(b)
                self._transport_fee_btns[amt] = b
                r_h.addWidget(b, 1)
            if 4000 in row_vals:
                btn_custom = QPushButton("مبلغ حر…")
                btn_custom.setFixedHeight(32)
                btn_custom.setCursor(Qt.PointingHandCursor)
                btn_custom.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#475569; border:1.5px dashed #94A3B8; "
                    "border-radius:7px; font-size:13.5px; font-weight:800; padding:0 4px; }"
                    "QPushButton:hover { background:#F1F5F9; }"
                )
                btn_custom.clicked.connect(self._prompt_custom_transport_fee)
                r_h.addWidget(btn_custom, 1)
            tf_lay.addWidget(r_wrap)
        self._transport_fee_btns[0].setChecked(True)
        self.transport_fee_strip.setVisible(False)
        f_layout.addWidget(self.transport_fee_strip)

        # 2f. Dynamic Primary Settlement CTA Buttons
        self.chk_bring_up = QCheckBox()
        self.chk_bring_up.setObjectName("ChkCaisseBringUp")
        self.chk_bring_up.setCursor(Qt.PointingHandCursor)
        self.chk_bring_up.setFixedHeight(38)
        self.chk_bring_up.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.chk_bring_up.setStyleSheet(
            """
            QCheckBox#ChkCaisseBringUp {
                background-color: #F5F3FF;
                border: 2px solid #C4B5FD;
                border-radius: 8px;
                padding: 4px 10px;
                font-size: 13px;
                font-weight: 800;
                color: #5B21B6;
            }
            QCheckBox#ChkCaisseBringUp:hover {
                background-color: #EDE9FE;
                border-color: #7C3AED;
            }
            QCheckBox#ChkCaisseBringUp:checked {
                background-color: #6D28D9;
                border-color: #4C1D95;
                color: #FFFFFF;
            }
            QCheckBox#ChkCaisseBringUp::indicator {
                width: 20px;
                height: 20px;
            }
            """
        )
        f_layout.addWidget(self.chk_bring_up)

        r_outer.addWidget(r_footer)

        self.splitter.addWidget(left_panel)
        self.splitter.addWidget(right_panel)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self._restore_caisse_splitter()
        self.splitter.splitterMoved.connect(self._save_caisse_splitter)

        self.recent_bons_hub = CaisseRecentBonsHub(
            data_manager=self.data_manager,
            on_view_articles=self._show_articles_for_bon,
            embed_status_panel=False,
            parent=self,
        )
        self.recent_bons_hub.bonsCountChanged.connect(self._update_mode_switcher_counts)

        self.main_stack.addWidget(self.splitter)
        self.main_stack.addWidget(self.recent_bons_hub)
        self.main_stack.addWidget(self.recent_bons_hub.caisse_status_panel)
        root_layout.addWidget(self.main_stack, 1)

    def _on_caisse_mode_changed(self, mode_idx: int) -> None:
        if hasattr(self, "main_stack"):
            self.main_stack.setCurrentIndex(mode_idx)
        if mode_idx == 1 and hasattr(self, "recent_bons_hub"):
            self.recent_bons_hub.refresh_bons(fallback_orders=self._orders_queue)
        elif mode_idx == 2 and hasattr(self, "recent_bons_hub"):
            self.recent_bons_hub.refresh_caisse_status()

    def _update_mode_switcher_counts(self, recent_count: Optional[int] = None) -> None:
        if hasattr(self, "btn_mode_queue"):
            q_cnt = len(self._orders_queue or [])
            self.btn_mode_queue.setText(tr("desks.caisse.desk.mode_queue", count=q_cnt).replace("&", "&&"))
        if hasattr(self, "btn_mode_recent"):
            r_cnt = recent_count if recent_count is not None else len(getattr(self.recent_bons_hub, "_all_bons", []))
            self.btn_mode_recent.setText(tr("desks.caisse.desk.mode_recent", count=r_cnt).replace("&", "&&"))
        if hasattr(self, "btn_mode_caisse_status"):
            self.btn_mode_caisse_status.setText(tr("desks.caisse.desk.mode_caisse_status").replace("&", "&&"))
        if hasattr(self, "btn_new_wallet_versement"):
            self.btn_new_wallet_versement.setText(tr("desks.caisse.desk.btn_new_wallet_versement"))
            self.btn_new_wallet_versement.setToolTip(tr("desks.caisse.desk.btn_new_wallet_versement_tip"))

    def _print_selected_queue_bon(self) -> None:
        if not self._selected_order:
            return
        print_bon_directly(self.data_manager, self._selected_order, parent_widget=self)

    def _show_articles_for_bon(self, bon: Dict[str, Any]) -> None:
        if not bon:
            return
        order_id = bon.get("Order_ID")
        lines = bon.get("lines")
        if not lines and self.data_manager and hasattr(self.data_manager, "bonds") and order_id:
            try:
                lines = self.data_manager.bonds.get_order_lines(order_id)
                bon["lines"] = lines
            except Exception as err:
                logger.error(f"Error loading order lines for articles dialog: {err}")
                lines = []
        dialog = OrderArticlesDialog(bon, parent=self, lines=lines)
        dialog.exec()

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_q.setText(tr("desks.caisse.desk.queue_title"))
        self.btn_remove_bon.setText(tr("desks.caisse.desk.btn_remove_bon"))
        self.btn_remove_bon.setToolTip(tr("desks.caisse.desk.btn_remove_bon_tooltip"))

        self.btn_filter_all.setToolTip(tr("desks.caisse.desk.chip_all_tooltip"))
        self.btn_filter_bc.setToolTip(tr("desks.caisse.desk.chip_bc_tooltip"))
        self.btn_filter_credit.setToolTip(tr("desks.caisse.desk.chip_credit_tooltip"))
        self.btn_filter_bl.setToolTip(tr("desks.caisse.desk.chip_bl_tooltip"))
        self.btn_filter_vrs.setToolTip(tr("desks.caisse.desk.chip_vrs_tooltip"))
        self._update_queue_summary_and_chips()

        self.txt_scan_bon.setPlaceholderText(tr("desks.caisse.desk.scan_placeholder"))
        self.btn_scan_find.setText(tr("desks.caisse.desk.btn_scan_find"))
        self.btn_clear_scan.setText(tr("desks.caisse.desk.btn_clear_scan"))
        self._update_scan_type_badge(self.txt_scan_bon.text())

        self.queue_table.setHorizontalHeaderLabels([
            tr("desks.caisse.desk.col_bon_no"),
            tr("desks.caisse.desk.col_client"),
            tr("desks.caisse.desk.col_bon_type"),
            tr("desks.caisse.desk.col_amount_ttc"),
            tr("desks.caisse.desk.col_status"),
        ])
        if self.queue_table.horizontalHeaderItem(3) is not None:
            self.queue_table.horizontalHeaderItem(3).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.queue_table.setToolTip("")

        self.lbl_settle.setText(tr("desks.caisse.desk.settle_title"))
        self.btn_view_articles.setToolTip(tr("desks.caisse.desk.btn_view_articles_tooltip"))
        if hasattr(self, "btn_print_selected_bon"):
            self.btn_print_selected_bon.setText(tr("desks.caisse.desk.btn_print_bon"))
            self.btn_print_selected_bon.setToolTip(
                tr("desks.caisse.desk.btn_print_bon_tooltip")
                if self._selected_order
                else tr("desks.caisse.desk.btn_print_bon_disabled_tip")
            )
        self._update_mode_switcher_counts()
        self.btn_inspect_wallet.setText(tr("desks.caisse.desk.btn_inspect_wallet"))
        self.btn_inspect_wallet.setToolTip(tr("desks.caisse.desk.btn_inspect_wallet_tooltip"))
        self.cb_wallet.setText(tr("desks.caisse.desk.cb_wallet"))
        self.btn_use_versement.setText(tr("desks.caisse.desk.btn_use_versement"))
        self.btn_use_versement.setToolTip(tr("desks.caisse.desk.btn_use_versement_tooltip"))
        self.btn_clear_applied_versement.setToolTip(tr("desks.caisse.desk.btn_clear_applied_versement_tooltip"))

        self.lbl_montant_cap.setText(tr("desks.caisse.desk.lbl_montant_cap"))
        self.lbl_reste_cap.setText(tr("desks.caisse.desk.lbl_reste_cap"))
        self.lbl_m.setText(tr("desks.caisse.desk.lbl_payment_method"))

        pm_keys = {
            "Cash": ("desks.caisse.desk.pm_cash", "desks.caisse.desk.pm_cash_tooltip"),
            "BaridiMob": ("desks.caisse.desk.pm_baridimob", "desks.caisse.desk.pm_baridimob_tooltip"),
            "TPE": ("desks.caisse.desk.pm_tpe", "desks.caisse.desk.pm_tpe_tooltip"),
            "CCP": ("desks.caisse.desk.pm_ccp", "desks.caisse.desk.pm_ccp_tooltip"),
        }
        for code, (lbl_k, tip_k) in pm_keys.items():
            pm_btn = self.payment_method_buttons.get(code)
            if pm_btn is not None:
                pm_btn.setText(tr(lbl_k))
                pm_btn.setToolTip(tr(tip_k))
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.retranslate_ui()

        self.lbl_c.setText(tr("desks.caisse.desk.lbl_cash_received"))
        self.btn_exact_cash.setText(tr("desks.caisse.desk.btn_exact_cash"))
        self.btn_exact_cash.setToolTip(tr("desks.caisse.desk.btn_exact_cash_tooltip"))

        self.btn_val_bon_c.setText(tr("desks.caisse.desk.btn_val_bon_c"))
        self.btn_val_bon_c.setToolTip(tr("desks.caisse.desk.btn_val_bon_c_tooltip"))
        self.btn_val_credit.setText(tr("desks.caisse.desk.btn_val_credit"))
        self.btn_val_livraison.setText(tr("desks.caisse.desk.btn_val_livraison"))
        self.btn_val_livraison.setToolTip(tr("desks.caisse.desk.btn_val_livraison_tooltip"))
        self.btn_val_livraison_cod_later.setText(tr("desks.caisse.desk.btn_val_livraison_cod_later"))
        if hasattr(self, "chk_caisse_urgent"):
            is_ar = is_rtl()
            self.chk_caisse_urgent.setText(
                "مستعجل — أولوية الإخراج" if is_ar else "Urgent — Priorité Sortie"
            )
            self.chk_caisse_urgent.setToolTip(
                "يظهر في أعلى قائمة إخراج المخزن" if is_ar else "Apparaît en tête de Sortie Magasin"
            )
        if hasattr(self, "chk_bring_up"):
            self.chk_bring_up.setText(
                f"{tr('desks.caisse.desk.chk_bring_up')}  •  تجهيز سريع (إشعار فوري)"
                if is_rtl()
                else f"{tr('desks.caisse.desk.chk_bring_up')}  •  Préparation rapide"
            )
            self.chk_bring_up.setToolTip(tr("desks.caisse.desk.chk_bring_up_tip"))
        self.btn_val_livraison_cod_later.setToolTip(tr("desks.caisse.desk.btn_val_livraison_cod_later_tooltip"))

        if hasattr(self, "lbl_bon_mode"):
            self.lbl_bon_mode.setText(tr("desks.caisse.desk.lbl_bon_mode"))
        for b_code, m_btn in getattr(self, "bon_mode_buttons", {}).items():
            m_btn.setText(tr(f"desks.caisse.desk.mode_chip_{b_code}"))
            m_btn.setToolTip(tr(f"desks.caisse.desk.mode_chip_{b_code}_tip"))

        self._populate_queue_table()
        self._refresh_selected_order_labels()
        self._update_action_buttons_for_order()
        self._recalculate_amounts()

    def _restore_caisse_splitter(self) -> None:
        try:
            saved = QSettings("StockLamPlus", "CashierDesk").value("splitter_sizes")
            if isinstance(saved, list) and len(saved) == 2:
                sizes = [int(s) for s in saved]
                if sizes[0] >= 340 and sizes[1] >= 420:
                    self.splitter.setSizes(sizes)
                    return
        except Exception:
            pass
        self.splitter.setSizes([560, 480])

    def _save_caisse_splitter(self) -> None:
        try:
            QSettings("StockLamPlus", "CashierDesk").setValue("splitter_sizes", self.splitter.sizes())
        except Exception:
            pass

    def _on_payment_method_clicked(self, btn: QPushButton) -> None:
        base_code = str(btn.property("payment_code") or "Cash")
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.refresh_accounts()
            self.sub_account_picker.sync_for_type(base_code)
            self._selected_payment_method = self.sub_account_picker.selected_code(base_code)
        else:
            self._selected_payment_method = base_code

    def _on_sub_account_changed(self) -> None:
        checked = self.payment_method_group.checkedButton() if hasattr(self, "payment_method_group") else None
        base_code = str(checked.property("payment_code") or "Cash") if checked is not None else "Cash"
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self._selected_payment_method = self.sub_account_picker.selected_code(base_code)

    def selected_payment_method(self) -> str:
        """Returns the currently selected payment method or specific sub-account code (e.g. 'CCP_2', 'TPE_2')."""
        checked = self.payment_method_group.checkedButton() if hasattr(self, "payment_method_group") else None
        base_code = str(checked.property("payment_code") or "Cash") if checked is not None else str(getattr(self, "_selected_payment_method", "Cash") or "Cash")
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            return self.sub_account_picker.selected_code(base_code)
        return base_code

    def set_payment_method(self, code: str) -> None:
        """Programmatically selects a payment method tile (and specific CCP/TPE sub-account if passed)."""
        from database.treasury_manager import normalize_treasury_method

        raw = str(code or "Cash").strip() or "Cash"
        base = raw if raw in self.payment_method_buttons else normalize_treasury_method(raw)
        btn = self.payment_method_buttons.get(base)
        if btn is not None:
            btn.setChecked(True)
            if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
                self.sub_account_picker.refresh_accounts()
                self.sub_account_picker.sync_for_type(base, preferred_code=raw)
                self._selected_payment_method = self.sub_account_picker.selected_code(base)
            else:
                self._selected_payment_method = raw

    def _parse_cash_input(self) -> float:
        """Parses numeric cash input tolerating spaces and French decimal commas."""
        raw = (self.txt_cash.text() if hasattr(self, "txt_cash") else "").strip()
        if not raw:
            return 0.0
        normalized = raw.replace("\u00a0", "").replace(" ", "").replace(",", ".")
        try:
            return max(0.0, float(normalized))
        except ValueError:
            return 0.0

    def _on_type_chip_clicked(self, btn: QPushButton) -> None:
        self._active_type_filter = str(btn.property("filter_code") or "ALL")
        self._filter_queue_table(self.txt_scan_bon.text().strip() if hasattr(self, "txt_scan_bon") else "")

    def _effective_bond_type(self) -> str:
        if self._target_bond_type:
            return str(self._target_bond_type).upper()
        if self._selected_order:
            return str(self._selected_order.get("Bond_Type") or "BON_C").upper()
        return "BON_C"

    def _ensure_livraison_delivery_mode(self, order_dict: Optional[Dict[str, Any]]) -> None:
        """Rule: any PL (BON_LIVRAISON) order is automatically tagged WITH_DELIVERY (livraison)."""
        if isinstance(order_dict, dict):
            order_dict["Delivery_Mode"] = "WITH_DELIVERY"

    def _on_bon_mode_clicked(self, btn: QPushButton) -> None:
        if not self._selected_order:
            return
        code = str(btn.property("bon_mode_code") or "BON_C").upper()
        self._target_bond_type = code
        if code == "BON_LIVRAISON":
            self._ensure_livraison_delivery_mode(self._selected_order)
        if hasattr(self, "_sync_transport_fee_from_order"):
            self._sync_transport_fee_from_order(self._selected_order)
        # Rule: any full amount in all cases is PC (BON_C).
        # If switching from PC (which pre-fills full amount) to a non-PC mode while full amount is entered, reset cash to 0.
        if code != "BON_C":
            base_due = self._get_active_base_due()
            w_ded = self._get_wallet_deduction()
            cash_val = self._parse_cash_input()
            if base_due > 0.01 and (cash_val + w_ded) >= (base_due - 0.01):
                if hasattr(self, "txt_cash"):
                    self.txt_cash.blockSignals(True)
                    self.txt_cash.setText("0")
                    self.txt_cash.blockSignals(False)
        self._refresh_selected_order_labels()
        self._update_action_buttons_for_order()
        self._recalculate_amounts()

    def _sync_bon_mode_strip(self) -> None:
        if not hasattr(self, "bon_mode_strip"):
            return
        has_order = self._selected_order is not None
        status = str((self._selected_order or {}).get("Status") or "").upper()
        can_switch = has_order and status == "CONFIRMED_PENDING_PAYMENT"
        self.bon_mode_strip.setVisible(can_switch)
        eff_type = self._effective_bond_type()
        for b_code, m_btn in self.bon_mode_buttons.items():
            m_btn.setEnabled(can_switch)
            m_btn.blockSignals(True)
            m_btn.setChecked(can_switch and b_code == eff_type)
            m_btn.blockSignals(False)

    def _add_quick_cash(self, delta: int) -> None:
        raw = (self.txt_cash.text() or "").strip().replace(" ", "").replace(",", ".")
        try:
            cur = float(raw) if raw else 0.0
        except ValueError:
            cur = 0.0
        nxt = max(0.0, cur + float(delta))
        self.txt_cash.setText(f"{nxt:.0f}" if nxt.is_integer() else f"{nxt:.2f}")

    def _fill_exact_amount(self) -> None:
        self._recalculate_amounts()
        due = max(0.0, float(getattr(self, "_current_remaining_due", 0.0)))
        if due.is_integer():
            self.txt_cash.setText(str(int(due)))
        else:
            self.txt_cash.setText(f"{due:.2f}")
        # Selecting Exact (full amount) on any pending bon switches it automatically to PC (BON_C)
        if self._selected_order is not None:
            status = str(self._selected_order.get("Status") or "").upper()
            if status == "CONFIRMED_PENDING_PAYMENT" and self._effective_bond_type() != "BON_C":
                self._target_bond_type = "BON_C"
                self._sync_bon_mode_strip()
                self._refresh_selected_order_labels()
                self._update_action_buttons_for_order()
                self._recalculate_amounts()
        self.txt_cash.setFocus()
        self.txt_cash.selectAll()

    def _add_cash_increment(self, delta: int) -> None:
        cur = self._parse_cash_input()
        new_val = max(0.0, cur + delta)
        self.txt_cash.setText(str(int(new_val)) if new_val.is_integer() else f"{new_val:.2f}")

    def _on_touch_numpad_key(self, key: str) -> None:
        """Handles touch keypad input directly into Montant Reçu (txt_cash)."""
        if key == "✓":
            self._trigger_primary_validation()
            return
        if not self.txt_cash.isEnabled():
            return
        if key == "Exact":
            self._fill_exact_amount()
            return
        if key == "C":
            self.txt_cash.setText("0")
            return
        raw = self.txt_cash.text().strip().replace(" ", "").replace(",", ".")
        if key == "⌫":
            next_val = raw[:-1] if len(raw) > 1 else "0"
            self.txt_cash.setText(next_val or "0")
            return
        if key == ".":
            if "." not in raw:
                self.txt_cash.setText((raw or "0") + ".")
            return
        # Numeric keys ('0'-'9', '00', '000')
        if raw in ("", "0"):
            self.txt_cash.setText("0" if set(key) == {"0"} else key)
        else:
            if len(raw) < 12:
                self.txt_cash.setText(raw + key)

    def _trigger_primary_validation(self) -> None:
        """Executes the active primary validation button when pressing Enter in Montant Reçu."""
        if not self._selected_order:
            return
        if not self.btn_val_bon_c.isHidden() and self.btn_val_bon_c.isEnabled():
            self._finalize_bon_c()
        elif not self.btn_val_livraison.isHidden() and self.btn_val_livraison.isEnabled():
            self._handle_bon_livraison()
        elif not self.btn_val_credit.isHidden() and self.btn_val_credit.isEnabled():
            self._authorize_bon_credit()

    def _update_queue_summary_and_chips(self) -> None:
        orders = self._orders_queue or []
        total_ttc = sum(float(o.get("Total_Amount_TTC") or 0.0) for o in orders)
        cnt_all = len(orders)
        cnt_bc = sum(1 for o in orders if str(o.get("Bond_Type") or "BON_C").upper() == "BON_C")
        cnt_cr = sum(1 for o in orders if str(o.get("Bond_Type") or "").upper() == "BON_CREDIT")
        cnt_bl = sum(1 for o in orders if str(o.get("Bond_Type") or "").upper() == "BON_LIVRAISON")
        cnt_vrs = sum(1 for o in orders if str(o.get("Bond_Type") or "").upper() == "BON_VERSEMENT")

        if hasattr(self, "lbl_queue_summary"):
            if cnt_all == 0:
                self.lbl_queue_summary.setText(tr("desks.caisse.desk.queue_summary_zero"))
            elif cnt_all == 1:
                self.lbl_queue_summary.setText(
                    tr("desks.caisse.desk.queue_summary_one", count=cnt_all, amount=format_money(total_ttc))
                )
            else:
                self.lbl_queue_summary.setText(
                    tr("desks.caisse.desk.queue_summary_many", count=cnt_all, amount=format_money(total_ttc))
                )
        if hasattr(self, "btn_filter_all"):
            self.btn_filter_all.setText(tr("desks.caisse.desk.chip_all", count=cnt_all))
            self.btn_filter_bc.setText(tr("desks.caisse.desk.chip_bc", count=cnt_bc))
            self.btn_filter_credit.setText(tr("desks.caisse.desk.chip_credit", count=cnt_cr))
            self.btn_filter_bl.setText(tr("desks.caisse.desk.chip_bl", count=cnt_bl))
            self.btn_filter_vrs.setText(tr("desks.caisse.desk.chip_vrs", count=cnt_vrs))

    def refresh_queue(self) -> None:
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.refresh_accounts()
        orders: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "bonds"):
            try:
                res = self.data_manager.bonds.get_caisse_order_queue()
                if isinstance(res, list):
                    orders = res
            except Exception as err:
                logger.error(f"Error fetching caisse queue: {err}")
                orders = []

        if not orders and self.data_manager is None and os.environ.get("PYTEST_CURRENT_TEST"):
            dummy_orders = getattr(self, "_pytest_dummy_orders", None)
            if dummy_orders is None:
                dummy_orders = [
                    {
                        "Order_ID": 42,
                        "Order_Number": "1-PC-0042",
                        "Client_ID": 1,
                        "Client_Name": "Client Standard",
                        "Bond_Type": "BON_C",
                        "Total_Amount_TTC": 115000.0,
                        "Status": "CONFIRMED_PENDING_PAYMENT",
                        "Credit_Limit": 500000.0,
                        "Current_Debt": 0.0,
                    },
                    {
                        "Order_ID": 43,
                        "Order_Number": "2-CR-0043",
                        "Client_ID": 2,
                        "Client_Name": "Client Crédit",
                        "Bond_Type": "BON_CREDIT",
                        "Total_Amount_TTC": 85000.0,
                        "Status": "CONFIRMED_PENDING_PAYMENT",
                        "Credit_Limit": 300000.0,
                        "Current_Debt": 50000.0,
                    },
                    {
                        "Order_ID": 44,
                        "Order_Number": "3-PL-0044",
                        "Client_ID": 3,
                        "Client_Name": "Client Livraison",
                        "Bond_Type": "BON_LIVRAISON",
                        "Total_Amount_TTC": 42000.0,
                        "Status": "CONFIRMED_PENDING_PAYMENT",
                        "Credit_Limit": 200000.0,
                        "Current_Debt": 0.0,
                    },
                ]
                self._pytest_dummy_orders = dummy_orders
            orders = [o for o in dummy_orders if str(o.get("Status") or "").upper() != "CANCELLED"]

        orders = [
            o for o in orders
            if str(o.get("Status") or "").upper() not in ("CANCELLED", "PAID", "PAID_PENDING_DISPATCH", "COMPLETED", "DISPATCHED")
        ]
        self._orders_queue = orders
        self._update_queue_summary_and_chips()
        self._populate_queue_table()
        if hasattr(self, "recent_bons_hub"):
            self.recent_bons_hub.refresh_bons(fallback_orders=orders)
        self._update_mode_switcher_counts()

        self.queueUpdated.emit()
        if hasattr(self, "txt_scan_bon") and (self.txt_scan_bon.text().strip() or self._active_type_filter != "ALL"):
            self._filter_queue_table(self.txt_scan_bon.text().strip())
        elif orders and self.queue_table.rowCount() > 0:
            self.queue_table.blockSignals(True)
            self.queue_table.selectRow(0)
            self.queue_table.setCurrentCell(0, 0)
            self.queue_table.blockSignals(False)
            self._on_order_selected()
        else:
            self._selected_order = None
            self._current_remaining_due = 0.0
            if hasattr(self, "lbl_selected_info"):
                self.lbl_selected_info.setText(tr("desks.caisse.desk.lbl_empty_queue"))
            if hasattr(self, "lbl_order_type_pill"):
                self.lbl_order_type_pill.setVisible(False)
            if hasattr(self, "chk_caisse_urgent"):
                self._syncing_urgent_chk = True
                self.chk_caisse_urgent.setChecked(False)
                self.chk_caisse_urgent.setVisible(False)
                self._syncing_urgent_chk = False
            if hasattr(self, "txt_cash_received"):
                self.txt_cash_received.blockSignals(True)
                self.txt_cash_received.setText("0")
                self.txt_cash_received.blockSignals(False)
            if hasattr(self, "btn_view_articles"):
                self.btn_view_articles.setEnabled(False)
                self.btn_view_articles.setText(tr("desks.caisse.desk.btn_view_articles"))
            if hasattr(self, "btn_print_selected_bon"):
                self.btn_print_selected_bon.setEnabled(False)
            if hasattr(self, "btn_remove_bon"):
                self.btn_remove_bon.setEnabled(False)
            self._update_action_buttons_for_order()
            self._recalculate_amounts()

    def _populate_queue_table(self) -> None:
        if not hasattr(self, "queue_table"):
            return
        selected_oid = self._selected_order.get("Order_ID") if self._selected_order else None
        self.queue_table.blockSignals(True)
        self.queue_table.setRowCount(0)
        reselect_row = -1
        for row_idx, ord_item in enumerate(self._orders_queue or []):
            row = self.queue_table.rowCount()
            self.queue_table.insertRow(row)

            oid = ord_item.get("Order_ID")
            if selected_oid is not None and oid == selected_oid:
                reselect_row = row_idx

            raw_num = str(ord_item.get("Order_Number") or "")
            disp_num = f"\u2066{raw_num}\u2069" if (is_rtl() and raw_num) else raw_num
            it_num = QTableWidgetItem(disp_num)
            it_num.setData(Qt.UserRole, oid)
            it_num.setFont(QFont("Segoe UI", 11, QFont.Bold))
            self.queue_table.setItem(row, 0, it_num)

            it_cli = QTableWidgetItem(str(ord_item.get("Client_Name") or ""))
            it_cli.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
            self.queue_table.setItem(row, 1, it_cli)

            raw_type = str(ord_item.get("Bond_Type") or "BON_C").upper()
            type_pill_map = {
                "BON_C": ("#ECFDF5", "#047857", "#A7F3D0", "● "),
                "BON_CREDIT": ("#FFFBEB", "#B45309", "#FDE68A", "● "),
                "BON_LIVRAISON": ("#EFF6FF", "#1D4ED8", "#BFDBFE", "● "),
                "BON_VERSEMENT": ("#F5F3FF", "#6D28D9", "#DDD6FE", "● "),
            }
            t_bg, t_fg, t_bd, t_dot = type_pill_map.get(raw_type, ("#F1F5F9", "#334155", "#CBD5E1", "● "))
            t_lbl = QLabel(f"{t_dot}{tr(f'desks.caisse.bond_types.{raw_type}', default=raw_type)}")
            t_lbl.setAlignment(Qt.AlignCenter)
            t_lbl.setStyleSheet(
                f"QLabel {{ background:{t_bg}; color:{t_fg}; border:1px solid {t_bd}; "
                "border-radius:10px; padding:2px 9px; font-size:11px; font-weight:800; }"
            )
            t_wrap = QWidget()
            t_wrap.setStyleSheet("background: transparent;")
            t_lay = QHBoxLayout(t_wrap)
            t_lay.setContentsMargins(4, 2, 4, 2)
            t_lay.setAlignment(Qt.AlignCenter)
            t_lay.addWidget(t_lbl)
            t_item = QTableWidgetItem("")
            t_lbl.ensurePolished()
            t_item.setSizeHint(QSize(t_lbl.sizeHint().width() + 14, 48))
            self.queue_table.setItem(row, 2, t_item)
            self.queue_table.setCellWidget(row, 2, t_wrap)

            it_ttc = QTableWidgetItem(f"{format_money(float(ord_item.get('Total_Amount_TTC') or 0.0))} DA")
            it_ttc.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_ttc.setFont(QFont("Segoe UI", 11, QFont.Bold))
            it_ttc.setForeground(QColor("#0F172A"))
            self.queue_table.setItem(row, 3, it_ttc)

            raw_status = str(ord_item.get("Status") or "")
            rem_amt = float(ord_item.get("Amount_Remaining_Credit") if ord_item.get("Amount_Remaining_Credit") is not None else (ord_item.get("Total_Amount_TTC") or 0.0))
            status_labels = {
                "CONFIRMED_PENDING_PAYMENT": f"⏳ {tr('desks.caisse.statuses.CONFIRMED_PENDING_PAYMENT')}",
                "PAID_PENDING_DISPATCH": f"✓ {tr('desks.caisse.statuses.PAID_PENDING_DISPATCH')}",
                "PARTIALLY_PAID": f"◐ {tr('desks.caisse.statuses.PARTIALLY_PAID')}",
                "APPROVED_LIVRAISON_PENDING_DISPATCH": (
                    f"🚚 {tr('desks.caisse.statuses.APPROVED_LIVRAISON_PENDING_DISPATCH_REM', amount=format_money(rem_amt))}"
                    if rem_amt > 0.01
                    else f"✓ {tr('desks.caisse.statuses.APPROVED_LIVRAISON_PENDING_DISPATCH_PAID')}"
                ),
                "PARTIALLY_DISPATCHED": f"◐ {tr('desks.caisse.statuses.PARTIALLY_DISPATCHED', amount=format_money(rem_amt))}",
                "DISPATCHED_PENDING_COD": f"💰 {tr('desks.caisse.statuses.DISPATCHED_PENDING_COD')}",
            }
            st_palette = {
                "CONFIRMED_PENDING_PAYMENT": ("#FFFBEB", "#B45309", "#FCD34D"),
                "PAID_PENDING_DISPATCH": ("#ECFDF5", "#047857", "#6EE7B7"),
                "PARTIALLY_PAID": ("#FFF7ED", "#C2410C", "#FDBA74"),
                "APPROVED_LIVRAISON_PENDING_DISPATCH": ("#FFFBEB", "#B45309", "#FCD34D") if rem_amt > 0.01 else ("#ECFDF5", "#047857", "#6EE7B7"),
                "PARTIALLY_DISPATCHED": ("#FFF7ED", "#C2410C", "#FDBA74"),
                "DISPATCHED_PENDING_COD": ("#F5F3FF", "#6D28D9", "#C4B5FD"),
            }
            st_bg, st_fg, st_bd = st_palette.get(raw_status, ("#F1F5F9", "#334155", "#CBD5E1"))
            s_lbl = QLabel(status_labels.get(raw_status, raw_status))
            s_lbl.setAlignment(Qt.AlignCenter)
            s_lbl.setStyleSheet(
                f"QLabel {{ background:{st_bg}; color:{st_fg}; border:1px solid {st_bd}; "
                "border-radius:10px; padding:2px 9px; font-size:11px; font-weight:800; }"
            )
            s_wrap = QWidget()
            s_wrap.setStyleSheet("background: transparent;")
            s_lay = QHBoxLayout(s_wrap)
            s_lay.setContentsMargins(4, 2, 4, 2)
            s_lay.setAlignment(Qt.AlignCenter)
            s_lay.addWidget(s_lbl)
            s_item = QTableWidgetItem("")
            s_lbl.ensurePolished()
            s_item.setSizeHint(QSize(s_lbl.sizeHint().width() + 14, 48))
            self.queue_table.setItem(row, 4, s_item)
            self.queue_table.setCellWidget(row, 4, s_wrap)

        if reselect_row >= 0:
            self.queue_table.selectRow(reselect_row)
            self.queue_table.setCurrentCell(reselect_row, 0)
        self.queue_table.blockSignals(False)

    def _update_action_buttons_for_order(self) -> None:
        """Dynamically shows only the action button(s) matching the active Bon type."""
        if not hasattr(self, "btn_val_bon_c"):
            return

        if not self._selected_order:
            self._sync_bon_mode_strip()
            self.btn_val_bon_c.setVisible(False)
            self.btn_val_credit.setVisible(False)
            self.btn_val_livraison.setText(tr("desks.caisse.desk.btn_val_livraison"))
            self.btn_val_livraison.setEnabled(True)
            self.btn_val_livraison.setVisible(False)
            if hasattr(self, "btn_val_livraison_cod_later"):
                self.btn_val_livraison_cod_later.setVisible(False)
            if hasattr(self, "chk_bring_up"):
                self.chk_bring_up.setChecked(False)
                self.chk_bring_up.setVisible(False)
            if hasattr(self, "transport_fee_strip"):
                self.transport_fee_strip.setVisible(False)
                self._transport_fee_da = 0
            return

        b_type = self._effective_bond_type()
        status = str(self._selected_order.get("Status") or "").upper()
        _cli_low = str(self._selected_order.get("Client_Name") or "").strip().lower()
        _is_comptoir = any(tok in _cli_low for tok in ("comptoir", "passager", "عابر"))
        if hasattr(self, "wallet_box"):
            self.wallet_box.setVisible(not _is_comptoir)
        if _is_comptoir and hasattr(self, "chk_apply_wallet"):
            self.chk_apply_wallet.setChecked(False)
        self._sync_bon_mode_strip()
        if hasattr(self, "chk_bring_up"):
            is_pc_mode = b_type == "BON_C"
            self.chk_bring_up.setVisible(is_pc_mode)
            if not is_pc_mode:
                self.chk_bring_up.setChecked(False)

        if b_type == "BON_C":
            self.btn_val_bon_c.setText(tr("desks.caisse.desk.btn_val_bon_c"))
            self.btn_val_bon_c.setToolTip(tr("desks.caisse.desk.btn_val_bon_c_tooltip"))
            self.btn_val_bon_c.setVisible(True)
            self.btn_val_credit.setVisible(False)
            self.btn_val_livraison.setVisible(False)
            self.btn_val_livraison_cod_later.setVisible(False)
        elif b_type == "BON_VERSEMENT":
            self.btn_val_bon_c.setText(tr("desks.caisse.desk.btn_val_bon_versement"))
            self.btn_val_bon_c.setToolTip(tr("desks.caisse.desk.btn_val_bon_versement_tooltip"))
            self.btn_val_bon_c.setVisible(True)
            self.btn_val_credit.setVisible(False)
            self.btn_val_livraison.setVisible(False)
            self.btn_val_livraison_cod_later.setVisible(False)
        elif b_type == "BON_CREDIT":
            self.btn_val_bon_c.setVisible(False)
            self.btn_val_credit.setVisible(True)
            self.btn_val_livraison.setVisible(False)
            self.btn_val_livraison_cod_later.setVisible(False)
        elif b_type == "BON_LIVRAISON":
            self.btn_val_bon_c.setVisible(False)
            self.btn_val_credit.setVisible(False)
            if status == "CONFIRMED_PENDING_PAYMENT":
                self.btn_val_livraison.setText(
                    tr("desks.caisse.desk.btn_val_livraison_advance").replace("&", "&&")
                )
                self.btn_val_livraison.setEnabled(True)
                self.btn_val_livraison.setVisible(True)
                self.btn_val_livraison_cod_later.setVisible(True)
            else:
                self.btn_val_livraison_cod_later.setVisible(False)
                rem_cod = float(
                    self._selected_order.get("Amount_Remaining_Credit")
                    if self._selected_order.get("Amount_Remaining_Credit") is not None
                    else 0.0
                )
                if rem_cod > 0.01:
                    self.btn_val_livraison.setText(
                        tr("desks.caisse.desk.btn_val_livraison_settle").replace("&", "&&")
                    )
                    self.btn_val_livraison.setEnabled(True)
                else:
                    self.btn_val_livraison.setText(tr("desks.caisse.desk.btn_val_livraison_paid_wait"))
                    self.btn_val_livraison.setEnabled(False)
                self.btn_val_livraison.setVisible(True)
        else:
            self.btn_val_bon_c.setVisible(True)
            self.btn_val_credit.setVisible(False)
            self.btn_val_livraison.setVisible(False)
            self.btn_val_livraison_cod_later.setVisible(False)
        self._sync_cod_later_button_state()

    def _sync_cod_later_button_state(self) -> None:
        """Video 4 guard: disallow 'Paiement à la livraison (0 DA)' when any payment/advance is entered."""
        btn = getattr(self, "btn_val_livraison_cod_later", None)
        if btn is None:
            return
        has_payment = self._parse_cash_input() > 0.009 or self._get_wallet_deduction() > 0.009
        btn.setEnabled(not has_payment)
        btn.setToolTip(
            tr("desks.caisse.desk.btn_cod_later_disabled_tip")
            if has_payment
            else tr("desks.caisse.desk.btn_val_livraison_cod_later_tooltip")
        )

    def _on_queue_context_menu(self, pos) -> None:
        idx = self.queue_table.indexAt(pos)
        if not idx.isValid():
            return
        self.queue_table.selectRow(idx.row())
        self._on_order_selected()
        order = self._selected_order
        if not order:
            return
        paid = float(order.get("Amount_Paid_Total") or order.get("Paid_Amount") or order.get("Deposit_Paid") or 0.0)
        if paid > 0.01:
            return
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; padding:4px; font-size:14.5px; }"
            "QMenu::item { padding:8px 14px; border-radius:6px; font-weight:700; color:#DC2626; }"
            "QMenu::item:selected { background:#FEE2E2; }"
        )
        act_del = menu.addAction(get_duotone_icon("trash", 14), "حذف البون (Supprimer — غير مدفوع)")
        if menu.exec(self.queue_table.viewport().mapToGlobal(pos)) == act_del:
            self._remove_selected_bon()

    def _on_caisse_urgent_toggled(self, checked: bool) -> None:
        if getattr(self, "_syncing_urgent_chk", False):
            return
        order = self._selected_order or {}
        oid = int(order.get("Order_ID") or 0)
        if not oid or not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
        try:
            self.data_manager.bonds.set_delivery_urgent_flag(oid, enabled=bool(checked), user_id=uid)
            notes = str(order.get("Delivery_Notes") or "")
            lines = [ln.strip() for ln in notes.splitlines() if ln.strip() and "[URGENT]" not in ln]
            if checked:
                lines.insert(0, "[URGENT]")
            order["Delivery_Notes"] = "\n".join(lines).strip()
            self.queueUpdated.emit()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _on_order_selected(self) -> None:
        row = self.queue_table.currentRow()
        if row < 0 and self.queue_table.selectionModel():
            sel_rows = self.queue_table.selectionModel().selectedRows()
            if sel_rows:
                row = sel_rows[0].row()
        if row < 0:
            self._selected_order = None
            self._target_bond_type = None
            self._current_remaining_due = 0.0
            self._refresh_selected_order_labels()
            if hasattr(self, "chk_caisse_urgent"):
                self._syncing_urgent_chk = True
                self.chk_caisse_urgent.setChecked(False)
                self.chk_caisse_urgent.setVisible(False)
                self._syncing_urgent_chk = False
            if hasattr(self, "lbl_change_due"):
                self.lbl_change_due.setVisible(False)
            self._update_action_buttons_for_order()
            self._recalculate_amounts()
            return

        it = self.queue_table.item(row, 0)
        order_id = it.data(Qt.UserRole) if it else None

        ord_item = None
        if order_id is not None:
            for item in self._orders_queue:
                if item.get("Order_ID") == order_id:
                    ord_item = item
                    break
        if not ord_item and row < len(self._orders_queue):
            ord_item = self._orders_queue[row]

        if not ord_item:
            self._selected_order = None
            self._target_bond_type = None
            self._current_remaining_due = 0.0
            self._refresh_selected_order_labels()
            if hasattr(self, "chk_caisse_urgent"):
                self._syncing_urgent_chk = True
                self.chk_caisse_urgent.setChecked(False)
                self.chk_caisse_urgent.setVisible(False)
                self._syncing_urgent_chk = False
            if hasattr(self, "lbl_change_due"):
                self.lbl_change_due.setVisible(False)
            self._update_action_buttons_for_order()
            self._recalculate_amounts()
            return

        self._selected_order = ord_item
        self._target_bond_type = str(ord_item.get("Bond_Type") or "BON_C").upper()
        if hasattr(self, "chk_caisse_urgent"):
            st_up = str(ord_item.get("Status") or "").upper()
            is_deliv_sel = self._is_order_with_delivery(ord_item)
            show_urg = is_deliv_sel and st_up not in ("CANCELLED", "COMPLETED", "DISPATCHED_PENDING_COD")
            self._syncing_urgent_chk = True
            self.chk_caisse_urgent.setVisible(show_urg)
            self.chk_caisse_urgent.setChecked(show_urg and "[URGENT]" in str(ord_item.get("Delivery_Notes") or ""))
            self._syncing_urgent_chk = False
        self._sync_transport_fee_from_order(ord_item)
        if hasattr(self, "btn_remove_bon"):
            self.btn_remove_bon.setVisible(False)
        if self._target_bond_type == "BON_LIVRAISON":
            self._ensure_livraison_delivery_mode(ord_item)
        cid = int(ord_item.get("Client_ID") or 1)

        if self.data_manager and hasattr(self.data_manager, "bonds"):
            self._wallet_info = self.data_manager.bonds.get_client_wallet(cid)
        else:
            self._wallet_info = {
                "current_balance": 45000.0,
                "real_deposit_balance": 20000.0,
                "virtual_credit_balance": 25000.0,
            }

        self._refresh_selected_order_labels()
        self._custom_wallet_source = None
        self._custom_wallet_amount = 0.0
        if hasattr(self, "applied_versement_row"):
            self.applied_versement_row.setVisible(False)
        if hasattr(self, "cb_wallet"):
            self.cb_wallet.blockSignals(True)
            self.cb_wallet.setChecked(False)
            self.cb_wallet.blockSignals(False)
        tot = float(ord_item.get("Total_Amount_TTC") or 0.0)
        raw_st = str(ord_item.get("Status") or "")
        if raw_st in ("DISPATCHED_PENDING_COD", "APPROVED_LIVRAISON_PENDING_DISPATCH", "PARTIALLY_DISPATCHED"):
            rem_cod = float(ord_item.get("Amount_Remaining_Credit") if ord_item.get("Amount_Remaining_Credit") is not None else tot)
            self.txt_cash.setText(str(int(rem_cod)) if rem_cod > 0 else "0")
        else:
            self.txt_cash.setText(str(int(tot)) if ord_item.get("Bond_Type") == "BON_C" else "0")
        self._update_action_buttons_for_order()
        self._recalculate_amounts()

    def _refresh_selected_order_labels(self) -> None:
        if not self._selected_order:
            if hasattr(self, "lbl_selected_info"):
                msg_key = (
                    "desks.caisse.desk.lbl_select_bon"
                    if self._orders_queue
                    else "desks.caisse.desk.lbl_empty_queue"
                )
                self.lbl_selected_info.setText(tr(msg_key))
            if hasattr(self, "lbl_order_type_pill"):
                self.lbl_order_type_pill.setVisible(False)
            if hasattr(self, "btn_view_articles"):
                self.btn_view_articles.setEnabled(False)
                self.btn_view_articles.setText(tr("desks.caisse.desk.btn_view_articles"))
            if hasattr(self, "btn_print_selected_bon"):
                self.btn_print_selected_bon.setEnabled(False)
                self.btn_print_selected_bon.setToolTip(tr("desks.caisse.desk.btn_print_bon_disabled_tip"))
            if hasattr(self, "lbl_wallet_details"):
                self.lbl_wallet_details.setText(
                    tr(
                        "desks.caisse.desk.wallet_details_html",
                        total=format_money(float(self._wallet_info.get("current_balance") or 0.0)),
                        real=format_money(float(self._wallet_info.get("real_deposit_balance") or 0.0)),
                        virt=format_money(float(self._wallet_info.get("virtual_credit_balance") or 0.0)),
                    )
                )
            return

        ord_item = self._selected_order
        orig_type = str(ord_item.get("Bond_Type") or "BON_C").upper()
        b_type = self._effective_bond_type()
        badge = BOND_TYPE_BADGES.get(b_type, BOND_TYPE_BADGES["BON_C"])
        if hasattr(self, "lbl_order_type_pill"):
            pill_lbl = tr(f"desks.caisse.bond_types.{b_type}", default=badge["label"])
            if b_type != orig_type:
                orig_code = _BON_SHORT_CODES.get(orig_type, orig_type)
                orig_full = tr(f"desks.caisse.bond_types.{orig_type}", default=orig_code)
                pill_lbl = f"{pill_lbl} ({tr('desks.caisse.desk.converted_from_tag', orig=orig_code)})"
                self.lbl_order_type_pill.setToolTip(
                    tr("desks.caisse.desk.converted_from_tag", orig=orig_full)
                )
            else:
                self.lbl_order_type_pill.setToolTip("")
            self.lbl_order_type_pill.setText(pill_lbl)
            self.lbl_order_type_pill.setStyleSheet(f"""
                background-color: {badge['bg']};
                color: {badge['fg']};
                border: 1px solid {badge['border']};
                border-radius: 5px;
                padding: 2px 9px;
                font-size: 13px;
                font-weight: 800;
            """)
            self.lbl_order_type_pill.setVisible(True)

        lines = ord_item.get("lines") or []
        nb_lines = len(lines)
        tot_units = sum(int(l.get("Quantity_Ordered") or 0) for l in lines)
        articles_txt = (
            tr("desks.caisse.desk.selected_articles", lines=nb_lines, units=tot_units)
            if nb_lines > 0
            else ""
        )

        tot = float(ord_item.get("Total_Amount_TTC") or 0.0)
        paid_so_far = float(ord_item.get("Amount_Paid_So_Far") or 0.0)
        paid_info = (
            tr("desks.caisse.desk.selected_paid_info", amount=format_money(paid_so_far))
            if paid_so_far > 0.01
            else ""
        )
        total_ttc_html = tr(
            "desks.caisse.desk.selected_total_ttc",
            color=BRAND_TEAL,
            amount=format_money(tot),
        )
        self.lbl_selected_info.setText(
            f"<span style='font-size:15px; font-weight:800; color:{TEXT_PRIMARY};'>{ord_item.get('Order_Number')}</span>"
            f"  —  <b>{ord_item.get('Client_Name')}</b><br>"
            f"{total_ttc_html}"
            f"{paid_info}"
            f"<span style='font-size:13px; color:{TEXT_MUTED};'>{articles_txt}</span>"
        )
        if hasattr(self, "btn_view_articles"):
            self.btn_view_articles.setEnabled(True)
            self.btn_view_articles.setText(
                tr("desks.caisse.desk.btn_view_articles_count", count=nb_lines)
                if nb_lines > 0
                else tr("desks.caisse.desk.btn_view_articles")
            )
        if hasattr(self, "btn_print_selected_bon"):
            self.btn_print_selected_bon.setEnabled(True)
            self.btn_print_selected_bon.setToolTip(tr("desks.caisse.desk.btn_print_bon_tooltip"))

        self.lbl_wallet_details.setText(
            tr(
                "desks.caisse.desk.wallet_details_selected_html",
                total=format_money(self._wallet_info["current_balance"]),
                text_body=TEXT_BODY,
                real=format_money(self._wallet_info["real_deposit_balance"]),
                virt=format_money(self._wallet_info["virtual_credit_balance"]),
            )
        )
        if self._custom_wallet_source in ("REAL", "VIRTUAL") and self._custom_wallet_amount > 0:
            type_key = "virtual_credit_balance" if self._custom_wallet_source == "VIRTUAL" else "real_deposit_balance"
            type_label = (
                tr("desks.caisse.desk.versement_virtual_label")
                if self._custom_wallet_source == "VIRTUAL"
                else tr("desks.caisse.desk.versement_real_label")
            )
            avail = max(0.0, float(self._wallet_info.get(type_key) or 0.0))
            rem_client = max(0.0, avail - self._custom_wallet_amount)
            self.lbl_applied_versement.setText(
                tr(
                    "desks.caisse.desk.applied_versement",
                    type_label=type_label,
                    amount=format_money(self._custom_wallet_amount),
                    rem=format_money(rem_client),
                )
            )

    def _on_table_cell_double_clicked(self, row: int, col: int) -> None:
        """Double-clicking any table cell displays the ordered products dialog."""
        self._show_order_articles_dialog()

    def _show_order_articles_dialog(self) -> None:
        """Display the modal dialog with purchased product details for the selected bon."""
        if not self._selected_order:
            return

        order_id = self._selected_order.get("Order_ID")
        lines = self._selected_order.get("lines")
        if not lines and self.data_manager and hasattr(self.data_manager, "bonds") and order_id:
            try:
                lines = self.data_manager.bonds.get_order_lines(order_id)
                self._selected_order["lines"] = lines
            except Exception as err:
                logger.error(f"Error loading order lines for articles dialog: {err}")
                lines = []

        dialog = OrderArticlesDialog(self._selected_order, parent=self, lines=lines)
        dialog.exec()

    # =========================================================================
    # BARCODE SCANNING, BON TYPE DETECTION & QUEUE MANAGEMENT (Task #5)
    # =========================================================================

    def _update_scan_type_badge(self, text: str) -> None:
        raw = (text or "").strip()
        if not raw:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_all_types"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #F1F5F9;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 4px;
                padding: 2px 10px;
                font-size: 13px;
                font-weight: 700;
            """)
            return

        up = raw.upper()
        is_comptant = up == "1" or up.startswith(("PC-", "1-PC", "BC-", "1-BC"))
        is_credit = up == "2" or up.startswith(("CR-", "2-CR", "BCR-", "2-BCR"))
        is_livraison = up == "3" or up.startswith(("PL-", "3-PL", "BLV-", "3-BLV"))
        is_versement = up == "4" or up.startswith(("VER-", "4-VER", "VRS-", "4-VRS"))

        if is_comptant:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_type_1"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #E6F4F1;
                color: #007572;
                border: 1.5px solid #007572;
                border-radius: 4px;
                padding: 2px 10px;
                font-size: 13px;
                font-weight: 800;
            """)
        elif is_credit:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_type_2"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #EFF6FF;
                color: #1D4ED8;
                border: 1.5px solid #2563EB;
                border-radius: 4px;
                padding: 2px 10px;
                font-size: 13px;
                font-weight: 800;
            """)
        elif is_livraison:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_type_3"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #FEF3C7;
                color: #B45309;
                border: 1.5px solid #D97706;
                border-radius: 4px;
                padding: 2px 10px;
                font-size: 13px;
                font-weight: 800;
            """)
        elif is_versement:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_type_4"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #ECFDF5;
                color: #047857;
                border: 1.5px solid #047857;
                border-radius: 4px;
                padding: 2px 10px;
                font-size: 13px;
                font-weight: 800;
            """)
        else:
            self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_search"))
            self.lbl_scan_type_badge.setStyleSheet("""
                background-color: #F8FAFC;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 4px;
                padding: 2px 10px;
                font-size: 13px;
                font-weight: 700;
            """)

    def _on_scan_text_changed(self, text: str) -> None:
        raw = (text or "").strip()
        self._update_scan_type_badge(raw)
        self._filter_queue_table(raw)

    def _filter_queue_table(self, query: str) -> None:
        q = (query or "").strip().upper()
        chip_type = str(getattr(self, "_active_type_filter", "ALL") or "ALL").upper()
        first_visible_row = -1
        exact_match_row = -1

        for row in range(self.queue_table.rowCount()):
            if row >= len(self._orders_queue):
                continue
            ord_item = self._orders_queue[row]
            ord_num = str(ord_item.get("Order_Number") or "").upper()
            client_name = str(ord_item.get("Client_Name") or "").upper()
            b_type = str(ord_item.get("Bond_Type") or "").upper()

            if chip_type != "ALL" and b_type != chip_type:
                self.queue_table.setRowHidden(row, True)
                continue

            if not q:
                show = True
            elif q == "1":
                show = b_type == "BON_C" or ("1" in ord_num) or ord_num.startswith("BC-")
            elif q == "2":
                show = b_type == "BON_CREDIT" or ("2" in ord_num) or ord_num.startswith("BCR-")
            elif q == "3":
                show = b_type == "BON_LIVRAISON" or ("3" in ord_num) or ord_num.startswith("BLV-")
            elif q == "4":
                show = b_type == "BON_VERSEMENT" or ("4" in ord_num) or ord_num.startswith("VRS-")
            else:
                line_codes = " ".join(
                    f"{ln.get('Barcode', '')} {ln.get('Manuf_Cat_No', '')}"
                    for ln in (ord_item.get("lines") or [])
                ).upper()
                show = (
                    (q in ord_num)
                    or (q in client_name)
                    or (ord_num.replace("-", "") in q.replace("-", ""))
                    or (q in ord_num.replace("-", ""))
                    or (len(q) >= 3 and q in line_codes)
                )

            self.queue_table.setRowHidden(row, not show)
            if show:
                if first_visible_row == -1:
                    first_visible_row = row
                if q and (ord_num == q or ord_num.replace("-", "") == q.replace("-", "")):
                    exact_match_row = row

        if exact_match_row != -1:
            self.queue_table.selectRow(exact_match_row)
            item = self.queue_table.item(exact_match_row, 0)
            if item:
                self.queue_table.scrollToItem(item)
            self._on_order_selected()
        elif first_visible_row != -1 and q and len(q) >= 2:
            visible_count = sum(1 for r in range(self.queue_table.rowCount()) if not self.queue_table.isRowHidden(r))
            if visible_count == 1:
                self.queue_table.selectRow(first_visible_row)
                item = self.queue_table.item(first_visible_row, 0)
                if item:
                    self.queue_table.scrollToItem(item)
                self._on_order_selected()

    def _on_bon_scanned(self) -> None:
        raw = self.txt_scan_bon.text().strip()
        if not raw:
            return

        target_row = -1
        q = raw.upper()
        for row in range(self.queue_table.rowCount()):
            if row >= len(self._orders_queue):
                continue
            ord_item = self._orders_queue[row]
            ord_num = str(ord_item.get("Order_Number") or "").upper()
            client_name = str(ord_item.get("Client_Name") or "").upper()
            line_codes = " ".join(
                f"{ln.get('Barcode', '')} {ln.get('Manuf_Cat_No', '')}"
                for ln in (ord_item.get("lines") or [])
            ).upper()
            if (
                ord_num == q
                or ord_num.replace("-", "") == q.replace("-", "")
                or q in ord_num
                or q in client_name
                or (len(q) >= 3 and q in line_codes)
            ):
                target_row = row
                break

        if target_row != -1:
            self.queue_table.setRowHidden(target_row, False)
            self.queue_table.selectRow(target_row)
            item = self.queue_table.item(target_row, 0)
            if item:
                self.queue_table.scrollToItem(item)
            self._on_order_selected()

            # Focus appropriate validation control based on bond type
            b_type = str(self._orders_queue[target_row].get("Bond_Type") or "")
            if b_type == "BON_C":
                self.txt_cash.setFocus()
                self.txt_cash.selectAll()
            elif b_type == "BON_CREDIT":
                self.btn_val_credit.setFocus()
            elif b_type == "BON_LIVRAISON":
                self.btn_val_livraison.setFocus()
        else:
            # Refresh queue and try matching once more
            self.refresh_queue()
            self._filter_queue_table(raw)
            found = False
            for row in range(self.queue_table.rowCount()):
                if not self.queue_table.isRowHidden(row):
                    self.queue_table.selectRow(row)
                    self._on_order_selected()
                    found = True
                    break
            if not found:
                QMessageBox.warning(
                    self,
                    tr("desks.caisse.desk.msg_bon_not_found_title"),
                    tr("desks.caisse.desk.msg_bon_not_found_body", code=raw),
                )

    def _reset_scan_filter(self) -> None:
        self._active_type_filter = "ALL"
        if hasattr(self, "btn_filter_all"):
            self.btn_filter_all.setChecked(True)
        self.txt_scan_bon.clear()
        for row in range(self.queue_table.rowCount()):
            self.queue_table.setRowHidden(row, False)
        self.lbl_scan_type_badge.setText(tr("desks.caisse.desk.badge_all_types"))
        self.lbl_scan_type_badge.setStyleSheet(f"""
            background-color: {CARD_BG};
            color: {TEXT_BODY};
            border: 1px solid {BORDER_CONTROL};
            border-radius: 5px;
            padding: 2px 10px;
            font-size: 13px;
            font-weight: 700;
        """)
        self.txt_scan_bon.setFocus()

    def _remove_selected_bon(self) -> None:
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_remove_body"),
            )
            return

        order_num = str(self._selected_order.get("Order_Number") or "")
        client_name = str(self._selected_order.get("Client_Name") or "Client")
        tot_amt = float(self._selected_order.get("Total_Amount_TTC") or 0.0)
        paid_amt = float(
            self._selected_order.get("Amount_Paid_Total")
            or self._selected_order.get("Paid_Amount")
            or self._selected_order.get("Deposit_Paid")
            or 0.0
        )
        tot_str = format_money(tot_amt)
        order_id = int(self._selected_order.get("Order_ID") or 0)

        # Unpaid bons in Encaissement can be deleted directly by the cashier (no money collected)
        if paid_amt > 0.01:
            modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=client_name,
                requested_amount=tot_amt,
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title="Autorisation Administrateur — Retirer / Annuler Bon",
                header_title="Validation Administrateur Requise (Retrait de la Caisse)",
                amount_label="Montant du Bon :",
                confirm_text="Autoriser le retrait",
                show_credit_limit=False,
            )
            if modal.exec() != QDialog.Accepted:
                return
            authorized_uid = int(getattr(modal, "admin_user_id", None) or 0)
        else:
            authorized_uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)

        reply = QMessageBox.question(
            self,
            tr("desks.caisse.desk.msg_confirm_remove_title"),
            tr(
                "desks.caisse.desk.msg_confirm_remove_body",
                order_num=order_num,
                client_name=client_name,
                amount=tot_str,
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        try:
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                uid = authorized_uid or int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                self.data_manager.bonds.cancel_or_remove_caisse_order(
                    order_id=order_id,
                    user_id=uid,
                    reason=tr("desks.caisse.desk.remove_reason_default"),
                )
            elif os.environ.get("PYTEST_CURRENT_TEST"):
                if hasattr(self, "_pytest_dummy_orders"):
                    for o in self._pytest_dummy_orders:
                        if o.get("Order_ID") == order_id:
                            o["Status"] = "CANCELLED"
                self._orders_queue = [o for o in self._orders_queue if o.get("Order_ID") != order_id]

            QMessageBox.information(
                self,
                tr("desks.caisse.desk.msg_removed_title"),
                tr("desks.caisse.desk.msg_removed_body", order_num=order_num),
            )
            self._selected_order = None
            self.refresh_queue()
            self.focus_scan_input()
        except Exception as err:
            QMessageBox.critical(
                self,
                tr("desks.caisse.desk.msg_remove_error_title"),
                tr("desks.caisse.desk.msg_remove_error_body", err=err),
            )

    def _get_active_base_due(self) -> float:
        if not self._selected_order:
            return 0.0
        raw_st = str(self._selected_order.get("Status") or "")
        tot = float(self._selected_order.get("Total_Amount_TTC") or 0.0)
        if raw_st in ("DISPATCHED_PENDING_COD", "APPROVED_LIVRAISON_PENDING_DISPATCH", "PARTIALLY_DISPATCHED"):
            return float(
                self._selected_order.get("Amount_Remaining_Credit")
                if self._selected_order.get("Amount_Remaining_Credit") is not None
                else tot
            )
        return tot

    def _on_wallet_checkbox_toggled(self, checked: bool) -> None:
        if not checked:
            self._custom_wallet_source = None
            self._custom_wallet_amount = 0.0
            if hasattr(self, "applied_versement_row"):
                self.applied_versement_row.setVisible(False)
        elif self._selected_order is not None and hasattr(self, "txt_cash"):
            # Automatically cap/zero the tendered field so Avoir + BaridiMob/Cash don't double-charge
            base_due = self._get_active_base_due()
            w_ded = self._get_wallet_deduction()
            net_due = max(0.0, round(base_due - w_ded, 2))
            cur_cash = self._parse_cash_input()
            if net_due <= 0.01 or (cur_cash + w_ded) > (base_due + 0.01):
                self.txt_cash.setText(str(int(net_due)) if net_due.is_integer() else f"{net_due:.2f}")
        self._recalculate_amounts()

    def _clear_custom_versement(self) -> None:
        self._custom_wallet_source = None
        self._custom_wallet_amount = 0.0
        if hasattr(self, "applied_versement_row"):
            self.applied_versement_row.setVisible(False)
        if hasattr(self, "cb_wallet"):
            self.cb_wallet.blockSignals(True)
            self.cb_wallet.setChecked(False)
            self.cb_wallet.blockSignals(False)
        self._recalculate_amounts()

    def _apply_custom_versement(self, versement_type: str, amount: float) -> None:
        src = "VIRTUAL" if str(versement_type).upper() == "VIRTUAL" else "REAL"
        type_key = "virtual_credit_balance" if src == "VIRTUAL" else "real_deposit_balance"
        type_label = (
            tr("desks.caisse.desk.versement_virtual_label")
            if src == "VIRTUAL"
            else tr("desks.caisse.desk.versement_real_label")
        )
        avail = max(0.0, float(self._wallet_info.get(type_key) or 0.0))
        base_due = self._get_active_base_due()
        applied = max(0.0, min(float(amount or 0.0), avail, base_due))
        if applied <= 0.0:
            return

        self._custom_wallet_source = src
        self._custom_wallet_amount = applied
        rem_client = max(0.0, avail - applied)

        if hasattr(self, "cb_wallet"):
            self.cb_wallet.blockSignals(True)
            self.cb_wallet.setChecked(True)
            self.cb_wallet.blockSignals(False)

        if hasattr(self, "lbl_applied_versement") and hasattr(self, "applied_versement_row"):
            self.lbl_applied_versement.setText(
                tr(
                    "desks.caisse.desk.applied_versement",
                    type_label=type_label,
                    amount=format_money(applied),
                    rem=format_money(rem_client),
                )
            )
            self.applied_versement_row.setVisible(True)

        cur_cash = self._parse_cash_input()
        new_cash = max(0.0, round(base_due - applied, 2))
        if new_cash <= 0.01 or (cur_cash + applied) > (base_due + 0.01):
            self.txt_cash.setText(str(int(new_cash)) if new_cash.is_integer() else f"{new_cash:.2f}")

        self._recalculate_amounts()

    def _open_use_versement_flow(self) -> None:
        """Sequential 2-dialog flow: (1) choose Versement Réel vs Virtuel, (2) enter amount & show remaining balance."""
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_versement_body"),
            )
            return

        client_name = str(self._selected_order.get("Client_Name") or "Client")
        real_bal = float(self._wallet_info.get("real_deposit_balance") or 0.0)
        virt_bal = float(self._wallet_info.get("virtual_credit_balance") or 0.0)
        order_due = self._get_active_base_due()

        dlg_type = VersementTypeChoiceDialog(
            client_name=client_name,
            real_balance=real_bal,
            virtual_balance=virt_bal,
            parent=self,
        )
        if dlg_type.exec() != QDialog.Accepted or not dlg_type.selected_type:
            return

        chosen_type = dlg_type.selected_type
        avail_for_type = virt_bal if chosen_type == "VIRTUAL" else real_bal
        initial_amt = (
            self._custom_wallet_amount
            if self._custom_wallet_source == chosen_type and self._custom_wallet_amount > 0
            else 0.0
        )

        dlg_amt = VersementAmountApplyDialog(
            client_name=client_name,
            versement_type=chosen_type,
            available_balance=avail_for_type,
            order_due=order_due,
            initial_amount=initial_amt,
            parent=self,
        )
        if dlg_amt.exec() == QDialog.Accepted and dlg_amt.applied_amount > 0:
            self._apply_custom_versement(chosen_type, dlg_amt.applied_amount)

    def _get_wallet_deduction(self) -> float:
        if not self._selected_order or not self.cb_wallet.isChecked():
            return 0.0
        tot = self._get_active_base_due()
        if self._custom_wallet_source in ("REAL", "VIRTUAL"):
            type_key = "real_deposit_balance" if self._custom_wallet_source == "REAL" else "virtual_credit_balance"
            avail = max(0.0, float(self._wallet_info.get(type_key) or 0.0))
            return min(tot, avail, max(0.0, float(self._custom_wallet_amount or 0.0)))
        return min(tot, float(self._wallet_info.get("current_balance") or 0.0))

    def _sync_payment_controls_state(self, base_due: float, net_due: float) -> None:
        """Disables payment inputs/quick chips automatically when Reste == 0,00 DA or bon is settled."""
        has_order = self._selected_order is not None
        status = str((self._selected_order or {}).get("Status") or "").upper()
        b_type = str((self._selected_order or {}).get("Bond_Type") or "BON_C").upper()
        wallet_bal = max(0.0, float((self._wallet_info or {}).get("current_balance") or 0.0))

        is_settled = (
            not has_order
            or status == "PAID_PENDING_DISPATCH"
            or (b_type == "BON_LIVRAISON" and status != "CONFIRMED_PENDING_PAYMENT" and base_due <= 0.01)
        )
        no_cash_needed = is_settled or net_due <= 0.01

        cash_tip = (
            tr("desks.caisse.desk.tip_no_bon")
            if not has_order
            else (
                tr("desks.caisse.desk.tip_settled")
                if is_settled
                else (tr("desks.caisse.desk.tip_zero_due") if no_cash_needed else "")
            )
        )

        if hasattr(self, "txt_cash"):
            self.txt_cash.setEnabled(not no_cash_needed)
            self.txt_cash.setToolTip(cash_tip or tr("desks.caisse.desk.tip_enter_cash"))
        if hasattr(self, "btn_exact_cash"):
            self.btn_exact_cash.setEnabled(not no_cash_needed)
            self.btn_exact_cash.setToolTip(cash_tip or tr("desks.caisse.desk.btn_exact_cash_tooltip"))
        for chip in getattr(self, "quick_cash_buttons", []):
            chip.setEnabled(not no_cash_needed)
            chip.setToolTip(cash_tip)
        for kbtn in getattr(self, "touch_numpad_buttons", []):
            kbtn.setEnabled(not no_cash_needed)
            if no_cash_needed and cash_tip:
                kbtn.setToolTip(cash_tip)
            else:
                kbtn.setToolTip("")

        allow_method = has_order and not is_settled and base_due > 0.01
        for pm_code, pm_btn in getattr(self, "payment_method_buttons", {}).items():
            pm_btn.setEnabled(allow_method)
            if not allow_method and cash_tip:
                pm_btn.setToolTip(cash_tip)
            else:
                tip_key = _PAYMENT_METHOD_TOOLTIP_KEYS.get(pm_code)
                pm_btn.setToolTip(tr(tip_key) if tip_key else "")

        allow_wallet = has_order and not is_settled and base_due > 0.01 and wallet_bal > 0.01
        if hasattr(self, "cb_wallet"):
            self.cb_wallet.setEnabled(allow_wallet)
            if not has_order:
                self.cb_wallet.setToolTip(tr("desks.caisse.desk.tip_no_bon"))
            elif is_settled or base_due <= 0.01:
                self.cb_wallet.setToolTip(tr("desks.caisse.desk.tip_wallet_no_due"))
            elif wallet_bal <= 0.01:
                self.cb_wallet.setToolTip(tr("desks.caisse.desk.tip_wallet_empty"))
            else:
                self.cb_wallet.setToolTip(tr("desks.caisse.desk.tip_wallet_use"))

        if hasattr(self, "btn_use_versement"):
            self.btn_use_versement.setVisible(allow_wallet)
            self.btn_use_versement.setEnabled(allow_wallet)

        if hasattr(self, "lbl_change_due") and has_order and is_settled:
            self.lbl_change_due.setText(tr("desks.caisse.desk.lbl_settled_banner"))
            self.lbl_change_due.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {BRAND_TEAL};")
            self.lbl_change_due.setVisible(True)
        self._sync_cod_later_button_state()

    def _recalculate_amounts(self) -> None:
        if not self._selected_order:
            self._current_remaining_due = 0.0
            self._remaining_after_payment = 0.0
            if hasattr(self, "lbl_total_montant"):
                self.lbl_total_montant.setText(f"{format_money(0.0)} DA")
            if hasattr(self, "lbl_rem_due"):
                self.lbl_rem_due.setText(tr("desks.caisse.desk.lbl_reste_val", amount=format_money(0.0)))
                self.lbl_rem_due.setStyleSheet(f"font-size: 21px; font-weight: 800; color: {TEXT_MUTED};")
            if hasattr(self, "lbl_change_due"):
                self.lbl_change_due.setVisible(False)
            self._sync_payment_controls_state(0.0, 0.0)
            return

        raw_st = str(self._selected_order.get("Status") or "")
        tot_base = float(self._selected_order.get("Total_Amount_TTC") or 0.0)
        transport_fee = (
            float(getattr(self, "_transport_fee_da", 0) or 0.0)
            if self._is_order_with_delivery(self._selected_order)
            else 0.0
        )
        tot = tot_base + transport_fee
        if raw_st in ("DISPATCHED_PENDING_COD", "APPROVED_LIVRAISON_PENDING_DISPATCH", "PARTIALLY_DISPATCHED"):
            base_rem = float(
                self._selected_order.get("Amount_Remaining_Credit")
                if self._selected_order.get("Amount_Remaining_Credit") is not None
                else tot_base
            )
            base_due = base_rem + transport_fee
        else:
            base_due = tot

        w_ded = self._get_wallet_deduction()
        net_due = max(0.0, base_due - w_ded)
        self._current_remaining_due = net_due

        cash_val = self._parse_cash_input()
        rem_after_payment = max(0.0, net_due - cash_val)
        self._remaining_after_payment = rem_after_payment

        # Rule: any full amount in all cases on a pending bon is PC (BON_C).
        if (
            raw_st.upper() == "CONFIRMED_PENDING_PAYMENT"
            and base_due > 0.01
            and rem_after_payment <= 0.01
            and self._effective_bond_type() != "BON_C"
        ):
            self._target_bond_type = "BON_C"
            self._sync_bon_mode_strip()
            self._refresh_selected_order_labels()
            self._update_action_buttons_for_order()

        if hasattr(self, "lbl_total_montant"):
            self.lbl_total_montant.setText(f"{format_money(tot)} DA")

        self.lbl_rem_due.setText(tr("desks.caisse.desk.lbl_reste_val", amount=format_money(rem_after_payment)))
        due_color = STATUS_SUCCESS if rem_after_payment <= 0.01 else STATUS_DANGER
        self.lbl_rem_due.setStyleSheet(f"font-size: 21px; font-weight: 800; color: {due_color};")

        if hasattr(self, "lbl_change_due"):
            diff = cash_val - net_due
            b_type = self._effective_bond_type()
            if diff > 0.01 and b_type != "BON_VERSEMENT":
                self.lbl_change_due.setText(tr("desks.caisse.desk.lbl_change_due", amount=format_money(diff)))
                self.lbl_change_due.setStyleSheet(f"font-size: 14.5px; font-weight: 800; color: {STATUS_SUCCESS};")
                self.lbl_change_due.setVisible(True)
            elif diff < -0.01 and b_type == "BON_C":
                self.lbl_change_due.setText(tr("desks.caisse.desk.lbl_missing_due", amount=format_money(abs(diff))))
                self.lbl_change_due.setStyleSheet(f"font-size: 14.5px; font-weight: 700; color: {STATUS_WARN};")
                self.lbl_change_due.setVisible(True)
            else:
                self.lbl_change_due.setVisible(False)

        self._sync_payment_controls_state(base_due, net_due)

    def _maybe_print_settled_bon(
        self,
        order_snapshot: Dict[str, Any],
        effective_bond_type: str,
        paid_amount: float,
        remaining_amount: float,
    ) -> None:
        bon_copy = dict(order_snapshot)
        bon_copy["Bond_Type"] = effective_bond_type
        if effective_bond_type == "BON_LIVRAISON":
            self._ensure_livraison_delivery_mode(bon_copy)
        bon_copy["Amount_Paid_So_Far"] = round(float(paid_amount), 2)
        bon_copy["Amount_Remaining_Credit"] = max(0.0, round(float(remaining_amount), 2))
        if remaining_amount <= 0.01 and float(paid_amount) > 0.0:
            bon_copy["Status"] = "PAID_PENDING_DISPATCH"
        print_bon_directly(self.data_manager, bon_copy, parent_widget=self)

    # =========================================================================
    # 1. BON C VALIDATION (بيع مباشر)
    # =========================================================================

    def _parse_transport_fee_tag(self, notes: str) -> int:
        import re
        m = re.search(r"\[TRANSPORT_FEE:(\d+)\]", str(notes or ""))
        return int(m.group(1)) if m else 0

    def _is_order_with_delivery(self, ord_item: Optional[Dict[str, Any]]) -> bool:
        if not ord_item:
            return False
        mode = str(ord_item.get("Delivery_Mode") or ord_item.get("Delivery_Method") or "").upper()
        b_type = str(ord_item.get("Bond_Type") or "").upper()
        return mode in ("WITH_DELIVERY", "DELIVERY", "HOME_DELIVERY") or b_type == "BON_LIVRAISON"

    def _sync_transport_fee_from_order(self, ord_item: Optional[Dict[str, Any]]) -> None:
        is_deliv = self._is_order_with_delivery(ord_item)
        if hasattr(self, "transport_fee_strip"):
            self.transport_fee_strip.setVisible(bool(is_deliv))
        if not ord_item or not is_deliv:
            self._set_transport_fee(0)
            return
        payer = str(ord_item.get("Delivery_Cost_Payer") or "").upper()
        fee = self._parse_transport_fee_tag(ord_item.get("Delivery_Notes") or "")
        if payer == "MAGASIN" and fee == 0:
            self._set_transport_fee(0)
        else:
            self._set_transport_fee(fee)

    def _set_transport_fee(self, amount: int) -> None:
        prev_due = float(getattr(self, "_current_remaining_due", 0.0) or 0.0)
        prev_cash = self._parse_cash_input() if hasattr(self, "txt_cash") else 0.0
        was_exact = prev_due > 0.01 and abs(prev_cash - prev_due) <= 0.01
        ord_item = self._selected_order or {}
        is_deliv = self._is_order_with_delivery(ord_item)
        if hasattr(self, "transport_fee_strip"):
            self.transport_fee_strip.setVisible(bool(is_deliv))
        val = max(0, int(amount or 0)) if is_deliv else 0
        self._transport_fee_da = val
        if hasattr(self, "_transport_fee_btns"):
            btn = self._transport_fee_btns.get(val)
            if btn:
                btn.setChecked(True)
            else:
                self._tf_pill_group.setExclusive(False)
                for b in self._transport_fee_btns.values():
                    b.setChecked(False)
                self._tf_pill_group.setExclusive(True)
        if not hasattr(self, "lbl_transport_total"):
            return
        ord_item = self._selected_order or {}
        is_deliv = self._is_order_with_delivery(ord_item)
        payer = str(ord_item.get("Delivery_Cost_Payer") or "").upper()
        if val <= 0:
            if is_deliv and payer == "MAGASIN":
                self.lbl_transport_total.setText("على المحل (توصيل مجاني للزبون)")
                self.lbl_transport_total.setStyleSheet("font-size:13.5px; font-weight:800; color:#B45309;")
            elif is_deliv and payer == "CLIENT":
                self.lbl_transport_total.setText("⚠ على الزبون — اختر مبلغ النقل")
                self.lbl_transport_total.setStyleSheet("font-size:13.5px; font-weight:900; color:#DC2626;")
            elif is_deliv:
                self.lbl_transport_total.setText("توصيل بدون مبلغ (0 DA)")
                self.lbl_transport_total.setStyleSheet("font-size:13.5px; font-weight:800; color:#64748B;")
            else:
                self.lbl_transport_total.setText("")
        else:
            ord_tot = float(ord_item.get("Total_Amount_TTC") or 0.0)
            if ord_tot > 0:
                self.lbl_transport_total.setText(
                    f"+ \u2066{format_money(val)} DA\u2069 • مع النقل: \u2066{format_money(ord_tot + val)} DA\u2069 (على الزبون)"
                )
            else:
                self.lbl_transport_total.setText(f"+ \u2066{format_money(val)} DA\u2069 (على الزبون)")
            self.lbl_transport_total.setStyleSheet("font-size:13.5px; font-weight:900; color:#059669;")
        self._recalculate_amounts()
        if was_exact and hasattr(self, "txt_cash"):
            new_due = max(0.0, float(getattr(self, "_current_remaining_due", 0.0) or 0.0))
            self.txt_cash.setText(str(int(new_due)) if new_due.is_integer() else f"{new_due:.2f}")

    def _prompt_custom_transport_fee(self) -> None:
        from PySide6.QtWidgets import QInputDialog
        val, ok = QInputDialog.getInt(
            self,
            "مبلغ النقل (Transport)",
            "أدخل مبلغ النقل بالدينار الجزائري (DA):",
            value=int(self._transport_fee_da or 0),
            minValue=0,
            maxValue=50000,
            step=100,
        )
        if ok:
            self._set_transport_fee(val)

    def _persist_transport_fee(self, order_data: Optional[Dict[str, Any]]) -> None:
        oid = (order_data or {}).get("Order_ID")
        if not oid or not self.data_manager or not getattr(self.data_manager, "db", None):
            return
        is_deliv = self._is_order_with_delivery(order_data)
        fee = max(0, int(getattr(self, "_transport_fee_da", 0) or 0)) if is_deliv else 0
        import re
        try:
            with self.data_manager.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                try:
                    cur.execute(
                        "SELECT Delivery_Notes, Delivery_Cost_Payer FROM Sales_Orders_Theoretical WHERE Order_ID = %s",
                        (int(oid),),
                    )
                    row = cur.fetchone() or {}
                    cleaned = re.sub(r"\s*\[TRANSPORT_FEE:\d+\]\s*", " ", str(row.get("Delivery_Notes") or "")).strip()
                    new_notes = f"{cleaned} [TRANSPORT_FEE:{fee}]".strip() if (is_deliv and fee > 0) else cleaned
                    if is_deliv and fee > 0:
                        new_payer = "CLIENT"
                    elif is_deliv:
                        new_payer = "MAGASIN"
                    else:
                        new_payer = row.get("Delivery_Cost_Payer")
                    cur.execute(
                        "UPDATE Sales_Orders_Theoretical SET Delivery_Notes = %s, Delivery_Cost_Payer = %s WHERE Order_ID = %s",
                        (new_notes, new_payer, int(oid)),
                    )
                    conn.commit()
                finally:
                    cur.close()
        except Exception as err:
            logger.warning(f"Could not save transport fee tag for order #{oid}: {err}")
        finally:
            self._set_transport_fee(0)

    def _persist_bring_up_flag(self, order_data: Optional[Dict[str, Any]], user_id: int = 1) -> None:
        self._persist_transport_fee(order_data)
        if not hasattr(self, "chk_bring_up") or not self.chk_bring_up.isChecked():
            return
        oid = (order_data or {}).get("Order_ID")
        if not oid or not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        try:
            self.data_manager.bonds.set_bring_up_to_shop(int(oid), enabled=True, user_id=int(user_id or 1))
        except Exception as err:
            logger.warning(f"Could not save bring-up flag for order #{oid}: {err}")
        finally:
            self.chk_bring_up.setChecked(False)

    def _open_split_payment_dialog(self) -> None:
        """1-click split payment (TPE/BaridiMob/CCP + Cash) via validate_bon_c_cash in one atomic transaction."""
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_bon_body"),
            )
            return

        order_snapshot = dict(self._selected_order)
        order_id = int(order_snapshot["Order_ID"])
        order_num = str(order_snapshot["Order_Number"])
        orig_type = str(order_snapshot.get("Bond_Type") or "BON_C").upper()
        tot = float(order_snapshot.get("Total_Amount_TTC") or 0.0)
        w_ded = float(self._get_wallet_deduction() or 0.0)
        due = max(0.0, round(tot - w_ded, 2))
        if due <= 0.01:
            QMessageBox.information(self, "دفع مختلط", "المبلغ المتبقي يساوي صفراً — لا حاجة لدفع مختلط.")
            return

        from PySide6.QtWidgets import QComboBox as _QCombo, QDoubleSpinBox as _QDouble

        dlg = QDialog(self)
        dlg.setWindowTitle(f"⚖️ دفع مختلط — {order_num}")
        dlg.setLayoutDirection(Qt.RightToLeft)
        dlg.setMinimumWidth(410)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        lbl_due = QLabel(
            f"<b>البون:</b> {order_num}<br/>"
            f"<b>الإجمالي المطلوب الآن:</b> <span style='color:#0F766E;'>\u2066{format_money(due)} DA\u2069</span>"
        )
        lbl_due.setStyleSheet(
            "background:#F0FDFA; border:1.5px solid #99F6E4; border-radius:8px; padding:10px; font-size:15px;"
        )
        lay.addWidget(lbl_due)

        form = QGridLayout()
        form.setSpacing(8)
        form.addWidget(QLabel("وسيلة البطاقة / التحويل:"), 0, 0)
        cmb_card_m = _QCombo()
        cmb_card_m.setFixedHeight(36)
        cmb_card_m.addItem("💳 TPE (بطاقة بنكية)", "TPE")
        cmb_card_m.addItem("📱 BaridiMob", "BaridiMob")
        cmb_card_m.addItem("🏛️ CCP", "CCP")
        form.addWidget(cmb_card_m, 0, 1)

        form.addWidget(QLabel("المبلغ بالبطاقة / التحويل:"), 1, 0)
        spn_card = _QDouble()
        spn_card.setRange(0.0, due)
        spn_card.setDecimals(2)
        spn_card.setSingleStep(1000.0)
        spn_card.setSuffix(" DA")
        spn_card.setFixedHeight(38)
        spn_card.setStyleSheet("font-size:17px; font-weight:800;")
        try:
            cur_val = float(self.txt_cash.text().strip().replace(" ", "").replace(",", ".") or "0")
            if 0 < cur_val < due:
                spn_card.setValue(cur_val)
            else:
                spn_card.setValue(round(due / 2.0, 2))
        except ValueError:
            spn_card.setValue(round(due / 2.0, 2))
        form.addWidget(spn_card, 1, 1)
        lay.addLayout(form)

        lbl_cash_auto = QLabel("")
        lbl_cash_auto.setAlignment(Qt.AlignCenter)
        lbl_cash_auto.setStyleSheet(
            "background:#ECFDF5; color:#065F46; border:1.5px solid #6EE7B7; "
            "border-radius:8px; padding:10px; font-size:16.5px; font-weight:900;"
        )
        lay.addWidget(lbl_cash_auto)

        def _upd_cash(v: float) -> None:
            rem = max(0.0, round(due - float(v), 2))
            lbl_cash_auto.setText(f"💵 الباقي تلقائياً نقداً (Cash): \u2066{format_money(rem)} DA\u2069")

        spn_card.valueChanged.connect(_upd_cash)
        _upd_cash(spn_card.value())

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        b_cancel = QPushButton("إلغاء")
        b_cancel.setFixedHeight(36)
        b_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        b_cancel.clicked.connect(dlg.reject)
        b_ok = QPushButton("✅ تأكيد الدفع المختلط وإصدار Bon")
        b_ok.setFixedHeight(36)
        b_ok.setStyleSheet(PRIMARY_CTA_QSS)
        b_ok.clicked.connect(dlg.accept)
        btn_row.addWidget(b_cancel)
        btn_row.addWidget(b_ok)
        lay.addLayout(btn_row)

        if dlg.exec() != QDialog.Accepted:
            return

        card_amt = round(float(spn_card.value()), 2)
        cash_amt = max(0.0, round(due - card_amt, 2))
        card_method = str(cmb_card_m.currentData() or "TPE")
        pay_label = card_method if card_amt > 0 and cash_amt == 0 else ("Cash" if cash_amt > 0 and card_amt == 0 else f"Cash + {card_method}")

        try:
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                bon_c_kwargs = {
                    "order_id": order_id,
                    "cashier_user_id": uid,
                    "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                    "amount_paid_cash": Decimal(str(cash_amt)),
                    "amount_paid_card": Decimal(str(card_amt)),
                    "amount_paid_wallet": Decimal(str(w_ded)),
                    "payment_method": card_method if card_amt > 0 else "Cash",
                }
                if w_ded > 0 and self._custom_wallet_source in ("REAL", "VIRTUAL"):
                    bon_c_kwargs["wallet_source"] = self._custom_wallet_source
                if orig_type != "BON_C":
                    bon_c_kwargs["target_bond_type"] = "BON_C"
                self.data_manager.bonds.validate_bon_c_cash(**bon_c_kwargs)
            self._persist_bring_up_flag(order_snapshot, uid)
            self.orderSettled.emit(order_num, "BON_C_PAID")
            self._maybe_print_settled_bon(order_snapshot, "BON_C", tot, 0.0)
            QMessageBox.information(
                self,
                "تم الدفع المختلط بنجاح",
                f"✅ تم تسوية البون {order_num} في عملية واحدة ({pay_label}):\n"
                f"• {card_method}: {format_money(card_amt)} DA\n"
                f"• Cash (نقداً في الدرج): {format_money(cash_amt)} DA",
            )
            self.refresh_queue()
            self.focus_scan_input()
        except Exception as err:
            QMessageBox.critical(self, "خطأ في الدفع المختلط", str(err))

    def _finalize_bon_c(self) -> None:
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_bon_body"),
            )
            return

        order_snapshot = dict(self._selected_order)
        order_id = int(order_snapshot["Order_ID"])
        order_num = str(order_snapshot["Order_Number"])
        orig_type = str(order_snapshot.get("Bond_Type") or "BON_C").upper()
        b_type = self._effective_bond_type()
        tot = float(order_snapshot["Total_Amount_TTC"])
        w_ded = self._get_wallet_deduction()

        raw_cash = self.txt_cash.text().strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
        try:
            cash_val = float(raw_cash or "0")
        except ValueError:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_invalid_amount_title"),
                tr("desks.caisse.desk.msg_invalid_amount_body"),
            )
            return

        pay_method = self.selected_payment_method()

        # Rule: any full amount in all cases on a pending bon is PC (BON_C).
        status_upper = str(order_snapshot.get("Status") or "").upper()
        if (
            status_upper == "CONFIRMED_PENDING_PAYMENT"
            and tot > 0.01
            and (cash_val + w_ded) >= (tot - 0.01)
        ):
            b_type = "BON_C"
            self._target_bond_type = "BON_C"

        if b_type == "BON_VERSEMENT":
            _cli_name_low = str(order_snapshot.get("Client_Name") or "").strip().lower()
            if any(tok in _cli_name_low for tok in ("comptoir", "passager", "عابر")):
                QMessageBox.warning(
                    self,
                    "ممنوع للزبون العابر" if is_rtl() else "Interdit pour Client Comptoir",
                    "لا يمكن تحويل أو تسوية بون «الزبون العابر» (Client Comptoir) كـ Versement!\nيجب تغيير الزبون إلى زبون حقيقي مسجّل أولاً أو الدفع الكامل (PC)."
                    if is_rtl()
                    else "Impossible de valider un bon Client Comptoir en Versement !\nVeuillez identifier le client ou encaisser la totalité en Paiement complet (PC).",
                )
                return
            if cash_val + w_ded <= 0:
                QMessageBox.warning(
                    self,
                    tr("desks.caisse.desk.msg_amount_required_title"),
                    tr("desks.caisse.desk.msg_versement_amount_required_body"),
                )
                return
            try:
                if self.data_manager and hasattr(self.data_manager, "bonds"):
                    uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                    vrs_kwargs = {
                        "order_id": order_id,
                        "cashier_user_id": uid,
                        "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                        "amount_paid_cash": Decimal(str(cash_val)),
                        "amount_paid_wallet": Decimal(str(w_ded)),
                        "payment_method": pay_method,
                    }
                    if w_ded > 0 and self._custom_wallet_source in ("REAL", "VIRTUAL"):
                        vrs_kwargs["wallet_source"] = self._custom_wallet_source
                    if b_type != orig_type:
                        vrs_kwargs["target_bond_type"] = "BON_VERSEMENT"
                    self.data_manager.bonds.validate_bon_versement(**vrs_kwargs)
                self._persist_bring_up_flag(self._selected_order, uid)
                self.orderSettled.emit(order_num, "BON_VERSEMENT_PAID")
                eff_paid = min(tot, cash_val + w_ded) if tot > 0 else (cash_val + w_ded)
                self._maybe_print_settled_bon(order_snapshot, "BON_VERSEMENT", eff_paid, max(0.0, tot - eff_paid))
                QMessageBox.information(
                    self,
                    tr("desks.caisse.desk.msg_versement_ok_title"),
                    tr(
                        "desks.caisse.desk.msg_versement_ok_body",
                        order_num=order_num,
                        amount=format_money(cash_val + w_ded),
                        method=pay_method,
                    ),
                )
                self.refresh_queue()
                self.focus_scan_input()
            except Exception as err:
                QMessageBox.critical(self, tr("desks.caisse.desk.msg_versement_err_title"), str(err))
            return

        if cash_val + w_ded < tot:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_insufficient_title"),
                tr(
                    "desks.caisse.desk.msg_insufficient_body",
                    paid=format_money(cash_val + w_ded),
                    total=format_money(tot),
                ),
            )
            return

        try:
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                non_cash_due = max(0.0, round(tot - w_ded, 2))
                paid_cash_dec = Decimal(str(cash_val)) if pay_method == "Cash" else Decimal("0.00")
                paid_card_dec = (
                    Decimal(str(min(cash_val, non_cash_due))) if pay_method != "Cash" else Decimal("0.00")
                )
                bon_c_kwargs = {
                    "order_id": order_id,
                    "cashier_user_id": uid,
                    "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                    "amount_paid_cash": paid_cash_dec,
                    "amount_paid_card": paid_card_dec,
                    "amount_paid_wallet": Decimal(str(w_ded)),
                    "payment_method": pay_method,
                }
                if w_ded > 0 and self._custom_wallet_source in ("REAL", "VIRTUAL"):
                    bon_c_kwargs["wallet_source"] = self._custom_wallet_source
                if b_type != orig_type:
                    bon_c_kwargs["target_bond_type"] = "BON_C"
                self.data_manager.bonds.validate_bon_c_cash(**bon_c_kwargs)
            self._persist_bring_up_flag(order_snapshot, uid)
            self.orderSettled.emit(order_num, "BON_C_PAID")
            self._maybe_print_settled_bon(order_snapshot, "BON_C", tot, 0.0)
            QMessageBox.information(
                self,
                tr("desks.caisse.desk.msg_bon_c_ok_title"),
                tr("desks.caisse.desk.msg_bon_c_ok_body", order_num=order_num),
            )
            self.refresh_queue()
            self.focus_scan_input()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.caisse.desk.msg_bon_c_err_title"), str(err))

    # =========================================================================
    # 2. BON CRÉDIT AUTHORIZATION (بيع بالأجل بموافقة المشرف)
    # =========================================================================

    def _authorize_bon_credit(self) -> None:
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_bon_body"),
            )
            return

        order_snapshot = dict(self._selected_order)
        order_id = int(order_snapshot["Order_ID"])
        order_num = str(order_snapshot["Order_Number"])
        orig_type = str(order_snapshot.get("Bond_Type") or "BON_CREDIT").upper()
        client_name = str(order_snapshot.get("Client_Name") or "Client")
        tot = float(order_snapshot.get("Total_Amount_TTC") or 0.0)
        prior_debt = float(order_snapshot.get("Current_Debt") or 0.0)
        credit_limit = float(order_snapshot.get("Credit_Limit") or 500000.0)

        dp_cash = self._parse_cash_input()
        dp_wallet = self._get_wallet_deduction()
        status_upper = str(order_snapshot.get("Status") or "").upper()
        if (
            status_upper == "CONFIRMED_PENDING_PAYMENT"
            and tot > 0.01
            and (dp_cash + dp_wallet) >= (tot - 0.01)
        ):
            self._target_bond_type = "BON_C"
            return self._finalize_bon_c()

        rem_credit = max(0.0, tot - dp_cash - dp_wallet)

        modal = AdminAuthModal(
            client_name=client_name,
            requested_amount=rem_credit,
            prior_debt=prior_debt,
            credit_limit=credit_limit,
            data_manager=self.data_manager,
            parent=self,
        )
        if modal.exec() == QDialog.Accepted and modal.approved:
            pay_method = self.selected_payment_method()
            try:
                if self.data_manager and hasattr(self.data_manager, "bonds"):
                    uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                    cr_kwargs = {
                        "order_id": order_id,
                        "cashier_user_id": uid,
                        "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                        "admin_user_id": modal.admin_user_id,
                        "admin_pin_or_pwd": modal.admin_secret,
                        "downpayment_cash": Decimal(str(dp_cash)),
                        "downpayment_wallet": Decimal(str(dp_wallet)),
                        "payment_method": pay_method,
                    }
                    if dp_wallet > 0 and self._custom_wallet_source in ("REAL", "VIRTUAL"):
                        cr_kwargs["wallet_source"] = self._custom_wallet_source
                    if orig_type != "BON_CREDIT":
                        cr_kwargs["target_bond_type"] = "BON_CREDIT"
                    self.data_manager.bonds.authorize_bon_credit(**cr_kwargs)
                self._persist_bring_up_flag(self._selected_order, uid)
                self.orderSettled.emit(order_num, "BON_CREDIT_APPROVED")
                self._maybe_print_settled_bon(order_snapshot, "BON_CREDIT", dp_cash + dp_wallet, rem_credit)
                QMessageBox.information(
                    self,
                    tr("desks.caisse.desk.msg_credit_ok_title"),
                    tr(
                        "desks.caisse.desk.msg_credit_ok_body",
                        order_num=order_num,
                        downpayment=format_money(dp_cash + dp_wallet),
                        credit=format_money(rem_credit),
                    ),
                )
                self.refresh_queue()
                self.focus_scan_input()
            except Exception as err:
                QMessageBox.critical(self, tr("desks.caisse.desk.msg_credit_err_title"), str(err))

    # =========================================================================
    # 3. BON DE LIVRAISON (توصيل مع تسبيق واستكمال بعد التوصيل)
    # =========================================================================

    def _handle_bon_livraison(self) -> None:
        if not self._selected_order:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.msg_select_required_title"),
                tr("desks.caisse.desk.msg_select_bon_body"),
            )
            return

        order_snapshot = dict(self._selected_order)
        self._ensure_livraison_delivery_mode(order_snapshot)
        order_id = int(order_snapshot["Order_ID"])
        order_num = str(order_snapshot["Order_Number"])
        orig_type = str(order_snapshot.get("Bond_Type") or "BON_LIVRAISON").upper()
        status = str(order_snapshot.get("Status") or "")
        w_ded = self._get_wallet_deduction()
        cash_val = self._parse_cash_input()
        pay_method = self.selected_payment_method()

        try:
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            if status in ("DISPATCHED_PENDING_COD", "APPROVED_LIVRAISON_PENDING_DISPATCH", "PARTIALLY_DISPATCHED"):
                if self.data_manager and hasattr(self.data_manager, "bonds"):
                    inv_id = int(order_snapshot.get("Invoice_ID") or order_id)
                    self.data_manager.bonds.settle_bon_livraison_cod(
                        invoice_id=inv_id,
                        cashier_user_id=uid,
                        cash_session_id=_resolve_active_cash_session_id(self.data_manager, uid),
                        collected_cash=Decimal(str(cash_val)),
                        payment_method=pay_method,
                    )
                self._persist_bring_up_flag(self._selected_order, uid)
                self.orderSettled.emit(order_num, "BON_LIVRAISON_COD_SETTLED")
                tot_ttc = float(order_snapshot.get("Total_Amount_TTC") or 0.0)
                self._maybe_print_settled_bon(order_snapshot, "BON_LIVRAISON", tot_ttc, 0.0)
                QMessageBox.information(
                    self,
                    tr("desks.caisse.desk.msg_bl_cod_settled_title"),
                    tr("desks.caisse.desk.msg_bl_cod_settled_body", order_num=order_num),
                )
            else:
                tot_ttc = float(order_snapshot.get("Total_Amount_TTC") or 0.0)
                if tot_ttc > 0.01 and (cash_val + w_ded) >= (tot_ttc - 0.01):
                    self._target_bond_type = "BON_C"
                    return self._finalize_bon_c()
                if tot_ttc > 0.0 and (cash_val + w_ded) <= 0:
                    QMessageBox.warning(
                        self,
                        tr("desks.caisse.desk.msg_bl_advance_req_title"),
                        tr("desks.caisse.desk.msg_bl_advance_req_body"),
                    )
                    return
                adv_res = {}
                if self.data_manager and hasattr(self.data_manager, "bonds"):
                    bl_kwargs = {
                        "order_id": order_id,
                        "cashier_user_id": uid,
                        "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                        "advance_cash": Decimal(str(cash_val)),
                        "advance_wallet": Decimal(str(w_ded)),
                        "payment_method": pay_method,
                    }
                    if w_ded > 0 and self._custom_wallet_source in ("REAL", "VIRTUAL"):
                        bl_kwargs["wallet_source"] = self._custom_wallet_source
                    if orig_type != "BON_LIVRAISON":
                        bl_kwargs["target_bond_type"] = "BON_LIVRAISON"
                    adv_res = self.data_manager.bonds.validate_bon_livraison_advance(**bl_kwargs) or {}
                self._persist_bring_up_flag(self._selected_order, uid)
                self.orderSettled.emit(order_num, "BON_LIVRAISON_ADVANCE")
                paid_eff = float(adv_res.get("advance_paid", min(tot_ttc, cash_val + w_ded)))
                change_due = float(adv_res.get("change_due", max(0.0, (cash_val + w_ded) - tot_ttc)))
                _eff_bt_adv = str(adv_res.get("bond_type") or ("BON_C" if (tot_ttc > 0.01 and (tot_ttc - paid_eff) <= 0.01) else "BON_LIVRAISON")).upper()
                self._maybe_print_settled_bon(
                    order_snapshot,
                    _eff_bt_adv,
                    paid_eff,
                    max(0.0, tot_ttc - paid_eff),
                )
                change_txt = (
                    tr("desks.caisse.desk.msg_bl_advance_ok_change", change=format_money(change_due))
                    if change_due > 0.01
                    else ""
                )
                QMessageBox.information(
                    self,
                    tr("desks.caisse.desk.msg_bl_advance_ok_title"),
                    tr(
                        "desks.caisse.desk.msg_bl_advance_ok_body",
                        paid=format_money(paid_eff),
                        order_num=order_num,
                        change_txt=change_txt,
                    ),
                )
            self.refresh_queue()
            self.focus_scan_input()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.caisse.desk.msg_bl_err_title"), str(err))

    def _handle_bon_livraison_cod_later(self) -> None:
        """Validates a Paiement à la livraison with 0 DA upfront (100% payment upon home delivery)."""
        if not self._selected_order:
            return
        if self._parse_cash_input() > 0.009 or self._get_wallet_deduction() > 0.009:
            QMessageBox.warning(
                self,
                tr("desks.caisse.desk.cod_later_blocked_title"),
                tr("desks.caisse.desk.btn_cod_later_disabled_tip"),
            )
            self._sync_cod_later_button_state()
            return
        order_snapshot = dict(self._selected_order)
        self._ensure_livraison_delivery_mode(order_snapshot)
        order_id = int(order_snapshot["Order_ID"])
        order_num = str(order_snapshot["Order_Number"])
        orig_type = str(order_snapshot.get("Bond_Type") or "BON_LIVRAISON").upper()
        try:
            uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                bl_later_kwargs = {
                    "order_id": order_id,
                    "cashier_user_id": uid,
                    "cash_session_id": _resolve_active_cash_session_id(self.data_manager, uid),
                    "advance_cash": Decimal("0.00"),
                    "advance_wallet": Decimal("0.00"),
                }
                if orig_type != "BON_LIVRAISON":
                    bl_later_kwargs["target_bond_type"] = "BON_LIVRAISON"
                self.data_manager.bonds.validate_bon_livraison_advance(**bl_later_kwargs)
            self._persist_bring_up_flag(self._selected_order, uid)
            self.orderSettled.emit(order_num, "BON_LIVRAISON_COD_DEFERRED")
            tot_ttc = float(order_snapshot.get("Total_Amount_TTC") or 0.0)
            self._maybe_print_settled_bon(order_snapshot, "BON_LIVRAISON", 0.0, tot_ttc)
            QMessageBox.information(
                self,
                tr("desks.caisse.desk.msg_bl_cod_later_ok_title"),
                tr("desks.caisse.desk.msg_bl_cod_later_ok_body", order_num=order_num),
            )
            self.refresh_queue()
            self.focus_scan_input()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.caisse.desk.msg_bl_err_title"), str(err))

    # =========================================================================
    # 4. VERSEMENT (إيداع مالي فعلي) & 5. BON DE RETOUR (رصيد افتراضي)
    # =========================================================================

    def _open_versement_dialog(self) -> None:
        cid_default = None
        if self._selected_order:
            try:
                cid_default = int(self._selected_order.get("Client_ID") or 0) or None
            except Exception:
                cid_default = None

        dlg = VersementDialog(self.data_manager, default_client_id=cid_default, parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.result_data:
            res = dlg.result_data
            amt = float(res.get("deposit_amount", 0.0))
            cid = res.get("client_id")
            new_bal = float(res.get("new_wallet_balance", 0.0))
            QMessageBox.information(
                self,
                tr("desks.caisse.desk.msg_versement_saved_title"),
                tr(
                    "desks.caisse.desk.msg_versement_saved_body",
                    amount=format_money(amt),
                    client_id=cid,
                    balance=format_money(new_bal),
                ),
            )
            self._on_order_selected()
            if hasattr(self, "recent_bons_hub") and self.recent_bons_hub is not None:
                self.recent_bons_hub.refresh_caisse_status()

    def _open_route_planner_from_caisse(self) -> None:
        from ui.widgets.appliance_desks.route_planner_dialog import RoutePlannerDialog
        orders: List[Dict[str, Any]] = []
        transporters: List[Dict[str, Any]] = []
        if self.data_manager is not None and hasattr(self.data_manager, "bonds"):
            try:
                raw_orders = self.data_manager.bonds.get_dispatch_order_queue(include_completed=True) or []
            except TypeError:
                raw_orders = self.data_manager.bonds.get_dispatch_order_queue() or []
            except Exception:
                raw_orders = []
            # Match Sortie Magasin filter identically so both screens show the EXACT same routes
            orders = [
                o for o in raw_orders
                if str(o.get("Bond_Type") or "").upper() != "BON_VERSEMENT"
            ]
            if hasattr(self.data_manager.bonds, "get_transporters"):
                try:
                    transporters = list(self.data_manager.bonds.get_transporters(active_only=True) or [])
                except Exception:
                    transporters = []
            elif hasattr(self.data_manager, "transporters") and hasattr(self.data_manager.transporters, "get_all_transporters"):
                try:
                    transporters = list(self.data_manager.transporters.get_all_transporters() or [])
                except Exception:
                    transporters = []
        dlg = RoutePlannerDialog(
            orders=orders,
            data_manager=self.data_manager,
            transporters=transporters,
            parent=self,
        )
        dlg.exec()

    def _open_warehouse_tasks_from_caisse(self) -> None:
        from ui.widgets.appliance_desks.warehouse_task_dialog import WarehouseTaskDialog
        dlg = WarehouseTaskDialog(data_manager=self.data_manager, parent=self)
        dlg.exec()

    def _open_admin_drivers_map_from_caisse(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from api.driver_portal import get_lan_ip
        QDesktopServices.openUrl(QUrl(f"http://{get_lan_ip()}:8787/admin/drivers-map"))

    def _open_retour_dialog(self) -> None:
        dlg = BonRetourDialog(self.data_manager, self)
        if dlg.exec() == QDialog.Accepted and dlg.result_data:
            r = dlg.result_data
            QMessageBox.information(
                self,
                tr("desks.caisse.desk.msg_retour_ok_title"),
                tr(
                    "desks.caisse.desk.msg_retour_ok_body",
                    bond_no=r.get("return_bond_number"),
                    amount=format_money(float(r.get("credited_virtual_amount", 0.0))),
                ),
            )
            self._on_order_selected()

    def _show_client_wallet_dialog(self) -> None:
        """Opens the modal dialog displaying the client's Versement and Virtual Credit Wallet balance."""
        cid = None
        if self._selected_order:
            try:
                cid = int(self._selected_order.get("Client_ID") or 0) or None
            except Exception:
                cid = None

        dlg = ClientWalletDialog(data_manager=self.data_manager, parent=self, default_client_id=cid)
        dlg.exec()
        if self._selected_order:
            self._on_order_selected()
