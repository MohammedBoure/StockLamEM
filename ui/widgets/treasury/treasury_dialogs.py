# -*- coding: utf-8 -*-
"""
Modal dialogs for Treasury operations:
- TreasuryOperationDialog: Record Entrée (IN) or Sortie (OUT) by payment method
- TreasuryTransferDialog: Internal transfer between payment methods (e.g. Cash -> CCP)
- TreasuryMovementDetailsDialog: Read-only audit details for any movement row
"""

from typing import Any, Dict, Optional

from PySide6.QtCore import QDate, QSize, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from database.treasury_manager import ENTRY_CATEGORIES, EXIT_CATEGORIES, normalize_treasury_method
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money, format_money_ltr
from ui.icons import apply_button_icon, get_duotone_icon
from ui.widgets.payment_account_selector import (
    SubAccountPickerRow,
    fetch_treasury_accounts,
    format_account_label,
)

PAYMENT_METHOD_TILES = [
    ("Cash", "Caisse / Cash", "pay_cash"),
    ("BaridiMob", "BaridiMob", "pay_baridimob"),
    ("TPE", "TPE", "pay_tpe"),
    ("CCP", "CCP", "pay_ccp"),
]


def _resolve_treasury_manager(data_manager: Any):
    if data_manager is None:
        return None
    mgr = getattr(data_manager, "treasury", None)
    if mgr is not None:
        return mgr
    db = getattr(data_manager, "db", None)
    if db is not None:
        try:
            from database.treasury_manager import TreasuryManager

            return TreasuryManager(db)
        except Exception:
            return None
    return None


def _build_payment_strip(
    parent: QWidget,
    default_method: str = "Cash",
    on_changed=None,
) -> tuple[QFrame, QButtonGroup, Dict[str, QPushButton]]:
    strip = QFrame(parent)
    strip.setObjectName("TreasuryMethodStrip")
    lay = QHBoxLayout(strip)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)

    group = QButtonGroup(parent)
    group.setExclusive(True)
    buttons: Dict[str, QPushButton] = {}

    for code, _label, icon_name in PAYMENT_METHOD_TILES:
        btn = QPushButton(tr(f"treasury.methods.{code}"))
        btn.setObjectName("TreasuryMethodTile")
        btn.setCheckable(True)
        btn.setFixedHeight(38)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setIcon(get_duotone_icon(icon_name, 18))
        btn.setIconSize(QSize(18, 18))
        btn.setProperty("payment_code", code)
        btn.setStyleSheet(
            """
            QPushButton#TreasuryMethodTile {
                background-color: #FFFFFF;
                border: 1.5px solid #CBD5E1;
                border-radius: 7px;
                color: #334155;
                font-size: 12px;
                font-weight: 700;
                padding: 0 10px;
            }
            QPushButton#TreasuryMethodTile:checked {
                background-color: #E6F4F1;
                border: 2px solid #0E7471;
                color: #0E7471;
            }
            QPushButton#TreasuryMethodTile:hover:!checked {
                background-color: #F8FAFC;
                border-color: #94A3B8;
            }
            """
        )
        group.addButton(btn)
        buttons[code] = btn
        lay.addWidget(btn, 1)

    target = default_method if default_method in buttons else "Cash"
    buttons[target].setChecked(True)
    if on_changed is not None:
        group.buttonClicked.connect(lambda _b: on_changed())
    return strip, group, buttons


