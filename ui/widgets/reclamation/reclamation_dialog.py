# ui/widgets/reclamation/reclamation_dialog.py

import logging
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTableWidget, QHeaderView,
    QTableWidgetItem, QLabel, QPushButton, QGroupBox, QFormLayout,
    QTextEdit, QMessageBox, QAbstractItemView, QInputDialog
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QBrush, QFont
import qtawesome as qta
from ui.formatting import format_quantity
from i18n import get_translator, is_rtl, tr

class ReclamationDialog(QDialog):
    """
    نافذة لعرض وتعديل تفاصيل الشكاوى.
    - تعرض فقط المنتجات التي بها مشاكل.
    - تتيح التحديد المتعدد لحذف الملاحظات.
    """
    def __init__(self, reception_data, manager, parent=None):
        super().__init__(parent)
        self.data = reception_data
        self.header = reception_data.get('Header', {})
        self.batches = reception_data.get('Batches', [])
        self.manager = manager
        self.br_id = self.header.get('BR_ID')

        self.setObjectName("ReclamationDialog")
        from ui.theme_tokens import (
            scoped_dialog_qss, PRIMARY_CTA_QSS, AMBER_OUTLINE_QSS, DANGER_OUTLINE_QSS, CLEAN_TABLE_QSS,
        )
        self.setStyleSheet(scoped_dialog_qss("ReclamationDialog"))
        self.resize(1000, 750)
        self._label_bindings = []
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        from ui.theme_tokens import (
            PRIMARY_CTA_QSS, AMBER_OUTLINE_QSS, DANGER_OUTLINE_QSS, CLEAN_TABLE_QSS,
        )
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)

        # --- 1. Header Info ---
        self.info_group = QGroupBox()
        info_layout = QHBoxLayout(self.info_group)

        def add_info_row(form, key, val):
            lbl = QLabel()
            form.addRow(lbl, QLabel(str(val)))
            self._label_bindings.append((lbl, key))

        form1 = QFormLayout()
        add_info_row(form1, "reclamation.dialog.lbl_supplier", self.header.get('Supplier_Name', '---'))
        add_info_row(form1, "reclamation.dialog.lbl_reception_date", self.header.get('Reception_Date', '---'))

        form2 = QFormLayout()
        add_info_row(form2, "reclamation.dialog.lbl_invoice_ref", self.header.get('Supplier_Invoice_Ref', '---'))
        add_info_row(form2, "reclamation.dialog.lbl_bl_ref", self.header.get('Supplier_BL_Ref', '---'))

        info_layout.addLayout(form1)
        info_layout.addLayout(form2)
        layout.addWidget(self.info_group)

        # --- 2. Edit Note Section (General) ---
        self.note_group = QGroupBox()
        note_layout = QVBoxLayout(self.note_group)

        self.txt_note = QTextEdit()

        gen_note = str(self.header.get('Variance_Notes') or '').strip()
        if gen_note.lower() in ('none', 'null'):
            gen_note = ''
        self.txt_note.setPlainText(gen_note)
        self.txt_note.setMaximumHeight(60)

        self.btn_save_note = QPushButton()
        self.btn_save_note.setMinimumHeight(34)
        self.btn_save_note.setFixedWidth(210)
        self.btn_save_note.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_save_note.clicked.connect(self.save_general_note)

        note_layout.addWidget(self.txt_note)
        note_layout.addWidget(self.btn_save_note, alignment=Qt.AlignRight)

        layout.addWidget(self.note_group)

        # --- 3. Products Table ---
        prod_layout = QHBoxLayout()
        self.lbl_table = QLabel()
        self.lbl_table.setStyleSheet("font-weight: 700; font-size: 14px; margin-top: 8px;")
        prod_layout.addWidget(self.lbl_table)
        prod_layout.addStretch()

        # زر تعديل ملاحظة المنتج
        self.btn_edit_prod_note = QPushButton()
        self.btn_edit_prod_note.setMinimumHeight(34)
        self.btn_edit_prod_note.setStyleSheet(AMBER_OUTLINE_QSS)
        self.btn_edit_prod_note.clicked.connect(self.edit_product_note)

        # زر حذف الملاحظة (جديد)
        self.btn_remove_note = QPushButton()
        self.btn_remove_note.setMinimumHeight(34)
        self.btn_remove_note.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_remove_note.clicked.connect(self.remove_selected_notes)

        prod_layout.addWidget(self.btn_edit_prod_note)
        prod_layout.addWidget(self.btn_remove_note)

        layout.addLayout(prod_layout)

        self.table = QTableWidget()
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.setColumnCount(5)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents) # Product Name
        self.table.setAlternatingRowColors(True)

        # إعدادات التحديد المتعدد ومنع التعديل المباشر
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection) # يسمح باختيار متعدد
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers) # يمنع ظهور حقل الكتابة عند النقر المزدوج
        self.table.setColumnHidden(0, True) # إخفاء عمود ID

        self.table.doubleClicked.connect(self.edit_product_note)

        self.populate_table()
        layout.addWidget(self.table)

        # --- 4. Close Button ---
        self.btn_close = QPushButton()
        self.btn_close.setFixedWidth(120)
        self.btn_close.clicked.connect(self.accept)
        layout.addWidget(self.btn_close, alignment=Qt.AlignRight)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("reclamation.dialog.title", br_id=self.br_id))
        self.info_group.setTitle(tr("reclamation.dialog.group_general"))
        for lbl, key in self._label_bindings:
            lbl.setText(tr(key))
        self.note_group.setTitle(tr("reclamation.dialog.group_note"))
        self.txt_note.setPlaceholderText(tr("reclamation.dialog.note_placeholder"))
        self.btn_save_note.setText(tr("reclamation.dialog.btn_save_note"))
        self.lbl_table.setText(tr("reclamation.dialog.lbl_products_non_conforming"))
        self.btn_edit_prod_note.setText(tr("reclamation.dialog.btn_edit_note"))
        self.btn_remove_note.setText(tr("reclamation.dialog.btn_remove_note"))
        self.btn_close.setText(tr("reclamation.dialog.btn_close"))

        headers = get_translator().t("reclamation.dialog.headers")
        if isinstance(headers, list) and len(headers) == 5:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels(["ID", "Produit", "Lot", "Qté", "Note / Réclamation"])
        self.populate_table()

    def populate_table(self):
        self.table.setRowCount(0)

        # الفلترة: عرض المنتجات التي تحتوي على ملاحظة حقيقية وليست None
        problematic_items = [
            b for b in self.batches
            if b.get('Reception_Note')
            and str(b.get('Reception_Note')).strip() != ''
            and str(b.get('Reception_Note')).strip().lower() not in ('none', 'null')
        ]

        for row, item in enumerate(problematic_items):
            self.table.insertRow(row)

            batch_id = item.get('Batch_ID')

            prod_name_val = item.get('Product_Name') or tr("reclamation.dialog.unknown_product")
            if str(prod_name_val).strip().lower() in ('none', 'null'):
                prod_name_val = tr("reclamation.dialog.unknown_product")

            barcode_val = item.get('Internal_Barcode') or ''
            if str(barcode_val).strip().lower() in ('none', 'null'):
                barcode_val = ''

            if barcode_val:
                prod_name = tr("reclamation.dialog.product_with_code", name=prod_name_val, code=barcode_val)
            else:
                prod_name = f"{prod_name_val}"

            lot = str(item.get('Lot_Number') or '').strip()
            if lot.lower() in ('none', 'null'):
                lot = ''

            qty = format_quantity(item.get('Quantity_Initial', 0), item.get('Stock_Unit', 'U'))

            note = str(item.get('Reception_Note') or '').strip()
            if note.lower() in ('none', 'null'):
                note = ''

            self.table.setItem(row, 0, QTableWidgetItem(str(batch_id)))
            self.table.setItem(row, 1, QTableWidgetItem(prod_name))
            self.table.setItem(row, 2, QTableWidgetItem(lot))
            self.table.setItem(row, 3, QTableWidgetItem(qty))

            note_item = QTableWidgetItem(note)
            note_item.setForeground(QBrush(QColor("#c0392b"))) # أحمر
            note_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(row, 4, note_item)

    def save_general_note(self):
        """حفظ الملاحظة العامة للرأس"""
        new_note = self.txt_note.toPlainText().strip()
        if hasattr(self.manager.reception, 'update_variance_note'):
            if self.manager.reception.update_variance_note(self.br_id, new_note):
                QMessageBox.information(self, tr("common.success"), tr("reclamation.dialog.msg_general_updated"))
            else:
                QMessageBox.critical(self, tr("common.error"), tr("reclamation.dialog.msg_update_failed"))

    def edit_product_note(self):
        """فتح نافذة لتعديل ملاحظة المنتج المحدد"""
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.warning(self, tr("reclamation.dialog.msg_select_title"), tr("reclamation.dialog.msg_select_row"))
            return

        # نأخذ أول سطر محدد فقط للتعديل النصي
        row = rows[0].row()

        batch_id = int(self.table.item(row, 0).text())
        prod_name = self.table.item(row, 1).text()
        current_note = self.table.item(row, 4).text()

        text, ok = QInputDialog.getMultiLineText(
            self,
            tr("reclamation.dialog.edit_note_title"),
            tr("reclamation.dialog.edit_note_prompt", product=prod_name),
            current_note
        )

        if ok:
            text = text.strip()
            # إذا مسح النص، نعتبره حذفاً
            if not text:
                self.remove_note_by_id(batch_id)
                return

            if self.manager.reception.update_batch_note(batch_id, text):
                # تحديث الذاكرة
                for b in self.batches:
                    if b.get('Batch_ID') == batch_id:
                        b['Reception_Note'] = text
                        break
                self.populate_table() # إعادة تحميل الجدول
                QMessageBox.information(self, tr("common.success"), tr("reclamation.dialog.msg_note_updated"))
            else:
                QMessageBox.critical(self, tr("common.error"), tr("reclamation.dialog.msg_update_failed"))

    def remove_selected_notes(self):
        """حذف الملاحظات للمنتجات المحددة (تحديد متعدد)"""
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.warning(self, tr("reclamation.dialog.msg_select_title"), tr("reclamation.dialog.msg_select_rows"))
            return

        count = len(rows)
        confirm = QMessageBox.question(
            self, tr("common.confirm"),
            tr("reclamation.dialog.msg_confirm_remove", count=count),
            QMessageBox.Yes | QMessageBox.No
        )

        if confirm == QMessageBox.Yes:
            success_count = 0
            for index in rows:
                row = index.row()
                batch_id = int(self.table.item(row, 0).text())

                # تحديث قاعدة البيانات (جعل الملاحظة فارغة)
                if self.manager.reception.update_batch_note(batch_id, ""):
                    # تحديث الذاكرة
                    for b in self.batches:
                        if b.get('Batch_ID') == batch_id:
                            b['Reception_Note'] = ""
                            break
                    success_count += 1

            if success_count > 0:
                self.populate_table() # إعادة تحميل الجدول لإخفاء المنتجات التي تم إصلاحها
                QMessageBox.information(self, tr("common.success"), tr("reclamation.dialog.msg_removed_count", count=success_count))

    def remove_note_by_id(self, batch_id):
        """دالة مساعدة لحذف ملاحظة واحدة"""
        if self.manager.reception.update_batch_note(batch_id, ""):
            for b in self.batches:
                if b.get('Batch_ID') == batch_id:
                    b['Reception_Note'] = ""
                    break
            self.populate_table()
            QMessageBox.information(self, tr("common.success"), tr("reclamation.dialog.msg_removed_one"))
