# ui/widgets/inventory/tabs_batches/_filters.py
"""
تحميل البيانات من قاعدة البيانات وتطبيق الفلاتر المحلية
"""

import logging
import time
from datetime import datetime, date

from i18n import tr
from ui.async_loader import run_async, set_loading
from ui.formatting import format_money, format_quantity, quantity_to_int


# ---------------------------------------------------------------------------
# تحميل البيانات
# ---------------------------------------------------------------------------

def load_data(self):
    """جلب كامل البيانات والفلاتر في عملية خلفية واحدة غير متزامنة ثم تطبيق الفلاتر."""
    load_timer = getattr(self, "_load_timer", None)
    if load_timer is not None and load_timer.isActive():
        load_timer.stop()

    # قراءة كافة مدخلات الواجهة على الخيط الرئيسي قبل بدء الخيط الخلفي
    status_code = self.combo_status.currentData()
    status_txt  = self.combo_status.currentText()
    search_text = self.search_input.text().strip()
    fetch_zero  = (status_code in ("zero", "waste") or "Épuisé" in status_txt or "Rebuts" in status_txt) or (len(search_text) > 0)
    include_automates = hasattr(self, "combo_automate") and not self.combo_automate.isHidden()

    # حفظ الصف المحدد حالياً للعودة إليه بعد التحديث
    selected_batch_id = None
    if self.table.currentRow() >= 0:
        item = self.table.item(self.table.currentRow(), 0)
        if item:
            data = item.data(0x0100)  # Qt.UserRole
            if data:
                selected_batch_id = data.get('Batch_ID')

    mgr = self.manager

    def _fetch():
        from ._combos import fetch_filter_combos_data
        combos_data = fetch_filter_combos_data(mgr, include_automates=include_automates)
        batches = mgr.batches.get_all_batches_with_details(
            include_zero_stock=fetch_zero
        ) or []
        try:
            if hasattr(mgr, 'products') and hasattr(mgr.products, 'get_all_linked_companions_map'):
                link_map = mgr.products.get_all_linked_companions_map() or {}
                by_main = link_map.get("by_main") or {}
                by_comp = link_map.get("by_companion") or {}
                for row in batches:
                    pid = int(row.get('Product_ID') or 0)
                    row['_Linked_Companions'] = by_main.get(pid) or []
                    row['_Linked_Mains'] = by_comp.get(pid) or []
        except Exception as link_err:
            logging.warning(f"Could not attach linked companions map: {link_err}")
        return {"combos": combos_data, "batches": batches}

    def _on_success(payload):
        from ._combos import apply_filter_combos_data
        apply_filter_combos_data(self, payload["combos"])
        self.all_data = payload["batches"]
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

    def _on_error(e):
        logging.error(f"Erreur load_data: {e}")

    run_async(
        self,
        "batches_load",
        _fetch,
        _on_success,
        on_error=_on_error,
        on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
    )


# ---------------------------------------------------------------------------
# الفلترة المحلية (في الذاكرة)
# ---------------------------------------------------------------------------

def _batch_row_value_ttc(row) -> float:
    if row.get('_Grouped_Total_Value_TTC') is not None:
        return float(row['_Grouped_Total_Value_TTC'] or 0.0)
    qty = float(row.get('Quantity_Current', 0) or 0)
    if qty <= 0:
        return 0.0
    p = float(row.get('Unit_Price_Received', 0) or 0)
    d = float(row.get('Discount_Percent', 0) or 0) / 100.0
    t = float(row.get('Tax_Rate_Percent', 0) or 0) / 100.0
    return qty * p * (1 - d) * (1 + t)


