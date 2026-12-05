from PySide6.QtWidgets import (
    QVBoxLayout,
    QTableWidget, QTableWidgetItem, QHeaderView, QLabel, QMessageBox, 
    QAbstractItemView, QDialog, QDialogButtonBox
)
from PySide6.QtCore import Qt
from ui.formatting import _to_decimal, format_money, format_quantity
from i18n import get_translator, is_rtl, tr




class BatchSelectionDialog(QDialog):
    def __init__(self, matches, parent=None):
        super().__init__(parent)
        self.resize(650, 300)
        self.selected_item = None
        
        layout = QVBoxLayout(self)
        self.lbl_instructions = QLabel()
        layout.addWidget(self.lbl_instructions)
        
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        
        self.table.setRowCount(len(matches))
        for i, item in enumerate(matches):
            item_name = QTableWidgetItem(str(item.get('Product_Name')))
            self.table.setItem(i, 0, item_name)

            item_lot = QTableWidgetItem(str(item.get('Lot_Number') or '---'))
            item_lot.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(i, 1, item_lot)

            item_exp = QTableWidgetItem(str(item.get('Expiry_Date') or '---'))
            item_exp.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(i, 2, item_exp)
            
            qty = item.get('Quantity_Initial') or item.get('Qty_Received') or 0
            item_qty = QTableWidgetItem(format_quantity(qty))
            item_qty.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(i, 3, item_qty)
            
            price = float(_to_decimal(item.get('Unit_Price_Received') or item.get('Purchase_Price') or 0))
            item_price = QTableWidgetItem(format_money(price))
            item_price.setData(Qt.UserRole, price)
            item_price.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(i, 4, item_price)
            
            self.table.item(i, 0).setData(Qt.UserRole, item)
            
        self.table.doubleClicked.connect(self.accept_selection)
        layout.addWidget(self.table)
        
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept_selection)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("procurement.avoir.batch_dialog.title"))
        self.lbl_instructions.setText(tr("procurement.avoir.batch_dialog.instructions"))
        headers = get_translator().t("procurement.avoir.batch_dialog.headers")
        if isinstance(headers, list) and len(headers) == 5:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels(["Désignation", "Lot", "Péremption", "Qté Reçue", "Prix Unitaire"])
        ok_btn = self.buttons.button(QDialogButtonBox.Ok)
        if ok_btn:
            ok_btn.setText(tr("procurement.avoir.batch_dialog.btn_ok"))
        cancel_btn = self.buttons.button(QDialogButtonBox.Cancel)
        if cancel_btn:
            cancel_btn.setText(tr("procurement.avoir.batch_dialog.btn_cancel"))
        
    def accept_selection(self):
        row = self.table.currentRow()
        if row >= 0:
            self.selected_item = self.table.item(row, 0).data(Qt.UserRole)
            self.accept()
        else:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.avoir.batch_dialog.msg_select_row"))
