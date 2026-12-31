# ui/widgets/settings/system_logs_tab.py

import json
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QGroupBox, QLineEdit, QComboBox, QDateEdit, QTableWidget, 
    QTableWidgetItem, QHeaderView, QAbstractItemView, QDialog, QTextEdit
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QFont, QColor
import qtawesome as qta
from i18n import get_translator, is_rtl, tr

class LogDetailsDialog(QDialog):
    """نافذة منبثقة لعرض تفاصيل الـ JSON بشكل أنيق"""
    def __init__(self, action_name, details_json_str, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("settings.logs.details_title", action=action_name))
        self.setMinimumSize(550, 450)
        
        layout = QVBoxLayout(self)
        
        from ui.theme_tokens import CLEAN_TABLE_QSS, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, SUBTLE_BG, BORDER_CONTROL, TEXT_PRIMARY
        self.text_view = QTextEdit()
        self.text_view.setReadOnly(True)
        self.text_view.setFont(QFont("Consolas", 11))
        self.text_view.setStyleSheet(f"background-color: {SUBTLE_BG}; color: {TEXT_PRIMARY}; border: 1px solid {BORDER_CONTROL}; padding: 10px; border-radius: 6px;")
        self.text_view.setPlainText(details_json_str)
        
        layout.addWidget(self.text_view)
        
        btn_close = QPushButton(tr("settings.logs.btn_close"))
        btn_close.setIcon(qta.icon("fa5s.times", color="#334155"))
        btn_close.clicked.connect(self.accept)
        btn_close.setMinimumHeight(36)
        btn_close.setStyleSheet(SLATE_OUTLINE_QSS)
        
        layout.addWidget(btn_close)

