"""
reception_dialog_ui.py
----------------------
Mixin يحتوي على دوال بناء الواجهة:
  - create_widgets()
  - init_ui()
"""
import qtawesome as qta
from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QDateEdit,
    QTreeWidget, QTreeWidgetItem, QSpinBox, QPushButton,
    QFrame, QHeaderView, QCheckBox, QCompleter, QAbstractItemView,
    QDoubleSpinBox, QTableWidget, QWidget, QSizePolicy
)
from PySide6.QtCore import Qt, QDate, QLocale
from PySide6.QtGui import QFont, QPixmap, QPainter, QBrush, QPen, QColor, QIcon

from .auto_select_widgets import AutoSelectLineEdit, AutoSelectSpinBox, AutoSelectDoubleSpinBox
from ..location_tree_combo import LocationTreeComboBox
from ui.widgets.flow_layout import FlowLayout
from ui.theme_tokens import (
    BRAND_TEAL, SUBTLE_BG, CARD_BG, BORDER_HAIRLINE, TEXT_PRIMARY, TEXT_MUTED,
    STATUS_INFO, CLEAN_TABLE_QSS, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, AMBER_OUTLINE_QSS,
    SECONDARY_OUTLINE_QSS, set_enabled_with_reason,
)
from i18n import get_translator, is_rtl, tr


