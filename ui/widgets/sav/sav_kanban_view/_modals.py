# -*- coding: utf-8 -*-
"""Shared SAV input styles and irreparable compensation modal."""

import logging
from ui.formatting import format_money
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)
from i18n import get_translator, is_rtl, tr
from ui.icons import get_duotone_icon

logger = logging.getLogger("StockLamPlus.SAVKanban")

INPUT_STYLE = """
    QLineEdit, QComboBox, QDoubleSpinBox {
        background-color: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-radius: 6px;
        padding: 6px 10px;
        font-size: 9.5pt;
        color: #0F172A;
        min-height: 20px;
    }
    QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {
        border: 1.5px solid #0E7471;
    }
"""

class IrreparableDefectModal(QDialog):
    """
    Minimal irreparable appliance compensation dialog.
    Credits the customer's virtual wallet with zero physical cash drawer impact.
    """

    def __init__(
        self,
        ticket_id: str,
        client_name: str,
        appliance_model: str,
        purchase_price: float,
        parent=None,
    ):
        super().__init__(parent)
        self.resize(460, 320)
        self.setMinimumSize(360, 280)
        self.setStyleSheet(
            "QDialog { background-color: #FFFFFF; color: #0F172A; }"
            "QLabel { border: none; background: transparent; color: #334155; font-size: 12px; }"
            + INPUT_STYLE
        )
        self.compensation_confirmed = False
        self.compensation_amount = purchase_price
        self._base_price = purchase_price
        self._ticket_id = ticket_id
        self._client_name = client_name
        self._appliance_model = appliance_model
        self._init_ui(ticket_id, client_name, appliance_model, purchase_price)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self, ticket_id: str, client_name: str, model: str, price: float) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        self.lbl_header = QLabel()
        self.lbl_header.setFont(QFont("Segoe UI", 11, QFont.Bold))
        self.lbl_header.setStyleSheet("color: #DC2626;")
        layout.addWidget(self.lbl_header)

        self.details = QLabel()
        self.details.setStyleSheet("color: #0F172A; padding: 4px 0;")
        layout.addWidget(self.details)

        self.lbl_policy = QLabel()
        layout.addWidget(self.lbl_policy)
        self.cbo_policy = QComboBox()
        self.cbo_policy.setFixedHeight(36)
        self.cbo_policy.addItem("", 1.0)
        self.cbo_policy.addItem("", 0.8)
        self.cbo_policy.addItem("", 0.5)
        self.cbo_policy.currentIndexChanged.connect(self._update_policy_amount)
        layout.addWidget(self.cbo_policy)

        self.n_desc = QLabel()
        self.n_desc.setStyleSheet("color: #64748B; font-size: 11.5px;")
        layout.addWidget(self.n_desc)

        self.lbl_credit_amt = QLabel()
        self.lbl_credit_amt.setFont(QFont("Segoe UI", 12, QFont.Bold))
        self.lbl_credit_amt.setStyleSheet("color: #0E7471;")
        layout.addWidget(self.lbl_credit_amt)

        layout.addStretch()

        btn_box = QHBoxLayout()
        btn_box.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #334155; font-weight: 600; padding: 0 16px; border: 1px solid #CBD5E1; border-radius: 6px; }"
            "QPushButton:hover { background: #F1F5F9; }"
        )
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel)

        self.btn_confirm = QPushButton()
        self.btn_confirm.setFixedHeight(36)
        self.btn_confirm.setIcon(get_duotone_icon("payment_white", 16))
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet(
            "QPushButton { background: #0E7471; color: #FFFFFF; font-weight: 700; padding: 0 18px; border: none; border-radius: 6px; }"
            "QPushButton:hover { background: #0A5C59; }"
        )
        self.btn_confirm.clicked.connect(self._confirm_credit)
        btn_box.addWidget(self.btn_confirm)

        layout.addLayout(btn_box)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("sav.irreparable_dialog.title"))
        self.lbl_header.setText(tr("sav.irreparable_dialog.header"))
        self.details.setText(
            tr(
                "sav.irreparable_dialog.details_html",
                ticket=self._ticket_id,
                client=self._client_name,
                model=self._appliance_model,
                price=format_money(self._base_price),
            )
        )
        self.lbl_policy.setText(tr("sav.irreparable_dialog.lbl_policy"))
        policy_keys = (
            "sav.irreparable_dialog.policy_100",
            "sav.irreparable_dialog.policy_80",
            "sav.irreparable_dialog.policy_50",
        )
        for idx, key in enumerate(policy_keys):
            if idx < self.cbo_policy.count():
                self.cbo_policy.setItemText(idx, tr(key))
        self.n_desc.setText(tr("sav.irreparable_dialog.desc"))
        self.lbl_credit_amt.setText(
            tr("sav.irreparable_dialog.avoir_fmt", amount=format_money(self.compensation_amount))
        )
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_confirm.setText(tr("sav.irreparable_dialog.btn_confirm"))

    def _update_policy_amount(self, idx: int) -> None:
        factors = [1.0, 0.8, 0.5]
        factor = factors[idx] if 0 <= idx < len(factors) else 1.0
        self.compensation_amount = round(self._base_price * factor, 2)
        self.lbl_credit_amt.setText(
            tr("sav.irreparable_dialog.avoir_fmt", amount=format_money(self.compensation_amount))
        )

    def _confirm_credit(self) -> None:
        self.compensation_confirmed = True
        self.accept()
