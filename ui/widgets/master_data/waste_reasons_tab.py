# ui/widgets/master_data/waste_reasons_tab.py - Version Française Mises à jour

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, 
                               QTableWidgetItem, QHeaderView, QPushButton, QLineEdit, 
                               QMessageBox)
from PySide6.QtCore import Qt
from i18n import get_translator, is_rtl, tr
from .dialogs import WasteReasonDialog

class WasteReasonsTab(QWidget):
    """
    تبويب إدارة أسباب التلف (Waste Reasons).
    تم التحديث: محاذاة مركزية، ترتيب تلقائي، إخفاء عمود ID، ودعم النقر المزدوج.
    """
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self._initialized = False
        self.init_ui()
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_data()

    def init_ui(self):
        layout = QVBoxLayout(self)

        # --- Barre d'outils (Toolbar) ---
        toolbar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Rechercher les raisons (Nom)...")
        self.search_input.setMinimumHeight(35)
        self.search_input.textChanged.connect(self.load_data)
        
        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS, CLEAN_TABLE_QSS
        self.btn_add = QPushButton()
        self.btn_add.setMinimumHeight(35)
        self.btn_add.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_add.clicked.connect(self.open_add_dialog)

        self.btn_refresh = QPushButton()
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
        self.table.setHorizontalHeaderLabels(["ID", "Raison", "Statut (Active)"])
        
        # 1. تفعيل الترتيب عند الضغط على العناوين
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionsClickable(True)
        
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        # 2. إخفاء عمود المعرف (ID) بصرياً
        self.table.setColumnHidden(0, True)
        
        # ربط النقر المزدوج لفتح واجهة التعديل
        self.table.doubleClicked.connect(self.open_edit_dialog)
        
        layout.addWidget(self.table)
        
        # --- Actions Inferieures ---
        actions = QHBoxLayout()
        self.btn_edit = QPushButton()
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.clicked.connect(self.open_edit_dialog)
        
        self.btn_delete = QPushButton()
        self.btn_delete.setMinimumHeight(34)
        self.btn_delete.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_delete.clicked.connect(self.delete_reason)
        
        actions.addStretch()
        actions.addWidget(self.btn_edit)
        actions.addWidget(self.btn_delete)
        layout.addLayout(actions)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.search_input.setPlaceholderText(tr("master_data.waste_reasons.search_placeholder"))
        self.btn_add.setText(tr("master_data.waste_reasons.btn_add"))
        self.btn_refresh.setText(tr("master_data.waste_reasons.btn_refresh"))
        self.table.setHorizontalHeaderLabels([
            tr("master_data.waste_reasons.headers.id"),
            tr("master_data.waste_reasons.headers.reason"),
            tr("master_data.waste_reasons.headers.status"),
        ])
        self.btn_edit.setText(tr("master_data.waste_reasons.btn_edit"))
        self.btn_delete.setText(tr("master_data.waste_reasons.btn_delete"))
        if self._initialized:
            self.load_data()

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
    
    def showEvent(self, event):
        super().showEvent(event)
        self.load_data()

    def load_data(self):
        """تحميل بيانات أسباب التلف مع تطبيق التوسيط والترتيب وإخفاء الـ ID."""
        if not self.manager: return
        try:
            # إيقاف الترتيب مؤقتاً لتجنب المشاكل أثناء ملء الجدول
            self.table.setSortingEnabled(False)
            
            # جلب كافة الأسباب بما في ذلك غير النشطة للعرض
            data = self.manager.get_all_reasons(include_inactive=True)
            txt = self.search_input.text().lower()
            
            self.table.setRowCount(0)
            row_idx = 0
            for item in data:
                # فلترة البحث
                if txt and txt not in str(item.get('Reason_Name')).lower():
                    continue
                
                self.table.insertRow(row_idx)
                
                # 0. ID (مخفي، يحمل البيانات الكاملة في UserRole)
                id_item = self._create_centered_item(item['Reason_ID'], is_numeric=True)
                id_item.setData(Qt.UserRole, item)
                self.table.setItem(row_idx, 0, id_item)
                
                # 1. Raison (الاسم)
                name_item = self._create_centered_item(item.get('Reason_Name', ''))
                
                # تمييز العناصر غير النشطة باللون الرمادي
                is_active = bool(item.get('Is_Active'))
                if not is_active:
                     name_item.setForeground(Qt.gray)
                self.table.setItem(row_idx, 1, name_item)
                
                # 2. Statut (الحالة)
                active_str = tr("master_data.waste_reasons.val_yes") if is_active else tr("master_data.waste_reasons.val_no")
                self.table.setItem(row_idx, 2, self._create_centered_item(active_str))
                
                row_idx += 1

            # إعادة تفعيل الترتيب
            self.table.setSortingEnabled(True)
        except Exception as e:
            print(f"Erreur lors du chargement des raisons : {e}")

    def open_add_dialog(self):
        """فتح نافذة إضافة سبب جديد."""
        dialog = WasteReasonDialog(self)
        if dialog.exec():
            data = dialog.get_data()
            try:
                # الحفاظ على منطق الإضافة الأصلي (الاسم فقط)
                self.manager.add_reason(name=data['Reason_Name'])
                self.load_data()
            except Exception as e:
                QMessageBox.critical(self, tr("master_data.waste_reasons.title_error"), tr("master_data.waste_reasons.msg_add_fail", error=e))

    def open_edit_dialog(self):
        """تعديل السبب المختار عند النقر المزدوج أو ضغط الزر."""
        row = self.table.currentRow()
        if row < 0: return
        
        # جلب البيانات من UserRole المخزن في العمود المخفي 0
        item_data = self.table.item(row, 0).data(Qt.UserRole)
        dialog = WasteReasonDialog(self, item_data)
        
        if dialog.exec():
            new_data = dialog.get_data()
            try:
                reason_id = item_data['Reason_ID']
                
                # الحفاظ على منطق التعديل المنفصل في الـ Backend
                # 1. تحديث الاسم إذا تغير
                if new_data['Reason_Name'] != item_data['Reason_Name']:
                    self.manager.update_reason_name(reason_id, new_data['Reason_Name'])
                
                # 2. تحديث حالة التفعيل إذا تغيرت
                if new_data['Is_Active'] != item_data['Is_Active']:
                    self.manager.set_reason_active_status(reason_id, new_data['Is_Active'])

                self.load_data()
            except Exception as e:
                QMessageBox.critical(self, tr("master_data.waste_reasons.title_error"), tr("master_data.waste_reasons.msg_edit_fail", error=e))

    def delete_reason(self):
        """تعطيل السبب المختار (إلغاء تفعيل) بدلاً من الحذف الفيزيائي."""
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr("master_data.waste_reasons.title_warning"), tr("master_data.waste_reasons.msg_select_delete"))
            return
            
        item_data = self.table.item(row, 0).data(Qt.UserRole)
        
        # التحقق إذا كان السبب غير نشط بالفعل
        if not item_data['Is_Active']:
             QMessageBox.information(self, tr("master_data.waste_reasons.title_warning"), tr("master_data.waste_reasons.msg_already_inactive"))
             return

        if QMessageBox.question(self, tr("master_data.waste_reasons.title_confirm"), tr("master_data.waste_reasons.msg_deactivate_confirm", name=item_data['Reason_Name'])) == QMessageBox.Yes:
            try:
                # استخدام وظيفة تغيير الحالة الأصلية
                self.manager.set_reason_active_status(item_data['Reason_ID'], False)
                self.load_data()
            except Exception as e:
                QMessageBox.critical(self, tr("master_data.waste_reasons.title_error"), tr("master_data.waste_reasons.msg_op_fail", error=e))