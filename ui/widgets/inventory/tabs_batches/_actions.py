# ui/widgets/inventory/tabs_batches/_actions.py
"""
إجراءات المستخدم: استهلاك، تحويل، تعديل، ربط FEFO، ومسح باركود
"""

import logging
from datetime import datetime, date
from decimal import Decimal

from PySide6.QtWidgets import QMessageBox, QInputDialog, QDialog
from PySide6.QtCore import Qt

from i18n import is_rtl, tr
from ..dialogs import (
    AdjustmentDialog, WasteDialog, BatchDetailsDialog,
    UnpackTransferDialog, AdminStockAuthDialog, DirectBonRetourDialog
)
from ui.widgets.procurement.reception_dialog import ReceptionDialog
from ..quick_actions import QuickTransferDialog, QuickConsumeDialog
from ui.formatting import format_quantity, quantity_to_int, format_money


def get_current_user_id(self):
    try:
        return self.window().current_user.get('User_ID')
    except Exception:
        return None


def get_current_role(self):
    try:
        main_win = self.window()
        if hasattr(main_win, 'current_user') and main_win.current_user:
            return main_win.current_user.get('Role', 'Technician')
    except Exception:
        pass
    return 'Technician'


# ---------------------------------------------------------------------------
# FEFO
# ---------------------------------------------------------------------------

def check_fefo_compliance(self, current_batch):
    """التحقق من قاعدة FEFO وتحذير المستخدم عند انتهاكها"""
    current_expiry = current_batch.get('Expiry_Date')
    product_id     = current_batch.get('Product_ID')

    if not current_expiry:
        return True

    curr_date = _to_date(current_expiry)
    if curr_date is None:
        return True

    older_batches = [
        b for b in self.all_data
        if (b.get('Batch_ID') != current_batch.get('Batch_ID')
            and b.get('Product_ID') == product_id
            and quantity_to_int(b.get('Quantity_Current', 0)) > 0
            and _to_date(b.get('Expiry_Date')) is not None
            and _to_date(b.get('Expiry_Date')) < curr_date)
    ]

    if not older_batches:
        return True

    older_batches.sort(key=lambda x: str(x.get('Expiry_Date', '')))
    msg = tr("inventory.batches.actions.fefo_msg_header")
    for b in older_batches[:3]:
        msg += tr(
            "inventory.batches.actions.fefo_msg_item",
            lot=b.get('Lot_Number', 'N/A'),
            exp=str(b.get('Expiry_Date'))[:10],
        )

    reply = QMessageBox.question(
        self, tr("inventory.batches.actions.fefo_title"), msg,
        QMessageBox.Yes | QMessageBox.No, QMessageBox.No
    )
    return reply == QMessageBox.Yes


def _to_date(val):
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


# ---------------------------------------------------------------------------
# إجراءات الجدول الرئيسية
# ---------------------------------------------------------------------------

def on_cell_clicked(self, row, col):
    """فتح حوار تعديل الشكوى فقط عند النقر على خلية الشكوى (العمود 21)"""
    if col == 21:
        item = self.table.item(row, 0)
        if item:
            batch_data = item.data(Qt.UserRole)
            if batch_data:
                self.edit_reclamation(batch_data)

def on_vertical_header_clicked(self, logicalIndex):
    """فتح حوار الشكوى عند النقر على الأيقونة الدائرية في الشريط الجانبي فقط إذا كان الصف يحتوي على شكوى"""
    try:
        item = self.table.item(logicalIndex, 0)
        if item:
            batch_data = item.data(Qt.UserRole)
            if batch_data:
                raw_note = batch_data.get('Reception_Note')
                note = str(raw_note).strip() if raw_note is not None else ""
                if note and note.lower() not in ("none", "null"):
                    self.edit_reclamation(batch_data)
    except Exception as e:
        logging.error(f"Error handling vertical header click: {e}")

def edit_reclamation(self, batch_data):
    """تعديل ملاحظة/شكوى الاستلام (Réclamation) للوط"""
    raw_note = batch_data.get('Reception_Note')
    current_note = str(raw_note).strip() if raw_note is not None else ""
    if current_note.lower() == "none":
        current_note = ""

    new_note, ok = QInputDialog.getMultiLineText(
        self,
        tr("inventory.batches.actions.edit_rec_title"),
        tr("inventory.batches.actions.edit_rec_prompt"),
        current_note
    )
    if ok:
        new_note = new_note.strip()
        batch_id = batch_data.get('Batch_ID')
        if self.manager.batches.update_batch_reception_note(batch_id, new_note):
            self.load_data()
            self.data_changed.emit()
            QMessageBox.information(self, tr("common.success"), tr("inventory.batches.actions.edit_rec_success"))
        else:
            QMessageBox.warning(self, tr("common.error"), tr("inventory.batches.actions.edit_rec_error"))

