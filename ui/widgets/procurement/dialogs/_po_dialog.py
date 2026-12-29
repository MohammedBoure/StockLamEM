# -*- coding: utf-8 -*-
"""Purchase order creation/editing dialog (`PurchaseOrderDialog`)."""

from PySide6.QtWidgets import QDialog, QTableWidgetItem, QMessageBox
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QFont, QBrush, QColor
from ui.formatting import format_money
from ui.theme_tokens import (
    SUBTLE_BG, BORDER_HAIRLINE, TEXT_MUTED, STATUS_SUCCESS, STATUS_WARN, STATUS_WARN_BG,
    STATUS_WARN_BORDER, fit_dialog_to_screen, set_enabled_with_reason,
)
from i18n import get_translator, tr

from ._po_ui import PurchaseOrderUiMixin
from ._stock_alert_dialog import StockAlertDialog

class PurchaseOrderDialog(PurchaseOrderUiMixin, QDialog):
    def __init__(self, suppliers_list, products_list, parent=None, data=None, read_only=False):
        self.read_only = read_only
        self.suppliers = suppliers_list
        self.products = products_list
        self.data = data
        
        self.po_id = self.data.get('PO_ID') if self.data else None
        self.batches_data = [] 

        # Récupération du gestionnaire et des derniers prix enregistrés dans le stock
        self.manager = getattr(parent, 'manager', None) or getattr(parent, 'data_manager', None)
        self.latest_prices_map = {}
        if self.manager and hasattr(self.manager, 'po') and hasattr(self.manager.po, 'get_products_latest_stock_prices'):
            try:
                self.latest_prices_map = self.manager.po.get_products_latest_stock_prices()
            except Exception as e:
                import logging
                logging.error(f"Error loading latest stock prices in PurchaseOrderDialog: {e}")

        if self.read_only:
            title = tr("procurement.po_dialog.title_readonly", po_id=self.po_id or '---')
        elif self.po_id:
            title = tr("procurement.po_dialog.title_edit", po_id=self.po_id)
        else:
            title = tr("procurement.po_dialog.title_new")

        super().__init__(title, parent)

        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint | Qt.WindowCloseButtonHint)
        from PySide6.QtGui import QGuiApplication
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            target_w = min(1060, max(680, int(avail.width() * 0.90)))
            target_h = min(720, max(480, int(avail.height() * 0.88)))
            self.setMinimumSize(min(640, max(460, avail.width() - 32)), min(460, max(360, avail.height() - 32)))
            self.resize(target_w, target_h)
        else:
            self.setMinimumSize(660, 460)
            self.resize(980, 680)

        self.editing_row = -1
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        fit_dialog_to_screen(self, center=True)
        
        if self.data:
            self.populate_form()
            # En mode modification, on suppose que l'en-tête est valide, donc on le verrouille
            self.validate_header(initial_load=True)
        else:
            # En mode création, on verrouille la partie détails au début
            self.toggle_inputs_state(False)
            
        if self.read_only:
            self.set_read_only_mode()

    def open_alerts_dialog(self):
        try:
            if hasattr(self.parent(), 'manager') and hasattr(self.parent().manager, 'stats'):
                all_alerts = self.parent().manager.stats.get_active_alerts()
                stock_alerts = [a for a in all_alerts if a.get('Type') == "Rupture de Stock"]
                dialog = StockAlertDialog(self, stock_alerts)
                dialog.exec()
        except Exception as e:
            import logging
            logging.error(f"Error opening alerts dialog: {e}")

    def handle_alert_selection(self, alert_data):
        """When an alert is double clicked in the dialog, pre-fill the product search box"""
        # التأكد من أن الإدخال مسموح به حالياً
        if not self.add_group.isEnabled():
            QMessageBox.information(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.po_dialog.msg_validate_header_first"))
            return
            
        product_name = alert_data.get('Product', '')
        brand_name = alert_data.get('Brand', '---')
        
        # صيغة العرض في مربع البحث هي: "Nom du produit (Marque)"
        display_name = f"{product_name} ({brand_name})"
        
        # تعبئة مربع البحث
        self.product_search.setText(display_name)
        self.on_completer_activated(display_name)
        
        # التركيز على حقل الكمية المطلوبة لتسريع العمل
        self.qty_spin.setFocus()
        self.qty_spin.selectAll()

    def load_stock_alerts(self):
        """Fetches and displays products with low stock"""
        self.alerts_table.setRowCount(0)
        try:
            # الوصول لمدير الإحصائيات عبر الـ parent 
            if hasattr(self.parent(), 'manager') and hasattr(self.parent().manager, 'stats'):
                all_alerts = self.parent().manager.stats.get_active_alerts()
                
                # تصفية تنبيهات انخفاض المخزون فقط
                stock_alerts = [a for a in all_alerts if a.get('Type') == "Rupture de Stock"]
                
                self.alerts_table.setRowCount(len(stock_alerts))
                for row_idx, a in enumerate(stock_alerts):
                    p_item = QTableWidgetItem(a.get('Product', ''))
                    p_item.setData(Qt.UserRole, a) # حفظ بيانات التنبيه كاملة في العنصر
                    
                    m_item = QTableWidgetItem(a.get('Brand', '-'))
                    q_item = QTableWidgetItem(str(a.get('RawValue', '0')))
                    q_item.setTextAlignment(Qt.AlignCenter)
                    q_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
                    q_item.setForeground(QBrush(QColor("#c0392b"))) # Red color for low stock
                    
                    # استخراج الحد الأدنى من سلسلة Details: "Stock actuel: 0.0 (Min: 24)"
                    min_val = "-"
                    details = a.get('Details', '')
                    if "Min:" in details:
                        min_val = details.split("Min:")[1].replace(")", "").strip()
                    
                    s_item = QTableWidgetItem(min_val)
                    s_item.setTextAlignment(Qt.AlignCenter)
                    
                    self.alerts_table.setItem(row_idx, 0, p_item)
                    self.alerts_table.setItem(row_idx, 1, m_item)
                    self.alerts_table.setItem(row_idx, 2, q_item)
                    self.alerts_table.setItem(row_idx, 3, s_item)
                    
        except Exception as e:
            import logging
            logging.error(f"Error loading stock alerts in PO dialog: {e}")

    def on_alert_double_clicked(self, row, column):
        """When an alert is double clicked, pre-fill the product search box"""
        # التأكد من أن الإدخال مسموح به حالياً
        if not self.add_group.isEnabled():
            QMessageBox.information(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.po_dialog.msg_validate_header_first"))
            return
            
        p_item = self.alerts_table.item(row, 0)
        if p_item:
            alert_data = p_item.data(Qt.UserRole)
            product_name = alert_data.get('Product', '')
            brand_name = alert_data.get('Brand', '---')
            
            # صيغة العرض في مربع البحث هي: "Nom du produit (Marque)"
            display_name = f"{product_name} ({brand_name})"
            
            # تعبئة مربع البحث
            self.product_search.setText(display_name)
            
            # محاكاة الضغط لإظهار البيانات في الخانات الأخرى
            self.on_completer_activated(display_name)
            
            # التركيز على حقل الكمية المطلوبة لتسريع العمل
            self.order_qty_spin.setFocus()
            self.order_qty_spin.selectAll()

    def toggle_inputs_state(self, enabled):
        """Active ou désactive la zone de saisie des produits"""
        self.add_group.setEnabled(enabled)
        self.table_group.setEnabled(enabled)

    def validate_header(self, initial_load=False):
        """Valide les informations de l'en-tête et déverrouille la saisie des produits"""
        if not self.supplier_combo.currentData():
            if not initial_load:
                QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.po_dialog.msg_select_supplier"))
            return

        header_data = {
            'Supplier_ID': self.supplier_combo.currentData(),
            'Order_Date': self.order_date.date().toString("yyyy-MM-dd"),
            'Expected_Delivery_Date': self.delivery_date.date().toString("yyyy-MM-dd"),
            'Notes': self.notes_input.text(),
        }
        
        if hasattr(self.parent(), 'manager') and not initial_load:
            po_manager = self.parent().manager.po
            if not self.po_id:
                try:
                    user_id = self.parent().manager.users.get_current_user()['User_ID']
                except:
                    user_id = 1
                header_data['Created_By'] = user_id
                
                new_id = po_manager.create_po_header(header_data)
                if not new_id:
                    QMessageBox.critical(self, tr("common.error"), tr("procurement.po_dialog.msg_create_failed"))
                    return
                self.po_id = new_id
                self.setWindowTitle(tr("procurement.po_dialog.title_edit", po_id=self.po_id))
            else:
                success = po_manager.update_po_header(self.po_id, header_data)
                if not success:
                    QMessageBox.critical(self, tr("common.error"), tr("procurement.po_dialog.msg_update_header_failed"))
                    return

        # Verrouiller l'en-tête
        self.supplier_combo.setEnabled(False)
        self.notes_input.setReadOnly(True)
        self.order_date.setReadOnly(True)
        self.delivery_date.setReadOnly(True)
        
        # Changer les boutons
        self.btn_validate_header.setVisible(False)
        self.btn_unlock_header.setVisible(True)
        
        # Déverrouiller la partie détails
        self.toggle_inputs_state(True)

    def unlock_header(self):
        """Déverrouille l'en-tête pour modification et verrouille la saisie des produits"""
        # Déverrouiller l'en-tête
        self.supplier_combo.setEnabled(True)
        self.notes_input.setReadOnly(False)
        self.order_date.setReadOnly(False)
        self.delivery_date.setReadOnly(False)
        
        # Changer les boutons
        self.btn_validate_header.setVisible(True)
        self.btn_unlock_header.setVisible(False)
        
        # Verrouiller la partie détails pour forcer la revalidation
        self.toggle_inputs_state(False)

    def update_search_data(self, products_list):
        self.product_data_map = {}
        self.product_barcode_map = {}
        suggestions = []
        for p in products_list:
            brand = p.get('Manuf_Name') or "---"
            bc = str(p.get('Barcode') or "").strip()
            display_name = f"{p['Product_Name']} ({brand}) [{bc}]" if bc else f"{p['Product_Name']} ({brand})"
            self.product_data_map[display_name] = p
            self.product_data_map[f"{p['Product_Name']} ({brand})"] = p
            if bc:
                for tok in bc.split(","):
                    clean_tok = tok.strip()
                    if clean_tok:
                        self.product_barcode_map[clean_tok] = (display_name, p)
            suggestions.append(display_name)

        from PySide6.QtCore import QStringListModel
        self.completer.setModel(QStringListModel(suggestions))

    def handle_enter_pressed(self):
        text = self.product_search.text().strip()
        if not text:
            return
        if text in self.product_barcode_map:
            disp, _ = self.product_barcode_map[text]
            self.product_search.setText(disp)
            self.on_completer_activated(disp)
            return
        if text in self.product_data_map:
            self.on_completer_activated(text)
        elif self.completer.completionCount() > 0:
            self.on_completer_activated(self.completer.currentCompletion())

    def on_completer_activated(self, text):
        product_data = self.product_data_map.get(text)
        if product_data:
            self.unit_combo.clear()
            # تجميع الوحدات المتاحة مع ضمان وجودها
            raw_units = [product_data.get('Ordering_Unit'), product_data.get('Stock_Unit'), product_data.get('Usage_Unit')]
            units = sorted(list(set([u for u in raw_units if u]))) # استخدام sorted لتوحيد الترتيب
            
            if not units:
                units = ['U']
                
            self.unit_combo.addItems(units)
            self.unit_combo.setCurrentIndex(0)
            set_enabled_with_reason(self.unit_combo, True, "", tr("procurement.po_dialog.unit_enabled_tooltip"))
            self.qty_spin.setValue(1)
            self.item_note_input.clear()
            self.add_or_save_btn.setText(tr("procurement.po_dialog.btn_add"))
            self.editing_row = -1

    def handle_add_or_save(self):
        product_text = self.product_search.text().strip()
        if not product_text:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.po_dialog.msg_select_product"))
            return

        product_data = self.product_data_map.get(product_text)
        if not product_data:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.po_dialog.msg_unknown_product"))
            return

        if not self.unit_combo.isEnabled() or self.unit_combo.count() == 0:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.po_dialog.msg_no_unit"))
            return

        qty = self.qty_spin.value()
        
        # [FIX] قراءة الوحدة الحالية والتأكد من أنها نص صالح
        unit = self.unit_combo.currentText().strip()
        note = self.item_note_input.text().strip()

        if self.editing_row == -1:
            self.add_line(product_data, qty, unit, note)
        else:
            self.update_line(self.editing_row, qty, unit, note)

        self.reset_input_fields()

    def reset_input_fields(self):
        self.product_search.clear()
        self.unit_combo.clear()
        set_enabled_with_reason(self.unit_combo, False, tr("procurement.po_dialog.unit_disabled_reason"))
        self.qty_spin.setValue(1)
        self.item_note_input.clear()
        self.add_or_save_btn.setText(tr("procurement.po_dialog.btn_add"))
        self.editing_row = -1

    def reload_details_from_db(self):
        if not self.po_id or not hasattr(self.parent(), 'manager'):
            return
        
        full_data = self.parent().manager.po.get_full_order_details(self.po_id)
        if full_data:
            self.data = full_data
            self.lines_table.setRowCount(0)
            self.populate_form(details_only=True)

    def add_line(self, product_data, qty=1, unit='', item_note=""):
        # التحقق من التكرار
        for r in range(self.lines_table.rowCount()):
            if self.lines_table.item(r, 0) and self.lines_table.item(r, 0).data(Qt.UserRole) == product_data['Product_ID']:
                QMessageBox.information(self, tr("procurement.po_dialog.msg_info_title"), tr("procurement.po_dialog.msg_already_added"))
                return

        final_unit_text = "U" 
        if unit and str(unit).strip():
            final_unit_text = str(unit).strip()
        elif product_data:
            final_unit_text = product_data.get('Ordering_Unit', 'U')

        if hasattr(self.parent(), 'manager') and self.po_id:
            po_manager = self.parent().manager.po
            item_data = {
                'Product_ID': product_data['Product_ID'],
                'Qty_Ordered': qty,
                'Ordering_Unit': final_unit_text,
                'Item_Note': item_note
            }
            if not po_manager.add_po_line(self.po_id, item_data):
                QMessageBox.critical(self, tr("common.error"), tr("procurement.po_dialog.msg_add_line_error"))
                return
            self.reload_details_from_db()
        else:
            self._add_line_to_ui(product_data, qty, final_unit_text, item_note)

    def recalculate_dialog_totals(self):
        total_rows = self.lines_table.rowCount()
        known_count = 0
        total_amount = 0.0
        
        for r in range(total_rows):
            p_item = self.lines_table.item(r, 0)
            if not p_item:
                continue
            has_price = bool(p_item.data(Qt.UserRole + 2))
            line_total = float(p_item.data(Qt.UserRole + 3) or 0.0)
            if has_price:
                known_count += 1
                total_amount += line_total
                
        if total_rows == 0 or known_count == 0:
            self.lbl_estimated_total.setText(tr("procurement.po_dialog.total_none"))
            self.lbl_estimated_total.setStyleSheet(
                f"font-weight: 700; font-size: 13px; color: {TEXT_MUTED}; "
                f"background-color: {SUBTLE_BG}; border: 1px solid {BORDER_HAIRLINE}; "
                "border-radius: 6px; padding: 8px 15px;"
            )
            self.lbl_estimated_total.setToolTip(tr("procurement.po_dialog.tooltip_total_none"))
        elif known_count < total_rows:
            self.lbl_estimated_total.setText(tr("procurement.po_dialog.total_partial", amount=format_money(total_amount, 'DA')))
            self.lbl_estimated_total.setStyleSheet(
                f"font-weight: 700; font-size: 13px; color: {STATUS_WARN}; "
                f"background-color: {STATUS_WARN_BG}; border: 1px solid {STATUS_WARN_BORDER}; "
                "border-radius: 6px; padding: 8px 15px;"
            )
            self.lbl_estimated_total.setToolTip(tr("procurement.po_dialog.tooltip_total_partial", known=known_count, total=total_rows))
        else:
            self.lbl_estimated_total.setText(tr("procurement.po_dialog.total_exact", amount=format_money(total_amount, 'DA')))
            self.lbl_estimated_total.setStyleSheet(
                f"font-weight: 700; font-size: 13px; color: {STATUS_SUCCESS}; "
                "background-color: #ECFDF5; border: 1px solid #A7F3D0; "
                "border-radius: 6px; padding: 8px 15px;"
            )
            self.lbl_estimated_total.setToolTip(tr("procurement.po_dialog.tooltip_total_exact"))

    def edit_selected_line(self):
        row = self.lines_table.currentRow()
        if row < 0:
            QMessageBox.information(self, tr("procurement.po_dialog.msg_info_title"), tr("procurement.po_dialog.msg_select_line"))
            return
        self.edit_line(row)

    def delete_selected_line(self):
        row = self.lines_table.currentRow()
        if row < 0:
            QMessageBox.information(self, tr("procurement.po_dialog.msg_info_title"), tr("procurement.po_dialog.msg_select_line"))
            return

        reply = QMessageBox.question(self, tr("common.confirm"), tr("procurement.po_dialog.msg_confirm_delete_line"))
        if reply == QMessageBox.Yes:
            product_item = self.lines_table.item(row, 0)
            detail_id = product_item.data(Qt.UserRole + 1) if product_item else None
            
            if hasattr(self.parent(), 'manager') and detail_id:
                if not self.parent().manager.po.delete_po_line(detail_id):
                    QMessageBox.critical(self, tr("common.error"), tr("procurement.po_dialog.msg_delete_line_error"))
                    return
                self.reload_details_from_db()
            else:
                self.lines_table.removeRow(row)
                
            self.update_action_buttons_state()
            self.recalculate_dialog_totals()
            if self.editing_row == row:
                self.reset_input_fields()

    def edit_line(self, row):
        product_item = self.lines_table.item(row, 0)
        if not product_item:
            return

        product_id = product_item.data(Qt.UserRole)
        product_data = next((p for p in self.products if p['Product_ID'] == product_id), None)
        if not product_data:
            return

        brand = product_data.get('Manuf_Name') or "---"
        self.product_search.setText(f"{product_data['Product_Name']} ({brand})")

        self.unit_combo.clear()
        raw_units = [product_data.get('Ordering_Unit'), product_data.get('Stock_Unit'), product_data.get('Usage_Unit')]
        units = sorted(list(set([u for u in raw_units if u])))
        if not units: units = ['U']
        self.unit_combo.addItems(units)
        
        # استرجاع الوحدة الحالية من الجدول
        current_unit = self.lines_table.item(row, 2).text()
        if current_unit:
            if self.unit_combo.findText(current_unit) == -1:
                self.unit_combo.addItem(current_unit)
            self.unit_combo.setCurrentText(current_unit)
            
        self.unit_combo.setEnabled(True)

        self.qty_spin.setValue(int(self.lines_table.item(row, 3).text() or 1))
        self.item_note_input.setText(self.lines_table.item(row, 6).text() or "")

        self.add_or_save_btn.setText(tr("procurement.po_dialog.btn_save_line"))
        self.editing_row = row

    def update_line(self, row, qty, unit, note):
        product_item = self.lines_table.item(row, 0)
        detail_id = product_item.data(Qt.UserRole + 1) if product_item else None
        
        if hasattr(self.parent(), 'manager') and detail_id:
            po_manager = self.parent().manager.po
            item_data = {
                'Qty_Ordered': qty,
                'Ordering_Unit': unit,
                'Item_Note': note
            }
            if not po_manager.update_po_line(detail_id, item_data):
                QMessageBox.critical(self, tr("common.error"), tr("procurement.po_dialog.msg_update_line_error"))
                return
            self.reload_details_from_db()
        else:
            product_id = product_item.data(Qt.UserRole)
            product_data = next((p for p in self.products if p['Product_ID'] == product_id), {})

            self.lines_table.item(row, 2).setText(str(unit).strip())
            self.lines_table.item(row, 3).setText(str(qty))
            
            price_info = self.latest_prices_map.get(product_id)
            has_price = False
            line_total_ttc = 0.0
            
            if price_info and price_info.get('Unit_Price_TTC', 0) > 0:
                base_pu_ttc = price_info['Unit_Price_TTC']
                from database.purchase_order_manager import PurchaseOrderManager
                factor = PurchaseOrderManager.calculate_unit_conversion_factor(
                    line_unit=unit,
                    ordering_unit=product_data.get('Ordering_Unit'),
                    stock_unit=product_data.get('Stock_Unit'),
                    stock_qty_per_order_unit=product_data.get('Stock_Qty_Per_Order_Unit'),
                    usage_unit=product_data.get('Usage_Unit'),
                    usage_qty_per_stock_unit=product_data.get('Usage_Qty_Per_Stock_Unit')
                )
                effective_pu_ttc = base_pu_ttc * factor
                line_total_ttc = float(qty) * effective_pu_ttc
                has_price = True
                
                self.lines_table.item(row, 4).setText(format_money(effective_pu_ttc, 'DA'))
                self.lines_table.item(row, 5).setText(format_money(line_total_ttc, 'DA'))
                self.lines_table.item(row, 4).setForeground(QColor("#27ae60"))
                self.lines_table.item(row, 5).setForeground(QColor("#27ae60"))
            else:
                self.lines_table.item(row, 4).setText("---")
                self.lines_table.item(row, 5).setText("---")
                self.lines_table.item(row, 4).setForeground(QColor("#7f8c8d"))
                self.lines_table.item(row, 5).setForeground(QColor("#7f8c8d"))
                
            product_item.setData(Qt.UserRole + 2, has_price)
            product_item.setData(Qt.UserRole + 3, line_total_ttc)
            self.lines_table.item(row, 6).setText(note)
            self.recalculate_dialog_totals()

    def populate_form(self, details_only=False):
        if not self.data: return
        
        if not details_only:
            idx = self.supplier_combo.findData(self.data.get('Supplier_ID'))
            if idx >= 0: self.supplier_combo.setCurrentIndex(idx)
            
            if self.data.get('Order_Date'):
                self.order_date.setDate(QDate.fromString(str(self.data['Order_Date']), "yyyy-MM-dd"))
            if self.data.get('Expected_Delivery_Date'):
                self.delivery_date.setDate(QDate.fromString(str(self.data['Expected_Delivery_Date']), "yyyy-MM-dd"))
            
            self.notes_input.setText(self.data.get('Notes', ''))
        
        for item in self.data.get('Details', []):
            prod_id = item.get('Product_ID')
            full_prod = next((p for p in self.products if p['Product_ID'] == prod_id), None)
            if full_prod:
                self._add_line_to_ui(
                    full_prod,
                    item.get('Qty_Ordered', 1),
                    item.get('Ordering_Unit', full_prod.get('Ordering_Unit', 'U')),
                    item.get('Item_Note', ""),
                    item.get('ID')  # Pass detail_id
                )
        self.recalculate_dialog_totals()

    def accept(self):
        super().accept()
