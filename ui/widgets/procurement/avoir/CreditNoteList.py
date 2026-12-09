import logging
from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QGroupBox, 
    QLineEdit, QComboBox, QDateEdit, QDoubleSpinBox, QPushButton, 
    QTableWidget, QTableWidgetItem, QHeaderView, QLabel, QMessageBox, 
    QFrame, QCompleter, QTabWidget, QAbstractItemView, QMenu, QDialog, QDialogButtonBox
)
from PySide6.QtCore import Qt, QDate, QStringListModel, Signal
from PySide6.QtGui import QColor, QFont, QBrush, QAction
import qtawesome as qta

from database.system_logger import active_user_id
from ui.formatting import format_money, _to_decimal
from ui.theme_tokens import (
    BRAND_TEAL, CARD_BG, BORDER_HAIRLINE, CLEAN_TABLE_QSS,
    PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS,
)
from i18n import get_translator, is_rtl, tr


class NumericTableWidgetItem(QTableWidgetItem):
    def __lt__(self, other):
        if other is None:
            return False
        v1 = self.data(Qt.UserRole)
        v2 = other.data(Qt.UserRole)
        if v1 is not None and v2 is not None:
            try:
                return float(v1) < float(v2)
            except (ValueError, TypeError):
                pass
        return super().__lt__(other)