class ReceptionDialogUIMixin:
    """Mixin يُضاف إلى ReceptionDialog لبناء الواجهة فقط."""

    def create_widgets(self):
        self.invoice_ref = AutoSelectLineEdit()
        self.invoice_ref.setMinimumWidth(135)
        self.bl_ref = AutoSelectLineEdit()
        self.bl_ref.setMinimumWidth(135)

        self.btn_validate_ref = QPushButton()
        self.btn_validate_ref.setIcon(qta.icon('fa5s.check-circle', color='white'))
        self.btn_validate_ref.setCursor(Qt.PointingHandCursor)
        self.btn_validate_ref.setMinimumHeight(34)
        self.btn_validate_ref.setStyleSheet(PRIMARY_CTA_QSS)

        self.btn_unlock_header = QPushButton("")
        self.btn_unlock_header.setIcon(qta.icon('fa5s.pen', color='#B45309'))
        self.btn_unlock_header.setCursor(Qt.PointingHandCursor)
        self.btn_unlock_header.setVisible(False)
        self.btn_unlock_header.setFixedSize(32, 32)
        self.btn_unlock_header.setStyleSheet(AMBER_OUTLINE_QSS)

        self.reception_date = QDateEdit(QDate.currentDate())
        self.reception_date.setCalendarPopup(True)
        self.reception_date.setDisplayFormat("yyyy-MM-dd")
        self.reception_date.setMinimumWidth(128)

        self.cb_supplier = QComboBox()
        self.cb_supplier.setEditable(True)
        self.cb_supplier.setInsertPolicy(QComboBox.NoInsert)
        self.cb_supplier.setMinimumWidth(220)
        sup_completer = self.cb_supplier.completer()
        sup_completer.setFilterMode(Qt.MatchContains)
        sup_completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.cb_supplier.addItem(tr("procurement.reception_dialog.choose_supplier"), None)
        suppliers_list = []
        sup_mgr = getattr(self.manager, 'suppliers', None)
        if not sup_mgr and self.parent() and hasattr(self.parent(), 'manager'):
            sup_mgr = getattr(self.parent().manager, 'suppliers', None)
        if sup_mgr and hasattr(sup_mgr, 'get_all_suppliers'):
            try:
                suppliers_list = sup_mgr.get_all_suppliers() or []
            except Exception:
                suppliers_list = []
        for s in suppliers_list:
            s_id = s.get('Supplier_ID')
            s_name = s.get('Supplier_Name')
            if s_id is not None and s_name:
                self.cb_supplier.addItem(s_name, s_id)
        init_sup_id = self.po_data.get('Supplier_ID')
        init_sup_name = self.po_data.get('Supplier_Name')
        if init_sup_id is not None:
            idx_sup = self.cb_supplier.findData(init_sup_id)
            if idx_sup < 0 and init_sup_name:
                self.cb_supplier.addItem(init_sup_name, init_sup_id)
                idx_sup = self.cb_supplier.findData(init_sup_id)
            if idx_sup >= 0:
                self.cb_supplier.setCurrentIndex(idx_sup)
        self.cb_supplier.setVisible(not bool(self.po_data.get('PO_ID')))

        self.cb_product = QComboBox()
        self.cb_product.setEditable(True)
        self.cb_product.setInsertPolicy(QComboBox.NoInsert)
        self.cb_product.setMinimumWidth(260)
        completer = self.cb_product.completer()
        completer.setFilterMode(Qt.MatchContains)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        completer.popup().setMinimumWidth(420)

        all_products = []
        if hasattr(self, 'manager') and hasattr(self.manager, 'products'):
            try:
                all_products = self.manager.products.get_all_products()
            except Exception:
                pass
        elif hasattr(self, 'manager') and hasattr(self.manager, 'db'):
            try:
                from database.product_manager import ProductManager
                all_products = ProductManager(self.manager.db).get_all_products()
            except Exception:
                pass
        if not all_products:
            tab_parent = self.parent()
            if tab_parent and hasattr(tab_parent, 'manager'):
                if hasattr(tab_parent.manager, 'products'):
                    all_products = tab_parent.manager.products.get_all_products()
                elif hasattr(tab_parent.manager, 'db'):
                    try:
                        from database.product_manager import ProductManager
                        all_products = ProductManager(tab_parent.manager.db).get_all_products()
                    except Exception:
                        pass

        self.cb_product.addItem("", None)
        for p in all_products:
            if str(p.get('Split_Role') or '').upper() == 'EXT' and p.get('Split_Partner_ID'):
                continue
            display_name = str(p.get('Split_Base_Name') or p.get('Product_Name') or '').strip()
            brand = p.get('Manuf_Name') or "---"
            ref = p.get('All_Refs') or p.get('Primary_Ref') or p.get('Manuf_Cat_No') or p.get('Reference') or p.get('Product_Code') or p.get('Barcode') or "---"
            bc = str(p.get('Barcode') or '').strip()
            partner_bc = str(p.get('Split_Partner_Barcode') or '').strip()
            bc_part = f"  |  {bc}" if (bc and bc != str(ref)) else ""
            if partner_bc and partner_bc != bc:
                bc_part += f" / {partner_bc}"
            item_payload = dict(p)
            item_payload['Product_Name'] = display_name
            self.cb_product.addItem(
                f"{display_name}  |  {tr('procurement.reception_dialog.product_ref_prefix')}: {ref}{bc_part}  ({brand})",
                item_payload,
            )

        self.inp_qty = AutoSelectSpinBox()
        self.inp_qty.setRange(0, 999999)
        self.inp_qty.setMinimumWidth(90)
        self.inp_lot = AutoSelectLineEdit()
        self.inp_lot.setVisible(False)
        self.inp_expiry = QDateEdit(QDate.currentDate().addYears(2))
        self.inp_expiry.setVisible(False)
        self.cb_location = LocationTreeComboBox(self.location_manager)

        self.inp_price = AutoSelectDoubleSpinBox()
        self.inp_price.setRange(0, 99999999.99)
        self.inp_price.setDecimals(2)
        self.inp_price.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.inp_price.setLocale(QLocale.c())
        self.inp_price.setGroupSeparatorShown(True)
        
        self.inp_price_ttc = AutoSelectDoubleSpinBox()
        self.inp_price_ttc.setRange(0, 99999999.99)
        self.inp_price_ttc.setDecimals(2)
        self.inp_price_ttc.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.inp_price_ttc.setLocale(QLocale.c())
        self.inp_price_ttc.setGroupSeparatorShown(True)

        self.inp_sell_price = AutoSelectDoubleSpinBox()
        self.inp_sell_price.setRange(0, 99999999.99)
        self.inp_sell_price.setDecimals(2)
        self.inp_sell_price.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.inp_sell_price.setLocale(QLocale.c())
        self.inp_sell_price.setGroupSeparatorShown(True)
        self.inp_sell_price.setMinimumWidth(115)

        self.inp_remise = AutoSelectDoubleSpinBox()
        self.inp_remise.setRange(0, 99999999.99)
        self.inp_remise.setDecimals(2)
        self.inp_remise.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.inp_remise.setLocale(QLocale.c())
        self.inp_remise.setGroupSeparatorShown(True)

        self.cb_remise_type = QComboBox()
        self.cb_remise_type.addItems(["%", "DZD"])

        self.inp_bon_remise = QDoubleSpinBox()
        self.inp_bon_remise.setRange(0, 999999999)
        self.inp_bon_remise.setDecimals(2)
        self.inp_bon_remise.setMinimumWidth(95)
        self.cb_bon_remise_type = QComboBox()
        self.cb_bon_remise_type.addItems(["%", "DZD"])
        self.cb_bon_remise_type.setMinimumWidth(82)

        self.chk_tva = QCheckBox()
        self.chk_tva.setChecked(False)
        self.chk_tva.setVisible(False)
        self.inp_observation = AutoSelectLineEdit()
        self.lbl_item_ttc = QLabel()
        self.lbl_conversion_logic = QLabel("")

        self.btn_add    = QPushButton(qta.icon('fa5s.plus',      color='white'), "")
        self.btn_modify = QPushButton(qta.icon('fa5s.edit',      color='white'), "")
        self.btn_delete = QPushButton(qta.icon('fa5s.trash-alt', color='white'), "")
        self.btn_print  = QPushButton(qta.icon('fa5s.print',     color='white'), "")

        self.btn_print_all = QPushButton(qta.icon('fa5s.copy', color=BRAND_TEAL), "")
        self.btn_print_all.setMinimumHeight(34)
        self.btn_print_all.setStyleSheet(SECONDARY_OUTLINE_QSS)

        # إعداد الجدول
        self.table_items = QTableWidget()
        self.table_items.setStyleSheet(CLEAN_TABLE_QSS) 
        self.table_items.setColumnCount(16)
        self.table_items.setMinimumHeight(210)
        self.table_items.verticalHeader().setVisible(False)
        self.table_items.verticalHeader().setDefaultSectionSize(34)
        
        headers = get_translator().t("procurement.reception_dialog.headers")
        if isinstance(headers, list) and len(headers) == 16:
            self.table_items.setHorizontalHeaderLabels(headers)
        else:
            self.table_items.setHorizontalHeaderLabels([
                "Produit", "Couleur", "Code", "Unité", "Qté", "Lot", "Date Exp",
                "Stock", "Prix U", "Remise", "Prix HT", "TVA (DA)",
                "P.U TTC", "Total TTC", "Meta", "Prix Vente"
            ])
        
        self.table_items.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_items.setAlternatingRowColors(True)
        # Keep lines in DB insertion order (Batch_ID ASC) so adding/editing/deleting never shifts rows.
        self.table_items.setSortingEnabled(False)
        
        # --- الإصلاح هنا: استخدام horizontalHeader() بدلاً من header() ---
        h_header = self.table_items.horizontalHeader()
        h_header.setSectionResizeMode(QHeaderView.ResizeToContents)
        h_header.setSectionResizeMode(0, QHeaderView.Stretch) # تمديد عمود اسم المنتج
        
        self.table_items.setColumnHidden(5, True)   # Masquer Lot (non requis)
        self.table_items.setColumnHidden(6, True)   # Masquer Date Exp (non requise)
        self.table_items.setColumnHidden(11, True)  # Masquer TVA (non requise)
        self.table_items.setColumnHidden(12, True)  # Masquer P.U TTC redondant
        self.table_items.setColumnHidden(14, True)  # إخفاء عمود Meta

        self.lbl_total_ht     = QLabel("0,00 DA")
        self.lbl_total_remise = QLabel("0,00 DA")
        self.lbl_total_tva    = QLabel("0,00 DA")
        self.lbl_total_tva.setVisible(False)
        self.lbl_total_ttc    = QLabel("0,00 DA")
        self.lbl_conversion_logic.setStyleSheet(
            "color: #7f8c8d; font-style: italic; font-size: 12px;"
        )

    def init_ui(self):
        main_layout = QVBoxLayout(self.form_widget)
        main_layout.setContentsMargins(10, 5, 10, 5)
        main_layout.setSpacing(8)

        is_direct_bl = not bool(self.po_data.get('PO_ID'))
        self._header_border_color = BRAND_TEAL if is_direct_bl else STATUS_INFO
        self.header_info = QLabel()
        main_layout.addWidget(self.header_info)

        def _pair(lbl, *widgets):
            wrap = QWidget()
            wrap.setStyleSheet("background: transparent;")
            hl = QHBoxLayout(wrap)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(6)
            hl.addWidget(lbl)
            for w in widgets:
                hl.addWidget(w)
            return wrap

        top_layout = FlowLayout(margin=0, h_spacing=10, v_spacing=6)
        self.lbl_hdr_supplier = QLabel()
        if is_direct_bl:
            top_layout.addWidget(_pair(self.lbl_hdr_supplier, self.cb_supplier))
        self.lbl_hdr_date = QLabel()
        self.lbl_hdr_invoice = QLabel()
        self.lbl_hdr_bl = QLabel()
        self.invoice_ref.setMinimumWidth(145)
        self.bl_ref.setMinimumWidth(145)
        top_layout.addWidget(_pair(self.lbl_hdr_date, self.reception_date))
        top_layout.addWidget(_pair(self.lbl_hdr_invoice, self.invoice_ref))
        top_layout.addWidget(_pair(self.lbl_hdr_bl, self.bl_ref))
        hdr_btns = QWidget()
        hdr_btns.setStyleSheet("background: transparent;")
        hb_lay = QHBoxLayout(hdr_btns)
        hb_lay.setContentsMargins(0, 0, 0, 0)
        hb_lay.setSpacing(6)
        hb_lay.addWidget(self.btn_validate_ref)
        hb_lay.addWidget(self.btn_unlock_header)
        top_layout.addWidget(hdr_btns)
        main_layout.addLayout(top_layout)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        main_layout.addWidget(line)

        entry_layout = QVBoxLayout()
        entry_layout.setSpacing(5)

        self.lbl_row_product = QLabel()
        self.lbl_row_qty = QLabel()

        row1 = QHBoxLayout()
        row1.addWidget(self.lbl_row_product)
        row1.addWidget(self.cb_product, 4)
        row1.addWidget(self.lbl_row_qty)
        row1.addWidget(self.inp_qty, 1)
        entry_layout.addLayout(row1)

        self.lbl_row_stock = QLabel()
        self.lbl_row_price = QLabel()
        self.lbl_row_sell_price = QLabel()
        self.lbl_row_remise = QLabel()
        self.lbl_row_reclamation = QLabel()

        row2 = FlowLayout(margin=0, h_spacing=10, v_spacing=6)
        self.cb_location.setMinimumWidth(140)
        self.inp_price.setMinimumWidth(105)
        self.inp_remise.setMinimumWidth(80)
        self.inp_observation.setMinimumWidth(160)
        self.inp_observation.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        row2.addWidget(_pair(self.lbl_row_stock, self.cb_location))
        row2.addWidget(_pair(self.lbl_row_price, self.inp_price))
        row2.addWidget(_pair(self.lbl_row_sell_price, self.inp_sell_price))
        row2.addWidget(_pair(self.lbl_row_remise, self.inp_remise, self.cb_remise_type))
        row2.addWidget(self.lbl_item_ttc)
        row2.addWidget(_pair(self.lbl_row_reclamation, self.inp_observation))
        entry_layout.addLayout(row2)

        entry_layout.addWidget(self.lbl_conversion_logic)
        main_layout.addLayout(entry_layout)

        fin_layout = FlowLayout(margin=0, h_spacing=12, v_spacing=6)
        self.lbl_fin_ht = QLabel()
        self.lbl_fin_bon_remise = QLabel()
        self.lbl_fin_total_remise = QLabel()
        self.lbl_fin_net = QLabel()
        self.lbl_total_ttc.setStyleSheet("font-weight: bold; color: #007572;")
        fin_layout.addWidget(_pair(self.lbl_fin_ht, self.lbl_total_ht))
        fin_layout.addWidget(_pair(self.lbl_fin_bon_remise, self.inp_bon_remise, self.cb_bon_remise_type))
        fin_layout.addWidget(_pair(self.lbl_fin_total_remise, self.lbl_total_remise))
        fin_layout.addWidget(_pair(self.lbl_fin_net, self.lbl_total_ttc))
        main_layout.addLayout(fin_layout)

        actions_layout = FlowLayout(margin=0, h_spacing=8, v_spacing=6)
        actions_layout.addWidget(self.btn_add)
        actions_layout.addWidget(self.btn_modify)
        actions_layout.addWidget(self.btn_delete)
        actions_layout.addWidget(self.btn_print)
        actions_layout.addWidget(self.btn_print_all)
        main_layout.addLayout(actions_layout)

        main_layout.addWidget(self.table_items, 1)
        
        self.table_items.horizontalHeader().setSortIndicator(2, Qt.DescendingOrder)

    def retranslate_ui(self):
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        po_id = self.po_data.get('PO_ID')
        sup_name = self.po_data.get('Supplier_Name') or tr("procurement.reception_dialog.default_supplier")
        if po_id:
            self.setWindowTitle(tr("procurement.reception_dialog.title_po", po_id=po_id, supplier=sup_name))
            header_text = tr("procurement.reception_dialog.header_po_mode", supplier=self.po_data.get('Supplier_Name', 'N/A'), po_id=po_id or 'N/A')
        else:
            self.setWindowTitle(tr("procurement.reception_dialog.title_direct", supplier=sup_name))
            header_text = tr("procurement.reception_dialog.header_direct_mode")

        side_border = "border-right" if rtl else "border-left"
        self.header_info.setText(header_text)
        self.header_info.setStyleSheet(
            f"font-size: 13.5px; color: {TEXT_PRIMARY}; background: {SUBTLE_BG}; "
            f"border: 1px solid {BORDER_HAIRLINE}; padding: 8px 12px; border-radius: 6px; "
            f"{side_border}: 3px solid {self._header_border_color};"
        )

        self.invoice_ref.setPlaceholderText(tr("procurement.reception_dialog.invoice_placeholder"))
        self.bl_ref.setPlaceholderText(tr("procurement.reception_dialog.bl_placeholder"))
        self.btn_unlock_header.setToolTip(tr("procurement.reception_dialog.btn_unlock_tip"))

        header_state = getattr(self, "_header_state", "initial")
        if header_state == "unlocked_edit":
            self.btn_validate_ref.setText(tr("procurement.reception_dialog.btn_save_header"))
            self.btn_validate_ref.setToolTip(tr("procurement.reception_dialog.btn_save_header_tip"))
        elif header_state == "validated_loaded":
            self.btn_validate_ref.setText(tr("procurement.reception_dialog.btn_validated"))
            self.btn_validate_ref.setToolTip(tr("procurement.reception_dialog.btn_validated_loaded_tip"))
        elif header_state == "validated":
            self.btn_validate_ref.setText(tr("procurement.reception_dialog.btn_validated"))
            self.btn_validate_ref.setToolTip(tr("procurement.reception_dialog.btn_validated_tip"))
        else:
            self.btn_validate_ref.setText(
                str(tr("procurement.reception_dialog.btn_validate_lock")).replace("&", "&&")
            )
            self.btn_validate_ref.setToolTip(tr("procurement.reception_dialog.btn_validate_lock_tip"))

        if self.cb_supplier.count() > 0 and self.cb_supplier.itemData(0) is None:
            self.cb_supplier.setItemText(0, tr("procurement.reception_dialog.choose_supplier"))
        if not self.cb_supplier.isEnabled() and header_state == "validated_loaded":
            self.cb_supplier.setToolTip(tr("procurement.reception_dialog.supplier_locked_existing_tip"))
        elif not self.cb_supplier.isEnabled() and header_state == "validated":
            self.cb_supplier.setToolTip(tr("procurement.reception_dialog.supplier_locked_tip"))

        self.inp_lot.setPlaceholderText(tr("procurement.reception_dialog.lot_placeholder"))
        self.inp_bon_remise.setToolTip(tr("procurement.reception_dialog.bon_discount_tip"))
        self.chk_tva.setText(tr("procurement.reception_dialog.chk_tva"))

        self.lbl_hdr_supplier.setText(tr("procurement.reception_dialog.lbl_supplier"))
        self.lbl_hdr_date.setText(tr("procurement.reception_dialog.lbl_date"))
        self.lbl_hdr_invoice.setText(tr("procurement.reception_dialog.lbl_invoice"))
        self.lbl_hdr_bl.setText(tr("procurement.reception_dialog.lbl_bl"))

        self.lbl_row_product.setText(tr("procurement.reception_dialog.lbl_product"))
        self.lbl_row_qty.setText(tr("procurement.reception_dialog.lbl_qty"))
        self.lbl_row_stock.setText(tr("procurement.reception_dialog.lbl_stock"))
        self.lbl_row_price.setText(tr("procurement.reception_dialog.lbl_unit_price"))
        self.lbl_row_sell_price.setText(tr("procurement.reception_dialog.lbl_sell_price"))
        self.lbl_row_remise.setText(tr("procurement.reception_dialog.lbl_discount"))
        self.lbl_row_reclamation.setText(tr("procurement.reception_dialog.lbl_reclamation"))

        self.lbl_fin_ht.setText(tr("procurement.reception_dialog.lbl_total_ht"))
        self.lbl_fin_bon_remise.setText(tr("procurement.reception_dialog.lbl_bon_discount"))
        self.lbl_fin_total_remise.setText(tr("procurement.reception_dialog.lbl_total_discount"))
        self.lbl_fin_net.setText(tr("procurement.reception_dialog.lbl_total_net"))

        if getattr(self, "current_editing_row", -1) != -1:
            self.btn_add.setText(tr("procurement.reception_dialog.btn_save_edit"))
        else:
            self.btn_add.setText(tr("procurement.reception_dialog.btn_add"))
        self.btn_modify.setText(tr("procurement.reception_dialog.btn_modify"))
        self.btn_delete.setText(tr("procurement.reception_dialog.btn_delete"))
        self.btn_print.setText(tr("procurement.reception_dialog.btn_print"))
        self.btn_print_all.setText(tr("procurement.reception_dialog.btn_print_all"))
        self.btn_print_all.setToolTip(tr("procurement.reception_dialog.btn_print_all_tip"))

        headers = get_translator().t("procurement.reception_dialog.headers")
        if isinstance(headers, list) and len(headers) == 16:
            self.table_items.setHorizontalHeaderLabels(headers)
        elif isinstance(headers, list) and len(headers) == 15:
            self.table_items.setHorizontalHeaderLabels(headers + [tr("procurement.reception_dialog.col_sell_price")])
        else:
            self.table_items.setHorizontalHeaderLabels([
                "Produit", "Couleur", "Code", "Unité", "Qté", "Lot", "Date Exp",
                "Stock", "Prix U", "Remise", "Prix HT", "TVA (DA)",
                "P.U TTC", "Total TTC", "Meta", tr("procurement.reception_dialog.col_sell_price")
            ])

        if hasattr(self, 'calculate_live_item_ttc'):
            self.calculate_live_item_ttc()