# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/caisse_versement_flow_dialogs.py
===========================================================
Sequential dialogs for applying a client's Versement balance during Caisse checkout:
1. VersementTypeChoiceDialog: Allows choosing between Versement Réel and Versement Virtuel.
2. VersementAmountApplyDialog: Lets the cashier enter the exact deduction amount while
   prominently displaying the client's remaining balance (الباقي).
"""

from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ui.widgets.appliance_desks._theme import (
    BRAND_TEAL,
    BRAND_TEAL_BORDER,
    BRAND_TEAL_TINT,
    CARD_BG,
    INPUT_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
    STATUS_DANGER,
    STATUS_INFO,
    STATUS_INFO_BG,
    STATUS_INFO_BORDER,
    STATUS_SUCCESS,
    SUBTLE_BG,
    TEXT_BODY,
    TEXT_MUTED,
    TEXT_PRIMARY,
)


def _center_dialog_on_screen(dlg: QDialog) -> None:
    screen = dlg.screen() or QGuiApplication.primaryScreen()
    if screen is not None:
        geo = screen.availableGeometry()
        dlg.adjustSize()
        dlg.move(geo.center() - dlg.rect().center())


def _parse_decimal_input(text: str) -> float:
    raw = (text or "").strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
    if not raw:
        return 0.0
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.0


class VersementTypeChoiceDialog(QDialog):
    """First dialog: choose between Versement Réel or Versement Virtuel."""

    def __init__(
        self,
        client_name: str,
        real_balance: float,
        virtual_balance: float,
        parent=None,
    ):
        super().__init__(parent)
        self.client_name = str(client_name or "").strip() or "Client"
        self.real_balance = max(0.0, float(real_balance or 0.0))
        self.virtual_balance = max(0.0, float(virtual_balance or 0.0))
        self.selected_type: Optional[str] = None

        self.setMinimumWidth(340)
        self.resize(460, 350)
        self.setModal(True)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        _center_dialog_on_screen(self)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        _center_dialog_on_screen(self)

    def _init_ui(self) -> None:
        self.setObjectName("VersementTypeChoiceDialog")
        self.setStyleSheet(f"""
            QDialog#VersementTypeChoiceDialog {{
                background-color: {CARD_BG};
            }}
            QDialog#VersementTypeChoiceDialog QLabel {{
                border: none;
                background: transparent;
                color: {TEXT_PRIMARY};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        self.hdr_lbl = QLabel()
        self.hdr_lbl.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {TEXT_PRIMARY};")
        layout.addWidget(self.hdr_lbl)

        self.sub_lbl = QLabel()
        self.sub_lbl.setWordWrap(True)
        self.sub_lbl.setStyleSheet(f"font-size: 12.5px; color: {TEXT_BODY};")
        layout.addWidget(self.sub_lbl)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)

        self.btn_real = QPushButton()
        self.btn_real.setObjectName("BtnChooseVersementReal")
        self.btn_real.setIcon(get_duotone_icon("pay_cash", 24))
        self.btn_real.setIconSize(QSize(24, 24))
        self.btn_real.setCursor(Qt.PointingHandCursor)
        self.btn_real.setMinimumHeight(86)
        self.btn_real.setStyleSheet(f"""
            QPushButton {{
                background-color: {BRAND_TEAL_TINT};
                color: {BRAND_TEAL};
                border: 1.5px solid {BRAND_TEAL_BORDER};
                border-radius: 8px;
                padding: 12px 14px;
                font-size: 13.5px;
                font-weight: 800;
                text-align: center;
            }}
            QPushButton:hover {{
                background-color: #D1EFEA;
                border: 2px solid {BRAND_TEAL};
            }}
        """)
        self.btn_real.clicked.connect(lambda: self._select_type("REAL"))
        cards_row.addWidget(self.btn_real, 1)

        self.btn_virtual = QPushButton()
        self.btn_virtual.setObjectName("BtnChooseVersementVirtual")
        self.btn_virtual.setIcon(get_duotone_icon("return_arrow", 24))
        self.btn_virtual.setIconSize(QSize(24, 24))
        self.btn_virtual.setCursor(Qt.PointingHandCursor)
        self.btn_virtual.setMinimumHeight(86)
        self.btn_virtual.setStyleSheet(f"""
            QPushButton {{
                background-color: {STATUS_INFO_BG};
                color: {STATUS_INFO};
                border: 1.5px solid {STATUS_INFO_BORDER};
                border-radius: 8px;
                padding: 12px 14px;
                font-size: 13.5px;
                font-weight: 800;
                text-align: center;
            }}
            QPushButton:hover {{
                background-color: #DBEAFE;
                border: 2px solid {STATUS_INFO};
            }}
        """)
        self.btn_virtual.clicked.connect(lambda: self._select_type("VIRTUAL"))
        cards_row.addWidget(self.btn_virtual, 1)

        layout.addLayout(cards_row)

        footer = QHBoxLayout()
        footer.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setFixedHeight(38)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_cancel.clicked.connect(self.reject)
        footer.addWidget(self.btn_cancel)
        layout.addLayout(footer)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.versement_flow.choice_title"))
        self.hdr_lbl.setText(tr("desks.versement_flow.choice_header"))
        self.sub_lbl.setText(tr("desks.versement_flow.choice_sub", client=self.client_name))
        self.btn_real.setText(tr("desks.versement_flow.btn_real", amount=format_money(self.real_balance)))
        self.btn_virtual.setText(tr("desks.versement_flow.btn_virtual", amount=format_money(self.virtual_balance)))
        self.btn_cancel.setText(tr("desks.versement_flow.btn_cancel"))

    def _select_type(self, versement_type: str) -> None:
        self.selected_type = versement_type
        self.accept()


