import logging
import os
import sys
import json
from datetime import datetime, date

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QTabWidget, QPushButton, 
                               QHBoxLayout, QMessageBox, QLabel, QFileDialog, 
                               QFrame, QDateEdit) 
from PySide6.QtCore import Qt, Signal, QDate
from PySide6.QtGui import QColor
from ui.widgets.flow_layout import FlowLayout

# --- ReportLab Imports for PDF ---
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.lib.units import cm

from .dialogs import PurchaseOrderDialog
from .reception_tab import ReceptionTab
from .reception_history_tab import ReceptionHistoryTab
from .avoir import CreditNoteTab
from ui.widgets.reclamation import ReclamationTab
from ui.widgets.procurement.po_list_view import PurchaseOrderListView
from ui.formatting import format_quantity
from ui.widgets.settings.pdf.pdf_stamp import fit_stamp_size_cm, get_active_stamp, SignatureFooter
from ui.widgets.settings.local_settings import get_local_settings_store
from i18n import get_translator, is_rtl, tr


def get_resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

class ProcurementTab(QWidget):
    def __init__(self, data_manager):
        super().__init__()
        self.data_manager = data_manager
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setStyleSheet("""
            QTabWidget::pane { border: none; border-top: 1px solid #E2E8F0; background: #FFFFFF; }
            QTabBar::tab { padding: 9px 18px; font-weight: 600; color: #64748B; border: none; border-bottom: 2px solid transparent; }
            QTabBar::tab:selected { color: #007572; border-bottom: 2px solid #007572; font-weight: 700; background: transparent; }
            QTabBar::tab:hover:!selected { background: #F8FAFC; color: #1E293B; }
        """)
        
        # تهيئة الواجهات فقط دون إضافتها
        self.po_tab = PurchaseOrdersTab(self.data_manager)
        self.rec_tab = ReceptionTab(self.data_manager) 
        self.history_tab = ReceptionHistoryTab(self.data_manager)
        self.credit_tab = CreditNoteTab(self.data_manager)
        self.reclamation_tab = ReclamationTab(self.data_manager)
        
        # ❌ تم حذف أسطر self.tabs.addTab من هنا
        
        self.po_tab.data_changed.connect(self.rec_tab.load_pending_pos)
        self.tabs.currentChanged.connect(self.on_tab_change)
        
        self.history_tab.request_create_avoir.connect(self.open_credit_note_tab)
        self.po_tab.po_view.view_receptions_requested.connect(self.on_view_receptions_requested)
        
        layout.addWidget(self.tabs)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        for tab_widget, key in (
            (self.po_tab, "procurement.tabs.po"),
            (self.history_tab, "procurement.tabs.reception_history"),
            (self.credit_tab, "procurement.tabs.credit_notes"),
            (self.reclamation_tab, "procurement.tabs.reclamations"),
        ):
            idx = self.tabs.indexOf(tab_widget)
            if idx != -1:
                self.tabs.setTabText(idx, tr(key))

    def showEvent(self, event):
        super().showEvent(event)
        self.on_tab_change(self.tabs.currentIndex())

    def on_tab_change(self, index):
        # البحث عن الواجهة النشطة حالياً بدلاً من الاعتماد على الرقم الثابت
        current_widget = self.tabs.currentWidget()
        
        if current_widget == self.po_tab:
            self.po_tab.refresh_orders()
        elif current_widget == self.history_tab:
            self.history_tab.load_data()
        elif current_widget == self.credit_tab:
            if hasattr(self.credit_tab, 'refresh_history'):
                self.credit_tab.refresh_history()
        elif current_widget == self.reclamation_tab:
            if hasattr(self.reclamation_tab, 'load_data'):
                self.reclamation_tab.load_data()
        # ملاحظة: إذا تم تفعيل rec_tab يوماً ما، يمكنك إضافة تحديثه هنا

    def open_credit_note_tab(self, reception_data):
        # ✅ تعديل: التحقق من وجود التبويب قبل الانتقال إليه
        idx = self.tabs.indexOf(self.credit_tab)
        if idx != -1:
            self.tabs.setCurrentIndex(idx)
            if hasattr(self.credit_tab, 'populate_from_reception'):
                self.credit_tab.populate_from_reception(reception_data)

    def on_view_receptions_requested(self, po_id):
        # ✅ تعديل: التحقق من وجود التبويب قبل الانتقال إليه
        idx = self.tabs.indexOf(self.history_tab)
        if idx != -1:
            self.tabs.setCurrentIndex(idx)
            self.history_tab.show_history_for_po(po_id)