class SystemLogsTab(QWidget):
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self.page_size = 50
        self.current_page = 1
        self.total_pages = 1
        self.current_logs_data = [] 
        
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_filters()
        self.load_data()

    def init_ui(self):
        main_layout = QVBoxLayout(self)

        self.filter_group = QGroupBox()
        filter_outer = QVBoxLayout(self.filter_group)
        filter_outer.setContentsMargins(10, 10, 10, 10)
        filter_outer.setSpacing(8)
        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row2 = QHBoxLayout()
        row2.setSpacing(8)

        self.date_start = QDateEdit(QDate.currentDate().addDays(-7))
        self.date_start.setCalendarPopup(True)
        self.date_start.setDisplayFormat("yyyy-MM-dd")
        self.date_start.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_start.setMinimumWidth(132)
        self.date_start.setFixedHeight(34)

        self.date_end = QDateEdit(QDate.currentDate())
        self.date_end.setCalendarPopup(True)
        self.date_end.setDisplayFormat("yyyy-MM-dd")
        self.date_end.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_end.setMinimumWidth(132)
        self.date_end.setFixedHeight(34)

        self.combo_users = QComboBox()
        self.combo_users.setFixedHeight(34)
        self.combo_users.setMinimumWidth(115)

        self.combo_modules = QComboBox()
        self.combo_modules.setFixedHeight(34)
        self.combo_modules.setMinimumWidth(130)

        self.combo_action_types = QComboBox()
        self.combo_action_types.setFixedHeight(34)
        self.combo_action_types.setMinimumWidth(105)
        self.combo_action_types.addItem(tr("common.all"), None)
        for atype in ("CREATE", "UPDATE", "DELETE", "READ", "OTHER"):
            self.combo_action_types.addItem(atype, atype)

        self.search_box = QLineEdit()
        self.search_box.setFixedHeight(34)
        self.search_box.setClearButtonEnabled(True)
        self.search_box.returnPressed.connect(self.on_search)

        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, CLEAN_TABLE_QSS
        self.btn_search = QPushButton()
        self.btn_search.setObjectName("BtnLogsFilter")
        self.btn_search.setIcon(qta.icon("fa5s.search", color="white"))
        self.btn_search.setFixedHeight(34)
        self.btn_search.setCursor(Qt.PointingHandCursor)
        self.btn_search.setStyleSheet(PRIMARY_CTA_QSS.replace("QPushButton", "QPushButton#BtnLogsFilter"))
        self.btn_search.clicked.connect(self.on_search)

        self.btn_clear = QPushButton()
        self.btn_clear.setObjectName("BtnLogsReset")
        self.btn_clear.setIcon(qta.icon("fa5s.sync", color="#334155"))
        self.btn_clear.setFixedHeight(34)
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        self.btn_clear.setStyleSheet(SLATE_OUTLINE_QSS.replace("QPushButton", "QPushButton#BtnLogsReset"))
        self.btn_clear.clicked.connect(self.clear_filters)

        self.lbl_from = QLabel()
        self.lbl_to = QLabel()
        self.lbl_user = QLabel()
        self.lbl_class = QLabel()
        self.lbl_type = QLabel()

        row1.addWidget(self.lbl_from)
        row1.addWidget(self.date_start)
        row1.addWidget(self.lbl_to)
        row1.addWidget(self.date_end)
        row1.addWidget(self.lbl_user)
        row1.addWidget(self.combo_users, 1)
        row1.addWidget(self.lbl_class)
        row1.addWidget(self.combo_modules, 1)
        row1.addWidget(self.lbl_type)
        row1.addWidget(self.combo_action_types, 1)

        row2.addWidget(self.search_box, 1)
        row2.addWidget(self.btn_search)
        row2.addWidget(self.btn_clear)

        filter_outer.addLayout(row1)
        filter_outer.addLayout(row2)

        main_layout.addWidget(self.filter_group)

        self.table = QTableWidget(0, 4) 
        header = self.table.horizontalHeader()
        
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents) 
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.setCursor(Qt.PointingHandCursor)
        self.table.cellClicked.connect(self.on_row_clicked)
        
        main_layout.addWidget(self.table)

        pagination_layout = QHBoxLayout()
        self.btn_prev = QPushButton()
        self.btn_prev.clicked.connect(self.prev_page)
        
        self.lbl_page_info = QLabel()
        self.lbl_page_info.setAlignment(Qt.AlignCenter)
        self.lbl_page_info.setStyleSheet("font-weight: bold; font-size: 14px;")
        
        self.btn_next = QPushButton()
        self.btn_next.clicked.connect(self.next_page)

        pagination_layout.addStretch()
        pagination_layout.addWidget(self.btn_prev)
        pagination_layout.addWidget(self.lbl_page_info)
        pagination_layout.addWidget(self.btn_next)
        pagination_layout.addStretch()

        main_layout.addLayout(pagination_layout)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        for d_edit in (self.date_start, self.date_end):
            d_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            d_edit.setDisplayFormat("yyyy-MM-dd")
            if d_edit.lineEdit() is not None:
                d_edit.lineEdit().setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.filter_group.setTitle(tr("settings.logs.filter_group"))
        self.lbl_from.setText(tr("settings.logs.from_label"))
        self.lbl_to.setText(tr("settings.logs.to_label"))
        self.lbl_user.setText(tr("settings.logs.user_label"))
        self.lbl_class.setText(tr("settings.logs.class_label"))
        self.lbl_type.setText(tr("settings.logs.type_label"))
        self.search_box.setPlaceholderText(tr("common.search_placeholder"))
        self.btn_search.setText(tr("settings.logs.btn_filter"))
        self.btn_clear.setText(tr("settings.logs.btn_reset"))
        self.btn_prev.setText(tr("settings.logs.btn_prev"))
        self.btn_next.setText(tr("settings.logs.btn_next"))

        headers = get_translator().t("settings.logs.headers")
        if isinstance(headers, list) and len(headers) == 4:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels(["Date & Heure", "Utilisateur", "Action (Classe / Fonction)", "Aperçu (Clic pour détails)"])

        for combo in (self.combo_users, self.combo_modules, self.combo_action_types):
            if combo.count() > 0 and combo.itemData(0) is None:
                combo.setItemText(0, tr("common.all"))

        self.lbl_page_info.setText(tr("settings.logs.page_info", current=self.current_page, total=self.total_pages))
        self._sync_pagination_buttons()

    def _sync_pagination_buttons(self):
        can_prev = self.current_page > 1
        can_next = self.current_page < self.total_pages
        self.btn_prev.setEnabled(can_prev)
        self.btn_prev.setToolTip("" if can_prev else tr("settings.logs.btn_prev_disabled_tip"))
        self.btn_next.setEnabled(can_next)
        self.btn_next.setToolTip("" if can_next else tr("settings.logs.btn_next_disabled_tip"))

    def load_filters(self):
        self.combo_users.clear()
        self.combo_modules.clear()
        
        self.combo_users.addItem(tr("common.all"), None)
        self.combo_modules.addItem(tr("common.all"), None)
        
        try:
            users = self.manager.users.get_all_users()
            for u in users:
                self.combo_users.addItem(u['username'], u['id'])
        except Exception:
            pass

        try:
            modules = self.manager.system_log.get_available_modules()
            for mod in modules:
                self.combo_modules.addItem(mod, mod)
        except Exception:
            pass

    def get_filter_params(self):
        params = {
            'start_date': self.date_start.date().toString("yyyy-MM-dd"),
            'end_date': self.date_end.date().toString("yyyy-MM-dd"),
            'limit': self.page_size,
            'offset': (self.current_page - 1) * self.page_size
        }
        
        user_id = self.combo_users.currentData()
        if user_id: params['user_id'] = user_id
            
        module = self.combo_modules.currentData()
        if module: params['module_name'] = module
            
        action_type = self.combo_action_types.currentData()
        if action_type:
            params['action_type'] = action_type
            
        search = self.search_box.text().strip()
        if search: params['search_text'] = search
            
        return params

    def load_data(self):
        params = self.get_filter_params()
        
        try:
            self.current_logs_data = self.manager.system_log.get_logs(**params)
            total_logs = self.manager.system_log.get_total_logs_count(**params)
            
            self.total_pages = max(1, (total_logs + self.page_size - 1) // self.page_size)
            self.lbl_page_info.setText(f"{tr('settings.logs.page_info', current=self.current_page, total=self.total_pages)} ({total_logs})")
            
            self._sync_pagination_buttons()

            self.table.setRowCount(0)
            for row_idx, log in enumerate(self.current_logs_data):
                self.table.insertRow(row_idx)
                
                action_display = f"{log['module']} — {log['action']}"

                preview_text = "{}"
                if log.get('details_dict'):
                    raw_json = json.dumps(log['details_dict'], ensure_ascii=False)
                    preview_text = (raw_json[:60] + '...') if len(raw_json) > 60 else raw_json

                self.table.setItem(row_idx, 0, QTableWidgetItem(str(log['log_date'])))
                self.table.setItem(row_idx, 1, QTableWidgetItem(str(log['username'])))
                
                item_action = QTableWidgetItem(action_display)
                item_action.setFont(QFont("Arial", 10, QFont.Bold))
                self.table.setItem(row_idx, 2, item_action)
                
                item_preview = QTableWidgetItem(preview_text)
                item_preview.setForeground(QColor("#7f8c8d")) 
                self.table.setItem(row_idx, 3, item_preview)
                
            self.table.resizeColumnToContents(0)
            self.table.resizeColumnToContents(1)
            self.table.resizeColumnToContents(2)
        except Exception as e:
            print(f"Error loading logs: {e}")

    def on_row_clicked(self, row, column):
        log = self.current_logs_data[row]
        action_name = f"{log['module']} — {log['action']}"
        
        details_text = "Aucun détail"
        if log.get('details_dict'):
            details_text = json.dumps(log['details_dict'], indent=4, ensure_ascii=False)
            
        dialog = LogDetailsDialog(action_name, details_text, self)
        dialog.exec()

    def on_search(self):
        self.current_page = 1
        self.load_data()

    def clear_filters(self):
        self.date_start.setDate(QDate.currentDate().addDays(-7))
        self.date_end.setDate(QDate.currentDate())
        self.combo_users.setCurrentIndex(0)
        self.combo_modules.setCurrentIndex(0)
        self.combo_action_types.setCurrentIndex(0)
        self.search_box.clear()
        self.on_search()

    def prev_page(self):
        if self.current_page > 1:
            self.current_page -= 1
            self.load_data()

    def next_page(self):
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.load_data()