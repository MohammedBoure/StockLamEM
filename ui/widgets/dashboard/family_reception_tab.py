# ui/widgets/dashboard/family_reception_tab.py

import logging
import os
import pandas as pd
from datetime import datetime
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, 
                               QTableWidgetItem, QHeaderView, QComboBox, 
                               QLabel, QPushButton, QFrame, QDateEdit, 
                               QAbstractItemView, QFileDialog, QMessageBox)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor, QFont, QIcon
import qtawesome as qta

# مكتبات التصدير PDF
from reportlab.lib.pagesizes import landscape, A4
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.platypus import Table, TableStyle, SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_quantity
from ui.widgets.settings.pdf.pdf_document_service import (
    build_document_header,
    doc_tr,
    get_doc_metrics,
    make_doc_styles,
    make_modern_table_style,
    make_paragraph,
    make_stamp_header_drawer,
    resolve_pdf_preferences,
    rtl_row,
    rtl_widths,
    scale_widths,
)

class FamilyReceptionTab(QWidget):
    def __init__(self, data_manager):
        super().__init__()
        self.first_load_done = False
        self._has_loaded_summary = False
        self.grand_total_all = 0.0
        self.data_manager = data_manager
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        
        from ui.theme_tokens import (
            CARD_BG, BORDER_HAIRLINE, STATUS_SUCCESS,
            PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS, CLEAN_TABLE_QSS, scoped_card_qss,
        )
        # --- 1. شريط الفلاتر ---
        filter_frame = QFrame()
        filter_frame.setObjectName("FamilyReceptionFilterBar")
        filter_frame.setStyleSheet(scoped_card_qss("FamilyReceptionFilterBar", bg=CARD_BG, border=BORDER_HAIRLINE, radius=8))
        filter_layout = QHBoxLayout(filter_frame)
        
        self.combo_family = QComboBox()
        self.combo_family.addItem(tr("dashboard.family_reception.all_families"), None)
        self.populate_families()
        
        # التاريخ: السنة الحالية
        current_year = QDate.currentDate().year()
        self.date_from = QDateEdit(QDate(current_year, 1, 1))
        self.date_to = QDateEdit(QDate(current_year, 12, 31))
        
        for d in [self.date_from, self.date_to]:
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
            
        self.combo_unit = QComboBox()
        self.combo_unit.addItem(tr("dashboard.family_reception.unit_stock"), "stock")
        self.combo_unit.addItem(tr("dashboard.family_reception.unit_order"), "order")
        self.combo_unit.addItem(tr("dashboard.family_reception.unit_usage"), "usage")
        self.combo_unit.setFixedWidth(220)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setMinimumHeight(34)
        self.btn_refresh.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_refresh.clicked.connect(self.load_data)
        
        # أزرار التصدير
        self.btn_excel = QPushButton()
        self.btn_excel.setMinimumHeight(34)
        self.btn_excel.setIcon(qta.icon('fa5s.file-excel', color='#047857'))
        self.btn_excel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_excel.clicked.connect(self.export_to_excel)

        self.btn_pdf = QPushButton()
        self.btn_pdf.setMinimumHeight(34)
        self.btn_pdf.setIcon(qta.icon('fa5s.file-pdf', color='#DC2626'))
        self.btn_pdf.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_pdf.clicked.connect(self.export_to_pdf)

        self.lbl_family = QLabel()
        self.lbl_unit = QLabel()
        self.lbl_from = QLabel()
        self.lbl_to = QLabel()

        filter_layout.addWidget(self.lbl_family)
        filter_layout.addWidget(self.combo_family, 1)
        filter_layout.addWidget(self.lbl_unit)
        filter_layout.addWidget(self.combo_unit)
        filter_layout.addWidget(self.lbl_from)
        filter_layout.addWidget(self.date_from)
        filter_layout.addWidget(self.lbl_to)
        filter_layout.addWidget(self.date_to)
        filter_layout.addWidget(self.btn_refresh)
        filter_layout.addSpacing(10)
        filter_layout.addWidget(self.btn_excel)
        filter_layout.addWidget(self.btn_pdf)
        
        layout.addWidget(filter_frame)
        
        # --- 2. ملخص إجمالي ---
        self.lbl_summary = QLabel()
        self.lbl_summary.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {STATUS_SUCCESS}; margin: 8px 0;")
        self.lbl_summary.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_summary)

        # --- 3. الجدول الديناميكي ---
        self.table = QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        layout.addWidget(self.table)

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)

        self.lbl_family.setText(tr("dashboard.family_reception.family_label"))
        self.lbl_unit.setText(tr("dashboard.family_reception.unit_label"))
        self.lbl_from.setText(tr("dashboard.family_reception.from_label"))
        self.lbl_to.setText(tr("dashboard.family_reception.to_label"))
        self.btn_refresh.setText(tr("dashboard.family_reception.btn_show"))
        self.btn_excel.setText(tr("dashboard.family_reception.btn_excel"))
        self.btn_pdf.setText(tr("dashboard.family_reception.btn_pdf"))

        if self.combo_family.count() > 0:
            self.combo_family.setItemText(0, tr("dashboard.family_reception.all_families"))

        self.combo_unit.blockSignals(True)
        for idx, key in enumerate((
            "dashboard.family_reception.unit_stock",
            "dashboard.family_reception.unit_order",
            "dashboard.family_reception.unit_usage",
        )):
            if idx < self.combo_unit.count():
                self.combo_unit.setItemText(idx, tr(key))
        self.combo_unit.blockSignals(False)

        if self._has_loaded_summary:
            self.lbl_summary.setText(tr(
                "dashboard.family_reception.summary_loaded",
                unit=self.combo_unit.currentText(),
                qty=format_quantity(self.grand_total_all),
            ))
        else:
            self.lbl_summary.setText(tr("dashboard.family_reception.summary_initial"))

        col_count = self.table.columnCount()
        if col_count >= 3:
            if self.table.horizontalHeaderItem(0):
                self.table.horizontalHeaderItem(0).setText(tr("dashboard.family_reception.col_product"))
            if self.table.horizontalHeaderItem(1):
                self.table.horizontalHeaderItem(1).setText(tr("dashboard.family_reception.col_unit"))
            if self.table.horizontalHeaderItem(col_count - 1):
                self.table.horizontalHeaderItem(col_count - 1).setText(tr("dashboard.family_reception.col_total"))

        if self.table.rowCount() > 0:
            last_row = self.table.rowCount() - 1
            tot_item = self.table.item(last_row, 0)
            if tot_item is not None:
                tot_item.setText(tr("dashboard.family_reception.total_period"))

    def showEvent(self, event):
        super().showEvent(event)
        if not self.first_load_done:
            self.load_data()
            self.first_load_done = True

    def populate_families(self):
        try:
            if hasattr(self.data_manager, 'families'):
                families = self.data_manager.families.get_all_families()
                for f in families:
                    self.combo_family.addItem(f['Family_Name'], f['Family_ID'])
        except: pass

    def get_month_list(self, start_date, end_date):
        months = []
        current = datetime(start_date.year, start_date.month, 1)
        end = datetime(end_date.year, end_date.month, 1)
        while current <= end:
            months.append(current.strftime("%Y-%m"))
            if current.month == 12:
                current = current.replace(year=current.year + 1, month=1)
            else:
                current = current.replace(month=current.month + 1)
        return months

    def load_data(self):
        try:
            # 1. إعداد الفلاتر
            fam_id = self.combo_family.currentData()
            unit_mode = self.combo_unit.currentData()
            d_start_py, d_end_py = self.date_from.date().toPython(), self.date_to.date().toPython()
            
            # 2. جلب البيانات
            raw_data = self.data_manager.stats.get_reception_matrix_data(fam_id, d_start_py, d_end_py)
            
            matrix, products_info, products_set, products_display = {}, {}, set(), {}
            self.grand_total_all = 0.0 

            for row in raw_data:
                p_id = row.get('Product_ID')
                original_name = row.get('Product_Name', tr("dashboard.common.unknown"))
                # مفتاح فريد خفي للفصل بين المنتجات المكررة في قاعدة البيانات
                p_unique_key = f"{p_id}_{original_name}" 
                products_display[p_unique_key] = original_name
                
                month = str(row['Month_Year'])
                qty_stock = float(row.get('Total_Stock_Qty') or 0)
                
                # تحديد الوحدة المناسبة بناءً على الاختيار
                if unit_mode == 'order':
                    final_qty = qty_stock / float(row.get('Stock_Qty_Per_Order_Unit') or 1)
                    u_val = row.get('Ordering_Unit')
                elif unit_mode == 'usage':
                    final_qty = qty_stock * float(row.get('Usage_Qty_Per_Stock_Unit') or 1)
                    u_val = row.get('Usage_Unit')
                else:
                    final_qty = qty_stock
                    u_val = row.get('Stock_Unit')

                # معالجة الوحدة: إذا كانت فارغة تظهر N/A
                clean_unit = "N/A"
                if u_val and str(u_val).strip() not in ['', 'None', 'NULL']:
                    clean_unit = str(u_val).strip()

                if p_unique_key not in matrix: matrix[p_unique_key] = {}
                matrix[p_unique_key][month] = matrix[p_unique_key].get(month, 0.0) + final_qty
                products_set.add(p_unique_key)
                products_info[p_unique_key] = clean_unit
                self.grand_total_all += final_qty

            # 3. إعداد أعمدة الشهور
            dt_start = datetime(d_start_py.year, d_start_py.month, 1)
            dt_end = datetime(d_end_py.year, d_end_py.month, 1)
            months_list = self.get_month_list(dt_start, dt_end)
            
            # 4. رسم الجدول
            self._has_loaded_summary = True
            self.lbl_summary.setText(tr(
                "dashboard.family_reception.summary_loaded",
                unit=self.combo_unit.currentText(),
                qty=format_quantity(self.grand_total_all),
            ))
            self.table.setColumnCount(len(months_list) + 3)
            self.table.setHorizontalHeaderLabels(
                [tr("dashboard.family_reception.col_product"), tr("dashboard.family_reception.col_unit")]
                + months_list
                + [tr("dashboard.family_reception.col_total")]
            )
            
            # عدد الصفوف = المنتجات + سطر المجموع
            self.table.setRowCount(len(products_set) + 1)
            
            sorted_keys = sorted(list(products_set), key=lambda k: products_display[k])
            column_totals = {m: 0.0 for m in months_list}

            for r, p_key in enumerate(sorted_keys):
                self.table.setRowHeight(r, 35)
                # اسم المنتج
                item_name = QTableWidgetItem(products_display[p_key])
                item_name.setFont(QFont("Arial", 9, QFont.Bold))
                self.table.setItem(r, 0, item_name)
                
                # الوحدة
                unit_item = QTableWidgetItem(products_info[p_key])
                unit_item.setTextAlignment(Qt.AlignCenter)
                unit_item.setForeground(QColor("#7f8c8d"))
                self.table.setItem(r, 1, unit_item)
                
                row_total = 0.0
                for c, month in enumerate(months_list):
                    qty = matrix[p_key].get(month, 0.0)
                    row_total += qty
                    column_totals[month] += qty
                    
                    item = QTableWidgetItem(self._format_qty(qty))
                    item.setTextAlignment(Qt.AlignCenter)
                    if qty > 0:
                        item.setBackground(QColor("#e8f8f5"))
                        item.setForeground(QColor("#27ae60"))
                    self.table.setItem(r, c + 2, item)
                
                # إجمالي السطر (أقصى اليمين)
                tot_item = QTableWidgetItem(self._format_qty(row_total))
                tot_item.setTextAlignment(Qt.AlignCenter)
                tot_item.setFont(QFont("Arial", 9, QFont.Bold))
                tot_item.setBackground(QColor("#f4f6f7"))
                self.table.setItem(r, len(months_list) + 2, tot_item)

            # ============================================================
            # 5. إضافة سطر المجموع الكلي (TOTAL PÉRIODE) في الأسفل
            # ============================================================
            last_row = len(products_set)
            self.table.setRowHeight(last_row, 40)
            
            # تسمية السطر ودمج أول خليتين
            item_tot_label = QTableWidgetItem(tr("dashboard.family_reception.total_period"))
            item_tot_label.setFont(QFont("Arial", 10, QFont.Bold))
            item_tot_label.setBackground(QColor("#2c3e50"))
            item_tot_label.setForeground(QColor("white"))
            self.table.setItem(last_row, 0, item_tot_label)
            self.table.setSpan(last_row, 0, 1, 2) 

            grand_sum = 0.0
            for c, month in enumerate(months_list):
                val = column_totals[month]
                grand_sum += val
                item_v = QTableWidgetItem(self._format_qty(val))
                item_v.setTextAlignment(Qt.AlignCenter)
                item_v.setFont(QFont("Arial", 9, QFont.Bold))
                item_v.setBackground(QColor("#2c3e50"))
                item_v.setForeground(QColor("white"))
                self.table.setItem(last_row, c + 2, item_v)
            
            # الخلية النهائية (أسفل اليمين)
            item_final = QTableWidgetItem(self._format_qty(grand_sum))
            item_final.setTextAlignment(Qt.AlignCenter)
            item_final.setFont(QFont("Arial", 10, QFont.Bold))
            item_final.setBackground(QColor("#27ae60"))
            item_final.setForeground(QColor("white"))
            self.table.setItem(last_row, len(months_list) + 2, item_final)

            self.table.resizeColumnsToContents()
            
        except Exception as e:
            logging.error(f"Error in load_data: {e}", exc_info=True)
            QMessageBox.critical(self, tr("common.error"), tr("dashboard.family_reception.load_error", error=str(e)))

    def _format_qty(self, qty):
        return format_quantity(qty, dash_zero=True)

    def export_to_excel(self):
        if self.table.rowCount() == 0:
            QMessageBox.warning(self, tr("common.warning"), tr("dashboard.family_reception.no_data_export"))
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dashboard.family_reception.excel_dialog_title"),
            "Rapport_Reception.xlsx",
            tr("dashboard.family_reception.excel_filter"),
        )
        if not path: return

        try:
            columns = [self.table.horizontalHeaderItem(i).text() for i in range(self.table.columnCount())]
            data = []
            
            for r in range(self.table.rowCount()):
                row_data = []
                for c in range(self.table.columnCount()):
                    # معالجة الخلايا المدمجة
                    if self.table.columnSpan(r, c) > 1:
                        item = self.table.item(r, c)
                        row_data.append(item.text() if item else "")
                        row_data.append("")
                        continue
                    
                    if r == self.table.rowCount() - 1 and c == 1: continue

                    item = self.table.item(r, c)
                    val = item.text() if item else ""
                    
                    if val and val != "-" and val.replace('.', '', 1).isdigit():
                        try: row_data.append(float(val))
                        except: row_data.append(val)
                    else:
                        row_data.append(val)
                data.append(row_data)

            df = pd.DataFrame(data, columns=columns)
            
            sheet_name = tr("dashboard.family_reception.excel_sheet")
            with pd.ExcelWriter(path, engine='openpyxl') as writer:
                df.to_excel(writer, index=False, sheet_name=sheet_name)
                workbook = writer.book
                worksheet = writer.sheets[sheet_name]
                
                last_row = len(data) + 1 
                worksheet.merge_cells(start_row=last_row, start_column=1, end_row=last_row, end_column=2)
                worksheet.column_dimensions['A'].width = 30

            QMessageBox.information(self, tr("common.success"), tr("dashboard.family_reception.excel_success"))
            
        except Exception as e:
            logging.error(f"Excel Export Error: {e}", exc_info=True)
            QMessageBox.critical(self, tr("common.error"), tr("dashboard.family_reception.excel_error", error=e))

    def export_to_pdf(self):
        if self.table.rowCount() == 0:
            QMessageBox.warning(self, tr("common.warning"), tr("dashboard.family_reception.no_data_export"))
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dashboard.family_reception.pdf_dialog_title"),
            "Rapport_Reception.pdf",
            tr("dashboard.family_reception.pdf_filter"),
        )
        if not path: return

        try:
            prefs = resolve_pdf_preferences(self.data_manager)
            doc_lang = prefs["doc_lang"]
            metrics = get_doc_metrics(prefs["paper_size"], landscape_mode=True)
            styles = make_doc_styles(doc_lang, metrics, accent_hex=prefs["theme_color"])
            pad = max(2.0, metrics["cell_pad"] * 0.65)
            m_pt = max(14.0, metrics["margin_pt"] * 0.65)
            avail_w = metrics["page_w"] - 2 * m_pt

            doc = SimpleDocTemplate(
                path,
                pagesize=metrics["pagesize"],
                rightMargin=m_pt,
                leftMargin=m_pt,
                topMargin=m_pt,
                bottomMargin=m_pt,
            )
            elements = []

            d_from = self.date_from.text()
            d_to = self.date_to.text()
            rep_code = f"REC-{datetime.now().strftime('%Y%m%d')}"
            elements.append(
                build_document_header(
                    doc_title=doc_tr("pdf_docs.family_rec_title", doc_lang, unit=self.combo_unit.currentText()),
                    subtitle=doc_tr("pdf_docs.family_rec_info", doc_lang, start=d_from, end=d_to, family=self.combo_family.currentText()),
                    doc_ref=rep_code,
                    doc_date="",
                    barcode_value=rep_code,
                    prefs=prefs,
                    metrics=metrics,
                    styles=styles,
                    accent_hex=prefs["theme_color"],
                    data_manager=self.data_manager,
                    avail_w_override=avail_w,
                )
            )
            elements.append(Spacer(1, metrics["spacer_sm"]))

            headers = [self.table.horizontalHeaderItem(i).text() for i in range(self.table.columnCount())]
            num_dynamic_cols = max(0, len(headers) - 2)
            raw_widths = scale_widths([140.0, 60.0] + [45.0] * num_dynamic_cols, avail_w)
            col_widths = rtl_widths(raw_widths, doc_lang)

            data = [
                rtl_row(
                    [
                        make_paragraph(h, styles["tbl_header_center"], max_width_pt=max(20.0, raw_widths[i] - 2 * pad), bold=True)
                        for i, h in enumerate(headers)
                    ],
                    doc_lang,
                )
            ]

            for r in range(self.table.rowCount()):
                row_data = []
                is_tot = (r == self.table.rowCount() - 1)
                for c in range(self.table.columnCount()):
                    if is_tot and c == 1:
                        row_data.append("")
                        continue
                    item = self.table.item(r, c)
                    text = item.text() if item else ""
                    st_cell = styles["tbl_cell"] if c == 0 else styles["tbl_cell_center"]
                    row_data.append(make_paragraph(text, st_cell, max_width_pt=max(20.0, raw_widths[c] - 2 * pad), bold=is_tot))
                data.append(rtl_row(row_data, doc_lang))

            pdf_table = Table(data, colWidths=col_widths, repeatRows=1)
            span_tot = ('SPAN', (len(headers) - 2, -1), (len(headers) - 1, -1)) if doc_lang == "ar" else ('SPAN', (0, -1), (1, -1))
            style_cmds = make_modern_table_style(
                prefs["theme_color"],
                metrics,
                has_total_row=True,
                compact_pad=True,
            )
            style_cmds.append(span_tot)
            pdf_table.setStyle(TableStyle(style_cmds))
            elements.append(pdf_table)

            banner_drawer = make_stamp_header_drawer(prefs, metrics)
            doc.build(elements, onFirstPage=banner_drawer, onLaterPages=banner_drawer)
            QMessageBox.information(self, tr("common.success"), tr("dashboard.family_reception.pdf_success"))

        except Exception as e:
            logging.error(f"PDF Export Error: {e}", exc_info=True)
            QMessageBox.critical(self, tr("common.error"), tr("dashboard.family_reception.pdf_error", error=str(e)))
