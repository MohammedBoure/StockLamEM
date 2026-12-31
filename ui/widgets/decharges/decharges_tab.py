# -*- coding: utf-8 -*-
"""
ui/widgets/decharges/decharges_tab.py
=====================================
Dedicated Décharges navbar workspace allowing users to record financial outflows
from any available source (Cash, BaridiMob, TPE, CCP) categorized by Types de Décharges
(managed in Données de Base) and automatically synchronized to Treasury_Movements.
"""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.decharge_manager import DechargeManager
from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from ui.formatting import format_money, format_money_ltr
from ui.icons import apply_button_icon, get_duotone_icon
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.payment_account_selector import (
    SubAccountPickerRow,
    fetch_treasury_accounts,
    format_account_label,
    resolve_account_display_name,
)

SOURCE_TILES = [
    ("Cash", "Caisse / Cash", "pay_cash"),
    ("BaridiMob", "BaridiMob", "pay_baridimob"),
    ("TPE", "TPE", "pay_tpe"),
    ("CCP", "CCP", "pay_ccp"),
]


class DechargeCreateDialog(QDialog):
    """Clean, simple dialog to record a new Décharge (no quick-add chips)."""

    def __init__(
        self,
        decharge_mgr: DechargeManager,
        current_user: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._mgr = decharge_mgr
        self.current_user = current_user or {}
        self.result_data: Optional[Dict[str, Any]] = None

        self.setModal(True)
        self.setMinimumSize(520, 560)
        self.resize(560, 580)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _apply_dialog_style(self) -> None:
        rtl = is_rtl()
        pad_arrow = "5px 10px 5px 28px" if rtl else "5px 28px 5px 10px"
        arrow_pos = "center left" if rtl else "center right"
        self.setStyleSheet(
            f"""
            QDialog#DechargeModalDialog {{ background-color: #F8FAFC; color: #0F172A; }}
            QDialog#DechargeModalDialog QLabel {{ border: none; background: transparent; }}
            QFrame#DchCard {{
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }}
            QDialog#DechargeModalDialog QLineEdit,
            QDialog#DechargeModalDialog QDoubleSpinBox {{
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 5px 10px;
                min-height: 24px;
                font-size: 13px;
                color: #0F172A;
            }}
            QDialog#DechargeModalDialog QComboBox {{
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: {pad_arrow};
                min-height: 24px;
                font-size: 13px;
                color: #0F172A;
            }}
            QDialog#DechargeModalDialog QDateEdit {{
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: {pad_arrow};
                min-height: 20px;
                font-size: 13px;
                color: #0F172A;
            }}
            QDialog#DechargeModalDialog QComboBox::drop-down,
            QDialog#DechargeModalDialog QDateEdit::drop-down {{
                subcontrol-origin: border;
                subcontrol-position: {arrow_pos};
                width: 26px;
                border: none;
                background: transparent;
            }}
            QDialog#DechargeModalDialog QLineEdit:focus,
            QDialog#DechargeModalDialog QComboBox:focus,
            QDialog#DechargeModalDialog QDoubleSpinBox:focus,
            QDialog#DechargeModalDialog QDateEdit:focus {{
                border: 1.5px solid #0E7471;
            }}
            """
        )

    def _init_ui(self) -> None:
        self.setObjectName("DechargeModalDialog")
        self._apply_dialog_style()

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Header
        hdr = QFrame()
        hdr.setObjectName("DchCard")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(14, 10, 14, 10)
        hl.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(get_duotone_icon("return_arrow", 24).pixmap(24, 24))
        hl.addWidget(ic)
        tc = QVBoxLayout()
        tc.setSpacing(2)
        self.lbl_hdr_title = QLabel()
        self.lbl_hdr_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #B91C1C;")
        self.lbl_hdr_sub = QLabel()
        self.lbl_hdr_sub.setStyleSheet("font-size: 12px; color: #64748B;")
        tc.addWidget(self.lbl_hdr_title)
        tc.addWidget(self.lbl_hdr_sub)
        hl.addLayout(tc, 1)
        root.addWidget(hdr)

        # Form Card
        card = QFrame()
        card.setObjectName("DchCard")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(12)

        self.lbl_src = QLabel()
        self.lbl_src.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        cl.addWidget(self.lbl_src)

        src_row = FlowLayout(margin=0, h_spacing=8, v_spacing=8)
        self.src_group = QButtonGroup(self)
        self.src_group.setExclusive(True)
        self.src_buttons: Dict[str, QPushButton] = {}
        for idx, (code, label, icon_name) in enumerate(SOURCE_TILES):
            btn = QPushButton(label)
            btn.setObjectName("DchSrcTile")
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.setFixedHeight(38)
            btn.setMinimumWidth(100)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(get_duotone_icon(icon_name, 18))
            btn.setIconSize(QSize(18, 18))
            btn.setProperty("source_code", code)
            btn.setStyleSheet(
                """
                QPushButton#DchSrcTile {
                    background-color: #FFFFFF; border: 1.5px solid #CBD5E1; border-radius: 7px;
                    color: #334155; font-size: 12px; font-weight: 700; padding: 0 8px;
                }
                QPushButton#DchSrcTile:checked {
                    background-color: #FEF2F2; border: 2px solid #DC2626; color: #B91C1C;
                }
                QPushButton#DchSrcTile:hover:!checked { background-color: #F8FAFC; }
                """
            )
            self.src_group.addButton(btn)
            self.src_buttons[code] = btn
            src_row.addWidget(btn)
        self.src_group.buttonClicked.connect(self._on_src_button_clicked)
        cl.addLayout(src_row)

        dm_proxy = type("_DMProxy", (), {"db": getattr(self._mgr, "db", None)})() if self._mgr is not None else None
        self.sub_account_picker = SubAccountPickerRow(data_manager=dm_proxy, parent=self)
        self.sub_account_picker.sync_for_type("Cash")
        cl.addWidget(self.sub_account_picker)

        form = QFormLayout()
        form.setSpacing(10)
        self._form_label_bindings = []

        self.cbo_type = QComboBox()
        types = self._mgr.get_all_types(only_active=True) if self._mgr else []
        for tp in types:
            self.cbo_type.addItem(get_duotone_icon("tag_family", 15), str(tp["Type_Name"]), int(tp["Type_ID"]))
        lbl_type = QLabel()
        form.addRow(lbl_type, self.cbo_type)
        self._form_label_bindings.append((lbl_type, "decharges.create_dialog.lbl_type"))

        self.spin_amount = QDoubleSpinBox()
        self.spin_amount.setRange(0.0, 999_999_999.99)
        self.spin_amount.setDecimals(2)
        self.spin_amount.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.spin_amount.setSuffix(" DA")
        self.spin_amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spin_amount.setStyleSheet("QDoubleSpinBox { font-size: 17px; font-weight: 800; color: #0F172A; min-height: 38px; }")
        self.spin_amount.valueChanged.connect(self._validate)
        lbl_amt = QLabel()
        form.addRow(lbl_amt, self.spin_amount)
        self._form_label_bindings.append((lbl_amt, "decharges.create_dialog.lbl_amount"))

        self.txt_beneficiary = QLineEdit()
        lbl_ben = QLabel()
        form.addRow(lbl_ben, self.txt_beneficiary)
        self._form_label_bindings.append((lbl_ben, "decharges.create_dialog.lbl_beneficiary"))

        self.txt_reason = QLineEdit()
        lbl_reason = QLabel()
        form.addRow(lbl_reason, self.txt_reason)
        self._form_label_bindings.append((lbl_reason, "decharges.create_dialog.lbl_reason"))

        row_meta = QHBoxLayout()
        row_meta.setSpacing(8)
        self.dt_date = QDateEdit(QDate.currentDate())
        self.dt_date.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.dt_date.setMinimumWidth(148)
        self.dt_date.setCalendarPopup(True)
        self.dt_date.setDisplayFormat("yyyy-MM-dd")
        self.txt_ref = QLineEdit()
        row_meta.addWidget(self.dt_date)
        row_meta.addWidget(self.txt_ref, 1)
        lbl_meta = QLabel()
        form.addRow(lbl_meta, row_meta)
        self._form_label_bindings.append((lbl_meta, "decharges.create_dialog.lbl_date_ref"))

        cl.addLayout(form)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll_body = QWidget()
        scroll_body.setStyleSheet("background: transparent;")
        sbl = QVBoxLayout(scroll_body)
        sbl.setContentsMargins(0, 0, 0, 0)
        sbl.setSpacing(8)
        sbl.addWidget(card)

        self.lbl_hint = QLabel("")
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setStyleSheet("font-size: 12px; font-weight: 600; color: #B45309;")
        sbl.addWidget(self.lbl_hint)
        sbl.addStretch(1)
        scroll.setWidget(scroll_body)
        root.addWidget(scroll, 1)

        # Footer
        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch(1)

        self.btn_cancel = QPushButton()
        apply_button_icon(self.btn_cancel, "close_slate", 15)
        self.btn_cancel.setFixedHeight(38)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:6px; "
            "color:#334155; font-size:13px; font-weight:600; padding:0 18px; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_submit = QPushButton()
        apply_button_icon(self.btn_submit, "check_white", 15)
        self.btn_submit.setFixedHeight(38)
        self.btn_submit.setCursor(Qt.PointingHandCursor)
        self.btn_submit.setStyleSheet(
            """
            QPushButton {
                background-color: #DC2626; border: none; border-radius: 6px;
                color: #FFFFFF; font-size: 13px; font-weight: 700; padding: 0 22px;
            }
            QPushButton:hover:enabled { background-color: #B91C1C; }
            QPushButton:disabled { background-color: #E2E8F0; color: #64748B; }
            """
        )
        self.btn_submit.clicked.connect(self._submit)

        btns.addWidget(self.btn_cancel)
        btns.addWidget(self.btn_submit)
        root.addLayout(btns)

        self._validate()
        self.spin_amount.setFocus()
        self.spin_amount.selectAll()

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        for d_edit in (self.dt_from, self.dt_to):
            d_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            d_edit.setDisplayFormat("yyyy-MM-dd")
            if d_edit.lineEdit() is not None:
                d_edit.lineEdit().setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._apply_dialog_style()
        self.setWindowTitle(tr("decharges.create_dialog.window_title"))
        self.lbl_hdr_title.setText(tr("decharges.create_dialog.hdr_title"))
        self.lbl_hdr_sub.setText(tr("decharges.create_dialog.hdr_sub"))
        self.lbl_src.setText(tr("decharges.create_dialog.lbl_source"))
        for code, btn in self.src_buttons.items():
            btn.setText(tr(f"decharges.sources.{code}"))
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.retranslate_ui()
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))
        self.txt_beneficiary.setPlaceholderText(tr("decharges.create_dialog.beneficiary_ph"))
        self.txt_reason.setPlaceholderText(tr("decharges.create_dialog.reason_ph"))
        self.txt_ref.setPlaceholderText(tr("decharges.create_dialog.ref_ph"))
        self.btn_cancel.setText(tr("decharges.create_dialog.btn_cancel"))
        self.btn_submit.setText(tr("decharges.create_dialog.btn_submit"))
        self._validate()

    def _on_src_button_clicked(self, btn: QPushButton) -> None:
        base = str(btn.property("source_code") or "Cash")
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            self.sub_account_picker.sync_for_type(base)

    def _selected_source(self) -> str:
        btn = self.src_group.checkedButton()
        base = str(btn.property("source_code") or "Cash") if btn else "Cash"
        if hasattr(self, "sub_account_picker") and self.sub_account_picker is not None:
            return self.sub_account_picker.selected_code(base)
        return base

    def _validate(self) -> None:
        amt = float(self.spin_amount.value() or 0.0)
        has_type = self.cbo_type.count() > 0
        ok = amt > 0.0 and has_type
        self.btn_submit.setEnabled(ok)
        if not has_type:
            self.lbl_hint.setText(tr("decharges.create_dialog.hint_no_type"))
            self.btn_submit.setToolTip(tr("decharges.create_dialog.tip_no_type"))
        elif amt <= 0.0:
            self.lbl_hint.setText(tr("decharges.create_dialog.hint_zero_amount"))
            self.btn_submit.setToolTip(tr("decharges.create_dialog.tip_zero_amount"))
        else:
            self.lbl_hint.setText("")
            self.btn_submit.setToolTip(tr("decharges.create_dialog.tip_submit"))

    def _submit(self) -> None:
        type_id = self.cbo_type.currentData()
        amt = float(self.spin_amount.value() or 0.0)
        if not type_id or amt <= 0.0:
            return
        try:
            uid = int(self.current_user.get("User_ID") or 1) if isinstance(self.current_user, dict) else 1
            dt_val = self.dt_date.date().toString("yyyy-MM-dd")
            today = QDate.currentDate().toString("yyyy-MM-dd")
            self.result_data = self._mgr.create_decharge(
                type_id=int(type_id),
                payment_method=self._selected_source(),
                amount=amt,
                reason=self.txt_reason.text().strip(),
                beneficiary=self.txt_beneficiary.text().strip(),
                reference=self.txt_ref.text().strip(),
                decharge_date=None if dt_val == today else dt_val,
                user_id=uid,
            )
            self.accept()
        except Exception as err:
            QMessageBox.critical(self, tr("decharges.create_dialog.msg_err_title"), str(err))


