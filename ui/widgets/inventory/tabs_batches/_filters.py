# ui/widgets/inventory/tabs_batches/_filters.py
"""
تحميل البيانات من قاعدة البيانات وتطبيق الفلاتر المحلية
"""

import logging
import time
from datetime import datetime, date

from i18n import tr
from ui.formatting import format_money, format_quantity, quantity_to_int


# ---------------------------------------------------------------------------
# تحميل البيانات
# ---------------------------------------------------------------------------

def load_data(self):
    """جلب كامل البيانات من قاعدة البيانات ثم تطبيق الفلاتر"""
    try:
        status_code = self.combo_status.currentData()
        status_txt  = self.combo_status.currentText()
        search_text = self.search_input.text().strip()
        fetch_zero  = (status_code in ("zero", "waste") or "Épuisé" in status_txt or "Rebuts" in status_txt) or (len(search_text) > 0)

        # حفظ الصف المحدد حالياً للعودة إليه بعد التحديث
        selected_batch_id = None
        if self.table.currentRow() >= 0:
            item = self.table.item(self.table.currentRow(), 0)
            if item:
                data = item.data(0x0100)  # Qt.UserRole
                if data:
                    selected_batch_id = data.get('Batch_ID')

        self.all_data = self.manager.batches.get_all_batches_with_details(
            include_zero_stock=fetch_zero
        )
        if hasattr(self, 'populate_priority_groups'):
            self.populate_priority_groups()
        apply_filters_local(self)
        self._last_load_monotonic = time.monotonic()

        # استعادة التحديد السابق
        if selected_batch_id:
            from PySide6.QtCore import Qt
            for r in range(self.table.rowCount()):
                item = self.table.item(r, 0)
                if item:
                    b_data = item.data(Qt.UserRole)
                    if b_data and b_data.get('Batch_ID') == selected_batch_id:
                        self.table.selectRow(r)
                        break

    except Exception as e:
        logging.error(f"Erreur load_data: {e}")


# ---------------------------------------------------------------------------
# الفلترة المحلية (في الذاكرة)
# ---------------------------------------------------------------------------

def apply_filters_local(self):
    """تطبيق كل الفلاتر على self.all_data وتحديث الجدول"""
    try:
        search_txt   = self.search_input.text().lower().strip()
        loc_id       = self.loc_filter.get_current_location_id()
        family_id    = self.combo_family.currentData()
        manuf_id     = self.combo_manuf.currentData()
        automate_id  = self.combo_automate.currentData()
        supplier_id  = self.combo_supplier.currentData() if hasattr(self, 'combo_supplier') else None
        status_code  = self.combo_status.currentData()
        status_txt   = self.combo_status.currentText()
        is_low_stock = (status_code == "low") or ("Faible" in status_txt)
        is_expired   = "Périmés" in status_txt
        is_soon_exp  = "Bientôt" in status_txt
        is_zero_st   = (status_code == "zero") or ("Épuisé" in status_txt)
        is_waste_st  = (status_code == "waste") or ("Rebuts" in status_txt)
        priority_group = self.combo_priority_group.currentData() if hasattr(self, 'combo_priority_group') else None

        use_exp_date  = self.chk_date_filter.isChecked()
        exp_from      = self.date_from.date().toPython()
        exp_to        = self.date_to.date().toPython()

        use_entry_date = self.chk_entry_filter.isChecked()
        ent_from       = self.date_in_from.date().toPython()
        ent_to         = self.date_in_to.date().toPython()
        current_date   = date.today()

        use_reclamation = getattr(self, 'chk_reclamation', None) and self.chk_reclamation.isChecked()

        temp_filtered = []

        for row in self.all_data:
            qty = float(row.get('Quantity_Current', 0))
            has_waste = bool(row.get('Has_Waste')) or (float(row.get('Quantity_Wasted', 0) or 0) > 0)

            # --- فلتر الحالة ---
            if not is_zero_st and not is_waste_st and qty <= 0:
                continue
            elif is_zero_st and qty > 0:
                continue
            elif is_waste_st and not has_waste:
                continue

            # --- البحث النصي ---
            if search_txt:
                bc_int = str(row.get('Internal_Barcode', '')).lower()
                bc_man = str(row.get('Barcode', '')).lower()
                bc_ext = str(row.get('External_Barcode', '')).lower()
                ref_code = str(row.get('Ref_Code', '') or '').lower()
                prim_ref = str(row.get('Primary_Ref', '') or '').lower()
                all_refs = str(row.get('All_Refs', '') or '').lower()
                cat_no = str(row.get('Manuf_Cat_No', '') or '').lower()
                full   = (
                    f"{row.get('Product_Name', '')} "
                    f"{row.get('Lot_Number', '')} "
                    f"{bc_int} {bc_man} {bc_ext} "
                    f"{ref_code} {prim_ref} {all_refs} {cat_no} "
                    f"{row.get('PO_ID', '')}"
                ).lower()
                if search_txt not in full:
                    continue

            # --- فلاتر القوائم ---
            if loc_id      and row.get('Location_ID')            != loc_id:      continue
            if family_id   and row.get('Family_ID')              != family_id:   continue
            if manuf_id    and row.get('Manuf_ID')               != manuf_id:    continue
            if automate_id and row.get('Preferred_Automate_ID')  != automate_id: continue
            if supplier_id and row.get('Supplier_ID')            != supplier_id: continue

            # --- فلتر المنتجات المفضلة / المجموعات ذات الأولوية ---
            if priority_group == "ALL_PRIORITY":
                grp_val = row.get('POS_Priority_Group')
                if grp_val is None:
                    continue
                try:
                    if int(grp_val) <= 0:
                        continue
                except (ValueError, TypeError):
                    continue
            elif priority_group is not None:
                grp_val = row.get('POS_Priority_Group')
                try:
                    if grp_val is None or int(grp_val) != int(priority_group):
                        continue
                except (ValueError, TypeError):
                    continue

            # --- فلتر الحالة المتقدمة (Seuil / Périmés / Bientôt Exp.) ---
            min_threshold = float(row.get('Minimum_Stock_Level') or 5)
            alert_days    = int(row.get('Alert_Before_Expiry_Days') or 30)

            exp_date_obj = _parse_date(row.get('Expiry_Date'))

            if is_low_stock and qty > min_threshold:
                continue
            elif is_expired and (not exp_date_obj or exp_date_obj >= current_date):
                continue
            elif is_soon_exp:
                if not exp_date_obj:
                    continue
                days_left = (exp_date_obj - current_date).days
                if not (0 <= days_left <= alert_days):
                    continue

            # --- فلتر تاريخ الانتهاء ---
            if use_exp_date:
                if not exp_date_obj or not (exp_from <= exp_date_obj <= exp_to):
                    continue

            # --- فلتر تاريخ الدخول ---
            if use_entry_date:
                entry_val = row.get('Date_Received') or row.get('Created_At')
                e_date    = _parse_date(entry_val)
                if not e_date or not (ent_from <= e_date <= ent_to):
                    continue

            # --- فلتر الشكاوى ---
            if use_reclamation:
                raw_note = row.get('Reception_Note')
                rec = str(raw_note).strip() if raw_note is not None else ""
                if rec.lower() == "none":
                    rec = ""
                if not rec:
                    continue

            temp_filtered.append(row)

        self.filtered_data = temp_filtered

        # --- حساب المجموع الكلي ---
        _update_total_label(self)

        # --- إعادة التحميل ---
        self.table.setRowCount(0)
        self.loaded_count = 0

        if self.current_sort_col != -1:
            from ._table import apply_sorting
            apply_sorting(self)
        else:
            from ._table import load_more_data
            load_more_data(self)

    except Exception as e:
        logging.error(f"Erreur filters: {e}", exc_info=True)


