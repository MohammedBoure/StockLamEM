# -*- coding: utf-8 -*-
"""Right POS checkout and validation console builder mixin for CashierDeskWidget."""

from typing import Dict, List

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QScroller, QSizePolicy,
    QVBoxLayout, QWidget,
)

from ui.async_loader import is_sync_test_mode
from ui.icons import get_duotone_icon
from ui.widgets.payment_account_selector import SubAccountPickerRow
from .._theme import (
    BORDER_CONTROL, BORDER_SUBTLE, BRAND_TEAL, BRAND_TEAL_TINT, CARD_BG,
    INPUT_QSS, SECONDARY_OUTLINE_QSS, SLATE_OUTLINE_QSS, STATUS_DANGER,
    STATUS_SUCCESS, SUBTLE_BG, TEXT_BODY, TEXT_MUTED, TEXT_PRIMARY,
)


class _DeskRightUiMixin:
    """Builds the right-hand POS settlement console, touch numpad, and pinned footer."""

    def _build_settlement_panel(self) -> QFrame:
        right_panel = QFrame()
        right_panel.setObjectName("CaisseSettlementPanel")
        right_panel.setMinimumWidth(430)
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
        self._settlement_scroll = r_scroll
        r_scroll.setWidgetResizable(True)
        r_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        r_scroll.setFrameShape(QFrame.NoFrame)
        r_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        QScroller.grabGesture(r_scroll.viewport(), QScroller.LeftMouseButtonGesture)
        r_content = QWidget()
        r_content.setStyleSheet("background: transparent;")
        r_layout = QVBoxLayout(r_content)
        r_layout.setContentsMargins(8, 3, 8, 3)
        r_layout.setSpacing(3)
        r_scroll.setWidget(r_content)
        r_outer.addWidget(r_scroll, 1)

        # 2a. Console Header (inline bon type pill + action buttons at 28px height)
        s_hdr = QHBoxLayout()
        s_hdr.setContentsMargins(0, 0, 0, 0)
        s_hdr.setSpacing(5)
        w_ic = QLabel()
        w_ic.setPixmap(get_duotone_icon("kpi_wallet", 16).pixmap(16, 16))
        s_hdr.addWidget(w_ic)
        self.lbl_settle = QLabel()
        self.lbl_settle.setVisible(False)
        s_hdr.addWidget(self.lbl_settle)

        self.lbl_order_type_pill = QLabel("")
        self.lbl_order_type_pill.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.lbl_order_type_pill.setFixedHeight(24)
        self.lbl_order_type_pill.setVisible(False)
        s_hdr.addWidget(self.lbl_order_type_pill)

        s_hdr.addStretch(1)

        self.btn_view_articles = QPushButton()
        self.btn_view_articles.setIcon(get_duotone_icon("statement", 14))
        self.btn_view_articles.setIconSize(QSize(14, 14))
        self.btn_view_articles.setCursor(Qt.PointingHandCursor)
        self.btn_view_articles.setFixedHeight(28)
        self.btn_view_articles.setEnabled(False)
        self.btn_view_articles.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { font-size: 11.5px; padding: 0 7px; }")
        self.btn_view_articles.clicked.connect(self._show_order_articles_dialog)
        s_hdr.addWidget(self.btn_view_articles)

        self.btn_print_selected_bon = QPushButton()
        self.btn_print_selected_bon.setObjectName("BtnCaissePrintSelectedBon")
        self.btn_print_selected_bon.setIcon(get_duotone_icon("print", 14))
        self.btn_print_selected_bon.setIconSize(QSize(14, 14))
        self.btn_print_selected_bon.setCursor(Qt.PointingHandCursor)
        self.btn_print_selected_bon.setFixedHeight(28)
        self.btn_print_selected_bon.setEnabled(False)
        self.btn_print_selected_bon.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { font-size: 11.5px; padding: 0 7px; }")
        self.btn_print_selected_bon.clicked.connect(self._print_selected_queue_bon)
        s_hdr.addWidget(self.btn_print_selected_bon)
        r_layout.addLayout(s_hdr)

        # 2b. Compact Selected Order Summary Band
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
        sel_layout.setContentsMargins(8, 2, 8, 2)
        sel_layout.setSpacing(1)

        self.lbl_selected_info = QLabel()
        self.lbl_selected_info.setWordWrap(True)
        self.lbl_selected_info.setStyleSheet(f"font-size: 11.5px; color: {TEXT_BODY}; line-height: 1.15;")
        sel_layout.addWidget(self.lbl_selected_info)

        self.chk_caisse_urgent = QCheckBox()
        self.chk_caisse_urgent.setObjectName("ChkCaisseUrgent")
        self.chk_caisse_urgent.setCursor(Qt.PointingHandCursor)
        self.chk_caisse_urgent.setFixedHeight(26)
        self.chk_caisse_urgent.setVisible(False)
        self.chk_caisse_urgent.setStyleSheet(
            "QCheckBox#ChkCaisseUrgent { background:#FEF2F2; color:#DC2626; "
            "border:1px solid #FCA5A5; border-radius:6px; padding:2px 8px; font-size:12px; font-weight:800; }"
            "QCheckBox#ChkCaisseUrgent:checked { background:#DC2626; color:#FFFFFF; border-color:#B91C1C; }"
        )
        self.chk_caisse_urgent.toggled.connect(self._on_caisse_urgent_toggled)
        sel_layout.addWidget(self.chk_caisse_urgent)
        r_layout.addWidget(self.selected_card)

        # 2c. Compact Customer Wallet Card
        wallet_box = QFrame()
        self.wallet_box = wallet_box
        wallet_box.setObjectName("CustomerWalletCard")
        wallet_box.setStyleSheet(f"""
            QFrame#CustomerWalletCard {{
                background-color: {SUBTLE_BG};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 7px;
            }}
            QFrame#CustomerWalletCard QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        w_layout = QVBoxLayout(wallet_box)
        w_layout.setContentsMargins(8, 3, 8, 3)
        w_layout.setSpacing(2)

        w_header_row = QHBoxLayout()
        w_header_row.setContentsMargins(0, 0, 0, 0)
        w_header_row.setSpacing(6)

        self.lbl_wallet_details = QLabel()
        self.lbl_wallet_details.setStyleSheet(f"font-size: 11.5px; color: {TEXT_PRIMARY}; font-weight: 600; line-height: 1.15;")
        w_header_row.addWidget(self.lbl_wallet_details, 1)

        self.btn_inspect_wallet = QPushButton()
        self.btn_inspect_wallet.setIcon(get_duotone_icon("kpi_wallet", 14))
        self.btn_inspect_wallet.setIconSize(QSize(14, 14))
        self.btn_inspect_wallet.setCursor(Qt.PointingHandCursor)
        self.btn_inspect_wallet.setFixedHeight(26)
        self.btn_inspect_wallet.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { font-size: 11.5px; padding: 0 8px; }")
        self.btn_inspect_wallet.clicked.connect(self._show_client_wallet_dialog)
        self.btn_inspect_wallet.setVisible(False)
        w_header_row.addWidget(self.btn_inspect_wallet)
        w_layout.addLayout(w_header_row)

        wallet_actions_row = QHBoxLayout()
        wallet_actions_row.setContentsMargins(0, 0, 0, 0)
        wallet_actions_row.setSpacing(6)

        self.cb_wallet = QCheckBox()
        self.cb_wallet.setCursor(Qt.PointingHandCursor)
        self.cb_wallet.setFixedHeight(24)
        self.cb_wallet.setStyleSheet(f"color: {BRAND_TEAL}; font-weight: 700; font-size: 12px;")
        self.cb_wallet.toggled.connect(self._on_wallet_checkbox_toggled)
        wallet_actions_row.addWidget(self.cb_wallet, 1)

        self.btn_use_versement = QPushButton()
        self.btn_use_versement.setObjectName("BtnCaisseUseVersement")
        self.btn_use_versement.setIcon(get_duotone_icon("kpi_wallet", 13))
        self.btn_use_versement.setIconSize(QSize(13, 13))
        self.btn_use_versement.setCursor(Qt.PointingHandCursor)
        self.btn_use_versement.setFixedHeight(26)
        self.btn_use_versement.setStyleSheet(
            SLATE_OUTLINE_QSS + "QPushButton { font-size: 11.5px; padding: 0 9px; }"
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
        self.lbl_applied_versement.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {STATUS_SUCCESS};")
        applied_lay.addWidget(self.lbl_applied_versement, 1)

        self.btn_clear_applied_versement = QPushButton("×")
        self.btn_clear_applied_versement.setCursor(Qt.PointingHandCursor)
        self.btn_clear_applied_versement.setFixedSize(26, 26)
        self.btn_clear_applied_versement.setStyleSheet(
            SLATE_OUTLINE_QSS + "QPushButton { padding: 0px; font-size: 15px; border-radius: 13px; }"
        )
        self.btn_clear_applied_versement.clicked.connect(self._clear_custom_versement)
        applied_lay.addWidget(self.btn_clear_applied_versement)
        self.applied_versement_row.setVisible(False)
        w_layout.addWidget(self.applied_versement_row)

        r_layout.addWidget(wallet_box)

        # 2d. Compact Montant Hero Display + Live Reste & Change Readout (zero letter-spacing for Arabic cursive)
        hero_due_card = QFrame()
        hero_due_card.setObjectName("CaisseAmountHeroCard")
        hero_due_card.setStyleSheet(f"""
            QFrame#CaisseAmountHeroCard {{
                background-color: {SUBTLE_BG};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 7px;
            }}
            QFrame#CaisseAmountHeroCard QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        hero_outer = QVBoxLayout(hero_due_card)
        hero_outer.setContentsMargins(10, 6, 10, 6)
        hero_outer.setSpacing(2)

        hero_metrics_row = QHBoxLayout()
        hero_metrics_row.setContentsMargins(0, 0, 0, 0)
        hero_metrics_row.setSpacing(12)

        montant_col = QVBoxLayout()
        montant_col.setContentsMargins(0, 0, 0, 0)
        montant_col.setSpacing(0)
        self.lbl_montant_cap = QLabel()
        self.lbl_montant_cap.setFixedHeight(18)
        self.lbl_montant_cap.setStyleSheet(
            f"font-size: 11.5px; font-weight: 800; color: {TEXT_MUTED};"
        )
        montant_col.addWidget(self.lbl_montant_cap)

        self.lbl_total_montant = QLabel("0,00 DA")
        self.lbl_total_montant.setObjectName("LblCaisseTotalMontant")
        self.lbl_total_montant.setFixedHeight(34)
        self.lbl_total_montant.setStyleSheet(
            f"font-size: 24px; font-weight: 900; color: {TEXT_PRIMARY};"
        )
        montant_col.addWidget(self.lbl_total_montant)
        hero_metrics_row.addLayout(montant_col, 1)

        reste_col = QVBoxLayout()
        reste_col.setContentsMargins(0, 0, 0, 0)
        reste_col.setSpacing(0)
        self.lbl_reste_cap = QLabel()
        self.lbl_reste_cap.setFixedHeight(18)
        self.lbl_reste_cap.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_reste_cap.setStyleSheet(
            f"font-size: 11.5px; font-weight: 800; color: {TEXT_MUTED};"
        )
        reste_col.addWidget(self.lbl_reste_cap)

        self.lbl_rem_due = QLabel("0,00 DA")
        self.lbl_rem_due.setObjectName("LblCaisseResteDue")
        self.lbl_rem_due.setFixedHeight(34)
        self.lbl_rem_due.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_rem_due.setStyleSheet(f"font-size: 24px; font-weight: 900; color: {STATUS_DANGER};")
        reste_col.addWidget(self.lbl_rem_due)
        hero_metrics_row.addLayout(reste_col, 1)

        hero_outer.addLayout(hero_metrics_row)

        self.lbl_change_due = QLabel("")
        self.lbl_change_due.setFixedHeight(22)
        self.lbl_change_due.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_change_due.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {STATUS_SUCCESS};")
        self.lbl_change_due.setVisible(False)
        hero_outer.addWidget(self.lbl_change_due)
        r_layout.addWidget(hero_due_card)

        # 2e. Single-Row Horizontal 4-Tile Payment Method Strip & Fast Cash Input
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
                border-radius: 7px;
                padding: 2px 4px;
                font-size: 11px;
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
        pm_layout.setContentsMargins(4, 3, 4, 3)
        pm_layout.setSpacing(4)

        self.payment_method_group = QButtonGroup(self)
        self.payment_method_group.setExclusive(True)
        for code, icon_name in (
            ("Cash", "pay_cash"),
            ("BaridiMob", "pay_baridimob"),
            ("TPE", "pay_tpe"),
            ("CCP", "pay_ccp"),
        ):
            pm_btn = QPushButton()
            pm_btn.setObjectName(f"BtnPayMethod_{code}")
            pm_btn.setCheckable(True)
            pm_btn.setIcon(get_duotone_icon(icon_name, 14))
            pm_btn.setIconSize(QSize(14, 14))
            pm_btn.setMinimumWidth(0)
            pm_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            pm_btn.setFixedHeight(40)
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
            data_manager=self.data_manager if is_sync_test_mode() else None,
            on_changed=self._on_sub_account_changed,
            parent=self,
        )
        self.sub_account_picker.data_manager = self.data_manager
        self.sub_account_picker.sync_for_type("Cash")
        r_layout.addWidget(self.sub_account_picker)

        form = QVBoxLayout()
        form.setContentsMargins(0, 2, 0, 2)
        form.setSpacing(5)

        cash_hdr_row = QHBoxLayout()
        cash_hdr_row.setContentsMargins(0, 0, 0, 0)
        cash_hdr_row.setSpacing(6)

        self.lbl_c = QLabel()
        self.lbl_c.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {TEXT_BODY};")
        cash_hdr_row.addWidget(self.lbl_c, 1)

        self.btn_exact_cash = QPushButton()
        self.btn_exact_cash.setCursor(Qt.PointingHandCursor)
        self.btn_exact_cash.setMinimumWidth(0)
        self.btn_exact_cash.setFixedHeight(32)
        self.btn_exact_cash.setStyleSheet(
            SECONDARY_OUTLINE_QSS
            + "QPushButton { padding: 0 12px; font-size: 12px; font-weight: 800; border-radius: 7px; }"
        )
        self.btn_exact_cash.clicked.connect(self._fill_exact_amount)
        cash_hdr_row.addWidget(self.btn_exact_cash)

        self.btn_split_payment = QPushButton()
        self.btn_split_payment.setCursor(Qt.PointingHandCursor)
        self.btn_split_payment.setMinimumWidth(0)
        self.btn_split_payment.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self.btn_split_payment.setFixedHeight(32)
        self.btn_split_payment.setStyleSheet(
            "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1.5px solid #93C5FD; "
            "border-radius:7px; padding:0 12px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#DBEAFE; border-color:#2563EB; }"
        )
        self.btn_split_payment.clicked.connect(self._open_split_payment_dialog)
        cash_hdr_row.addWidget(self.btn_split_payment)
        form.addLayout(cash_hdr_row)

        self.txt_cash = QLineEdit("0")
        self.txt_cash.setObjectName("TxtCaisseCashInput")
        self.txt_cash.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.txt_cash.setMinimumWidth(160)
        self.txt_cash.setFixedHeight(44)
        self.txt_cash.setAlignment(Qt.AlignCenter)
        self.txt_cash.setStyleSheet(
            INPUT_QSS
            + f"QLineEdit#TxtCaisseCashInput {{ font-size: 24px; font-weight: 900; color: {TEXT_PRIMARY}; "
            f"background-color: #F0FDFA; padding: 0 12px; border-radius: 8px; border: 2px solid {BRAND_TEAL}; }}"
            f"QLineEdit#TxtCaisseCashInput:disabled {{ background-color: #F1F5F9; color: #94A3B8; border-color: #CBD5E1; }}"
        )
        self.txt_cash.textChanged.connect(self._recalculate_amounts)
        self.txt_cash.returnPressed.connect(self._trigger_primary_validation)
        form.addWidget(self.txt_cash)

        r_layout.addLayout(form)

        # Tactile Quick Cash Increment Chips (Algerian Dinar denominations, LTR BiDi-safe, full visibility)
        self.quick_cash_buttons = []
        quick_cash_wrap = QWidget()
        quick_cash_wrap.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        quick_cash_row = QHBoxLayout(quick_cash_wrap)
        quick_cash_row.setContentsMargins(0, 2, 0, 2)
        quick_cash_row.setSpacing(5)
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
            ("+1 000", 1000),
            ("+2 000", 2000),
            ("+5 000", 5000),
            ("+10 000", 10000),
        ]:
            qb = QPushButton(label_txt)
            qb.setCursor(Qt.PointingHandCursor)
            qb.setFocusPolicy(Qt.NoFocus)
            qb.setMinimumWidth(64)
            qb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            qb.setFixedHeight(36)
            qb.setStyleSheet(_quick_chip_qss)
            qb.clicked.connect(lambda _=False, v=inc_val: self._add_quick_cash(v))
            quick_cash_row.addWidget(qb, 1)
            self.quick_cash_buttons.append(qb)

        btn_clear_cash = QPushButton("C")
        btn_clear_cash.setCursor(Qt.PointingHandCursor)
        btn_clear_cash.setFocusPolicy(Qt.NoFocus)
        btn_clear_cash.setFixedHeight(36)
        btn_clear_cash.setFixedWidth(46)
        btn_clear_cash.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#DC2626; border:1.5px solid #FCA5A5; "
            "border-radius:7px; font-size:14px; font-weight:900; padding: 0; }"
            "QPushButton:hover { background:#FEE2E2; }"
            "QPushButton:pressed { background:#DC2626; color:#FFFFFF; }"
        )
        btn_clear_cash.clicked.connect(lambda: self.txt_cash.setText("0"))
        quick_cash_row.addWidget(btn_clear_cash)
        r_layout.addWidget(quick_cash_wrap)

        # Collapsible Touch Numpad Toggle (defaults collapsed at <= 760px height so zero scroll at 1300x700)
        self.btn_toggle_numpad = QPushButton()
        self.btn_toggle_numpad.setObjectName("BtnToggleTouchNumpad")
        self.btn_toggle_numpad.setCheckable(True)
        self.btn_toggle_numpad.setChecked(False)
        self.btn_toggle_numpad.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_numpad.setFocusPolicy(Qt.NoFocus)
        self.btn_toggle_numpad.setFixedHeight(30)
        self.btn_toggle_numpad.setIcon(get_duotone_icon("expand", 13))
        self.btn_toggle_numpad.setIconSize(QSize(13, 13))
        self.btn_toggle_numpad.setStyleSheet(
            "QPushButton#BtnToggleTouchNumpad { background:#F8FAFC; color:#475569; "
            "border:1px solid #CBD5E1; border-radius:7px; padding:0 10px; font-size:12px; font-weight:700; }"
            "QPushButton#BtnToggleTouchNumpad:hover { background:#F0FDFA; color:#0F766E; border-color:#5EEAD4; }"
            "QPushButton#BtnToggleTouchNumpad:checked { background:#F0FDFA; color:#0F766E; border-color:#0F766E; }"
        )
        self.btn_toggle_numpad.toggled.connect(self._on_toggle_numpad_clicked)
        r_layout.addWidget(self.btn_toggle_numpad)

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
        numpad_grid.setContentsMargins(6, 6, 6, 6)
        numpad_grid.setSpacing(5)
        for _c in range(4):
            numpad_grid.setColumnStretch(_c, 1)
        for _r in range(4):
            numpad_grid.setRowStretch(_r, 1)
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
                border-radius: 9px;
                font-size: 21px;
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
                border-radius: 9px;
                font-size: 19px;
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
                border-radius: 9px;
                font-size: 22px;
                font-weight: 900;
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
                border-radius: 9px;
                font-size: 17px;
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
                kbtn.setMinimumSize(0, 44)
                kbtn.setMaximumHeight(80)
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
        self.touch_numpad_frame.setVisible(False)
        self._settlement_body_layout = r_layout
        r_layout.addWidget(self.touch_numpad_frame, 1)
        r_layout.addStretch(0)

        # Pinned footer keeps bon mode switcher, transport fee, bring-up, and primary CTA always visible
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
        f_layout.setContentsMargins(8, 4, 8, 5)
        f_layout.setSpacing(4)

        # 2e-bis. Single-Row 4-Button Bon Mode Switcher (PC | PL | Versement | Crédit)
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
                padding: 0 4px;
                font-size: 10.5px;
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
        bm_outer.setContentsMargins(4, 3, 4, 3)
        bm_outer.setSpacing(0)

        self.lbl_bon_mode = QLabel()
        self.lbl_bon_mode.setVisible(False)

        bm_row = QHBoxLayout()
        bm_row.setContentsMargins(0, 0, 0, 0)
        bm_row.setSpacing(4)
        self.bon_mode_group = QButtonGroup(self)
        self.bon_mode_group.setExclusive(True)
        for b_code in ("BON_C", "BON_LIVRAISON", "BON_VERSEMENT", "BON_CREDIT"):
            m_btn = QPushButton()
            m_btn.setObjectName(f"BtnBonMode_{b_code}")
            m_btn.setCheckable(True)
            m_btn.setMinimumWidth(0)
            m_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            m_btn.setFixedHeight(32)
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
            "QFrame#CaisseTransportFeeStrip { background:#F0FDFA; border:1.5px solid #99F6E4; border-radius:8px; }"
            "QLabel { border:none; background:transparent; }"
        )
        tf_lay = QVBoxLayout(self.transport_fee_strip)
        tf_lay.setContentsMargins(6, 3, 6, 4)
        tf_lay.setSpacing(3)

        tf_hdr = QHBoxLayout()
        tf_hdr.setSpacing(6)
        self.lbl_tf_t = QLabel()
        self.lbl_tf_t.setStyleSheet("font-size:12px; font-weight:800; color:#0F766E;")
        tf_hdr.addWidget(self.lbl_tf_t)
        tf_hdr.addStretch()
        self.lbl_transport_total = QLabel("")
        self.lbl_transport_total.setStyleSheet("font-size:11.5px; font-weight:800; color:#64748B;")
        tf_hdr.addWidget(self.lbl_transport_total)
        tf_lay.addLayout(tf_hdr)

        self._tf_pill_group = QButtonGroup(self)
        self._tf_pill_group.setExclusive(True)
        for row_vals in ((0, 500, 1000, 1500, 2000), (2500, 3000, 3500, 4000)):
            r_wrap = QWidget()
            r_wrap.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            r_h = QHBoxLayout(r_wrap)
            r_h.setContentsMargins(0, 0, 0, 0)
            r_h.setSpacing(4)
            for amt in row_vals:
                amt_lbl = "" if amt == 0 else f"{amt:,}".replace(",", " ")
                b = QPushButton(amt_lbl)
                b.setCheckable(True)
                b.setFixedHeight(30)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#0F766E; border:1.5px solid #99F6E4; "
                    "border-radius:6px; font-size:12px; font-weight:800; padding:0 3px; }"
                    "QPushButton:hover { background:#CCFBF1; }"
                    "QPushButton:checked { background:#0F766E; color:#FFFFFF; border-color:#0F766E; }"
                )
                b.clicked.connect(lambda _chk=False, v=amt: self._set_transport_fee(v))
                self._tf_pill_group.addButton(b)
                self._transport_fee_btns[amt] = b
                r_h.addWidget(b, 1)
            if 4000 in row_vals:
                self._tf_btn_custom = QPushButton()
                self._tf_btn_custom.setFixedHeight(30)
                self._tf_btn_custom.setCursor(Qt.PointingHandCursor)
                self._tf_btn_custom.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#475569; border:1.5px dashed #94A3B8; "
                    "border-radius:6px; font-size:11.5px; font-weight:800; padding:0 3px; }"
                    "QPushButton:hover { background:#F1F5F9; }"
                )
                self._tf_btn_custom.clicked.connect(self._prompt_custom_transport_fee)
                r_h.addWidget(self._tf_btn_custom, 1)
            tf_lay.addWidget(r_wrap)
        self._transport_fee_btns[0].setChecked(True)
        self.transport_fee_strip.setVisible(False)
        f_layout.addWidget(self.transport_fee_strip)

        # 2f. Bring-up checkbox & Pinned Primary Settlement CTA Buttons
        self.chk_bring_up = QCheckBox()
        self.chk_bring_up.setObjectName("ChkCaisseBringUp")
        self.chk_bring_up.setCursor(Qt.PointingHandCursor)
        self.chk_bring_up.setFixedHeight(30)
        self.chk_bring_up.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.chk_bring_up.setStyleSheet(
            """
            QCheckBox#ChkCaisseBringUp {
                background-color: #F5F3FF;
                border: 1.5px solid #C4B5FD;
                border-radius: 7px;
                padding: 2px 8px;
                font-size: 11px;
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
                width: 15px;
                height: 15px;
            }
            """
        )
        f_layout.addWidget(self.chk_bring_up)

        val_slot_frame = QFrame()
        val_slot_frame.setStyleSheet("QFrame { background: transparent; border: none; }")
        val_slot_lay = QVBoxLayout(val_slot_frame)
        val_slot_lay.setContentsMargins(0, 0, 0, 0)
        val_slot_lay.setSpacing(4)

        self.btn_val_bon_c = QPushButton()
        self.btn_val_bon_c.setIcon(get_duotone_icon("payment_white", 17))
        self.btn_val_bon_c.setIconSize(QSize(17, 17))
        self.btn_val_bon_c.setMinimumWidth(0)
        self.btn_val_bon_c.setFixedHeight(40)
        self.btn_val_bon_c.setCursor(Qt.PointingHandCursor)
        self.btn_val_bon_c.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn_val_bon_c.setStyleSheet(
            "QPushButton { background:#059669; color:#FFFFFF; border:none; min-height:40px; max-height:40px; "
            "font-size:13px; font-weight:900; padding:0 12px; border-radius:8px; }"
            "QPushButton:hover { background:#047857; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_val_bon_c.clicked.connect(self._finalize_bon_c)
        val_slot_lay.addWidget(self.btn_val_bon_c)

        self.btn_val_credit = QPushButton()
        self.btn_val_credit.setIcon(get_duotone_icon("shield_admin", 17))
        self.btn_val_credit.setIconSize(QSize(17, 17))
        self.btn_val_credit.setMinimumWidth(0)
        self.btn_val_credit.setFixedHeight(40)
        self.btn_val_credit.setCursor(Qt.PointingHandCursor)
        self.btn_val_credit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn_val_credit.setStyleSheet(
            "QPushButton { background:#D97706; color:#FFFFFF; border:none; min-height:40px; max-height:40px; "
            "font-size:13px; font-weight:900; padding:0 12px; border-radius:8px; }"
            "QPushButton:hover { background:#B45309; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_val_credit.clicked.connect(self._authorize_bon_credit)
        val_slot_lay.addWidget(self.btn_val_credit)

        self.btn_val_livraison = QPushButton()
        self.btn_val_livraison.setIcon(get_duotone_icon("truck_delivery_white", 17))
        self.btn_val_livraison.setIconSize(QSize(17, 17))
        self.btn_val_livraison.setMinimumWidth(0)
        self.btn_val_livraison.setFixedHeight(40)
        self.btn_val_livraison.setCursor(Qt.PointingHandCursor)
        self.btn_val_livraison.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn_val_livraison.setStyleSheet(
            "QPushButton { background:#2563EB; color:#FFFFFF; border:none; min-height:40px; max-height:40px; "
            "font-size:13px; font-weight:900; padding:0 12px; border-radius:8px; }"
            "QPushButton:hover { background:#1D4ED8; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_val_livraison.clicked.connect(self._handle_bon_livraison)
        val_slot_lay.addWidget(self.btn_val_livraison)

        self.btn_val_livraison_cod_later = QPushButton()
        self.btn_val_livraison_cod_later.setIcon(get_duotone_icon("truck_delivery", 15))
        self.btn_val_livraison_cod_later.setIconSize(QSize(15, 15))
        self.btn_val_livraison_cod_later.setMinimumWidth(0)
        self.btn_val_livraison_cod_later.setFixedHeight(34)
        self.btn_val_livraison_cod_later.setCursor(Qt.PointingHandCursor)
        self.btn_val_livraison_cod_later.setStyleSheet(
            "QPushButton { background:#EEF2FF; color:#3730A3; border:1.5px solid #6366F1; min-height:34px; max-height:34px; "
            "font-size:12px; font-weight:800; padding:0 10px; border-radius:7px; }"
            "QPushButton:hover { background:#E0E7FF; }"
            "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#CBD5E1; }"
        )
        self.btn_val_livraison_cod_later.clicked.connect(self._handle_bon_livraison_cod_later)
        val_slot_lay.addWidget(self.btn_val_livraison_cod_later)

        f_layout.addWidget(val_slot_frame)

        r_outer.addWidget(r_footer)
        return right_panel
