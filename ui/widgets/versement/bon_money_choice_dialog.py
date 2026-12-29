# -*- coding: utf-8 -*-
"""
Clean 3-Button Money Choice Dialog shown when a Bon edit produces a Surplus
or when a Bon with prior payments is deleted/cancelled.
"""

from typing import Optional
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money_ltr
from ui.icons import get_duotone_icon
from ui.theme_tokens import fit_dialog_to_screen


class BonMoneyChoiceDialog(QDialog):
    """
    Explicit 3-option financial decision modal:
      - 'REFUND_CAISSE': Disburse cash refund from Caisse
      - 'CLIENT_AVOIR': Credit client wallet (Avoir) with no cash movement
      - 'NONE': Defer financial movement (keep calculated surplus / cancel without cash movement)
    """

    def __init__(
        self,
        order_number: str,
        amount: float,
        context_mode: str = "SURPLUS",  # "SURPLUS" or "DELETE"
        client_name: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.order_number = str(order_number or "")
        self.amount = round(float(amount or 0.0), 2)
        self.context_mode = (context_mode or "SURPLUS").upper()
        self.client_name = str(client_name or "").strip()
        self.chosen_action: Optional[str] = None
        self.reason_text: str = ""
        self.return_condition: str = "GOOD"
        self.refund_method: str = "Cash"

        self.setModal(True)
        self.setMinimumWidth(520)
        self.resize(560, 400)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        fit_dialog_to_screen(self, center=True)

    def _init_ui(self) -> None:
        self.setStyleSheet("QDialog { background-color: #FFFFFF; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        self.lbl_hdr = QLabel()
        self.lbl_hdr.setStyleSheet("font-size: 15px; font-weight: 800; color: #0F172A;")
        root.addWidget(self.lbl_hdr)

        is_del = self.context_mode == "DELETE"
        card_bg = "#FEF2F2" if is_del else "#F0FDF4"
        card_br = "#FCA5A5" if is_del else "#86EFAC"
        card_fg = "#991B1B" if is_del else "#166534"
        amt_fg = "#B91C1C" if is_del else "#15803D"

        amt_card = QFrame()
        amt_card.setStyleSheet(
            f"QFrame {{ background-color: {card_bg}; border: 1.5px solid {card_br}; border-radius: 10px; }}"
        )
        ac_lay = QVBoxLayout(amt_card)
        ac_lay.setContentsMargins(14, 12, 14, 12)
        ac_lay.setSpacing(4)

        self.lbl_msg = QLabel()
        self.lbl_msg.setWordWrap(True)
        self.lbl_msg.setStyleSheet(f"font-size: 12.5px; color: {card_fg}; font-weight: 700; border: none; background: transparent;")
        ac_lay.addWidget(self.lbl_msg)

        lbl_amt = QLabel(f"{format_money_ltr(self.amount)} DA")
        lbl_amt.setStyleSheet(f"font-size: 20px; font-weight: 900; color: {amt_fg}; border: none; background: transparent;")
        ac_lay.addWidget(lbl_amt)
        root.addWidget(amt_card)

        self.txt_reason = QLineEdit()
        self.txt_reason.setFixedHeight(36)
        self.txt_reason.setStyleSheet(
            "QLineEdit { border: 1px solid #CBD5E1; border-radius: 7px; padding: 0 10px; font-size: 12px; }"
        )
        root.addWidget(self.txt_reason)

        self.chk_defective = QCheckBox()
        self.chk_defective.setStyleSheet(
            "QCheckBox { font-size: 12px; font-weight: 700; color: #B45309; padding: 4px 2px; }"
        )
        self.chk_defective.setVisible(self.context_mode == "DELETE")
        root.addWidget(self.chk_defective)

        # Refund payment method selector (Cash / BaridiMob / Virement Bancaire / CCP)
        pm_row = QHBoxLayout()
        pm_row.setSpacing(8)
        self.lbl_pm = QLabel()
        self.lbl_pm.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        pm_row.addWidget(self.lbl_pm)
        self.cmb_refund_method = QComboBox()
        self.cmb_refund_method.setFixedHeight(34)
        self.cmb_refund_method.addItem("", "Cash")
        self.cmb_refund_method.addItem("📱 BaridiMob", "BaridiMob")
        self.cmb_refund_method.addItem("", "Virement Bancaire")
        self.cmb_refund_method.addItem("📮 CCP", "CCP")
        self.cmb_refund_method.setStyleSheet(
            "QComboBox { background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:7px; padding:0 10px; font-weight:700; font-size:12px; }"
        )
        pm_row.addWidget(self.cmb_refund_method, 1)
        root.addLayout(pm_row)

        # 2 Explicit Action Buttons
        self.btn_refund = QPushButton()
        self.btn_refund.setIcon(get_duotone_icon("wallet_out", 16))
        self.btn_refund.setFixedHeight(46)
        self.btn_refund.setCursor(Qt.PointingHandCursor)
        self.btn_refund.clicked.connect(lambda: self._pick("REFUND_CAISSE"))
        root.addWidget(self.btn_refund)

        self.btn_avoir = QPushButton()
        self.btn_avoir.setIcon(get_duotone_icon("wallet", 16))
        self.btn_avoir.setFixedHeight(46)
        self.btn_avoir.setCursor(Qt.PointingHandCursor)
        self.btn_avoir.clicked.connect(lambda: self._pick("CLIENT_AVOIR"))
        root.addWidget(self.btn_avoir)

        foot = QHBoxLayout()
        foot.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(34)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        foot.addWidget(self.btn_cancel)
        root.addLayout(foot)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        txt_align = "right" if is_rtl() else "left"
        title_key = (
            "desks.caisse.unified.money_choice_title_delete"
            if self.context_mode == "DELETE"
            else "desks.caisse.unified.money_choice_title_surplus"
        )
        body_key = (
            "desks.caisse.unified.money_choice_body_delete"
            if self.context_mode == "DELETE"
            else "desks.caisse.unified.money_choice_body_surplus"
        )
        self.setWindowTitle(tr(title_key))
        self.lbl_hdr.setText(tr(title_key))
        self.lbl_msg.setText(
            tr(
                body_key,
                order_num=self.order_number,
                amount=format_money_ltr(self.amount),
                client=self.client_name or "-",
            )
        )
        self.txt_reason.setPlaceholderText(tr("desks.caisse.unified.money_choice_reason_ph"))
        self.chk_defective.setText(tr("desks.caisse.unified.chk_defective_return"))
        self.lbl_pm.setText(tr("versement.money_choice.lbl_refund_method"))
        if hasattr(self, "cmb_refund_method"):
            for i_pm in range(self.cmb_refund_method.count()):
                pm_val = self.cmb_refund_method.itemData(i_pm)
                if pm_val == "Cash":
                    self.cmb_refund_method.setItemText(i_pm, tr("versement.money_choice.method_cash"))
                elif pm_val == "Virement Bancaire":
                    self.cmb_refund_method.setItemText(i_pm, tr("versement.money_choice.method_bank_transfer"))
        self.btn_refund.setText(tr("versement.money_choice.btn_refund_client"))
        self.btn_refund.setStyleSheet(
            f"QPushButton {{ background-color: #FEF2F2; color: #B91C1C; border: 1.5px solid #FCA5A5; border-radius: 8px; font-size: 12.5px; font-weight: 700; text-align: {txt_align}; padding: 0 14px; }}"
            "QPushButton:hover { background-color: #FEE2E2; border-color: #DC2626; }"
        )
        self.btn_avoir.setText(tr("desks.caisse.unified.choice_client_avoir"))
        self.btn_avoir.setStyleSheet(
            f"QPushButton {{ background-color: #EFF6FF; color: #1D4ED8; border: 1.5px solid #93C5FD; border-radius: 8px; font-size: 12.5px; font-weight: 700; text-align: {txt_align}; padding: 0 14px; }}"
            "QPushButton:hover { background-color: #DBEAFE; border-color: #2563EB; }"
        )
        self.btn_cancel.setText(tr("common.cancel"))

    def _pick(self, action: str) -> None:
        self.chosen_action = action
        self.reason_text = self.txt_reason.text().strip()
        self.return_condition = "DEFECTIVE" if (hasattr(self, "chk_defective") and self.chk_defective.isChecked()) else "GOOD"
        if hasattr(self, "cmb_refund_method"):
            self.refund_method = str(self.cmb_refund_method.currentData() or "Cash")
        self.accept()