def _require_admin_auth(self, action_label: str, batch_data: dict):
    """التحقق من صلاحية حساب المسؤول (Admin) قبل تنفيذ السحب أو التعديل."""
    item_summary = f"{batch_data.get('Product_Name', '---')} (Lot: {batch_data.get('Lot_Number', '---')})"
    auth_dlg = AdminStockAuthDialog(
        action_label=action_label,
        item_summary=item_summary,
        data_manager=self.manager,
        parent=self,
    )
    if auth_dlg.exec() == QDialog.Accepted and auth_dlg.approved:
        return auth_dlg.admin_user_id
    return None


def direct_use_process(self):
    """سحب مباشر من اللوط المحدد (يتطلب مصادقة حساب Admin)"""
    row_idx = self.table.currentRow()
    if row_idx < 0:
        QMessageBox.warning(self, tr("inventory.common.selection_title"), tr("inventory.batches.actions.select_batch"))
        return

    batch_data = self.table.item(row_idx, 0).data(Qt.UserRole)
    if not check_fefo_compliance(self, batch_data):
        return

    max_qty = quantity_to_int(batch_data.get('Quantity_Current', 0))
    if max_qty <= 0:
        return

    admin_user_id = _require_admin_auth(self, tr("inventory.batches.actions.stock_out_title"), batch_data)
    if admin_user_id is None:
        return

    qty, ok = QInputDialog.getInt(
        self, tr("inventory.batches.actions.sortie_title"),
        tr("inventory.batches.actions.sortie_qty_prompt", max_qty=format_quantity(max_qty)), 1, 1, max_qty, 1
    )
    if ok:
        if self.manager.batches.direct_consume_batch_unit(
            batch_data['Batch_ID'], qty, user_id=admin_user_id
        ):
            self.load_data()
            self.data_changed.emit()


def adjust_stock(self):
    """تعديل كمية اللوط (يتطلب مصادقة حساب Admin)"""
    row = self.table.currentRow()
    if row < 0:
        return
    data = self.table.item(row, 0).data(Qt.UserRole)
    admin_user_id = _require_admin_auth(self, tr("inventory.batches.actions.adjust_stock_title"), data)
    if admin_user_id is None:
        return

    dlg  = AdjustmentDialog(data, self.manager.waste_reasons.get_all_reasons(), self)
    if dlg.exec():
        d = dlg.get_data()
        if self.manager.batches.adjust_batch_quantity(
            d['Batch_ID'], d['Qty_Change'], 'Adjustment',
            d['Reason_ID'], admin_user_id
        ):
            self.load_data()
            self.data_changed.emit()


