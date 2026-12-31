# ui/widgets/master_data/suppliers_tab.py - Version Française Mises à jour

import logging
import time
import shiboken6
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QTableWidget, QTableWidgetItem, 
                               QHeaderView, QPushButton, QHBoxLayout, QMessageBox, QLineEdit)
from PySide6.QtCore import Qt, QTimer
from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from .dialogs import SupplierDialog

class SuppliersTab(QWidget):
    """
    تبويب إدارة الموردين (Suppliers).
    تم التحديث: محاذاة مركزية، ترتيب تلقائي، إخفاء عمود ID، ودعم النقر المزدوج.
    """
    def __init__(self, supplier_manager, defer_initial_load: bool = False):
        super().__init__()
        self.supplier_manager = supplier_manager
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
            self.load_suppliers_data()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)

        # --- Barre d'outils (Toolbar) ---
        control_layout = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setMinimumHeight(35)
        self.search_input.textChanged.connect(self._apply_filter)

        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS, CLEAN_TABLE_QSS
        from ui.icons import apply_button_icon
        self.add_button = QPushButton()
        apply_button_icon(self.add_button, "plus_white", 15)
        self.add_button.setMinimumHeight(35)
        self.add_button.setStyleSheet(PRIMARY_CTA_QSS)
        self.add_button.clicked.connect(self.open_add_dialog)
        
        self.refresh_button = QPushButton()
        apply_button_icon(self.refresh_button, "refresh", 15)
        self.refresh_button.setMinimumHeight(35)
        self.refresh_button.setStyleSheet(SLATE_OUTLINE_QSS)
        self.refresh_button.clicked.connect(self.load_suppliers_data)
        
        control_layout.addWidget(self.search_input, 1)
        control_layout.addWidget(self.add_button)
        control_layout.addWidget(self.refresh_button)
        main_layout.addLayout(control_layout)

        # --- Tableau (Table) ---
        self.suppliers_table = QTableWidget()
        self.suppliers_table.setStyleSheet(CLEAN_TABLE_QSS)
        self.suppliers_table.setColumnCount(6)

        # 1. تفعيل الترتيب عند الضغط على العناوين
        self.suppliers_table.setSortingEnabled(True)
        self.suppliers_table.horizontalHeader().setSectionsClickable(True)
        
        self.suppliers_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.suppliers_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.suppliers_table.setAlternatingRowColors(True)
        self.suppliers_table.verticalHeader().setDefaultSectionSize(40)
        self.suppliers_table.setEditTriggers(QTableWidget.NoEditTriggers)

        # 2. إخفاء عمود المعرف (ID) بصرياً
        self.suppliers_table.setColumnHidden(0, True)
        
        # ربط النقر المزدوج لفتح واجهة التعديل
        self.suppliers_table.doubleClicked.connect(self.open_edit_dialog)
        
        main_layout.addWidget(self.suppliers_table)

        # --- Actions Inferieures ---
        actions_layout = QHBoxLayout()
        self.edit_button = QPushButton()
        apply_button_icon(self.edit_button, "edit", 15)
        self.edit_button.setMinimumHeight(34)
        self.edit_button.setStyleSheet(SLATE_OUTLINE_QSS)
        self.edit_button.clicked.connect(self.open_edit_dialog)
        
        self.delete_button = QPushButton()
        apply_button_icon(self.delete_button, "trash", 15)
        self.delete_button.setMinimumHeight(34)
        self.delete_button.setStyleSheet(DANGER_OUTLINE_QSS)
        self.delete_button.clicked.connect(self.delete_supplier)
        
        actions_layout.addStretch()
        actions_layout.addWidget(self.edit_button)
        actions_layout.addWidget(self.delete_button)
        main_layout.addLayout(actions_layout)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.search_input.setPlaceholderText(tr("master_data.suppliers.search_placeholder"))
        self.add_button.setText(tr("master_data.suppliers.btn_add"))
        self.refresh_button.setText(tr("master_data.suppliers.btn_refresh"))
        self.suppliers_table.setHorizontalHeaderLabels([
            tr("master_data.suppliers.headers.id"),
            tr("master_data.suppliers.headers.name"),
            tr("master_data.suppliers.headers.contact"),
            tr("master_data.suppliers.headers.phone"),
            tr("master_data.suppliers.headers.email"),
            tr("master_data.suppliers.headers.city"),
        ])
        self.edit_button.setText(tr("master_data.suppliers.btn_edit"))
        self.delete_button.setText(tr("master_data.suppliers.btn_delete"))

    def _create_centered_item(self, text, is_numeric=False):
        """دالة مساعدة لإنشاء عنصر جدول محاذى للمركز مع دعم الترتيب الرقمي."""
        item = QTableWidgetItem()
        if is_numeric:
            try:
                # تخزين القيمة رقمياً لضمان ترتيب صحيح (10 تأتي بعد 9)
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
            self.load_suppliers_data()

    def showEvent(self, event):
        super().showEvent(event)
        self.ensure_loaded()

    def load_suppliers_data(self):
        """تحميل بيانات الموردين بشكل غير متزامن مع تطبيق التوسيط والترتيب وإخفاء الـ ID."""
        if self._load_timer.isActive():
            self._load_timer.stop()

        mgr = self.supplier_manager
        if mgr is None:
            return

        def _fetch():
            return mgr.get_all_suppliers() or []

        def _on_success(suppliers):
            self._rows = list(suppliers)
            self._has_loaded = True
            self._last_load_monotonic = time.monotonic()
            self._apply_filter()

        def _on_error(e):
            logging.error(f"Error loading suppliers: {e}")

        run_async(
            self,
            "suppliers_load",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _apply_filter(self):
        """فلترة وعرض الموردين من الذاكرة دون استعلام قاعدة البيانات."""
        self.suppliers_table.setSortingEnabled(False)
        search_term = self.search_input.text().strip()
        from database.name_search_utils import matches_bilingual_query

        self.suppliers_table.setRowCount(0)
        for supplier in self._rows:
            # فلترة البحث (عربي ⇄ فرنسي)
            if search_term and not matches_bilingual_query(
                search_term,
                supplier.get('Supplier_Name', ''),
                supplier.get('Email', ''),
                supplier.get('City', ''),
                supplier.get('Phone', ''),
            ):
                continue

            row = self.suppliers_table.rowCount()
            self.suppliers_table.insertRow(row)

            # 0. ID (مخفي، يحمل البيانات الكاملة في UserRole)
            id_item = self._create_centered_item(supplier['Supplier_ID'], is_numeric=True)
            id_item.setData(Qt.UserRole, supplier)
            self.suppliers_table.setItem(row, 0, id_item)

            # 1. Nom du Fournisseur
            self.suppliers_table.setItem(row, 1, self._create_centered_item(supplier.get('Supplier_Name', '')))

            # 2. Contact
            self.suppliers_table.setItem(row, 2, self._create_centered_item(supplier.get('Contact_Person') or '—'))

            # 3. Téléphone
            self.suppliers_table.setItem(row, 3, self._create_centered_item(supplier.get('Phone') or '—'))

            # 4. Email
            self.suppliers_table.setItem(row, 4, self._create_centered_item(supplier.get('Email') or '—'))

            # 5. Ville
            self.suppliers_table.setItem(row, 5, self._create_centered_item(supplier.get('City') or '—'))

        self.suppliers_table.setSortingEnabled(True)

    def open_add_dialog(self):
        dialog = SupplierDialog(parent=self)
        if dialog.exec():
            new_data = dialog.get_data()
            
            if new_data is None:
                return
            try:
                self.supplier_manager.add_supplier(**new_data)
                self.load_suppliers_data()
            except Exception as e:
                logging.error(f"Failed to add supplier: {e}")
                QMessageBox.critical(self, tr("master_data.suppliers.title_error"), tr("master_data.suppliers.msg_add_fail", error=e))

    def open_edit_dialog(self):
        """تعديل المورد المختار عند النقر المزدوج أو ضغط الزر."""
        row = self.suppliers_table.currentRow()
        if row < 0:
            return
        
        # جلب البيانات من UserRole المخزن في العمود المخفي 0
        current_data = self.suppliers_table.item(row, 0).data(Qt.UserRole)
        dialog = SupplierDialog(parent=self, data=current_data)
        
        if dialog.exec():
            new_data = dialog.get_data()
            try:
                self.supplier_manager.update_supplier(current_data['Supplier_ID'], **new_data)
                self.load_suppliers_data()
            except Exception as e:
                QMessageBox.critical(self, tr("master_data.suppliers.title_error"), tr("master_data.suppliers.msg_edit_fail", error=e))

    def delete_supplier(self):
        """حذف المورد المختار مع التحقق من الارتباطات."""
        row = self.suppliers_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr("master_data.suppliers.title_warning"), tr("master_data.suppliers.msg_select_delete"))
            return

        current_data = self.suppliers_table.item(row, 0).data(Qt.UserRole)
        supplier_id = int(current_data['Supplier_ID'])
        supplier_name = str(current_data.get('Supplier_Name') or '')

        # 1. Strictly block deleting any supplier with purchase orders, payments, or credit notes
        if hasattr(self.supplier_manager, "get_supplier_deletion_blockers"):
            blockers = self.supplier_manager.get_supplier_deletion_blockers(supplier_id)
            reasons = []
            if blockers.get("purchase_orders", 0) > 0:
                reasons.append(tr("master_data.suppliers.blocker_pos", count=blockers['purchase_orders']))
            if blockers.get("payments", 0) > 0:
                reasons.append(tr("master_data.suppliers.blocker_payments", count=blockers['payments']))
            if blockers.get("credit_notes", 0) > 0:
                reasons.append(tr("master_data.suppliers.blocker_credit_notes", count=blockers['credit_notes']))
            if reasons:
                QMessageBox.warning(
                    self,
                    tr("master_data.suppliers.delete_blocked_title"),
                    tr("master_data.suppliers.delete_blocked_msg", name=supplier_name, reasons="\n".join(reasons)),
                )
                return

        # 2. Even for a clean supplier, require Admin authorization before soft-deleting
        from PySide6.QtWidgets import QDialog
        from ui.widgets.appliance_desks.admin_auth_modal import AdminAuthModal
        dm = getattr(self, "data_manager", None)
        modal = AdminAuthModal(
            data_manager=dm,
            client_name=supplier_name,
            requested_amount=0.0,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title=tr("master_data.suppliers.admin_del_title"),
            header_title=tr("master_data.suppliers.admin_del_header"),
            amount_label=tr("master_data.suppliers.admin_del_amount"),
            confirm_text=tr("master_data.suppliers.admin_del_confirm"),
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return

        confirm = QMessageBox.question(self, tr("master_data.suppliers.title_delete_confirm"),
                                     tr("master_data.suppliers.msg_delete_confirm", name=supplier_name),
                                     QMessageBox.Yes | QMessageBox.No)
        if confirm == QMessageBox.Yes:
            try:
                # استخدام دالة الحذف المنطقي الأصلية
                success = self.supplier_manager.soft_delete_supplier(supplier_id)
                if success:
                    self.load_suppliers_data()
                else:
                    QMessageBox.warning(self, tr("master_data.suppliers.title_error"), tr("master_data.suppliers.msg_delete_blocked"))
            except Exception as e:
                QMessageBox.critical(self, tr("master_data.suppliers.title_error"), tr("master_data.suppliers.msg_delete_fail", error=e))