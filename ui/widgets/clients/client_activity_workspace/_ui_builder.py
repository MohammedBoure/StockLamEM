# -*- coding: utf-8 -*-
"""Core layout, cards, pills, table styling, and empty-state builders for ClientActivityWorkspace."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QVBoxLayout,
)

from ui.icons import get_duotone_icon
from ._delegates import _ActivityTextDelegate


class _ActivityUIBuilderMixin:
    """Builds header, KPI row, section switcher, and shared widget factories."""

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # 1. Top Client Context Header Card
        self.header_card = QFrame()
        self.header_card.setObjectName("ClientActivityHeader")
        self.header_card.setStyleSheet("""
            QFrame#ClientActivityHeader {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientActivityHeader QLabel {
                border: none;
                background: transparent;
            }
        """)
        h_lay = QHBoxLayout(self.header_card)
        h_lay.setContentsMargins(14, 10, 14, 10)
        h_lay.setSpacing(10)

        self.cbo_client = QComboBox()
        self.cbo_client.setObjectName("ActivityClientCombo")
        self.cbo_client.setEditable(True)
        self.cbo_client.setFixedHeight(36)
        self.cbo_client.setMinimumWidth(260)
        self.cbo_client.setMaximumWidth(360)
        self.cbo_client.setStyleSheet("""
            QComboBox#ActivityClientCombo {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12.5px;
                font-weight: 700;
                color: #0F172A;
            }
            QComboBox#ActivityClientCombo:hover { border-color: #0E7471; }
            QComboBox#ActivityClientCombo:focus { border: 1.5px solid #0E7471; background-color: #FFFFFF; }
        """)
        self.cbo_client.currentIndexChanged.connect(self._on_client_combo_changed)
        h_lay.addWidget(self.cbo_client)

        self.lbl_client_meta = QLabel()
        self.lbl_client_meta.setStyleSheet("font-size: 12px; color: #475569; font-weight: 600;")
        self.lbl_client_meta.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        h_lay.addWidget(self.lbl_client_meta, 1)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("BtnActivityRefresh")
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 14))
        self.btn_refresh.setIconSize(QSize(14, 14))
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(36)
        self.btn_refresh.setStyleSheet("""
            QPushButton#BtnActivityRefresh {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnActivityRefresh:hover {
                background-color: #F1F5F9;
                border-color: #0E7471;
                color: #0E7471;
            }
            QPushButton#BtnActivityRefresh:pressed { background-color: #E2E8F0; }
        """)
        self.btn_refresh.clicked.connect(self.refresh_data)
        h_lay.addWidget(self.btn_refresh)

        root.addWidget(self.header_card)

        # 2. KPI Summary Cards Row (4 balanced cards)
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.card_active = self._make_kpi_card("#0F766E")
        self.card_billed = self._make_kpi_card("#0284C7")
        self.card_paid = self._make_kpi_card("#16A34A")
        self.card_remaining = self._make_kpi_card("#DC2626")
        for c in (self.card_active, self.card_billed, self.card_paid, self.card_remaining):
            kpi_row.addWidget(c, 1)
        root.addLayout(kpi_row)

        # 3. Clean Segmented Section Switcher (Bons & Products | Complete Payments)
        seg_row = QHBoxLayout()
        seg_row.setSpacing(8)
        seg_track = QFrame()
        seg_track.setObjectName("ActivitySegTrack")
        seg_track.setStyleSheet("""
            QFrame#ActivitySegTrack {
                background-color: #F1F5F9;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
        """)
        seg_lay = QHBoxLayout(seg_track)
        seg_lay.setContentsMargins(4, 4, 4, 4)
        seg_lay.setSpacing(4)

        self._seg_group = QButtonGroup(self)
        self._seg_group.setExclusive(True)

        self.btn_seg_bons = self._make_seg_button("ActivitySegBtn", True)
        self.btn_seg_bons.setIcon(get_duotone_icon("statement", 14))
        self.btn_seg_bons.setIconSize(QSize(14, 14))
        self.btn_seg_payments = self._make_seg_button("ActivitySegBtn", False)
        self.btn_seg_payments.setIcon(get_duotone_icon("kpi_wallet", 14))
        self.btn_seg_payments.setIconSize(QSize(14, 14))

        self._seg_group.addButton(self.btn_seg_bons, 0)
        self._seg_group.addButton(self.btn_seg_payments, 1)
        self._seg_group.idClicked.connect(self._on_section_switched)

        seg_lay.addWidget(self.btn_seg_bons)
        seg_lay.addWidget(self.btn_seg_payments)

        seg_row.addWidget(seg_track)
        seg_row.addStretch(1)
        root.addLayout(seg_row)

        # 4. Main Content Stack (0 = Bons & Products Master-Detail, 1 = Complete Payments)
        self.section_stack = QStackedWidget()
        self.bons_page = self._build_bons_page()
        self.payments_page = self._build_payments_page()
        self.section_stack.addWidget(self.bons_page)
        self.section_stack.addWidget(self.payments_page)
        root.addWidget(self.section_stack, 1)

    def _make_kpi_card(self, accent_color: str) -> QFrame:
        card = QFrame()
        card.setObjectName("ClientActivityKpi")
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        card.setStyleSheet("""
            QFrame#ClientActivityKpi {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientActivityKpi QLabel {
                border: none;
                background: transparent;
            }
        """)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)

        lbl_title = QLabel()
        lbl_title.setObjectName("kpi_title")
        lbl_title.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B;")

        lbl_val = QLabel("0")
        lbl_val.setObjectName("kpi_val")
        lbl_val.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {accent_color};")

        lbl_sub = QLabel("")
        lbl_sub.setObjectName("kpi_sub")
        lbl_sub.setStyleSheet("font-size: 11px; font-weight: 500; color: #64748B;")

        lay.addWidget(lbl_title)
        lay.addWidget(lbl_val)
        lay.addWidget(lbl_sub)
        return card

    def _make_seg_button(self, obj_name: str, checked: bool) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName(obj_name)
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(34)
        btn.setStyleSheet(f"""
            QPushButton#{obj_name} {{
                background-color: transparent;
                color: #475569;
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#{obj_name}:hover:!checked {{
                background-color: #E2E8F0;
                color: #1E293B;
            }}
            QPushButton#{obj_name}:checked {{
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1px solid #CBD5E1;
            }}
        """)
        return btn

    def _make_filter_pill(self, obj_name: str, checked: bool = False) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName(obj_name)
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(32)
        btn.setStyleSheet(f"""
            QPushButton#{obj_name} {{
                background-color: #F8FAFC;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 16px;
                padding: 0 12px;
                font-size: 11.5px;
                font-weight: 600;
            }}
            QPushButton#{obj_name}:hover:!checked {{
                background-color: #F1F5F9;
                border-color: #94A3B8;
                color: #0F172A;
            }}
            QPushButton#{obj_name}:checked {{
                background-color: #0E7471;
                color: #FFFFFF;
                border-color: #0E7471;
            }}
        """)
        return btn

    def _style_data_table(self, table: QTableWidget, obj_name: str, row_height: int = 42) -> None:
        table.setObjectName(obj_name)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(row_height)
        table.setShowGrid(False)
        table.setItemDelegate(_ActivityTextDelegate(table))
        table.setStyleSheet(f"""
            QTableWidget#{obj_name} {{
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                font-size: 12px;
                color: #1E293B;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
                alternate-background-color: #F8FAFC;
            }}
            QTableWidget#{obj_name}::item {{
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }}
            QTableWidget#{obj_name}::item:selected {{
                background-color: #E6F4F1;
                color: #0F172A;
            }}
            QTableWidget#{obj_name} QHeaderView::section {{
                background-color: #F8FAFC;
                color: #334155;
                font-weight: 700;
                font-size: 11.5px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #E2E8F0;
                padding: 7px 10px;
            }}
        """)

    def _make_empty_state(self, btn_reset_slot=None) -> QFrame:
        box = QFrame()
        box.setObjectName("ActivityEmptyBox")
        box.setStyleSheet("""
            QFrame#ActivityEmptyBox {
                background-color: #FFFFFF;
                border: 1px dashed #CBD5E1;
                border-radius: 8px;
            }
            QFrame#ActivityEmptyBox QLabel {
                border: none;
                background: transparent;
            }
        """)
        lay = QVBoxLayout(box)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(6)
        lay.setContentsMargins(24, 24, 24, 24)

        lbl_title = QLabel()
        lbl_title.setObjectName("empty_title")
        lbl_title.setAlignment(Qt.AlignCenter)
        lbl_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #334155;")

        lbl_sub = QLabel()
        lbl_sub.setObjectName("empty_sub")
        lbl_sub.setAlignment(Qt.AlignCenter)
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("font-size: 12px; color: #64748B;")

        lay.addWidget(lbl_title)
        lay.addWidget(lbl_sub)

        if btn_reset_slot is not None:
            btn_reset = QPushButton()
            btn_reset.setObjectName("empty_reset_btn")
            btn_reset.setCursor(Qt.PointingHandCursor)
            btn_reset.setFixedHeight(32)
            btn_reset.setStyleSheet("""
                QPushButton#empty_reset_btn {
                    background-color: #FFFFFF;
                    color: #0E7471;
                    border: 1px solid #0E7471;
                    border-radius: 6px;
                    padding: 0 14px;
                    font-size: 12px;
                    font-weight: 700;
                    margin-top: 6px;
                }
                QPushButton#empty_reset_btn:hover { background-color: #F0FDFA; }
            """)
            btn_reset.clicked.connect(btn_reset_slot)
            lay.addWidget(btn_reset, 0, Qt.AlignCenter)

        return box
