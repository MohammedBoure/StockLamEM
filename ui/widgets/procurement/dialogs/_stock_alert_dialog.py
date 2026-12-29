# -*- coding: utf-8 -*-
"""Stock threshold alert picker dialog (`StockAlertDialog`)."""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QTableWidget, QTableWidgetItem, QLabel, QPushButton, QHeaderView,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QBrush, QColor
from i18n import get_translator, is_rtl, tr

class StockAlertDialog(QDialog):
    def __init__(self, parent=None, alerts_data=None):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.resize(500, 700)
        self.alerts_data = alerts_data or []
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        
        self.lbl_info = QLabel()
        self.lbl_info.setStyleSheet("color: #7f8c8d; font-style: italic; font-size: 12px;")
        self.lbl_info.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_info)
        
        self.alerts_table = QTableWidget()
        self.alerts_table.setColumnCount(4)
        
        aheader = self.alerts_table.horizontalHeader()
        aheader.setSectionResizeMode(0, QHeaderView.Stretch)      
        aheader.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        aheader.setSectionResizeMode(2, QHeaderView.ResizeToContents)       
        aheader.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        
        self.alerts_table.setAlternatingRowColors(True)
        self.alerts_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.alerts_table.setSelectionMode(QTableWidget.SingleSelection)
        self.alerts_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.alerts_table.verticalHeader().setVisible(False)
        self.alerts_table.setWordWrap(True)
        
        self.alerts_table.cellDoubleClicked.connect(self.on_alert_double_clicked)
        
        layout.addWidget(self.alerts_table)
        
        self.load_stock_alerts()
        
        self.btn_close = QPushButton()
        self.btn_close.clicked.connect(self.accept)
        layout.addWidget(self.btn_close, alignment=Qt.AlignRight)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("procurement.stock_alert_dialog.title"))
        self.lbl_info.setText(tr("procurement.stock_alert_dialog.info"))
        headers = get_translator().t("procurement.stock_alert_dialog.headers")
        if isinstance(headers, list) and len(headers) == 4:
            self.alerts_table.setHorizontalHeaderLabels(headers)
        else:
            self.alerts_table.setHorizontalHeaderLabels(["Produit", "Marque", "Qté", "Seuil"])
        self.btn_close.setText(tr("procurement.stock_alert_dialog.btn_close"))

    def load_stock_alerts(self):
        self.alerts_table.setRowCount(len(self.alerts_data))
        for row_idx, a in enumerate(self.alerts_data):
            p_item = QTableWidgetItem(a.get('Product', ''))
            p_item.setData(Qt.UserRole, a) 
            m_item = QTableWidgetItem(a.get('Brand', '-'))
            q_item = QTableWidgetItem(str(a.get('RawValue', '0')))
            q_item.setTextAlignment(Qt.AlignCenter)
            q_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
            q_item.setForeground(QBrush(QColor("#c0392b"))) 
            
            min_val = "-"
            details = a.get('Details', '')
            if "Min:" in details:
                min_val = details.split("Min:")[1].replace(")", "").strip()
            
            s_item = QTableWidgetItem(min_val)
            s_item.setTextAlignment(Qt.AlignCenter)
            
            self.alerts_table.setItem(row_idx, 0, p_item)
            self.alerts_table.setItem(row_idx, 1, m_item)
            self.alerts_table.setItem(row_idx, 2, q_item)
            self.alerts_table.setItem(row_idx, 3, s_item)

    def on_alert_double_clicked(self, row, column):
        p_item = self.alerts_table.item(row, 0)
        if p_item:
            alert_data = p_item.data(Qt.UserRole)
            if hasattr(self.parent(), 'handle_alert_selection'):
                self.parent().handle_alert_selection(alert_data)
                self.accept()
