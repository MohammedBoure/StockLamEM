# ui/widgets/master_data/clients_tab.py
# -*- coding: utf-8 -*-

import logging
import time
from PySide6.QtWidgets import (
    QAbstractItemView, QWidget, QVBoxLayout, QTableWidget, QTableWidgetItem,
    QHeaderView, QPushButton, QHBoxLayout, QMessageBox, QLineEdit,
    QMenu, QLabel, QFrame, QSizePolicy, QTabWidget
)
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QBrush

from i18n import get_translator, is_rtl, tr
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.master_data.dialogs import ClientDialog
from .client_statement_dialog import ClientStatementDialog
from .client_versements_dialog import ClientVersementsDialog
from .client_activity_workspace import ClientActivityWorkspace
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from database.client_manager import generate_unique_client_code

logger = logging.getLogger(__name__)


class ClientsTab(QWidget):
    """
    Dedicated workspace tab for managing clients with dynamic balance & credit limit tracking,
    account statements, and database-level Lazy Loading on scroll & pagination.
    """

    BATCH_SIZE = 50

    def __init__(self, data_manager, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.client_manager = getattr(data_manager, "clients", None)

        self._current_offset = 0
        self._total_count = 0
        self._is_loading = False
        self._has_more = True
        self._loaded_ids = set()
        self._active_client_id = None
        self._initialized = False
        self._last_load_monotonic = 0.0

        self.init_ui()
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_clients_data(reset=True)

    def showEvent(self, event):
        super().showEvent(event)
        if (time.monotonic() - self._last_load_monotonic) >= 2.0:
            self.load_clients_data(reset=True)

    def init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.main_tabs = QTabWidget()
        self.main_tabs.setStyleSheet("""
            QTabWidget::pane {
                border: none;
                background: transparent;
            }
            QTabBar::tab {
                background-color: #F1F5F9;
                color: #475569;
                font-weight: 700;
                font-size: 12px;
                padding: 8px 18px;
                margin-right: 4px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                border: 1px solid #E2E8F0;
                border-bottom: none;
            }
            QTabBar::tab:selected {
                background-color: #FFFFFF;
                color: #007572;
                border-top: 2.5px solid #007572;
            }
            QTabBar::tab:hover:!selected {
                background-color: #E2E8F0;
            }
        """)
        root_layout.addWidget(self.main_tabs)

        self.clients_list_page = QWidget()
        main_layout = QVBoxLayout(self.clients_list_page)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # --- Top Header & Toolbar Card ---
        toolbar_card = QFrame()
        toolbar_card.setObjectName("ClientsToolbarCard")
        toolbar_card.setStyleSheet("""
            QFrame#ClientsToolbarCard {
                background-color: #FFFFFF;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        t_layout = FlowLayout(toolbar_card, margin=12, h_spacing=8, v_spacing=8)

        # Title & Icon + Counter grouped together
        title_wrap = QWidget()
        title_wrap.setStyleSheet("background: transparent;")
        title_lay = QHBoxLayout(title_wrap)
        title_lay.setContentsMargins(0, 0, 6, 0)
        title_lay.setSpacing(8)

        lbl_icon = QLabel()
        lbl_icon.setPixmap(get_duotone_icon("clients", 20).pixmap(20, 20))
        title_lay.addWidget(lbl_icon)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #1E293B;")
        title_lay.addWidget(self.lbl_title)

        self.lbl_counter = QLabel()
        self.lbl_counter.setStyleSheet("""
            QLabel {
                background-color: #E6F4F1;
                color: #007572;
                border: 1px solid #BCE3DC;
                border-radius: 10px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 700;
            }
        """)
        title_lay.addWidget(self.lbl_counter)
        t_layout.addWidget(title_wrap)

        # Search Bar with Debounce
        self.search_input = QLineEdit()
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedHeight(36)
        self.search_input.setMinimumWidth(260)
        self.search_input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search_input.setStyleSheet("""
            QLineEdit {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 0 12px;
                font-size: 12px;
                color: #0F172A;
            }
            QLineEdit:focus {
                border: 1.5px solid #007572;
            }
        """)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(250)
        self.search_timer.timeout.connect(lambda: self.load_clients_data(reset=True))
        self.search_input.textChanged.connect(self.search_timer.start)
        t_layout.addWidget(self.search_input)

        # Action Buttons
        self.add_button = QPushButton()
        self.add_button.setIcon(get_duotone_icon("add_client", 16))
        self.add_button.setIconSize(QSize(16, 16))
        self.add_button.setCursor(Qt.PointingHandCursor)
        self.add_button.setFixedHeight(36)
        self.add_button.setStyleSheet("""
            QPushButton {
                background-color: #007572;
                color: #FFFFFF;
                font-weight: 700;
                font-size: 12px;
                padding: 0 16px;
                border-radius: 5px;
                border: 1px solid #005A57;
            }
            QPushButton:hover { background-color: #005A57; border-color: #003D3A; }
            QPushButton:pressed { background-color: #003D3A; }
        """)
        self.add_button.clicked.connect(self.open_add_dialog)
        t_layout.addWidget(self.add_button)

        self.refresh_button = QPushButton()
        self.refresh_button.setIcon(get_duotone_icon("refresh", 14))
        self.refresh_button.setIconSize(QSize(14, 14))
        self.refresh_button.setCursor(Qt.PointingHandCursor)
        self.refresh_button.setFixedHeight(36)
        self.refresh_button.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #475569;
                border: 1.5px solid #CBD5E1;
                font-weight: 700;
                font-size: 12px;
                padding: 0 14px;
                border-radius: 5px;
            }
            QPushButton:hover { background-color: #F1F5F9; border-color: #94A3B8; color: #1E293B; }
            QPushButton:pressed { background-color: #E2E8F0; }
        """)
        self.refresh_button.clicked.connect(lambda: self.load_clients_data(reset=True))
        t_layout.addWidget(self.refresh_button)

        main_layout.addWidget(toolbar_card)

        # --- Table Widget with Dense Data & Lazy Loading on Scroll ---
        self.clients_table = QTableWidget()
        self.clients_table.setColumnCount(12)

        self.clients_table.setStyleSheet("""
            QTableWidget {
                background-color: #FFFFFF;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
                gridline-color: #E2E8F0;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
                alternate-background-color: #F8FAFC;
            }
            QTableWidget::item:selected {
                background-color: #E6F4F1;
                color: #0F172A;
            }
            QHeaderView::section {
                background-color: #F8FAFC;
                color: #0F172A;
                font-weight: 700;
                font-size: 12px;
                padding: 7px 10px;
                border: none;
                border-bottom: 2px solid #007572;
                border-right: 1px solid #E2E8F0;
            }
            QScrollBar:vertical {
                border: none;
                background: #F8FAFC;
                width: 8px;
                margin: 0;
            }
            QScrollBar::handle:vertical {
                background: #CBD5E1;
                min-height: 24px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical:hover {
                background: #007572;
            }
            QScrollBar:horizontal {
                border: none;
                background: #F8FAFC;
                height: 8px;
                margin: 0;
            }
            QScrollBar::handle:horizontal {
                background: #CBD5E1;
                min-width: 24px;
                border-radius: 4px;
            }
            QScrollBar::handle:horizontal:hover {
                background: #007572;
            }
        """)

        self.clients_table.setSortingEnabled(True)
        hdr = self.clients_table.horizontalHeader()
        hdr.setSectionsClickable(True)
        hdr.setMinimumSectionSize(56)
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr.setStretchLastSection(False)
        self._apply_table_column_widths()
        self.clients_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.clients_table.setAlternatingRowColors(True)
        self.clients_table.verticalHeader().setDefaultSectionSize(38)
        self.clients_table.verticalHeader().setVisible(False)
        self.clients_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.clients_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.clients_table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)

        self.clients_table.setColumnHidden(0, True)  # Hide ID

        self.clients_table.doubleClicked.connect(self.open_edit_dialog)
        self.clients_table.itemSelectionChanged.connect(self._on_client_selection_changed)
        self.clients_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.clients_table.customContextMenuRequested.connect(self.open_context_menu)

        # Lazy Loading trigger on scroll
        self.clients_table.verticalScrollBar().valueChanged.connect(self._on_table_scroll)

        # --- Overdue Debt Alert Banner ---
        self.overdue_banner = QFrame()
        self.overdue_banner.setObjectName("ClientsOverdueBanner")
        self.overdue_banner.setVisible(False)
        self.overdue_banner.setStyleSheet(
            "QFrame#ClientsOverdueBanner { background:#FEF2F2; border:1.5px solid #FCA5A5; "
            "border-radius:8px; }"
            "QLabel { border:none; background:transparent; color:#991B1B; font-size:12.5px; font-weight:800; }"
        )
        ob_lay = QHBoxLayout(self.overdue_banner)
        ob_lay.setContentsMargins(14, 8, 14, 8)
        ob_lay.setSpacing(10)
        lbl_ov_icon = QLabel()
        lbl_ov_icon.setFixedSize(20, 20)
        lbl_ov_icon.setAlignment(Qt.AlignCenter)
        lbl_ov_icon.setPixmap(get_duotone_icon("alert_warning", 18).pixmap(18, 18))
        ob_lay.addWidget(lbl_ov_icon)
        self.lbl_overdue_banner = QLabel("")
        self.btn_view_overdue = QPushButton()
        self.btn_view_overdue.setCursor(Qt.PointingHandCursor)
        self.btn_view_overdue.setFixedHeight(30)
        self.btn_view_overdue.setStyleSheet(
            "QPushButton { background:#DC2626; color:#FFFFFF; border:none; border-radius:6px; "
            "padding:0 14px; font-size:12px; font-weight:800; }"
            "QPushButton:hover { background:#B91C1C; }"
        )
        self.btn_view_overdue.clicked.connect(self._show_overdue_clients_dialog)
        ob_lay.addWidget(self.lbl_overdue_banner, 1)
        ob_lay.addWidget(self.btn_view_overdue)
        main_layout.addWidget(self.overdue_banner)

        main_layout.addWidget(self.clients_table, 1)

        # --- Bottom Status & Actions Bar ---
        actions_layout = QHBoxLayout()
        actions_layout.setContentsMargins(4, 2, 4, 2)
        actions_layout.setSpacing(10)

        self.lbl_lazy_status = QLabel()
        self.lbl_lazy_status.setStyleSheet("font-size: 12px; color: #64748B; font-weight: 600;")
        actions_layout.addWidget(self.lbl_lazy_status)

        self.btn_load_more = QPushButton()
        self.btn_load_more.setCursor(Qt.PointingHandCursor)
        self.btn_load_more.setFixedHeight(30)
        self.btn_load_more.setStyleSheet("""
            QPushButton {
                background-color: #F8FAFC;
                color: #007572;
                border: 1px dashed #007572;
                font-weight: 700;
                font-size: 11px;
                padding: 0 12px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #E6F4F1; }
        """)
        self.btn_load_more.clicked.connect(self.load_more_clients)
        self.btn_load_more.setVisible(False)
        actions_layout.addWidget(self.btn_load_more)

        actions_layout.addStretch()

        self.edit_button = QPushButton()
        self.edit_button.setIcon(get_duotone_icon("edit", 13))
        self.edit_button.setIconSize(QSize(13, 13))
        self.edit_button.setCursor(Qt.PointingHandCursor)
        self.edit_button.setFixedHeight(34)
        self.edit_button.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                font-weight: 700;
                font-size: 11px;
                padding: 0 14px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #F8FAFC; border-color: #94A3B8; color: #0F172A; }
        """)
        self.edit_button.clicked.connect(self.open_edit_dialog)
        actions_layout.addWidget(self.edit_button)

        self.delete_button = QPushButton()
        self.delete_button.setIcon(get_duotone_icon("trash", 13))
        self.delete_button.setIconSize(QSize(13, 13))
        self.delete_button.setCursor(Qt.PointingHandCursor)
        self.delete_button.setFixedHeight(34)
        self.delete_button.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #DC2626;
                border: 1px solid #FECACA;
                font-weight: 700;
                font-size: 11px;
                padding: 0 14px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #FEF2F2; border-color: #DC2626; }
        """)
        self.delete_button.clicked.connect(self.delete_client)
        actions_layout.addWidget(self.delete_button)

        main_layout.addLayout(actions_layout)

        self.statement_tab = ClientStatementDialog(self.data_manager, client_id=None, parent=self, embedded=True)
        self.versements_tab = ClientVersementsDialog(self.data_manager, client_id=None, parent=self, embedded=True)
        self.versements_tab.clientChanged.connect(self._sync_active_client_from_tab)
        self.activity_tab = ClientActivityWorkspace(self.data_manager, client_id=None, parent=self)

        self.main_tabs.addTab(self.clients_list_page, get_duotone_icon("clients", 15), "")
        self.main_tabs.addTab(self.statement_tab, get_duotone_icon("statement", 15), "")
        self.main_tabs.addTab(self.versements_tab, get_duotone_icon("kpi_wallet", 15), "")
        self.main_tabs.addTab(self.activity_tab, get_duotone_icon("sales_history", 15), "")
        self.main_tabs.currentChanged.connect(self._on_main_tab_changed)

    def _selected_client_id(self):
        row = self.clients_table.currentRow()
        if row < 0:
            sel_model = self.clients_table.selectionModel()
            selected_rows = sel_model.selectedRows() if sel_model else []
            if selected_rows:
                row = selected_rows[0].row()
        if row < 0:
            return None
        item = self.clients_table.item(row, 0)
        if not item:
            return None
        try:
            raw = item.data(Qt.EditRole)
            return int(float(raw if raw is not None else item.text()))
        except (TypeError, ValueError):
            return None

    def _resolve_active_client_id(self):
        cid = self._selected_client_id()
        if cid is not None:
            self._active_client_id = cid
            return cid
        if self._active_client_id is not None:
            return self._active_client_id
        if self.clients_table.rowCount() > 0:
            first_item = self.clients_table.item(0, 0)
            if first_item:
                try:
                    raw = first_item.data(Qt.EditRole)
                    cid = int(float(raw if raw is not None else first_item.text()))
                    self._active_client_id = cid
                    return cid
                except (TypeError, ValueError):
                    pass
        return None

    def _sync_active_client_from_tab(self, client_id: int) -> None:
        if client_id:
            self._active_client_id = int(client_id)

    def _on_client_selection_changed(self):
        cid = self._selected_client_id()
        if cid is None:
            return
        self._active_client_id = cid
        cur = self.main_tabs.currentWidget()
        if cur is self.statement_tab:
            self.statement_tab.set_client(cid)
        elif cur is self.versements_tab:
            self.versements_tab.set_client(cid)
        elif cur is self.activity_tab:
            self.activity_tab.set_client(cid)

    def _on_main_tab_changed(self, idx: int):
        w = self.main_tabs.widget(idx)
        cid = self._resolve_active_client_id()
        if cid is None:
            return
        if w is self.statement_tab:
            self.statement_tab.set_client(cid)
        elif w is self.versements_tab:
            self.versements_tab.set_client(cid)
        elif w is self.activity_tab:
            self.activity_tab.set_client(cid)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        if hasattr(self, "main_tabs"):
            self.main_tabs.setTabText(0, tr("clients.tab.tab_list"))
            self.main_tabs.setTabText(1, tr("clients.tab.tab_statement"))
            self.main_tabs.setTabText(2, tr("clients.tab.tab_versements"))
            self.main_tabs.setTabText(3, tr("clients.tab.tab_activity").replace("&&", "&").replace("&", "&&"))
        self.lbl_title.setText(tr("clients.tab.title"))
        self.search_input.setPlaceholderText(tr("clients.tab.search_placeholder"))
        self.add_button.setText(tr("clients.tab.btn_add"))
        self.refresh_button.setText(tr("clients.tab.btn_refresh"))
        self.clients_table.setHorizontalHeaderLabels([
            tr("clients.tab.headers.id"),
            tr("clients.tab.headers.name"),
            tr("clients.tab.headers.code"),
            tr("clients.tab.headers.contact"),
            tr("clients.tab.headers.phone"),
            tr("clients.tab.headers.email"),
            tr("clients.tab.headers.city"),
            tr("clients.tab.headers.tier"),
            tr("clients.tab.headers.credit_limit"),
            tr("clients.tab.headers.balance"),
            tr("clients.tab.headers.nif"),
            tr("clients.tab.headers.rc"),
        ])
        self.btn_load_more.setText(tr("clients.tab.btn_load_more"))
        self.btn_view_overdue.setText(tr("clients.tab.btn_view_overdue"))
        self.edit_button.setText(tr("clients.tab.btn_edit"))
        self.delete_button.setText(tr("clients.tab.btn_delete"))
        if hasattr(self, "_overdue_clients_cache") and self._overdue_clients_cache:
            tot_ov = sum(float(d.get("Current_Balance") or 0.0) for d in self._overdue_clients_cache)
            amt_clean = format_money(tot_ov).strip("\u2066\u2069")
            self.lbl_overdue_banner.setText(tr("clients.tab.overdue_banner", count=len(self._overdue_clients_cache), amount=amt_clean))
        if self._initialized and (self._loaded_ids or self._total_count > 0):
            self.load_clients_data(reset=True)
        else:
            self.lbl_counter.setText(tr("clients.tab.counter_initial"))
            self.lbl_lazy_status.setText(tr("clients.tab.status_loading"))

    def _create_centered_item(self, text, is_numeric=False):
        item = QTableWidgetItem()
        if is_numeric:
            try:
                val = float(str(text))
                item.setData(Qt.EditRole, val)
            except Exception:
                item.setText(str(text))
        else:
            item.setText(str(text) if text is not None else "")
        item.setTextAlignment(Qt.AlignCenter)
        return item

    def _on_table_scroll(self, value):
        """Triggers next batch loading when user scrolls within 3 rows of the bottom."""
        sb = self.clients_table.verticalScrollBar()
        if sb.maximum() > 0 and value >= sb.maximum() - 3:
            if not self._is_loading and self._has_more:
                self.load_more_clients()

    def _refresh_overdue_banner(self) -> None:
        if not hasattr(self, "overdue_banner") or not hasattr(self.client_manager, "get_debtor_clients_summary"):
            return
        try:
            debtors = self.client_manager.get_debtor_clients_summary() or []
            overdue_list = [
                d for d in debtors
                if int(d.get("Overdue_Count") or 0) > 0 and float(d.get("Current_Balance") or 0.0) > 0.01
            ]
            seen_ids = {int(d.get("Client_ID") or 0) for d in overdue_list}

            # Fallback: include clients with direct Clients.Current_Debt > 0 not yet backed by Sales_Invoices
            if hasattr(self.client_manager, "get_all_clients"):
                for c in (self.client_manager.get_all_clients() or []):
                    cid = int(c.get("Client_ID") or 0)
                    raw_debt = float(c.get("Current_Debt") or 0.0)
                    if cid and cid not in seen_ids and raw_debt > 0.01:
                        overdue_list.append({
                            "Client_ID": cid,
                            "Client_Name": c.get("Client_Name") or "",
                            "Phone": c.get("Phone") or "",
                            "Overdue_Count": 0,
                            "Current_Balance": raw_debt,
                        })
                        seen_ids.add(cid)

            overdue_list.sort(key=lambda d: float(d.get("Current_Balance") or 0.0), reverse=True)
            self._overdue_clients_cache = overdue_list
            if not overdue_list:
                self.overdue_banner.setVisible(False)
                return
            tot_overdue = sum(float(d.get("Current_Balance") or 0.0) for d in overdue_list)
            amt_clean = format_money(tot_overdue).strip("\u2066\u2069")
            self.lbl_overdue_banner.setText(tr("clients.tab.overdue_banner", count=len(overdue_list), amount=amt_clean))
            self.overdue_banner.setVisible(True)
        except Exception:
            self.overdue_banner.setVisible(False)

    def _show_overdue_clients_dialog(self) -> None:
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        overdue = list(getattr(self, "_overdue_clients_cache", []) or [])
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("clients.tab.overdue_dlg_title"))
        dlg.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        dlg.setMinimumSize(640, 360)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(16, 16, 16, 14)
        lay.setSpacing(10)

        lbl = QLabel(tr("clients.tab.overdue_dlg_header", count=len(overdue)))
        lbl.setStyleSheet("font-size:13px; font-weight:800; color:#991B1B;")
        lay.addWidget(lbl)

        tbl = QTableWidget(len(overdue), 4)
        tbl.setHorizontalHeaderLabels([
            tr("clients.tab.overdue_col_client"), tr("clients.tab.overdue_col_phone"),
            tr("clients.tab.overdue_col_count"), tr("clients.tab.overdue_col_amount"),
        ])
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        tbl.verticalHeader().setVisible(False)
        tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        for r_idx, d in enumerate(overdue):
            tbl.setItem(r_idx, 0, QTableWidgetItem(str(d.get("Client_Name") or "")))
            tbl.setItem(r_idx, 1, self._create_centered_item(str(d.get("Phone") or "—")))
            tbl.setItem(r_idx, 2, self._create_centered_item(str(int(d.get("Overdue_Count") or 0))))
            it_amt = QTableWidgetItem(f"{format_money(float(d.get('Current_Balance') or 0.0))} DA")
            it_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_amt.setForeground(QBrush(QColor("#DC2626")))
            it_amt.setFont(QFont("Segoe UI", 9, QFont.Bold))
            tbl.setItem(r_idx, 3, it_amt)
        lay.addWidget(tbl, 1)

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.button(QDialogButtonBox.Close).setText(tr("common.close"))
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        dlg.exec()

    def load_clients_data(self, reset=True):
        """Loads client data via Lazy Loading."""
        if reset:
            self._current_offset = 0
            self._refresh_overdue_banner()
            self._has_more = True
            self._loaded_ids.clear()
            self.clients_table.setRowCount(0)
        self._last_load_monotonic = time.monotonic()

        self.load_more_clients()

    def load_more_clients(self):
        """Loads the next chunk of clients and appends them to the table."""
        if self._is_loading or not self._has_more:
            return

        self._is_loading = True
        search_text = self.search_input.text().strip()

        try:
            if self.client_manager and hasattr(self.client_manager, "get_clients_paged"):
                res = self.client_manager.get_clients_paged(
                    search_text=search_text,
                    offset=self._current_offset,
                    limit=self.BATCH_SIZE
                )
            else:
                # Fallback if get_clients_paged is not directly provided
                if hasattr(self.client_manager, 'get_all_clients_with_balances'):
                    all_c = self.client_manager.get_all_clients_with_balances()
                elif hasattr(self.client_manager, 'get_all_clients'):
                    all_c = self.client_manager.get_all_clients()
                else:
                    all_c = []

                if search_text:
                    from database.name_search_utils import filter_clients_bilingual
                    filtered = filter_clients_bilingual(all_c, search_text)
                else:
                    filtered = all_c

                tot = len(filtered)
                chunk = filtered[self._current_offset:self._current_offset + self.BATCH_SIZE]
                res = {
                    "items": chunk,
                    "total_count": tot,
                    "has_more": (self._current_offset + len(chunk)) < tot
                }

            if isinstance(res, dict):
                items = res.get("items", [])
                raw_tot = res.get("total_count", 0)
            else:
                items = []
                raw_tot = 0

            try:
                self._total_count = int(raw_tot)
            except (TypeError, ValueError):
                self._total_count = len(items)

            # Append rows
            self._append_client_rows(items)

            self._current_offset += len(items)
            self._has_more = (self._current_offset < self._total_count) and len(items) > 0

            # Update counter & status
            loaded_count = self.clients_table.rowCount()
            self.lbl_counter.setText(
                tr("clients.tab.counter_paged", loaded=loaded_count, total=self._total_count, plural="s" if self._total_count > 1 else "")
            )

            if self._has_more:
                self.lbl_lazy_status.setText(tr("clients.tab.status_more", loaded=loaded_count, total=self._total_count))
                self.btn_load_more.setVisible(True)
            else:
                self.lbl_lazy_status.setText(tr("clients.tab.status_all", loaded=loaded_count))
                self.btn_load_more.setVisible(False)

        except Exception as e:
            logger.error(f"Error lazy loading clients: {e}", exc_info=True)
            self.lbl_lazy_status.setText(tr("clients.tab.status_error", error=str(e)))
        finally:
            self._is_loading = False

    def _append_client_rows(self, clients_batch):
        """Appends a batch of client records to the table."""
        self.clients_table.setSortingEnabled(False)

        tier_map = {
            'Prix_1': tr("clients.tab.tiers.Prix_1"),
            'Prix_2': tr("clients.tab.tiers.Prix_2"),
            'Prix_3': tr("clients.tab.tiers.Prix_3"),
            'Prix_4': tr("clients.tab.tiers.Prix_4"),
        }
        currency = tr("clients.tab.currency")

        for c in clients_batch:
            cid = c.get('Client_ID')
            if cid in self._loaded_ids:
                continue
            self._loaded_ids.add(cid)

            row_idx = self.clients_table.rowCount()
            self.clients_table.insertRow(row_idx)

            # 0. ID
            self.clients_table.setItem(row_idx, 0, self._create_centered_item(cid, is_numeric=True))

            # 1. Nom du Client
            c_name = str(c.get('Client_Name') or '')
            it_name = QTableWidgetItem(c_name)
            it_name.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_name.setToolTip(c_name)
            self.clients_table.setItem(row_idx, 1, it_name)

            # 2. N° Client (Unique >= 4 chiffres, O(1))
            code_val = c.get('Client_Code')
            if not code_val and cid is not None and int(cid) >= 1:
                code_val = generate_unique_client_code(int(cid))
            it_code = QTableWidgetItem(str(code_val or ''))
            it_code.setTextAlignment(Qt.AlignCenter)
            it_code.setFont(QFont("Consolas", 10, QFont.Bold))
            it_code.setForeground(QBrush(QColor("#007572")))
            it_code.setBackground(QBrush(QColor("#E6F4F1")))
            self.clients_table.setItem(row_idx, 2, it_code)

            # 3. Contact
            contact_txt = str(c.get('Contact_Person') or '')
            it_contact = self._create_centered_item(contact_txt)
            if contact_txt:
                it_contact.setToolTip(contact_txt)
            self.clients_table.setItem(row_idx, 3, it_contact)

            # 4. Téléphone
            phone_txt = str(c.get('Phone') or '')
            it_phone = self._create_centered_item(phone_txt)
            if phone_txt:
                it_phone.setToolTip(phone_txt)
            self.clients_table.setItem(row_idx, 4, it_phone)

            # 5. Email
            email_txt = str(c.get('Email') or '')
            it_email = self._create_centered_item(email_txt)
            if email_txt:
                it_email.setToolTip(email_txt)
            self.clients_table.setItem(row_idx, 5, it_email)

            # 6. Ville / Localisation
            loc_display = str(c.get('City') or c.get('Address') or '').strip()
            it_loc = self._create_centered_item(loc_display)
            if loc_display:
                it_loc.setToolTip(loc_display)
            self.clients_table.setItem(row_idx, 6, it_loc)

            # 7. Catégorie (Price_Tier)
            raw_tier = str(c.get('Price_Tier') or 'Prix_1')
            item_tier = self._create_centered_item(tier_map.get(raw_tier, raw_tier))
            self.clients_table.setItem(row_idx, 7, item_tier)

            # 8. Plafond Crédit
            limit_val = float(c.get('Credit_Limit') or 0.0)
            item_limit = QTableWidgetItem(f"{format_money(limit_val)} {currency}" if limit_val > 0 else tr("clients.tab.unlimited"))
            item_limit.setData(Qt.UserRole, limit_val)
            item_limit.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.clients_table.setItem(row_idx, 8, item_limit)

            # 9. Solde Actuel avec Badge Pastel (incluant Avoir / Portefeuille)
            bal_val = float(c.get('Current_Balance') or 0.0)
            wallet_val = float(c.get('Wallet_Balance') or 0.0)
            if wallet_val > 0.01 and bal_val <= 0.01:
                bal_text = tr("clients.tab.avoir_badge", amount=format_money(wallet_val), currency=currency)
                item_bal = QTableWidgetItem(bal_text)
                item_bal.setData(Qt.UserRole, -wallet_val)
                item_bal.setBackground(QBrush(QColor("#E0F2FE")))
                item_bal.setForeground(QBrush(QColor("#0369A1")))
            elif wallet_val > 0.01 and bal_val > 0.01:
                avoir_str = tr("clients.tab.avoir_badge", amount=format_money(wallet_val), currency=currency)
                item_bal = QTableWidgetItem(f"{format_money(bal_val)} {currency} | {avoir_str}")
                item_bal.setData(Qt.UserRole, bal_val)
                item_bal.setBackground(QBrush(QColor("#FEF3C7")))
                item_bal.setForeground(QBrush(QColor("#D97706")))
            else:
                item_bal = QTableWidgetItem(f"{format_money(bal_val)} {currency}")
                item_bal.setData(Qt.UserRole, bal_val)
                if limit_val > 0 and bal_val > limit_val:
                    item_bal.setBackground(QBrush(QColor("#FEE2E2")))
                    item_bal.setForeground(QBrush(QColor("#DC2626")))
                elif bal_val > 0:
                    item_bal.setBackground(QBrush(QColor("#FEF3C7")))
                    item_bal.setForeground(QBrush(QColor("#D97706")))
                else:
                    item_bal.setBackground(QBrush(QColor("#DCFCE7")))
                    item_bal.setForeground(QBrush(QColor("#16A34A")))

            item_bal.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            item_bal.setFont(QFont("Segoe UI", 9, QFont.Bold))
            if wallet_val > 0.01:
                item_bal.setToolTip(tr("clients.tab.avoir_badge", amount=format_money(wallet_val), currency=currency))

            self.clients_table.setItem(row_idx, 9, item_bal)

            # 10. NIF & 11. RC
            self.clients_table.setItem(row_idx, 10, self._create_centered_item(c.get('Tax_ID_Number', '')))
            self.clients_table.setItem(row_idx, 11, self._create_centered_item(c.get('Commercial_Reg_No', '')))

        self.clients_table.setSortingEnabled(True)
        self._apply_table_column_widths()

    def _apply_table_column_widths(self) -> None:
        """Keep wide secondary columns compact so Credit Limit and Balance stay visible at 1300x700."""
        widths = {
            1: 142,  # Name
            2: 86,   # Client Code
            3: 78,   # Contact
            4: 106,  # Phone
            5: 108,  # Email
            6: 74,   # City
            7: 104,  # Price Tier
            8: 112,  # Credit Limit
            9: 136,  # Balance
            10: 90,  # NIF
            11: 90,  # RC
        }
        for col, w in widths.items():
            self.clients_table.setColumnWidth(col, w)

    def open_add_dialog(self):
        dialog = ClientDialog(self)
        if dialog.exec():
            data = dialog.get_data()
            if data:
                res = self.client_manager.add_client(**data)
                if res:
                    self.load_clients_data(reset=True)
                else:
                    QMessageBox.warning(self, tr("clients.tab.title_error"), tr("clients.tab.msg_add_error"))

    def open_edit_dialog(self):
        row = self.clients_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr("clients.tab.title_selection"), tr("clients.tab.msg_select_edit"))
            return

        client_id_item = self.clients_table.item(row, 0)
        if not client_id_item:
            return
        client_id = int(client_id_item.text())

        client_data = self.client_manager.get_client_by_id(client_id)
        if not client_data:
            QMessageBox.warning(self, tr("clients.tab.title_error"), tr("clients.tab.msg_not_found"))
            return

        dialog = ClientDialog(self, client_data)
        if dialog.exec():
            new_data = dialog.get_data()
            if new_data:
                if self.client_manager.update_client(client_id, **new_data):
                    self.load_clients_data(reset=True)
                else:
                    QMessageBox.warning(self, tr("clients.tab.title_error"), tr("clients.tab.msg_update_error"))

    def delete_client(self):
        row = self.clients_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr("clients.tab.title_selection"), tr("clients.tab.msg_select_delete"))
            return

        client_id = int(self.clients_table.item(row, 0).text())
        client_name = self.clients_table.item(row, 1).text()

        # 1. Strictly block deleting any client with debt, wallet balance, invoices, or active bons
        if hasattr(self.client_manager, "get_client_deletion_blockers"):
            blockers = self.client_manager.get_client_deletion_blockers(client_id)
            reasons = []
            if blockers.get("debt", 0.0) > 0.01:
                reasons.append(tr("clients.tab.blocker_debt", amount=format_money(blockers['debt'])))
            if blockers.get("wallet_balance", 0.0) > 0.01:
                reasons.append(tr("clients.tab.blocker_wallet", amount=format_money(blockers['wallet_balance'])))
            if blockers.get("invoices", 0) > 0:
                reasons.append(tr("clients.tab.blocker_invoices", count=blockers['invoices']))
            if blockers.get("active_orders", 0) > 0:
                reasons.append(tr("clients.tab.blocker_orders", count=blockers['active_orders']))
            if reasons:
                QMessageBox.warning(self, tr("clients.tab.delete_blocked_title"), tr("clients.tab.delete_blocked_msg", name=client_name, reasons="\n".join(reasons)))
                return

        # 2. Even for a clean client (0 debt / 0 wallet / 0 bons), require Admin authorization
        from PySide6.QtWidgets import QDialog
        from ui.widgets.appliance_desks.admin_auth_modal import AdminAuthModal
        dm = getattr(self, "data_manager", None)
        modal = AdminAuthModal(
            data_manager=dm,
            client_name=client_name,
            requested_amount=0.0,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title=tr("clients.tab.admin_del_title"),
            header_title=tr("clients.tab.admin_del_header"),
            amount_label=tr("clients.tab.admin_del_amount"),
            confirm_text=tr("clients.tab.admin_del_confirm"),
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return

        confirm = QMessageBox.question(
            self,
            tr("clients.tab.title_confirm"),
            tr("clients.tab.msg_delete_confirm", name=client_name),
            QMessageBox.Yes | QMessageBox.No
        )

        if confirm == QMessageBox.Yes:
            if self.client_manager.soft_delete_client(client_id):
                self.load_clients_data(reset=True)
            else:
                QMessageBox.warning(
                    self,
                    tr("clients.tab.title_error"),
                    tr("clients.tab.msg_delete_blocked")
                )

    def open_statement_dialog(self):
        client_id = self._selected_client_id()
        if client_id is None:
            QMessageBox.warning(self, tr("clients.tab.title_selection"), tr("clients.tab.msg_select_statement"))
            return

        self.statement_tab.set_client(client_id)
        self.main_tabs.setCurrentWidget(self.statement_tab)

    def open_versements_dialog(self):
        client_id = self._selected_client_id()
        if client_id is not None:
            self.versements_tab.set_client(client_id)
        self.main_tabs.setCurrentWidget(self.versements_tab)

    def open_activity_tab(self):
        client_id = self._selected_client_id()
        if client_id is not None:
            self.activity_tab.set_client(client_id)
        self.main_tabs.setCurrentWidget(self.activity_tab)

    def open_context_menu(self, pos):
        item = self.clients_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        self.clients_table.selectRow(row)

        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                padding: 4px;
                border-radius: 6px;
            }
            QMenu::item {
                padding: 6px 20px;
                border-radius: 4px;
                font-size: 12px;
                color: #1E293B;
            }
            QMenu::item:selected {
                background-color: #007572;
                color: #FFFFFF;
            }
        """)

        act_statement = QAction(tr("clients.tab.ctx_statement"), self)
        act_statement.setIcon(get_duotone_icon("statement", 14))
        act_statement.triggered.connect(self.open_statement_dialog)

        act_versements = QAction(tr("clients.tab.ctx_versements"), self)
        act_versements.setIcon(get_duotone_icon("kpi_wallet", 14))
        act_versements.triggered.connect(self.open_versements_dialog)

        act_activity = QAction(tr("clients.tab.ctx_activity"), self)
        act_activity.setIcon(get_duotone_icon("sales_history", 14))
        act_activity.triggered.connect(self.open_activity_tab)

        act_edit = QAction(tr("clients.tab.ctx_edit"), self)
        act_edit.setIcon(get_duotone_icon("edit", 14))
        act_edit.triggered.connect(self.open_edit_dialog)

        act_delete = QAction(tr("clients.tab.ctx_delete"), self)
        act_delete.setIcon(get_duotone_icon("trash", 14))
        act_delete.triggered.connect(self.delete_client)

        menu.addAction(act_activity)
        menu.addAction(act_statement)
        menu.addAction(act_versements)
        menu.addSeparator()
        menu.addAction(act_edit)
        menu.addAction(act_delete)

        menu.exec(self.clients_table.viewport().mapToGlobal(pos))
