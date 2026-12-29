# -*- coding: utf-8 -*-
"""4-stage SAV Kanban board widget (`SAVKanbanWidget`)."""

from decimal import Decimal
from typing import Any, Dict, List
from ui.formatting import format_money
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMessageBox, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)
from i18n import get_translator, is_rtl, tr
from ui.icons import get_duotone_icon

from ._modals import IrreparableDefectModal, logger
from ._reception_dialog import SAVReceptionDialog

class SAVKanbanWidget(QWidget):
    """Four-Stage Kanban Pipeline View for After-Sales Appliance Repairs (SAV / Réparation)."""

    def __init__(self, data_manager=None, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self._columns: Dict[str, QWidget] = {}
        self._column_headers: Dict[str, tuple] = {}
        self.setStyleSheet(
            """
            QFrame#SAVTopBar, QFrame#KanbanCol {
                background-color: #FFFFFF;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
            }
            QLabel {
                border: none;
                background: transparent;
                color: #1E293B;
            }
            """
        )
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_tickets()

    def _init_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(10, 10, 10, 10)
        root_layout.setSpacing(10)

        # Top Action Bar
        top_bar = QFrame()
        top_bar.setObjectName("SAVTopBar")
        top_bar.setFixedHeight(52)
        tb_layout = QHBoxLayout(top_bar)
        tb_layout.setContentsMargins(14, 0, 14, 0)
        tb_layout.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_duotone_icon("wrench_sav", 20).pixmap(QSize(20, 20)))
        tb_layout.addWidget(icon_lbl)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #0F172A;")
        tb_layout.addWidget(self.lbl_title)
        tb_layout.addStretch()

        self.btn_new_sav = QPushButton()
        self.btn_new_sav.setCursor(Qt.PointingHandCursor)
        self.btn_new_sav.setFixedHeight(34)
        self.btn_new_sav.setStyleSheet(
            "QPushButton { background: #0E7471; color: white; font-weight: 700; font-size: 12px; min-height: 0px; padding: 4px 14px; border: none; border-radius: 6px; }"
            "QPushButton:hover { background: #0A5E5C; }"
        )
        self.btn_new_sav.clicked.connect(self._open_reception_dialog)
        tb_layout.addWidget(self.btn_new_sav)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 14))
        self.btn_refresh.setIconSize(QSize(14, 14))
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #334155; font-weight: 600; font-size: 12px; min-height: 0px; padding: 4px 12px; border: 1px solid #CBD5E1; border-radius: 6px; }"
            "QPushButton:hover { background: #F1F5F9; color: #0E7471; border-color: #0E7471; }"
        )
        self.btn_refresh.clicked.connect(self.refresh_tickets)
        tb_layout.addWidget(self.btn_refresh)
        root_layout.addWidget(top_bar)

        # 4-Column Kanban Board
        board_layout = QHBoxLayout()
        board_layout.setSpacing(10)

        col1 = self._create_kanban_column("SAV_RECEIVED", "sav.kanban.col_received", "#0E7471")
        col2 = self._create_kanban_column("SAV_SENT_TO_TECH", "sav.kanban.col_atelier", "#D97706")
        col3 = self._create_kanban_column("SAV_RETURNED_FROM_TECH", "sav.kanban.col_returned", "#0284C7")
        col4 = self._create_kanban_column("SAV_CLOSED_DELIVERED", "sav.kanban.col_closed", "#16A34A")

        self._columns = {
            "SAV_RECEIVED": col1,
            "SAV_SENT_TO_TECH": col2,
            "SAV_RETURNED_FROM_TECH": col3,
            "SAV_CLOSED_DELIVERED": col4,
        }

        board_layout.addWidget(col1)
        board_layout.addWidget(col2)
        board_layout.addWidget(col3)
        board_layout.addWidget(col4)
        root_layout.addLayout(board_layout, stretch=1)

    def _create_kanban_column(self, stage_key: str, title_key: str, accent_color: str) -> QWidget:
        col = QFrame()
        col.setObjectName("KanbanCol")
        col.setProperty("accentColor", accent_color)
        c_layout = QVBoxLayout(col)
        c_layout.setContentsMargins(12, 12, 12, 12)
        c_layout.setSpacing(10)

        header = QLabel(tr(title_key))
        header.setStyleSheet(
            f"font-size: 12px; font-weight: 800; color: {accent_color}; "
            f"padding-bottom: 8px; border-bottom: 2px solid {accent_color};"
        )
        c_layout.addWidget(header)
        self._column_headers[stage_key] = (header, title_key)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll_content = QWidget()
        scroll_content.setStyleSheet("background: transparent;")
        cards_layout = QVBoxLayout(scroll_content)
        cards_layout.setContentsMargins(0, 2, 0, 2)
        cards_layout.setSpacing(10)
        cards_layout.addStretch()
        scroll.setWidget(scroll_content)
        c_layout.addWidget(scroll)
        return col

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_title.setText(tr("sav.kanban.title"))
        self.btn_new_sav.setText(tr("sav.kanban.btn_intake"))
        self.btn_refresh.setText(tr("sav.kanban.btn_refresh"))
        for hdr_lbl, key in self._column_headers.values():
            hdr_lbl.setText(tr(key))
        if hasattr(self, "_columns") and self._columns:
            self.refresh_tickets()

    def _clear_column_cards(self, col: QWidget) -> None:
        scroll = col.findChild(QScrollArea)
        if not scroll:
            return
        layout = scroll.widget().layout()
        while layout.count() > 1:
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def refresh_tickets(self) -> None:
        for col in self._columns.values():
            self._clear_column_cards(col)

        tickets: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "sav"):
            try:
                tickets = self.data_manager.sav.get_all_sav_tickets() or []
            except Exception as err:
                logger.error(f"Error fetching SAV tickets: {err}")
                tickets = []

        for t in tickets:
            stage = str(t.get("Current_Stage") or "SAV_RECEIVED")
            col = self._columns.get(stage, self._columns["SAV_RECEIVED"])
            self._add_ticket_card(col, t)

    def _add_ticket_card(self, column: QWidget, t: Dict[str, Any]) -> None:
        scroll = column.findChild(QScrollArea)
        container = scroll.widget()
        layout = container.layout()
        accent = column.property("accentColor") or "#0E7471"

        border_side = "border-right" if is_rtl() else "border-left"
        card = QFrame()
        card.setObjectName("SAVTicketCard")
        card.setStyleSheet(
            f"""
            QFrame#SAVTicketCard {{
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                {border_side}: 3px solid {accent};
                border-radius: 6px;
            }}
            QLabel {{
                border: none;
                background: transparent;
            }}
            """
        )
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(12, 10, 12, 10)
        c_layout.setSpacing(6)

        ticket_no = str(t.get("Ticket_Number") or "")
        client = str(t.get("Client_Name") or "")
        model = str(t.get("Product_Name") or "")
        serial_no = str(t.get("Serial_Number") or "")
        symptom = str(t.get("Customer_Stated_Symptom") or "")
        stage = str(t.get("Current_Stage") or "SAV_RECEIVED")
        tid = int(t.get("SAV_Ticket_ID") or 0)

        top_row = QHBoxLayout()
        t_lbl = QLabel(f"<b>{ticket_no}</b> — {client}")
        t_lbl.setStyleSheet("color: #0F172A; font-size: 12px;")
        top_row.addWidget(t_lbl)
        top_row.addStretch()

        sn_badge = QLabel(serial_no)
        sn_badge.setStyleSheet(
            "font-family: Consolas, monospace; font-size: 10px; font-weight: 700; "
            "color: #0E7471; background-color: #E6F4F1; border-radius: 3px; padding: 2px 6px;"
        )
        top_row.addWidget(sn_badge)
        c_layout.addLayout(top_row)

        prod_lbl = QLabel(tr("sav.kanban.card_appliance", model=model))
        prod_lbl.setWordWrap(True)
        prod_lbl.setStyleSheet("color: #334155; font-size: 11.5px;")
        c_layout.addWidget(prod_lbl)

        sym_lbl = QLabel(tr("sav.kanban.card_symptom", symptom=symptom))
        sym_lbl.setWordWrap(True)
        sym_lbl.setStyleSheet("color: #64748B; font-size: 11px;")
        c_layout.addWidget(sym_lbl)

        if stage == "SAV_RECEIVED":
            btn_send = QPushButton(tr("sav.kanban.btn_to_tech"))
            btn_send.setCursor(Qt.PointingHandCursor)
            btn_send.setFixedHeight(30)
            btn_send.setStyleSheet(
                "QPushButton { background: #FFFFFF; color: #334155; font-weight: 700; font-size: 11px; min-height: 0px; padding: 4px 8px; border: 1px solid #CBD5E1; border-radius: 5px; }"
                "QPushButton:hover { background: #F1F5F9; border-color: #0E7471; color: #0E7471; }"
            )
            btn_send.clicked.connect(lambda checked=False, x=tid: self._advance_to_tech(x))
            c_layout.addWidget(btn_send)
        elif stage == "SAV_SENT_TO_TECH":
            btn_ret = QPushButton(tr("sav.kanban.btn_from_tech"))
            btn_ret.setCursor(Qt.PointingHandCursor)
            btn_ret.setFixedHeight(30)
            btn_ret.setStyleSheet(
                "QPushButton { background: #FFFFFF; color: #0E7471; font-weight: 700; font-size: 11px; min-height: 0px; padding: 4px 8px; border: 1px solid #0E7471; border-radius: 5px; }"
                "QPushButton:hover { background: #F0FDFA; }"
            )
            btn_ret.clicked.connect(lambda checked=False, x=tid: self._advance_from_tech(x))
            c_layout.addWidget(btn_ret)
        elif stage == "SAV_RETURNED_FROM_TECH":
            btn_deliver = QPushButton(tr("sav.kanban.btn_deliver"))
            btn_deliver.setCursor(Qt.PointingHandCursor)
            btn_deliver.setFixedHeight(30)
            btn_deliver.setStyleSheet(
                "QPushButton { background: #0E7471; color: white; font-weight: 700; font-size: 11px; min-height: 0px; padding: 4px 8px; border: none; border-radius: 5px; }"
                "QPushButton:hover { background: #0A5E5C; }"
            )
            btn_deliver.clicked.connect(lambda checked=False, x=tid: self._deliver_to_client(x))
            c_layout.addWidget(btn_deliver)

            btn_irrep = QPushButton(tr("sav.kanban.btn_irreparable"))
            btn_irrep.setCursor(Qt.PointingHandCursor)
            btn_irrep.setFixedHeight(28)
            btn_irrep.setStyleSheet(
                "QPushButton { background: #FEF2F2; color: #DC2626; font-weight: 700; font-size: 11px; min-height: 0px; padding: 4px 8px; border: 1px solid #FECACA; border-radius: 5px; }"
                "QPushButton:hover { background: #FEE2E2; }"
            )
            btn_irrep.clicked.connect(
                lambda checked=False, x=tid, tk=ticket_no, cl=client, md=model: self._trigger_irreparable_modal(x, tk, cl, md)
            )
            c_layout.addWidget(btn_irrep)

        layout.insertWidget(layout.count() - 1, card)

    def _open_reception_dialog(self) -> None:
        dlg = SAVReceptionDialog(self.data_manager, self)
        if dlg.exec() == QDialog.Accepted and dlg.created_ticket:
            bon = dlg.created_ticket.get("bon_reparation_barcode", "")
            QMessageBox.information(
                self,
                tr("sav.kanban.bon_title"),
                tr("sav.kanban.bon_msg", bon=bon),
            )
            self.refresh_tickets()

    def _advance_to_tech(self, ticket_id: int) -> None:
        try:
            if self.data_manager and hasattr(self.data_manager, "sav") and ticket_id:
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                self.data_manager.sav.dispatch_to_technician(ticket_id, None, uid)
            self.refresh_tickets()
        except Exception as err:
            QMessageBox.critical(self, tr("common.error"), str(err))

    def _advance_from_tech(self, ticket_id: int) -> None:
        diag, ok = QInputDialog.getText(
            self,
            tr("sav.kanban.return_title"),
            tr("sav.kanban.return_prompt"),
            text=tr("sav.kanban.return_default"),
        )
        if not ok:
            return
        try:
            if self.data_manager and hasattr(self.data_manager, "sav") and ticket_id:
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                self.data_manager.sav.record_technician_return(ticket_id, "REPAIRED", diag, uid)
            self.refresh_tickets()
        except Exception as err:
            QMessageBox.critical(self, tr("common.error"), str(err))

    def _deliver_to_client(self, ticket_id: int) -> None:
        try:
            if self.data_manager and hasattr(self.data_manager, "sav") and ticket_id:
                uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                self.data_manager.sav.deliver_repaired_to_client(ticket_id, uid)
            QMessageBox.information(self, tr("sav.kanban.deliver_title"), tr("sav.kanban.deliver_msg"))
            self.refresh_tickets()
        except Exception as err:
            QMessageBox.critical(self, tr("common.error"), str(err))

    def _trigger_irreparable_modal(self, ticket_id: int, ticket_no: str, client: str, model: str) -> None:
        modal = IrreparableDefectModal(ticket_no, client, model, 88000.0, self)
        if modal.exec() == QDialog.Accepted and modal.compensation_confirmed:
            try:
                if self.data_manager and hasattr(self.data_manager, "sav") and ticket_id:
                    uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                    self.data_manager.sav.process_irreparable_compensation(
                        sav_ticket_id=ticket_id,
                        admin_user_id=uid,
                        compensation_amount=Decimal(str(modal.compensation_amount)),
                        notes=tr("sav.kanban.irrep_note"),
                    )
                QMessageBox.information(
                    self,
                    tr("sav.kanban.irrep_title"),
                    tr(
                        "sav.kanban.irrep_msg",
                        amount=format_money(modal.compensation_amount),
                        client=client,
                    ),
                )
                self.refresh_tickets()
            except Exception as err:
                QMessageBox.critical(self, tr("common.error"), str(err))
