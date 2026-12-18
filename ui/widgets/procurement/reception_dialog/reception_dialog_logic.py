"""
reception_dialog_logic.py
--------------------------
Mixin يحتوي على كل المنطق الوظيفي لـ ReceptionDialog:
  - حساب المجاميع
  - التحقق من الرأس
  - إضافة / تعديل / حذف السطور
  - توليد الباركود
  - تحميل البيانات
  - إدارة حالة الحقول
"""
import logging
import random
from datetime import datetime

from PySide6.QtWidgets import QMessageBox, QInputDialog
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor

from ..bulk_barcode_selection_dialog import BulkBarcodeSelectionDialog
from ui.formatting import format_money, format_quantity, quantity_to_int
from i18n import tr


class ReceptionDialogLogicMixin:
    """Mixin يُضاف إلى ReceptionDialog لإدارة المنطق الوظيفي."""

    # ------------------------------------------------------------------ #
    #  إعداد الاتصالات                                                    #
    # ------------------------------------------------------------------ #
    def setup_connections(self):
        self.cb_product.currentIndexChanged.connect(self.on_product_selected)
        if self.cb_product.lineEdit():
            self.cb_product.lineEdit().returnPressed.connect(self._on_product_barcode_entered)

        for w in [self.inp_qty, self.inp_remise]:
            w.valueChanged.connect(self.calculate_live_item_ttc)
        self.cb_remise_type.currentIndexChanged.connect(self.calculate_live_item_ttc)

        if hasattr(self, 'inp_bon_remise'):
            self.inp_bon_remise.valueChanged.connect(self.on_bon_remise_changed)
        if hasattr(self, 'cb_bon_remise_type'):
            self.cb_bon_remise_type.currentIndexChanged.connect(self.on_bon_remise_changed)
        
        self.inp_price.valueChanged.connect(self.on_ht_changed)
        self.inp_price_ttc.valueChanged.connect(self.on_ttc_changed)
        self.chk_tva.stateChanged.connect(self.on_tva_toggled)

        self.btn_validate_ref.clicked.connect(self.validate_header_and_create)
        self.btn_unlock_header.clicked.connect(self.enable_header_editing)

        self.btn_add.clicked.connect(self.add_item_to_table)
        self.btn_modify.clicked.connect(self.load_item_for_edit)
        self.btn_delete.clicked.connect(self.delete_selected_row)
        self.btn_print.clicked.connect(self.print_selected_labels)
        self.btn_print_all.clicked.connect(self.open_bulk_print_dialog)

        self.table_items.cellDoubleClicked.connect(self.load_item_for_edit)

    # ------------------------------------------------------------------ #
    #  اختيار المنتج & الحساب الفوري                                     #
    # ------------------------------------------------------------------ #

    def _on_product_barcode_entered(self):
        """Select a product cleanly when scanning/typing its Master Barcode or Ref and pressing Enter."""
        query = (self.cb_product.currentText() or "").strip()
        if not query:
            return
        q_low = query.lower()
        partial_matches = []
        for idx in range(self.cb_product.count()):
            p_data = self.cb_product.itemData(idx)
            if not isinstance(p_data, dict):
                continue
            candidates = [
                str(p_data.get("Barcode") or "").strip(),
                str(p_data.get("Split_Partner_Barcode") or "").strip(),
                str(p_data.get("Primary_Ref") or "").strip(),
                str(p_data.get("Manuf_Cat_No") or "").strip(),
                str(p_data.get("Reference") or "").strip(),
                str(p_data.get("Product_Code") or "").strip(),
            ]
            if any(c and c.lower() == q_low for c in candidates):
                self.cb_product.setCurrentIndex(idx)
                self.inp_qty.setFocus()
                self.inp_qty.selectAll()
                return
            if any(c and q_low in c.lower() for c in candidates):
                partial_matches.append(idx)
        if len(partial_matches) == 1:
            self.cb_product.setCurrentIndex(partial_matches[0])
            self.inp_qty.setFocus()
            self.inp_qty.selectAll()

    def on_product_selected(self):
        if getattr(self, "current_editing_row", -1) != -1:
            return
        p_data = self.cb_product.currentData() if hasattr(self, "cb_product") else None
        if hasattr(self, "inp_sell_price"):
            default_sp = float((p_data or {}).get("Default_Selling_Price_HT") or 0.0)
            self.inp_sell_price.setValue(default_sp)

    def on_ht_changed(self):
        try:
            self.inp_price_ttc.blockSignals(True)
            tva_rate = 0.19 if hasattr(self, 'chk_tva') and self.chk_tva.isChecked() else 0.0
            ttc = self.inp_price.value() * (1 + tva_rate)
            self.inp_price_ttc.setValue(ttc)
        finally:
            self.inp_price_ttc.blockSignals(False)
        self.calculate_live_item_ttc()

    def on_ttc_changed(self):
        try:
            self.inp_price.blockSignals(True)
            tva_rate = 0.19 if hasattr(self, 'chk_tva') and self.chk_tva.isChecked() else 0.0
            ht = self.inp_price_ttc.value() / (1 + tva_rate)
            self.inp_price.setValue(ht)
        finally:
            self.inp_price.blockSignals(False)
        self.calculate_live_item_ttc()
        
    def on_tva_toggled(self):
        self.on_ht_changed()

    def calculate_live_item_ttc(self):
        try:
            if not hasattr(self, 'inp_qty') or not self.inp_qty:
                return
            qty      = float(self.inp_qty.value())
            price    = self.inp_price.value()
            rem_val  = self.inp_remise.value()
            rem_type = self.cb_remise_type.currentText()

            base_ht = qty * price
            rem_amt = base_ht * (rem_val / 100) if rem_type == "%" else rem_val
            net_ht  = base_ht - rem_amt
            tax     = net_ht * 0.19 if self.chk_tva.isChecked() else 0
            ttc     = net_ht + tax

            self.lbl_item_ttc.setText(tr("procurement.reception_dialog.item_total", amount=format_money(ttc, 'DA')))
            self.lbl_conversion_logic.setText(tr("procurement.reception_dialog.conversion_direct"))
        except RuntimeError:
            pass

    # ------------------------------------------------------------------ #
    #  إدارة رأس الفاتورة                                                 #
    # ------------------------------------------------------------------ #
    def enable_header_editing(self):
        """إعادة فتح حقول الرأس للتعديل."""
        self.invoice_ref.setReadOnly(False)
        self.bl_ref.setReadOnly(False)
        self.reception_date.setReadOnly(False)
        if hasattr(self, 'cb_supplier') and not self.po_data.get('PO_ID'):
            self.cb_supplier.setEnabled(True)

        from ui.theme_tokens import PRIMARY_CTA_QSS, AMBER_OUTLINE_QSS
        self._header_state = "unlocked_edit"
        self.btn_validate_ref.setText(tr("procurement.reception_dialog.btn_save_header"))
        self.btn_validate_ref.setEnabled(True)
        self.btn_validate_ref.setToolTip(tr("procurement.reception_dialog.btn_save_header_tip"))
        self.btn_validate_ref.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_unlock_header.setVisible(False)
        self.toggle_inputs_state(False)
        self.invoice_ref.setFocus()

    def validate_header_and_create(self):
        """التحقق من الرأس، الحفظ، ثم فتح حقول المنتجات."""
        inv_ref = self.invoice_ref.text().strip()
        bl_ref  = self.bl_ref.text().strip()

        supplier_id = self.po_data.get('Supplier_ID')
        if not self.po_data.get('PO_ID') and hasattr(self, 'cb_supplier'):
            supplier_id = self.cb_supplier.currentData()
            if not supplier_id:
                QMessageBox.warning(
                    self, tr("procurement.reception_dialog.msg_missing_data_title"),
                    tr("procurement.reception_dialog.msg_select_supplier")
                )
                self.cb_supplier.setFocus()
                return False
            self.po_data['Supplier_ID'] = supplier_id
            self.po_data['Supplier_Name'] = self.cb_supplier.currentText().strip()

        if not inv_ref and not bl_ref:
            QMessageBox.warning(
                self, tr("procurement.reception_dialog.msg_missing_data_title"),
                tr("procurement.reception_dialog.msg_enter_ref")
            )
            self.invoice_ref.setFocus()
            return False

        try:
            self.btn_validate_ref.setEnabled(False)
            self.btn_validate_ref.repaint()

            u_id = self.get_current_user_id()
            mgr  = self.manager.reception if hasattr(self.manager, 'reception') else self.manager

            header_data = {
                "PO_ID":                self.po_data.get('PO_ID'),
                "Supplier_ID":          supplier_id,
                "Supplier_Invoice_Ref": inv_ref,
                "Supplier_BL_Ref":      bl_ref,
                "Reception_Date":       self.reception_date.date().toPyDate(),
                "Created_By":           u_id
            }

            if not self.br_id:
                new_id = mgr.create_new_reception_header(header_data)
                if not new_id:
                    self.btn_validate_ref.setEnabled(True)
                    QMessageBox.critical(self, tr("procurement.reception_dialog.msg_duplicate_title"), tr("procurement.reception_dialog.msg_duplicate_ref"))
                    return False
                self.br_id = new_id
            else:
                mgr.update_reception_header_info(self.br_id, header_data)

            # تحديث حالة PO
            self.invoice_ref.setReadOnly(True)
            self.bl_ref.setReadOnly(True)
            self.reception_date.setReadOnly(True)
            if hasattr(self, 'cb_supplier'):
                self.cb_supplier.setEnabled(False)
                self.cb_supplier.setToolTip(tr("procurement.reception_dialog.supplier_locked_tip"))

            from ui.theme_tokens import SECONDARY_OUTLINE_QSS
            self._header_state = "validated"
            self.btn_validate_ref.setText(tr("procurement.reception_dialog.btn_validated"))
            self.btn_validate_ref.setToolTip(tr("procurement.reception_dialog.btn_validated_tip"))
            self.btn_validate_ref.setStyleSheet(SECONDARY_OUTLINE_QSS)
            self.btn_unlock_header.setVisible(True)
            self.toggle_inputs_state(True)
            self.cb_product.setFocus()
            return True

        except Exception as e:
            logging.error(f"Validation error: {e}")
            self.btn_validate_ref.setEnabled(True)
            QMessageBox.critical(self, tr("procurement.reception_dialog.msg_system_error_title"), str(e))
            return False

    # ------------------------------------------------------------------ #
    #  إدارة حالة الحقول                                                  #
    # ------------------------------------------------------------------ #
    def toggle_inputs_state(self, enabled: bool):
        for w in [
            self.cb_product, self.inp_qty,
            self.inp_lot, self.inp_expiry, self.cb_location,
            self.inp_price, self.inp_price_ttc, self.inp_sell_price, self.inp_remise, self.cb_remise_type,
            self.chk_tva, self.inp_observation,
            self.btn_add, self.btn_modify, self.btn_delete, self.btn_print,
            self.table_items,
        ]:
            w.setEnabled(enabled)

    # ------------------------------------------------------------------ #
    #  المجاميع                                                            #
    # ------------------------------------------------------------------ #
    def on_bon_remise_changed(self):
        self.update_totals()
        if getattr(self, 'br_id', None):
            mgr = self.manager.reception if hasattr(self.manager, 'reception') else self.manager
            if hasattr(mgr, 'update_bon_discount'):
                val = self.inp_bon_remise.value() if hasattr(self, 'inp_bon_remise') else 0.0
                d_type = self.cb_bon_remise_type.currentText() if hasattr(self, 'cb_bon_remise_type') else '%'
                mgr.update_bon_discount(self.br_id, val, d_type)

    def update_totals(self):
        self.total_ht_val    = 0.0
        self.total_tva_val   = 0.0
        self.total_remise_val= 0.0
        self.bon_remise_amt  = 0.0
        self.total_ttc_val   = 0.0

        items_disc = 0.0
        for r in range(self.table_items.rowCount()):
            item = self.table_items.item(r, 0)
            if not item:
                continue
            meta = item.data(Qt.UserRole)
            if not meta:
                continue

            qty      = float(meta.get('Qty_Received', 0))
            price    = float(meta.get('Unit_Price_Received', 0.0))
            disc_amt = float(meta.get('Discount_Val', 0.0))
            tax_rate = float(meta.get('Tax_Rate_Percent', 0)) / 100.0

            line_ht     = qty * price
            line_net_ht = line_ht - disc_amt
            line_tva    = line_net_ht * tax_rate

            self.total_ht_val  += line_ht
            items_disc         += disc_amt
            self.total_tva_val += line_tva

        items_net_ht = max(0.0, self.total_ht_val - items_disc)
        bon_val = float(self.inp_bon_remise.value()) if hasattr(self, 'inp_bon_remise') else 0.0
        bon_type = self.cb_bon_remise_type.currentText() if hasattr(self, 'cb_bon_remise_type') else "%"
        if bon_type == "%":
            bon_disc_amt = items_net_ht * (bon_val / 100.0)
        else:
            bon_disc_amt = min(bon_val, items_net_ht)

        self.bon_remise_amt   = max(0.0, bon_disc_amt)
        self.total_remise_val = items_disc + self.bon_remise_amt
        self.total_ttc_val    = max(0.0, (self.total_ht_val - self.total_remise_val) + self.total_tva_val)

        self.lbl_total_ht.setText(format_money(self.total_ht_val, 'DA'))
        self.lbl_total_remise.setText(format_money(self.total_remise_val, 'DA'))
        self.lbl_total_tva.setText(format_money(self.total_tva_val, 'DA'))
        self.lbl_total_ttc.setText(format_money(self.total_ttc_val, 'DA'))

    # ------------------------------------------------------------------ #
    #  تحميل البيانات (وضع التعديل)                                      #
    # ------------------------------------------------------------------ #
    def load_reception_data(self):
        """تحميل بيانات الاستقبال في وضع التعديل."""
        if not self.reception_data or not self.reception_data.get('Header'):
            return

        if self.br_id:
            self.invoice_ref.setReadOnly(True)
            self.bl_ref.setReadOnly(True)
            self.reception_date.setReadOnly(True)
            if hasattr(self, 'cb_supplier'):
                self.cb_supplier.setEnabled(False)
                self.cb_supplier.setToolTip(tr("procurement.reception_dialog.supplier_locked_existing_tip"))

            from ui.theme_tokens import SECONDARY_OUTLINE_QSS
            self._header_state = "validated_loaded"
            self.btn_validate_ref.setText(tr("procurement.reception_dialog.btn_validated"))
            self.btn_validate_ref.setEnabled(False)
            self.btn_validate_ref.setToolTip(tr("procurement.reception_dialog.btn_validated_loaded_tip"))
            self.btn_validate_ref.setStyleSheet(SECONDARY_OUTLINE_QSS)
            self.btn_unlock_header.setVisible(True)

        self.table_items.setSortingEnabled(False)

        header  = self.reception_data['Header']
        if hasattr(self, 'cb_supplier') and not self.po_data.get('PO_ID'):
            sup_id = header.get('Supplier_ID')
            if sup_id is not None:
                idx_sup = self.cb_supplier.findData(sup_id)
                if idx_sup >= 0:
                    self.cb_supplier.setCurrentIndex(idx_sup)
            if self.br_id:
                self.cb_supplier.setEnabled(False)
        inv_ref = header.get('Supplier_Invoice_Ref') or ''
        self.invoice_ref.setText(inv_ref)
        self.bl_ref.setText(header.get('Supplier_BL_Ref') or '')

        if header.get('Reception_Date'):
            r_date = header['Reception_Date']
            try:
                if isinstance(r_date, str):
                    qdate = QDate.fromString(r_date[:10], "yyyy-MM-dd")
                    if qdate.isValid():
                        self.reception_date.setDate(qdate)
                elif hasattr(r_date, 'year'):
                    self.reception_date.setDate(QDate(r_date.year, r_date.month, r_date.day))
            except Exception:
                pass

        if hasattr(self, 'inp_bon_remise') and hasattr(self, 'cb_bon_remise_type'):
            bon_val = float(header.get('Bon_Discount_Value') or 0.0)
            bon_type = header.get('Bon_Discount_Type') or '%'
            self.inp_bon_remise.blockSignals(True)
            self.cb_bon_remise_type.blockSignals(True)
            self.inp_bon_remise.setValue(bon_val)
            idx_bon_type = self.cb_bon_remise_type.findText(bon_type)
            if idx_bon_type >= 0:
                self.cb_bon_remise_type.setCurrentIndex(idx_bon_type)
            self.inp_bon_remise.blockSignals(False)
            self.cb_bon_remise_type.blockSignals(False)

        self.table_items.setRowCount(0)

        for batch in self.reception_data.get('Batches', []):
            row = self.table_items.rowCount()
            self.table_items.insertRow(row)

            qty      = float(batch.get('Quantity_Initial', 0))
            price    = float(batch.get('Unit_Price_Received', 0))
            sell_p   = float(batch.get('Selling_Price_HT', 0) or 0)
            tax_pct  = float(batch.get('Tax_Rate_Percent', 0))
            disc_pct = float(batch.get('Discount_Percent', 0))

            base_ht   = qty * price
            disc_amt  = base_ht * (disc_pct / 100)
            net_ht    = base_ht - disc_amt
            tva_amt   = net_ht * (tax_pct / 100)
            total_ttc = net_ht + tva_amt
            pu_ttc    = (total_ttc / qty) if qty > 0 else 0

            resolved_barcode = batch.get('Internal_Barcode') or batch.get('Barcode') or '---'
            meta = {
                'Batch_ID':             batch.get('Batch_ID'),
                'Product_ID':           batch.get('Product_ID'),
                'Location_ID':          batch.get('Location_ID'),
                'Location_Name':        batch.get('Location_Name', '---'),
                'Lot_Number':           batch.get('Lot_Number', 'N/A'),
                'Expiry_Date':          str(batch.get('Expiry_Date', '')),
                'Ref_Code':             batch.get('Ref_Code') or batch.get('Primary_Ref') or batch.get('Manuf_Cat_No') or '',
                'Color_Finish':         batch.get('Color_Finish', ''),
                'Qty_Received':         qty,
                'Unit_Price_Received':  price,
                'Selling_Price_HT':     sell_p,
                'Selling_Price_HT_2':   float(batch.get('Selling_Price_HT_2') or 0),
                'Selling_Price_HT_3':   float(batch.get('Selling_Price_HT_3') or 0),
                'Selling_Price_HT_4':   float(batch.get('Selling_Price_HT_4') or 0),
                'Discount_Val':         disc_amt,
                'Discount_Percent':     disc_pct,
                'Tax_Rate_Percent':     tax_pct,
                'Internal_Barcode':     resolved_barcode,
                'Line_Note':            batch.get('Reception_Note', ''),
                'Unit_Label':           batch.get('Stock_Unit', 'U'),
                'factor':               1.0
            }

            display_values = [
                batch.get('Product_Name', '---'),
                meta.get('Color_Finish') or '---',
                resolved_barcode,
                batch.get('Stock_Unit', 'U'),
                format_quantity(qty),
                meta['Lot_Number'],
                meta['Expiry_Date'],
                batch.get('Location_Name', '---'),
                format_money(price, 'DA'),
                format_money(disc_amt, 'DA'),
                format_money(net_ht, 'DA'),
                format_money(tva_amt, 'DA'),
                format_money(pu_ttc, 'DA'),
                format_money(total_ttc, 'DA'),
                '',
                format_money(sell_p, 'DA'),
            ]

            from PySide6.QtWidgets import QTableWidgetItem
            for col, value in enumerate(display_values):
                cell = QTableWidgetItem(str(value))
                cell.setTextAlignment(Qt.AlignCenter)
                self.table_items.setItem(row, col, cell)

            self.table_items.item(row, 0).setData(Qt.UserRole, meta)

        self.update_totals()
        self.table_items.setSortingEnabled(False)

    def load_items_from_db(self):
        """تحديث الجدول من قاعدة البيانات مباشرة لضمان المزامنة."""
        if not hasattr(self, 'br_id') or not self.br_id:
            return
        reception_mgr = self.manager.reception if hasattr(self.manager, 'reception') else self.manager
        details = reception_mgr.get_reception_full_details(self.br_id)
        if details:
            self.reception_data = details
            self.load_reception_data()

    # ------------------------------------------------------------------ #
    #  إضافة / تعديل / حذف                                               #
    # ------------------------------------------------------------------ #
    def add_item_to_table(self):
        """إضافة أو تعديل سطر في الجدول وقاعدة البيانات."""
        try:
            if not self.br_id:
                QMessageBox.warning(
                    self, tr("procurement.reception_dialog.msg_action_required_title"),
                    tr("procurement.reception_dialog.msg_validate_header_before_add")
                )
                self.invoice_ref.setFocus()
                return

            p_data = self.cb_product.currentData()
            loc_id = self.cb_location.get_current_location_id()

            if not p_data:
                QMessageBox.warning(self, tr("procurement.reception_dialog.msg_incomplete_title"), tr("procurement.reception_dialog.msg_select_valid_product"))
                self.cb_product.setFocus()
                return

            qty = float(self.inp_qty.value())
            if qty <= 0:
                QMessageBox.warning(self, tr("procurement.reception_dialog.msg_incomplete_title"), tr("procurement.reception_dialog.msg_qty_gt_zero"))
                self.inp_qty.setFocus()
                return

            lot_num = self.inp_lot.text().strip()
            if not lot_num or lot_num.upper() in ["N/A", "NONE", "NULL", ""]:
                # Lot optionnel : génération automatique d'un identifiant interne pour respecter la contrainte DB NOT NULL
                lot_num = f"LOT-{datetime.now().strftime('%y%m%d%H%M%S')}"

            buy_price = float(self.inp_price.value())
            sell_price = float(self.inp_sell_price.value()) if hasattr(self, 'inp_sell_price') else 0.0
            is_zero_companion = (buy_price == 0.0 and sell_price == 0.0)
            if not is_zero_companion and buy_price <= 0:
                QMessageBox.warning(
                    self, tr("procurement.reception_dialog.msg_incomplete_title"),
                    tr("procurement.reception_dialog.msg_price_gt_zero")
                )
                self.inp_price.setFocus()
                return

            if not is_zero_companion and sell_price <= 0:
                QMessageBox.warning(
                    self, tr("procurement.reception_dialog.msg_incomplete_title"),
                    tr("procurement.reception_dialog.msg_sell_price_gt_zero")
                )
                self.inp_sell_price.setFocus()
                return

            u_id   = self.get_current_user_id()
            mgr    = self.manager.reception if hasattr(self.manager, 'reception') else self.manager

            effective_qty = qty

            if self.current_editing_row != -1:
                old_meta       = self.table_items.item(self.current_editing_row, 0).data(Qt.UserRole)
                barcode_to_save= str(p_data.get('Barcode') or old_meta.get('Internal_Barcode') or '').strip() or None
                chosen_color   = str(old_meta.get('Color_Finish') or '').strip()
                chosen_ref     = str(old_meta.get('Ref_Code') or p_data.get('Primary_Ref') or p_data.get('Manuf_Cat_No') or '').strip()
                sell_p2        = float(old_meta.get('Selling_Price_HT_2') or 0.0)
                sell_p3        = float(old_meta.get('Selling_Price_HT_3') or 0.0)
                sell_p4        = float(old_meta.get('Selling_Price_HT_4') or 0.0)
            else:
                barcode_to_save= str(p_data.get('Barcode') or '').strip() or None
                chosen_color   = ""
                chosen_ref     = str(p_data.get('Primary_Ref') or p_data.get('Manuf_Cat_No') or '').strip()
                sell_p2        = 0.0
                sell_p3        = 0.0
                sell_p4        = 0.0

            current_po_id = self.po_data.get('PO_ID')

            base_line_ht = effective_qty * buy_price
            rem_input = float(self.inp_remise.value())
            if self.cb_remise_type.currentText() == "%":
                disc_pct = rem_input
            else:
                disc_pct = min(100.0, (rem_input / base_line_ht) * 100.0) if base_line_ht > 0 else 0.0

            line_data = {
                "BR_ID":               self.br_id,
                "PO_ID":               current_po_id,
                "Product_ID":          p_data['Product_ID'],
                "Location_ID":         loc_id,
                "Ref_Code":            chosen_ref,
                "Color_Finish":        chosen_color,
                "Quantity_Initial":    effective_qty,
                "Quantity_Current":    effective_qty,
                "Unit_Price_Received": buy_price,
                "Selling_Price_HT":    sell_price,
                "Selling_Price_HT_2":  sell_p2,
                "Selling_Price_HT_3":  sell_p3,
                "Selling_Price_HT_4":  sell_p4,
                "Selling_TVA_Percent": 0.0,
                "Tax_Rate_Percent":    19.0 if self.chk_tva.isChecked() else 0.0,
                "Discount_Percent":    disc_pct,
                "Lot_Number":          lot_num,
                "Expiry_Date":         None,
                "Batch_Note":          self.inp_observation.text().strip(),
                "Internal_Barcode":    barcode_to_save,
                "Created_By":          u_id
            }

            if self.current_editing_row != -1:
                meta = self.table_items.item(self.current_editing_row, 0).data(Qt.UserRole)
                success, msg = mgr.update_reception_line(meta['Batch_ID'], line_data)
            else:
                success, msg = mgr.add_reception_line(line_data)

            if success:
                mgr._recalculate_reception_totals(self.br_id)
                self.load_items_from_db()
                self.clear_inputs()
            else:
                QMessageBox.critical(self, tr("common.error"), msg)

        except Exception as e:
            QMessageBox.critical(self, tr("common.error"), str(e))

    def load_item_for_edit(self):
        try:
            row = self.table_items.currentRow()
            if row < 0:
                QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.reception_dialog.msg_select_row"))
                return

            item_0 = self.table_items.item(row, 0)
            if not item_0:
                return
            meta = item_0.data(Qt.UserRole)
            if not meta:
                return

            p_id = meta.get('Product_ID')
            for i in range(self.cb_product.count()):
                p_data = self.cb_product.itemData(i)
                if p_data and p_data.get('Product_ID') == p_id:
                    self.cb_product.setCurrentIndex(i)
                    break

            qty_display = quantity_to_int(float(meta.get('Qty_Received', 0)))
            self.inp_qty.setValue(qty_display)

            self.chk_tva.setChecked(float(meta.get('Tax_Rate_Percent', 0)) > 0)
            self.inp_price.setValue(float(meta.get('Unit_Price_Received', 0.0)))
            if hasattr(self, 'inp_sell_price'):
                self.inp_sell_price.setValue(float(meta.get('Selling_Price_HT', 0.0)))

            disc_pct = float(meta.get('Discount_Percent', 0) or 0.0)
            disc_val = float(meta.get('Discount_Val', 0.0) or 0.0)
            if disc_pct > 0 and abs(disc_pct - round(disc_pct, 2)) <= 1e-4:
                self.cb_remise_type.setCurrentText("%")
                self.inp_remise.setValue(disc_pct)
            elif disc_val > 0:
                self.cb_remise_type.setCurrentText("DZD")
                self.inp_remise.setValue(round(disc_val, 2))
            else:
                self.cb_remise_type.setCurrentText("%")
                self.inp_remise.setValue(0.0)

            self.inp_lot.setText(str(meta.get('Lot_Number', '')))
            exp_date_str = str(meta.get('Expiry_Date', ''))
            if exp_date_str and exp_date_str not in ['None', 'N/A', '']:
                q_date = QDate.fromString(exp_date_str, "yyyy-MM-dd")
                if q_date.isValid():
                    self.inp_expiry.setDate(q_date)

            location_name = meta.get('Location_Name', '---')
            if meta.get('Location_ID'):
                if not self.select_location_id(meta['Location_ID']):
                    self.cb_location.setCurrentText(location_name)
            else:
                self.cb_location.setCurrentText(location_name)

            self.inp_observation.setText(str(meta.get('Line_Note', '')))

            from ui.theme_tokens import AMBER_OUTLINE_QSS
            self.current_editing_row = row
            self.btn_add.setText(tr("procurement.reception_dialog.btn_save_edit"))
            self.btn_add.setStyleSheet(AMBER_OUTLINE_QSS)
            self.calculate_live_item_ttc()

        except Exception as e:
            QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_dialog.msg_load_edit_error", error=str(e)))

    def delete_selected_row(self):
        row = self.table_items.currentRow()
        if row < 0:
            return

        item_0 = self.table_items.item(row, 0)
        meta   = item_0.data(Qt.UserRole)
        batch_id = meta.get('Batch_ID')
        if not batch_id:
            return

        if QMessageBox.question(
            self, tr("common.confirm"),
            tr("procurement.reception_dialog.msg_confirm_delete"),
            QMessageBox.Yes | QMessageBox.No
        ) == QMessageBox.Yes:
            mgr = self.get_reception_mgr()
            success, msg = mgr.delete_reception_line(batch_id)
            if success:
                mgr._recalculate_reception_totals(self.br_id)
                self.load_items_from_db()
                if self.current_editing_row != -1:
                    self.clear_inputs()
            else:
                QMessageBox.warning(self, tr("procurement.reception_dialog.msg_action_impossible_title"), msg)

    # ------------------------------------------------------------------ #
    #  الطباعة                                                             #
    # ------------------------------------------------------------------ #
    def print_selected_labels(self):
        rows = set(index.row() for index in self.table_items.selectedIndexes())
        if not rows:
            return
        for row in rows:
            meta         = self.table_items.item(row, 0).data(Qt.UserRole)
            product_name = (meta.get('Product_Name') if meta else None) or self.table_items.item(row, 0).text()
            barcode_val  = (meta.get('Internal_Barcode') if meta else None) or self.table_items.item(row, 2).text()
            lot          = (meta.get('Lot_Number') if meta else None) or self.table_items.item(row, 5).text()
            expiry       = (meta.get('Expiry_Date') if meta else None) or self.table_items.item(row, 6).text()
            ref_code     = str((meta.get('Primary_Ref') or meta.get('Manuf_Cat_No') or meta.get('Reference') or '') if meta else '').strip()
            qty          = int(meta.get('Qty_Received', 1))
            copies, ok   = QInputDialog.getInt(self, tr("procurement.reception_dialog.print_title"), tr("procurement.reception_dialog.print_copies_prompt", product=product_name), qty, 1, 1000)
            if ok:
                self.printer.print_label(product_name, barcode_val, lot, expiry, copies, ref_code=ref_code)

    def open_bulk_print_dialog(self):
        """فتح نافذة الطباعة الجماعية."""
        if self.table_items.rowCount() == 0:
            QMessageBox.information(self, tr("procurement.reception_dialog.msg_info_title"), tr("procurement.reception_dialog.msg_empty_list"))
            return

        items_to_process = []
        for row in range(self.table_items.rowCount()):
            item_0 = self.table_items.item(row, 0)
            if not item_0:
                continue
            meta = item_0.data(Qt.UserRole)
            if meta:
                meta['Product_Name'] = item_0.text()
                items_to_process.append(meta)

        dlg = BulkBarcodeSelectionDialog(items_to_process, self)
        if dlg.exec():
            selected     = dlg.get_items_to_print()
            total_labels = 0
            for index, item in enumerate(selected):
                qty    = int(item.get('Qty_Received', 1))
                name   = item.get('Product_Name', tr("procurement.reception_dialog.unknown_product"))
                barcode= item.get('Internal_Barcode', '')
                lot    = item.get('Lot_Number', '')
                expiry = str(item.get('Expiry_Date', ''))
                ref_code = str(item.get('Primary_Ref') or item.get('Manuf_Cat_No') or item.get('Reference') or '').strip()
                if qty > 0:
                    self.printer.print_label(name, barcode, lot, expiry, qty, ref_code=ref_code)
                    total_labels += qty
                if index < len(selected) - 1:
                    self.printer.print_label("----------------", "   ", "---", "---", 1)

            QMessageBox.information(
                self, tr("common.done"), tr("procurement.reception_dialog.msg_print_done", count=total_labels)
            )

    # ------------------------------------------------------------------ #
    #  مساعدات                                                             #
    # ------------------------------------------------------------------ #
    def select_location_id(self, location_id):
        try:
            if location_id is None:
                return False
            for i in range(self.cb_location.count()):
                if self.cb_location.itemData(i) == location_id:
                    self.cb_location.setCurrentIndex(i)
                    return True
            return False
        except Exception:
            return False

    def get_reception_mgr(self):
        return self.manager.reception if hasattr(self.manager, 'reception') else self.manager

    def get_current_user_id(self):
        u_id          = None
        parent_widget = self.parent()
        while parent_widget:
            if hasattr(parent_widget, 'current_user') and isinstance(parent_widget.current_user, dict):
                u_id = parent_widget.current_user.get('User_ID')
                break
            parent_widget = parent_widget.parent()
        if u_id is None and hasattr(self.manager, 'current_user_id'):
            u_id = self.manager.current_user_id
        return u_id

    def is_barcode_exists_in_table(self, barcode):
        for row in range(self.table_items.rowCount()):
            item = self.table_items.item(row, 2)
            if item and item.text() == barcode:
                return True
            meta_item = self.table_items.item(row, 0)
            if meta_item:
                meta = meta_item.data(Qt.UserRole)
                if meta and meta.get('Internal_Barcode') == barcode:
                    return True
        return False

    def generate_internal_barcode(self):
        """Return the selected product's Master Data barcode (no automatic per-reception generation)."""
        p_data = self.cb_product.currentData() if hasattr(self, 'cb_product') else None
        if isinstance(p_data, dict):
            bc = str(p_data.get('Barcode') or '').strip()
            if bc:
                return bc
        return None

    def clear_inputs(self):
        self.cb_product.setCurrentIndex(0)
        self.cb_location.setCurrentIndex(0)
        self.inp_lot.clear()
        self.inp_qty.setValue(1)
        self.inp_price.setValue(0.0)
        self.inp_price_ttc.setValue(0.0)
        if hasattr(self, 'inp_sell_price'):
            self.inp_sell_price.setValue(0.0)
        self.inp_remise.setValue(0.0)
        self.inp_observation.clear()
        self.inp_expiry.setDate(QDate.currentDate().addYears(2))
        self.chk_tva.setChecked(False)
        self.current_editing_row = -1
        self.btn_add.setText(tr("procurement.reception_dialog.btn_add"))
        self.btn_add.setStyleSheet("")
        self.cb_product.setFocus()

    def is_input_dirty(self):
        return (
            self.cb_product.currentIndex() > 0 or
            self.inp_lot.text().strip() != "" or
            self.inp_price.value() > 0 or
            (hasattr(self, 'inp_sell_price') and self.inp_sell_price.value() > 0)
        )

    def get_reception_data(self):
        if self.table_items.rowCount() == 0:
            return None

        invoice_ref = self.invoice_ref.text().strip()
        bl_ref      = self.bl_ref.text().strip()

        doc_type = "None"
        if invoice_ref and bl_ref: doc_type = "Both"
        elif invoice_ref:          doc_type = "Facture"
        elif bl_ref:               doc_type = "BL"

        items = []
        for r in range(self.table_items.rowCount()):
            meta = self.table_items.item(r, 0).data(Qt.UserRole)
            if meta:
                items.append(meta)

        self.update_totals()

        header_data = {
            "BR_ID":               self.br_id,
            "PO_ID":               self.po_data.get('PO_ID'),
            "Supplier_ID":         self.po_data.get('Supplier_ID'),
            "Supplier_Invoice_Ref":invoice_ref or None,
            "Supplier_BL_Ref":     bl_ref or None,
            "Document_Type":       doc_type,
            "Reception_Date":      self.reception_date.date().toPyDate(),
            "Invoice_Total_HT":    round(self.total_ht_val, 2),
            "Invoice_Total_TVA":   round(self.total_tva_val, 2),
            "Invoice_Total_TTC":   round(self.total_ttc_val, 2),
            "Total_Discount":      round(self.total_remise_val, 2)
        }
        return header_data, items

    def highlight_target_row(self):
        if not self.target_batch_id:
            return
        found_row = -1
        for row in range(self.table_items.rowCount()):
            item = self.table_items.item(row, 0)
            if not item:
                continue
            meta = item.data(Qt.UserRole)
            if meta and meta.get('Batch_ID') == self.target_batch_id:
                found_row = row
                break

        if found_row != -1:
            from PySide6.QtWidgets import QAbstractItemView
            self.table_items.selectRow(found_row)
            self.table_items.scrollToItem(
                self.table_items.item(found_row, 0),
                QAbstractItemView.PositionAtCenter
            )
            green_brush = QColor("#d4edda")
            for col in range(self.table_items.columnCount()):
                cell = self.table_items.item(found_row, col)
                if cell:
                    cell.setBackground(green_brush)
                    f = cell.font()
                    f.setBold(True)
                    cell.setFont(f)
