import logging
from datetime import datetime
from decimal import Decimal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QGroupBox, 
    QLineEdit, QComboBox, QDateEdit, QDoubleSpinBox, QPushButton, 
    QTableWidget, QTableWidgetItem, QHeaderView, QLabel, QMessageBox, 
    QFrame, QCompleter, QTabWidget, QAbstractItemView, QMenu, QDialog, QDialogButtonBox
)
from PySide6.QtCore import Qt, QDate, QStringListModel, Signal, QLocale
import qtawesome as qta

from ui.widgets.inventory.dialogs import BarcodeLineEdit, NumericSpinBox
from database.system_logger import active_user_id
from .BatchSelectionDialog import BatchSelectionDialog
from ui.formatting import format_money, format_quantity, quantity_to_int, _to_decimal
from ui.theme_tokens import (
    BRAND_TEAL, BRAND_TEAL_BORDER, CARD_BG, SUBTLE_BG, BORDER_HAIRLINE,
    TEXT_PRIMARY, TEXT_MUTED, STATUS_INFO, STATUS_WARN, STATUS_DANGER, STATUS_SUCCESS,
    CLEAN_TABLE_QSS, PRIMARY_CTA_QSS, SECONDARY_OUTLINE_QSS, SLATE_OUTLINE_QSS,
    DANGER_OUTLINE_QSS, AMBER_OUTLINE_QSS, set_enabled_with_reason,
)
from i18n import get_translator, is_rtl, tr