class VersementAmountApplyDialog(QDialog):
    """Second dialog: enter deduction amount and show client's remaining balance clearly."""

    def __init__(
        self,
        client_name: str,
        versement_type: str,
        available_balance: float,
        order_due: float,
        initial_amount: float = 0.0,
        parent=None,
    ):
        super().__init__(parent)
        self.client_name = str(client_name or "").strip() or "Client"
        self.versement_type = "VIRTUAL" if str(versement_type).upper() == "VIRTUAL" else "REAL"
        self.available_balance = max(0.0, float(available_balance or 0.0))
        self.order_due = max(0.0, float(order_due or 0.0))
        self.applied_amount: float = 0.0

        self.setMinimumWidth(340)
        self.resize(460, 350)
        self.setModal(True)
        self._init_ui(initial_amount)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        _center_dialog_on_screen(self)

    @property
    def type_label(self) -> str:
        key = "desks.versement_flow.type_virtual" if self.versement_type == "VIRTUAL" else "desks.versement_flow.type_real"
        return tr(key)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        _center_dialog_on_screen(self)

    def _init_ui(self, initial_amount: float) -> None:
        self.setObjectName("VersementAmountApplyDialog")
        self.setStyleSheet(f"""
            QDialog#VersementAmountApplyDialog {{
                background-color: {CARD_BG};
            }}
            QDialog#VersementAmountApplyDialog QLabel {{
                border: none;
                background: transparent;
                color: {TEXT_PRIMARY};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        self.title_lbl = QLabel()
        self.title_lbl.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {BRAND_TEAL};")
        layout.addWidget(self.title_lbl)

        summary_card = QFrame()
        summary_card.setObjectName("VersementApplySummaryCard")
        summary_card.setStyleSheet(f"""
            QFrame#VersementApplySummaryCard {{
                background-color: {SUBTLE_BG};
                border: 1px solid #E2E8F0;
                border-radius: 6px;
            }}
            QFrame#VersementApplySummaryCard QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        s_layout = QVBoxLayout(summary_card)
        s_layout.setContentsMargins(12, 10, 12, 10)
        s_layout.setSpacing(4)

        self.lbl_info = QLabel()
        self.lbl_info.setStyleSheet(f"font-size: 12.5px; color: {TEXT_BODY}; line-height: 1.4;")
        s_layout.addWidget(self.lbl_info)
        layout.addWidget(summary_card)

        self.lbl_input = QLabel()
        self.lbl_input.setStyleSheet(f"font-size: 12.5px; font-weight: 700; color: {TEXT_BODY};")
        layout.addWidget(self.lbl_input)

        amt_row = QHBoxLayout()
        amt_row.setSpacing(8)

        max_applicable = max(0.0, min(self.available_balance, self.order_due))
        default_val = initial_amount if initial_amount > 0 else max_applicable
        default_txt = str(int(default_val)) if float(default_val).is_integer() else f"{default_val:.2f}"

        self.txt_amount = QLineEdit(default_txt if default_val > 0 else "0")
        self.txt_amount.setObjectName("TxtVersementDeductAmount")
        self.txt_amount.setFixedHeight(44)
        self.txt_amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.txt_amount.setStyleSheet(
            INPUT_QSS + f"QLineEdit {{ font-size: 20px; font-weight: 800; color: {TEXT_PRIMARY}; }}"
        )
        self.txt_amount.textChanged.connect(self._recalculate_preview)
        self.txt_amount.returnPressed.connect(self._confirm)
        self.txt_amount.selectAll()
        amt_row.addWidget(self.txt_amount, 1)

        self.btn_max = QPushButton()
        self.btn_max.setCursor(Qt.PointingHandCursor)
        self.btn_max.setFixedHeight(44)
        self.btn_max.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_max.clicked.connect(self._fill_max)
        amt_row.addWidget(self.btn_max)
        layout.addLayout(amt_row)

        # Prominent client remaining balance card (الباقي)
        rem_card = QFrame()
        rem_card.setObjectName("VersementRemainingBalanceCard")
        rem_card.setStyleSheet(f"""
            QFrame#VersementRemainingBalanceCard {{
                background-color: {BRAND_TEAL_TINT};
                border: none;
                border-left: 3px solid {BRAND_TEAL};
                border-radius: 6px;
            }}
            QFrame#VersementRemainingBalanceCard QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        r_layout = QVBoxLayout(rem_card)
        r_layout.setContentsMargins(12, 10, 12, 10)
        r_layout.setSpacing(4)

        self.lbl_client_remaining = QLabel("")
        self.lbl_client_remaining.setObjectName("LblClientRemainingAfterVersement")
        self.lbl_client_remaining.setStyleSheet(
            f"font-size: 15px; font-weight: 800; color: {BRAND_TEAL};"
        )
        r_layout.addWidget(self.lbl_client_remaining)

        self.lbl_order_remaining = QLabel("")
        self.lbl_order_remaining.setObjectName("LblOrderRemainingAfterVersement")
        self.lbl_order_remaining.setStyleSheet(
            f"font-size: 12px; font-weight: 700; color: {TEXT_BODY};"
        )
        r_layout.addWidget(self.lbl_order_remaining)
        layout.addWidget(rem_card)

        self.lbl_error = QLabel("")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {STATUS_DANGER};")
        self.lbl_error.setVisible(False)
        layout.addWidget(self.lbl_error)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()

        self.btn_cancel = QPushButton()
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setFixedHeight(40)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_confirm = QPushButton()
        self.btn_confirm.setObjectName("BtnConfirmVersementApply")
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setFixedHeight(40)
        self.btn_confirm.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_confirm.clicked.connect(self._confirm)
        btn_row.addWidget(self.btn_confirm)
        layout.addLayout(btn_row)

        self._recalculate_preview()

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        tl = self.type_label
        self.setWindowTitle(tr("desks.versement_flow.apply_title", type_label=tl))
        self.title_lbl.setText(tr("desks.versement_flow.apply_header", type_label=tl))
        self.lbl_info.setText(
            tr(
                "desks.versement_flow.apply_summary",
                client=self.client_name,
                type_label=tl,
                color=BRAND_TEAL,
                avail=format_money(self.available_balance),
                due=format_money(self.order_due),
            )
        )
        self.lbl_input.setText(tr("desks.versement_flow.apply_lbl_input"))
        self.btn_max.setText(tr("desks.versement_flow.btn_max"))
        self.btn_cancel.setText(tr("desks.versement_flow.btn_cancel"))
        self.btn_confirm.setText(tr("desks.versement_flow.btn_confirm"))
        self._recalculate_preview()

    def _fill_max(self) -> None:
        max_val = max(0.0, min(self.available_balance, self.order_due))
        self.txt_amount.setText(str(int(max_val)) if max_val.is_integer() else f"{max_val:.2f}")
        self.txt_amount.setFocus()
        self.txt_amount.selectAll()

    def _recalculate_preview(self) -> None:
        amt = _parse_decimal_input(self.txt_amount.text())
        rem_client = max(0.0, self.available_balance - amt)
        rem_order = max(0.0, self.order_due - amt)
        tl = self.type_label

        self.lbl_client_remaining.setText(
            tr("desks.versement_flow.lbl_client_remaining", amount=format_money(rem_client))
        )
        self.lbl_order_remaining.setText(
            tr("desks.versement_flow.lbl_order_remaining", amount=format_money(rem_order))
        )

        err_msg = ""
        if self.available_balance <= 0.0:
            err_msg = tr("desks.versement_flow.err_zero_balance", type_label=tl)
        elif amt <= 0.0:
            err_msg = tr("desks.versement_flow.err_amount_zero")
        elif amt > self.available_balance + 0.01:
            err_msg = tr(
                "desks.versement_flow.err_exceeds_balance",
                type_label=tl,
                avail=format_money(self.available_balance),
            )
        elif amt > self.order_due + 0.01:
            err_msg = tr(
                "desks.versement_flow.err_exceeds_order",
                due=format_money(self.order_due),
            )

        if err_msg:
            self.lbl_client_remaining.setStyleSheet(
                f"font-size: 15px; font-weight: 800; color: {STATUS_DANGER};"
            )
            self.lbl_error.setText(err_msg)
            self.lbl_error.setVisible(True)
            self.btn_confirm.setEnabled(False)
            self.btn_confirm.setToolTip(err_msg)
        else:
            self.lbl_client_remaining.setStyleSheet(
                f"font-size: 15px; font-weight: 800; color: {STATUS_SUCCESS};"
            )
            self.lbl_error.setVisible(False)
            self.btn_confirm.setEnabled(True)
            self.btn_confirm.setToolTip(tr("desks.versement_flow.confirm_tooltip"))

    def _confirm(self) -> None:
        self._recalculate_preview()
        if not self.btn_confirm.isEnabled():
            return
        self.applied_amount = round(_parse_decimal_input(self.txt_amount.text()), 2)
        self.accept()
