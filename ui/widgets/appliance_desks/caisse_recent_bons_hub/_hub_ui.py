# -*- coding: utf-8 -*-
"""UI construction mixin for CaisseRecentBonsHub."""

from typing import Dict

from PySide6.QtCore import QDate, QLocale, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCheckBox, QDateEdit, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QPushButton, QSizePolicy, QStackedWidget, QTableWidget,
    QVBoxLayout, QWidget,
)

from i18n import tr
from ui.icons import get_duotone_icon
from ._cards import _BonTypeCard, _CaisseIndicatorCard
from ._constants import BON_TYPE_ORDER, BON_TYPE_THEME, _fmt_money_rtl
from ._delegates import _RecentBadgeDelegate, _RecentTextDelegate


class _HubUiMixin:
    """Builds the daily Caisse status strip, filters, table, and empty state."""

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 6)
        root.setSpacing(10)

        # 1. Caisse Status Panel (Décharges + La Caisse + Open/Close/Hand-transfer strip)
        # Can be embedded above the table or mounted as its own dedicated inner tab.
        self.caisse_status_panel = QWidget(self if self._embed_status_panel else None)
        self.caisse_status_panel.setObjectName("CaisseStatusTabPanel")
        self.caisse_status_panel.setAttribute(Qt.WA_StyledBackground, True)
        self.caisse_status_panel.setStyleSheet("QWidget#CaisseStatusTabPanel { background-color: #F8FAFC; }")
        sp_lay = QVBoxLayout(self.caisse_status_panel)
        sp_lay.setContentsMargins(0 if self._embed_status_panel else 6, 0 if self._embed_status_panel else 4, 0 if self._embed_status_panel else 6, 0 if self._embed_status_panel else 6)
        sp_lay.setSpacing(10)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)
        self.type_cards: Dict[str, _BonTypeCard] = {}

        self.decharges_card = _CaisseIndicatorCard(
            obj_name="CaisseIndicatorCard_DECHARGES",
            accent="#DC2626",
            bg="#FEF2F2",
            border="#FECACA",
            pill_bg="#FEE2E2",
            pill_fg="#B91C1C",
            pill_bc="#FECACA",
            icon_name="payment",
            clickable=False,
        )
        cards_row.addWidget(self.decharges_card, 1)

        self.la_caisse_card = _CaisseIndicatorCard(
            obj_name="CaisseIndicatorCard_LA_CAISSE",
            accent="#047857",
            bg="#ECFDF5",
            border="#A7F3D0",
            pill_bg="#FEF3C7",
            pill_fg="#B45309",
            pill_bc="#FDE68A",
            icon_name="kpi_wallet",
            clickable=True,
        )
        self.la_caisse_card.clicked.connect(self._on_caisse_cycle_action_clicked)
        cards_row.addWidget(self.la_caisse_card, 1)
        sp_lay.addLayout(cards_row)

        # 1b. Daily Caisse Cycle Strip (Ouverture matin / Disponible / Transfert à main / Laissé en caisse)
        self.daily_caisse_bar = QFrame()
        self.daily_caisse_bar.setObjectName("DailyCaisseStrip")
        self.daily_caisse_bar.setStyleSheet("""
            QFrame#DailyCaisseStrip {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QFrame#DailyCaisseStrip QLabel { border: none; background: transparent; }
        """)
        dc_lay = QHBoxLayout(self.daily_caisse_bar)
        dc_lay.setContentsMargins(10, 8, 10, 8)
        dc_lay.setSpacing(8)

        self.lbl_daily_status_pill = QLabel()
        self.lbl_daily_status_pill.setObjectName("DailyCaisseStatusPill")
        dc_lay.addWidget(self.lbl_daily_status_pill)

        def _make_daily_metric(val_color: str) -> tuple:
            box = QVBoxLayout()
            box.setSpacing(1)
            l_cap = QLabel()
            l_cap.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #64748B;")
            l_val = QLabel(_fmt_money_rtl(0.0, "DA"))
            l_val.setStyleSheet(f"font-size: 13.5px; font-weight: 800; color: {val_color};")
            box.addWidget(l_cap)
            box.addWidget(l_val)
            return box, l_cap, l_val

        m_open, self.lbl_cap_opening, self.lbl_val_opening = _make_daily_metric("#0F172A")
        m_avail, self.lbl_cap_available, self.lbl_val_available = _make_daily_metric("#047857")
        m_ht, self.lbl_cap_hand_transfer, self.lbl_val_hand_transfer = _make_daily_metric("#B45309")
        m_left, self.lbl_cap_left_in_caisse, self.lbl_val_left_in_caisse = _make_daily_metric("#0F766E")

        for idx_m, m_box in enumerate((m_open, m_avail, m_ht, m_left)):
            if idx_m > 0:
                sep = QFrame()
                sep.setFrameShape(QFrame.VLine)
                sep.setStyleSheet("color: #E2E8F0; background-color: #E2E8F0; max-width: 1px;")
                dc_lay.addWidget(sep)
            dc_lay.addLayout(m_box, 1)

        self.btn_caisse_history = QPushButton()
        self.btn_caisse_history.setObjectName("BtnDailyCaisseHistory")
        self.btn_caisse_history.setIcon(get_duotone_icon("statement", 14))
        self.btn_caisse_history.setIconSize(QSize(14, 14))
        self.btn_caisse_history.setCursor(Qt.PointingHandCursor)
        self.btn_caisse_history.setFixedHeight(36)
        self.btn_caisse_history.setStyleSheet("""
            QPushButton#BtnDailyCaisseHistory {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnDailyCaisseHistory:hover {
                background-color: #F1F5F9;
                border-color: #0F766E;
                color: #0F766E;
            }
        """)
        self.btn_caisse_history.clicked.connect(self._open_caisse_history_dialog)
        dc_lay.addWidget(self.btn_caisse_history)

        self.btn_caisse_cycle_action = QPushButton()
        self.btn_caisse_cycle_action.setObjectName("BtnDailyCaisseCycle")
        self.btn_caisse_cycle_action.setCursor(Qt.PointingHandCursor)
        self.btn_caisse_cycle_action.setFixedHeight(36)
        self.btn_caisse_cycle_action.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self.btn_caisse_cycle_action.setMinimumWidth(140)
        self.btn_caisse_cycle_action.clicked.connect(self._on_caisse_cycle_action_clicked)
        dc_lay.addWidget(self.btn_caisse_cycle_action)

        sp_lay.addWidget(self.daily_caisse_bar)
        if not self._embed_status_panel:
            sp_lay.addStretch(1)
        else:
            root.addWidget(self.caisse_status_panel)

        # 2. Main Bons Listing Card
        main_card = QFrame()
        main_card.setObjectName("CaisseRecentListCard")
        main_card.setStyleSheet("""
            QFrame#CaisseRecentListCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QFrame#CaisseRecentListCard QLabel { border: none; background: transparent; }
        """)
        c_lay = QVBoxLayout(main_card)
        c_lay.setContentsMargins(14, 12, 14, 10)
        c_lay.setSpacing(10)

        # 2a. Active Bon Type Section Banner + Show All Toggle + Primary Print/PDF/Products Actions
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(8)

        self.lbl_section_banner = QLabel()
        self.lbl_section_banner.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        hdr_row.addWidget(self.lbl_section_banner)

        self.btn_show_all_types = QPushButton()
        self.btn_show_all_types.setObjectName("BtnRecentShowAll")
        self.btn_show_all_types.setCheckable(True)
        self.btn_show_all_types.setChecked(True)
        self.btn_show_all_types.setCursor(Qt.PointingHandCursor)
        self.btn_show_all_types.setFixedHeight(30)
        self.btn_show_all_types.setStyleSheet("""
            QPushButton#BtnRecentShowAll {
                background-color: #F8FAFC;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 15px;
                padding: 0 12px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton#BtnRecentShowAll:checked {
                background-color: #0E7471;
                color: #FFFFFF;
                border-color: #0E7471;
            }
            QPushButton#BtnRecentShowAll:hover:!checked {
                background-color: #F1F5F9;
                border-color: #94A3B8;
            }
        """)
        self.btn_show_all_types.clicked.connect(lambda: self.select_bon_type("ALL"))
        self.btn_show_all_types.setVisible(False)
        hdr_row.addWidget(self.btn_show_all_types)

        hdr_row.addStretch(1)

        self.btn_view_items = QPushButton()
        self.btn_view_items.setObjectName("BtnRecentViewItems")
        self.btn_view_items.setIcon(get_duotone_icon("statement", 14))
        self.btn_view_items.setIconSize(QSize(14, 14))
        self.btn_view_items.setCursor(Qt.PointingHandCursor)
        self.btn_view_items.setFixedHeight(34)
        self.btn_view_items.setStyleSheet("""
            QPushButton#BtnRecentViewItems {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnRecentViewItems:hover:enabled {
                background-color: #F1F5F9;
                border-color: #0E7471;
                color: #0E7471;
            }
            QPushButton#BtnRecentViewItems:disabled {
                background-color: #F8FAFC;
                color: #94A3B8;
                border-color: #E2E8F0;
            }
        """)
        self.btn_driver_cash = QPushButton()
        self.btn_driver_cash.setObjectName("BtnCaisseDriverCash")
        self.btn_driver_cash.setIcon(get_duotone_icon("truck_delivery", 14))
        self.btn_driver_cash.setIconSize(QSize(14, 14))
        self.btn_driver_cash.setCursor(Qt.PointingHandCursor)
        self.btn_driver_cash.setFixedHeight(34)
        self.btn_driver_cash.setStyleSheet("""
            QPushButton#BtnCaisseDriverCash {
                background-color: #FFFBEB;
                color: #B45309;
                border: 1.5px solid #FCD34D;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnCaisseDriverCash:hover {
                background-color: #FEF3C7;
                border-color: #D97706;
            }
        """)
        self.btn_driver_cash.clicked.connect(self._open_driver_cash_dialog)
        hdr_row.addWidget(self.btn_driver_cash)

        self.btn_view_items.clicked.connect(self._on_view_selected_items)
        hdr_row.addWidget(self.btn_view_items)

        self.btn_save_pdf = QPushButton()
        self.btn_save_pdf.setObjectName("BtnRecentSavePdf")
        self.btn_save_pdf.setIcon(get_duotone_icon("pdf_doc", 14))
        self.btn_save_pdf.setIconSize(QSize(14, 14))
        self.btn_save_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_save_pdf.setFixedHeight(34)
        self.btn_save_pdf.setStyleSheet("""
            QPushButton#BtnRecentSavePdf {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnRecentSavePdf:hover:enabled {
                background-color: #F1F5F9;
                border-color: #0E7471;
                color: #0E7471;
            }
            QPushButton#BtnRecentSavePdf:disabled {
                background-color: #F8FAFC;
                color: #94A3B8;
                border-color: #E2E8F0;
            }
        """)
        self.btn_save_pdf.clicked.connect(self._on_save_selected_pdf)
        hdr_row.addWidget(self.btn_save_pdf)

        self.btn_print_selected = QPushButton()
        self.btn_print_selected.setObjectName("BtnRecentPrintPrimary")
        self.btn_print_selected.setIcon(get_duotone_icon("print_white", 14))
        self.btn_print_selected.setIconSize(QSize(14, 14))
        self.btn_print_selected.setCursor(Qt.PointingHandCursor)
        self.btn_print_selected.setFixedHeight(34)
        self.btn_print_selected.setStyleSheet("""
            QPushButton#BtnRecentPrintPrimary {
                background-color: #0E7471;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnRecentPrintPrimary:hover:enabled { background-color: #0A5C59; }
            QPushButton#BtnRecentPrintPrimary:pressed:enabled { background-color: #084846; }
            QPushButton#BtnRecentPrintPrimary:disabled {
                background-color: #E2E8F0;
                color: #94A3B8;
            }
        """)
        self.btn_print_selected.clicked.connect(self._on_print_selected)
        hdr_row.addWidget(self.btn_print_selected)

        c_lay.addLayout(hdr_row)

        # 2b. Pane-Scoped Search + Date Filter + Status Pills Toolbar (2 compact lines so search never collapses)
        search_row = QHBoxLayout()
        search_row.setSpacing(8)

        self.txt_search = QLineEdit()
        self.txt_search.setObjectName("RecentBonsSearchInput")
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.setFixedHeight(34)
        self.txt_search.setMinimumWidth(260)
        self.txt_search.setStyleSheet("""
            QLineEdit#RecentBonsSearchInput {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                color: #0F172A;
            }
            QLineEdit#RecentBonsSearchInput:focus {
                background-color: #FFFFFF;
                border: 1.5px solid #0E7471;
            }
        """)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(180)
        self._search_timer.timeout.connect(self._apply_filters)
        self.txt_search.textChanged.connect(self._search_timer.start)
        self.txt_search.returnPressed.connect(self._apply_filters)
        search_row.addWidget(self.txt_search, 1)

        # Date Filter (فلتر التاريخ)
        self.chk_date_filter = QCheckBox()
        self.chk_date_filter.setObjectName("RecentBonsDateFilterChk")
        self.chk_date_filter.setCursor(Qt.PointingHandCursor)
        self.chk_date_filter.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        self.chk_date_filter.toggled.connect(self._on_date_filter_toggled)
        search_row.addWidget(self.chk_date_filter)

        date_qss = """
            QDateEdit {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 6px;
                font-size: 11.5px;
                color: #0F172A;
                min-width: 102px;
            }
            QDateEdit:focus {
                background-color: #FFFFFF;
                border: 1.5px solid #0E7471;
            }
        """
        self.lbl_date_from = QLabel()
        self.lbl_date_from.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #64748B; border: none;")
        search_row.addWidget(self.lbl_date_from)

        _ltr_locale = QLocale(QLocale.English, QLocale.UnitedStates)
        self.date_from = QDateEdit()
        self.date_from.setObjectName("RecentBonsDateFrom")
        self.date_from.setCalendarPopup(True)
        self.date_from.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_from.setLocale(_ltr_locale)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        if self.date_from.lineEdit() is not None:
            self.date_from.lineEdit().setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            self.date_from.lineEdit().setAlignment(Qt.AlignCenter)
        self.date_from.setFixedHeight(32)
        self.date_from.setStyleSheet(date_qss)
        self.date_from.setDate(QDate.currentDate())
        self.date_from.dateChanged.connect(self._on_date_range_changed)
        search_row.addWidget(self.date_from)

        self.lbl_date_to = QLabel()
        self.lbl_date_to.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #64748B; border: none;")
        search_row.addWidget(self.lbl_date_to)

        self.date_to = QDateEdit()
        self.date_to.setObjectName("RecentBonsDateTo")
        self.date_to.setCalendarPopup(True)
        self.date_to.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_to.setLocale(_ltr_locale)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        if self.date_to.lineEdit() is not None:
            self.date_to.lineEdit().setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            self.date_to.lineEdit().setAlignment(Qt.AlignCenter)
        self.date_to.setFixedHeight(32)
        self.date_to.setStyleSheet(date_qss)
        self.date_to.setDate(QDate.currentDate())
        self.date_to.dateChanged.connect(self._on_date_range_changed)
        search_row.addWidget(self.date_to)
        c_lay.addLayout(search_row)

        tb_row = QHBoxLayout()
        tb_row.setSpacing(6)

        self._status_group = QButtonGroup(self)
        self._status_group.setExclusive(True)
        self._status_btns: Dict[str, QPushButton] = {}
        for idx, st_key in enumerate(("ALL", "PENDING", "SURPLUS", "DONE")):
            btn = QPushButton()
            btn.setObjectName("RecentStatusPill")
            btn.setCheckable(True)
            btn.setChecked(st_key == "ALL")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(32)
            btn.setProperty("status_key", st_key)
            btn.setStyleSheet("""
                QPushButton#RecentStatusPill {
                    background-color: #F8FAFC;
                    color: #475569;
                    border: 1px solid #CBD5E1;
                    border-radius: 16px;
                    padding: 0 12px;
                    font-size: 11.5px;
                    font-weight: 600;
                }
                QPushButton#RecentStatusPill:hover:!checked {
                    background-color: #F1F5F9;
                    color: #0F172A;
                }
                QPushButton#RecentStatusPill:checked {
                    background-color: #0F172A;
                    color: #FFFFFF;
                    border-color: #0F172A;
                }
            """)
            self._status_group.addButton(btn, idx)
            self._status_btns[st_key] = btn
            tb_row.addWidget(btn)
        self._status_group.buttonClicked.connect(self._on_status_pill_clicked)
        tb_row.addStretch(1)

        c_lay.addLayout(tb_row)

        # 2b-bis. Bon Type Filter Pills (ALL / PC / PL / V / CR)
        type_row = QHBoxLayout()
        type_row.setContentsMargins(0, 0, 0, 0)
        type_row.setSpacing(6)
        self.lbl_type_filter = QLabel(tr("desks.caisse.unified.lbl_bon_type"))
        self.lbl_type_filter.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #475569; border: none;")
        type_row.addWidget(self.lbl_type_filter)

        self._type_filter_group = QButtonGroup(self)
        self._type_filter_group.setExclusive(True)
        self._type_filter_btns: Dict[str, QPushButton] = {}
        for idx, t_key in enumerate(("ALL",) + BON_TYPE_ORDER):
            t_btn = QPushButton()
            t_btn.setObjectName(f"RecentTypePill_{t_key}")
            t_btn.setCheckable(True)
            t_btn.setChecked(t_key == "ALL")
            t_btn.setCursor(Qt.PointingHandCursor)
            t_btn.setFixedHeight(28)
            t_btn.setProperty("bond_type_key", t_key)
            if t_key in BON_TYPE_THEME:
                th = BON_TYPE_THEME[t_key]
                t_btn.setToolTip(tr(th["title_key"]))
                t_btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: #FFFFFF;
                        color: {th['pill_fg']};
                        border: 1px solid {th['pill_bc']};
                        border-radius: 14px;
                        padding: 0 12px;
                        font-size: 11.5px;
                        font-weight: 800;
                    }}
                    QPushButton:hover:!checked {{
                        background-color: {th['bg']};
                    }}
                    QPushButton:checked {{
                        background-color: {th['accent']};
                        color: #FFFFFF;
                        border-color: {th['accent']};
                    }}
                """)
            else:
                t_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #F8FAFC;
                        color: #475569;
                        border: 1px solid #CBD5E1;
                        border-radius: 14px;
                        padding: 0 12px;
                        font-size: 11.5px;
                        font-weight: 700;
                    }
                    QPushButton:hover:!checked {
                        background-color: #F1F5F9;
                        color: #0F172A;
                    }
                    QPushButton:checked {
                        background-color: #0E7471;
                        color: #FFFFFF;
                        border-color: #0E7471;
                    }
                """)
            self._type_filter_group.addButton(t_btn, idx)
            self._type_filter_btns[t_key] = t_btn
            type_row.addWidget(t_btn)
        self._type_filter_group.buttonClicked.connect(lambda b: self.select_bon_type(str(b.property("bond_type_key") or "ALL")))

        # Direction separator + Sortie / Entrée quick filter pills
        sep_dir = QFrame()
        sep_dir.setFrameShape(QFrame.VLine)
        sep_dir.setFixedHeight(18)
        sep_dir.setStyleSheet("color: #CBD5E1; background-color: #CBD5E1; margin: 0 4px;")
        type_row.addWidget(sep_dir)

        self.btn_dir_sortie = QPushButton()
        self.btn_dir_sortie.setObjectName("BtnRecentDirSortie")
        self.btn_dir_sortie.setIcon(get_duotone_icon("truck_delivery", 14))
        self.btn_dir_sortie.setIconSize(QSize(14, 14))
        self.btn_dir_sortie.setCheckable(True)
        self.btn_dir_sortie.setCursor(Qt.PointingHandCursor)
        self.btn_dir_sortie.setFixedHeight(28)
        self.btn_dir_sortie.setStyleSheet("""
            QPushButton#BtnRecentDirSortie {
                background-color: #FFFFFF; color: #0F766E;
                border: 1.5px solid #5EEAD4; border-radius: 14px;
                padding: 0 12px; font-size: 11.5px; font-weight: 800;
            }
            QPushButton#BtnRecentDirSortie:hover:!checked { background-color: #F0FDFA; }
            QPushButton#BtnRecentDirSortie:checked { background-color: #0F766E; color: #FFFFFF; border-color: #0F766E; }
        """)
        self.btn_dir_sortie.clicked.connect(lambda: self._on_dir_filter_clicked("SORTIE"))
        type_row.addWidget(self.btn_dir_sortie)

        self.btn_dir_entree = QPushButton()
        self.btn_dir_entree.setObjectName("BtnRecentDirEntree")
        self.btn_dir_entree.setIcon(get_duotone_icon("procurement", 14))
        self.btn_dir_entree.setIconSize(QSize(14, 14))
        self.btn_dir_entree.setCheckable(True)
        self.btn_dir_entree.setCursor(Qt.PointingHandCursor)
        self.btn_dir_entree.setFixedHeight(28)
        self.btn_dir_entree.setStyleSheet("""
            QPushButton#BtnRecentDirEntree {
                background-color: #FFFFFF; color: #0369A1;
                border: 1.5px solid #7DD3FC; border-radius: 14px;
                padding: 0 12px; font-size: 11.5px; font-weight: 800;
            }
            QPushButton#BtnRecentDirEntree:hover:!checked { background-color: #E0F2FE; }
            QPushButton#BtnRecentDirEntree:checked { background-color: #0284C7; color: #FFFFFF; border-color: #0284C7; }
        """)
        self.btn_dir_entree.clicked.connect(lambda: self._on_dir_filter_clicked("ENTREE"))
        type_row.addWidget(self.btn_dir_entree)

        type_row.addStretch(1)
        c_lay.addLayout(type_row)

        # 2c. Full-Width Recent Bons Table + Empty State Stack
        self.table_stack = QStackedWidget()

        self.table = QTableWidget(0, 10)
        self.table.setObjectName("CaisseRecentBonsTable")
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.horizontalHeader().setFixedHeight(36)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setShowGrid(False)
        self.table.setItemDelegate(_RecentTextDelegate(self.table))
        badge_del = _RecentBadgeDelegate(self.table)
        self.table.setItemDelegateForColumn(1, badge_del)
        self.table.setItemDelegateForColumn(3, badge_del)
        self.table.setItemDelegateForColumn(8, badge_del)
        self.table.setStyleSheet("""
            QTableWidget#CaisseRecentBonsTable {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
                font-size: 11.5px;
                color: #0F172A;
                selection-background-color: #F0FDFA;
                selection-color: #0F172A;
                alternate-background-color: #F8FAFC;
            }
            QTableWidget#CaisseRecentBonsTable::item {
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }
            QTableWidget#CaisseRecentBonsTable::item:selected {
                background-color: #F0FDFA;
                color: #0F172A;
            }
            QTableWidget#CaisseRecentBonsTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #475569;
                font-weight: 800;
                font-size: 11px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #F1F5F9;
                padding: 3px 4px;
            }
        """)
        hh = self.table.horizontalHeader()
        hh.setMinimumSectionSize(40)
        hh.setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.setColumnWidth(0, 100)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(9, QHeaderView.Fixed)
        self.table.setColumnWidth(9, 88)

        self.table.itemSelectionChanged.connect(self._sync_toolbar_selection_state)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self._open_unified_card_selected())

        # Empty State
        self.empty_box = QFrame()
        self.empty_box.setObjectName("RecentBonsEmptyBox")
        self.empty_box.setStyleSheet("""
            QFrame#RecentBonsEmptyBox {
                background-color: #F8FAFC;
                border: 1px dashed #CBD5E1;
                border-radius: 8px;
            }
            QFrame#RecentBonsEmptyBox QLabel { border: none; background: transparent; }
        """)
        e_lay = QVBoxLayout(self.empty_box)
        e_lay.setAlignment(Qt.AlignCenter)
        e_lay.setSpacing(6)
        self.lbl_empty_title = QLabel()
        self.lbl_empty_title.setAlignment(Qt.AlignCenter)
        self.lbl_empty_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #334155;")
        self.lbl_empty_sub = QLabel()
        self.lbl_empty_sub.setAlignment(Qt.AlignCenter)
        self.lbl_empty_sub.setStyleSheet("font-size: 12px; color: #64748B;")
        self.btn_empty_reset = QPushButton()
        self.btn_empty_reset.setObjectName("BtnRecentEmptyReset")
        self.btn_empty_reset.setCursor(Qt.PointingHandCursor)
        self.btn_empty_reset.setFixedHeight(32)
        self.btn_empty_reset.setStyleSheet("""
            QPushButton#BtnRecentEmptyReset {
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1px solid #0E7471;
                border-radius: 6px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 700;
                margin-top: 6px;
            }
            QPushButton#BtnRecentEmptyReset:hover { background-color: #F0FDFA; }
        """)
        self.btn_empty_reset.clicked.connect(self._reset_filters)
        e_lay.addWidget(self.lbl_empty_title)
        e_lay.addWidget(self.lbl_empty_sub)
        e_lay.addWidget(self.btn_empty_reset, 0, Qt.AlignCenter)

        self.table_stack.addWidget(self.table)
        self.table_stack.addWidget(self.empty_box)
        c_lay.addWidget(self.table_stack, 1)

        self.lbl_footer = QLabel()
        self.lbl_footer.setStyleSheet("font-size: 11.5px; color: #64748B; font-weight: 600;")
        c_lay.addWidget(self.lbl_footer)

        root.addWidget(main_card, 1)
        self._sync_toolbar_selection_state()