def _dialog_base_qss() -> str:
    rtl = is_rtl()
    pad_arrow = "5px 10px 5px 28px" if rtl else "5px 28px 5px 10px"
    arrow_pos = "center left" if rtl else "center right"
    return f"""
QDialog#TreasuryModalDialog {{
    background-color: #F8FAFC;
    color: #0F172A;
}}
QDialog#TreasuryModalDialog QLabel {{
    border: none;
    background: transparent;
}}
QFrame#DialogCard {{
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}}
QDialog#TreasuryModalDialog QLineEdit {{
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 24px;
    font-size: 13px;
    color: #0F172A;
}}
QDialog#TreasuryModalDialog QDoubleSpinBox {{
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 13px;
    color: #0F172A;
}}
QDialog#TreasuryModalDialog QComboBox {{
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: {pad_arrow};
    min-height: 24px;
    font-size: 13px;
    color: #0F172A;
}}
QDialog#TreasuryModalDialog QDateEdit {{
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: {pad_arrow};
    min-height: 20px;
    font-size: 13px;
    color: #0F172A;
}}
QDialog#TreasuryModalDialog QComboBox::drop-down,
QDialog#TreasuryModalDialog QDateEdit::drop-down {{
    subcontrol-origin: border;
    subcontrol-position: {arrow_pos};
    width: 26px;
    border: none;
    background: transparent;
}}
QDialog#TreasuryModalDialog QLineEdit:focus,
QDialog#TreasuryModalDialog QComboBox:focus,
QDialog#TreasuryModalDialog QDoubleSpinBox:focus,
QDialog#TreasuryModalDialog QDateEdit:focus {{
    border: 1.5px solid #0E7471;
}}
"""


_DIALOG_BASE_QSS = _dialog_base_qss()