# ==============================================================================
# 2. نموذج الإدخال والتعديل (Form)
# ==============================================================================
class CreditNoteForm(QWidget):
    saved_successfully = Signal()
    request_back = Signal()

    def __init__(self, data_manager):
        super().__init__()
        self.manager = data_manager
        
        # قوائم التخزين المؤقت
        self.all_products_cache = []       
        self.reception_batches_cache = []  
        self.current_reception_mode = False 
        
        self.current_edit_id = None 
        self.editing_row = None
        self.selected_product = None 
        
        self.linked_br_id = None  # [NOUVEAU] متغير لتخزين معرف وصل الاستلام المرتبط
        self.current_total = Decimal("0")
        self._header_locked = False
        self._ref_linked_placeholder = False
        self._search_scope_mode = "global"
        self._product_status_mode = "none"
        self._save_btn_mode = "create"
        self._form_labels = []
        
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_initial_data()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)
        
        # --- Header ---
        self.header_group = QGroupBox()
        self.header_group.setObjectName("CreditNoteHeaderGroup")
        header_layout = QHBoxLayout(self.header_group)

        self.combo_supplier = QComboBox()
        self.combo_supplier.setMinimumWidth(250)

        # [NOUVEAU] إضافة حقل وزر البحث عن وصل الاستلام
        self.txt_search_br = QLineEdit()
        self.btn_search_br = QPushButton()
        self.btn_search_br.setMinimumHeight(32)
        self.btn_search_br.setStyleSheet(SECONDARY_OUTLINE_QSS)
        self.btn_search_br.clicked.connect(self.search_and_link_br)

        layout_br_search = QHBoxLayout()
        layout_br_search.setContentsMargins(0, 0, 0, 0)
        layout_br_search.addWidget(self.txt_search_br)
        layout_br_search.addWidget(self.btn_search_br)

        self.txt_ref = QLineEdit()
        
        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setFixedWidth(120)

        self.combo_type = QComboBox()
        self._type_items = [
            ("procurement.avoir.form.type_return_goods", "Return_Goods"),
            ("procurement.avoir.form.type_price_correction", "Price_Correction"),
        ]
        for key, code in self._type_items:
            self.combo_type.addItem(tr(key), code)
        self.combo_type.currentIndexChanged.connect(self.toggle_stock_fields)

        def add_form_row(form, key, field):
            lbl = QLabel()
            form.addRow(lbl, field)
            self._form_labels.append((lbl, key))

        form_left = QFormLayout()
        add_form_row(form_left, "procurement.avoir.form.lbl_supplier", self.combo_supplier)
        add_form_row(form_left, "procurement.avoir.form.lbl_link_br", layout_br_search)
        add_form_row(form_left, "procurement.avoir.form.lbl_ref", self.txt_ref)
        
        form_right = QFormLayout()
        add_form_row(form_right, "procurement.avoir.form.lbl_date", self.date_edit)
        add_form_row(form_right, "procurement.avoir.form.lbl_type", self.combo_type)
        
        self.btn_validate_header = QPushButton()
        self.btn_validate_header.setMinimumHeight(34)
        self.btn_validate_header.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_validate_header.clicked.connect(self.handle_header_click)
        form_right.addRow(QLabel(""), self.btn_validate_header)

        header_layout.addLayout(form_left)
        header_layout.addLayout(form_right)
        main_layout.addWidget(self.header_group)

        # --- Entry Area ---
        self.entry_group = QGroupBox()
        self.entry_group.setObjectName("CreditNoteEntryGroup")
        entry_layout = QHBoxLayout(self.entry_group)

        search_layout = QVBoxLayout()
        self.lbl_search_info = QLabel()
        self.txt_search = BarcodeLineEdit()
        self.txt_search.returnPressed.connect(self.on_barcode_scanned)
        
        self.completer = QCompleter([])
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchContains)
        self.completer.activated.connect(self.on_completer_activated)
        self.txt_search.setCompleter(self.completer)

        self.lbl_product_name = QLabel("---")
        self.lbl_product_name.setStyleSheet(f"color: {BRAND_TEAL}; font-weight: 700; font-size: 13px;")
        
        search_layout.addWidget(self.lbl_search_info)
        search_layout.addWidget(self.txt_search)
        search_layout.addWidget(self.lbl_product_name)
        
        stock_layout = QVBoxLayout()
        self.txt_lot = QLineEdit()
        self.date_expiry = QDateEdit(QDate.currentDate().addYears(1))
        self.date_expiry.setCalendarPopup(True)
        self.date_expiry.setDisplayFormat("yyyy-MM-dd")
        
        stock_form = QFormLayout()
        add_form_row(stock_form, "procurement.avoir.form.lbl_lot", self.txt_lot)
        add_form_row(stock_form, "procurement.avoir.form.lbl_expiry", self.date_expiry)
        stock_layout.addLayout(stock_form)

        qty_layout = QVBoxLayout()
        self.spin_qty = NumericSpinBox() 
        self.spin_qty.setRange(0, 99999)
        self.spin_price = QDoubleSpinBox()
        self.spin_price.setLocale(QLocale(QLocale.French, QLocale.France))
        self.spin_price.setGroupSeparatorShown(True)
        self.spin_price.setRange(0, 99999999)
        self.spin_price.setDecimals(2)
        
        qty_form = QFormLayout()
        add_form_row(qty_form, "procurement.avoir.form.lbl_qty", self.spin_qty)
        add_form_row(qty_form, "procurement.avoir.form.lbl_unit_price", self.spin_price)
        qty_layout.addLayout(qty_form)

        self.btn_add_line = QPushButton()
        self.btn_add_line.setMinimumHeight(36)
        self.btn_add_line.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_add_line.clicked.connect(self.add_line_to_table)

        entry_layout.addLayout(search_layout, stretch=2)
        entry_layout.addLayout(stock_layout, stretch=1)
        entry_layout.addLayout(qty_layout, stretch=1)
        entry_layout.addWidget(self.btn_add_line)
        main_layout.addWidget(self.entry_group)

        # --- Table ---
        self.table = QTableWidget()
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.setColumnCount(8)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnHidden(0, True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        
        self.table.cellClicked.connect(self.load_line_data)
        
        main_layout.addWidget(self.table)

        # --- Footer ---
        footer_frame = QFrame()
        footer_frame.setObjectName("CreditNoteFooter")
        footer_frame.setStyleSheet(
            f"QFrame#CreditNoteFooter {{ background-color: {SUBTLE_BG}; border: 1px solid {BORDER_HAIRLINE}; border-radius: 8px; padding: 6px; }}"
            "QFrame#CreditNoteFooter QLabel { border: none; background: transparent; }"
        )
        footer_layout = QHBoxLayout(footer_frame)
        
        self.btn_back = QPushButton()
        self.btn_back.setMinimumHeight(36)
        self.btn_back.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_back.clicked.connect(self.request_back.emit)
        
        self.btn_reset = QPushButton()
        self.btn_reset.setMinimumHeight(36)
        self.btn_reset.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_reset.clicked.connect(self.reset_form)
        
        self.btn_cancel_edit = QPushButton()
        self.btn_cancel_edit.setMinimumHeight(36)
        self.btn_cancel_edit.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_cancel_edit.clicked.connect(self.cancel_edit_mode)
        self.btn_cancel_edit.hide()
        
        self.lbl_total = QLabel()
        self.lbl_total.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {STATUS_DANGER};")
        
        self.btn_save = QPushButton()
        self.btn_save.setIcon(qta.icon("fa5s.save", color="white"))
        self.btn_save.setMinimumHeight(38)
        self.btn_save.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_save.clicked.connect(self.save_credit_note)
        self.btn_save.hide()

        footer_layout.addWidget(self.btn_back) 
        footer_layout.addWidget(self.btn_reset)
        footer_layout.addWidget(self.btn_cancel_edit)
        footer_layout.addStretch()
        footer_layout.addWidget(self.lbl_total)
        footer_layout.addSpacing(20)
        footer_layout.addWidget(self.btn_save)
        main_layout.addWidget(footer_frame)

    def retranslate_ui(self):
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        side = "right: 12px;" if rtl else "left: 12px;"

        self.header_group.setTitle(tr("procurement.avoir.form.group_header"))
        self.header_group.setStyleSheet(
            f"QGroupBox#CreditNoteHeaderGroup {{ background: {CARD_BG}; font-weight: 700; color: {TEXT_PRIMARY}; "
            f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 8px; margin-top: 10px; padding-top: 12px; }}"
            f"QGroupBox#CreditNoteHeaderGroup::title {{ subcontrol-origin: margin; {side} padding: 0 6px; }}"
        )
        self.entry_group.setTitle(tr("procurement.avoir.form.group_entry"))
        self.entry_group.setStyleSheet(
            f"QGroupBox#CreditNoteEntryGroup {{ background: {CARD_BG}; font-weight: 700; color: {BRAND_TEAL}; "
            f"border: 1px solid {BRAND_TEAL_BORDER}; border-radius: 8px; margin-top: 10px; padding-top: 12px; }}"
            f"QGroupBox#CreditNoteEntryGroup::title {{ subcontrol-origin: margin; {side} padding: 0 6px; }}"
        )

        for lbl, key in self._form_labels:
            lbl.setText(tr(key))

        self.combo_supplier.setPlaceholderText(tr("procurement.avoir.form.supplier_placeholder"))
        self.txt_search_br.setPlaceholderText(tr("procurement.avoir.form.br_search_placeholder"))
        self.btn_search_br.setText(tr("procurement.avoir.form.btn_link_br"))
        self.txt_ref.setPlaceholderText(
            tr("procurement.avoir.form.ref_placeholder_linked")
            if self._ref_linked_placeholder
            else tr("procurement.avoir.form.ref_placeholder")
        )

        self.combo_type.blockSignals(True)
        for idx, (key, _code) in enumerate(self._type_items):
            if idx < self.combo_type.count():
                self.combo_type.setItemText(idx, tr(key))
        self.combo_type.blockSignals(False)

        self.btn_validate_header.setText(
            tr("procurement.avoir.form.btn_edit_header")
            if self._header_locked
            else tr("procurement.avoir.form.btn_validate_header")
        )

        if self._search_scope_mode == "scoped_noaccent":
            self.lbl_search_info.setText(tr("procurement.avoir.form.lbl_search_scoped_noaccent", br_id=self.linked_br_id))
        elif self._search_scope_mode == "scoped":
            self.lbl_search_info.setText(tr("procurement.avoir.form.lbl_search_scoped", br_id=self.linked_br_id))
        else:
            self.lbl_search_info.setText(tr("procurement.avoir.form.lbl_search_global"))

        self.txt_search.setPlaceholderText(tr("procurement.avoir.form.search_placeholder"))
        self.txt_lot.setPlaceholderText(tr("procurement.avoir.form.lot_placeholder"))

        if self._product_status_mode == "not_found":
            suffix = tr("procurement.avoir.form.product_not_found_scoped") if self.is_reception_scoped() else tr("procurement.avoir.form.product_not_found")
            if self.is_reception_scoped():
                self.lbl_product_name.setText(tr("procurement.avoir.form.product_not_found_scoped"))
            else:
                self.lbl_product_name.setText(tr("procurement.avoir.form.product_not_found"))
        elif self._product_status_mode == "editing" and self.selected_product:
            self.lbl_product_name.setText(tr("procurement.avoir.form.editing_product_prefix", product=self.selected_product['Product_Name']))
        elif self._product_status_mode == "selected" and self.selected_product:
            self.lbl_product_name.setText(f"{self.selected_product['Product_Name']}")

        self.btn_add_line.setText(
            tr("procurement.avoir.form.btn_edit_line")
            if self.editing_row is not None
            else tr("procurement.avoir.form.btn_add_line")
        )

        headers = get_translator().t("procurement.avoir.form.headers")
        if isinstance(headers, list) and len(headers) == 8:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels(["ID", "Désignation", "Lot", "Péremption", "Qté", "P.U (HT)", "Total Ligne", "Action"])

        self.btn_back.setText(tr("procurement.avoir.form.btn_back"))
        self.btn_reset.setText(tr("procurement.avoir.form.btn_reset"))
        self.btn_cancel_edit.setText(tr("procurement.avoir.form.btn_cancel_edit"))
        self.lbl_total.setText(tr("procurement.avoir.form.lbl_total", amount=format_money(self.current_total, 'DA')))

        if self._save_btn_mode == "update":
            self.btn_save.setText(tr("procurement.avoir.form.btn_update"))
        elif self._save_btn_mode == "create_no_space":
            self.btn_save.setText(tr("procurement.avoir.form.btn_save_no_space"))
        else:
            self.btn_save.setText(tr("procurement.avoir.form.btn_save"))

        if self.is_reception_scoped():
            set_enabled_with_reason(self.combo_supplier, False, tr("procurement.avoir.form.supplier_locked_tip"))
        self.toggle_stock_fields()

    def search_and_link_br(self):
        """البحث عن وصل الاستلام وربطه دون قفل الرأس لترك المجال لكتابة المرجع"""
        ref = self.txt_search_br.text().strip()
        if not ref:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.avoir.form.msg_enter_br_ref"))
            return

        try:
            br_data = self.manager.reception.get_reception_with_batches_by_ref(ref)
            
            if not br_data or not br_data.get('Batches'):
                QMessageBox.warning(self, tr("procurement.avoir.form.msg_not_found_title"), tr("procurement.avoir.form.msg_br_not_found", ref=ref))
                return

            self.linked_br_id = br_data['Header']['BR_ID']
            self.populate_from_reception(br_data)
            
            # [تم الحذف] أزلنا كود القفل التلقائي من هنا لتتمكن من كتابة المرجع براحتك
            
        except Exception as e:
            QMessageBox.critical(self, tr("common.error"), tr("procurement.avoir.form.msg_search_error", error=str(e)))
    def load_initial_data(self):
        if hasattr(self.manager, 'suppliers'):
            suppliers = self.manager.suppliers.get_all_suppliers()
            self.combo_supplier.clear()
            for s in suppliers:
                self.combo_supplier.addItem(s['Supplier_Name'], s['Supplier_ID'])
        
        if hasattr(self.manager, 'products'):
            self.all_products_cache = self.manager.products.get_all_products()
            self.update_completer(self.all_products_cache)

    def get_current_user_id(self):
        user_id = active_user_id.get()
        if user_id:
            return user_id

        parent_widget = self.parent()
        while parent_widget:
            current_user = getattr(parent_widget, 'current_user', None)
            if isinstance(current_user, dict):
                return current_user.get('User_ID') or current_user.get('id')
            parent_widget = parent_widget.parent()
        return None

    def update_completer(self, product_list):
        search_list = []
        seen = set()
        for p in product_list:
            name = p.get('Product_Name', '')
            barcode = p.get('Barcode') or p.get('Internal_Barcode')
            
            if name and name not in seen:
                search_list.append(name)
                seen.add(name)
            if barcode and barcode not in seen:
                search_list.append(str(barcode))
                seen.add(barcode)
                
        self.completer.setModel(QStringListModel(search_list))

    def is_reception_scoped(self):
        return bool(self.linked_br_id) or self.current_reception_mode

    def apply_reception_scope(self, data):
        header = data.get('Header', {}) if data else {}
        batches = data.get('Batches', []) if data else []

        self.current_reception_mode = True
        self.reception_batches_cache = batches
        self.linked_br_id = header.get('BR_ID') or self.linked_br_id

        supplier_id = header.get('Supplier_ID')
        idx = self.combo_supplier.findData(supplier_id)
        if idx >= 0:
            self.combo_supplier.setCurrentIndex(idx)
            set_enabled_with_reason(
                self.combo_supplier, False,
                tr("procurement.avoir.form.supplier_locked_tip")
            )

        br_ref = header.get('Supplier_Invoice_Ref') or header.get('Supplier_BL_Ref') or str(self.linked_br_id or "")
        self.txt_search_br.setText(br_ref)
        self.txt_search_br.setStyleSheet(f"border: 1.5px solid {BRAND_TEAL}; background-color: #E6F4F1;")

        self.update_completer(self.reception_batches_cache)
        self._search_scope_mode = "scoped_noaccent"
        self.lbl_search_info.setText(tr("procurement.avoir.form.lbl_search_scoped_noaccent", br_id=self.linked_br_id))
        self.lbl_search_info.setStyleSheet(f"color: {STATUS_WARN}; font-weight: 700;")

    def on_barcode_scanned(self):
        text = self.txt_search.text().strip()
        if text: self.find_product(text)

    def on_completer_activated(self, text):
        self.find_product(text)

    def find_product(self, query):
        matches = []
        query = query.lower().strip()
        reception_scoped = self.is_reception_scoped()
        source_list = self.reception_batches_cache if reception_scoped else self.all_products_cache
        
        for p in source_list:
            p_name = str(p.get('Product_Name', '')).lower()
            p_code = str(p.get('Barcode', '')).lower()
            p_code2 = str(p.get('Internal_Barcode', '')).lower()
            
            if query == p_code or query == p_code2 or query == p_name:
                matches.append(p)
            elif query in p_name and len(query) > 3:
                matches.append(p)

        if not matches:
            self.selected_product = None
            self._product_status_mode = "not_found"
            self.lbl_product_name.setText(
                tr("procurement.avoir.form.product_not_found_scoped")
                if reception_scoped else tr("procurement.avoir.form.product_not_found")
            )
            self.lbl_product_name.setStyleSheet(f"color: {STATUS_DANGER}; font-weight: 700; font-size: 13px;")
            self.clear_entry_fields(keep_search=True)
            return

        selected_match = None
        if len(matches) == 1:
            selected_match = matches[0]
        else:
            dialog = BatchSelectionDialog(matches, self)
            if dialog.exec():
                selected_match = dialog.selected_item
            else:
                return 

        if selected_match:
            self._apply_selected_product(selected_match)

    def _apply_selected_product(self, found):
        self.selected_product = found
        self._product_status_mode = "selected"
        self.lbl_product_name.setText(f"{found['Product_Name']}")
        self.lbl_product_name.setStyleSheet(f"color: {BRAND_TEAL}; font-weight: 700; font-size: 13px;")
        
        lot = found.get('Lot_Number', '')
        price = float(_to_decimal(found.get('Unit_Price_Received') or found.get('Purchase_Price') or found.get('Unit_Price', 0)))
        
        raw_expiry = found.get('Expiry_Date')
        if raw_expiry and str(raw_expiry) != 'None' and str(raw_expiry) != '---':
            try:
                expiry_date = QDate.fromString(str(raw_expiry)[:10], "yyyy-MM-dd")
                self.date_expiry.setDate(expiry_date)
            except: pass
        
        if self.is_reception_scoped():
            self.txt_lot.setText(lot)
            self.txt_lot.setReadOnly(True)
            self.txt_lot.setStyleSheet(f"background-color: {SUBTLE_BG}; color: {TEXT_MUTED};")
            self.date_expiry.setReadOnly(True)
            self.spin_price.setValue(price)
            self.spin_price.setReadOnly(True)
        else:
            self.txt_lot.setText(lot) 
            self.txt_lot.setReadOnly(False)
            self.txt_lot.setStyleSheet("")
            self.date_expiry.setReadOnly(False)
            self.spin_price.setValue(price)
            self.spin_price.setReadOnly(False)
            
        self.spin_qty.setFocus()
        self.spin_qty.selectAll()

    def toggle_stock_fields(self):
        is_return = (self.combo_type.currentData() == "Return_Goods")
        set_enabled_with_reason(self.txt_lot, is_return, tr("procurement.avoir.form.stock_fields_disabled_tip"))
        set_enabled_with_reason(self.date_expiry, is_return, tr("procurement.avoir.form.stock_fields_disabled_tip"))
        if self.is_reception_scoped():
            self.txt_lot.setReadOnly(True)

    def load_line_data(self, row, col):
        if col == 7: return 

        item_id = self.table.item(row, 0)
        if not item_id: return

        product_data = item_id.data(Qt.UserRole)
        if not product_data:
            p_id = int(item_id.text())
            source = self.reception_batches_cache if self.is_reception_scoped() else self.all_products_cache
            product_data = next((p for p in source if p['Product_ID'] == p_id), None)
        
        if product_data:
            self.selected_product = product_data
            self._product_status_mode = "editing"
            self.lbl_product_name.setText(tr("procurement.avoir.form.editing_product_prefix", product=product_data['Product_Name']))
            self.lbl_product_name.setStyleSheet(f"color: {STATUS_WARN}; font-weight: 700; font-size: 13px;")
            
            self.txt_lot.setText(self.table.item(row, 2).text().replace("---", ""))
            
            expiry_txt = self.table.item(row, 3).text()
            if expiry_txt and expiry_txt != "---":
                self.date_expiry.setDate(QDate.fromString(expiry_txt, "yyyy-MM-dd"))
            
            qty_item = self.table.item(row, 4)
            raw_qty = qty_item.data(Qt.UserRole) if qty_item else None
            qty_val = quantity_to_int(raw_qty) if raw_qty is not None else quantity_to_int(qty_item.text() if qty_item else 0)
            self.spin_qty.setValue(qty_val)

            price_item = self.table.item(row, 5)
            raw_price = price_item.data(Qt.UserRole) if price_item else None
            price_val = float(raw_price) if raw_price is not None else float(_to_decimal(price_item.text() if price_item else 0))
            self.spin_price.setValue(price_val)
            
            self.editing_row = row
            self.btn_add_line.setText(tr("procurement.avoir.form.btn_edit_line"))
            self.btn_add_line.setStyleSheet(AMBER_OUTLINE_QSS)
            
            self.spin_qty.setFocus()
            self.spin_qty.selectAll()

    def add_line_to_table(self):
        if not self.selected_product:
            QMessageBox.warning(self, tr("common.error"), tr("procurement.avoir.form.msg_select_product"))
            return

        qty = self.spin_qty.value()
        if qty <= 0:
            QMessageBox.warning(self, tr("common.error"), tr("procurement.avoir.form.msg_qty_gt_zero"))
            return

        price = self.spin_price.value()
        lot = self.txt_lot.text().strip()
        is_return = (self.combo_type.currentData() == "Return_Goods")
        
        if is_return and not lot:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.avoir.form.msg_lot_required"))
            self.txt_lot.setFocus()
            return

        batch_id = self.selected_product.get('Batch_ID')
        current_qty = self.selected_product.get('Quantity_Current')
        if is_return and batch_id and current_qty is not None and qty > float(_to_decimal(current_qty)):
            QMessageBox.warning(
                self,
                tr("procurement.avoir.form.msg_insufficient_stock_title"),
                tr("procurement.avoir.form.msg_insufficient_stock", qty=format_quantity(current_qty))
            )
            self.spin_qty.setFocus()
            self.spin_qty.selectAll()
            return

        if not self.ensure_credit_note_header_saved():
            return
            
        expiry = self.date_expiry.date().toString("yyyy-MM-dd") if is_return else None
        total_line = qty * price

        if self.editing_row is not None:
            row = self.editing_row
            self.table.item(row, 0).setText(str(self.selected_product['Product_ID']))
            self.table.item(row, 0).setData(Qt.UserRole, self.selected_product)
            self.table.item(row, 1).setText(self.selected_product['Product_Name'])
            self.table.item(row, 2).setText(lot if is_return else "---")
            self.table.item(row, 3).setText(expiry if is_return else "---")
            
            item_qty = QTableWidgetItem(format_quantity(qty))
            item_qty.setData(Qt.UserRole, qty)
            item_qty.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 4, item_qty)
            
            item_price = QTableWidgetItem(format_money(price))
            item_price.setData(Qt.UserRole, price)
            item_price.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 5, item_price)
            
            item_total = QTableWidgetItem(format_money(total_line))
            item_total.setData(Qt.UserRole, total_line)
            item_total.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 6, item_total)
            
            self.editing_row = None
            self.btn_add_line.setText(tr("procurement.avoir.form.btn_add_line"))
            self.btn_add_line.setStyleSheet("background-color: #27ae60; color: white; border-radius: 4px; padding: 10px; font-weight: bold;")
            
        else:
            row = self.table.rowCount()
            self.table.insertRow(row)
            
            item_id = QTableWidgetItem(str(self.selected_product['Product_ID']))
            item_id.setData(Qt.UserRole, self.selected_product) 
            
            self.table.setItem(row, 0, item_id)
            self.table.setItem(row, 1, QTableWidgetItem(self.selected_product['Product_Name']))
            self.table.setItem(row, 2, QTableWidgetItem(lot if is_return else "---"))
            self.table.setItem(row, 3, QTableWidgetItem(expiry if is_return else "---"))
            
            item_qty = QTableWidgetItem(format_quantity(qty))
            item_qty.setData(Qt.UserRole, qty)
            item_qty.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 4, item_qty)
            
            item_price = QTableWidgetItem(format_money(price))
            item_price.setData(Qt.UserRole, price)
            item_price.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 5, item_price)
            
            item_total = QTableWidgetItem(format_money(total_line))
            item_total.setData(Qt.UserRole, total_line)
            item_total.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 6, item_total)
            
            btn_del = QPushButton("✖")
            btn_del.setStyleSheet("color: red; border: none; font-weight: bold;")
            btn_del.clicked.connect(lambda checked=False, b=btn_del: self.remove_line(self.row_for_delete_button(b)))
            self.table.setCellWidget(row, 7, btn_del)
        
        self.calculate_total()
        if not self.persist_current_credit_note():
            return
        self.clear_entry_fields()

    def remove_line(self, row):
        if row is None or row < 0 or row >= self.table.rowCount():
            return

        confirm = QMessageBox.question(
            self, tr("common.confirm"), 
            tr("procurement.avoir.form.msg_confirm_remove_line"),
            QMessageBox.Yes | QMessageBox.No
        )
        if confirm == QMessageBox.No:
            return

        self.table.removeRow(row)
        if self.editing_row == row:
            self.editing_row = None
            self.btn_add_line.setText(tr("procurement.avoir.form.btn_add_line"))
            self.btn_add_line.setStyleSheet("background-color: #27ae60; color: white; border-radius: 4px; padding: 10px; font-weight: bold;")
            self.clear_entry_fields()
            
        self.calculate_total()
        self.persist_current_credit_note()

    def row_for_delete_button(self, button):
        for row in range(self.table.rowCount()):
            if self.table.cellWidget(row, 7) is button:
                return row
        return -1

    def calculate_total(self):
        total = Decimal("0")
        for r in range(self.table.rowCount()):
            try:
                line_item = self.table.item(r, 6)
                if line_item:
                    raw_val = line_item.data(Qt.UserRole)
                    if raw_val is not None:
                        total += _to_decimal(raw_val)
                    else:
                        total += _to_decimal(line_item.text())
            except Exception:
                pass
        self.current_total = total
        self.lbl_total.setText(tr("procurement.avoir.form.lbl_total", amount=format_money(total, 'DA')))

    def clear_entry_fields(self, keep_search=False):
        if not keep_search:
            self.txt_search.clear()
            self._product_status_mode = "none"
            self.lbl_product_name.setText("---")
            self.selected_product = None
        
        if not self.is_reception_scoped():
            self.txt_lot.clear()
        
        self.spin_qty.setValue(0)
        
        if not self.is_reception_scoped():
            self.spin_price.setValue(0)
            
        self.txt_search.setFocus()
        if self.editing_row is None:
             self.btn_add_line.setText(tr("procurement.avoir.form.btn_add_line"))
             self.btn_add_line.setStyleSheet("background-color: #27ae60; color: white; border-radius: 4px; padding: 10px; font-weight: bold;")

    def reset_form(self):
        self.table.setRowCount(0)
        self.txt_ref.clear()
        self._ref_linked_placeholder = False
        self.txt_ref.setPlaceholderText(tr("procurement.avoir.form.ref_placeholder"))
        self.linked_br_id = None
        self.current_edit_id = None
        self.current_total = Decimal("0")
        self.editing_row = None
        self.selected_product = None
        self._product_status_mode = "none"
        self._save_btn_mode = "create"
        self.btn_save.setText(tr("procurement.avoir.form.btn_save"))
        self.btn_save.setStyleSheet("background-color: #2980b9; color: white; padding: 10px 20px; font-size: 14px; font-weight: bold;")
        self.btn_save.hide()
        self.btn_cancel_edit.hide()
        self.txt_search_br.clear()
        self.txt_search_br.setStyleSheet("")
        
        # إعادة تفعيل الحقول
        self.set_header_enabled(True)
        
        self.calculate_total()
        self.current_reception_mode = False
        self.reception_batches_cache = []
        self._search_scope_mode = "global"
        self.lbl_search_info.setText(tr("procurement.avoir.form.lbl_search_global"))
        self.lbl_search_info.setStyleSheet("color: black;")
        
        # إعادة نظام البحث الشامل
        self.update_completer(self.all_products_cache)

    def populate_from_reception(self, data):
        """تستقبل البيانات وتجهز النموذج مع ترك حقل المرجع مفتوحاً"""
        try:
            self.reset_form() 
            
            header = data.get('Header', {})
            batches = data.get('Batches', [])

            if not batches:
                QMessageBox.warning(self, tr("procurement.avoir.form.msg_empty_title"), tr("procurement.avoir.form.msg_empty_reception"))
                return

            self.apply_reception_scope(data)
            # [تعديل] تصفير حقل المرجع ليتم إدخاله يدوياً من الورقة
            self.txt_ref.setText("") 
            self._ref_linked_placeholder = True
            self.txt_ref.setPlaceholderText(tr("procurement.avoir.form.ref_placeholder_linked"))
            
            idx_type = self.combo_type.findData("Return_Goods")
            self.combo_type.setCurrentIndex(idx_type)

            self._search_scope_mode = "scoped"
            self.lbl_search_info.setText(tr("procurement.avoir.form.lbl_search_scoped", br_id=header.get('BR_ID')))

            QMessageBox.information(self, tr("procurement.avoir.form.msg_link_success_title"), 
                tr("procurement.avoir.form.msg_link_success", br_id=self.linked_br_id))
                
            # [جديد] نقل المؤشر (Focus) مباشرة إلى حقل Réf Avoir لتسهيل الكتابة الفورية
            self.txt_ref.setFocus()

        except Exception as e:
            logging.error(f"Erreur populate_from_reception: {e}")
            QMessageBox.critical(self, tr("common.error"), tr("procurement.avoir.form.msg_load_failed", error=str(e)))

            
    def load_for_edit(self, credit_note_id):
        """تحميل بيانات الإشعار للتعديل وقفل الرأس"""
        try:
            data = self.manager.credit_notes.get_credit_note_details(credit_note_id)
            if not data:
                QMessageBox.warning(self, tr("common.error"), tr("procurement.avoir.form.msg_load_data_failed"))
                return

            self.reset_form()
            
            header = data['Header']
            details = data['Details']
            
            self.current_edit_id = credit_note_id
            self.linked_br_id = header.get('BR_ID')
            
            self._save_btn_mode = "update"
            self.btn_save.setText(tr("procurement.avoir.form.btn_update"))
            self.btn_save.setStyleSheet(AMBER_OUTLINE_QSS)
            self.btn_save.hide()
            self.btn_cancel_edit.show()
            
            idx_supp = self.combo_supplier.findData(header['Supplier_ID'])
            if idx_supp >= 0: self.combo_supplier.setCurrentIndex(idx_supp)
            
            self.txt_ref.setText(header['Credit_Note_Ref'])
            if header.get('Credit_Date'):
                self.date_edit.setDate(QDate.fromString(str(header['Credit_Date']), "yyyy-MM-dd"))
            
            idx_type = self.combo_type.findData(header['Type'])
            if idx_type >= 0: self.combo_type.setCurrentIndex(idx_type)

            if self.linked_br_id:
                br_data = self.manager.reception.get_reception_with_batches_by_id(self.linked_br_id)
                if br_data:
                    self.apply_reception_scope(br_data)
                else:
                    reception_info = self.manager.reception.get_reception_by_id(self.linked_br_id)
                    if reception_info:
                        br_ref = reception_info.get('Supplier_Invoice_Ref') or reception_info.get('Supplier_BL_Ref')
                        self.txt_search_br.setText(br_ref)

            for item in details:
                row = self.table.rowCount()
                self.table.insertRow(row)
                
                item_id = QTableWidgetItem(str(item['Product_ID']))
                item_id.setData(Qt.UserRole, item) 
                
                self.table.setItem(row, 0, item_id)
                self.table.setItem(row, 1, QTableWidgetItem(str(item['Product_Name'])))
                self.table.setItem(row, 2, QTableWidgetItem(item.get('Lot_Number') or "---"))
                self.table.setItem(row, 3, QTableWidgetItem(str(item.get('Expiry_Date')) if item.get('Expiry_Date') else "---"))
                
                item_qty = QTableWidgetItem(format_quantity(item['Qty_Returned']))
                item_qty.setData(Qt.UserRole, item['Qty_Returned'])
                item_qty.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 4, item_qty)
                
                item_price = QTableWidgetItem(format_money(item['Unit_Price']))
                item_price.setData(Qt.UserRole, item['Unit_Price'])
                item_price.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 5, item_price)
                
                item_total = QTableWidgetItem(format_money(item['Line_Total']))
                item_total.setData(Qt.UserRole, item['Line_Total'])
                item_total.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, 6, item_total)
                
                btn_del = QPushButton("✖")
                btn_del.setStyleSheet("color: red; border: none; font-weight: bold;")
                btn_del.clicked.connect(lambda checked=False, b=btn_del: self.remove_line(self.row_for_delete_button(b)))
                self.table.setCellWidget(row, 7, btn_del)

            self.calculate_total()
            
            # قفل الرأس فور التحميل لمنع التعديل إلا بالضغط على Modifier
            self.set_header_enabled(False)

        except Exception as e:
            logging.error(f"Load Edit Error: {e}")
            QMessageBox.critical(self, tr("common.error"), str(e))

    def cancel_edit_mode(self):
        self.current_edit_id = None
        self._save_btn_mode = "create_no_space"
        self.btn_save.setText(tr("procurement.avoir.form.btn_save_no_space"))
        self.btn_save.setStyleSheet("background-color: #2980b9; color: white; padding: 10px 20px; font-weight: bold;")
        self.btn_cancel_edit.hide()

    def build_header_data(self):
        supplier_id = self.combo_supplier.currentData()
        ref = self.txt_ref.text().strip()

        if not supplier_id or not ref:
            QMessageBox.warning(self, tr("procurement.avoir.form.msg_missing_title"), tr("procurement.avoir.form.msg_missing_header_fields"))
            return None

        total_ttc = float(self.current_total) if hasattr(self, 'current_total') and self.current_total is not None else float(_to_decimal(self.lbl_total.text()))
        return {
            'Supplier_ID': supplier_id,
            'Credit_Note_Ref': ref,
            'Credit_Date': self.date_edit.date().toString("yyyy-MM-dd"),
            'Type': self.combo_type.currentData(),
            'Total_Amount_TTC': total_ttc,
            'Total_Amount_HT': total_ttc,
            'Total_TVA': 0,
            'Notes': tr("procurement.avoir.form.default_note"),
            'BR_ID': self.linked_br_id
        }

    def build_items_data(self):
        items = []
        for r in range(self.table.rowCount()):
            exp_str = self.table.item(r, 3).text()
            expiry_val = exp_str if exp_str != "---" and exp_str != "None" else None

            item_data = self.table.item(r, 0).data(Qt.UserRole)
            batch_id = item_data.get('Batch_ID') if item_data else None

            qty_item = self.table.item(r, 4)
            raw_qty = qty_item.data(Qt.UserRole) if qty_item else None
            qty_val = float(raw_qty) if raw_qty is not None else float(_to_decimal(qty_item.text() if qty_item else 0))

            price_item = self.table.item(r, 5)
            raw_price = price_item.data(Qt.UserRole) if price_item else None
            price_val = float(raw_price) if raw_price is not None else float(_to_decimal(price_item.text() if price_item else 0))

            items.append({
                'Product_ID': int(self.table.item(r, 0).text()),
                'Batch_ID': batch_id,
                'Lot_Number': self.table.item(r, 2).text(),
                'Expiry_Date': expiry_val,
                'Qty_Returned': qty_val,
                'Unit_Price': price_val
            })
        return items

    def mark_credit_note_saved(self, credit_note_id):
        self.current_edit_id = credit_note_id
        self._save_btn_mode = "update"
        self.btn_save.setText(tr("procurement.avoir.form.btn_update"))
        self.btn_save.setStyleSheet("background-color: #d35400; color: white; padding: 10px 20px; font-weight: bold;")
        self.btn_save.hide()
        self.btn_cancel_edit.hide()

    def save_header_only(self, show_message=True):
        header_data = self.build_header_data()
        if not header_data:
            return False

        try:
            user_id = self.get_current_user_id()
            if self.current_edit_id:
                success, msg = self.manager.credit_notes.update_credit_note(
                    self.current_edit_id, header_data, self.build_items_data(), user_id=user_id
                )
                credit_note_id = self.current_edit_id
            else:
                success, msg, credit_note_id = self.manager.credit_notes.create_credit_note_header(
                    header_data, user_id=user_id
                )

            if success:
                if credit_note_id:
                    self.mark_credit_note_saved(credit_note_id)
                self.set_header_enabled(False)
                if show_message:
                    QMessageBox.information(self, tr("procurement.avoir.form.msg_success_title_ascii"), tr("procurement.avoir.form.msg_header_saved"))
                return True

            QMessageBox.critical(self, tr("common.error"), tr("procurement.avoir.form.msg_fail_ascii", msg=msg))
            return False

        except Exception as e:
            logging.error(f"Header Save Error: {e}")
            QMessageBox.critical(self, tr("common.error"), str(e))
            return False

    def ensure_credit_note_header_saved(self):
        if self.current_edit_id:
            return True
        return self.save_header_only(show_message=False)

    def reload_current_credit_note(self):
        if self.current_edit_id:
            credit_note_id = self.current_edit_id
            self.load_for_edit(credit_note_id)

    def persist_current_credit_note(self):
        if not self.current_edit_id:
            return self.save_header_only(show_message=False)

        header_data = self.build_header_data()
        if not header_data:
            self.reload_current_credit_note()
            return False

        try:
            user_id = self.get_current_user_id()
            success, msg = self.manager.credit_notes.update_credit_note(
                self.current_edit_id, header_data, self.build_items_data(), user_id=user_id
            )
            if success:
                return True

            QMessageBox.critical(self, tr("common.error"), tr("procurement.avoir.form.msg_fail_ascii", msg=msg))
            self.reload_current_credit_note()
            return False
        except Exception as e:
            logging.error(f"Immediate Avoir Save Error: {e}")
            QMessageBox.critical(self, tr("common.error"), str(e))
            self.reload_current_credit_note()
            return False

    def save_credit_note(self):
        header_data = self.build_header_data()
        if not header_data:
            return

        items = self.build_items_data()

        try:
            user_id = self.get_current_user_id()
            if self.current_edit_id:
                success, msg = self.manager.credit_notes.update_credit_note(
                    self.current_edit_id, header_data, items, user_id=user_id
                )
            else:
                success, msg = self.manager.credit_notes.create_credit_note(
                    header_data, items, user_id=user_id
                )

            if success:
                QMessageBox.information(self, tr("procurement.avoir.form.msg_success_title_ascii"), tr("procurement.avoir.form.msg_saved_ok"))
                self.saved_successfully.emit()
                self.reset_form()
            else:
                QMessageBox.critical(self, tr("common.error"), tr("procurement.avoir.form.msg_fail_ascii", msg=msg))

        except Exception as e:
            logging.error(f"Save Error: {e}")
            QMessageBox.critical(self, tr("common.error"), str(e))

    def set_header_enabled(self, enabled: bool):
        """قفل أو فتح حقول رأس الصفحة وتغيير شكل الزر"""
        self.combo_supplier.setEnabled(enabled)
        self.txt_search_br.setEnabled(enabled)
        self.btn_search_br.setEnabled(enabled)
        self.txt_ref.setEnabled(enabled)
        self.date_edit.setEnabled(enabled)
        self.combo_type.setEnabled(enabled)
        self._header_locked = not enabled
        
        if enabled:
            self.btn_validate_header.setText(tr("procurement.avoir.form.btn_validate_header"))
            self.btn_validate_header.setStyleSheet(PRIMARY_CTA_QSS)
        else:
            self.btn_validate_header.setText(tr("procurement.avoir.form.btn_edit_header"))
            self.btn_validate_header.setStyleSheet(AMBER_OUTLINE_QSS)
    def handle_header_click(self):
        """تبديل حالة الرأس بين التعديل والتأكيد"""
        if self._header_locked:
            # إذا ضغط على Modifier، نفتح الحقول
            self.set_header_enabled(True)
            self.txt_ref.setFocus()
        else:
            # إذا ضغط على Valider، نتحقق من البيانات ثم نقفلها
            if not self.txt_ref.text().strip():
                QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.avoir.form.msg_fill_ref"))
                return
            
            self.save_header_only()
