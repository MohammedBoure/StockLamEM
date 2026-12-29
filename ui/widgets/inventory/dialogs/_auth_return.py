# -*- coding: utf-8 -*-
"""Admin authorization and direct supplier return dialogs."""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QLineEdit, QSpinBox, QHBoxLayout, QPushButton, QLabel,
    QMessageBox, QFrame,
)
from PySide6.QtCore import Qt
from i18n import get_translator, is_rtl, tr
from ui.formatting import quantity_to_int
from ui.theme_tokens import CARD_BG, scoped_dialog_qss

class AdminStockAuthDialog(QDialog):
    """Dialogue d'authentification Administrateur requis pour Sortie et Ajustement de stock."""

    def __init__(self, action_label: str, item_summary: str, data_manager=None, parent=None):
        super().__init__(parent)
        self.setObjectName("AdminStockAuthDialog")
        self.action_label = action_label
        self.item_summary = item_summary
        self.resize(440, 320)
        self.setMinimumSize(340, 260)
        self.setStyleSheet(scoped_dialog_qss("AdminStockAuthDialog", bg=CARD_BG))
        self.data_manager = data_manager
        self.approved = False
        self.admin_user_id = None
        self._init_ui(action_label, item_summary)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self, action_label: str, item_summary: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 14px; font-weight: bold; color: #007572;")
        layout.addWidget(self.lbl_title)

        card = QFrame()
        card.setObjectName("AdminAuthSummaryCard")
        card.setStyleSheet(
            "QFrame#AdminAuthSummaryCard { background-color: #F8FAFC; border: 1px solid #DDE3EA; border-radius: 6px; }"
            "QFrame#AdminAuthSummaryCard QLabel { border: none; background: transparent; }"
        )
        card_form = QFormLayout(card)
        card_form.setContentsMargins(12, 8, 12, 8)
        card_form.setSpacing(4)
        self.lbl_card_action = QLabel()
        self.lbl_card_item = QLabel()
        card_form.addRow(self.lbl_card_action, QLabel(f"<b>{action_label}</b>"))
        card_form.addRow(self.lbl_card_item, QLabel(f"<b>{item_summary}</b>"))
        layout.addWidget(card)

        self.lbl_u = QLabel()
        self.lbl_u.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        layout.addWidget(self.lbl_u)
        self.txt_admin_user = QLineEdit("admin")
        self.txt_admin_user.setFixedHeight(34)
        layout.addWidget(self.txt_admin_user)

        self.lbl_p = QLabel()
        self.lbl_p.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        layout.addWidget(self.lbl_p)
        self.txt_password = QLineEdit()
        self.txt_password.setFixedHeight(34)
        self.txt_password.setEchoMode(QLineEdit.Password)
        self.txt_password.returnPressed.connect(self._verify_credentials)
        layout.addWidget(self.txt_password)

        layout.addStretch()

        btn_box = QHBoxLayout()
        btn_box.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel)

        self.btn_auth = QPushButton()
        self.btn_auth.setFixedHeight(36)
        self.btn_auth.setCursor(Qt.PointingHandCursor)
        self.btn_auth.setStyleSheet(
            "QPushButton { background-color: #007572; color: white; font-weight: bold; "
            "padding: 0 16px; border-radius: 5px; border: none; }"
            "QPushButton:hover { background-color: #005A57; }"
        )
        self.btn_auth.clicked.connect(self._verify_credentials)
        btn_box.addWidget(self.btn_auth)
        layout.addLayout(btn_box)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.admin_auth.title", action=self.action_label))
        self.lbl_title.setText(tr("inventory.dialogs.admin_auth.header", action=self.action_label))
        self.lbl_card_action.setText(tr("inventory.dialogs.admin_auth.lbl_action"))
        self.lbl_card_item.setText(tr("inventory.dialogs.admin_auth.lbl_item"))
        self.lbl_u.setText(tr("inventory.dialogs.admin_auth.lbl_user"))
        self.lbl_p.setText(tr("inventory.dialogs.admin_auth.lbl_password"))
        self.txt_password.setPlaceholderText(tr("inventory.dialogs.admin_auth.password_placeholder"))
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_auth.setText(tr("inventory.dialogs.admin_auth.btn_authorize"))

    def _verify_credentials(self) -> None:
        username = self.txt_admin_user.text().strip() or "admin"
        secret = self.txt_password.text().strip()
        if not secret:
            QMessageBox.warning(self, tr("common.required_field"), tr("inventory.dialogs.admin_auth.err_empty_password"))
            self.txt_password.setFocus()
            return

        if self.data_manager and hasattr(self.data_manager, "users"):
            user = self.data_manager.users.authenticate(username, secret)
            from ui.navigation_permissions import has_permission
            if user and has_permission(user, "tab_inv_stock_auth"):
                self.approved = True
                self.admin_user_id = int(user.get("User_ID") or 1)
                self.accept()
                return

        QMessageBox.warning(
            self,
            tr("inventory.dialogs.admin_auth.err_denied_title"),
            tr("inventory.dialogs.admin_auth.err_denied_msg"),
        )
        self.txt_password.clear()
        self.txt_password.setFocus()

