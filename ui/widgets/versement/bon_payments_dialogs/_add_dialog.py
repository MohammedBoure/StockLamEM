# -*- coding: utf-8 -*-
"""Modal dialog for adding a new payment (Versement) to a Bon."""

from decimal import Decimal
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, QSize, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QCheckBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money_ltr
from ui.icons import get_duotone_icon
from ui.theme_tokens import fit_dialog_to_screen
from ui.widgets.payment_account_selector import SubAccountPickerRow
from ._common import PAYMENT_METHODS, _resolve_bonds_manager


class BonPaymentAddDialog(QDialog):
    """Focused modal dialog for adding a new payment (Versement) to a Bon."""

    def __init__(
        self,
        data_manager: Any,
        bon_data: Dict[str, Any],
        current_user: Optional[Dict[str, Any]] = None,
        dialog_title: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._bonds_mgr = _resolve_bonds_manager(data_manager)
        self.bon_data = dict(bon_data or {})
        self.current_user = current_user or {}
        self.result_data: Optional[Dict[str, Any]] = None
        self._custom_dialog_title = dialog_title

        self.setModal(True)
        self.resize(480, 420)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        fit_dialog_to_screen(self, center=True)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        fit_dialog_to_screen(self, center=True)

    def _init_ui(self) -> None:
        self.setObjectName("BonPaymentAddDialog")
        self.setStyleSheet(
            """
            QDialog#BonPaymentAddDialog {
                background-color: #FFFFFF;
                color: #0F172A;
            }
            QLabel {
                border: none;
                background: transparent;
                color: #334155;
            }
            QFrame#BonSummaryStrip {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QDialog#BonPaymentAddDialog QDoubleSpinBox,
            QDialog#BonPaymentAddDialog QLineEdit,
            QDialog#BonPaymentAddDialog QDateEdit {
                background-color: #FFFFFF;
                border: 1.5px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 10px;
                min-height: 28px;
                color: #0F172A;
                font-size: 13px;
                font-weight: 600;
            }
            QDialog#BonPaymentAddDialog QDoubleSpinBox:focus,
            QDialog#BonPaymentAddDialog QLineEdit:focus,
            QDialog#BonPaymentAddDialog QDateEdit:focus {
                border-color: #0E7471;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_duotone_icon("payment", 24).pixmap(24, 24))
        hdr.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        ord_num = str(self.bon_data.get("Order_Number") or f"Bon #{self.bon_data.get('Order_ID', '')}")
        client_name = str(self.bon_data.get("Client_Name") or "Client")
        self.lbl_bon_header = QLabel(ord_num)
        self.lbl_bon_header.setStyleSheet("font-size: 15px; font-weight: 700; color: #0F172A;")
        self.lbl_client_header = QLabel(client_name)
        self.lbl_client_header.setStyleSheet("font-size: 12px; color: #64748B;")
        title_col.addWidget(self.lbl_bon_header)
        title_col.addWidget(self.lbl_client_header)
        hdr.addLayout(title_col, 1)
        root.addLayout(hdr)

        # Summary strip
        total_ttc = float(self.bon_data.get("Total_Amount_TTC") or 0.0)
        total_paid = float(self.bon_data.get("Total_Paid") or 0.0)
        remaining = max(0.0, float(self.bon_data.get("Remaining_Amount") or max(0.0, total_ttc - total_paid)))
        self._remaining = remaining

        strip = QFrame()
        strip.setObjectName("BonSummaryStrip")
        strip_lay = QHBoxLayout(strip)
        strip_lay.setContentsMargins(12, 10, 12, 10)
        strip_lay.setSpacing(12)

        self._summary_title_labels: List[tuple[QLabel, str]] = []
        for title_key, val_txt, color_hex in (
            ("versement.add_dialog.lbl_total_bon", format_money_ltr(total_ttc), "#0F172A"),
            ("versement.add_dialog.lbl_already_paid", format_money_ltr(total_paid), "#0E7471"),
            ("versement.add_dialog.lbl_remaining", format_money_ltr(remaining), "#D97706" if remaining > 0.01 else "#16A34A"),
        ):
            col = QVBoxLayout()
            col.setSpacing(2)
            t = QLabel()
            t.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748B;")
            self._summary_title_labels.append((t, title_key))
            v = QLabel(val_txt)
            v.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {color_hex};")
            col.addWidget(t)
            col.addWidget(v)
            strip_lay.addLayout(col, 1)

        root.addWidget(strip)

        # Amount row
        self.lbl_amt_label = QLabel()
        self.lbl_amt_label.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        root.addWidget(self.lbl_amt_label)

        amt_row = QHBoxLayout()
        amt_row.setSpacing(8)
        self.txt_amount = QDoubleSpinBox()
        self.txt_amount.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.txt_amount.setRange(0.0, 999999999.99)
        self.txt_amount.setDecimals(2)
        self.txt_amount.setSuffix(" DA")
        self.txt_amount.setFixedHeight(38)
        self.txt_amount.setValue(remaining if remaining > 0 else 0.0)
        self.txt_amount.valueChanged.connect(self._validate_live)
        amt_row.addWidget(self.txt_amount, 1)

        self.btn_fill_remaining = QPushButton()
        self.btn_fill_remaining.setFixedHeight(38)
        self.btn_fill_remaining.setCursor(Qt.PointingHandCursor)
        self.btn_fill_remaining.setStyleSheet(
            """
            QPushButton {
                background-color: #FFFFFF;
                border: 1.5px solid #0E7471;
                border-radius: 6px;
                color: #0E7471;
                font-size: 12px;
                font-weight: 700;
                padding: 0 12px;
            }
            QPushButton:hover { background-color: #E6F4F1; }
            """
        )
        self.btn_fill_remaining.clicked.connect(lambda: self.txt_amount.setValue(self._remaining))
        amt_row.addWidget(self.btn_fill_remaining)
        root.addLayout(amt_row)

        # Payment method visual strip
        self.lbl_method_lbl = QLabel()
        self.lbl_method_lbl.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        root.addWidget(self.lbl_method_lbl)

        method_row = QHBoxLayout()
        method_row.setSpacing(8)
        self.method_group = QButtonGroup(self)
        self.method_group.setExclusive(True)
        self.method_buttons: Dict[str, QPushButton] = {}
        for idx, (code, label, icon_name) in enumerate(PAYMENT_METHODS):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.setFixedHeight(36)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(get_duotone_icon(icon_name, 16))
            btn.setIconSize(QSize(16, 16))
            btn.setStyleSheet(
                """
                QPushButton {
                    background-color: #FFFFFF;
                    border: 1px solid #CBD5E1;
                    border-radius: 6px;
                    color: #334155;
                    font-size: 12px;
                    font-weight: 600;
                    padding: 0 8px;
                }
                QPushButton:checked {
                    background-color: #E6F4F1;
                    border: 1.5px solid #0E7471;
                    color: #0E7471;
                    font-weight: 700;
                }
                QPushButton:hover:!checked { background-color: #F8FAFC; }
                """
            )
            self.method_group.addButton(btn)
            self.method_buttons[code] = btn
            method_row.addWidget(btn, 1)
        self.method_group.buttonClicked.connect(self._on_method_button_clicked)
        root.addLayout(method_row)

        self.sub_account_picker = SubAccountPickerRow(data_manager=self.data_manager, parent=self)
        self.sub_account_picker.sync_for_type("Cash")
        root.addWidget(self.sub_account_picker)

        # Date & Notes row
        dn_row = QHBoxLayout()
        dn_row.setSpacing(10)

        date_col = QVBoxLayout()
        date_col.setSpacing(4)
        self.lbl_date_lbl = QLabel()
        self.lbl_date_lbl.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        self.date_edit = QDateEdit()
        self.date_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setFixedHeight(36)
        date_col.addWidget(self.lbl_date_lbl)
        date_col.addWidget(self.date_edit)
        dn_row.addLayout(date_col, 1)

        notes_col = QVBoxLayout()
        notes_col.setSpacing(4)
        self.lbl_notes_lbl = QLabel()
        self.lbl_notes_lbl.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        self.txt_notes = QLineEdit()
        self.txt_notes.setFixedHeight(36)
        notes_col.addWidget(self.lbl_notes_lbl)
        notes_col.addWidget(self.txt_notes)
        dn_row.addLayout(notes_col, 2)
        root.addLayout(dn_row)

        # Optional informational expected date (for Versement follow-up)
        exp_row = QHBoxLayout()
        exp_row.setSpacing(8)
        self.chk_expected_date = QCheckBox(
            "📅 التاريخ المتوقّع للدفعة/الاستلام (شكلي للتذكير فقط):"
            if is_rtl()
            else "📅 Date prévue approximative (à titre indicatif) :"
        )
        self.chk_expected_date.setStyleSheet("font-size: 12px; font-weight: 700; color: #0F766E;")
        self.expected_date_edit = QDateEdit()
        self.expected_date_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.expected_date_edit.setCalendarPopup(True)
        self.expected_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.expected_date_edit.setDate(QDate.currentDate().addDays(7))
        self.expected_date_edit.setFixedHeight(34)
        self.expected_date_edit.setEnabled(False)
        self.chk_expected_date.toggled.connect(self.expected_date_edit.setEnabled)
        exp_row.addWidget(self.chk_expected_date)
        exp_row.addWidget(self.expected_date_edit)
        exp_row.addStretch()
        root.addLayout(exp_row)

        self.lbl_error = QLabel("")
        self.lbl_error.setStyleSheet("font-size: 12px; font-weight: 600; color: #DC2626;")
        self.lbl_error.setVisible(False)
        root.addWidget(self.lbl_error)

        # Footer buttons
        footer = QHBoxLayout()
        footer.setSpacing(10)
        footer.addStretch()

        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            """
            QPushButton {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                color: #334155;
                font-size: 12px;
                font-weight: 600;
                padding: 0 18px;
            }
            QPushButton:hover { background-color: #F8FAFC; }
            """
        )
        self.btn_cancel.clicked.connect(self.reject)
        footer.addWidget(self.btn_cancel)

        self.btn_save = QPushButton("Enregistrer Versement")
        self.btn_save.setFixedHeight(36)
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.setIcon(get_duotone_icon("payment_white", 16))
        self.btn_save.setIconSize(QSize(16, 16))
        self.btn_save.setStyleSheet(
            """
            QPushButton {
                background-color: #0E7471;
                border: none;
                border-radius: 6px;
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
                padding: 0 18px;
            }
            QPushButton:hover { background-color: #0A5C59; }
            QPushButton:disabled { background-color: #F1F5F9; color: #475569; border: 1px solid #CBD5E1; }
            """
        )
        self.btn_save.clicked.connect(self._on_save)
        footer.addWidget(self.btn_save)
        root.addLayout(footer)

        self._validate_live()

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(self._custom_dialog_title or tr("versement.add_dialog.default_title"))
        for lbl, key in self._summary_title_labels:
            lbl.setText(tr(key))
        self.lbl_amt_label.setText(tr("versement.add_dialog.lbl_amount"))
        self.btn_fill_remaining.setText(tr("versement.add_dialog.btn_fill_remaining"))
        fit_dialog_to_screen(self, center=True)
        self.lbl_method_lbl.setText(tr("versement.add_dialog.lbl_method"))
        for code, _label, _icon in PAYMENT_METHODS:
            if code in self.method_buttons:
                self.method_buttons[code].setText(tr(f"versement.add_dialog.method_{code}"))
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.retranslate_ui()
        self.lbl_date_lbl.setText(tr("versement.add_dialog.lbl_date"))
        self.lbl_notes_lbl.setText(tr("versement.add_dialog.lbl_notes"))
        self.txt_notes.setPlaceholderText(tr("versement.add_dialog.notes_placeholder"))
        self.btn_cancel.setText(tr("versement.add_dialog.btn_cancel"))
        self.btn_save.setText(tr("versement.add_dialog.btn_save"))
        self._validate_live()

    def _on_method_button_clicked(self, btn: QPushButton) -> None:
        base_code = "Cash"
        for code, b in self.method_buttons.items():
            if b is btn:
                base_code = code
                break
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.sync_for_type(base_code)

    def _selected_payment_method(self) -> str:
        base_code = "Cash"
        for code, btn in self.method_buttons.items():
            if btn.isChecked():
                base_code = code
                break
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            return self.sub_account_picker.selected_code(base_code)
        return base_code

    def _validate_live(self) -> None:
        val = float(self.txt_amount.value())
        if val <= 0.0:
            self.lbl_error.setText(tr("versement.add_dialog.err_zero"))
            self.lbl_error.setVisible(True)
            self.btn_save.setEnabled(False)
            self.btn_save.setToolTip(tr("versement.add_dialog.err_zero_tip"))
            return
        if self._remaining > 0.0 and val > self._remaining + 0.01:
            rem_txt = format_money_ltr(self._remaining)
            self.lbl_error.setText(tr("versement.add_dialog.err_exceeds", amount=rem_txt))
            self.lbl_error.setVisible(True)
            self.btn_save.setEnabled(False)
            self.btn_save.setToolTip(tr("versement.add_dialog.err_exceeds_tip", amount=rem_txt))
            return
        if self._remaining <= 0.01:
            self.lbl_error.setText(tr("versement.add_dialog.err_already_paid"))
            self.lbl_error.setVisible(True)
            self.btn_save.setEnabled(False)
            self.btn_save.setToolTip(tr("versement.add_dialog.err_already_paid"))
            return
        self.lbl_error.setVisible(False)
        self.btn_save.setEnabled(True)
        self.btn_save.setToolTip(tr("versement.add_dialog.save_tip"))

    def _on_save(self) -> None:
        if self._bonds_mgr is None:
            QMessageBox.critical(self, tr("versement.add_dialog.msg_err_title"), tr("versement.add_dialog.msg_no_mgr"))
            return
        order_id = int(self.bon_data.get("Order_ID") or 0)
        amount = Decimal(str(self.txt_amount.value())).quantize(Decimal("0.01"))
        method = self._selected_payment_method()
        pay_date = self.date_edit.date().toString("yyyy-MM-dd")
        notes = self.txt_notes.text().strip()
        if hasattr(self, "chk_expected_date") and self.chk_expected_date.isChecked():
            exp_d = self.expected_date_edit.date().toString("yyyy-MM-dd")
            tag = f"[تاريخ متوقّع: {exp_d}]" if is_rtl() else f"[Date prévue: {exp_d}]"
            notes = f"{notes}  {tag}".strip() if notes else tag
        user_id = int(self.current_user.get("User_ID") or 1) if isinstance(self.current_user, dict) else 1

        try:
            self.result_data = self._bonds_mgr.add_payment_to_bon(
                order_id=order_id,
                amount=amount,
                payment_method=method,
                payment_date=pay_date,
                notes=notes,
                user_id=user_id,
            )
            self.accept()
        except Exception as err:
            QMessageBox.warning(self, tr("versement.add_dialog.msg_val_title"), str(err))