def _group_batches_by_product_supplier(rows: list) -> list:
    """تجميع الدفعات التي تخص نفس المنتوج ونفس المورد في سطر واحد منسق."""
    buckets = {}
    order = []
    for row in rows:
        pid = row.get('Product_ID')
        sid = row.get('Supplier_ID')
        key = (
            pid if pid is not None else f"name:{row.get('Product_Name', '')}",
            sid if sid is not None else f"sup:{row.get('Supplier_Name', '')}",
        )
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(row)

    grouped = []
    for key in order:
        group = buckets[key]
        if len(group) == 1:
            single = dict(group[0])
            single['_Grouped_Batches'] = list(group)
            single['_Grouped_Batch_Count'] = 1
            grouped.append(single)
            continue

        sorted_group = sorted(
            group,
            key=lambda b: (
                1 if float(b.get('Quantity_Current', 0) or 0) > 0 else 0,
                str(b.get('Date_Received') or b.get('Created_At') or '')[:19],
                int(b.get('Batch_ID') or 0),
            ),
            reverse=True,
        )
        rep = dict(sorted_group[0])

        total_qty = sum(float(b.get('Quantity_Current', 0) or 0) for b in sorted_group)
        total_reserved = sum(float(b.get('Theoretical_Reserved_Qty', 0) or 0) for b in sorted_group)
        total_avail = 0.0
        for b in sorted_group:
            if b.get('Available_Qty') is not None:
                total_avail += max(0.0, float(b['Available_Qty'] or 0))
            elif b.get('Available_Theoretical_Qty') is not None:
                total_avail += max(0.0, float(b['Available_Theoretical_Qty'] or 0))
            else:
                b_q = float(b.get('Quantity_Current', 0) or 0)
                b_res = float(b.get('Theoretical_Reserved_Qty', 0) or 0)
                total_avail += max(0.0, b_q - b_res)

        total_wasted = sum(float(b.get('Quantity_Wasted', 0) or 0) for b in sorted_group)
        has_waste = any(bool(b.get('Has_Waste')) or float(b.get('Quantity_Wasted', 0) or 0) > 0 for b in sorted_group)

        total_val_ttc = 0.0
        weighted_ht_sum = 0.0
        for b in sorted_group:
            b_q = float(b.get('Quantity_Current', 0) or 0)
            if b_q > 0:
                b_p = float(b.get('Unit_Price_Received', 0) or 0)
                b_d = float(b.get('Discount_Percent', 0) or 0) / 100.0
                b_t = float(b.get('Tax_Rate_Percent', 0) or 0) / 100.0
                weighted_ht_sum += b_q * b_p
                total_val_ttc += b_q * b_p * (1 - b_d) * (1 + b_t)

        rep['Quantity_Current'] = total_qty
        rep['Theoretical_Reserved_Qty'] = total_reserved
        rep['Available_Qty'] = total_avail
        rep['Available_Theoretical_Qty'] = total_avail
        rep['Quantity_Wasted'] = total_wasted
        rep['Has_Waste'] = has_waste
        rep['_Grouped_Total_Value_TTC'] = total_val_ttc
        if total_qty > 0:
            rep['Unit_Price_Received'] = weighted_ht_sum / total_qty
            rep['Discount_Percent'] = 0.0
            rep['Tax_Rate_Percent'] = 0.0
            rep['_Grouped_Unit_Price_TTC'] = total_val_ttc / total_qty

        for sp_key in ('Selling_Price_HT', 'Selling_Price_HT_2', 'Selling_Price_HT_3', 'Selling_Price_HT_4'):
            for b in sorted_group:
                val = float(b.get(sp_key) or 0)
                if val > 0:
                    rep[sp_key] = val
                    break

        po_ids = []
        notes = []
        for b in sorted_group:
            po_val = b.get('PO_ID')
            if po_val is not None and str(po_val).strip() and str(po_val).strip() not in po_ids:
                po_ids.append(str(po_val).strip())
            raw_note = b.get('Reception_Note')
            note = str(raw_note).strip() if raw_note is not None else ""
            if note and note.lower() not in ("none", "null") and note not in notes:
                notes.append(note)

        if len(po_ids) > 1:
            rep['PO_ID'] = ", ".join(po_ids)
        elif len(po_ids) == 1:
            rep['PO_ID'] = po_ids[0]

        rep['Reception_Note'] = " | ".join(notes) if notes else ""
        rep['_Grouped_Batches'] = list(sorted_group)
        rep['_Grouped_Batch_Count'] = len(sorted_group)
        grouped.append(rep)

    return grouped


def apply_filters_local(self):
    """تطبيق كل الفلاتر على self.all_data وتحديث الجدول"""
    try:
        search_txt   = self.search_input.text().lower().strip()
        loc_filter_w = getattr(self, 'loc_filter', None)
        loc_id       = loc_filter_w.get_current_location_id() if (loc_filter_w is not None and not loc_filter_w.isHidden()) else None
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
                bc_part = str(row.get('Split_Partner_Barcode', '') or '').lower()
                raw_name = str(row.get('Raw_Product_Name', '') or '').lower()
                ref_code = str(row.get('Ref_Code', '') or '').lower()
                prim_ref = str(row.get('Primary_Ref', '') or '').lower()
                all_refs = str(row.get('All_Refs', '') or '').lower()
                cat_no = str(row.get('Manuf_Cat_No', '') or '').lower()
                full   = (
                    f"{row.get('Product_Name', '')} {raw_name} "
                    f"{row.get('Lot_Number', '')} "
                    f"{bc_int} {bc_man} {bc_ext} {bc_part} "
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

            # --- فلتر الحالة المتقدمة (Périmés / Bientôt Exp.) ---
            exp_date_obj = _parse_date(row.get('Expiry_Date'))

            if is_expired and (not exp_date_obj or exp_date_obj >= current_date):
                continue
            elif is_soon_exp:
                alert_days = int(row.get('Alert_Before_Expiry_Days') or 30)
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

        grouped_rows = _group_batches_by_product_supplier(temp_filtered)
        if is_low_stock:
            grouped_rows = [
                r for r in grouped_rows
                if float(r.get('Quantity_Current', 0) or 0) <= float(r.get('Minimum_Stock_Level') or 5)
            ]

        self.filtered_data = grouped_rows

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
            total += _batch_row_value_ttc(b)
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
    load_data(self)
