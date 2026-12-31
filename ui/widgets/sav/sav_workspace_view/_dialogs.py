# -*- coding: utf-8 -*-
"""SAV workspace table style, resolution dialog, and row action cell widget."""

import logging
from typing import Any, Dict
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QTableWidget, QVBoxLayout, QWidget,
)
from i18n import get_translator, is_rtl, tr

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
    QTableWidget::item {
        padding: 2px 6px;
        border-bottom: 1px solid #F1F5F9;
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
        btn.setObjectName("SavRowActionBtn")
        btn.setFixedHeight(28)
        btn.setEnabled(enabled)
        btn.setCursor(Qt.PointingHandCursor if enabled else Qt.ForbiddenCursor)
        effective_tooltip = tooltip or text
        if not enabled:
            effective_tooltip = f"{effective_tooltip}{tr('sav.workspace.unauthorized_suffix')}"
        btn.setToolTip(effective_tooltip)
        if enabled:
            btn.setStyleSheet(f"""
                QPushButton#SavRowActionBtn {{
                    background-color: #FFFFFF;
                    color: {color};
                    border: 1.2px solid {color};
                    border-radius: 4px;
                    padding: 0 8px;
                    min-height: 24px;
                    max-height: 28px;
                    font-size: 10.5px;
                    font-weight: 700;
                }}
                QPushButton#SavRowActionBtn:hover {{
                    background-color: {color};
                    color: #FFFFFF;
                }}
                QPushButton#SavRowActionBtn:pressed {{
                    background-color: {color};
                }}
            """)
        else:
            btn.setStyleSheet("""
                QPushButton#SavRowActionBtn {
                    background-color: #F1F5F9;
                    color: #94A3B8;
                    border: 1px solid #CBD5E1;
                    border-radius: 4px;
                    padding: 0 8px;
                    min-height: 24px;
                    max-height: 28px;
                    font-size: 10.5px;
                    font-weight: 700;
                }
            """)
        btn.clicked.connect(callback)
        self.layout.addWidget(btn)
        return btn