def create_direct_bon_retour(self, batch_data: dict):
    """إنشاء Bon de Retour / Avoir مباشرة من المخزون الحالي وربطه بـ Bon de Réception."""
    if not batch_data:
        return
    if not batch_data.get('Supplier_ID'):
        QMessageBox.warning(self, tr("inventory.batches.actions.missing_supplier_title"), tr("inventory.batches.actions.missing_supplier_msg"))
        return

    max_qty = quantity_to_int(batch_data.get('Quantity_Current', 0))
    if max_qty <= 0:
        QMessageBox.warning(self, tr("inventory.batches.actions.insufficient_stock_title"), tr("inventory.batches.actions.zero_stock_msg"))
        return

    dlg = DirectBonRetourDialog(batch_data, parent=self)
    if dlg.exec() != QDialog.Accepted:
        return

    qty_ret = dlg.get_qty()
    base_price = float(batch_data.get('Unit_Price_Received') or 0.0)
    disc_pct = float(batch_data.get('Discount_Percent') or 0.0)
    unit_price = base_price * (1.0 - disc_pct / 100.0)
    total_amount = round(unit_price * qty_ret, 2)

    cn_ref = f"AV-DIR-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    header_data = {
        "Supplier_ID": batch_data["Supplier_ID"],
        "Credit_Note_Ref": cn_ref,
        "Credit_Date": date.today().strftime("%Y-%m-%d"),
        "Type": "Return_Goods",
        "Total_Amount_HT": total_amount,
        "Total_TVA": 0.0,
        "Total_Amount_TTC": total_amount,
        "Notes": tr("inventory.batches.actions.bon_retour_note", lot=batch_data.get('Lot_Number', '---')),
        "BR_ID": batch_data.get("BR_ID"),
    }
    items = [{
        "Product_ID": batch_data["Product_ID"],
        "Batch_ID": batch_data["Batch_ID"],
        "Lot_Number": batch_data.get("Lot_Number"),
        "Expiry_Date": batch_data.get("Expiry_Date"),
        "Qty_Returned": qty_ret,
        "Unit_Price": unit_price,
    }]

    credit_mgr = getattr(self.manager, "credit_notes", None)
    if not credit_mgr:
        QMessageBox.critical(self, tr("common.error"), tr("inventory.batches.actions.credit_mgr_missing"))
        return

    success, msg = credit_mgr.create_credit_note(header_data, items, user_id=get_current_user_id(self))
    if success:
        QMessageBox.information(
            self,
            tr("inventory.batches.actions.bon_retour_created_title"),
            tr("inventory.batches.actions.bon_retour_created_msg", ref=cn_ref),
        )
        self.load_data()
        self.data_changed.emit()
    else:
        QMessageBox.warning(self, tr("common.error"), tr("inventory.batches.actions.bon_retour_error", msg=msg))


def waste_batch(self):
    """إضافة اللوط إلى الفاقد (Rebut)"""
    row = self.table.currentRow()
    if row < 0:
        return
    data = self.table.item(row, 0).data(Qt.UserRole)
    dlg  = WasteDialog(data, self.manager.waste_reasons.get_all_reasons(), 'Batch', self)
    if dlg.exec():
        d = dlg.get_data()
        if self.manager.batches.adjust_batch_quantity(
            d['Source_ID'], -abs(float(d['Qty_Wasted'])),
            'Waste', d['Reason_ID'], get_current_user_id(self)
        ):
            self.load_data()
            self.data_changed.emit()


def show_batch_details(self, *args):
    """عرض نافذة تفاصيل المنتوج والدفعة (عبر النقر المزدوج أو زر التفاصيل أو قائمة السياق)"""
    row = -1
    if args and hasattr(args[0], "row") and callable(args[0].row):
        try:
            if not hasattr(args[0], "isValid") or args[0].isValid():
                row = int(args[0].row())
        except Exception:
            row = -1
    if row < 0:
        row = self.table.currentRow()
    if row < 0:
        QMessageBox.information(self, tr("common.warning"), tr("inventory.batches.actions.select_batch"))
        return
    item = self.table.item(row, 0)
    batch_data = item.data(Qt.UserRole) if item else None
    if not batch_data:
        return

    dialog = BatchDetailsDialog(batch_data, self)
    dialog.exec()


