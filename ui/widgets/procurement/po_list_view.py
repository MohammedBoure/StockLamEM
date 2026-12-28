# ui/views/procurement/po_list_view.py

import logging
from PySide6.QtWidgets import (
                               QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem,
                               QPushButton, QLabel, QLineEdit, QComboBox, QHeaderView,
                               QMessageBox, QMenu, QSizePolicy,
)
from PySide6.QtGui import QAction, QColor, QFont
from PySide6.QtCore import Qt, Signal # [إضافة Signal]

from ui.widgets.flow_layout import FlowLayout

from ui.widgets.procurement.dialogs import PurchaseOrderDialog
from ui.widgets.procurement.reception_dialog import ReceptionDialog
from ui.formatting import format_money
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

class PurchaseOrderListView(QWidget):
    view_receptions_requested = Signal(int)

    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self._ui_ready = False
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_data()
        self._ui_ready = True

    def init_ui(self):
        layout = QVBoxLayout(self)

        filter_layout = FlowLayout(margin=0, h_spacing=8, v_spacing=6)
        
        self.search_input = QLineEdit()
        self.search_input.setMinimumWidth(160)
        self.search_input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search_input.textChanged.connect(self.refresh_data)
        
        self.lbl_supplier = QLabel()
        from ui.icons import get_duotone_icon
        self.supplier_filter = QComboBox()
        self.supplier_filter.setMinimumWidth(150)
        self.supplier_filter.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.supplier_filter.addItem(get_duotone_icon("supplier", 15), "", None)
        self.load_suppliers() 
        self.supplier_filter.currentTextChanged.connect(self.refresh_data)

        self.status_filter = QComboBox()
        self.status_filter.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self._status_filter_items = [
            ("procurement.po_list.filter_all", None, "filter"),
            ("procurement.po_list.status_draft", "Draft", "edit"),
            ("procurement.po_list.status_sent", "Sent", "truck_delivery"),
            ("procurement.po_list.status_partial", "Partial", "kpi_overdue"),
            ("procurement.po_list.status_completed", "Completed", "kpi_recovered"),
        ]
        for key, code, st_ic in self._status_filter_items:
            self.status_filter.addItem(get_duotone_icon(st_ic, 15), tr(key), code)
        self.status_filter.currentTextChanged.connect(self.refresh_data)
        
        sup_wrap = QWidget()
        sup_wrap.setStyleSheet("background: transparent;")
        sw_lay = QHBoxLayout(sup_wrap)
        sw_lay.setContentsMargins(0, 0, 0, 0)
        sw_lay.setSpacing(6)
        sw_lay.addWidget(self.lbl_supplier)
        sw_lay.addWidget(self.supplier_filter)

        st_wrap = QWidget()
        st_wrap.setStyleSheet("background: transparent;")
        stw_lay = QHBoxLayout(st_wrap)
        stw_lay.setContentsMargins(0, 0, 0, 0)
        stw_lay.setSpacing(6)
        self.lbl_status = QLabel()
        stw_lay.addWidget(self.lbl_status)
        stw_lay.addWidget(self.status_filter)

        filter_layout.addWidget(self.search_input)
        filter_layout.addWidget(sup_wrap)
        filter_layout.addWidget(st_wrap)
        
        layout.addLayout(filter_layout)

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        
        header = self.table.horizontalHeader()
        self.table.setColumnWidth(0, 120) 

        header.setSectionResizeMode(1, QHeaderView.Stretch)
        for i in range(2, 6):
            header.setSectionResizeMode(i, QHeaderView.ResizeToContents)

        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_context_menu)
        
        self.table.doubleClicked.connect(self.on_table_double_click)
        
        layout.addWidget(self.table)

        # --- أزرار الإجراءات ---
        from ui.theme_tokens import PRIMARY_CTA_QSS, SECONDARY_OUTLINE_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS
        from ui.icons import apply_button_icon
        actions_layout = QHBoxLayout()
        
        self.btn_receive = QPushButton()
        apply_button_icon(self.btn_receive, "check_white", 15)
        self.btn_receive.setMinimumHeight(34)
        self.btn_receive.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_receive.clicked.connect(self.create_reception_for_selected)

        # [جديد] زر عرض الأرشيف
        self.btn_history = QPushButton()
        apply_button_icon(self.btn_history, "history", 15)
        self.btn_history.setMinimumHeight(34)
        self.btn_history.setStyleSheet(SECONDARY_OUTLINE_QSS)
        self.btn_history.clicked.connect(self.trigger_view_history)

        self.btn_edit = QPushButton()
        apply_button_icon(self.btn_edit, "edit", 15)
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.clicked.connect(self.edit_selected_po)
        
        self.btn_delete = QPushButton()
        apply_button_icon(self.btn_delete, "trash", 15)
        self.btn_delete.setMinimumHeight(34)
        self.btn_delete.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_delete.clicked.connect(self.delete_selected_po)
        
        actions_layout.addWidget(self.btn_receive)
        actions_layout.addWidget(self.btn_history) # إضافة الزر الجديد هنا
        actions_layout.addStretch()
        actions_layout.addWidget(self.btn_edit)
        actions_layout.addWidget(self.btn_delete)
        layout.addLayout(actions_layout)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.search_input.setPlaceholderText(tr("procurement.po_list.search_placeholder"))
        self.lbl_supplier.setText(tr("procurement.po_list.lbl_supplier"))
        self.lbl_status.setText(tr("procurement.po_list.lbl_status"))

        self.supplier_filter.blockSignals(True)
        if self.supplier_filter.count() > 0:
            self.supplier_filter.setItemText(0, tr("procurement.po_list.filter_all"))
        self.supplier_filter.blockSignals(False)

        self.status_filter.blockSignals(True)
        for idx, (key, _code, _ic) in enumerate(self._status_filter_items):
            if idx < self.status_filter.count():
                self.status_filter.setItemText(idx, tr(key))
        self.status_filter.blockSignals(False)

        headers = get_translator().t("procurement.po_list.headers")
        if isinstance(headers, list) and len(headers) == 6:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels(["N°", "Fournisseur", "Date Commande", "Livraison Prévue", "Statut", "Montant TTC"])

        self.btn_receive.setText(tr("procurement.po_list.btn_receive"))
        self.btn_history.setText(tr("procurement.po_list.btn_history"))
        self.btn_edit.setText(tr("procurement.po_list.btn_edit"))
        self.btn_delete.setText(tr("procurement.po_list.btn_delete"))

        if self._ui_ready:
            self.refresh_data()

    def load_suppliers(self):
        """تحميل قائمة الموردين في القائمة المنسدلة"""
        try:
            suppliers = self.manager.suppliers.get_all_suppliers()
            for s in suppliers:
                self.supplier_filter.addItem(s['Supplier_Name'], s['Supplier_ID'])
        except Exception as e:
            logging.error(f"Error loading suppliers filter: {e}")

    def show_context_menu(self, pos):
        """عرض القائمة عند النقر بالزر الأيمن"""
        index = self.table.indexAt(pos)
        if not index.isValid():
            return

        from ui.icons import get_duotone_icon
        menu = QMenu(self)
        
        # 1. خيار إنشاء استلام
        action_receive = QAction(get_duotone_icon("receipt_in", 16), tr("procurement.po_list.ctx_create_reception"), self)
        action_receive.triggered.connect(self.create_reception_for_selected)
        menu.addAction(action_receive)
        
        # [جديد] خيار عرض الأرشيف في القائمة
        action_history = QAction(get_duotone_icon("history", 16), tr("procurement.po_list.ctx_view_receptions"), self)
        action_history.triggered.connect(self.trigger_view_history)
        menu.addAction(action_history)

        menu.addSeparator()

        # 2. خيار التعديل
        action_edit = QAction(get_duotone_icon("edit", 16), tr("procurement.po_list.ctx_edit"), self)
        action_edit.triggered.connect(self.edit_selected_po)
        menu.addAction(action_edit)

        # 3. خيار الحذف
        action_delete = QAction(get_duotone_icon("trash", 16), tr("procurement.po_list.ctx_delete"), self)
        action_delete.triggered.connect(self.delete_selected_po)
        menu.addAction(action_delete)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def trigger_view_history(self):
        """[جديد] دالة إرسال الإشارة لفتح الأرشيف"""
        po_data = self.get_selected_order()
        if not po_data:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.po_list.msg_select_order"))
            return
        
        # إرسال ID الطلب ليتم التقاطه في procurement_tabs.py
        self.view_receptions_requested.emit(po_data['PO_ID'])

    def create_reception_for_selected(self):
        """فتح نافذة الاستلام للطلب المحدد"""
        po_data = self.get_selected_order()
        if not po_data:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.po_list.msg_select_order"))
            return
        
        po_id = po_data['PO_ID']
        status = po_data.get('Status')

        # ---------------------------------------------------------
        # [تعديل] منع إنشاء استلام إذا كانت الحالة Draft أو Cancelled
        # ---------------------------------------------------------
        if status == 'Draft':
            QMessageBox.warning(self, tr("procurement.po_list.msg_impossible_title"), 
                                tr("procurement.po_list.msg_draft_reception"))
            return

        if status == 'Cancelled':
            QMessageBox.warning(self, tr("procurement.po_list.msg_impossible_title"), 
                                tr("procurement.po_list.msg_cancelled_reception"))
            return
        # ---------------------------------------------------------

        try:
            full_po_data = self.manager.po.get_full_order_details(po_id)
            if not full_po_data:
                QMessageBox.warning(self, tr("common.error"), tr("procurement.po_list.msg_load_error", po_id=po_id))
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
            self.refresh_data()

        except Exception as e:
            logging.error(f"Erreur lors de l'ouverture de la réception: {e}")
            QMessageBox.critical(self, tr("common.error"), tr("procurement.po_list.msg_unexpected_error", error=e))

    def refresh_data(self, start_date=None, end_date=None):
        """تحديث البيانات مع دعم فلترة التاريخ والموردين."""
        try:
            self.table.setSortingEnabled(False)
            
            all_pos = self.manager.po.get_all_purchase_orders(
                months=None, 
                start_date=start_date, 
                end_date=end_date
            )
            
            status_map = {
                'Draft': tr("procurement.po_list.status_draft"),
                'Sent': tr("procurement.po_list.status_sent"),
                'Partial_Received': tr("procurement.po_list.status_partial"),
                'Partial': tr("procurement.po_list.status_partial"),
                'Completed': tr("procurement.po_list.status_completed"),
                'Cancelled': tr("procurement.po_list.status_cancelled"),
            }
            
            colors_map = {
                'Draft': 'gray', 'Sent': 'blue', 'Partial_Received': 'orange', 'Partial': 'orange',
                'Completed': 'green', 'Cancelled': 'red'
            }
            
            search_txt = self.search_input.text().lower()
            status_code = self.status_filter.currentData()
            supplier_idx = self.supplier_filter.currentIndex()
            supplier_sel = self.supplier_filter.currentText()
            
            filtered = []
            for po in all_pos:
                raw_status = po.get('Status', 'Draft')
                display_status = status_map.get(raw_status, raw_status)
                po_supplier = po.get('Supplier_Name', '')

                if status_code is not None:
                    if status_code == "Partial":
                        if raw_status not in ("Partial", "Partial_Received"):
                            continue
                    elif raw_status != status_code:
                        continue
                
                if supplier_idx > 0 and po_supplier != supplier_sel:
                    continue
                    
                po_id = str(po.get('PO_ID', ''))
                if search_txt and (search_txt not in po_id.lower()):
                    continue

                filtered.append((po, raw_status, display_status))
            
            self.table.setRowCount(0)
            for row, (po, raw_status, display_status) in enumerate(filtered):
                self.table.insertRow(row)
                
                def create_centered_item(text):
                    item = QTableWidgetItem(str(text))
                    item.setTextAlignment(Qt.AlignCenter)
                    return item

                def create_numeric_item(text, numeric_val):
                    item = NumericTableWidgetItem(str(text))
                    item.setTextAlignment(Qt.AlignCenter)
                    item.setData(Qt.UserRole, numeric_val)
                    return item

                id_item = create_centered_item(po.get('PO_ID'))
                id_item.setData(Qt.UserRole, po)
                self.table.setItem(row, 0, id_item)
                
                self.table.setItem(row, 1, create_centered_item(po.get('Supplier_Name')))
                self.table.setItem(row, 2, create_centered_item(po.get('Order_Date')))
                
                del_date = po.get('Expected_Delivery_Date') or '---'
                self.table.setItem(row, 3, create_centered_item(del_date))
                
                status_item = create_centered_item(display_status)
                font = QFont()
                font.setBold(True)
                status_item.setFont(font)
                status_item.setForeground(QColor(colors_map.get(raw_status, 'black')))
                self.table.setItem(row, 4, status_item)
                
                amt_val = float(po.get('Estimated_Amount_TTC') or po.get('Total_Amount_TTC') or 0)
                if po.get('Is_Partial_Estimate'):
                    amt_display = f"> {format_money(amt_val, 'DA')}" if amt_val > 0 else "---"
                else:
                    amt_display = format_money(amt_val, 'DA') if (amt_val > 0 or po.get('Has_Estimated_Price')) else "---"

                amt_item = create_numeric_item(amt_display, amt_val)
                if po.get('Is_Partial_Estimate'):
                    amt_item.setForeground(QColor("#d35400"))
                    amt_item.setToolTip(tr("procurement.po_list.tooltip_partial_estimate"))
                elif po.get('Has_Estimated_Price'):
                    amt_item.setForeground(QColor("#27ae60"))
                    amt_item.setToolTip(tr("procurement.po_list.tooltip_full_estimate"))
                else:
                    amt_item.setForeground(QColor("#7f8c8d"))
                    amt_item.setToolTip(tr("procurement.po_list.tooltip_no_estimate"))

                self.table.setItem(row, 5, amt_item)

            self.table.setSortingEnabled(True)

        except Exception as e:
            logging.error(f"Error loading PO list: {e}")

    def get_selected_order(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.UserRole) if item else None

    def on_table_double_click(self, index):
        self.edit_selected_po()

    def edit_selected_po(self):
        po_data = self.get_selected_order()
        if not po_data:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.po_list.msg_select_order"))
            return
            
        po_id = po_data['PO_ID']
        status = po_data.get('Status')
        is_read_only = (status in ['Completed', 'Cancelled'])

        try:
            suppliers = self.manager.suppliers.get_all_suppliers()
            products = self.manager.products.get_all_products()
            full_po = self.manager.po.get_full_order_details(po_id)
            
            dialog = PurchaseOrderDialog(suppliers, products, parent=self, data=full_po, read_only=is_read_only)
            dialog.exec()
            if not is_read_only:
                self.refresh_data()
        except Exception as e:
            logging.error(f"Error editing PO: {e}")

    def delete_selected_po(self):
        po_data = self.get_selected_order()
        if not po_data:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.po_list.msg_select_order"))
            return
        po_id = po_data['PO_ID']
        if po_data.get('Status') not in ['Draft', 'Cancelled']:
            QMessageBox.warning(self, tr("procurement.po_list.msg_forbidden_title"), tr("procurement.po_list.msg_only_draft_cancelled_delete"))
            return
        confirm = QMessageBox.question(self, tr("common.confirm"), tr("procurement.po_list.msg_confirm_delete", po_id=po_id),
                                       QMessageBox.Yes | QMessageBox.No)
        if confirm == QMessageBox.Yes:
            try:
                if hasattr(self.manager.po, 'delete_purchase_order') and self.manager.po.delete_purchase_order(po_id):
                    self.refresh_data()
            except Exception as e:
                logging.error(f"Error deleting PO: {e}")