# ==============================================================================
# 3. قائمة العرض (List)
# ==============================================================================
class CreditNoteList(QWidget):
    request_edit = Signal(int) 
    request_new = Signal() # إشارة جديدة لطلب إنشاء جديد

    def __init__(self, data_manager):
        super().__init__()
        self.manager = data_manager
        self._ui_ready = False
        self.init_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # --- شريط الفلترة العلوي ---
        self.filter_group = QGroupBox()
        self.filter_group.setObjectName("CreditNoteFilterGroup")
        filter_layout = QHBoxLayout(self.filter_group)
        
        self.date_from = QDateEdit(QDate.currentDate().addMonths(-1)) 
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        
        self.date_to = QDateEdit(QDate.currentDate())
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        
        self.btn_search = QPushButton()
        self.btn_search.setMinimumHeight(34)
        self.btn_search.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_search.clicked.connect(self.load_data)

        # زر إنشاء جديد
        self.btn_new = QPushButton()
        self.btn_new.setMinimumHeight(34)
        self.btn_new.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_new.clicked.connect(self.request_new.emit)

        self.lbl_from = QLabel()
        self.lbl_to = QLabel()
        filter_layout.addWidget(self.lbl_from)
        filter_layout.addWidget(self.date_from)
        filter_layout.addWidget(self.lbl_to)
        filter_layout.addWidget(self.date_to)
        filter_layout.addWidget(self.btn_search)
        filter_layout.addStretch() 
        filter_layout.addWidget(self.btn_new) # إضافة الزر هنا
        
        layout.addWidget(self.filter_group)

        self.table = QTableWidget()
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.setColumnCount(6)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setColumnHidden(0, True) 
        
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_context_menu)
        self.table.doubleClicked.connect(self.trigger_edit)
        
        layout.addWidget(self.table)
        
        self.retranslate_ui()
        self.load_data()
        self._ui_ready = True

    def retranslate_ui(self):
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        side = "right: 12px;" if rtl else "left: 12px;"
        self.filter_group.setTitle(tr("procurement.avoir.list.filter_group"))
        self.filter_group.setStyleSheet(
            f"QGroupBox#CreditNoteFilterGroup {{ background: {CARD_BG}; font-weight: 700; color: {BRAND_TEAL}; "
            f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 8px; margin-top: 8px; padding-top: 12px; }}"
            f"QGroupBox#CreditNoteFilterGroup::title {{ subcontrol-origin: margin; {side} padding: 0 6px; }}"
        )
        self.lbl_from.setText(tr("procurement.avoir.list.lbl_from"))
        self.lbl_to.setText(tr("procurement.avoir.list.lbl_to"))
        self.btn_search.setText(tr("procurement.avoir.list.btn_search"))
        self.btn_new.setText(tr("procurement.avoir.list.btn_new"))

        headers = get_translator().t("procurement.avoir.list.headers")
        if isinstance(headers, list) and len(headers) == 6:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels(["ID", "Réf. Avoir", "Fournisseur", "Date", "Type", "Montant TTC"])

        if self._ui_ready:
            self.load_data()

    def show_context_menu(self, pos):
        index = self.table.indexAt(pos)
        if not index.isValid(): return

        from ui.icons import get_duotone_icon
        menu = QMenu(self)
        action_edit = QAction(get_duotone_icon("edit", 16), tr("procurement.avoir.list.ctx_edit"), self)
        action_edit.triggered.connect(self.trigger_edit)
        menu.addAction(action_edit)

        action_delete = QAction(get_duotone_icon("trash", 16), tr("procurement.avoir.list.ctx_delete"), self)
        action_delete.triggered.connect(self.trigger_delete)
        menu.addAction(action_delete)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def get_selected_id(self):
        row = self.table.currentRow()
        if row < 0: return None
        item = self.table.item(row, 0)
        return int(item.text()) if item else None

    def get_current_user_id(self):
        user_id = active_user_id.get()
        if user_id:
            return user_id

        parent_widget = self.parent()
        while parent_widget:
            current_user = getattr(parent_widget, 'current_user', None)
            if isinstance(current_user, dict):
                return current_user.get('User_ID') or current_user.get('id')
            parent_widget = parent_widget.parent()
        return None

    def trigger_edit(self):
        cn_id = self.get_selected_id()
        if cn_id:
            self.request_edit.emit(cn_id)

    def trigger_delete(self):
        cn_id = self.get_selected_id()
        if not cn_id: return
        
        reply = QMessageBox.question(
            self, tr("common.confirm"), 
            tr("procurement.avoir.list.msg_confirm_delete"),
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            if hasattr(self.manager.credit_notes, 'delete_credit_note'):
                success, msg = self.manager.credit_notes.delete_credit_note(
                    cn_id, user_id=self.get_current_user_id()
                )
                if success:
                    self.load_data()
                else:
                    QMessageBox.critical(self, tr("common.error"), msg)

    def load_data(self):
        try:
            self.table.setRowCount(0)
            d_start = self.date_from.date().toString("yyyy-MM-dd")
            d_end = self.date_to.date().toString("yyyy-MM-dd")
            
            notes = []
            if hasattr(self.manager.credit_notes, 'get_credit_notes_by_date'):
                notes = self.manager.credit_notes.get_credit_notes_by_date(d_start, d_end)
            elif hasattr(self.manager.credit_notes, 'get_all_credit_notes'):
                all_notes = self.manager.credit_notes.get_all_credit_notes()
                for n in all_notes:
                    if d_start <= str(n['Credit_Date']) <= d_end:
                        notes.append(n)
            
            for row, note in enumerate(notes):
                self.table.insertRow(row)
                item_id = QTableWidgetItem(str(note['Credit_Note_ID']))
                item_id.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 0, item_id)

                item_ref = QTableWidgetItem(str(note['Credit_Note_Ref']))
                item_ref.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 1, item_ref)

                item_supp = QTableWidgetItem(str(note.get('Supplier_Name', '---')))
                item_supp.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 2, item_supp)

                item_date = QTableWidgetItem(str(note['Credit_Date']))
                item_date.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 3, item_date)
                
                type_map = {
                    "Return_Goods": tr("procurement.avoir.list.type_return_goods"),
                    "Price_Correction": tr("procurement.avoir.list.type_price_correction"),
                }
                type_display = type_map.get(note['Type'], note['Type'])
                item_type = QTableWidgetItem(type_display)
                item_type.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 4, item_type)
                
                amt = float(_to_decimal(note.get('Total_Amount_TTC') or 0))
                amt_item = NumericTableWidgetItem(format_money(amt))
                amt_item.setData(Qt.UserRole, amt)
                amt_item.setTextAlignment(Qt.AlignCenter)
                amt_item.setForeground(QBrush(QColor("#c0392b")))
                self.table.setItem(row, 5, amt_item)

        except Exception as e:
            logging.error(f"Error loading credit notes: {e}")
            QMessageBox.warning(self, tr("common.error"), tr("procurement.avoir.list.msg_load_error", error=e))