def show_split_products_dialog(self, batch_data=None):
    """عرض المنتوجين المرتبطين (INT و EXT) ضمن المنتج المقسم (SPLITE) الظاهر في Stock Actuel."""
    if not batch_data:
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, tr("common.warning"), tr("inventory.batches.actions.select_batch"))
            return
        item = self.table.item(row, 0)
        batch_data = item.data(Qt.UserRole) if item else None
    if not batch_data:
        return

    from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QHeaderView, QPushButton
    from ui.formatting import format_money, format_quantity
    from ui.icons import apply_button_icon
    from ui.theme_tokens import CLEAN_TABLE_QSS, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, CARD_BG, TEXT_PRIMARY
    from ui.navigation_permissions import has_permission
    from ._table import get_widget_user

    prod_mgr = getattr(self.manager, "products", None)
    details = prod_mgr.get_split_pair_stock_details(
        int(batch_data.get("Product_ID") or 0),
        supplier_id=batch_data.get("Supplier_ID"),
    ) if prod_mgr else {"is_split": False, "items": []}

    if not details.get("is_split") or not details.get("items"):
        QMessageBox.information(
            self,
            tr("inventory.batches.split_dialog.title"),
            tr("inventory.batches.split_dialog.not_split_msg"),
        )
        return

    user = get_widget_user(self)
    show_fin = has_permission(user, "tab_inv_financials") if user else True

    dlg = QDialog(self)
    dlg.setWindowTitle(tr("inventory.batches.split_dialog.title"))
    dlg.setModal(True)
    dlg.resize(740, 310)
    dlg.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
    dlg.setStyleSheet(f"QDialog {{ background-color: {CARD_BG}; }} QLabel {{ color: {TEXT_PRIMARY}; }}")

    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(16, 16, 16, 16)
    lay.setSpacing(12)

    lbl_hdr = QLabel(tr("inventory.batches.split_dialog.header", name=details.get("base_name") or batch_data.get("Product_Name", "")))
    lbl_hdr.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F766E;")
    lay.addWidget(lbl_hdr)

    cols = 7 if show_fin else 5
    tbl = QTableWidget(len(details["items"]), cols)
    tbl.setStyleSheet(CLEAN_TABLE_QSS)
    tbl.setEditTriggers(QTableWidget.NoEditTriggers)
    tbl.setSelectionBehavior(QTableWidget.SelectRows)
    tbl.verticalHeader().setVisible(False)
    tbl.verticalHeader().setDefaultSectionSize(38)
    headers = [
        tr("inventory.batches.split_dialog.col_role"),
        tr("inventory.batches.split_dialog.col_name"),
        tr("inventory.batches.split_dialog.col_barcode"),
        tr("inventory.batches.split_dialog.col_ref"),
        tr("inventory.batches.split_dialog.col_stock"),
    ]
    if show_fin:
        headers.extend([
            tr("inventory.batches.split_dialog.col_buy"),
            tr("inventory.batches.split_dialog.col_sell"),
        ])
    tbl.setHorizontalHeaderLabels(headers)
    hdr = tbl.horizontalHeader()
    hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
    hdr.setSectionResizeMode(1, QHeaderView.Stretch)
    hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
    hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
    hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
    if show_fin:
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)

    for r_idx, it in enumerate(details["items"]):
        tbl.setItem(r_idx, 0, QTableWidgetItem(str(it.get("Split_Role") or "")))
        tbl.setItem(r_idx, 1, QTableWidgetItem(str(it.get("Product_Name") or "")))
        tbl.setItem(r_idx, 2, QTableWidgetItem(str(it.get("Barcode") or "")))
        tbl.setItem(r_idx, 3, QTableWidgetItem(str(it.get("Manuf_Cat_No") or "---")))
        tbl.setItem(r_idx, 4, QTableWidgetItem(format_quantity(float(it.get("Stock_Qty") or 0))))
        if show_fin:
            tbl.setItem(r_idx, 5, QTableWidgetItem(format_money(float(it.get("Buy_Price") or 0), "DA")))
            tbl.setItem(r_idx, 6, QTableWidgetItem(format_money(float(it.get("Sell_Price") or 0), "DA")))

    lay.addWidget(tbl, 1)

    btns = QHBoxLayout()
    btns.addStretch()
    btn_print = QPushButton(tr("inventory.batches.split_dialog.btn_print_pair"))
    apply_button_icon(btn_print, "label_tag", 15)
    btn_print.setMinimumHeight(34)
    btn_print.setStyleSheet(PRIMARY_CTA_QSS)
    btn_print.clicked.connect(lambda: (dlg.accept(), self.print_batch_label()))

    btn_close = QPushButton(tr("inventory.batches.split_dialog.btn_close"))
    apply_button_icon(btn_close, "close_slate", 15)
    btn_close.setMinimumHeight(34)
    btn_close.setStyleSheet(SLATE_OUTLINE_QSS)
    btn_close.clicked.connect(dlg.reject)

    btns.addWidget(btn_print)
    btns.addWidget(btn_close)
    lay.addLayout(btns)
    dlg.exec()


# ---------------------------------------------------------------------------
# إجراءات النقل والاستهلاك السريع
# ---------------------------------------------------------------------------

def open_quick_transfer(self, batch_data):
    """فتح نافذة التحويل السريع وتنفيذ العملية"""
    dialog = QuickTransferDialog(batch_data, self.manager.locations, self)

    if not dialog.exec():
        return

    data    = dialog.get_data()
    dest_id = data['dest_id']
    qty     = data['qty']

    if not dest_id:
        QMessageBox.warning(self, tr("common.error"), tr("inventory.batches.actions.select_dest"))
        return
    if str(dest_id) == str(batch_data.get('Location_ID')):
        QMessageBox.warning(self, tr("common.error"), tr("inventory.batches.actions.same_dest"))
        return

    try:
        success = self.manager.batches.transfer_batch_location(
            batch_data['Batch_ID'], dest_id, qty,
            user_id=get_current_user_id(self)
        )
        if success:
            self.load_data()
            self.data_changed.emit()
        else:
            QMessageBox.critical(self, tr("common.error"), tr("inventory.common.db_fail"))
    except Exception as e:
        logging.error(f"Quick Transfer Error: {e}")
        QMessageBox.critical(self, tr("common.error"), tr("inventory.common.tech_error_short", error=e))


