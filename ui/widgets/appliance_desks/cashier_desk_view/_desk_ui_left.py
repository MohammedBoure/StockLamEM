# -*- coding: utf-8 -*-
"""Mode header toolbar and left queue panel builder mixin for CashierDeskWidget."""

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QScroller, QSplitter, QStackedWidget, QTableWidget,
    QVBoxLayout,
)

from i18n import tr
from ui.async_loader import run_async
from ui.icons import get_colored_tile_icon, get_duotone_icon
from ui.widgets.flow_layout import FlowLayout
from .._theme import (
    BORDER_CONTROL, BORDER_SUBTLE, BUREAUX_TABLE_QSS, CANVAS_BG, CARD_BG,
    CHECKBOX_QSS, DANGER_OUTLINE_QSS, INPUT_QSS, SECONDARY_OUTLINE_QSS,
    SLATE_OUTLINE_QSS, SPLITTER_QSS, SUBTLE_BG, TEXT_BODY, TEXT_PRIMARY,
)
from ..caisse_recent_bons_hub import CaisseRecentBonsHub


class _DeskLeftUiMixin:
    """Builds the top mode bar, left queue panel, and assembles the main stack."""

    def _init_ui(self) -> None:
        self.setObjectName("CashierDeskRoot")
        self.setStyleSheet(
            f"QWidget#CashierDeskRoot {{ background-color: {CANVAS_BG}; }}\n{CHECKBOX_QSS}"
        )

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(6, 4, 6, 6)
        root_layout.setSpacing(6)

        # Top Mode Switcher Row 1: Encaissement | Bons récents | Caisse + Dépôt Client
        mode_top_wrap = QVBoxLayout()
        mode_top_wrap.setContentsMargins(0, 0, 0, 0)
        mode_top_wrap.setSpacing(4)

        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(2, 0, 2, 0)
        mode_row.setSpacing(6)

        mode_track = QFrame()
        mode_track.setObjectName("CaisseModeTrack")
        mode_track.setStyleSheet("""
            QFrame#CaisseModeTrack {
                background-color: #F1F5F9;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
        """)
        mt_lay = QHBoxLayout(mode_track)
        mt_lay.setContentsMargins(3, 2, 3, 2)
        mt_lay.setSpacing(4)

        self._caisse_mode_group = QButtonGroup(self)
        self._caisse_mode_group.setExclusive(True)

        self.btn_mode_queue = QPushButton()
        self.btn_mode_queue.setObjectName("CaisseModeBtn")
        self.btn_mode_queue.setIcon(get_colored_tile_icon("payment_white", bg_hex="#059669", size=64, fg_hex="#FFFFFF"))
        self.btn_mode_queue.setIconSize(QSize(18, 18))
        self.btn_mode_queue.setCheckable(True)
        self.btn_mode_queue.setChecked(True)
        self.btn_mode_queue.setCursor(Qt.PointingHandCursor)
        self.btn_mode_queue.setFixedHeight(30)
        self.btn_mode_queue.setStyleSheet(
            "QPushButton#CaisseModeBtn { background:transparent; color:#334155; border:1.5px solid transparent; "
            "border-radius:6px; padding:0 10px; font-size:12px; font-weight:800; }"
            "QPushButton#CaisseModeBtn:hover:!checked { background:#ECFDF5; color:#047857; border-color:#A7F3D0; }"
            "QPushButton#CaisseModeBtn:checked { background:#FFFFFF; color:#047857; border:1.5px solid #059669; }"
        )

        self.btn_mode_recent = QPushButton()
        self.btn_mode_recent.setObjectName("CaisseModeBtn")
        self.btn_mode_recent.setIcon(get_colored_tile_icon("print", bg_hex="#2563EB", size=64, fg_hex="#FFFFFF"))
        self.btn_mode_recent.setIconSize(QSize(18, 18))
        self.btn_mode_recent.setCheckable(True)
        self.btn_mode_recent.setCursor(Qt.PointingHandCursor)
        self.btn_mode_recent.setFixedHeight(30)
        self.btn_mode_recent.setStyleSheet(
            "QPushButton#CaisseModeBtn { background:transparent; color:#334155; border:1.5px solid transparent; "
            "border-radius:6px; padding:0 10px; font-size:12px; font-weight:800; }"
            "QPushButton#CaisseModeBtn:hover:!checked { background:#EFF6FF; color:#1D4ED8; border-color:#BFDBFE; }"
            "QPushButton#CaisseModeBtn:checked { background:#FFFFFF; color:#1D4ED8; border:1.5px solid #2563EB; }"
        )

        self.btn_mode_caisse_status = QPushButton()
        self.btn_mode_caisse_status.setObjectName("CaisseModeBtn")
        self.btn_mode_caisse_status.setIcon(get_colored_tile_icon("kpi_wallet", bg_hex="#7C3AED", size=64, fg_hex="#FFFFFF"))
        self.btn_mode_caisse_status.setIconSize(QSize(18, 18))
        self.btn_mode_caisse_status.setCheckable(True)
        self.btn_mode_caisse_status.setCursor(Qt.PointingHandCursor)
        self.btn_mode_caisse_status.setFixedHeight(30)
        self.btn_mode_caisse_status.setStyleSheet(
            "QPushButton#CaisseModeBtn { background:transparent; color:#334155; border:1.5px solid transparent; "
            "border-radius:6px; padding:0 10px; font-size:12px; font-weight:800; }"
            "QPushButton#CaisseModeBtn:hover:!checked { background:#F5F3FF; color:#6D28D9; border-color:#DDD6FE; }"
            "QPushButton#CaisseModeBtn:checked { background:#FFFFFF; color:#6D28D9; border:1.5px solid #7C3AED; }"
        )

        self._caisse_mode_group.addButton(self.btn_mode_queue, 0)
        self._caisse_mode_group.addButton(self.btn_mode_recent, 1)
        self._caisse_mode_group.addButton(self.btn_mode_caisse_status, 2)
        self._caisse_mode_group.idClicked.connect(self._on_caisse_mode_changed)

        mt_lay.addWidget(self.btn_mode_queue)
        mt_lay.addWidget(self.btn_mode_recent)
        mt_lay.addWidget(self.btn_mode_caisse_status)
        mode_row.addWidget(mode_track)
        mode_row.addStretch(1)

        # Row 2: Compact bilingual action toolbar (never crushes the mode tabs on 1366x705 / 1024x768)
        actions_row = FlowLayout(margin=2, h_spacing=6, v_spacing=4)

        self.btn_route_planner_caisse = QPushButton(tr("desks.caisse.desk.btn_route_planner"))
        self.btn_route_planner_caisse.setObjectName("BtnCaisseRoutePlanner")
        self.btn_route_planner_caisse.setCursor(Qt.PointingHandCursor)
        self.btn_route_planner_caisse.setFixedHeight(28)
        self.btn_route_planner_caisse.setStyleSheet("""
            QPushButton#BtnCaisseRoutePlanner {
                background-color: #F0FDFA;
                color: #0F766E;
                border: 1px solid #5EEAD4;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
                font-weight: 800;
            }
            QPushButton#BtnCaisseRoutePlanner:hover {
                background-color: #CCFBF1;
                border-color: #0F766E;
            }
        """)
        self.btn_route_planner_caisse.clicked.connect(self._open_route_planner_from_caisse)
        actions_row.addWidget(self.btn_route_planner_caisse)

        _cur_role = str(
            ((getattr(self.data_manager, "current_user", None) or {}).get("Role"))
            or ((getattr(self, "current_user", None) or {}).get("Role"))
            or ""
        ).strip().lower()

        self.btn_warehouse_tasks_caisse = QPushButton(
            tr("desks.caisse.desk.btn_warehouse_tasks"),
            self,
        )
        self.btn_warehouse_tasks_caisse.setCursor(Qt.PointingHandCursor)
        self.btn_warehouse_tasks_caisse.setFixedHeight(28)
        self.btn_warehouse_tasks_caisse.setStyleSheet("""
            QPushButton {
                background-color: #FFFBEB;
                color: #92400E;
                border: 1px solid #FCD34D;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
                font-weight: 800;
            }
            QPushButton:hover { background-color: #FEF3C7; }
        """)
        self.btn_warehouse_tasks_caisse.clicked.connect(self._open_warehouse_tasks_from_caisse)
        actions_row.addWidget(self.btn_warehouse_tasks_caisse)
        self.btn_warehouse_tasks_caisse.setVisible(
            _cur_role in ("admin", "superadmin", "administrator", "manager", "")
        )

        self.btn_wh_slip_caisse = QPushButton(
            tr("desks.caisse.desk.btn_wh_slip"),
            self,
        )
        self.btn_wh_slip_caisse.setCursor(Qt.PointingHandCursor)
        self.btn_wh_slip_caisse.setFixedHeight(28)
        self.btn_wh_slip_caisse.setToolTip(tr("desks.caisse.desk.btn_wh_slip_tip"))
        self.btn_wh_slip_caisse.setStyleSheet("""
            QPushButton {
                background-color: #EFF6FF;
                color: #1D4ED8;
                border: 1px solid #93C5FD;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
                font-weight: 800;
            }
            QPushButton:hover { background-color: #DBEAFE; }
        """)
        def _apply_wh_slip_badge_ui(cnt):
            if cnt is None:
                self.btn_wh_slip_caisse.setText(tr("desks.caisse.desk.btn_wh_slip"))
                return
            self._wh_slip_pending_count = int(cnt)
            if self._wh_slip_pending_count > 0:
                self.btn_wh_slip_caisse.setText(
                    tr("desks.caisse.desk.wh_slip_pending", count=self._wh_slip_pending_count)
                )
                self.btn_wh_slip_caisse.setStyleSheet("""
                    QPushButton {
                        background-color: #FEE2E2;
                        color: #991B1B;
                        border: 1px solid #F87171;
                        border-radius: 6px;
                        padding: 0 10px;
                        font-size: 11.5px;
                        font-weight: 800;
                    }
                    QPushButton:hover { background-color: #FECACA; }
                """)
            else:
                self.btn_wh_slip_caisse.setText(tr("desks.caisse.desk.wh_slip_ok"))
                self.btn_wh_slip_caisse.setStyleSheet("""
                    QPushButton {
                        background-color: #DCFCE7;
                        color: #065F46;
                        border: 1px solid #4ADE80;
                        border-radius: 6px;
                        padding: 0 10px;
                        font-size: 11.5px;
                        font-weight: 800;
                    }
                    QPushButton:hover { background-color: #BBF7D0; }
                """)

        self._apply_wh_slip_badge_ui = _apply_wh_slip_badge_ui

        def _refresh_wh_slip_badge(force: bool = False):
            if not force and not self.isVisible():
                return
            db_obj = getattr(self.data_manager, "db", None) if self.data_manager else None
            if db_obj is None:
                return

            def _fetch_cnt():
                try:
                    from database.warehouse_slip_manager import count_pending_slips
                    return int(count_pending_slips(db=db_obj) or 0)
                except Exception:
                    return None

            run_async(self, "caisse_wh_slip_badge", _fetch_cnt, _apply_wh_slip_badge_ui)

        self._refresh_wh_slip_badge = _refresh_wh_slip_badge

        def _open_wh_slip_from_caisse():
            from ui.widgets.appliance_desks.warehouse_slip_dialog import WarehouseSlipDialog
            uid = getattr(self.data_manager, "current_user_id", None) if self.data_manager else None
            dlg = WarehouseSlipDialog(parent=self, data_manager=self.data_manager, user_id=uid)
            dlg.exec()
            _refresh_wh_slip_badge(force=True)
        self.btn_wh_slip_caisse.clicked.connect(_open_wh_slip_from_caisse)
        self._wh_slip_badge_timer = QTimer(self)
        self._wh_slip_badge_timer.setInterval(10000)
        self._wh_slip_badge_timer.timeout.connect(_refresh_wh_slip_badge)
        self._wh_slip_badge_timer.start()
        actions_row.addWidget(self.btn_wh_slip_caisse)

        self.btn_admin_drivers_map_caisse = QPushButton(
            tr("desks.caisse.desk.btn_drivers_map"),
            self,
        )
        self.btn_admin_drivers_map_caisse.setCursor(Qt.PointingHandCursor)
        self.btn_admin_drivers_map_caisse.setFixedHeight(28)
        self.btn_admin_drivers_map_caisse.setStyleSheet("""
            QPushButton {
                background-color: #ECFDF5;
                color: #065F46;
                border: 1px solid #6EE7B7;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
                font-weight: 800;
            }
            QPushButton:hover { background-color: #D1FAE5; }
        """)
        self.btn_admin_drivers_map_caisse.clicked.connect(self._open_admin_drivers_map_from_caisse)
        actions_row.addWidget(self.btn_admin_drivers_map_caisse)
        self.btn_admin_drivers_map_caisse.setVisible(
            _cur_role in ("admin", "superadmin", "administrator", "")
        )

        self.btn_new_wallet_versement = QPushButton()
        self.btn_new_wallet_versement.setObjectName("BtnNewWalletVersement")
        self.btn_new_wallet_versement.setIcon(get_duotone_icon("kpi_wallet", 14))
        self.btn_new_wallet_versement.setIconSize(QSize(14, 14))
        self.btn_new_wallet_versement.setCursor(Qt.PointingHandCursor)
        self.btn_new_wallet_versement.setFixedHeight(30)
        self.btn_new_wallet_versement.setStyleSheet("""
            QPushButton#BtnNewWalletVersement {
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1.5px solid #0E7471;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnNewWalletVersement:hover {
                background-color: #E6F4F1;
            }
            QPushButton#BtnNewWalletVersement:pressed {
                background-color: #CCFBF1;
            }
        """)
        self.btn_new_wallet_versement.clicked.connect(self._open_versement_dialog)
        mode_row.addWidget(self.btn_new_wallet_versement)

        self.btn_cheques_tracker = QPushButton("💳 الشيكات / Chèques")
        self.btn_cheques_tracker.setObjectName("BtnChequesTracker")
        self.btn_cheques_tracker.setCursor(Qt.PointingHandCursor)
        self.btn_cheques_tracker.setFixedHeight(34)
        self.btn_cheques_tracker.setStyleSheet("""
            QPushButton#BtnChequesTracker {
                background-color: #FFFFFF;
                color: #1E40AF;
                border: 1.5px solid #93C5FD;
                border-radius: 7px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnChequesTracker:hover {
                background-color: #EFF6FF;
            }
            QPushButton#BtnChequesTracker:pressed {
                background-color: #DBEAFE;
            }
        """)
        self.btn_cheques_tracker.clicked.connect(self._open_cheques_dialog)
        mode_row.addWidget(self.btn_cheques_tracker)
        if hasattr(self, "_refresh_cheques_due_badge"):
            self._refresh_cheques_due_badge()

        from PySide6.QtWidgets import QWidget as _QW
        self.caisse_queue_actions_bar = _QW(self)
        self.caisse_queue_actions_bar.setLayout(actions_row)
        mode_top_wrap.addLayout(mode_row)
        mode_top_wrap.addWidget(self.caisse_queue_actions_bar)
        root_layout.addLayout(mode_top_wrap)

        self.main_stack = QStackedWidget()

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setObjectName("CaisseMainSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStyleSheet(SPLITTER_QSS)


        left_panel = self._build_queue_panel()
        right_panel = self._build_settlement_panel()

        self.splitter.addWidget(left_panel)
        self.splitter.addWidget(right_panel)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self._restore_caisse_splitter()
        self.splitter.splitterMoved.connect(self._save_caisse_splitter)

        self.main_stack.addWidget(self.splitter)
        from PySide6.QtWidgets import QWidget as _QW2
        self._recent_bons_placeholder = _QW2(self)
        self._caisse_status_placeholder = _QW2(self)
        self.main_stack.addWidget(self._recent_bons_placeholder)
        self.main_stack.addWidget(self._caisse_status_placeholder)
        root_layout.addWidget(self.main_stack, 1)

    def _build_queue_panel(self) -> QFrame:
        left_panel = QFrame()
        left_panel.setObjectName("CaisseQueuePanel")
        left_panel.setMinimumWidth(300)
        left_panel.setStyleSheet(f"""
            QFrame#CaisseQueuePanel {{
                background-color: {CARD_BG};
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }}
            QFrame#CaisseQueuePanel QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        l_layout = QVBoxLayout(left_panel)
        l_layout.setContentsMargins(10, 8, 10, 8)
        l_layout.setSpacing(6)

        # 1a. Header Row
        top_q = QHBoxLayout()
        top_q.setSpacing(6)
        q_icon = QLabel()
        q_icon.setPixmap(get_duotone_icon("payment", 16).pixmap(16, 16))
        top_q.addWidget(q_icon)

        self.lbl_q = QLabel()
        self.lbl_q.setStyleSheet(f"font-size: 14.5px; font-weight: 800; color: {TEXT_PRIMARY};")
        top_q.addWidget(self.lbl_q)

        self.lbl_queue_summary = QLabel()
        self.lbl_queue_summary.setStyleSheet(f"""
            background-color: {SUBTLE_BG};
            color: {TEXT_BODY};
            border: 1px solid {BORDER_SUBTLE};
            border-radius: 10px;
            padding: 1px 8px;
            font-size: 12px;
            font-weight: 700;
        """)
        top_q.addWidget(self.lbl_queue_summary)
        top_q.addStretch()

        self.btn_remove_bon = QPushButton()
        self.btn_remove_bon.setObjectName("BtnRemoveBon")
        self.btn_remove_bon.setIcon(get_duotone_icon("trash", 15))
        self.btn_remove_bon.setIconSize(QSize(15, 15))
        self.btn_remove_bon.setCursor(Qt.PointingHandCursor)
        self.btn_remove_bon.setFixedHeight(32)
        self.btn_remove_bon.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_remove_bon.clicked.connect(self._remove_selected_bon)
        self.btn_remove_bon.setVisible(False)
        top_q.addWidget(self.btn_remove_bon)
        l_layout.addLayout(top_q)

        # 1b. Quick Filter Chips + Compact Barcode Scan Bar
        chips_row = FlowLayout(margin=0, h_spacing=3, v_spacing=3)
        self._caisse_filter_group = QButtonGroup(self)
        self._caisse_filter_group.setExclusive(True)

        self.btn_filter_all = QPushButton()
        self.btn_filter_bc = QPushButton()
        self.btn_filter_credit = QPushButton()
        self.btn_filter_bl = QPushButton()
        self.btn_filter_vrs = QPushButton()

        _chip_specs = [
            (self.btn_filter_all, "ALL", "statement", "#334155", "#F1F5F9", "#0F172A"),
            (self.btn_filter_bc, "BON_C", "payment_white", "#059669", "#ECFDF5", "#065F46"),
            (self.btn_filter_credit, "BON_CREDIT", "shield_admin", "#D97706", "#FFFBEB", "#92400E"),
            (self.btn_filter_bl, "BON_LIVRAISON", "truck_delivery_white", "#2563EB", "#EFF6FF", "#1E40AF"),
            (self.btn_filter_vrs, "BON_VERSEMENT", "kpi_wallet", "#7C3AED", "#F5F3FF", "#5B21B6"),
        ]
        for btn, code, icon_k, accent_hex, soft_bg, fg_hex in _chip_specs:
            btn.setCheckable(True)
            btn.setFixedHeight(27)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(get_colored_tile_icon(icon_k, bg_hex=accent_hex, size=64, fg_hex="#FFFFFF"))
            btn.setIconSize(QSize(13, 13))
            btn.setStyleSheet(
                f"QPushButton {{ background:#FFFFFF; color:{fg_hex}; border:1.5px solid #CBD5E1; "
                f"border-radius:7px; font-size:10.5px; font-weight:800; padding:0 5px; }}"
                f"QPushButton:hover {{ background:{soft_bg}; border-color:{accent_hex}; }}"
                f"QPushButton:checked {{ background:{accent_hex}; color:#FFFFFF; border:1.5px solid {accent_hex}; }}"
            )
            btn.setProperty("filter_code", code)
            self._caisse_filter_group.addButton(btn)
            chips_row.addWidget(btn)

        self.btn_filter_all.setChecked(True)
        self._caisse_filter_group.buttonClicked.connect(self._on_type_chip_clicked)
        chips_wrap = QFrame()
        chips_wrap.setStyleSheet("QFrame { background: transparent; border: none; }")
        chips_wrap.setLayout(chips_row)
        l_layout.addWidget(chips_wrap)

        scan_frame = QFrame()
        scan_frame.setObjectName("CaisseScanFrame")
        scan_frame.setStyleSheet(f"""
            QFrame#CaisseScanFrame {{
                background-color: {SUBTLE_BG};
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-radius: 6px;
            }}
            QFrame#CaisseScanFrame QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        scan_layout = QHBoxLayout(scan_frame)
        scan_layout.setContentsMargins(6, 4, 6, 4)
        scan_layout.setSpacing(6)

        sc_icon = QLabel()
        sc_icon.setPixmap(get_duotone_icon("barcode_scan", 15).pixmap(15, 15))
        scan_layout.addWidget(sc_icon)

        self.txt_scan_bon = QLineEdit()
        self.txt_scan_bon.setClearButtonEnabled(True)
        self.txt_scan_bon.setFixedHeight(36)
        self.txt_scan_bon.setStyleSheet(INPUT_QSS + "QLineEdit { font-size: 13px; padding: 0 10px; }")
        self.txt_scan_bon.textChanged.connect(self._on_scan_text_changed)
        self.txt_scan_bon.returnPressed.connect(self._on_bon_scanned)
        scan_layout.addWidget(self.txt_scan_bon, 1)

        self.lbl_scan_type_badge = QLabel()
        self.lbl_scan_type_badge.setFixedHeight(28)
        self.lbl_scan_type_badge.setAlignment(Qt.AlignCenter)
        self.lbl_scan_type_badge.setVisible(False)
        self.lbl_scan_type_badge.setStyleSheet(f"""
            background-color: {CARD_BG};
            color: {TEXT_BODY};
            border: 1px solid {BORDER_CONTROL};
            border-radius: 6px;
            padding: 1px 8px;
            font-size: 11.5px;
            font-weight: 700;
        """)
        scan_layout.addWidget(self.lbl_scan_type_badge)

        self.btn_scan_find = QPushButton()
        self.btn_scan_find.setIcon(get_duotone_icon("search", 14))
        self.btn_scan_find.setIconSize(QSize(14, 14))
        self.btn_scan_find.setCursor(Qt.PointingHandCursor)
        self.btn_scan_find.setFixedHeight(36)
        self.btn_scan_find.setStyleSheet(SECONDARY_OUTLINE_QSS + "QPushButton { font-size: 12.5px; padding: 0 10px; }")
        self.btn_scan_find.clicked.connect(self._on_bon_scanned)
        scan_layout.addWidget(self.btn_scan_find)

        self.btn_clear_scan = QPushButton()
        self.btn_clear_scan.setIcon(get_duotone_icon("refresh", 14))
        self.btn_clear_scan.setIconSize(QSize(14, 14))
        self.btn_clear_scan.setCursor(Qt.PointingHandCursor)
        self.btn_clear_scan.setFixedHeight(36)
        self.btn_clear_scan.setStyleSheet(SLATE_OUTLINE_QSS + "QPushButton { font-size: 12.5px; padding: 0 9px; }")
        self.btn_clear_scan.clicked.connect(self._reset_scan_filter)
        scan_layout.addWidget(self.btn_clear_scan)

        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self._esc_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._esc_shortcut.activated.connect(self._reset_scan_filter)

        l_layout.addWidget(scan_frame)

        # 1c. Queue Table (compact cell padding so all 5 columns fit cleanly at 1300x700)
        self.queue_table = QTableWidget(0, 5)
        if self.queue_table.horizontalHeaderItem(3) is not None:
            self.queue_table.horizontalHeaderItem(3).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.queue_table.setStyleSheet(
            BUREAUX_TABLE_QSS
            + "QTableWidget { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:8px; }"
            "QTableWidget::item { border-bottom:1px solid #F1F5F9; padding:2px 4px; }"
            "QTableWidget::item:hover { background:#F8FAFC; }"
            "QTableWidget::item:selected { background:#F0FDFA; color:#0F172A; }"
            "QHeaderView::section { background:#F8FAFC; color:#475569; font-weight:800; "
            "font-size:10.5px; border:none; border-bottom:2px solid #E2E8F0; padding:3px 3px; }"
        )
        self.queue_table.verticalHeader().setVisible(False)
        self.queue_table.verticalHeader().setDefaultSectionSize(46)
        self.queue_table.horizontalHeader().setFixedHeight(34)
        self.queue_table.setShowGrid(False)
        self.queue_table.setAlternatingRowColors(False)
        self.queue_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.queue_table.setSelectionMode(QTableWidget.SingleSelection)
        self.queue_table.setEditTriggers(QTableWidget.NoEditTriggers)
        QScroller.grabGesture(self.queue_table.viewport(), QScroller.LeftMouseButtonGesture)

        qh = self.queue_table.horizontalHeader()
        qh.setMinimumSectionSize(48)
        qh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        qh.setSectionResizeMode(1, QHeaderView.Stretch)
        qh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        qh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        qh.setSectionResizeMode(4, QHeaderView.ResizeToContents)

        self.queue_table.itemSelectionChanged.connect(self._on_order_selected)
        self.queue_table.cellDoubleClicked.connect(self._on_table_cell_double_clicked)
        self.queue_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.queue_table.customContextMenuRequested.connect(self._on_queue_context_menu)
        l_layout.addWidget(self.queue_table, 1)

        return left_panel
