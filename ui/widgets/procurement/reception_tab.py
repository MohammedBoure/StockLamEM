from PySide6.QtWidgets import (QWidget, QVBoxLayout, QTableWidget, QDateEdit,
                               QHeaderView, QPushButton, QHBoxLayout, QMessageBox, 
                               QTableWidgetItem, QLabel, QFrame, QLineEdit, QComboBox, QSizePolicy)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor, QFont
from ui.widgets.flow_layout import FlowLayout
import logging
from .reception_dialog import ReceptionDialog
from ui.theme_tokens import (
    CLEAN_TABLE_QSS, INPUT_QSS, COMBO_QSS,
    PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, TEXT_PRIMARY, CARD_BG, BORDER_HAIRLINE,
)
from i18n import get_translator, is_rtl, tr

class ReceptionTab(QWidget):
    """
    Onglet 'Réception' dans la section Achats.
    """
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_pending_pos()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        
        # --- Barre d'outils ---
        top_frame = QFrame()
        top_frame.setObjectName("ReceptionTopToolbar")
        top_frame.setStyleSheet(
            f"QFrame#ReceptionTopToolbar {{ background-color: {CARD_BG}; border: none; border-bottom: 1px solid {BORDER_HAIRLINE}; }}"
            "QFrame#ReceptionTopToolbar QLabel { border: none; background: transparent; }"
        )
        top_layout = FlowLayout(top_frame, margin=10, h_spacing=8, v_spacing=8)
        
        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet(f"border: none; font-size: 14px; font-weight: 700; color: {TEXT_PRIMARY};")
        
        # مربع البحث
        self.search_input = QLineEdit()
        self.search_input.setStyleSheet(INPUT_QSS)
        self.search_input.setMinimumWidth(160)
        self.search_input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search_input.setMinimumHeight(34)
        self.search_input.textChanged.connect(self.load_pending_pos)

        # فلتر الموردين (موجود ومفعل)
        self.supplier_filter = QComboBox()
        self.supplier_filter.setStyleSheet(COMBO_QSS)
        self.supplier_filter.setMinimumWidth(180)
        self.supplier_filter.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.supplier_filter.setMinimumHeight(34)
        self.supplier_filter.addItem("", None)
        self.load_suppliers() # تعبئة القائمة
        self.supplier_filter.currentTextChanged.connect(self.load_pending_pos)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setMinimumHeight(34)
        self.btn_refresh.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_refresh.clicked.connect(self.load_pending_pos)
        
        self.btn_receive = QPushButton()
        self.btn_receive.setMinimumHeight(34)
        self.btn_receive.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_receive.clicked.connect(self.open_receive_dialog)

        top_layout.addWidget(self.lbl_title)
        top_layout.addWidget(self.search_input)
        top_layout.addWidget(self.supplier_filter) # الفلتر مضاف هنا
        top_layout.addWidget(self.btn_refresh)
        top_layout.addWidget(self.btn_receive)
        
        layout.addWidget(top_frame)

        # --- Tableau ---
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultAlignment(Qt.AlignCenter)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.doubleClicked.connect(self.open_receive_dialog)
        
        layout.addWidget(self.table)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_title.setText(tr("procurement.reception_tab.title"))
        self.search_input.setPlaceholderText(tr("procurement.reception_tab.search_placeholder"))
        self.supplier_filter.blockSignals(True)
        if self.supplier_filter.count() > 0:
            self.supplier_filter.setItemText(0, tr("procurement.reception_tab.all_suppliers"))
        self.supplier_filter.blockSignals(False)
        self.btn_refresh.setText(tr("procurement.reception_tab.btn_refresh"))
        self.btn_receive.setText(tr("procurement.reception_tab.btn_receive"))

        headers = get_translator().t("procurement.reception_tab.headers")
        if isinstance(headers, list) and len(headers) == 4:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels(["ID BC", "Fournisseur", "Date Commande", "Date Prévue"])

    def load_suppliers(self):
        """تحميل الموردين من المدير وتعبئة القائمة المنسدلة."""
        try:
            if hasattr(self.manager, 'suppliers'):
                suppliers = self.manager.suppliers.get_all_suppliers()
                for s in suppliers:
                    self.supplier_filter.addItem(s['Supplier_Name'], s['Supplier_ID'])
        except Exception as e:
            logging.error(f"Erreur chargement fournisseurs: {e}")

    def force_close_po(self):
        """إغلاق الطلب يدوياً"""
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.reception_tab.msg_select_close"))
            return

        po_header = self.table.item(row, 0).data(Qt.UserRole)
        po_id = po_header['PO_ID']
        supplier = po_header.get('Supplier_Name', tr("procurement.reception_tab.unknown_supplier"))

        reply = QMessageBox.question(
            self, 
            tr("procurement.reception_tab.msg_confirm_close_title"),
            tr("procurement.reception_tab.msg_confirm_close", po_id=po_id, supplier=supplier),
            QMessageBox.Yes | QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                success = self.manager.po.update_status(po_id, 'Completed')
                if success:
                    self.load_pending_pos() 
                    if hasattr(self.parent(), 'on_tab_change'):
                        self.parent().on_tab_change(2)
                else:
                    QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_tab.msg_status_update_failed"))
            except Exception as e:
                logging.error(f"Erreur lors de la clôture manuelle du BC {po_id}: {e}")
                QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_tab.msg_error_occurred", error=e))

    def showEvent(self, event):
        super().showEvent(event)
        self.load_pending_pos()

    def _has_variance_notes(self, po_id: int) -> bool:
        try:
            with self.manager.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT COUNT(*) 
                    FROM Inventory_Batches b
                    JOIN Reception_Log rl ON b.BR_ID = rl.BR_ID
                    WHERE rl.PO_ID = %s 
                    AND b.Reception_Note IS NOT NULL 
                    AND b.Reception_Note != ''
                """
                cursor.execute(query, (po_id,))
                count = cursor.fetchone()[0]
                return count > 0
        except Exception as e:
            logging.error(f"Erreur lors de la vérification des notes de variance pour le BC {po_id}: {e}")
            return False

    def load_pending_pos(self):
        try:
            all_pos = self.manager.po.get_all_purchase_orders()
            allowed_statuses = ['Sent', 'Partial_Received', 'Partial', 'Approved']
            
            search_txt = self.search_input.text().lower().strip()
            supplier_sel = self.supplier_filter.currentText() # المورد المختار

            pending_pos = []
            for po in all_pos:
                status = po.get('Status', '')
                if status not in allowed_statuses:
                    continue
                
                po_id_str = str(po.get('PO_ID', '')).lower()
                supp_name = str(po.get('Supplier_Name', '')).lower()
                
                # 1. فلتر المورد
                if self.supplier_filter.currentIndex() > 0 and po.get('Supplier_Name') != supplier_sel:
                    continue

                # 2. البحث النصي (ID فقط)
                if search_txt and (search_txt not in po_id_str):
                    continue
                
                # تم إلغاء استخدام هذا المتغير في التنسيق، لكن أبقيناه للمنطق
                has_notes = self._has_variance_notes(po['PO_ID'])
                pending_pos.append({'po_data': po, 'has_notes': has_notes})
            
            self.table.setRowCount(0)
            for row, item in enumerate(pending_pos):
                po = item['po_data']
                # has_notes = item['has_notes'] # لم نعد نحتاج هذا للتنسيق
                self.table.insertRow(row)
                
                def centered_item(text):
                    item = QTableWidgetItem(str(text))
                    item.setTextAlignment(Qt.AlignCenter | Qt.AlignVCenter)
                    return item
                
                self.table.setItem(row, 0, centered_item(po.get('PO_ID')))
                self.table.setItem(row, 1, centered_item(po.get('Supplier_Name')))
                self.table.setItem(row, 2, centered_item(po.get('Order_Date')))
                self.table.setItem(row, 3, centered_item(po.get('Expected_Delivery_Date') or '---'))
                
                # --- تم إزالة كود التنسيق بالخط العريض والأحمر بناءً على طلبك ---
                # if has_notes:
                #     for col in range(self.table.columnCount()):
                #         it = self.table.item(row, col)
                #         if it:
                #             it.setForeground(QColor("white"))
                #             it.setBackground(QColor("#e74c3c"))
                #             it.setFont(QFont("Arial", 9, QFont.Bold))
                # -------------------------------------------------------------
                
                self.table.item(row, 0).setData(Qt.UserRole, po)
        except Exception as e:
            logging.error(f"Erreur lors du chargement des BC en attente: {e}")

    def open_receive_dialog(self):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.reception_tab.msg_select_order_table"))
            return
            
        po_header = self.table.item(row, 0).data(Qt.UserRole)
        po_id = po_header['PO_ID']
        
        try:
            full_po_data = self.manager.po.get_full_order_details(po_id)
            if not full_po_data:
                QMessageBox.warning(self, tr("common.error"), tr("procurement.reception_tab.msg_load_order_error", po_id=po_id))
                return
                
            locations = self.manager.locations.get_all_locations_flat()
            
            dialog = ReceptionDialog(
                po_data=full_po_data,
                locations_list=locations,
                location_manager=self.manager.locations,
                manager=self.manager.reception,
                printer_manager=self.manager.printer,
                parent=self
            )
            
            dialog.exec()
            self.load_pending_pos() 
            
            if hasattr(self.parent(), 'on_tab_change'):
                self.parent().on_tab_change(2)

        except Exception as e:
            logging.error(f"Erreur inattendue : {e}", exc_info=True)
            QMessageBox.critical(self, tr("procurement.reception_tab.msg_system_error_title"), tr("procurement.reception_tab.msg_system_error"))
