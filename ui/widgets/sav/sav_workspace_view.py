# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/sav_workspace_view.py
=================================================
Dedicated Multi-Tab Service Après-Vente (SAV) & Réparations Workspace.
Separates each repair ticket status (حالة طلب) into its own full-screen dedicated tab:
  - Tab 0: 📋 Toutes les Demandes (Global overview)
  - Tab 1: 📥 1. Réception Client (Dépôt) [SAV_RECEIVED]
  - Tab 2: 🔧 2. En Atelier / Réparateur [SAV_SENT_TO_TECH]
  - Tab 3: ✅ 3. Prêt pour Restitution [SAV_RETURNED_FROM_TECH]
  - Tab 4: 📦 4. Clôturés & Livrés [SAV_CLOSED_DELIVERED]
  - Tab 5: ⚠️ 5. Appareils Irréparables [IRREPARABLE_COMPENSATED]
"""

from decimal import Decimal
import logging
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from .sav_kanban_view import IrreparableDefectModal, SAVReceptionDialog

logger = logging.getLogger("StockLamPlus.SAVWorkspace")

TABLE_STYLE = """
    QTableWidget {
        background-color: #FFFFFF;
        border: none;
        border-top: 1px solid #E2E8F0;
        gridline-color: #F1F5F9;
        font-size: 12px;
        color: #0F172A;
        selection-background-color: #E6F4F1;
        selection-color: #0E7471;
    }
    QHeaderView::section {
        background-color: #F8FAFC;
        color: #475569;
        font-size: 11px;
        font-weight: 700;
        border: none;
        border-bottom: 1px solid #CBD5E1;
        padding: 6px 10px;
    }