def unpack_and_transfer_batch(self, batch_data):
    """فتح نافذة Déconditionner / Transférer en unité détail وتنفيذ العملية"""
    if not batch_data:
        QMessageBox.warning(self, tr("inventory.common.selection_title"), tr("inventory.batches.actions.select_batch"))
        return

    curr_qty = quantity_to_int(batch_data.get('Quantity_Current', 0))
    if curr_qty <= 0:
        QMessageBox.warning(self, tr("inventory.batches.actions.stock_exhausted_title"), tr("inventory.batches.actions.stock_exhausted_msg"))
        return

    prod_mgr = getattr(self.manager, 'products', None)
    batch_mgr = getattr(self.manager, 'batches', None)
    dialog = UnpackTransferDialog(
        batch_data,
        self.manager.locations,
        product_manager=prod_mgr,
        batch_manager=batch_mgr,
        parent=self
    )
    if not dialog.exec():
        return

    data = dialog.get_data()
    try:
        selling_p = Decimal(str(data['selling_price_ht'])) if data.get('selling_price_ht') is not None else None
        success, err_msg, res_data = self.manager.batches.unpack_and_transfer_batch(
            batch_id=batch_data['Batch_ID'],
            new_location_id=data['dest_id'],
            qty_to_unpack=data['qty_to_unpack'],
            conversion_factor=data['conversion_factor'],
            target_unit=data['target_unit'],
            custom_barcode=data.get('custom_barcode'),
            custom_selling_price_ht=selling_p,
            source_unit=data.get('source_unit'),
            user_id=get_current_user_id(self)
        )

        if success:
            if data.get('print_label') and res_data and hasattr(self.manager, 'printer') and self.manager.printer:
                try:
                    copies = int(data.get('print_copies', 1))
                    self.manager.printer.print_label(
                        res_data['product_name'],
                        res_data['barcode'],
                        res_data['lot_number'],
                        str(res_data['expiry_date'])[:10] if res_data.get('expiry_date') else '---',
                        copies,
                        ref_code=res_data.get('ref') or res_data.get('Manuf_Cat_No') or '',
                    )
                except Exception as pe:
                    logging.warning(f"Erreur impression étiquette après déconditionnement : {pe}")

            self.load_data()
            self.data_changed.emit()

            selling_str = format_money(float(res_data.get('selling_price_ht', 0)), 'DA')
            info_msg = tr(
                "inventory.batches.actions.unpack_success_html",
                qty=res_data['qty'],
                unit=res_data['unit'],
                barcode=res_data['barcode'],
                price=selling_str,
            )
            QMessageBox.information(self, tr("common.success"), info_msg)
        else:
            QMessageBox.critical(self, tr("common.error"), err_msg or tr("inventory.batches.actions.unpack_failed"))
    except Exception as e:
        logging.error(f"Unpack & Transfer Error: {e}")
        QMessageBox.critical(self, tr("common.error"), tr("inventory.common.tech_error_short", error=e))


def open_quick_consume(self, batch_data):
    """فتح نافذة الاستهلاك السريع وتنفيذ العملية"""
    dialog = QuickConsumeDialog(batch_data, self)

    if not dialog.exec():
        return

    qty = dialog.get_qty()
    try:
        if not check_fefo_compliance(self, batch_data):
            return
        success = self.manager.batches.direct_consume_batch_unit(
            batch_data['Batch_ID'], qty,
            user_id=get_current_user_id(self)
        )
        if success:
            self.load_data()
            self.data_changed.emit()
        else:
            QMessageBox.critical(self, tr("common.error"), tr("inventory.batches.actions.op_failed"))
    except Exception as e:
        logging.error(f"Quick Consume Error: {e}")
        QMessageBox.critical(self, tr("common.error"), tr("inventory.common.tech_error_short", error=e))


# ---------------------------------------------------------------------------
# التاريخ والسجل
# ---------------------------------------------------------------------------

