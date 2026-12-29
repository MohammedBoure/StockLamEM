# -*- coding: utf-8 -*-
"""UI mixin for PurchaseOrderDialog."""

from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QGroupBox, QLineEdit, QComboBox, QDialogButtonBox, QDateEdit,
    QTableWidget, QTableWidgetItem, QWidget, QLabel, QSpinBox, QPushButton, QHeaderView,
    QCompleter, QGridLayout, QSizePolicy,
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor
from ui.formatting import format_money
from ui.theme_tokens import (
    BRAND_TEAL, CARD_BG, SUBTLE_BG, BORDER_HAIRLINE, TEXT_MUTED, CLEAN_TABLE_QSS,
    PRIMARY_CTA_QSS, AMBER_OUTLINE_QSS, DANGER_OUTLINE_QSS, SLATE_OUTLINE_QSS,
    set_enabled_with_reason,
)
from i18n import get_translator, is_rtl, tr

class PurchaseOrderUiMixin:
    """UI construction, retranslation, line row rendering, and read-only state helpers."""

    def init_ui(self):
        if hasattr(self, "scroll_area") and self.scroll_area is not None:
            self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        h_layout = QHBoxLayout(self.form_widget)
        h_layout.setSpacing(12)
        h_layout.setContentsMargins(10, 10, 10, 10)

        left_widget = QWidget()
        main_layout = QVBoxLayout(left_widget)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.addWidget(left_widget, 1)

        # === 1. Informations Générales (En-tête) ===
        self.top_section = QGroupBox()
        self.top_section.setObjectName("PODialogHeaderGroup")
        top_grid = QGridLayout(self.top_section)
        top_grid.setContentsMargins(14, 16, 14, 12)
        top_grid.setHorizontalSpacing(14)
        top_grid.setVerticalSpacing(10)
        top_grid.setColumnStretch(0, 0)
        top_grid.setColumnStretch(1, 1)
        top_grid.setColumnStretch(2, 0)
        top_grid.setColumnStretch(3, 1)

        # السطر الأول: Fournisseur + Notes
        self.lbl_supplier_hdr = QLabel()
        self.lbl_supplier_hdr.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        top_grid.addWidget(self.lbl_supplier_hdr, 0, 0)
        self.supplier_combo = QComboBox()
        self.supplier_combo.setMinimumHeight(36)
        self.supplier_combo.setMinimumWidth(150)
        self.supplier_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        for s in self.suppliers:
            self.supplier_combo.addItem(s['Supplier_Name'], s['Supplier_ID'])
        top_grid.addWidget(self.supplier_combo, 0, 1)

        self.lbl_notes_hdr = QLabel()
        self.lbl_notes_hdr.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        top_grid.addWidget(self.lbl_notes_hdr, 0, 2)
        self.notes_input = QLineEdit()
        self.notes_input.setMinimumHeight(36)
        self.notes_input.setMinimumWidth(150)
        self.notes_input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        top_grid.addWidget(self.notes_input, 0, 3)

        # السطر الثاني: التواريخ
        self.lbl_order_date_hdr = QLabel()
        self.lbl_order_date_hdr.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        top_grid.addWidget(self.lbl_order_date_hdr, 1, 0)
        self.order_date = QDateEdit(QDate.currentDate())
        self.order_date.setCalendarPopup(True)
        self.order_date.setMinimumHeight(36)
        self.order_date.setMinimumWidth(135)
        self.order_date.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        top_grid.addWidget(self.order_date, 1, 1)

        self.lbl_delivery_date_hdr = QLabel()
        self.lbl_delivery_date_hdr.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        top_grid.addWidget(self.lbl_delivery_date_hdr, 1, 2)
        self.delivery_date = QDateEdit(QDate.currentDate().addDays(7))
        self.delivery_date.setCalendarPopup(True)
        self.delivery_date.setMinimumHeight(36)
        self.delivery_date.setMinimumWidth(135)
        self.delivery_date.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        top_grid.addWidget(self.delivery_date, 1, 3)

        # السطر الثالث: أزرار التحكم في الرأس (Validation / Unlock)
        btn_layout = QHBoxLayout()
        btn_layout.setContentsMargins(0, 4, 0, 0)
        btn_layout.setSpacing(8)

        self.btn_validate_header = QPushButton()
        self.btn_validate_header.setCursor(Qt.PointingHandCursor)
        self.btn_validate_header.setMinimumHeight(36)
        self.btn_validate_header.setMinimumWidth(130)
        self.btn_validate_header.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_validate_header.clicked.connect(self.validate_header)

        self.btn_unlock_header = QPushButton()
        self.btn_unlock_header.setCursor(Qt.PointingHandCursor)
        self.btn_unlock_header.setMinimumHeight(36)
        self.btn_unlock_header.setMinimumWidth(130)
        self.btn_unlock_header.setStyleSheet(AMBER_OUTLINE_QSS)
        self.btn_unlock_header.setVisible(False)
        self.btn_unlock_header.clicked.connect(self.unlock_header)

        btn_layout.addWidget(self.btn_validate_header)
        btn_layout.addWidget(self.btn_unlock_header)
        btn_layout.addStretch()

        top_grid.addLayout(btn_layout, 2, 0, 1, 4)

        main_layout.addWidget(self.top_section, stretch=0)

        # === 2. Section Ajout / Modification (2 rangées pour éviter tout débordement) ===
        self.add_group = QGroupBox()
        self.add_group.setObjectName("PODialogAddGroup")
        add_layout = QVBoxLayout(self.add_group)
        add_layout.setContentsMargins(14, 16, 14, 12)
        add_layout.setSpacing(10)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self.lbl_prod = QLabel()
        self.lbl_prod.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        row1.addWidget(self.lbl_prod)
        self.product_search = QLineEdit()
        self.product_search.setMinimumHeight(36)
        self.product_search.setMinimumWidth(140)
        self.product_search.returnPressed.connect(self.handle_enter_pressed)
        row1.addWidget(self.product_search, stretch=4)

        self.lbl_unit = QLabel()
        self.lbl_unit.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        row1.addWidget(self.lbl_unit)
        self.unit_combo = QComboBox()
        self.unit_combo.setMinimumHeight(36)
        self.unit_combo.setFixedWidth(95)
        set_enabled_with_reason(self.unit_combo, False, tr("procurement.po_dialog.unit_disabled_reason"))
        row1.addWidget(self.unit_combo)

        self.lbl_qty = QLabel()
        self.lbl_qty.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        row1.addWidget(self.lbl_qty)
        self.qty_spin = QSpinBox()
        self.qty_spin.setRange(1, 99999)
        self.qty_spin.setMinimumHeight(36)
        self.qty_spin.setFixedWidth(75)
        row1.addWidget(self.qty_spin)

        self.lbl_item_note = QLabel()
        self.lbl_item_note.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        row1.addWidget(self.lbl_item_note)
        self.item_note_input = QLineEdit()
        self.item_note_input.setMinimumHeight(36)
        self.item_note_input.setMinimumWidth(95)
        row1.addWidget(self.item_note_input, stretch=2)
        add_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.btn_show_alerts = QPushButton()
        self.btn_show_alerts.setCursor(Qt.PointingHandCursor)
        self.btn_show_alerts.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_show_alerts.setMinimumHeight(36)
        self.btn_show_alerts.setMinimumWidth(105)
        row2.addWidget(self.btn_show_alerts)

        row2.addStretch(1)

        self.add_or_save_btn = QPushButton()
        self.add_or_save_btn.setCursor(Qt.PointingHandCursor)
        self.add_or_save_btn.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_edit_line = QPushButton()
        self.btn_edit_line.setCursor(Qt.PointingHandCursor)
        self.btn_edit_line.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_delete_line = QPushButton()
        self.btn_delete_line.setCursor(Qt.PointingHandCursor)
        self.btn_delete_line.setStyleSheet(DANGER_OUTLINE_QSS)

        for btn in [self.add_or_save_btn, self.btn_edit_line, self.btn_delete_line]:
            btn.setMinimumHeight(36)
            btn.setMinimumWidth(105)
            row2.addWidget(btn)

        add_layout.addLayout(row2)
        main_layout.addWidget(self.add_group, stretch=0)

        # === 3. Tableau des Articles (Groupé) ===
        self.table_group = QGroupBox()
        self.table_group.setObjectName("PODialogTableGroup")
        self.table_group.setStyleSheet(
            f"QGroupBox#PODialogTableGroup {{ font-weight: 700; background: {CARD_BG}; "
            f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 8px; padding-top: 14px; }}"
        )
        table_layout = QVBoxLayout(self.table_group)
        table_layout.setContentsMargins(12, 16, 12, 12)
        table_layout.setSpacing(8)

        self.lines_table = QTableWidget()
        self.lines_table.setStyleSheet(CLEAN_TABLE_QSS)
        self.lines_table.setColumnCount(7)
        self.lines_table.setMinimumHeight(200)
        self.lines_table.verticalHeader().setVisible(False)
        self.lines_table.verticalHeader().setDefaultSectionSize(36)
        self.lines_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        header = self.lines_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.Interactive)
        self.lines_table.setColumnWidth(6, 130)

        self.lines_table.setAlternatingRowColors(True)
        self.lines_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.lines_table.setSelectionMode(QTableWidget.SingleSelection)

        table_layout.addWidget(self.lines_table, 1)

        self.lbl_estimated_total = QLabel()
        self.lbl_estimated_total.setStyleSheet(
            f"font-weight: 700; font-size: 13px; color: {TEXT_MUTED}; "
            f"background-color: {SUBTLE_BG}; border: 1px solid {BORDER_HAIRLINE}; "
            "border-radius: 6px; padding: 8px 15px;"
        )
        self.lbl_estimated_total.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        table_layout.addWidget(self.lbl_estimated_total)

        main_layout.addWidget(self.table_group, stretch=10)

        self.completer = QCompleter()
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchContains)
        self.product_search.setCompleter(self.completer)
        self.update_search_data(self.products)
        self.completer.activated.connect(self.on_completer_activated)

        self.btn_show_alerts.clicked.connect(self.open_alerts_dialog)
        self.add_or_save_btn.clicked.connect(self.handle_add_or_save)
        self.btn_edit_line.clicked.connect(self.edit_selected_line)
        self.btn_delete_line.clicked.connect(self.delete_selected_line)
        self.lines_table.selectionModel().selectionChanged.connect(self.update_action_buttons_state)

        self.update_action_buttons_state()

        # Modifier les boutons du bas: enlever Enregistrer/Annuler, garder seulement Fermer
        self.btn_close = None
        if hasattr(self, 'buttons'):
            self.buttons.clear()
            self.btn_close = QPushButton()
            self.btn_close.setCursor(Qt.PointingHandCursor)
            self.btn_close.setMinimumHeight(36)
            self.btn_close.setMinimumWidth(110)
            self.btn_close.setStyleSheet(SLATE_OUTLINE_QSS)
            self.btn_close.clicked.connect(self.accept)
            self.buttons.addButton(self.btn_close, QDialogButtonBox.AcceptRole)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        if self.read_only:
            self.setWindowTitle(tr("procurement.po_dialog.title_readonly", po_id=self.po_id or '---'))
        elif self.po_id:
            self.setWindowTitle(tr("procurement.po_dialog.title_edit", po_id=self.po_id))
        else:
            self.setWindowTitle(tr("procurement.po_dialog.title_new"))

        side = "right: 15px;" if is_rtl() else "left: 15px;"
        self.top_section.setTitle(tr("procurement.po_dialog.group_general"))
        self.top_section.setStyleSheet(f"""
            QGroupBox#PODialogHeaderGroup {{ font-weight: 700; font-size: 13px; background: {CARD_BG}; border: 1px solid {BORDER_HAIRLINE}; border-radius: 8px; margin-top: 10px; padding-top: 8px; }}
            QGroupBox#PODialogHeaderGroup::title {{ subcontrol-origin: margin; {side} padding: 0 5px; color: {BRAND_TEAL}; }}
        """)
        self.lbl_supplier_hdr.setText(tr("procurement.po_dialog.lbl_supplier"))
        self.lbl_notes_hdr.setText(tr("procurement.po_dialog.lbl_notes"))
        self.notes_input.setPlaceholderText(tr("procurement.po_dialog.notes_placeholder"))
        self.lbl_order_date_hdr.setText(tr("procurement.po_dialog.lbl_order_date"))
        self.lbl_delivery_date_hdr.setText(tr("procurement.po_dialog.lbl_delivery_date"))
        self.btn_validate_header.setText(tr("procurement.po_dialog.btn_validate_header"))
        self.btn_unlock_header.setText(tr("procurement.po_dialog.btn_unlock_header"))

        self.add_group.setTitle(tr("procurement.po_dialog.group_add_item"))
        self.add_group.setStyleSheet(f"""
            QGroupBox#PODialogAddGroup {{ font-weight: 700; font-size: 13px; background: {CARD_BG}; border: 1px solid {BORDER_HAIRLINE}; border-radius: 8px; margin-top: 5px; padding-top: 8px; }}
            QGroupBox#PODialogAddGroup::title {{ subcontrol-origin: margin; {side} padding: 0 5px; color: {BRAND_TEAL}; }}
        """)
        self.lbl_prod.setText(tr("procurement.po_dialog.lbl_product"))
        self.product_search.setPlaceholderText(tr("procurement.po_dialog.product_placeholder"))
        self.lbl_unit.setText(tr("procurement.po_dialog.lbl_unit"))
        if self.unit_combo.isEnabled():
            set_enabled_with_reason(self.unit_combo, True, "", tr("procurement.po_dialog.unit_enabled_tooltip"))
        else:
            set_enabled_with_reason(self.unit_combo, False, tr("procurement.po_dialog.unit_disabled_reason"))
        self.lbl_qty.setText(tr("procurement.po_dialog.lbl_qty"))
        self.lbl_item_note.setText(tr("procurement.po_dialog.lbl_item_note"))
        self.btn_show_alerts.setText(tr("procurement.po_dialog.btn_alerts"))
        self.add_or_save_btn.setText(
            tr("procurement.po_dialog.btn_save_line") if self.editing_row != -1 else tr("procurement.po_dialog.btn_add")
        )
        self.btn_edit_line.setText(tr("procurement.po_dialog.btn_edit_line"))
        self.btn_delete_line.setText(tr("procurement.po_dialog.btn_delete_line"))

        self.table_group.setTitle(tr("procurement.po_dialog.group_items"))
        self.table_group.setStyleSheet(
            f"QGroupBox#PODialogTableGroup {{ font-weight: 700; font-size: 13px; background: {CARD_BG}; "
            f"border: 1px solid {BORDER_HAIRLINE}; border-radius: 8px; margin-top: 5px; padding-top: 12px; }}"
            f"QGroupBox#PODialogTableGroup::title {{ subcontrol-origin: margin; {side} padding: 0 5px; color: {BRAND_TEAL}; }}"
        )
        headers = get_translator().t("procurement.po_dialog.headers")
        if isinstance(headers, list) and len(headers) == 7:
            self.lines_table.setHorizontalHeaderLabels(headers)
        else:
            self.lines_table.setHorizontalHeaderLabels(["Désignation", "Marque", "Unité", "Qté", "P.U Estimé (TTC)", "Total Estimé (TTC)", "Observation"])
        self.recalculate_dialog_totals()

        if self.btn_close is not None:
            self.btn_close.setText(tr("procurement.po_dialog.btn_close"))
        if hasattr(self, 'buttons'):
            cancel_btn = self.buttons.button(QDialogButtonBox.Cancel)
            if cancel_btn:
                cancel_btn.setText(tr("procurement.po_dialog.btn_close"))

    def _add_line_to_ui(self, product_data, qty, final_unit_text, item_note, detail_id=None):
        row = self.lines_table.rowCount()
        self.lines_table.insertRow(row)

        product_id = product_data['Product_ID']
        name_item = QTableWidgetItem(product_data['Product_Name'])
        name_item.setData(Qt.UserRole, product_id)
        if detail_id:
            name_item.setData(Qt.UserRole + 1, detail_id) # Store Detail_ID
            
        self.lines_table.setItem(row, 0, name_item)

        brand_text = product_data.get('Manuf_Name') or "---"
        self.lines_table.setItem(row, 1, QTableWidgetItem(brand_text))
        
        self.lines_table.setItem(row, 2, QTableWidgetItem(final_unit_text))

        qty_item = QTableWidgetItem(str(qty))
        qty_item.setTextAlignment(Qt.AlignCenter)
        qty_item.setFlags(qty_item.flags() & ~Qt.ItemIsEditable)
        self.lines_table.setItem(row, 3, qty_item)

        price_info = self.latest_prices_map.get(product_id)
        has_price = False
        line_total_ttc = 0.0
        
        if price_info and price_info.get('Unit_Price_TTC', 0) > 0:
            base_pu_ttc = price_info['Unit_Price_TTC']
            from database.purchase_order_manager import PurchaseOrderManager
            factor = PurchaseOrderManager.calculate_unit_conversion_factor(
                line_unit=final_unit_text,
                ordering_unit=product_data.get('Ordering_Unit'),
                stock_unit=product_data.get('Stock_Unit'),
                stock_qty_per_order_unit=product_data.get('Stock_Qty_Per_Order_Unit'),
                usage_unit=product_data.get('Usage_Unit'),
                usage_qty_per_stock_unit=product_data.get('Usage_Qty_Per_Stock_Unit')
            )
            effective_pu_ttc = base_pu_ttc * factor
            line_total_ttc = float(qty) * effective_pu_ttc
            has_price = True
            
            pu_item = QTableWidgetItem(format_money(effective_pu_ttc, 'DA'))
            total_item = QTableWidgetItem(format_money(line_total_ttc, 'DA'))
            pu_item.setForeground(QColor("#27ae60"))
            total_item.setForeground(QColor("#27ae60"))
        else:
            pu_item = QTableWidgetItem("---")
            total_item = QTableWidgetItem("---")
            pu_item.setForeground(QColor("#7f8c8d"))
            total_item.setForeground(QColor("#7f8c8d"))

        pu_item.setTextAlignment(Qt.AlignCenter)
        total_item.setTextAlignment(Qt.AlignCenter)
        pu_item.setFlags(pu_item.flags() & ~Qt.ItemIsEditable)
        total_item.setFlags(total_item.flags() & ~Qt.ItemIsEditable)

        name_item.setData(Qt.UserRole + 2, has_price)
        name_item.setData(Qt.UserRole + 3, line_total_ttc)

        self.lines_table.setItem(row, 4, pu_item)
        self.lines_table.setItem(row, 5, total_item)
        self.lines_table.setItem(row, 6, QTableWidgetItem(item_note))

        self.lines_table.scrollToBottom()
        self.update_action_buttons_state()
        self.recalculate_dialog_totals()

    def update_action_buttons_state(self):
        has_selection = self.lines_table.currentRow() >= 0
        self.btn_edit_line.setEnabled(has_selection)
        self.btn_delete_line.setEnabled(has_selection)

    def set_read_only_mode(self):
        self.supplier_combo.setEnabled(False)
        self.order_date.setReadOnly(True)
        self.delivery_date.setReadOnly(True)
        self.notes_input.setReadOnly(True)
        
        # Masquer les boutons de validation/modification en lecture seule
        self.btn_validate_header.setVisible(False)
        self.btn_unlock_header.setVisible(False)
        
        self.product_search.setEnabled(False)
        self.unit_combo.setEnabled(False)
        self.qty_spin.setEnabled(False)
        self.item_note_input.setEnabled(False)
        self.add_or_save_btn.setEnabled(False)
        self.btn_edit_line.setEnabled(False)
        self.btn_delete_line.setEnabled(False)
        self.lines_table.setEditTriggers(QTableWidget.NoEditTriggers)
        
        save_btn = self.buttons.button(QDialogButtonBox.Save)
        if save_btn: save_btn.setVisible(False)
        cancel_btn = self.buttons.button(QDialogButtonBox.Cancel)
        if cancel_btn: cancel_btn.setText(tr("procurement.po_dialog.btn_close"))
