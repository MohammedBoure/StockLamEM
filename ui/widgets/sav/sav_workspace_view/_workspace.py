# -*- coding: utf-8 -*-
"""Dedicated multi-tab SAV & repairs workspace (`SAVWorkspaceTab`)."""

from typing import Any, Dict, List, Optional
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QStackedWidget, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from ui.icons import get_duotone_icon

from ._actions import SAVWorkspaceActionsMixin
from ._dialogs import ActionCellWidget, TABLE_STYLE, logger

class SAVWorkspaceTab(SAVWorkspaceActionsMixin, QWidget):
    """
    Dedicated Multi-Tab Workspace for After-Sales Service & Repair (SAV / Réparation).
    Decoupled from Bureaux into its own dedicated Left Navigation Bar button.
    Provides a separate full-screen tab for each ticket status.
    """

    ticketUpdated = Signal(int, str)

    def __init__(self, data_manager=None, current_user=None, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or {}
        self._all_tickets: List[Dict[str, Any]] = []
        self._stage_tables: Dict[str, QTableWidget] = {}
        self._stage_stacks: Dict[str, QStackedWidget] = {}
        self._stage_empty_labels: Dict[str, tuple[QLabel, QLabel]] = {}
        self._stage_containers: Dict[str, QWidget] = {}
        self._stage_counts: Dict[str, int] = {}
        self.btn_intake: Optional[QPushButton] = None
        self._loading_bar = None

        self.setObjectName("SAVWorkspaceTabRoot")
        self.setStyleSheet("""
            QWidget#SAVWorkspaceTabRoot {
                background-color: #FFFFFF;
            }
            QTabWidget#SAVTabWidget::pane {
                border: none;
                border-top: 1px solid #E2E8F0;
                background-color: #FFFFFF;
            }
            QTabBar#SAVTabBar::tab {
                background: transparent;
                color: #64748B;
                font-weight: 700;
                font-size: 12px;
                padding: 8px 14px;
                margin-right: 4px;
                border: none;
                border-bottom: 2px solid transparent;
                min-height: 24px;
            }
            QTabBar#SAVTabBar::tab:selected {
                color: #0E7471;
                border-bottom: 2px solid #0E7471;
            }
            QTabBar#SAVTabBar::tab:hover:!selected {
                color: #0F172A;
            }
        """)

        self._init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self.refresh_tickets()
        else:
            QTimer.singleShot(0, self.refresh_tickets)

    def _can_do(self, perm_key: str) -> bool:
        """Check if current_user has granular permission. Fallbacks to True if user is None/empty."""
        if not self.current_user:
            return True
        from ui.navigation_permissions import has_permission
        return has_permission(self.current_user, perm_key)

    def _init_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(16, 12, 16, 12)
        root_layout.setSpacing(6)

        # 1. Flat Header Bar (minimal text, zero outer card clutter)
        top_bar = self._create_top_header()
        root_layout.addWidget(top_bar)

        # Hidden compatibility KPI store (counts already shown directly in tab buttons)
        kpi_bar = self._create_kpi_bar()
        kpi_bar.hide()
        root_layout.addWidget(kpi_bar)

        # 2. Clean Underline Tabs (one dedicated tab per stage; secondary tabs lazy-built on first visit)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("SAVTabWidget")
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setObjectName("SAVTabBar")
        self.tabs.setIconSize(QSize(15, 15))

        eager_all = is_sync_test_mode()
        self.tab_all = self._create_stage_tab_widget(None, "", build_now=True)
        self.tab_received = self._create_stage_tab_widget("SAV_RECEIVED", "", build_now=eager_all)
        self.tab_sent_to_tech = self._create_stage_tab_widget("SAV_SENT_TO_TECH", "", build_now=eager_all)
        self.tab_returned = self._create_stage_tab_widget("SAV_RETURNED_FROM_TECH", "", build_now=eager_all)
        self.tab_closed = self._create_stage_tab_widget("SAV_CLOSED_DELIVERED", "", build_now=eager_all)
        self.tab_irreparable = self._create_stage_tab_widget("IRREPARABLE", "", build_now=eager_all)

        self._tab_index_to_stage = {
            0: "ALL",
            1: "SAV_RECEIVED",
            2: "SAV_SENT_TO_TECH",
            3: "SAV_RETURNED_FROM_TECH",
            4: "SAV_CLOSED_DELIVERED",
            5: "IRREPARABLE",
        }

        self.tabs.addTab(self.tab_all, get_duotone_icon("wrench_sav", 15), "")
        self.tabs.addTab(self.tab_received, get_duotone_icon("barcode_scan", 15), "")
        self.tabs.addTab(self.tab_sent_to_tech, get_duotone_icon("services", 15), "")
        self.tabs.addTab(self.tab_returned, get_duotone_icon("check_circle", 15), "")
        self.tabs.addTab(self.tab_closed, get_duotone_icon("truck_delivery", 15), "")
        self.tabs.addTab(self.tab_irreparable, get_duotone_icon("alert_warning", 15), "")

        sav_tab_perms = [
            (0, "tab_sav_all"),
            (1, "tab_sav_received"),
            (2, "tab_sav_atelier"),
            (3, "tab_sav_returned"),
            (4, "tab_sav_closed"),
            (5, "tab_sav_irreparable"),
        ]
        if self.current_user:
            first_visible = None
            for tab_idx, perm_key in sav_tab_perms:
                allowed = self._can_do(perm_key)
                self.tabs.setTabEnabled(tab_idx, allowed)
                self.tabs.setTabVisible(tab_idx, allowed)
                if allowed and first_visible is None:
                    first_visible = tab_idx
            if first_visible is not None:
                self.tabs.setCurrentIndex(first_visible)
                self._ensure_stage_built(self._tab_index_to_stage.get(first_visible, "ALL"))

        self.tabs.currentChanged.connect(self._on_stage_tab_changed)
        root_layout.addWidget(self.tabs, 1)

    def _create_top_header(self) -> QWidget:
        header_bar = QWidget()
        header_bar.setObjectName("SAVHeaderBar")
        header_bar.setFixedHeight(44)
        h_layout = QHBoxLayout(header_bar)
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.setSpacing(10)

        ico = QLabel()
        ico.setPixmap(get_duotone_icon("wrench_sav", 20).pixmap(20, 20))
        h_layout.addWidget(ico)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #0F172A;")
        h_layout.addWidget(self.lbl_title)

        h_layout.addStretch()

        self.txt_global_search = QLineEdit()
        self.txt_global_search.setClearButtonEnabled(True)
        self.txt_global_search.setFixedHeight(34)
        self.txt_global_search.setMinimumWidth(160)
        self.txt_global_search.setMaximumWidth(280)
        self.txt_global_search.setStyleSheet("""
            QLineEdit {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 2px 10px;
                font-size: 12px;
                color: #0F172A;
            }
            QLineEdit:focus {
                border: 1.5px solid #0E7471;
            }
        """)
        self.txt_global_search.textChanged.connect(self._on_search_changed)
        h_layout.addWidget(self.txt_global_search)

        btn_intake = QPushButton()
        btn_intake.setIcon(get_duotone_icon("wrench_sav", 15))
        btn_intake.setIconSize(QSize(15, 15))
        btn_intake.setFixedHeight(34)
        btn_intake.setStyleSheet("""
            QPushButton {
                background-color: #0E7471;
                color: #FFFFFF;
                font-weight: 700;
                font-size: 12px;
                border: none;
                border-radius: 6px;
                padding: 0 16px;
            }
            QPushButton:hover { background-color: #0A5C59; }
            QPushButton:disabled { background-color: #CBD5E1; color: #94A3B8; }
        """)
        btn_intake.setCursor(Qt.PointingHandCursor)
        btn_intake.clicked.connect(self._open_reception_dialog)
        self.btn_intake = btn_intake
        h_layout.addWidget(btn_intake)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 14))
        self.btn_refresh.setIconSize(QSize(14, 14))
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #334155;
                font-weight: 600;
                font-size: 12px;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
            }
            QPushButton:hover {
                background-color: #F1F5F9;
                color: #0E7471;
                border-color: #0E7471;
            }
        """)
        self.btn_refresh.clicked.connect(self.refresh_tickets)
        h_layout.addWidget(self.btn_refresh)

        return header_bar

    def _create_kpi_bar(self) -> QWidget:
        kpi_frame = QFrame()
        kpi_frame.setObjectName("SavHeaderKpiStrip")
        kpi_frame.setFixedHeight(38)
        kpi_frame.setStyleSheet("QFrame#SavHeaderKpiStrip { background: transparent; border: none; }")
        layout = QHBoxLayout(kpi_frame)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        def make_badge(title: str, color: str, bg: str, border: str) -> QLabel:
            lbl = QLabel(f"{title} : 0")
            lbl.setFixedHeight(32)
            lbl.setStyleSheet(f"""
                QLabel {{
                    background-color: {bg};
                    color: {color};
                    border: 1px solid {border};
                    border-radius: 6px;
                    padding: 0 12px;
                    font-size: 11px;
                    font-weight: 700;
                }}
            """)
            return lbl

        self.lbl_kpi_total = make_badge("", "#1E293B", "#FFFFFF", "#CBD5E1")
        self.lbl_kpi_received = make_badge("", "#007572", "#E6F4F1", "#A7F3D0")
        self.lbl_kpi_sent = make_badge("", "#D97706", "#FFFBEB", "#FDE68A")
        self.lbl_kpi_returned = make_badge("", "#0284C7", "#F0F9FF", "#BAE6FD")
        self.lbl_kpi_closed = make_badge("", "#16A34A", "#F0FDF4", "#BBF7D0")
        self.lbl_kpi_irreparable = make_badge("", "#DC2626", "#FEF2F2", "#FECACA")

        layout.addWidget(self.lbl_kpi_total)
        layout.addWidget(self.lbl_kpi_received)
        layout.addWidget(self.lbl_kpi_sent)
        layout.addWidget(self.lbl_kpi_returned)
        layout.addWidget(self.lbl_kpi_closed)
        layout.addWidget(self.lbl_kpi_irreparable)
        layout.addStretch()

        return kpi_frame

    def _stage_headers(self) -> List[str]:
        return [
            tr("sav.workspace.headers.ticket_no"),
            tr("sav.workspace.headers.bon"),
            tr("sav.workspace.headers.client"),
            tr("sav.workspace.headers.product"),
            tr("sav.workspace.headers.serial"),
            tr("sav.workspace.headers.warranty"),
            tr("sav.workspace.headers.symptom"),
            tr("sav.workspace.headers.atelier"),
            tr("sav.workspace.headers.date"),
            tr("sav.workspace.headers.actions"),
        ]

    def _create_stage_tab_widget(
        self, stage_filter: Optional[str], stage_title: str, build_now: bool = True
    ) -> QWidget:
        container = QWidget()
        c_layout = QVBoxLayout(container)
        c_layout.setContentsMargins(0, 6, 0, 0)
        c_layout.setSpacing(0)

        key = stage_filter or "ALL"
        self._stage_containers[key] = container
        if build_now:
            self._ensure_stage_built(key)
        return container

    def _ensure_stage_built(self, key: str) -> Optional[QTableWidget]:
        existing = self._stage_tables.get(key)
        if existing is not None:
            return existing
        container = self._stage_containers.get(key)
        if container is None:
            return None
        c_layout = container.layout()

        # Table configuration
        table = QTableWidget(0, 10)
        table.setStyleSheet(TABLE_STYLE)
        table.setHorizontalHeaderLabels(self._stage_headers())
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(42)
        table.horizontalHeader().setFixedHeight(36)
        table.horizontalHeader().setMinimumSectionSize(80)
        table.setShowGrid(True)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)

        h = table.horizontalHeader()
        for col in (0, 1, 4, 5, 7, 8):
            h.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Interactive)
        table.setColumnWidth(2, 135)  # Client
        h.setSectionResizeMode(3, QHeaderView.Stretch)  # Produit fills available space
        h.setSectionResizeMode(6, QHeaderView.Interactive)
        table.setColumnWidth(6, 165)  # Panne
        h.setSectionResizeMode(9, QHeaderView.Fixed)
        table.setColumnWidth(9, 220)  # Actions

        empty_state = QFrame()
        empty_state.setObjectName("SAVEmptyState")
        empty_state.setStyleSheet(
            "QFrame#SAVEmptyState { background-color: #FFFFFF; border: 1px dashed #CBD5E1; border-radius: 8px; }"
            "QFrame#SAVEmptyState QLabel { border: none; background: transparent; }"
        )
        es_lay = QVBoxLayout(empty_state)
        es_lay.setAlignment(Qt.AlignCenter)
        es_lay.setSpacing(8)
        es_ic = QLabel()
        es_ic.setAlignment(Qt.AlignCenter)
        es_ic.setPixmap(get_duotone_icon("wrench_sav", 38).pixmap(38, 38))
        es_lay.addWidget(es_ic)
        lbl_es_title = QLabel(tr("sav.workspace.empty_title"))
        lbl_es_title.setAlignment(Qt.AlignCenter)
        lbl_es_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        es_lay.addWidget(lbl_es_title)
        lbl_es_desc = QLabel(tr("sav.workspace.empty_desc"))
        lbl_es_desc.setAlignment(Qt.AlignCenter)
        lbl_es_desc.setWordWrap(True)
        lbl_es_desc.setStyleSheet("font-size: 12px; color: #64748B;")
        es_lay.addWidget(lbl_es_desc)

        stack = QStackedWidget()
        stack.addWidget(table)
        stack.addWidget(empty_state)
        c_layout.addWidget(stack, 1)

        self._stage_tables[key] = table
        self._stage_stacks[key] = stack
        self._stage_empty_labels[key] = (lbl_es_title, lbl_es_desc)
        return table

    def _on_stage_tab_changed(self, idx: int) -> None:
        stage_key = self._tab_index_to_stage.get(idx, "ALL")
        if stage_key not in self._stage_tables:
            self._ensure_stage_built(stage_key)
            self._update_all_stage_views()

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_title.setText(tr("sav.workspace.title"))
        self.txt_global_search.setPlaceholderText(tr("sav.workspace.search_placeholder"))
        if self.btn_intake is not None:
            self.btn_intake.setText(tr("sav.workspace.btn_intake"))
        self.btn_refresh.setText(tr("sav.workspace.btn_refresh"))

        headers = [
            tr("sav.workspace.headers.ticket_no"),
            tr("sav.workspace.headers.bon"),
            tr("sav.workspace.headers.client"),
            tr("sav.workspace.headers.product"),
            tr("sav.workspace.headers.serial"),
            tr("sav.workspace.headers.warranty"),
            tr("sav.workspace.headers.symptom"),
            tr("sav.workspace.headers.atelier"),
            tr("sav.workspace.headers.date"),
            tr("sav.workspace.headers.actions"),
        ]
        for table in self._stage_tables.values():
            table.setHorizontalHeaderLabels(headers)
        for lbl_t, lbl_d in self._stage_empty_labels.values():
            lbl_t.setText(tr("sav.workspace.empty_title"))
            lbl_d.setText(tr("sav.workspace.empty_desc"))

        self._update_all_stage_views()

    def refresh_tickets(self) -> None:
        """Loads SAV tickets asynchronously from backend (no fake/mock fallback data) and refreshes all stage tables & KPIs."""
        dm = self.data_manager

        def _fetch() -> List[Dict[str, Any]]:
            if dm and hasattr(dm, "sav"):
                try:
                    return list(dm.sav.get_all_sav_tickets() or [])
                except Exception as err:
                    logger.error(f"Error fetching SAV tickets: {err}")
            return []

        def _on_success(tickets: List[Dict[str, Any]]) -> None:
            self._all_tickets = tickets
            self._update_all_stage_views()

        def _on_loading(active: bool) -> None:
            set_loading(getattr(self, "_loading_bar", None), active)

        run_async(
            self,
            "sav_tickets",
            _fetch,
            _on_success,
            on_loading=_on_loading,
        )

    def _update_all_stage_views(self) -> None:
        """Filters tickets and updates all 6 stage table views along with counts & KPI badges."""
        search_txt = self.txt_global_search.text().strip().lower() if hasattr(self, "txt_global_search") else ""

        counts = {
            "ALL": 0,
            "SAV_RECEIVED": 0,
            "SAV_SENT_TO_TECH": 0,
            "SAV_RETURNED_FROM_TECH": 0,
            "SAV_CLOSED_DELIVERED": 0,
            "IRREPARABLE": 0,
        }

        for stage_key in (
            "ALL",
            "SAV_RECEIVED",
            "SAV_SENT_TO_TECH",
            "SAV_RETURNED_FROM_TECH",
            "SAV_CLOSED_DELIVERED",
            "IRREPARABLE",
        ):
            filtered = []
            for t in self._all_tickets:
                stage = str(t.get("Current_Stage") or t.get("Status") or "")
                res = str(t.get("Resolution_Status") or t.get("Resolution") or "")

                is_irrep = "IRREPARABLE" in res or "SCRAPPED" in res or "IRREPARABLE" in stage
                matches_stage = False

                if stage_key == "ALL":
                    matches_stage = True
                elif stage_key == "IRREPARABLE":
                    matches_stage = is_irrep
                elif stage_key == stage and not is_irrep:
                    matches_stage = True

                if not matches_stage:
                    continue

                if search_txt:
                    num = str(t.get("Ticket_Number") or t.get("SAV_Ticket_ID") or t.get("Ticket_ID") or "").lower()
                    bon = str(t.get("Bon_Reparation_Barcode") or t.get("Bon_Number") or "").lower()
                    sn = str(t.get("Serial_Number") or "").lower()
                    prod = str(t.get("Product_Name") or "").lower()
                    client = str(t.get("Client_Name") or "").lower()
                    tech = str(t.get("Technician_Name") or "").lower()
                    symp = str(t.get("Customer_Stated_Symptom") or t.get("Reported_Defect") or "").lower()
                    if not any(search_txt in f for f in (num, bon, sn, prod, client, tech, symp)):
                        continue

                filtered.append(t)

            counts[stage_key] = len(filtered)
            table = self._stage_tables.get(stage_key)
            if table is not None:
                self._populate_table(table, filtered, stage_key)

        self._stage_counts = counts

        # Update KPI Header Badges
        self.lbl_kpi_total.setText(tr("sav.workspace.kpi.total", count=len(self._all_tickets)))
        self.lbl_kpi_received.setText(tr("sav.workspace.kpi.received", count=counts.get('SAV_RECEIVED', 0)))
        self.lbl_kpi_sent.setText(tr("sav.workspace.kpi.sent", count=counts.get('SAV_SENT_TO_TECH', 0)))
        self.lbl_kpi_returned.setText(tr("sav.workspace.kpi.returned", count=counts.get('SAV_RETURNED_FROM_TECH', 0)))
        self.lbl_kpi_closed.setText(tr("sav.workspace.kpi.closed", count=counts.get('SAV_CLOSED_DELIVERED', 0)))
        self.lbl_kpi_irreparable.setText(tr("sav.workspace.kpi.irreparable", count=counts.get('IRREPARABLE', 0)))

        # Update Tab Titles with Live Badges (clean, minimal wording)
        if hasattr(self, "tabs"):
            self.tabs.setTabText(0, tr("sav.workspace.tabs.all", count=counts.get('ALL', 0)))
            self.tabs.setTabText(1, tr("sav.workspace.tabs.received", count=counts.get('SAV_RECEIVED', 0)))
            self.tabs.setTabText(2, tr("sav.workspace.tabs.atelier", count=counts.get('SAV_SENT_TO_TECH', 0)))
            self.tabs.setTabText(3, tr("sav.workspace.tabs.returned", count=counts.get('SAV_RETURNED_FROM_TECH', 0)))
            self.tabs.setTabText(4, tr("sav.workspace.tabs.closed", count=counts.get('SAV_CLOSED_DELIVERED', 0)))
            self.tabs.setTabText(5, tr("sav.workspace.tabs.irreparable", count=counts.get('IRREPARABLE', 0)))

    def _populate_table(self, table: QTableWidget, tickets: List[Dict[str, Any]], stage_context: str) -> None:
        stack = self._stage_stacks.get(stage_context)
        if stack is not None:
            stack.setCurrentIndex(0 if tickets else 1)
        table.setRowCount(0)
        table.setRowCount(len(tickets))

        for row, t in enumerate(tickets):
            t_num = str(t.get("Ticket_Number") or f"SAV-{t.get('SAV_Ticket_ID') or t.get('Ticket_ID')}")
            b_code = str(t.get("Bon_Reparation_Barcode") or t.get("Bon_Number") or f"BREP-{t.get('SAV_Ticket_ID') or t.get('Ticket_ID')}")
            client = str(t.get("Client_Name") or tr("sav.workspace.default_client"))
            prod = str(t.get("Product_Name") or "")
            brand = str(t.get("Brand_Mark") or "")
            sn = str(t.get("Serial_Number") or "")
            is_warr = bool(t.get("Is_Under_Warranty") or str(t.get("Warranty_Status")).upper() == "IN_WARRANTY")
            symp = str(t.get("Customer_Stated_Symptom") or t.get("Reported_Defect") or "")
            tech = str(t.get("Technician_Name") or tr("sav.workspace.unassigned_tech"))
            dt_raw = str(t.get("Reception_Date") or "")[:16]

            # 0. N° Ticket
            it_num = QTableWidgetItem(t_num)
            it_num.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_num.setForeground(QColor("#007572"))
            table.setItem(row, 0, it_num)

            # 1. Code Bon
            it_bon = QTableWidgetItem(b_code)
            it_bon.setFont(QFont("Courier New", 9, QFont.Bold))
            table.setItem(row, 1, it_bon)

            # 2. Client
            it_client = QTableWidgetItem(client)
            table.setItem(row, 2, it_client)

            # 3. Produit
            p_display = f"{brand} {prod}".strip() if brand and brand not in prod else prod
            it_prod = QTableWidgetItem(p_display)
            it_prod.setToolTip(p_display)
            table.setItem(row, 3, it_prod)

            # 4. N° de Série
            it_sn = QTableWidgetItem(sn)
            it_sn.setFont(QFont("Courier New", 9, QFont.Bold))
            it_sn.setForeground(QColor("#0F172A"))
            table.setItem(row, 4, it_sn)

            # 5. Garantie Badge
            w_text = tr("sav.workspace.warranty_yes") if is_warr else tr("sav.workspace.warranty_no")
            w_color = "#16A34A" if is_warr else "#64748B"
            it_warr = QTableWidgetItem(w_text)
            it_warr.setTextAlignment(Qt.AlignCenter)
            it_warr.setFont(QFont("Segoe UI", 8, QFont.Bold))
            it_warr.setForeground(QColor(w_color))
            table.setItem(row, 5, it_warr)

            # 6. Symptôme
            it_symp = QTableWidgetItem(symp)
            it_symp.setToolTip(symp)
            table.setItem(row, 6, it_symp)

            # 7. Technicien
            it_tech = QTableWidgetItem(tech)
            table.setItem(row, 7, it_tech)

            # 8. Date Réception
            it_dt = QTableWidgetItem(dt_raw)
            it_dt.setTextAlignment(Qt.AlignCenter)
            table.setItem(row, 8, it_dt)

            # 9. Context-sensitive Action Cell
            act_widget = ActionCellWidget()
            stage = str(t.get("Current_Stage") or "")
            res = str(t.get("Resolution_Status") or "")
            is_irrep = "IRREPARABLE" in res or "SCRAPPED" in res

            if is_irrep:
                act_widget.add_action_button(
                    tr("sav.workspace.actions.avoir"),
                    "#DC2626",
                    lambda checked=False, t_copy=t: self._show_ticket_details(t_copy),
                    tr("sav.workspace.actions.avoir_tip"),
                )
            elif stage == "SAV_RECEIVED":
                act_widget.add_action_button(
                    tr("sav.workspace.actions.reprise"),
                    "#007572",
                    lambda checked=False, t_copy=t: self._open_reception_resolution_dialog(t_copy),
                    tr("sav.workspace.actions.reprise_tip"),
                )
                act_widget.add_action_button(
                    tr("sav.workspace.actions.atelier"),
                    "#D97706",
                    lambda checked=False, t_copy=t: self._open_dispatch_dialog(t_copy),
                    tr("sav.workspace.actions.atelier_tip"),
                )
                act_widget.add_action_button(
                    tr("sav.workspace.actions.irreparable"),
                    "#DC2626",
                    lambda checked=False, t_copy=t: self._declare_irreparable(t_copy),
                    tr("sav.workspace.actions.irreparable_tip"),
                )
            elif stage == "SAV_SENT_TO_TECH":
                act_widget.add_action_button(
                    tr("sav.workspace.actions.retour"),
                    "#0284C7",
                    lambda checked=False, t_copy=t: self._open_return_dialog(t_copy),
                    tr("sav.workspace.actions.retour_tip"),
                )
                act_widget.add_action_button(
                    tr("sav.workspace.actions.irreparable"),
                    "#DC2626",
                    lambda checked=False, t_copy=t: self._declare_irreparable(t_copy),
                    tr("sav.workspace.actions.irreparable_tip"),
                )
            elif stage == "SAV_RETURNED_FROM_TECH":
                act_widget.add_action_button(
                    tr("sav.workspace.actions.remettre"),
                    "#16A34A",
                    lambda checked=False, t_copy=t: self._deliver_to_client(t_copy),
                    tr("sav.workspace.actions.remettre_tip"),
                )
                act_widget.add_action_button(
                    tr("sav.workspace.actions.irreparable"),
                    "#DC2626",
                    lambda checked=False, t_copy=t: self._declare_irreparable(t_copy),
                    tr("sav.workspace.actions.irreparable_tip"),
                )
            elif stage == "SAV_CLOSED_DELIVERED":
                act_widget.add_action_button(
                    tr("sav.workspace.actions.details"),
                    "#16A34A",
                    lambda checked=False, t_copy=t: self._show_ticket_details(t_copy),
                    tr("sav.workspace.actions.details_tip"),
                )

            # Global "Bon" receipt print button available on all active cards
            act_widget.add_action_button(
                tr("sav.workspace.actions.bon"),
                "#64748B",
                lambda checked=False, t_copy=t: self._print_bon_reparation(t_copy),
                tr("sav.workspace.actions.bon_tip"),
            )

            table.setCellWidget(row, 9, act_widget)

    def _on_search_changed(self, text: str) -> None:
        self._update_all_stage_views()