class DechargesTab(QWidget):
    """Main Décharges sidebar workspace synced with Treasury_Movements."""

    def __init__(self, data_manager: Any, current_user: Optional[Dict[str, Any]] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or {}
        self._mgr = getattr(data_manager, "decharges", None)
        if self._mgr is None and getattr(data_manager, "db", None) is not None:
            self._mgr = DechargeManager(data_manager.db)
        self._rows: List[Dict[str, Any]] = []
        self._accounts_cache: List[Dict[str, Any]] = []
        self._active_accounts_cache: List[Dict[str, Any]] = []
        self._loading_bar = None
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self.refresh_data)
        self._init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self.refresh_data()
        else:
            QTimer.singleShot(0, self.refresh_data)

    def _init_ui(self) -> None:
        self.setObjectName("DechargesWorkspace")
        self.setStyleSheet(
            """
            QWidget#DechargesWorkspace { background-color: #F8FAFC; }
            QFrame#DchPanel {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QFrame#DchPanel QLabel { border: none; background: transparent; }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Header
        hdr = QFrame()
        hdr.setObjectName("DchPanel")
        hdr.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(14, 10, 14, 10)
        hl.setSpacing(12)

        title_wrap = QWidget()
        title_wrap.setStyleSheet("background: transparent;")
        title_wrap.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tw_lay = QHBoxLayout(title_wrap)
        tw_lay.setContentsMargins(0, 0, 0, 0)
        tw_lay.setSpacing(10)

        ic = QLabel()
        ic.setFixedSize(36, 36)
        ic.setAlignment(Qt.AlignCenter)
        ic.setPixmap(get_duotone_icon("return_arrow", 22).pixmap(22, 22))
        ic.setStyleSheet("background-color: #FEF2F2; border-radius: 8px;")
        tw_lay.addWidget(ic)

        tc = QVBoxLayout()
        tc.setSpacing(2)
        self.lbl_title = QLabel()
        self.lbl_title.setMinimumWidth(0)
        self.lbl_title.setWordWrap(True)
        self.lbl_title.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.lbl_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #0F172A;")
        self.lbl_subtitle = QLabel()
        self.lbl_subtitle.setMinimumWidth(0)
        self.lbl_subtitle.setWordWrap(True)
        self.lbl_subtitle.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.lbl_subtitle.setStyleSheet("font-size: 12px; color: #64748B;")
        tc.addWidget(self.lbl_title)
        tc.addWidget(self.lbl_subtitle)
        tw_lay.addLayout(tc, 1)
        hl.addWidget(title_wrap, 1)

        btns_wrap = QWidget()
        btns_wrap.setStyleSheet("background: transparent;")
        bw_lay = QHBoxLayout(btns_wrap)
        bw_lay.setContentsMargins(0, 0, 0, 0)
        bw_lay.setSpacing(8)

        self.btn_new = QPushButton()
        apply_button_icon(self.btn_new, "plus_white", 16)
        self.btn_new.setFixedHeight(36)
        self.btn_new.setCursor(Qt.PointingHandCursor)
        self.btn_new.setStyleSheet(
            "QPushButton { background:#DC2626; color:#FFFFFF; border:none; border-radius:6px; "
            "font-size:12.5px; font-weight:700; padding:0 14px; }"
            "QPushButton:hover { background:#B91C1C; }"
        )
        self.btn_new.clicked.connect(self.open_create_dialog)
        bw_lay.addWidget(self.btn_new)

        self.btn_ref = QPushButton()
        apply_button_icon(self.btn_ref, "refresh", 15)
        self.btn_ref.setFixedHeight(36)
        self.btn_ref.setCursor(Qt.PointingHandCursor)
        self.btn_ref.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; border-radius:6px; "
            "font-size:12px; font-weight:600; padding:0 12px; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        self.btn_ref.clicked.connect(self.refresh_data)
        bw_lay.addWidget(self.btn_ref)
        hl.addWidget(btns_wrap)
        root.addWidget(hdr)

        # KPI Row (4x1 on wide screens, 2x2 on narrow screens)
        self.kpi_grid = QGridLayout()
        self.kpi_grid.setSpacing(10)
        self.lbl_kpi_total, c1, self.lbl_kpi_total_title = self._make_kpi("", "0,00 DA", "#DC2626", "waste_bin")
        self.lbl_kpi_count, c2, self.lbl_kpi_count_title = self._make_kpi("", "0", "#0F172A", "order_doc")
        self.lbl_kpi_cash, c3, self.lbl_kpi_cash_title = self._make_kpi("", "0,00 DA", "#0E7471", "pay_cash")
        self.lbl_kpi_bank, c4, self.lbl_kpi_bank_title = self._make_kpi("", "0,00 DA", "#2563EB", "pay_ccp")
        self._kpi_cards = [c1, c2, c3, c4]
        self._kpi_is_2x2: Optional[bool] = None
        self._apply_kpi_grid(two_by_two=True)
        root.addLayout(self.kpi_grid)

        # Filter Bar (single balanced row so txt_search expands cleanly without sitting as an orphaned stub)
        flt_card = QFrame()
        flt_card.setObjectName("DchPanel")
        flt_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        fl = QHBoxLayout(flt_card)
        fl.setContentsMargins(10, 8, 10, 8)
        fl.setSpacing(8)

        self.dt_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.dt_from.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.dt_from.setCalendarPopup(True)
        self.dt_from.setDisplayFormat("yyyy-MM-dd")
        self.dt_from.setFixedHeight(34)
        self.dt_from.setMinimumWidth(148)
        self.dt_from.dateChanged.connect(self.refresh_data)

        self.dt_to = QDateEdit(QDate.currentDate())
        self.dt_to.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.dt_to.setCalendarPopup(True)
        self.dt_to.setDisplayFormat("yyyy-MM-dd")
        self.dt_to.setFixedHeight(34)
        self.dt_to.setMinimumWidth(148)
        self.dt_to.dateChanged.connect(self.refresh_data)

        self.cbo_type_filter = QComboBox()
        self.cbo_type_filter.setFixedHeight(34)
        self.cbo_type_filter.setMinimumWidth(148)
        self.cbo_type_filter.setMaximumWidth(190)
        self.cbo_type_filter.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.cbo_type_filter.currentIndexChanged.connect(self.refresh_data)

        self.cbo_src_filter = QComboBox()
        self.cbo_src_filter.setFixedHeight(34)
        self.cbo_src_filter.setMinimumWidth(152)
        self.cbo_src_filter.setMaximumWidth(190)
        self.cbo_src_filter.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.cbo_src_filter.currentIndexChanged.connect(self.refresh_data)

        self.txt_search = QLineEdit()
        self.txt_search.setFixedHeight(34)
        self.txt_search.setMinimumWidth(180)
        self.txt_search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.textChanged.connect(self._on_search_changed)

        self.lbl_from = QLabel("Du:")
        from_wrap = QWidget()
        from_wrap.setStyleSheet("background: transparent;")
        from_lay = QHBoxLayout(from_wrap)
        from_lay.setContentsMargins(0, 0, 0, 0)
        from_lay.setSpacing(6)
        from_lay.addWidget(self.lbl_from)
        from_lay.addWidget(self.dt_from)

        self.lbl_to = QLabel("Au:")
        to_wrap = QWidget()
        to_wrap.setStyleSheet("background: transparent;")
        to_lay = QHBoxLayout(to_wrap)
        to_lay.setContentsMargins(0, 0, 0, 0)
        to_lay.setSpacing(6)
        to_lay.addWidget(self.lbl_to)
        to_lay.addWidget(self.dt_to)

        fl.addWidget(from_wrap)
        fl.addWidget(to_wrap)
        fl.addWidget(self.cbo_type_filter)
        fl.addWidget(self.cbo_src_filter)
        fl.addWidget(self.txt_search, 1)
        root.addWidget(flt_card)

        # Table
        self.table = QTableWidget(0, 8)
        self.table.setObjectName("DechargesTable")
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.horizontalHeader().setFixedHeight(36)
        self.table.horizontalHeader().setMinimumSectionSize(72)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setStyleSheet(
            """
            QTableWidget#DechargesTable {
                background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px;
                gridline-color: #F1F5F9; font-size: 12.5px; color: #0F172A;
            }
            QTableWidget#DechargesTable::item {
                padding: 2px 6px;
                border-bottom: 1px solid #F1F5F9;
            }
            QTableWidget#DechargesTable QHeaderView::section {
                background-color: #F8FAFC; color: #334155; font-weight: 700; font-size: 12px;
                border: none; border-bottom: 2px solid #0E7471; padding: 6px 8px;
            }
            """
        )
        hdr_tbl = self.table.horizontalHeader()
        hdr_tbl.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr_tbl.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr_tbl.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr_tbl.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr_tbl.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr_tbl.setSectionResizeMode(5, QHeaderView.Stretch)
        hdr_tbl.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hdr_tbl.setSectionResizeMode(7, QHeaderView.Fixed)
        self.table.setColumnWidth(7, 108)
        self.table.setMinimumHeight(180)

        self.empty_state = QFrame()
        self.empty_state.setObjectName("DechargesEmptyState")
        self.empty_state.setStyleSheet(
            "QFrame#DechargesEmptyState { background-color: #FFFFFF; border: 1px dashed #CBD5E1; border-radius: 8px; }"
            "QFrame#DechargesEmptyState QLabel { border: none; background: transparent; }"
        )
        es_lay = QVBoxLayout(self.empty_state)
        es_lay.setAlignment(Qt.AlignCenter)
        es_lay.setSpacing(8)
        es_ic = QLabel()
        es_ic.setAlignment(Qt.AlignCenter)
        es_ic.setPixmap(get_duotone_icon("waste_bin", 36).pixmap(36, 36))
        es_lay.addWidget(es_ic)
        self.es_title = QLabel(tr("decharges.empty_title"))
        self.es_title.setAlignment(Qt.AlignCenter)
        self.es_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        es_lay.addWidget(self.es_title)
        self.es_desc = QLabel(tr("decharges.empty_desc"))
        self.es_desc.setAlignment(Qt.AlignCenter)
        self.es_desc.setStyleSheet("font-size: 12px; color: #64748B;")
        es_lay.addWidget(self.es_desc)
        self.btn_empty_reset = QPushButton(tr("decharges.btn_empty_reset"))
        self.btn_empty_reset.setFixedHeight(34)
        self.btn_empty_reset.setCursor(Qt.PointingHandCursor)
        self.btn_empty_reset.setStyleSheet(
            "QPushButton { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:6px; color:#334155; font-size:12px; font-weight:700; padding:0 14px; }"
            "QPushButton:hover { background:#F8FAFC; border-color:#94A3B8; }"
        )
        self.btn_empty_reset.clicked.connect(self._reset_filters)
        es_lay.addWidget(self.btn_empty_reset, alignment=Qt.AlignCenter)

        self.table_stack = QStackedWidget()
        self.table_stack.addWidget(self.table)
        self.table_stack.addWidget(self.empty_state)
        root.addWidget(self.table_stack, 1)

    def _apply_kpi_grid(self, two_by_two: bool) -> None:
        if getattr(self, "_kpi_is_2x2", None) == two_by_two:
            return
        self._kpi_is_2x2 = two_by_two
        while self.kpi_grid.count():
            self.kpi_grid.takeAt(0)
        for idx, card in enumerate(self._kpi_cards):
            row = idx // 2 if two_by_two else 0
            col = idx % 2 if two_by_two else idx
            self.kpi_grid.addWidget(card, row, col)
        cols = 2 if two_by_two else 4
        for c in range(4):
            self.kpi_grid.setColumnStretch(c, 1 if c < cols else 0)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if hasattr(self, "kpi_grid"):
            self._apply_kpi_grid(self.width() < 760)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "kpi_grid"):
            self._apply_kpi_grid(self.width() < 760)

    def _make_kpi(self, title: str, val: str, color: str, icon_name: str):
        card = QFrame()
        card.setObjectName("DchPanel")
        card.setMinimumHeight(70)
        card.setMinimumWidth(130)
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        tc = QVBoxLayout()
        tc.setSpacing(2)
        lk = QLabel(title)
        lk.setMinimumWidth(0)
        lk.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B;")
        lv = QLabel(val)
        lv.setMinimumWidth(0)
        lv.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {color};")
        tc.addWidget(lk)
        tc.addWidget(lv)
        lay.addLayout(tc, 1)
        ic = QLabel()
        ic.setFixedSize(36, 36)
        ic.setAlignment(Qt.AlignCenter)
        ic.setPixmap(get_duotone_icon(icon_name, 20).pixmap(20, 20))
        ic.setStyleSheet(f"background-color: {color}15; border-radius: 18px;")
        lay.addWidget(ic)
        return lv, card, lk

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        for d_edit in (self.dt_from, self.dt_to):
            d_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            d_edit.setDisplayFormat("yyyy-MM-dd")
            if d_edit.lineEdit() is not None:
                d_edit.lineEdit().setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.lbl_title.setText(tr("decharges.title"))
        self.lbl_subtitle.setText(tr("decharges.subtitle"))
        self.btn_new.setText(tr("decharges.btn_new"))
        self.btn_ref.setText(tr("decharges.btn_refresh"))

        self.lbl_kpi_total_title.setText(tr("decharges.kpi_total"))
        self.lbl_kpi_count_title.setText(tr("decharges.kpi_count"))
        self.lbl_kpi_cash_title.setText(tr("decharges.kpi_cash"))
        self.lbl_kpi_bank_title.setText(tr("decharges.kpi_bank"))

        self.lbl_from.setText(tr("decharges.lbl_from"))
        self.lbl_to.setText(tr("decharges.lbl_to"))
        if self.cbo_type_filter.count() > 0:
            self.cbo_type_filter.setItemText(0, tr("decharges.filter_all_types"))
        self._sync_source_filter()
        self.txt_search.setPlaceholderText(tr("decharges.search_placeholder"))

        self.table.setHorizontalHeaderLabels([
            tr("decharges.col_code"),
            tr("decharges.col_date"),
            tr("decharges.col_type"),
            tr("decharges.col_source"),
            tr("decharges.col_beneficiary"),
            tr("decharges.col_reason"),
            tr("decharges.col_amount"),
            tr("decharges.col_action"),
        ])
        if hasattr(self, "es_title"):
            self.es_title.setText(tr("decharges.empty_title"))
        if hasattr(self, "es_desc"):
            self.es_desc.setText(tr("decharges.empty_desc"))
        if hasattr(self, "btn_empty_reset"):
            self.btn_empty_reset.setText(tr("decharges.btn_empty_reset"))
        if hasattr(self, "_rows"):
            self._render_table_rows()

    def _reset_filters(self) -> None:
        self.dt_from.blockSignals(True)
        self.dt_to.blockSignals(True)
        self.dt_from.setDate(QDate.currentDate().addMonths(-1))
        self.dt_to.setDate(QDate.currentDate())
        self.dt_from.blockSignals(False)
        self.dt_to.blockSignals(False)
        if self.cbo_type_filter.count() > 0:
            self.cbo_type_filter.setCurrentIndex(0)
        if self.cbo_src_filter.count() > 0:
            self.cbo_src_filter.setCurrentIndex(0)
        self.txt_search.clear()
        self.refresh_data()

    def _on_search_changed(self, _text: str = "") -> None:
        if is_sync_test_mode():
            self.refresh_data()
        else:
            self._search_timer.start()

    def _sync_source_filter(self, accounts: Optional[List[Dict[str, Any]]] = None) -> None:
        """Pure-UI sync of cbo_src_filter from prefetched accounts (ZERO DB queries on UI thread)."""
        if not hasattr(self, "cbo_src_filter"):
            return
        cur_val = self.cbo_src_filter.currentData()
        acct_list = accounts if accounts is not None else getattr(self, "_active_accounts_cache", None)
        icon_map = {code: ic_n for code, _lbl, ic_n in SOURCE_TILES}
        self.cbo_src_filter.blockSignals(True)
        self.cbo_src_filter.clear()
        self.cbo_src_filter.addItem(get_duotone_icon("filter", 15), tr("decharges.filter_all_sources"), "ALL")
        if acct_list:
            for acc in acct_list:
                acode = str(acc.get("Account_Code") or "Cash")
                atype = str(acc.get("Account_Type") or "Cash")
                aname = str(acc.get("Account_Name") or acode)
                disp = tr(f"decharges.sources.{acode}") if acode in icon_map and aname == acode else format_account_label(acc, show_number=False)
                self.cbo_src_filter.addItem(get_duotone_icon(icon_map.get(atype, "pay_cash"), 15), disp, acode)
        else:
            for code, _lbl, ic_n in SOURCE_TILES:
                self.cbo_src_filter.addItem(get_duotone_icon(ic_n, 15), tr(f"decharges.sources.{code}"), code)
        idx = self.cbo_src_filter.findData(cur_val)
        if idx >= 0:
            self.cbo_src_filter.setCurrentIndex(idx)
        self.cbo_src_filter.blockSignals(False)

    def _sync_type_filter(self, types_rows: Optional[List[Dict[str, Any]]] = None) -> None:
        """Pure-UI sync of cbo_type_filter from prefetched types (ZERO DB queries on UI thread)."""
        if not hasattr(self, "cbo_type_filter"):
            return
        cur_data = self.cbo_type_filter.currentData()
        self.cbo_type_filter.blockSignals(True)
        self.cbo_type_filter.clear()
        self.cbo_type_filter.addItem(get_duotone_icon("tag_family", 15), tr("decharges.filter_all_types"), None)
        for tp in (types_rows or []):
            self.cbo_type_filter.addItem(str(tp["Type_Name"]), int(tp["Type_ID"]))
        idx = self.cbo_type_filter.findData(cur_data)
        if idx >= 0:
            self.cbo_type_filter.setCurrentIndex(idx)
        self.cbo_type_filter.blockSignals(False)

    def refresh_data(self) -> None:
        # Capture all Qt widget filter state on the main thread BEFORE spawning worker.
        type_id = self.cbo_type_filter.currentData()
        payment_method = self.cbo_src_filter.currentData()
        start_date = self.dt_from.date().toString("yyyy-MM-dd")
        end_date = self.dt_to.date().toString("yyyy-MM-dd")
        search_q = self.txt_search.text().strip() or None
        mgr = self._mgr
        dm = self.data_manager

        def _fetch() -> Dict[str, Any]:
            all_accounts = fetch_treasury_accounts(dm, active_only=False)
            active_accounts = [
                dict(a)
                for a in all_accounts
                if int(a.get("Is_Active") if a.get("Is_Active") is not None else 1)
            ]
            types_rows: List[Dict[str, Any]] = []
            rows: List[Dict[str, Any]] = []
            if mgr is not None:
                try:
                    types_rows = list(mgr.get_all_types(only_active=False) or [])
                except Exception:
                    types_rows = []
                rows = list(
                    mgr.get_decharges(
                        type_id=type_id,
                        payment_method=payment_method,
                        start_date=start_date,
                        end_date=end_date,
                        search=search_q,
                    )
                    or []
                )
            return {
                "all_accounts": all_accounts,
                "active_accounts": active_accounts,
                "types_rows": types_rows,
                "rows": rows,
            }

        def _on_success(payload: Dict[str, Any]) -> None:
            all_accounts = payload.get("all_accounts") or []
            active_accounts = payload.get("active_accounts") or []
            self._accounts_cache = all_accounts
            self._active_accounts_cache = active_accounts
            self._sync_source_filter(active_accounts)
            if mgr is not None:
                self._sync_type_filter(payload.get("types_rows") or [])
            rows = payload.get("rows") or []
            self._rows = rows

            total = sum(float(r.get("Amount") or 0.0) for r in rows)
            cash = sum(float(r.get("Amount") or 0.0) for r in rows if r.get("Payment_Method") == "Cash")
            bank = total - cash
            self.lbl_kpi_total.setText(f"{format_money(total)} DA")
            self.lbl_kpi_count.setText(str(len(rows)))
            self.lbl_kpi_cash.setText(f"{format_money(cash)} DA")
            self.lbl_kpi_bank.setText(f"{format_money(bank)} DA")
            self._render_table_rows(accounts=all_accounts)

        def _on_loading(active: bool) -> None:
            set_loading(getattr(self, "_loading_bar", None), active)

        run_async(
            self,
            "decharges_list",
            _fetch,
            _on_success,
            on_loading=_on_loading,
        )

    def _render_table_rows(self, accounts: Optional[List[Dict[str, Any]]] = None) -> None:
        rows = self._rows
        acct_list = accounts if accounts is not None else getattr(self, "_accounts_cache", [])
        if hasattr(self, "table_stack"):
            self.table_stack.setCurrentWidget(self.table if rows else self.empty_state)
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(0)
            bold = QFont("Segoe UI", 9.5, QFont.Bold)
            for r_idx, r in enumerate(rows):
                self.table.insertRow(r_idx)
                self.table.setRowHeight(r_idx, 44)
                it_code = QTableWidgetItem(str(r.get("Decharge_Code") or ""))
                it_code.setFont(bold)
                self.table.setItem(r_idx, 0, it_code)

                it_dt = QTableWidgetItem(str(r.get("Decharge_Date") or "")[:16])
                it_dt.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r_idx, 1, it_dt)

                self.table.setItem(r_idx, 2, QTableWidgetItem(str(r.get("Type_Name") or "")))

                src_disp = resolve_account_display_name(acct_list, str(r.get("Payment_Method") or "Cash"))
                it_src = QTableWidgetItem(src_disp)
                it_src.setTextAlignment(Qt.AlignCenter)
                it_src.setFont(bold)
                self.table.setItem(r_idx, 3, it_src)

                self.table.setItem(r_idx, 4, QTableWidgetItem(str(r.get("Beneficiary") or "—")))
                self.table.setItem(r_idx, 5, QTableWidgetItem(str(r.get("Reason") or "")))

                it_amt = QTableWidgetItem(format_money_ltr(float(r.get('Amount') or 0.0), "DA", prefix="- "))
                it_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it_amt.setFont(bold)
                it_amt.setForeground(QColor("#DC2626"))
                self.table.setItem(r_idx, 6, it_amt)

                btn_del = QPushButton(tr("decharges.btn_cancel_row"))
                btn_del.setObjectName("BtnDechargeCancelRow")
                apply_button_icon(btn_del, "trash", 14)
                btn_del.setFixedHeight(28)
                btn_del.setCursor(Qt.PointingHandCursor)
                btn_del.setStyleSheet(
                    "QPushButton#BtnDechargeCancelRow { background:#FFFFFF; border:1px solid #FCA5A5; border-radius:5px; "
                    "color:#B91C1C; font-size:11px; font-weight:700; padding:0 8px; min-height:26px; max-height:28px; }"
                    "QPushButton#BtnDechargeCancelRow:hover { background:#FEF2F2; border-color:#DC2626; }"
                )
                btn_del.clicked.connect(lambda _=False, did=int(r["Decharge_ID"]), code=r["Decharge_Code"]: self._cancel_decharge(did, code))
                wrap = QWidget()
                wrap.setStyleSheet("background: transparent;")
                wl = QHBoxLayout(wrap)
                wl.setContentsMargins(2, 2, 2, 2)
                wl.setAlignment(Qt.AlignCenter)
                wl.addWidget(btn_del)
                self.table.setCellWidget(r_idx, 7, wrap)
        finally:
            self.table.setUpdatesEnabled(True)

    def open_create_dialog(self) -> None:
        if not self._mgr:
            return
        dlg = DechargeCreateDialog(self._mgr, current_user=self.current_user, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self.refresh_data()

    def _cancel_decharge(self, decharge_id: int, code: str) -> None:
        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=tr("decharges.admin_cancel_subject", code=code),
            requested_amount=0.0,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title=tr("decharges.admin_cancel_title"),
            header_title=tr("decharges.admin_cancel_header"),
            amount_label=tr("decharges.admin_cancel_amount"),
            confirm_text=tr("decharges.admin_cancel_confirm"),
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        authorized_uid = int(getattr(modal, "admin_user_id", None) or 0)

        ans = QMessageBox.question(
            self,
            tr("decharges.msg_cancel_title"),
            tr("decharges.msg_cancel_body", code=code),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            uid = authorized_uid or (int(self.current_user.get("User_ID") or 1) if isinstance(self.current_user, dict) else 1)
            if self._mgr.cancel_decharge(decharge_id, user_id=uid):
                self.refresh_data()