class TreasuryOperationDialog(QDialog):
    """Focused modal dialog to record an Entrée (IN) or Sortie (OUT) operation."""

    def __init__(
        self,
        data_manager: Any,
        direction: str = "IN",
        balances_by_method: Optional[Dict[str, float]] = None,
        current_user: Optional[Dict[str, Any]] = None,
        default_method: str = "Cash",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._treasury_mgr = _resolve_treasury_manager(data_manager)
        self.direction = "OUT" if str(direction).upper() == "OUT" else "IN"
        self.balances_by_method = dict(balances_by_method or {})
        self.current_user = current_user or {}
        raw_def = str(default_method or "Cash").strip() or "Cash"
        self._default_account = raw_def
        self._default_method = normalize_treasury_method(raw_def)
        self.result_data: Optional[Dict[str, Any]] = None

        self.setModal(True)
        self.resize(540, 580)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._center_on_parent()

    def _center_on_parent(self) -> None:
        p = self.parentWidget()
        if p is not None and p.isVisible():
            geo = p.frameGeometry()
            self.move(geo.center().x() - self.width() // 2, geo.center().y() - self.height() // 2)

    def _selected_method(self) -> str:
        btn = self.method_group.checkedButton()
        base = str(btn.property("payment_code") or "Cash") if btn else "Cash"
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            return self.sub_account_picker.selected_code(base)
        return base

    def _on_method_tile_changed(self) -> None:
        btn = self.method_group.checkedButton()
        base = str(btn.property("payment_code") or "Cash") if btn else "Cash"
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            pref = self._default_account if normalize_treasury_method(self._default_account) == base else None
            self.sub_account_picker.sync_for_type(base, preferred_code=pref)
        self._update_balance_preview()

    def _init_ui(self) -> None:
        self.setObjectName("TreasuryModalDialog")
        self.setStyleSheet(_dialog_base_qss())
        is_in = self.direction == "IN"
        accent = "#0E7471" if is_in else "#DC2626"

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # Header banner
        hdr_card = QFrame()
        hdr_card.setObjectName("DialogCard")
        hdr_lay = QHBoxLayout(hdr_card)
        hdr_lay.setContentsMargins(14, 10, 14, 10)
        hdr_lay.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_duotone_icon("treasury", 26).pixmap(26, 26))
        hdr_lay.addWidget(icon_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        self.lbl_hdr_title = QLabel()
        self.lbl_hdr_title.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {accent};")
        self.lbl_hdr_sub = QLabel()
        self.lbl_hdr_sub.setStyleSheet("font-size: 12px; color: #64748B;")
        title_box.addWidget(self.lbl_hdr_title)
        title_box.addWidget(self.lbl_hdr_sub)
        hdr_lay.addLayout(title_box, 1)
        root.addWidget(hdr_card)

        # Main Form Card
        form_card = QFrame()
        form_card.setObjectName("DialogCard")
        f_lay = QVBoxLayout(form_card)
        f_lay.setContentsMargins(14, 14, 14, 14)
        f_lay.setSpacing(10)

        self.lbl_method_title = QLabel()
        self.lbl_method_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        f_lay.addWidget(self.lbl_method_title)

        strip, self.method_group, self.method_buttons = _build_payment_strip(
            self, default_method=self._default_method, on_changed=self._on_method_tile_changed
        )
        f_lay.addWidget(strip)

        self.sub_account_picker = SubAccountPickerRow(
            data_manager=self.data_manager,
            on_changed=self._update_balance_preview,
            balances_by_account=self.balances_by_method,
            parent=self,
        )
        self.sub_account_picker.sync_for_type(self._default_method, preferred_code=self._default_account)
        f_lay.addWidget(self.sub_account_picker)

        # Live balance preview strip
        self.balance_preview = QFrame()
        self.balance_preview.setStyleSheet(
            "QFrame { background-color: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 7px; }"
        )
        bp_lay = QHBoxLayout(self.balance_preview)
        bp_lay.setContentsMargins(12, 8, 12, 8)
        self.lbl_cur_bal = QLabel()
        self.lbl_cur_bal.setStyleSheet("font-size: 12px; font-weight: 700; color: #475569;")
        self.lbl_new_bal = QLabel()
        self.lbl_new_bal.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {accent};")
        bp_lay.addWidget(self.lbl_cur_bal)
        bp_lay.addStretch(1)
        bp_lay.addWidget(self.lbl_new_bal)
        f_lay.addWidget(self.balance_preview)

        # Amount (clean direct numeric entry — no quick-add chips)
        self.lbl_amt_title = QLabel()
        self.lbl_amt_title.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        f_lay.addWidget(self.lbl_amt_title)

        self.spin_amount = QDoubleSpinBox()
        self.spin_amount.setRange(0.0, 999_999_999.99)
        self.spin_amount.setDecimals(2)
        self.spin_amount.setSingleStep(500.0)
        self.spin_amount.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.spin_amount.setSuffix(" DA")
        self.spin_amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spin_amount.setMinimumHeight(46)
        self.spin_amount.setStyleSheet(
            "QDoubleSpinBox { font-size: 17px; font-weight: 800; color: #0F172A; padding: 6px 12px; }"
        )
        self.spin_amount.valueChanged.connect(self._update_balance_preview)
        f_lay.addWidget(self.spin_amount)

        # Fields
        form = QFormLayout()
        form.setSpacing(8)

        self._form_label_bindings = []

        self.cbo_category = QComboBox()
        self.cbo_category.setEditable(True)
        self.cbo_category.addItems(list(ENTRY_CATEGORIES if is_in else EXIT_CATEGORIES))
        self.cbo_category.currentTextChanged.connect(self._validate_inline)
        lbl_cat = QLabel()
        form.addRow(lbl_cat, self.cbo_category)
        self._form_label_bindings.append((lbl_cat, "treasury.op_dialog.lbl_category"))

        self.txt_reason = QLineEdit()
        self.txt_reason.textChanged.connect(self._validate_inline)
        lbl_reason = QLabel()
        form.addRow(lbl_reason, self.txt_reason)
        self._form_label_bindings.append((lbl_reason, "treasury.op_dialog.lbl_reason"))

        row_extra = QHBoxLayout()
        row_extra.setSpacing(8)
        self.txt_counterparty = QLineEdit()
        self.txt_reference = QLineEdit()
        row_extra.addWidget(self.txt_counterparty, 1)
        row_extra.addWidget(self.txt_reference, 1)
        lbl_cp_ref = QLabel()
        form.addRow(lbl_cp_ref, row_extra)
        self._form_label_bindings.append((lbl_cp_ref, "treasury.op_dialog.lbl_counterparty_ref"))

        row_dt = QHBoxLayout()
        row_dt.setSpacing(8)
        self.dt_movement = QDateEdit(QDate.currentDate())
        self.dt_movement.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.dt_movement.setMinimumWidth(148)
        self.dt_movement.setCalendarPopup(True)
        self.dt_movement.setDisplayFormat("yyyy-MM-dd")
        self.txt_notes = QLineEdit()
        row_dt.addWidget(self.dt_movement)
        row_dt.addWidget(self.txt_notes, 1)
        lbl_dt_notes = QLabel()
        form.addRow(lbl_dt_notes, row_dt)
        self._form_label_bindings.append((lbl_dt_notes, "treasury.op_dialog.lbl_date_notes"))

        f_lay.addLayout(form)

        self.lbl_warning = QLabel("")
        self.lbl_warning.setWordWrap(True)
        self.lbl_warning.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #B45309;")
        self.lbl_warning.setVisible(False)
        f_lay.addWidget(self.lbl_warning)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.setWidget(form_card)
        root.addWidget(scroll, 1)

        # Footer buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_cancel = QPushButton()
        apply_button_icon(self.btn_cancel, "close_slate", 15)
        self.btn_cancel.setFixedHeight(38)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            """
            QPushButton {
                background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px;
                color: #334155; font-size: 13px; font-weight: 600; padding: 0 18px;
            }
            QPushButton:hover { background-color: #F1F5F9; }
            """
        )
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_submit = QPushButton()
        apply_button_icon(self.btn_submit, "check_white", 15)
        self.btn_submit.setObjectName("BtnTreasurySubmit")
        self.btn_submit.setFixedHeight(38)
        self.btn_submit.setCursor(Qt.PointingHandCursor)
        btn_bg = "#0E7471" if is_in else "#DC2626"
        btn_hover = "#0A5C59" if is_in else "#B91C1C"
        self.btn_submit.setStyleSheet(
            f"""
            QPushButton#BtnTreasurySubmit {{
                background-color: {btn_bg}; border: none; border-radius: 6px;
                color: #FFFFFF; font-size: 13px; font-weight: 700; padding: 0 22px;
            }}
            QPushButton#BtnTreasurySubmit:hover:enabled {{ background-color: {btn_hover}; }}
            QPushButton#BtnTreasurySubmit:disabled {{
                background-color: #F1F5F9; color: #475569; border: 1px solid #CBD5E1;
            }}
            """
        )
        self.btn_submit.clicked.connect(self._submit)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_submit)
        root.addLayout(btn_row)

        self._update_balance_preview()
        self.spin_amount.setFocus()
        self.spin_amount.selectAll()

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setStyleSheet(_dialog_base_qss())
        is_in = self.direction == "IN"
        self.setWindowTitle(tr("treasury.op_dialog.title_in" if is_in else "treasury.op_dialog.title_out"))
        self.lbl_hdr_title.setText(tr("treasury.op_dialog.hdr_in" if is_in else "treasury.op_dialog.hdr_out"))
        self.lbl_hdr_sub.setText(tr("treasury.op_dialog.sub_in" if is_in else "treasury.op_dialog.sub_out"))
        self.lbl_method_title.setText(tr("treasury.op_dialog.lbl_method"))
        for code, btn in self.method_buttons.items():
            btn.setText(tr(f"treasury.methods.{code}"))
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.retranslate_ui()
        self.lbl_amt_title.setText(tr("treasury.op_dialog.lbl_amount"))
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))
        self.txt_reason.setPlaceholderText(
            tr("treasury.op_dialog.reason_ph_in" if is_in else "treasury.op_dialog.reason_ph_out")
        )
        self.txt_counterparty.setPlaceholderText(tr("treasury.op_dialog.counterparty_ph"))
        self.txt_reference.setPlaceholderText(tr("treasury.op_dialog.ref_ph"))
        self.txt_notes.setPlaceholderText(tr("treasury.op_dialog.notes_ph"))
        self.btn_cancel.setText(tr("treasury.op_dialog.btn_cancel"))
        self.btn_submit.setText(tr("treasury.op_dialog.btn_submit_in" if is_in else "treasury.op_dialog.btn_submit_out"))
        self._update_balance_preview()

    def _update_balance_preview(self) -> None:
        method = self._selected_method()
        method_label = method
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None and not self.sub_account_picker.isHidden():
            idx = self.sub_account_picker.combo.findData(method)
            if idx >= 0:
                method_label = self.sub_account_picker.combo.itemText(idx).split(" (", 1)[0]
        cur = float(self.balances_by_method.get(method, 0.0) or 0.0)
        cur = 0.0 if abs(cur) < 0.005 else cur
        amt = float(self.spin_amount.value() or 0.0)
        projected = cur + amt if self.direction == "IN" else cur - amt
        projected = 0.0 if abs(projected) < 0.005 else projected

        self.lbl_cur_bal.setText(tr("treasury.op_dialog.cur_bal_fmt", method=method_label, amount=format_money_ltr(cur)))
        self.lbl_new_bal.setText(tr("treasury.op_dialog.new_bal_fmt", amount=format_money_ltr(projected)))
        if self.direction == "OUT" and amt > cur + 0.01:
            self.lbl_warning.setText(
                tr("treasury.op_dialog.warn_exceeds", amount=format_money(amt), method=method, cur=format_money(cur))
            )
            self.lbl_warning.setVisible(True)
        else:
            self.lbl_warning.setVisible(False)
        self._validate_inline()

    def _effective_reason(self) -> str:
        raw = (self.txt_reason.text() or "").strip()
        if raw:
            return raw
        cat = (self.cbo_category.currentText() or "").strip()
        return cat or tr("treasury.op_dialog.default_reason_in" if self.direction == "IN" else "treasury.op_dialog.default_reason_out")

    def _validate_inline(self) -> None:
        amt = float(self.spin_amount.value() or 0.0)
        ok = amt > 0.0 and bool(self._effective_reason())
        self.btn_submit.setEnabled(ok)
        if amt <= 0.0:
            self.btn_submit.setToolTip(tr("treasury.op_dialog.tip_amount_zero"))
        else:
            self.btn_submit.setToolTip(tr("treasury.op_dialog.tip_submit"))

    def _submit(self) -> None:
        if self._treasury_mgr is None:
            QMessageBox.critical(self, tr("treasury.op_dialog.msg_err_title"), tr("treasury.op_dialog.msg_no_mgr"))
            return
        amt = float(self.spin_amount.value() or 0.0)
        reason = self._effective_reason()
        if amt <= 0:
            self._validate_inline()
            return

        method = self._selected_method()
        cur = float(self.balances_by_method.get(method, 0.0) or 0.0)
        if self.direction == "OUT" and amt > cur + 0.01:
            reply = QMessageBox.question(
                self,
                tr("treasury.op_dialog.msg_insufficient_title"),
                tr(
                    "treasury.op_dialog.msg_insufficient_body",
                    amount=format_money(amt),
                    method=method,
                    cur=format_money(cur),
                ),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        self.btn_submit.setEnabled(False)
        self.btn_submit.setToolTip(tr("treasury.op_dialog.tip_saving"))
        try:
            uid = int(self.current_user.get("User_ID") or 1) if isinstance(self.current_user, dict) else 1
            dt_val = self.dt_movement.date().toString("yyyy-MM-dd")
            today_str = QDate.currentDate().toString("yyyy-MM-dd")
            movement_dt = None if dt_val == today_str else f"{dt_val} 12:00:00"
            self.result_data = self._treasury_mgr.record_movement(
                direction=self.direction,
                payment_method=method,
                amount=amt,
                reason=reason,
                category=self.cbo_category.currentText().strip(),
                reference=self.txt_reference.text().strip(),
                counterparty=self.txt_counterparty.text().strip(),
                notes=self.txt_notes.text().strip(),
                movement_date=movement_dt,
                user_id=uid,
            )
            self.accept()
        except Exception as exc:
            self.btn_submit.setEnabled(True)
            QMessageBox.critical(self, tr("treasury.op_dialog.msg_treasury_err_title"), str(exc))


class TreasuryTransferDialog(QDialog):
    """Modal dialog for internal transfer between payment methods (e.g. Cash -> CCP)."""

    def __init__(
        self,
        data_manager: Any,
        balances_by_method: Optional[Dict[str, float]] = None,
        current_user: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._treasury_mgr = _resolve_treasury_manager(data_manager)
        self.balances_by_method = dict(balances_by_method or {})
        self.current_user = current_user or {}
        self.result_data: Optional[Dict[str, Any]] = None

        self.setModal(True)
        self.resize(500, 420)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        self.setObjectName("TreasuryModalDialog")
        self.setStyleSheet(_dialog_base_qss())
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        hdr = QFrame()
        hdr.setObjectName("DialogCard")
        hl = QVBoxLayout(hdr)
        hl.setContentsMargins(14, 10, 14, 10)
        hl.setSpacing(2)
        self.lbl_hdr_title = QLabel()
        self.lbl_hdr_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #0E7471;")
        self.lbl_hdr_sub = QLabel()
        self.lbl_hdr_sub.setStyleSheet("font-size: 12px; color: #64748B;")
        hl.addWidget(self.lbl_hdr_title)
        hl.addWidget(self.lbl_hdr_sub)
        root.addWidget(hdr)

        card = QFrame()
        card.setObjectName("DialogCard")
        form = QFormLayout(card)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self._form_label_bindings = []

        self.cbo_from = QComboBox()
        self.cbo_to = QComboBox()
        icon_by_type = {code: ic for code, _lbl, ic in PAYMENT_METHOD_TILES}
        accounts = fetch_treasury_accounts(self.data_manager, active_only=True)
        for acc in accounts:
            code = str(acc.get("Account_Code") or "Cash")
            atype = str(acc.get("Account_Type") or "Cash")
            bal = float(self.balances_by_method.get(code, 0.0) or 0.0)
            lbl = format_account_label(acc, show_number=True, balance=bal)
            ic_name = icon_by_type.get(atype, "pay_cash")
            self.cbo_from.addItem(get_duotone_icon(ic_name, 16), lbl, code)
            self.cbo_to.addItem(get_duotone_icon(ic_name, 16), lbl, code)
        self.cbo_from.setCurrentIndex(0)  # Cash
        ccp_idx = self.cbo_to.findData("CCP")
        self.cbo_to.setCurrentIndex(ccp_idx if ccp_idx >= 0 else min(3, max(0, self.cbo_to.count() - 1)))
        self.cbo_from.currentIndexChanged.connect(self._validate_inline)
        self.cbo_to.currentIndexChanged.connect(self._validate_inline)

        lbl_from = QLabel()
        form.addRow(lbl_from, self.cbo_from)
        self._form_label_bindings.append((lbl_from, "treasury.transfer_dialog.lbl_from"))

        lbl_to = QLabel()
        form.addRow(lbl_to, self.cbo_to)
        self._form_label_bindings.append((lbl_to, "treasury.transfer_dialog.lbl_to"))

        self.spin_amount = QDoubleSpinBox()
        self.spin_amount.setRange(0.0, 999_999_999.99)
        self.spin_amount.setDecimals(2)
        self.spin_amount.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.spin_amount.setSuffix(" DA")
        self.spin_amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spin_amount.setMinimumHeight(46)
        self.spin_amount.setStyleSheet("QDoubleSpinBox { font-size: 16px; font-weight: 800; padding: 6px 12px; }")
        self.spin_amount.valueChanged.connect(self._validate_inline)
        lbl_amt = QLabel()
        form.addRow(lbl_amt, self.spin_amount)
        self._form_label_bindings.append((lbl_amt, "treasury.transfer_dialog.lbl_amount"))

        self.txt_reason = QLineEdit(tr("treasury.transfer_dialog.default_reason"))
        self.txt_reason.textChanged.connect(self._validate_inline)
        lbl_reason = QLabel()
        form.addRow(lbl_reason, self.txt_reason)
        self._form_label_bindings.append((lbl_reason, "treasury.transfer_dialog.lbl_reason"))

        self.txt_ref = QLineEdit()
        lbl_ref = QLabel()
        form.addRow(lbl_ref, self.txt_ref)
        self._form_label_bindings.append((lbl_ref, "treasury.transfer_dialog.lbl_ref"))

        self.lbl_error = QLabel("")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #B45309;")
        self.lbl_error.setVisible(False)
        form.addRow(QLabel(""), self.lbl_error)

        root.addWidget(card)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(38)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px; padding: 0 18px; font-weight: 600; }"
        )
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_submit = QPushButton()
        self.btn_submit.setObjectName("BtnTransferSubmit")
        self.btn_submit.setFixedHeight(38)
        self.btn_submit.setCursor(Qt.PointingHandCursor)
        self.btn_submit.setStyleSheet(
            """
            QPushButton#BtnTransferSubmit {
                background-color: #0E7471; border: none; border-radius: 6px;
                color: #FFFFFF; font-size: 13px; font-weight: 700; padding: 0 20px;
            }
            QPushButton#BtnTransferSubmit:hover:enabled { background-color: #0A5C59; }
            QPushButton#BtnTransferSubmit:disabled {
                background-color: #F1F5F9; color: #475569; border: 1px solid #CBD5E1;
            }
            """
        )
        self.btn_submit.clicked.connect(self._submit)
        btns.addStretch(1)
        btns.addWidget(self.btn_cancel)
        btns.addWidget(self.btn_submit)
        root.addLayout(btns)

        self._validate_inline()
        self.spin_amount.setFocus()

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setStyleSheet(_dialog_base_qss())
        self.setWindowTitle(tr("treasury.transfer_dialog.window_title"))
        self.lbl_hdr_title.setText(tr("treasury.transfer_dialog.hdr_title"))
        self.lbl_hdr_sub.setText(tr("treasury.transfer_dialog.hdr_sub"))
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))
        self.txt_ref.setPlaceholderText(tr("treasury.transfer_dialog.ref_ph"))
        self.btn_cancel.setText(tr("treasury.transfer_dialog.btn_cancel"))
        self.btn_submit.setText(tr("treasury.transfer_dialog.btn_submit"))
        self._validate_inline()

    def _validate_inline(self) -> None:
        src = str(self.cbo_from.currentData() or "Cash")
        dst = str(self.cbo_to.currentData() or "CCP")
        amt = float(self.spin_amount.value() or 0.0)
        reason = (self.txt_reason.text() or "").strip()
        src_bal = float(self.balances_by_method.get(src, 0.0) or 0.0)

        if src == dst:
            self.lbl_error.setText(tr("treasury.transfer_dialog.err_same_account"))
            self.lbl_error.setVisible(True)
            self.btn_submit.setEnabled(False)
            self.btn_submit.setToolTip(tr("treasury.transfer_dialog.tip_same_account"))
            return

        if amt > src_bal + 0.01:
            self.lbl_error.setText(
                tr("treasury.transfer_dialog.warn_exceeds", src=src, bal=format_money(src_bal))
            )
            self.lbl_error.setVisible(True)
        else:
            self.lbl_error.setVisible(False)

        ok = amt > 0.0 and bool(reason)
        self.btn_submit.setEnabled(ok)
        if amt <= 0.0:
            self.btn_submit.setToolTip(tr("treasury.transfer_dialog.tip_amount_zero"))
        elif not reason:
            self.btn_submit.setToolTip(tr("treasury.transfer_dialog.tip_reason_req"))
        else:
            self.btn_submit.setToolTip(
                tr("treasury.transfer_dialog.tip_transfer", amount=format_money(amt), src=src, dst=dst)
            )

    def _submit(self) -> None:
        if self._treasury_mgr is None:
            return
        src = str(self.cbo_from.currentData() or "Cash")
        dst = str(self.cbo_to.currentData() or "CCP")
        amt = float(self.spin_amount.value() or 0.0)
        reason = (self.txt_reason.text() or "").strip()
        if src == dst or amt <= 0 or not reason:
            return
        self.btn_submit.setEnabled(False)
        self.btn_submit.setToolTip(tr("treasury.transfer_dialog.tip_saving"))
        try:
            uid = int(self.current_user.get("User_ID") or 1) if isinstance(self.current_user, dict) else 1
            self.result_data = self._treasury_mgr.record_transfer(
                from_method=src,
                to_method=dst,
                amount=amt,
                reason=reason,
                reference=self.txt_ref.text().strip(),
                user_id=uid,
            )
            self.accept()
        except Exception as exc:
            self.btn_submit.setEnabled(True)
            QMessageBox.critical(self, tr("treasury.transfer_dialog.msg_err_title"), str(exc))