def go_to_history(self, product_name):
    if product_name:
        self.request_product_history.emit(str(product_name))


def go_to_product_receptions(self, product_id, product_name=""):
    """الانتقال إلى قائمة وصول الاستلام مفلترة لعرض الوصولات التي تحتوي على هذا المنتوج."""
    if product_id:
        self.request_product_receptions.emit(int(product_id), str(product_name or ""))


def open_history_via_barcode(self):
    row = self.table.currentRow()
    if row < 0:
        QMessageBox.warning(self, tr("inventory.common.selection_title"), tr("inventory.batches.actions.select_product"))
        return

    item = self.table.item(row, 0)
    if not item:
        return
    batch_data = item.data(Qt.UserRole)
    if not batch_data:
        return

    search_term = (
        batch_data.get('Internal_Barcode')
        or batch_data.get('Barcode')
        or batch_data.get('Product_Name')
    )
    if search_term:
        self.request_product_history.emit(str(search_term))
    else:
        QMessageBox.warning(self, tr("common.error"), tr("inventory.batches.actions.no_search_data"))


def go_to_reception(self, br_id, target_batch_id=None):
    """فتح وصل الاستلام المرتبط باللوط وتحديد السطر الصحيح"""
    try:
        reception_data = self.manager.reception.get_reception_full_details(br_id)
        if not reception_data or not reception_data.get('Header'):
            QMessageBox.warning(self, tr("common.error"), tr("inventory.batches.actions.reception_not_found"))
            return

        # --- بداية التعديل الذكي للبحث عن السطر الأصلي ---
        if target_batch_id:
            # التحقق مما إذا كان اللوط موجوداً ضمن اللوطات الأصلية للوصل
            valid_ids = [b['Batch_ID'] for b in reception_data.get('Batches', [])]

            if target_batch_id not in valid_ids:
                # إذا لم يكن موجوداً (يعني أنه منتج محول)، نجلبه من بيانات الجدول الحالية
                clicked_batch = next((b for b in self.all_data if b.get('Batch_ID') == target_batch_id), None)

                if clicked_batch:
                    clicked_barcode = str(clicked_batch.get('Internal_Barcode') or '').strip()
                    clicked_lot = str(clicked_batch.get('Lot_Number') or '').strip()

                    if clicked_barcode:
                        parent_batch = next(
                            (b for b in reception_data.get('Batches', [])
                             if b['Product_ID'] == clicked_batch['Product_ID']
                             and str(b.get('Internal_Barcode') or '').strip() == clicked_barcode),
                            None
                        )
                    else:
                        parent_batch = next(
                            (b for b in reception_data.get('Batches', [])
                             if b['Product_ID'] == clicked_batch['Product_ID']
                             and clicked_lot
                             and str(b.get('Lot_Number') or '').strip() == clicked_lot),
                            None
                        )

                    if parent_batch:
                        # استبدال المعرف بمعرف اللوط الأصلي ليتم تلوينه في الواجهة
                        target_batch_id = parent_batch['Batch_ID']
        # --- نهاية التعديل ---

        header = reception_data['Header']
        po_data = {
            'PO_ID':        header.get('PO_ID'),
            'Supplier_ID':  header.get('Supplier_ID'),
            'Supplier_Name': header.get('Supplier_Name') or tr("inventory.batches.actions.unknown_supplier"),
        }

        dialog = ReceptionDialog(
            po_data=po_data,
            locations_list=self.manager.locations.get_all_locations(),
            location_manager=self.manager.locations,
            manager=self.manager,
            printer_manager=self.manager.printer,
            parent=self,
            edit_mode=True,
            reception_data=reception_data,
            target_batch_id=target_batch_id, # سيتم تمرير المعرف الأصلي الآن إذا كان المنتج محولاً
        )
        dialog.exec()

        try:
            if hasattr(self.manager.db, 'get_raw_connection'):
                self.manager.db.get_raw_connection().commit()
        except Exception:
            pass

        self.load_data()

    except Exception as e:
        logging.error(f"Erreur go_to_reception: {e}")
        QMessageBox.critical(self, tr("common.error"), tr("inventory.batches.actions.tech_err", error=str(e)))

# ---------------------------------------------------------------------------
# مسح الباركود
# ---------------------------------------------------------------------------