"""


class SAVReceptionResolutionDialog(QDialog):
    """Minimal modal dialog for resolving a ticket at SAV Réception."""

    def __init__(self, ticket: Dict[str, Any], default_price: float = 0.0, parent=None):
        super().__init__(parent)
        self.ticket = ticket
        self.selected_mode = "GOOD_RESTOCK_CASH_REFUND"
        self.refund_amount = float(default_price or 0.0)
        self.notes = ""

        self.setMinimumWidth(320)
        self.setStyleSheet("""
            QDialog { background-color: #FFFFFF; color: #0F172A; }
            QLabel { border: none; background: transparent; color: #334155; font-size: 12px; font-weight: 600; }
            QComboBox, QDoubleSpinBox, QLineEdit {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 5px 10px;
                color: #0F172A;
                min-height: 24px;
            }
            QComboBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {
                border: 1.5px solid #0E7471;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        self.lbl_info = QLabel()
        self.lbl_info.setStyleSheet("color: #0F172A; font-size: 12.5px; border: none; background: transparent;")
        layout.addWidget(self.lbl_info)

        self.lbl_decision = QLabel()
        layout.addWidget(self.lbl_decision)
        self.cbo_mode = QComboBox()
        self.cbo_mode.setFixedHeight(36)
        self.cbo_mode.addItem("", "GOOD_RESTOCK_CASH_REFUND")
        self.cbo_mode.addItem("", "DAMAGED_CASH_REFUND")
        self.cbo_mode.addItem("", "DAMAGED_VIRTUAL_VERSEMENT")
        layout.addWidget(self.cbo_mode)

        self.lbl_amount = QLabel()
        layout.addWidget(self.lbl_amount)
        self.spin_amount = QDoubleSpinBox()
        self.spin_amount.setFixedHeight(36)
        self.spin_amount.setRange(1.0, 99_999_999.0)
        self.spin_amount.setDecimals(2)
        self.spin_amount.setValue(max(1.0, float(default_price or 1000.0)))
        layout.addWidget(self.spin_amount)

        self.lbl_note = QLabel()
        layout.addWidget(self.lbl_note)
        self.txt_notes = QLineEdit()
        self.txt_notes.setFixedHeight(36)
        layout.addWidget(self.txt_notes)

        btns = QHBoxLayout()
        btns.setContentsMargins(0, 6, 0, 0)
        btns.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #334155; font-weight: 600; "
            "border: 1px solid #CBD5E1; border-radius: 6px; padding: 0 16px; }"
            "QPushButton:hover { background: #F1F5F9; }"
        )
        self.btn_cancel.clicked.connect(self.reject)
        btns.addWidget(self.btn_cancel)

        self.btn_ok = QPushButton()
        self.btn_ok.setFixedHeight(36)
        self.btn_ok.setCursor(Qt.PointingHandCursor)
        self.btn_ok.setStyleSheet(
            "QPushButton { background-color: #0E7471; color: #FFFFFF; font-weight: 700; "
            "border: none; border-radius: 6px; padding: 0 18px; }"
            "QPushButton:hover { background-color: #0A5C59; }"
        )
        self.btn_ok.clicked.connect(self._on_confirm)
        btns.addWidget(self.btn_ok)
        layout.addLayout(btns)

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("sav.resolution_dialog.title", ticket=self.ticket.get('Ticket_Number', '')))
        client_name = self.ticket.get('Client_Name') or tr("sav.resolution_dialog.client_fallback")
        self.lbl_info.setText(
            f"<b>{self.ticket.get('Ticket_Number', '')}</b>  |  "
            f"{client_name}  |  "
            f"{self.ticket.get('Product_Name', '')}"
        )
        self.lbl_decision.setText(tr("sav.resolution_dialog.lbl_decision"))
        mode_keys = {
            "GOOD_RESTOCK_CASH_REFUND": "sav.resolution_dialog.mode_good",
            "DAMAGED_CASH_REFUND": "sav.resolution_dialog.mode_damaged_cash",
            "DAMAGED_VIRTUAL_VERSEMENT": "sav.resolution_dialog.mode_damaged_wallet",
        }
        for i in range(self.cbo_mode.count()):
            code = self.cbo_mode.itemData(i)
            if code in mode_keys:
                self.cbo_mode.setItemText(i, tr(mode_keys[code]))
        self.lbl_amount.setText(tr("sav.resolution_dialog.lbl_amount"))
        self.spin_amount.setSuffix(tr("sav.resolution_dialog.amount_suffix"))
        self.lbl_note.setText(tr("sav.resolution_dialog.lbl_note"))
        self.txt_notes.setPlaceholderText(tr("sav.resolution_dialog.note_placeholder"))
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_ok.setText(tr("sav.resolution_dialog.btn_validate"))

    def _on_confirm(self) -> None:
        self.selected_mode = str(self.cbo_mode.currentData() or "GOOD_RESTOCK_CASH_REFUND")
        self.refund_amount = float(self.spin_amount.value())
        self.notes = self.txt_notes.text().strip()
        self.accept()


class ActionCellWidget(QWidget):
    """Container widget embedding stage-specific action buttons cleanly inside table cells."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(4, 2, 4, 2)
        self.layout.setSpacing(6)
        self.layout.setAlignment(Qt.AlignCenter)

    def add_action_button(self, text: str, color: str, callback, tooltip: str = "", enabled: bool = True) -> QPushButton:
        btn = QPushButton(text)
        btn.setFixedHeight(28)
        btn.setEnabled(enabled)
        btn.setCursor(Qt.PointingHandCursor if enabled else Qt.ForbiddenCursor)
        effective_tooltip = tooltip or text
        if not enabled:
            effective_tooltip = f"{effective_tooltip}{tr('sav.workspace.unauthorized_suffix')}"
        btn.setToolTip(effective_tooltip)
        if enabled:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: #FFFFFF;
                    color: {color};
                    border: 1.2px solid {color};
                    border-radius: 4px;
                    padding: 2px 8px;
                    font-size: 10px;
                    font-weight: 700;
                }}
                QPushButton:hover {{
                    background-color: {color};
                    color: #FFFFFF;
                }}
                QPushButton:pressed {{
                    background-color: {color};
                }}
            """)
        else:
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #F1F5F9;
                    color: #94A3B8;
                    border: 1px solid #CBD5E1;
                    border-radius: 4px;
                    padding: 2px 8px;
                    font-size: 10px;
                    font-weight: 700;
                }
            """)
        btn.clicked.connect(callback)
        self.layout.addWidget(btn)
        return btn


class SAVWorkspaceTab(QWidget):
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
        self._stage_counts: Dict[str, int] = {}
        self.btn_intake: Optional[QPushButton] = None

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
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_tickets()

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

        # 2. Clean Underline Tabs (one dedicated tab per stage)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("SAVTabWidget")
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setObjectName("SAVTabBar")
        self.tabs.setIconSize(QSize(15, 15))

        self.tab_all = self._create_stage_tab_widget(None, "")
        self.tab_received = self._create_stage_tab_widget("SAV_RECEIVED", "")
        self.tab_sent_to_tech = self._create_stage_tab_widget("SAV_SENT_TO_TECH", "")
        self.tab_returned = self._create_stage_tab_widget("SAV_RETURNED_FROM_TECH", "")
        self.tab_closed = self._create_stage_tab_widget("SAV_CLOSED_DELIVERED", "")
        self.tab_irreparable = self._create_stage_tab_widget("IRREPARABLE", "")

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

        self.lbl_kpi_total = make_badge("Total Demandes", "#1E293B", "#FFFFFF", "#CBD5E1")
        self.lbl_kpi_received = make_badge("En Dépôt", "#007572", "#E6F4F1", "#A7F3D0")
        self.lbl_kpi_sent = make_badge("En Atelier", "#D97706", "#FFFBEB", "#FDE68A")
        self.lbl_kpi_returned = make_badge("Prêts Restitution", "#0284C7", "#F0F9FF", "#BAE6FD")
        self.lbl_kpi_closed = make_badge("Clôturés", "#16A34A", "#F0FDF4", "#BBF7D0")
        self.lbl_kpi_irreparable = make_badge("Irréparables", "#DC2626", "#FEF2F2", "#FECACA")

        layout.addWidget(self.lbl_kpi_total)
        layout.addWidget(self.lbl_kpi_received)
        layout.addWidget(self.lbl_kpi_sent)
        layout.addWidget(self.lbl_kpi_returned)
        layout.addWidget(self.lbl_kpi_closed)
        layout.addWidget(self.lbl_kpi_irreparable)
        layout.addStretch()

        return kpi_frame

    def _create_stage_tab_widget(self, stage_filter: Optional[str], stage_title: str) -> QWidget:
        container = QWidget()
        c_layout = QVBoxLayout(container)
        c_layout.setContentsMargins(0, 6, 0, 0)
        c_layout.setSpacing(0)

        # Table configuration
        table = QTableWidget(0, 10)
        table.setStyleSheet(TABLE_STYLE)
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

        c_layout.addWidget(table, 1)

        key = stage_filter or "ALL"
        self._stage_tables[key] = table
        return container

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

        self._update_all_stage_views()

    def refresh_tickets(self) -> None:
        """Loads SAV tickets strictly from backend (no fake/mock fallback data) and refreshes all stage tables & KPIs."""
        tickets: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "sav"):
            try:
                tickets = self.data_manager.sav.get_all_sav_tickets() or []
            except Exception as err:
                logger.error(f"Error fetching SAV tickets: {err}")
                tickets = []

        self._all_tickets = tickets
        self._update_all_stage_views()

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

        for stage_key, table in self._stage_tables.items():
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

    def _open_reception_dialog(self) -> None:
        dlg = SAVReceptionDialog(data_manager=self.data_manager, parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.created_ticket:
            QMessageBox.information(
                self,
                tr("sav.workspace.dialogs.reception_saved_title"),
                tr(
                    "sav.workspace.dialogs.reception_saved_msg",
                    ticket=dlg.created_ticket.get('ticket_number'),
                    bon=dlg.created_ticket.get('bon_reparation_barcode'),
                    serial=dlg.created_ticket.get('serial_number'),
                ),
            )
            self.refresh_tickets()
            self.tabs.setCurrentIndex(1)  # Focus on Réception tab

    def _open_reception_resolution_dialog(self, ticket: Dict[str, Any]) -> None:
        t_id = ticket.get("SAV_Ticket_ID") or ticket.get("Ticket_ID") or ticket.get("ticket_id")
        price = float(
            ticket.get("Purchase_Price")
            or ticket.get("Unit_Price_TTC")
            or ticket.get("Selling_Price_TTC")
            or 0.0
        )
        dlg = SAVReceptionResolutionDialog(ticket, default_price=price, parent=self)
        if dlg.exec() == QDialog.Accepted:
            try:
                if self.data_manager and hasattr(self.data_manager, "sav"):
                    u_id = int((self.current_user or {}).get("User_ID") or 1)
                    self.data_manager.sav.process_sav_reception_resolution(
                        sav_ticket_id=int(t_id),
                        admin_user_id=u_id,
                        resolution_mode=dlg.selected_mode,
                        refund_amount=Decimal(str(dlg.refund_amount)),
                        cash_session_id=1,
                        notes=dlg.notes,
                    )
                else:
                    ticket["Current_Stage"] = "SAV_CLOSED_DELIVERED"
                    ticket["Resolution_Status"] = dlg.selected_mode

                amt_str = format_money(dlg.refund_amount)
                if dlg.selected_mode == "GOOD_RESTOCK_CASH_REFUND":
                    msg = tr("sav.workspace.dialogs.res_good_msg", amount=amt_str)
                elif dlg.selected_mode == "DAMAGED_CASH_REFUND":
                    msg = tr("sav.workspace.dialogs.res_damaged_cash_msg", amount=amt_str)
                else:
                    msg = tr("sav.workspace.dialogs.res_damaged_wallet_msg", amount=amt_str)
                QMessageBox.information(self, tr("sav.workspace.dialogs.res_saved_title"), msg)
                self.refresh_tickets()
            except Exception as err:
                QMessageBox.critical(self, tr("sav.workspace.dialogs.res_error_title"), str(err))

    def _open_dispatch_dialog(self, ticket: Dict[str, Any]) -> None:
        t_id = ticket.get("SAV_Ticket_ID") or ticket.get("Ticket_ID") or ticket.get("ticket_id")
        tech_name, ok = QInputDialog.getText(
            self,
            tr("sav.workspace.dialogs.dispatch_title"),
            tr("sav.workspace.dialogs.dispatch_prompt", ticket=ticket.get('Ticket_Number')),
            QLineEdit.Normal,
            "",
        )
        if not ok or not tech_name.strip():
            return

        try:
            if self.data_manager and hasattr(self.data_manager, "sav"):
                u_id = int((self.current_user or {}).get("User_ID") or 1)
                self.data_manager.sav.dispatch_to_technician(
                    sav_ticket_id=int(t_id),
                    technician_id=None,
                    user_id=u_id,
                    notes=tr("sav.workspace.dialogs.dispatch_note_prefix", tech=tech_name.strip()),
                )
            else:
                ticket["Current_Stage"] = "SAV_SENT_TO_TECH"
                ticket["Technician_Name"] = tech_name.strip()

            QMessageBox.information(
                self,
                tr("sav.workspace.dialogs.dispatch_success_title"),
                tr("sav.workspace.dialogs.dispatch_success_msg", tech=tech_name.strip()),
            )
            self.refresh_tickets()
            self.tabs.setCurrentIndex(2)  # Focus on En Atelier tab
        except Exception as err:
            QMessageBox.critical(self, tr("sav.workspace.dialogs.dispatch_error_title"), str(err))

    def _open_return_dialog(self, ticket: Dict[str, Any]) -> None:
        t_id = ticket.get("SAV_Ticket_ID") or ticket.get("Ticket_ID") or ticket.get("ticket_id")
        diag, ok = QInputDialog.getText(
            self,
            tr("sav.workspace.dialogs.return_title"),
            tr("sav.workspace.dialogs.return_prompt", ticket=ticket.get('Ticket_Number')),
            QLineEdit.Normal,
            "",
        )
        if not ok or not diag.strip():
            return

        try:
            if self.data_manager and hasattr(self.data_manager, "sav"):
                u_id = int((self.current_user or {}).get("User_ID") or 1)
                self.data_manager.sav.record_technician_return(
                    sav_ticket_id=int(t_id),
                    resolution_status="REPAIRED",
                    diagnostic_summary=diag.strip(),
                    user_id=u_id,
                )
            else:
                ticket["Current_Stage"] = "SAV_RETURNED_FROM_TECH"
                ticket["Resolution_Status"] = "REPAIRED"

            QMessageBox.information(
                self,
                tr("sav.workspace.dialogs.return_success_title"),
                tr("sav.workspace.dialogs.return_success_msg"),
            )
            self.refresh_tickets()
            self.tabs.setCurrentIndex(3)  # Focus on Prêts tab
        except Exception as err:
            QMessageBox.critical(self, tr("sav.workspace.dialogs.return_error_title"), str(err))

    def _deliver_to_client(self, ticket: Dict[str, Any]) -> None:
        t_id = ticket.get("SAV_Ticket_ID") or ticket.get("Ticket_ID") or ticket.get("ticket_id")
        reply = QMessageBox.question(
            self,
            tr("sav.workspace.dialogs.deliver_title"),
            tr(
                "sav.workspace.dialogs.deliver_confirm",
                client=ticket.get('Client_Name'),
                ticket=ticket.get('Ticket_Number'),
                serial=ticket.get('Serial_Number'),
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply != QMessageBox.Yes:
            return

        try:
            if self.data_manager and hasattr(self.data_manager, "sav"):
                u_id = int((self.current_user or {}).get("User_ID") or 1)
                self.data_manager.sav.deliver_repaired_to_client(
                    sav_ticket_id=int(t_id),
                    user_id=u_id,
                )
            else:
                ticket["Current_Stage"] = "SAV_CLOSED_DELIVERED"
                ticket["Resolution_Status"] = "REPAIRED"

            QMessageBox.information(
                self,
                tr("sav.workspace.dialogs.deliver_success_title"),
                tr("sav.workspace.dialogs.deliver_success_msg"),
            )
            self.refresh_tickets()
            self.tabs.setCurrentIndex(4)  # Focus on Clôturés tab
        except Exception as err:
            QMessageBox.critical(self, tr("sav.workspace.dialogs.deliver_error_title"), str(err))

    def _declare_irreparable(self, ticket: Dict[str, Any]) -> None:
        t_id = ticket.get("SAV_Ticket_ID") or ticket.get("Ticket_ID") or ticket.get("ticket_id")
        price = float(
            ticket.get("Purchase_Price")
            or ticket.get("Unit_Price_TTC")
            or ticket.get("Selling_Price_TTC")
            or 80000.0
        )

        dlg = IrreparableDefectModal(
            ticket_id=str(ticket.get("Ticket_Number") or t_id),
            client_name=str(ticket.get("Client_Name") or tr("sav.workspace.dialogs.client_fallback")),
            appliance_model=str(ticket.get("Product_Name") or tr("sav.workspace.dialogs.appliance_fallback")),
            purchase_price=price,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted and dlg.compensation_confirmed:
            try:
                if self.data_manager and hasattr(self.data_manager, "sav"):
                    u_id = int((self.current_user or {}).get("User_ID") or 1)
                    self.data_manager.sav.process_irreparable_compensation(
                        sav_ticket_id=int(t_id),
                        admin_user_id=u_id,
                        compensation_amount=Decimal(str(dlg.compensation_amount)),
                    )
                else:
                    ticket["Current_Stage"] = "SAV_CLOSED_DELIVERED"
                    ticket["Resolution_Status"] = "IRREPARABLE_COMPENSATED"

                QMessageBox.information(
                    self,
                    tr("sav.workspace.dialogs.irrep_success_title"),
                    tr("sav.workspace.dialogs.irrep_success_msg", amount=format_money(dlg.compensation_amount)),
                )
                self.refresh_tickets()
                self.tabs.setCurrentIndex(5)  # Focus on Irréparables tab
            except Exception as err:
                QMessageBox.critical(self, tr("sav.workspace.dialogs.irrep_error_title"), str(err))

    def _print_bon_reparation(self, ticket: Dict[str, Any]) -> None:
        from ui.widgets.appliance_desks.bon_pdf_export import export_sav_bon_to_pdf

        warranty_str = tr("sav.workspace.warranty_full_yes") if ticket.get('Is_Under_Warranty') else tr("sav.workspace.warranty_no")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle(tr("sav.workspace.dialogs.bon_title"))
        box.setText(
            tr(
                "sav.workspace.dialogs.bon_body",
                ticket=ticket.get('Ticket_Number'),
                bon=ticket.get('Bon_Reparation_Barcode'),
                client=ticket.get('Client_Name'),
                product=ticket.get('Product_Name'),
                serial=ticket.get('Serial_Number'),
                warranty=warranty_str,
                symptom=ticket.get('Customer_Stated_Symptom'),
                date=str(ticket.get('Reception_Date'))[:16],
            )
        )
        btn_pdf = box.addButton("PDF", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Ok)
        box.exec()
        if box.clickedButton() == btn_pdf:
            export_sav_bon_to_pdf(self.data_manager, ticket, parent_widget=self)

    def _show_ticket_details(self, ticket: Dict[str, Any]) -> None:
        QMessageBox.information(
            self,
            tr("sav.workspace.dialogs.details_title", ticket=ticket.get('Ticket_Number')),
            tr(
                "sav.workspace.dialogs.details_body",
                ticket=ticket.get('Ticket_Number'),
                bon=ticket.get('Bon_Reparation_Barcode'),
                client=ticket.get('Client_Name'),
                product=ticket.get('Product_Name'),
                serial=ticket.get('Serial_Number'),
                stage=ticket.get('Current_Stage'),
                resolution=ticket.get('Resolution_Status'),
                tech=ticket.get('Technician_Name'),
                symptom=ticket.get('Customer_Stated_Symptom'),
                date=str(ticket.get('Reception_Date'))[:16],
            ),
        )