class TreasuryMovementDetailsDialog(QDialog):
    """Read-only modal displaying full audit metadata for a financial movement."""

    def __init__(self, movement: Dict[str, Any], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.movement = dict(movement or {})
        self.setModal(True)
        self.resize(460, 380)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        self.setObjectName("TreasuryModalDialog")
        self.setStyleSheet(_dialog_base_qss())
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        card = QFrame()
        card.setObjectName("DialogCard")
        form = QFormLayout(card)
        form.setContentsMargins(16, 14, 16, 14)
        form.setSpacing(8)

        direction = str(self.movement.get("direction") or "IN").upper()
        amt = float(self.movement.get("amount") or 0.0)
        sign = "+" if direction == "IN" else "-"
        color = "#16A34A" if direction == "IN" else "#DC2626"

        self._form_label_bindings = []

        lbl_amt = QLabel(f"{sign}{format_money(amt)} DA")
        lbl_amt.setStyleSheet(f"font-size: 20px; font-weight: 800; color: {color};")
        lbl_amt_title = QLabel()
        form.addRow(lbl_amt_title, lbl_amt)
        self._form_label_bindings.append((lbl_amt_title, "treasury.details_dialog.lbl_amount"))

        self.lbl_dir_val = QLabel()
        self.lbl_dir_val.setWordWrap(True)
        self.lbl_dir_val.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #0F172A;")

        self.lbl_op_val = QLabel()
        self.lbl_op_val.setWordWrap(True)
        self.lbl_op_val.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #0F172A;")

        fields = [
            ("treasury.details_dialog.lbl_ref", self.movement.get("reference") or self.movement.get("movement_code") or "—", None),
            ("treasury.details_dialog.lbl_dt", self.movement.get("timestamp") or "—", None),
            ("treasury.details_dialog.lbl_dir", "", self.lbl_dir_val),
            ("treasury.details_dialog.lbl_mode", self.movement.get("payment_account_name") or self.movement.get("payment_method") or "Cash", None),
            ("treasury.details_dialog.lbl_cat", self.movement.get("category") or "—", None),
            ("treasury.details_dialog.lbl_reason", self.movement.get("reason") or "—", None),
            ("treasury.details_dialog.lbl_counterparty", self.movement.get("counterparty") or "—", None),
            ("treasury.details_dialog.lbl_balance_after", f"{format_money(float(self.movement.get('display_balance_after') or 0.0))} DA", None),
            ("treasury.details_dialog.lbl_operator", "", self.lbl_op_val),
            ("treasury.details_dialog.lbl_notes", self.movement.get("notes") or "—", None),
        ]
        for key, val, existing_lbl in fields:
            lbl_key = QLabel()
            if existing_lbl is not None:
                lbl_val = existing_lbl
            else:
                lbl_val = QLabel(str(val))
                lbl_val.setWordWrap(True)
                lbl_val.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #0F172A;")
            form.addRow(lbl_key, lbl_val)
            self._form_label_bindings.append((lbl_key, key))

        root.addWidget(card)

        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(36)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet(
            "QPushButton { background: #0E7471; color: #FFFFFF; border: none; border-radius: 6px; padding: 0 20px; font-weight: 700; }"
        )
        self.btn_close.clicked.connect(self.accept)
        root.addWidget(self.btn_close, alignment=Qt.AlignRight)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setStyleSheet(_dialog_base_qss())
        self.setWindowTitle(
            tr("treasury.details_dialog.window_title", code=self.movement.get("movement_code", ""))
        )
        direction = str(self.movement.get("direction") or "IN").upper()
        self.lbl_dir_val.setText(tr("treasury.details_dialog.dir_in" if direction == "IN" else "treasury.details_dialog.dir_out"))
        self.lbl_op_val.setText(str(self.movement.get("operator") or tr("treasury.details_dialog.default_operator")))
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))
        self.btn_close.setText(tr("treasury.details_dialog.btn_close"))
