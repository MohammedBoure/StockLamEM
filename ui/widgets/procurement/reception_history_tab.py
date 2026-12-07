# ui/widgets/procurement/reception_history_tab.py

import os
import logging
import traceback
from datetime import datetime
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QFrame,QMenu,
                               QTableWidgetItem, QHeaderView, QPushButton, QLineEdit,QInputDialog,
                               QMessageBox, QDialog, QLabel, QFormLayout, QFileDialog,
                               QDateEdit, QComboBox, QSizePolicy)
from PySide6.QtGui import QColor, QFont,QAction
from PySide6.QtCore import Qt, QDate, Signal 
from ui.widgets.flow_layout import FlowLayout

# --- ReportLab Imports for PDF ---
try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors, utils
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
    from reportlab.lib.units import cm
    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False

from .reception_dialog import ReceptionDialog
from ui.formatting import format_money, _to_decimal
from ui.widgets.settings.pdf.pdf_stamp import fit_stamp_size_cm, get_active_stamp, SignatureFooter
from ui.widgets.settings.local_settings import get_local_settings_store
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

class ReceptionHistoryTab(QWidget):
    """
    تبويب يعرض سجل جميع عمليات الاستلام المكتملة.
    """
    request_create_avoir = Signal(dict)
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self._ui_ready = False
        self.init_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # --- Toolbar ---
        toolbar = FlowLayout(margin=0, h_spacing=8, v_spacing=6)
        
        self.lbl_date = QLabel()
        self.date_from = QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        current_date = QDate.currentDate()
        self.date_from.setDate(QDate(current_date.year(), current_date.month(), 1))
        self.date_from.dateChanged.connect(self.load_data)

        self.lbl_to = QLabel()
        self.date_to = QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setDate(current_date)
        self.date_to.dateChanged.connect(self.load_data)

        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS
        self.search_input = QLineEdit()
        self.search_input.setMinimumWidth(160)
        self.search_input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search_input.textChanged.connect(self.load_data)
        
        # --- [جديد] فلتر الموردين ---
        self.supplier_filter = QComboBox()
        self.supplier_filter.setMinimumWidth(160)
        self.supplier_filter.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.supplier_filter.addItem("", None)
        self.load_suppliers() # تعبئة القائمة
        self.supplier_filter.currentTextChanged.connect(self.load_data)
        # -----------------------------

        self.status_filter = QComboBox()
        self.status_filter.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        from ui.icons import get_duotone_icon
        self._status_filter_items = [
            ("procurement.reception_history.status_all", "ALL", "filter"),
            ("procurement.reception_history.status_completed", "Terminée", "kpi_recovered"),
            ("procurement.reception_history.status_variance", "Variance détectée", "alert_warning"),
            ("procurement.reception_history.status_pending_audit", "Pending Audit", "kpi_overdue"),
            ("procurement.reception_history.status_with_notes", "Avec notes", "statement"),
        ]
        for key, code, st_ic in self._status_filter_items:
            self.status_filter.addItem(get_duotone_icon(st_ic, 15), tr(key), code)
        self.status_filter.currentTextChanged.connect(self.load_data)
        
        from ui.icons import apply_button_icon
        self.btn_refresh = QPushButton()
        apply_button_icon(self.btn_refresh, "refresh", 15)
        self.btn_refresh.setMinimumHeight(34)
        self.btn_refresh.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_refresh.clicked.connect(self.load_data)

        self.btn_new_direct_bl = QPushButton()
        apply_button_icon(self.btn_new_direct_bl, "plus_white", 15)
        self.btn_new_direct_bl.setMinimumHeight(34)
        self.btn_new_direct_bl.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_new_direct_bl.clicked.connect(self.create_direct_reception)
        
        self.btn_edit = QPushButton()
        apply_button_icon(self.btn_edit, "edit", 15)
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.clicked.connect(self.edit_reception)

        self.btn_pdf = QPushButton()
        apply_button_icon(self.btn_pdf, "pdf_doc", 15)
        self.btn_pdf.setMinimumHeight(34)
        self.btn_pdf.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_pdf.clicked.connect(self.export_reception_pdf)
        
        dates_wrap = QWidget()
        dates_wrap.setStyleSheet("background: transparent;")
        dw_lay = QHBoxLayout(dates_wrap)
        dw_lay.setContentsMargins(0, 0, 0, 0)
        dw_lay.setSpacing(6)
        dw_lay.addWidget(self.lbl_date)
        dw_lay.addWidget(self.date_from)
        dw_lay.addWidget(self.lbl_to)
        dw_lay.addWidget(self.date_to)

        toolbar.addWidget(dates_wrap)
        toolbar.addWidget(self.search_input)
        toolbar.addWidget(self.supplier_filter) # إضافة الفلتر هنا
        toolbar.addWidget(self.status_filter)
        toolbar.addWidget(self.btn_refresh)
        toolbar.addWidget(self.btn_new_direct_bl)
        toolbar.addWidget(self.btn_edit)
        toolbar.addWidget(self.btn_pdf)
        
        layout.addLayout(toolbar)

        # --- Table ---
        self.table = QTableWidget()
        self.table.setColumnCount(9)
        self.table.setColumnHidden(5, True)  # TVA non requise dans Bons de Réceptions
        
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setColumnHidden(0, True)
        
        # 2. تفعيل القائمة المخصصة (Right Click)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_context_menu)
        
        self.table.doubleClicked.connect(self.edit_reception)
        
        layout.addWidget(self.table)
        self.retranslate_ui()
        self.load_data()
        self._ui_ready = True

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_date.setText(tr("procurement.reception_history.lbl_date"))
        self.lbl_to.setText(tr("procurement.reception_history.lbl_to"))
        self.search_input.setPlaceholderText(tr("procurement.reception_history.search_placeholder"))

        self.supplier_filter.blockSignals(True)
        if self.supplier_filter.count() > 0:
            self.supplier_filter.setItemText(0, tr("procurement.reception_history.all_suppliers"))
        self.supplier_filter.blockSignals(False)

        self.status_filter.blockSignals(True)
        for idx, (key, _code, _ic) in enumerate(self._status_filter_items):
            if idx < self.status_filter.count():
                self.status_filter.setItemText(idx, tr(key))
        self.status_filter.blockSignals(False)

        self.btn_refresh.setText(tr("procurement.reception_history.btn_refresh"))
        self.btn_new_direct_bl.setText(tr("procurement.reception_history.btn_new_direct_bl"))
        self.btn_new_direct_bl.setToolTip(tr("procurement.reception_history.btn_new_direct_bl_tooltip"))
        self.btn_edit.setText(tr("procurement.reception_history.btn_edit"))
        self.btn_pdf.setText(tr("procurement.reception_history.btn_pdf"))

        headers = get_translator().t("procurement.reception_history.headers")
        if isinstance(headers, list) and len(headers) == 9:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels([
                "ID (BR)", "Réf. Facture", "Fournisseur", "Date", "Total HT", "Total TVA", "Remise", "Total TTC", "Origine (PO)"
            ])

        if self._ui_ready:
            self.load_data()

    def load_suppliers(self):
        """[جديد] تحميل قائمة الموردين في الفلتر"""
        try:
            # نتأكد من وجود مدير الموردين
            if hasattr(self.manager, 'suppliers'):
                suppliers = self.manager.suppliers.get_all_suppliers()
                for s in suppliers:
                    self.supplier_filter.addItem(s['Supplier_Name'], s['Supplier_ID'])
        except Exception as e:
            logging.error(f"Erreur chargement fournisseurs history: {e}")

    def open_reclamation_dialog(self):
        """فتح نافذة صغيرة لإضافة ملاحظة عامة على الاستلام"""
        row = self.table.currentRow()
        if row < 0: return
        
        item = self.table.item(row, 0)
        if not item: return
        
        # استرجاع البيانات المخزنة (التي تحتوي الآن على Variance_Notes بفضل تعديل المدير)
        reception_data = item.data(Qt.UserRole)
        br_id = reception_data.get('BR_ID')
        current_note = reception_data.get('Variance_Notes', '')
        
        # فتح مربع حوار للنصوص المتعددة الأسطر
        text, ok = QInputDialog.getMultiLineText(
            self, 
            tr("procurement.reception_history.note_dialog_title"), 
            tr("procurement.reception_history.note_dialog_prompt", br_id=br_id), 
            current_note
        )
        
        if ok:
            # استدعاء دالة التحديث الموجودة بالفعل في المدير
            if hasattr(self.manager.reception, 'update_variance_note'):
                success = self.manager.reception.update_variance_note(br_id, text.strip())
                if success:
                    QMessageBox.information(self, tr("common.success"), tr("procurement.reception_history.msg_note_saved"))
                    self.load_data() # تحديث الجدول لإظهار التغييرات (الأيقونات أو الألوان)
                else:
                    QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_note_failed"))
            else:
                QMessageBox.warning(self, tr("common.error"), tr("procurement.reception_history.msg_note_missing_fn"))

    def show_context_menu(self, pos):
        index = self.table.indexAt(pos)
        if not index.isValid(): return

        from ui.icons import get_duotone_icon
        menu = QMenu(self)
        
        # خيار التعديل
        action_edit = QAction(get_duotone_icon("edit", 16), tr("procurement.reception_history.ctx_edit"), self)
        action_edit.triggered.connect(self.edit_reception)
        menu.addAction(action_edit)

        # [جديد] خيار إضافة/تعديل ملاحظة
        action_note = QAction(get_duotone_icon("reclamations", 16), tr("procurement.reception_history.ctx_note"), self)
        action_note.triggered.connect(self.open_reclamation_dialog)
        menu.addAction(action_note)

        menu.addSeparator()

        # خيار الـ PDF
        action_pdf = QAction(get_duotone_icon("pdf_doc", 16), tr("procurement.reception_history.ctx_pdf"), self)
        action_pdf.triggered.connect(self.export_reception_pdf)
        menu.addAction(action_pdf)

        menu.addSeparator()

        # خيار الـ Avoir
        action_avoir = QAction(get_duotone_icon("return_arrow", 16), tr("procurement.reception_history.ctx_avoir"), self)
        action_avoir.triggered.connect(self.trigger_create_avoir)
        menu.addAction(action_avoir)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def trigger_create_avoir(self):
        row = self.table.currentRow()
        if row < 0: return
        
        item = self.table.item(row, 0)
        if not item: return
        
        reception_basic = item.data(Qt.UserRole)
        br_id = reception_basic.get('BR_ID')

        full_data = self.manager.reception.get_reception_details(br_id)
        
        if full_data:
            self.request_create_avoir.emit(full_data)
        else:
            QMessageBox.warning(self, tr("common.error"), tr("procurement.reception_history.msg_load_details_failed"))

    def _create_centered_item(self, text, is_numeric=False, raw_value=None):
        if is_numeric:
            item = NumericTableWidgetItem(str(text))
            val = raw_value if raw_value is not None else float(_to_decimal(text))
            item.setData(Qt.UserRole, val)
        else:
            item = QTableWidgetItem(str(text))
        
        item.setTextAlignment(Qt.AlignCenter)
        return item

    def _has_variance_notes(self, po_id: int) -> bool:
        try:
            with self.manager.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = "SELECT COUNT(*) FROM Inventory_Batches b JOIN Reception_Log rl ON b.BR_ID = rl.BR_ID WHERE rl.PO_ID = %s AND b.Reception_Note IS NOT NULL AND b.Reception_Note != ''"
                cursor.execute(query, (po_id,))
                count = cursor.fetchone()[0]
                return count > 0
        except Exception as e:
            logging.error(f"Error checking variance notes: {e}")
            return False
        
    def _has_po_notes(self, po_id: int) -> bool:
        try:
            with self.manager.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = "SELECT COUNT(*) FROM PO_Details WHERE PO_ID = %s AND Item_Note IS NOT NULL AND Item_Note != ''"
                cursor.execute(query, (po_id,))
                count = cursor.fetchone()[0]
                return count > 0
        except Exception as e:
            logging.error(f"Error checking PO notes: {e}")
            return False

    def load_data(self):
        """
        تحميل سجل الاستلام مع منع التكرار وفلترة البيانات.
        """
        try:
            logging.info("Actualisation de l'historique des réceptions...")
            self.table.setSortingEnabled(False)  # إيقاف الفرز مؤقتاً لتحسين الأداء
            
            # جلب البيانات الخام من المدير
            receptions = self.manager.reception.get_all_receptions()
            self.table.setRowCount(0)
            
            # 1. إعداد متغيرات الفلترة
            from_date = datetime.combine(self.date_from.date().toPyDate(), datetime.min.time())
            to_date = datetime.combine(self.date_to.date().toPyDate(), datetime.max.time())
            
            search_txt = self.search_input.text().lower().strip()
            filter_status = self.status_filter.currentData()
            
            # [جديد] الحصول على المورد المختار
            supplier_idx = self.supplier_filter.currentIndex()
            supplier_sel = self.supplier_filter.currentText()

            # 2. مجموعة لتتبع المعرفات المضافة (منع التكرار)
            added_ids = set()

            for reception in receptions:
                br_id = reception.get('BR_ID')
                if not br_id or br_id in added_ids:
                    continue  

                # 3. التحقق من التاريخ
                r_date = reception.get('Reception_Date')
                try:
                    current_r_date = None
                    if isinstance(r_date, str):
                        current_r_date = datetime.strptime(r_date[:10], '%Y-%m-%d')
                    elif hasattr(r_date, 'year'): 
                        current_r_date = datetime(r_date.year, r_date.month, r_date.day)
                    
                    if current_r_date and not (from_date <= current_r_date <= to_date):
                        continue
                except Exception:
                    pass 

                # 4. فلترة المورد (جديد)
                if supplier_idx > 0 and reception.get('Supplier_Name') != supplier_sel:
                    continue

                # 5. البحث النصي
                full_search_str = f"{br_id} {reception.get('Supplier_Name', '')} {reception.get('Supplier_Invoice_Ref', '')} {reception.get('Supplier_BL_Ref', '')} {reception.get('PO_ID', '')}".lower()
                if search_txt and search_txt not in full_search_str:
                    continue
                
                # 6. فلترة الحالة
                po_id = reception.get('PO_ID')
                has_notes = False
                if po_id:
                    has_notes = (self._has_variance_notes(po_id) or self._has_po_notes(po_id))
                
                status_match = True
                db_status = reception.get('Status', 'Completed')

                if filter_status == "Avec notes":
                    if not has_notes: status_match = False
                elif filter_status == "Variance détectée":
                    if not self._has_variance_notes(po_id): status_match = False
                elif filter_status not in (None, "ALL") and filter_status != db_status:
                    status_match = False
                
                if not status_match:
                    continue

                # 7. إضافة السطر للجدول
                row = self.table.rowCount()
                self.table.insertRow(row)
                
                # حساب القيم المالية
                total_ht = float(reception.get('Invoice_Total_HT') or 0)
                total_tva = float(reception.get('Invoice_Total_TVA') or 0)
                total_ttc = float(reception.get('Invoice_Total_TTC') or 0)
                
                remise = float(reception.get('Total_Discount') or 0)
                if remise == 0 and total_ttc > 0:
                    remise = max(0.0, (total_ht + total_tva) - total_ttc)

                display_date = current_r_date.strftime('%Y-%m-%d') if current_r_date else str(r_date)

                ref_invoice = reception.get('Supplier_Invoice_Ref')
                ref_bl = reception.get('Supplier_BL_Ref')
                
                ref_invoice = str(ref_invoice).strip() if ref_invoice else None
                ref_bl = str(ref_bl).strip() if ref_bl else None

                display_ref = ref_invoice if ref_invoice else (ref_bl if ref_bl else '---')

                self.table.setItem(row, 0, self._create_centered_item(br_id))
                self.table.setItem(row, 1, self._create_centered_item(display_ref)) 
                self.table.setItem(row, 2, self._create_centered_item(reception.get('Supplier_Name', 'N/A')))
                self.table.setItem(row, 3, self._create_centered_item(display_date))
                self.table.setItem(row, 4, self._create_centered_item(format_money(total_ht), is_numeric=True, raw_value=total_ht))
                self.table.setItem(row, 5, self._create_centered_item(format_money(total_tva), is_numeric=True, raw_value=total_tva))
                self.table.setItem(row, 6, self._create_centered_item(format_money(remise), is_numeric=True, raw_value=remise))
                self.table.setItem(row, 7, self._create_centered_item(format_money(total_ttc), is_numeric=True, raw_value=total_ttc))
                self.table.setItem(
                    row, 8,
                    self._create_centered_item(
                        tr("procurement.reception_history.origin_po", po_id=po_id)
                        if po_id else tr("procurement.reception_history.origin_direct")
                    )
                )
                
                self.table.item(row, 0).setData(Qt.UserRole, reception)
                
                # --- [تم إلغاء التنسيق الخاص بالملاحظات] ---
                # if has_notes:
                #    self._apply_row_style(row, "#e74c3c", "white")
                # ----------------------------------------

                added_ids.add(br_id)

            logging.info(f"Terminé : {self.table.rowCount()} réceptions affichées.")

        except Exception as e:
            logging.error(f"Error loading receptions: {e}\n{traceback.format_exc()}")
        
        finally:
            self.table.setSortingEnabled(True)

    def _apply_row_style(self, row, bg_color, fg_color):
        for col in range(self.table.columnCount()):
            item = self.table.item(row, col)
            if item:
                item.setBackground(QColor(bg_color))
                item.setForeground(QColor(fg_color))
                item.setFont(QFont("Arial", 9, QFont.Bold))

    def create_direct_reception(self):
        """إنشاء وصل استلام (BL) مباشر مرتبط بمورد بدون أمر شراء (Bon de Commande)."""
        try:
            sup_id = self.supplier_filter.currentData() if self.supplier_filter.currentIndex() > 0 else None
            sup_name = self.supplier_filter.currentText() if sup_id is not None else None
            locations = self.manager.locations.get_all_locations_flat()

            po_data = {
                "PO_ID": None,
                "Supplier_ID": sup_id,
                "Supplier_Name": sup_name,
            }
            dialog = ReceptionDialog(
                po_data=po_data,
                locations_list=locations,
                location_manager=self.manager.locations,
                manager=self.manager,
                printer_manager=self.manager.printer,
                parent=self,
                edit_mode=False,
            )
            if dialog.exec() or getattr(dialog, 'br_id', None):
                self.load_data()
        except Exception as e:
            logging.error(f"Error creating direct BL reception: {str(e)}")
            QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_direct_bl_failed", error=str(e)))

    def edit_reception(self):
        """
        فتح نافذة التعديل (يتم استدعاؤها عند الضغط المزدوج أو زر التعديل).
        """
        try:
            row = self.table.currentRow()
            if row < 0:
                QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.reception_history.msg_select_reception"))
                return
            
            item = self.table.item(row, 0)
            if not item: return

            reception = item.data(Qt.UserRole)
            if not reception:
                QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_reception_not_found"))
                return

            br_id = reception.get('BR_ID')
            po_id = reception.get('PO_ID')

            if not br_id:
                QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_missing_br_id"))
                return

            logging.info(f"Ouverture modification BR: {br_id}, PO: {po_id}")

            full_po_data = self.manager.po.get_full_order_details(po_id) if po_id else None
            if not full_po_data:
                # محاولة تحميل جزئي إذا لم نجد PO (لأنه قد يكون PO وهمي أو محذوف)
                # لكن الأفضل هنا افتراض وجود بيانات
                pass

            locations = self.manager.locations.get_all_locations_flat()
            reception_data = self.manager.reception.get_reception_summary(br_id)
            
            if not reception_data:
                raise ValueError(f"Impossible de charger le résumé de la réception #{br_id}")
            
            # إذا لم يوجد PO linked، نصنع واحداً وهمياً للعرض
            if not full_po_data:
                full_po_data = {
                    'PO_ID': po_id, 
                    'Supplier_Name': reception.get('Supplier_Name'), 
                    'Supplier_ID': reception.get('Supplier_ID')
                }

            dialog = ReceptionDialog(
                po_data=full_po_data,
                locations_list=locations,
                location_manager=self.manager.locations, 
                manager=self.manager.reception,
                printer_manager=self.manager.printer,
                parent=self,
                edit_mode=True,
                reception_data=reception_data
            )
            
            if dialog.exec():
                self.load_data()
                
        except Exception as e:
            logging.error(f"Error editing reception: {str(e)}")
            QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_open_edit_failed", error=str(e)))

    def export_reception_pdf(self):
        """
        تصدير ملف PDF مع التفاف النص وإظهار الباركود.
        """
        if not HAS_REPORTLAB:
            QMessageBox.warning(self, tr("common.error"), tr("procurement.reception_history.msg_no_reportlab"))
            return

        row = self.table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.reception_history.msg_select_export"))
            return

        item = self.table.item(row, 0)
        reception_data_basic = item.data(Qt.UserRole)
        br_id = reception_data_basic.get('BR_ID')

        try:
            # جلب البيانات التفصيلية
            full_data = self.manager.reception.get_reception_details(br_id)
            if not full_data:
                QMessageBox.warning(self, tr("common.error"), tr("procurement.reception_history.msg_fetch_details_failed"))
                return

            header = full_data['Header']
            batches = full_data['Batches']

            path, _ = QFileDialog.getSaveFileName(
                self,
                tr("procurement.reception_history.save_pdf_title"),
                f"Bon_Reception_BR_{br_id}.pdf",
                tr("procurement.reception_history.pdf_filter")
            )
            if not path: return

            # إعداد الصفحة
            doc = SimpleDocTemplate(path, pagesize=A4, rightMargin=20, leftMargin=20, topMargin=30, bottomMargin=30)
            elements = []
            styles = getSampleStyleSheet()
            
            # نمط مخصص للنصوص داخل الجدول
            cell_style = ParagraphStyle(
                'CellStyle',
                parent=styles['Normal'],
                fontSize=9,
                leading=11,  # المسافة بين السطور
                alignment=1  # توسيط
            )
            
            # نمط مخصص لاسم المنتج (محاذاة لليسار)
            product_style = ParagraphStyle(
                'ProductStyle',
                parent=styles['Normal'],
                fontSize=9,
                leading=11,
                alignment=0  # محاذاة لليسار
            )

            # --- العنوان ---
            company_text = "<b><font color='#333333'>MODERN</font><font color='#16a085'>LAM</font></b>"
            elements.append(Paragraph(company_text, styles["Heading2"]))
            elements.append(Spacer(1, 0.5 * cm))
            
            title_st = styles["Heading1"]
            title_st.alignment = 1
            elements.append(Paragraph("<b>BON DE RÉCEPTION</b>", title_st))
            elements.append(Spacer(1, 1 * cm))

            # --- المعلومات ---
            info_data = [
                [f"N° Bon : #{br_id}", f"Date : {header.get('Reception_Date')}"],
                [f"Fournisseur : {header.get('Supplier_Name')}", f"Réf PO : #{header.get('PO_ID')}"],
                [f"Réf Facture : {header.get('Supplier_Invoice_Ref')}", ""]
            ]
            it = Table(info_data, colWidths=[9*cm, 9*cm])
            it.setStyle(TableStyle([
                ('FONTNAME', (0,0), (-1,-1), 'Helvetica-Bold'),
                ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
                ('PADDING', (0,0), (-1,-1), 6)
            ]))
            elements.append(it)
            elements.append(Spacer(1, 1 * cm))

            # --- جدول المنتجات ---
            table_headers = ["Désignation / Code", "Lot", "Exp.", "Qté", "Prix U.", "Total TTC"]
            headers_formatted = [Paragraph(f"<b>{h}</b>", cell_style) for h in table_headers]
            table_data = [headers_formatted]
            
            for b in batches:
                product_name = b.get('Product_Name', 'N/A')
                barcode = b.get('Internal_Barcode') or b.get('Barcode') or '---'
                prod_cell_text = f"<b>{product_name}</b><br/><font color='grey' size='7'>Code: {barcode}</font>"
                prod_paragraph = Paragraph(prod_cell_text, product_style)

                try:
                    q = int(float(b.get('Quantity_Initial') or 0))
                except:
                    q = float(b.get('Quantity_Initial') or 0)

                p = float(b.get('Unit_Price_Received') or 0)
                discount = float(b.get('Discount_Percent', 0))
                tax = float(b.get('Tax_Rate_Percent', 0))
                line_ttc = q * p * (1 - discount/100) * (1 + tax/100)
                
                table_data.append([
                    prod_paragraph,                               
                    Paragraph(str(b.get('Lot_Number')), cell_style),
                    str(b.get('Expiry_Date')),
                    f"{q}",
                    format_money(p),
                    format_money(line_ttc)
                ])

            col_widths = [7.5*cm, 2.5*cm, 2.5*cm, 1.5*cm, 2.5*cm, 3*cm]

            main_t = Table(table_data, colWidths=col_widths)
            main_t.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#2c3e50")), 
                ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
                ('ALIGN', (0,0), (-1,-1), 'CENTER'),       
                ('ALIGN', (0,1), (0,-1), 'LEFT'),          
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),      
                ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
                ('LEFTPADDING', (0,0), (-1,-1), 4),
                ('RIGHTPADDING', (0,0), (-1,-1), 4),
                ('TOPPADDING', (0,0), (-1,-1), 4),
                ('BOTTOMPADDING', (0,0), (-1,-1), 4),
            ]))
            elements.append(main_t)
            elements.append(Spacer(1, 1 * cm))

            # --- التذييل ---
            t_ttc = float(header.get('Invoice_Total_TTC') or 0)
            elements.append(Paragraph(f"<para align='right'><b>TOTAL TTC : {format_money(t_ttc, 'DA')}</b></para>", styles["Normal"]))
            elements.append(Spacer(1, 2 * cm))
            local_store = get_local_settings_store(self.manager)
            settings = local_store.load_merged_pdf_settings()
            stamp_provider = getattr(self.manager, "company_settings", None) or local_store
            active_stamp = get_active_stamp(stamp_provider)
            
            f_left = settings.get('footer_left_rt', 'Signature Magasin / Expéditeur')
            f_right = settings.get('footer_right_rt', 'Accusé de Réception (Fournisseur)')
            footer_height = float(settings.get('footer_height_cm', 2.5))
            left_x = float(settings.get('footer_left_x_cm', 1.0))
            right_x = float(settings.get('footer_right_x_cm', 12.0))
            stamp_gap = float(settings.get('footer_stamp_gap_cm', 0.3))
            stamp_area_w = float(settings.get('footer_stamp_area_w_cm', 6.0))
            stamp_area_h = float(settings.get('footer_stamp_area_h_cm', 3.5))

            footer = SignatureFooter(
                f_left, f_right,
                left_x, right_x,
                footer_height,
                active_stamp,
                stamp_gap, stamp_area_w, stamp_area_h
            )
            elements.append(footer)

            doc.build(elements)
            os.startfile(path)

        except Exception as e:
            logging.error(f"PDF Error: {e}")
            QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_pdf_failed", error=e))

    def show_history_for_po(self, po_id):
        """تصفية السجل لعرض استلامات طلب محدد فقط"""
        logging.info(f"Filtering history for PO #{po_id}")
        
        # 1. توسيع مجال البحث في التاريخ ليشمل كل الفترات
        # (نضع تاريخاً قديماً جداً وتاريخاً مستقبلياً لضمان عدم إخفاء أي سجل)
        self.date_from.setDate(QDate(2020, 1, 1))
        self.date_to.setDate(QDate.currentDate().addYears(1))
        
        # 2. تصفير فلاتر الحالة والموردين (لأننا نبحث عن طلب محدد بغض النظر عن حالته)
        self.status_filter.setCurrentIndex(0) # Tous
        if hasattr(self, 'supplier_filter'):
            self.supplier_filter.setCurrentIndex(0) # Tous
            
        # 3. وضع رقم الطلب في مربع البحث (هذا سيقوم بتفعيل الفلترة تلقائياً في load_data)
        self.search_input.setText(str(po_id))
        
        # 4. تنفيذ التحميل
        self.load_data()