def handle_barcode_scan(self):
    txt = self.search_input.text().strip().lower()
    if not txt:
        return
    found_rows = []
    for r in range(self.table.rowCount()):
        data = self.table.item(r, 0).data(Qt.UserRole)
        bc1  = str(data.get('Internal_Barcode', '')).lower()
        bc2  = str(data.get('Barcode', '')).lower()
        bc3  = str(data.get('External_Barcode', '')).lower()
        bc4  = str(data.get('Split_Partner_Barcode', '')).lower()
        if txt in (bc1, bc2, bc3, bc4) and txt:
            found_rows.append(r)

    if len(found_rows) == 1:
        self.table.selectRow(found_rows[0])
        self.table.scrollToItem(self.table.item(found_rows[0], 0))
        self.search_input.selectAll()


def open_quick_add(self):
    """فتح نافذة الإضافة السريعة وتنفيذ الإضافة"""
    from .quick_add_dialog import QuickAddDialog
    dialog = QuickAddDialog(self.manager, self)

    if dialog.exec():
        data = dialog.get_data()
        success = self.manager.batches.add_direct_batch(
            data,
            user_id=get_current_user_id(self)
        )

        if success:
            if data.get('Print_Label') and data.get('Generated_Barcode'):
                self.manager.printer.print_label(
                    data['Product_Name'],
                    data['Generated_Barcode'],
                    data['Lot_Number'],
                    str(data['Expiry_Date']),
                    data['Quantity'],
                    ref_code=data.get('Ref_Code') or data.get('Manuf_Cat_No') or data.get('Reference') or '',
                )
            self.load_data()
            self.data_changed.emit()
        else:
            QMessageBox.critical(self, tr("common.error"), tr("inventory.batches.actions.quick_add_failed"))


def open_quick_edit(self):
    """يفتح نافذة التعديل السريع للحصة المحددة (مع قفل القيم الابتدائية للدفعات المرتبطة بـ Bon de Réception)"""
    selected_rows = set(item.row() for item in self.table.selectedItems())
    if not selected_rows or len(selected_rows) != 1:
        QMessageBox.warning(self, tr("inventory.common.selection_title"), tr("inventory.batches.actions.select_one_edit"))
        return

    row = list(selected_rows)[0]
    batch_data = self.table.item(row, 0).data(Qt.UserRole)

    from .quick_add_dialog import QuickAddDialog
    dialog = QuickAddDialog(self.manager, self, batch_data=batch_data)

    if dialog.exec():
        data = dialog.get_data()
        success = self.manager.batches.update_direct_batch(
            batch_data['Batch_ID'],
            data,
            user_id=get_current_user_id(self)
        )
        if success:
            self.load_data()
            self.data_changed.emit()
        else:
            QMessageBox.critical(self, tr("common.error"), tr("inventory.batches.actions.quick_edit_failed"))


def open_modify_sales_prices(self, batch_data=None):
    """Ouvre le dialogue d'ajustement des prix de vente pour le lot sélectionné"""
    if not batch_data:
        selected_rows = set(item.row() for item in self.table.selectedItems())
        if not selected_rows or len(selected_rows) != 1:
            QMessageBox.warning(self, tr("inventory.common.selection_title"), tr("inventory.batches.actions.select_one_price"))
            return
        row = list(selected_rows)[0]
        batch_data = self.table.item(row, 0).data(Qt.UserRole)

    if not batch_data:
        return

    from ui.widgets.inventory.dialogs import ModifySalesPricesDialog
    dialog = ModifySalesPricesDialog(batch_data, self.manager, parent=self)
    if dialog.exec():
        self.load_data()
        self.data_changed.emit()


def open_price_history(self, batch_data=None):
    """Affiche l'historique d'audit des modifications de prix pour le lot / produit"""
    if not batch_data:
        selected_rows = set(item.row() for item in self.table.selectedItems())
        if not selected_rows or len(selected_rows) != 1:
            QMessageBox.warning(self, tr("inventory.common.selection_title"), tr("inventory.batches.actions.select_one_price_hist"))
            return
        row = list(selected_rows)[0]
        batch_data = self.table.item(row, 0).data(Qt.UserRole)

    if not batch_data:
        return

    from ui.widgets.inventory.dialogs import PriceHistoryDialog
    dialog = PriceHistoryDialog(
        manager=self.manager,
        parent=self,
        batch_id=batch_data.get('Batch_ID'),
        product_id=batch_data.get('Product_ID'),
        product_name=batch_data.get('Product_Name', '')
    )
    dialog.exec()