# ---------------------------------------------------------------------------
# مساعدات داخلية
# ---------------------------------------------------------------------------

def _parse_date(val):
    """تحويل قيمة تاريخ متعددة الأنواع إلى date أو None"""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if isinstance(val, str):
        try:
            return datetime.strptime(val[:10], "%Y-%m-%d").date()
        except Exception:
            return None
    return None


def _update_total_label(self):
    """تحديث ملصق القيمة الإجمالية أو إخفاؤه حسب دور المستخدم"""
    total_quantity = 0
    for b in self.filtered_data:
        try:
            total_quantity += max(quantity_to_int(b.get('Quantity_Current', 0)), 0)
        except Exception:
            pass

    self.lbl_total_quantity.setText(
        tr("inventory.batches.bottom.total_qty", qty=format_quantity(total_quantity))
    )
    try:
        role = self.window().current_user.get('Role', 'Technician')
    except Exception:
        role = 'Technician'

    if role == 'Technician':
        self.lbl_total_value.hide()
        return

    total = 0.0
    for b in self.filtered_data:
        try:
            q = float(b.get('Quantity_Current', 0))
            if q > 0:
                p = float(b.get('Unit_Price_Received', 0))
                d = float(b.get('Discount_Percent', 0)) / 100.0
                t = float(b.get('Tax_Rate_Percent', 0)) / 100.0
                total += q * p * (1 - d) * (1 + t)
        except Exception:
            pass

    self.lbl_total_value.setText(tr("inventory.batches.bottom.total_value", val=format_money(total, 'DA')))
    self.lbl_total_value.show()


# ---------------------------------------------------------------------------
# أدوات الفلترة (مرتبطة بـ checkboxes وزر Reset)
# ---------------------------------------------------------------------------

def toggle_date_filter(self, state):
    enabled = (state == 2)
    self.date_from.setEnabled(enabled)
    self.date_to.setEnabled(enabled)
    apply_filters_local(self)


def toggle_entry_filter(self, state):
    enabled = (state == 2)
    self.date_in_from.setEnabled(enabled)
    self.date_in_to.setEnabled(enabled)
    apply_filters_local(self)


def reset_filters(self):
    self.search_input.clear()
    self.loc_filter.setCurrentIndex(0)
    self.combo_family.setCurrentIndex(0)
    self.combo_manuf.setCurrentIndex(0)
    self.combo_automate.setCurrentIndex(0)
    if hasattr(self, 'combo_supplier'):
        self.combo_supplier.setCurrentIndex(0)
    self.combo_status.setCurrentIndex(1)
    self.chk_date_filter.setChecked(False)
    toggle_date_filter(self, 0)
    self.chk_entry_filter.setChecked(False)
    toggle_entry_filter(self, 0)
    if hasattr(self, 'chk_reclamation'):
        self.chk_reclamation.setChecked(False)
    if hasattr(self, 'combo_priority_group'):
        self.combo_priority_group.setCurrentIndex(0)
    load_data(self)