# --- الكلاس PurchaseOrdersTab يبقى كما هو (لا يحتاج تعديل) ---
class PurchaseOrdersTab(QWidget):
    data_changed = Signal() 
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        from ui.theme_tokens import (
            PRIMARY_CTA_QSS, AMBER_OUTLINE_QSS, SLATE_OUTLINE_QSS, TEXT_BODY,
        )
        self.btn_style = SLATE_OUTLINE_QSS
        self.primary_btn_style = PRIMARY_CTA_QSS
        self.sent_btn_style = AMBER_OUTLINE_QSS
        self._label_color = TEXT_BODY
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(10, 10, 10, 10)
        
        toolbar_frame = QFrame()
        toolbar_frame.setObjectName("ProcurementToolbar")
        toolbar_frame.setStyleSheet(
            "QFrame#ProcurementToolbar { background-color: #FFFFFF; border: none; border-bottom: 1px solid #E2E8F0; }"
            "QFrame#ProcurementToolbar QLabel { border: none; background: transparent; }"
        )
        controls = FlowLayout(toolbar_frame, margin=8, h_spacing=8, v_spacing=6)
        
        today = QDate.currentDate()
        start_of_year = QDate(today.year(), 1, 1)
        end_of_year = QDate(today.year(), 12, 31)

        self.lbl_du = QLabel()
        self.lbl_du.setStyleSheet(f"font-weight: 600; color: {self._label_color};")
        
        self.date_from = QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setDate(start_of_year)
        self.date_from.setFixedWidth(124)
        self.date_from.dateChanged.connect(self.refresh_orders)

        self.lbl_au = QLabel()
        self.lbl_au.setStyleSheet(f"font-weight: 600; color: {self._label_color};")

        self.date_to = QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setDate(end_of_year)
        self.date_to.setFixedWidth(124)
        self.date_to.dateChanged.connect(self.refresh_orders)

        self.btn_add = QPushButton()
        self.btn_add.setMinimumHeight(34)
        self.btn_add.clicked.connect(self.open_add_dialog)
        self.btn_add.setStyleSheet(self.primary_btn_style)

        self.btn_mark_sent = QPushButton()
        self.btn_mark_sent.setMinimumHeight(34)
        self.btn_mark_sent.setStyleSheet(self.sent_btn_style)
        self.btn_mark_sent.clicked.connect(self.confirm_order_sent)

        self.btn_pdf = QPushButton()
        self.btn_pdf.setMinimumHeight(34)
        self.btn_pdf.clicked.connect(self.export_po_pdf)
        self.btn_pdf.setStyleSheet(self.btn_style)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setMinimumHeight(34)
        self.btn_refresh.clicked.connect(self.refresh_orders)
        self.btn_refresh.setStyleSheet(self.btn_style)
        
        dates_wrap = QWidget()
        dates_wrap.setStyleSheet("background: transparent;")
        dw_lay = QHBoxLayout(dates_wrap)
        dw_lay.setContentsMargins(0, 0, 0, 0)
        dw_lay.setSpacing(6)
        dw_lay.addWidget(self.lbl_du)
        dw_lay.addWidget(self.date_from)
        dw_lay.addWidget(self.lbl_au)
        dw_lay.addWidget(self.date_to)
        controls.addWidget(dates_wrap)
        
        controls.addWidget(self.btn_add)
        controls.addWidget(self.btn_mark_sent)
        controls.addWidget(self.btn_pdf)
        controls.addWidget(self.btn_refresh)
        
        layout.addWidget(toolbar_frame)
        
        # هنا يتم إنشاء po_view الذي يحتوي على الإشارة الجديدة
        self.po_view = PurchaseOrderListView(self.manager)
        layout.addWidget(self.po_view)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_du.setText(tr("procurement.po.lbl_from"))
        self.lbl_au.setText(tr("procurement.po.lbl_to"))
        self.btn_add.setText(tr("procurement.po.btn_create"))
        self.btn_mark_sent.setText(tr("procurement.po.btn_submit"))
        self.btn_pdf.setText(tr("procurement.po.btn_pdf"))
        self.btn_refresh.setText(tr("procurement.po.btn_refresh"))

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_orders()

    def refresh_orders(self):
        start_date = self.date_from.date().toString("yyyy-MM-dd")
        end_date = self.date_to.date().toString("yyyy-MM-dd")
        self.po_view.refresh_data(start_date=start_date, end_date=end_date)

    def confirm_order_sent(self):
        order = self.po_view.get_selected_order()
        if not order:
            QMessageBox.warning(self, tr("procurement.po.msg_select_title"), tr("procurement.po.msg_select_order"))
            return

        if order['Status'] != 'Draft':
            QMessageBox.warning(self, tr("procurement.po.msg_state_title"), tr("procurement.po.msg_only_draft"))
            return

        confirm = QMessageBox.question(self, tr("procurement.po.msg_confirm_title"), 
                                     tr("procurement.po.msg_confirm_sent", po_id=order['PO_ID']),
                                     QMessageBox.Yes | QMessageBox.No)
        
        if confirm == QMessageBox.Yes:
            try:
                if self.manager.po.update_status(order['PO_ID'], 'Sent'):
                    self.refresh_orders()
                    self.data_changed.emit()
            except Exception as e:
                QMessageBox.critical(self, tr("procurement.po.msg_error_title"), tr("procurement.po.msg_fail", error=e))

    def open_add_dialog(self):
        try:
            suppliers = self.manager.suppliers.get_all_suppliers() 
            products = self.manager.products.get_all_products()
            dialog = PurchaseOrderDialog(suppliers, products, self)
            dialog.exec()
            self.refresh_orders()
            self.data_changed.emit()
        except Exception as e:
            logging.error(f"Error: {e}")

    def export_po_pdf(self):
        order_summary = self.po_view.get_selected_order()
        if not order_summary:
            QMessageBox.warning(self, tr("procurement.po.msg_warn_title"), tr("procurement.po.msg_select_order"))
            return

        po_id = order_summary['PO_ID']
        full_data = self.manager.po.get_full_order_details(po_id)

        if not full_data or not full_data.get('Details'):
            QMessageBox.warning(self, tr("procurement.po.msg_warn_title"), tr("procurement.po.msg_no_details"))
            return

        raw_po_id = str(po_id).strip()
        if raw_po_id.isdigit() and len(raw_po_id) >= 3:
            year_short = raw_po_id[:2]
            bon_number = raw_po_id[2:]
            full_year = f"20{year_short}"
            formatted_po_id = f"{bon_number}/{full_year}"
        else:
            formatted_po_id = raw_po_id

        try:
            local_store = get_local_settings_store(self.manager)
            settings = local_store.load_merged_pdf_settings()
        except Exception as e:
            QMessageBox.critical(self, tr("procurement.po.msg_settings_error_title"), tr("procurement.po.msg_settings_error", error=e))
            return

        safe_po_id = formatted_po_id.replace(" | ", "_")
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("procurement.po.save_pdf_title"),
            f"BC_MODERNLAM_{safe_po_id}.pdf",
            tr("procurement.po.pdf_filter")
        )
        if not path:
            return

        try:
            PAGE_WIDTH, PAGE_HEIGHT = A4
            primary_color = colors.HexColor(settings.get('theme_color', '#0b666a'))
            banner_h_cm = settings.get('banner_height_cm', 4.8)

            doc = SimpleDocTemplate(
                path,
                pagesize=A4,
                rightMargin=30,
                leftMargin=30,
                topMargin=(banner_h_cm + 0.5) * cm,
                bottomMargin=40
            )

            elements = []
            styles = getSampleStyleSheet()

            def draw_header_compact(canvas, doc):
                canvas.saveState()
                img_x = settings.get('banner_img_x_cm', 0.0) * cm
                img_w = settings.get('banner_img_w_cm', 21.0) * cm
                img_h = settings.get('banner_img_h_cm', 4.8) * cm
                img_y = PAGE_HEIGHT - img_h - (settings.get('banner_img_y_cm', 0.0) * cm)

                img_bytes = local_store.load_banner_bytes(settings)
                if img_bytes:
                    from reportlab.lib.utils import ImageReader
                    import io
                    img = ImageReader(io.BytesIO(img_bytes))
                    canvas.drawImage(
                        img, img_x, img_y,
                        width=img_w, height=img_h, mask='auto'
                    )
                else:
                    canvas.setFont("Helvetica-Bold", 10)
                    canvas.drawCentredString(
                        PAGE_WIDTH / 2,
                        PAGE_HEIGHT - 1 * cm,
                        "LOGO NOT FOUND"
                    )
                canvas.restoreState()

            title_style = ParagraphStyle(
                'Title',
                parent=styles['Heading1'],
                alignment=1,
                fontSize=18,
                textColor=primary_color
            )

            elements.append(Paragraph("BON DE COMMANDE", title_style))
            elements.append(Spacer(1, 0.3 * cm))

            summary_data = [[
                Paragraph(
                    f"<b>FOURNISSEUR :</b><br/>{full_data.get('Supplier_Name')}",
                    styles["Normal"]
                ),
                Paragraph(
                    f"<b>BC N° :</b> {formatted_po_id}<br/>"
                    f"<b>Date :</b> {full_data.get('Order_Date')}<br/>"
                    f"<b>Livraison :</b> {full_data.get('Expected_Delivery_Date') or '---'}",
                    styles["Normal"]
                )
            ]]

            summary_table = Table(summary_data, colWidths=[9.2 * cm, 9.2 * cm])
            summary_table.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('PADDING', (0, 0), (-1, -1), 6),
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#fafafa"))
            ]))

            elements.append(summary_table)
            elements.append(Spacer(1, 0.6 * cm))

            table_headers = ["Désignation", "Marque", "Qté", "Pack", "Note"]
            table_data = [table_headers]

            for item in full_data['Details']:
                table_data.append([
                    Paragraph(f"<b>{item.get('Product_Name')}</b>", styles["Normal"]),
                    item.get('Manuf_Name') or "---",
                    format_quantity(item.get('Qty_Ordered')),
                    item.get('Ordering_Unit') or "U",
                    Paragraph(item.get('Item_Note') or "", styles["Normal"])
                ])

            items_table = Table(
                table_data,
                colWidths=[7.5 * cm, 3.5 * cm, 1.5 * cm, 2 * cm, 4 * cm]
            )

            items_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), primary_color),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('ALIGN', (1, 0), (1, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 0.1, colors.grey),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1),
                [colors.white, colors.HexColor("#f8f8f8")]),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
                ('TOPPADDING', (0, 0), (-1, -1), 8),
            ]))

            elements.append(items_table)

            elements.append(Spacer(1, 2 * cm))
            f_left = ""
            f_right = settings.get(
                'footer_left_bl',
                settings.get('footer_left_label', 'Responsable Stock'),
            )
            footer_height = float(settings.get('footer_height_cm', 2.5))
            left_x = float(settings.get('footer_left_x_cm', 1.0))
            right_x = float(settings.get('footer_right_x_cm', 12.0))
            
            stamp_provider = getattr(self.manager, "company_settings", None) or local_store
            active_stamp = get_active_stamp(stamp_provider)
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

            doc.build(
                elements,
                onFirstPage=draw_header_compact,
                onLaterPages=draw_header_compact
            )

            if os.name == 'nt':
                os.startfile(path)
            else:
                os.system(f'xdg-open "{path}"')

        except Exception as e:
            logging.error(f"Erreur PDF: {e}")
            QMessageBox.critical(self, tr("procurement.po.msg_error_title"), tr("procurement.po.msg_pdf_error", error=str(e)))