class DirectBonRetourDialog(QDialog):
    """نافذة مبسطة لإنشاء Bon de Retour / Avoir مباشرة من المخزون الحالي بخانة إدخال واحدة للكمية."""

    def __init__(self, batch_data: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("DirectBonRetourDialog")
        self.batch_data = batch_data or {}
        self.resize(430, 260)
        self.setMinimumSize(340, 220)
        self.setStyleSheet(scoped_dialog_qss("DirectBonRetourDialog", bg=CARD_BG))
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 14px; font-weight: bold; color: #007572;")
        layout.addWidget(self.lbl_title)

        card = QFrame()
        card.setObjectName("AdminAuthSummaryCard")
        card.setStyleSheet(
            "QFrame#AdminAuthSummaryCard { background-color: #F8FAFC; border: 1px solid #DDE3EA; border-radius: 6px; }"
            "QFrame#AdminAuthSummaryCard QLabel { border: none; background: transparent; }"
        )
        form = QFormLayout(card)
        form.setContentsMargins(12, 10, 12, 10)
        form.setSpacing(6)

        prod_name = self.batch_data.get("Product_Name") or "---"
        sup_name = self.batch_data.get("Supplier_Name") or "---"
        br_id = self.batch_data.get("BR_ID")
        bl_ref = (
            self.batch_data.get("Supplier_BL_Ref")
            or self.batch_data.get("BL_Number")
            or self.batch_data.get("Supplier_Invoice_Ref")
            or (f"BR #{br_id}" if br_id else "---")
        )
        self.max_qty = max(1, quantity_to_int(self.batch_data.get("Quantity_Current", 1)))

        self.lbl_prod_key = QLabel()
        self.lbl_sup_key = QLabel()
        self.lbl_bl_key = QLabel()
        form.addRow(self.lbl_prod_key, QLabel(f"<b>{prod_name}</b>"))
        form.addRow(self.lbl_sup_key, QLabel(f"<b>{sup_name}</b>"))
        form.addRow(self.lbl_bl_key, QLabel(f"<b>{bl_ref}</b>"))
        layout.addWidget(card)

        qty_row = QHBoxLayout()
        self.lbl_qty = QLabel()
        qty_row.addWidget(self.lbl_qty)
        self.spin_qty_return = QSpinBox()
        self.spin_qty_return.setRange(1, self.max_qty)
        self.spin_qty_return.setValue(1)
        self.spin_qty_return.setFixedHeight(34)
        self.spin_qty_return.setMinimumWidth(110)
        qty_row.addWidget(self.spin_qty_return)
        layout.addLayout(qty_row)

        layout.addStretch()

        btn_box = QHBoxLayout()
        btn_box.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel)

        self.btn_confirm = QPushButton()
        self.btn_confirm.setFixedHeight(36)
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet(
            "QPushButton { background-color: #007572; color: white; font-weight: bold; "
            "padding: 0 16px; border-radius: 5px; border: none; }"
            "QPushButton:hover { background-color: #005A57; }"
        )
        self.btn_confirm.clicked.connect(self.accept)
        btn_box.addWidget(self.btn_confirm)
        layout.addLayout(btn_box)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.direct_bon_retour.title"))
        self.lbl_title.setText(tr("inventory.dialogs.direct_bon_retour.header"))
        self.lbl_prod_key.setText(tr("inventory.dialogs.direct_bon_retour.lbl_product"))
        self.lbl_sup_key.setText(tr("inventory.dialogs.direct_bon_retour.lbl_supplier"))
        self.lbl_bl_key.setText(tr("inventory.dialogs.direct_bon_retour.lbl_bl"))
        self.lbl_qty.setText(tr("inventory.dialogs.direct_bon_retour.lbl_qty", max_qty=self.max_qty))
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_confirm.setText(tr("inventory.dialogs.direct_bon_retour.btn_confirm"))

    def get_qty(self) -> int:
        return int(self.spin_qty_return.value())
