# ui/widgets/master_data/product_families_tab.py - Version Française Mises à jour

import logging
import time
import shiboken6
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, 
                               QTableWidgetItem, QHeaderView, QPushButton, QLineEdit, 
                               QMessageBox)
from PySide6.QtCore import Qt, QTimer
from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from .dialogs import ProductFamilyDialog

class ProductFamiliesTab(QWidget):
    """
    تبويب إدارة عائلات المنتجات (Product Families).
    تم التحديث: محاذاة مركزية، ترتيب تلقائي، إخفاء عمود ID، ودعم النقر المزدوج.
    """
    def __init__(self, manager, defer_initial_load: bool = False):
        super().__init__()
        self.manager = manager
        self._rows = []
        self._has_loaded = False
        self._last_load_monotonic = 0.0
        self._auto_reload_interval_seconds = 15.0
        self._load_timer = QTimer(self)
        self._load_timer.setSingleShot(True)
        self._load_timer.timeout.connect(self._on_scheduled_load)
        self.init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if not defer_initial_load and is_sync_test_mode():
            self.load_data()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # --- Barre d'outils (Toolbar) ---
        toolbar = QHBoxLayout()
        
        self.search_input = QLineEdit()
        self.search_input.setMinimumHeight(35)
        self.search_input.textChanged.connect(self._apply_filter)
        
        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS, CLEAN_TABLE_QSS
        from ui.icons import apply_button_icon
        self.btn_add = QPushButton()
        apply_button_icon(self.btn_add, "plus_white", 15)
        self.btn_add.setMinimumHeight(35)
        self.btn_add.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_add.clicked.connect(self.open_add_dialog)

        self.btn_refresh = QPushButton()
        apply_button_icon(self.btn_refresh, "refresh", 15)
        self.btn_refresh.setMinimumHeight(35)
        self.btn_refresh.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_refresh.clicked.connect(self.load_data)
        
        toolbar.addWidget(self.search_input, 1)
        toolbar.addWidget(self.btn_add)
        toolbar.addWidget(self.btn_refresh)
        layout.addLayout(toolbar)

        # --- Tableau (Table) ---
        self.table = QTableWidget()
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        # "ID" موجود برمجياً في العمود 0 ولكن سيتم إخفاؤه عن المستخدم
        self.table.setColumnCount(3)
        
        # 1. تفعيل الترتيب عند الضغط على العناوين
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionsClickable(True)
        
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        # 2. إخفاء عمود المعرف (ID) بصرياً
        self.table.setColumnHidden(0, True)
        
        # ربط النقر المزدوج لفتح واجهة التعديل وعرض البيانات
        self.table.doubleClicked.connect(self.open_edit_dialog)

        layout.addWidget(self.table)

        # --- Actions Inferieures ---
        actions = QHBoxLayout()
        self.btn_edit = QPushButton()
        apply_button_icon(self.btn_edit, "edit", 15)
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.clicked.connect(self.open_edit_dialog)
        
        self.btn_delete = QPushButton()
        apply_button_icon(self.btn_delete, "trash", 15)
        self.btn_delete.setMinimumHeight(34)
        self.btn_delete.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_delete.clicked.connect(self.delete_family)
        
        actions.addStretch()
        actions.addWidget(self.btn_edit)
        actions.addWidget(self.btn_delete)
        layout.addLayout(actions)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.search_input.setPlaceholderText(tr("master_data.families.search_placeholder"))
        self.btn_add.setText(tr("master_data.families.btn_add"))
        self.btn_refresh.setText(tr("master_data.families.btn_refresh"))
        self.table.setHorizontalHeaderLabels([
            tr("master_data.families.headers.id"),
            tr("master_data.families.headers.name"),
            tr("master_data.families.headers.split"),
        ])
        self.btn_edit.setText(tr("master_data.families.btn_edit"))
        self.btn_delete.setText(tr("master_data.families.btn_delete"))
        if self._rows:
            self._apply_filter()

    def _create_centered_item(self, text, is_numeric=False):
        """دالة مساعدة لإنشاء عنصر جدول محاذى للمركز مع دعم الترتيب الرقمي."""
        item = QTableWidgetItem()
        if is_numeric:
            try:
                # تخزين القيمة رقمياً لضمان ترتيب صحيح
                val = float(str(text))
                item.setData(Qt.EditRole, val)
            except:
                item.setText(str(text))
        else:
            item.setText(str(text))
        
        item.setTextAlignment(Qt.AlignCenter)
        return item

    def ensure_loaded(self, force: bool = False):
        now = time.monotonic()
        if force or not self._has_loaded or (now - self._last_load_monotonic) >= self._auto_reload_interval_seconds:
            if not self._load_timer.isActive():
                self._load_timer.start(0)

    def _on_scheduled_load(self):
        if shiboken6.isValid(self):
            self.load_data()

    def showEvent(self, event):
        super().showEvent(event)
        self.ensure_loaded()

    def load_data(self):
        """تحميل بيانات عائلات المنتجات بشكل غير متزامن مع تطبيق التوسيط والترتيب وإخفاء الـ ID."""
        if self._load_timer.isActive():
            self._load_timer.stop()

        families_mgr = getattr(self.manager, "families", None)
        if families_mgr is None:
            return

        def _fetch():
            return families_mgr.get_all_families() or []

        def _on_success(families):
            self._rows = list(families)
            self._has_loaded = True
            self._last_load_monotonic = time.monotonic()
            self._apply_filter()

        def _on_error(e):
            logging.error(f"Erreur lors du chargement des familles: {e}")

        run_async(
            self,
            "families_load",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _apply_filter(self):
        """فلترة وعرض العائلات المخزنة في الذاكرة دون استعلام DB."""
        self.table.setSortingEnabled(False)
        search_txt = self.search_input.text().strip()
        from database.name_search_utils import matches_bilingual_query

        self.table.setRowCount(0)
        for item in self._rows:
            # فلترة البحث (عربي ⇄ فرنسي)
            if search_txt and not matches_bilingual_query(
                search_txt,
                item.get('Family_Name', ''),
            ):
                continue

            row = self.table.rowCount()
            self.table.insertRow(row)

            # 0. ID (مخفي، يحمل البيانات الكاملة في UserRole)
            id_item = self._create_centered_item(item['Family_ID'], is_numeric=True)
            id_item.setData(Qt.UserRole, item)
            self.table.setItem(row, 0, id_item)

            # 1. Nom de la Famille
            self.table.setItem(row, 1, self._create_centered_item(item.get('Family_Name', '')))

            # 2. SPLITE status
            raw_split = item.get('Is_Split')
            is_split = (bool(int(raw_split)) if isinstance(raw_split, (int, float)) or (isinstance(raw_split, str) and raw_split.isdigit()) else bool(raw_split)) and str(raw_split).strip().lower() not in ("false", "no", "non")
            split_text = tr("master_data.families.val_split_yes") if is_split else tr("master_data.families.val_split_no")
            split_item = self._create_centered_item(split_text)
            if is_split:
                split_item.setForeground(Qt.darkGreen)
            self.table.setItem(row, 2, split_item)

        self.table.setSortingEnabled(True)

    def open_add_dialog(self):
        """فتح نافذة إضافة عائلة جديدة."""
        dialog = ProductFamilyDialog(parent=self)
        if dialog.exec():
            new_data = dialog.get_data()
            if not new_data:
                return
            try:
                is_split = bool(new_data.get('Is_Split', False))
                try:
                    self.manager.families.add_family(new_data['Family_Name'], is_split=is_split)
                except TypeError:
                    self.manager.families.add_family(new_data['Family_Name'])
                self.load_data()
            except Exception as e:
                QMessageBox.critical(self, tr("master_data.families.title_error"), tr("master_data.families.msg_add_fail", error=e))

    def open_edit_dialog(self):
        """تعديل العائلة المختارة عند النقر المزدوج أو ضغط الزر."""
        row = self.table.currentRow()
        if row < 0:
            return
            
        # جلب البيانات من UserRole المخزن في العمود المخفي 0
        item_data = self.table.item(row, 0).data(Qt.UserRole)
        dialog = ProductFamilyDialog(parent=self, data=item_data)
        
        if dialog.exec():
            new_data = dialog.get_data()
            if not new_data:
                return
            try:
                is_split = bool(new_data.get('Is_Split', False))
                try:
                    self.manager.families.update_family(
                        item_data['Family_ID'],
                        new_data['Family_Name'],
                        is_split=is_split,
                    )
                except TypeError:
                    self.manager.families.update_family(item_data['Family_ID'], new_data['Family_Name'])
                self.load_data()
            except Exception as e:
                QMessageBox.critical(self, tr("master_data.families.title_error"), tr("master_data.families.msg_edit_fail", error=e))

    def delete_family(self):
        """حذف العائلة المختارة مع التحقق من الارتباطات بمنتجات أخرى."""
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr("master_data.families.title_warning"), tr("master_data.families.msg_select_delete"))
            return
        
        item_data = self.table.item(row, 0).data(Qt.UserRole)
        confirm = QMessageBox.question(self, tr("master_data.families.title_confirm"), 
                                     tr("master_data.families.msg_delete_confirm", name=item_data['Family_Name']),
                                     QMessageBox.Yes | QMessageBox.No)
        
        if confirm == QMessageBox.Yes:
            try:
                # استخدام دالة الحذف المنطقي الأصلية التي تتحقق من وجود منتجات مرتبطة
                success, msg = self.manager.families.soft_delete_family(item_data['Family_ID'])
                if success:
                    self.load_data()
                else:
                    QMessageBox.warning(self, tr("master_data.families.title_error"), msg)
            except Exception as e:
                QMessageBox.critical(self, tr("master_data.families.title_error"), tr("master_data.families.msg_system_error", error=e))