# ui/widgets/inventory/dialogs.py

import datetime
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QLineEdit, QTextEdit, QComboBox, 
    QSpinBox, QHBoxLayout, QPushButton, QLabel, QDialogButtonBox,
    QWidget, QMessageBox, QFrame, QTableWidget, QTableWidgetItem, 
    QHeaderView, QGroupBox, QAbstractItemView, QCheckBox, QDoubleSpinBox,
    QScrollArea, QGridLayout
)
from PySide6.QtCore import QDate, Qt, QTimer, QSize
from PySide6.QtGui import QColor, QFont

from i18n import get_translator, is_rtl, tr
# استيراد BaseDialog
from ui.widgets.master_data.dialogs import BaseDialog
from ui.formatting import format_money, format_quantity, quantity_to_int
from ui.theme_tokens import (
    BRAND_TEAL, BRAND_TEAL_ALT, BRAND_TEAL_TINT, BRAND_TEAL_BORDER,
    CARD_BG, SUBTLE_BG, BORDER_CONTROL, BORDER_HAIRLINE, TEXT_PRIMARY, TEXT_MUTED,
    STATUS_SUCCESS, STATUS_INFO, STATUS_INFO_BG, STATUS_INFO_BORDER,
    STATUS_WARN, STATUS_DANGER,
    CLEAN_TABLE_QSS, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, INPUT_QSS,
    scoped_dialog_qss, scoped_card_qss, set_enabled_with_reason,
)
from decimal import Decimal

# استيراد LocationTreeComboBox
try:
    from .location_tree_combo import LocationTreeComboBox
except ImportError:
    from PySide6.QtWidgets import QComboBox as LocationTreeComboBox

# ==============================================================================
# Classes Utilitaires (أدوات مساعدة لحقول الإدخال)
# ==============================================================================

class BarcodeLineEdit(QLineEdit):
    """حقل إدخال يعالج أرقام لوحة المفاتيح الفرنسية (AZERTY)"""
    def keyPressEvent(self, event):
        azerty_map = {
            Qt.Key_Ampersand: "1", Qt.Key_Eacute: "2", Qt.Key_QuoteDbl: "3",
            Qt.Key_QuoteLeft: "4", Qt.Key_ParenLeft: "5", Qt.Key_Minus: "6",
            Qt.Key_Egrave: "7", Qt.Key_Underscore: "8", Qt.Key_Ccedilla: "9",
            Qt.Key_Agrave: "0"
        }
        if event.key() in azerty_map:
            self.insert(azerty_map[event.key()])
            event.accept()
        else:
            super().keyPressEvent(event)

class NumericSpinBox(QSpinBox):
    """SpinBox يحدد النص تلقائياً عند التركيز عليه"""
    def focusInEvent(self, event):
        super().focusInEvent(event)
        QTimer.singleShot(0, self.selectAll)

def _retranslate_base_dialog_buttons(dlg: BaseDialog) -> None:
    if hasattr(dlg, "buttons") and isinstance(dlg.buttons, QDialogButtonBox):
        save_btn = dlg.buttons.button(QDialogButtonBox.Save)
        if save_btn:
            save_btn.setText(tr("common.save"))
        cancel_btn = dlg.buttons.button(QDialogButtonBox.Cancel)
        if cancel_btn:
            cancel_btn.setText(tr("common.cancel"))


# ==============================================================================
# 1. Open Pack Dialog
# ==============================================================================
class OpenPackDialog(BaseDialog):
    def __init__(self, batch_data, location_manager, parent=None):
        super().__init__("", parent)
        self.batch = batch_data
        self.location_manager = location_manager
        
        self.selected_location_id = self.batch.get('Location_ID') 
        self.selected_location_name = self.batch.get('Location_Name') or tr("inventory.common.unknown")
        
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        
        self.lbl_batch = QLabel(str(self.batch.get('Lot_Number')))
        self.lbl_expiry = QLabel(str(self.batch.get('Expiry_Date')))
        
        self.stability_days = self.batch.get('Open_Vial_Stability_Days') or 30
        self.lbl_stability = QLabel()
        
        expiry_raw = self.batch.get('Expiry_Date')
        original_expiry = QDate()
        if expiry_raw:
            if isinstance(expiry_raw, (datetime.date, datetime.datetime)):
                original_expiry = QDate(expiry_raw.year, expiry_raw.month, expiry_raw.day)
            elif isinstance(expiry_raw, str):
                try: original_expiry = QDate.fromString(expiry_raw[:10], "yyyy-MM-dd")
                except: pass

        calc_open_expiry = QDate.currentDate().addDays(int(self.stability_days))
        if original_expiry.isValid() and original_expiry < calc_open_expiry:
            calc_open_expiry = original_expiry
            
        self.lbl_open_expiry = QLabel(calc_open_expiry.toString("yyyy-MM-dd"))
        self.lbl_open_expiry.setStyleSheet(f"color: {STATUS_INFO}; font-weight: 700; font-size: 14px;")

        self.qty_spin = QSpinBox()
        self.max_qty = quantity_to_int(self.batch.get('Quantity_Current', 0))
        if self.max_qty == 0: self.max_qty = 1 
        self.qty_spin.setRange(1, self.max_qty)
        self.qty_spin.setValue(1)
        
        loc_container = QWidget()
        loc_layout = QHBoxLayout(loc_container)
        loc_layout.setContentsMargins(0, 0, 0, 0)
        
        self.loc_display = QLineEdit()
        self.loc_display.setReadOnly(True)
        self.loc_display.setText(self.selected_location_name) 
        
        self.btn_select_loc = QPushButton()
        self.btn_select_loc.setFixedWidth(80)
        self.btn_select_loc.clicked.connect(self.open_location_picker)
        
        loc_layout.addWidget(self.loc_display)
        loc_layout.addWidget(self.btn_select_loc)

        self.lbl_row_lot = QLabel()
        self.lbl_row_orig_exp = QLabel()
        self.lbl_row_stability = QLabel()
        self.lbl_row_calc_exp = QLabel()
        self.lbl_row_sep = QLabel("----------")
        self.lbl_row_qty = QLabel()
        self.lbl_row_loc = QLabel()

        layout.addRow(self.lbl_row_lot, self.lbl_batch)
        layout.addRow(self.lbl_row_orig_exp, self.lbl_expiry)
        layout.addRow(self.lbl_row_stability, self.lbl_stability)
        layout.addRow(self.lbl_row_calc_exp, self.lbl_open_expiry)
        layout.addRow(self.lbl_row_sep, QLabel())
        layout.addRow(self.lbl_row_qty, self.qty_spin)
        layout.addRow(self.lbl_row_loc, loc_container)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.open_pack.title", product=self.batch.get('Product_Name')))
        self.lbl_stability.setText(tr("inventory.dialogs.open_pack.days_suffix", days=self.stability_days))
        self.loc_display.setPlaceholderText(tr("inventory.dialogs.open_pack.loc_placeholder"))
        self.btn_select_loc.setText(tr("inventory.dialogs.open_pack.btn_choose"))
        self.lbl_row_lot.setText(tr("inventory.dialogs.open_pack.lbl_lot"))
        self.lbl_row_orig_exp.setText(tr("inventory.dialogs.open_pack.lbl_orig_exp"))
        self.lbl_row_stability.setText(tr("inventory.dialogs.open_pack.lbl_stability"))
        self.lbl_row_calc_exp.setText(tr("inventory.dialogs.open_pack.lbl_calc_exp"))
        self.lbl_row_qty.setText(tr("inventory.dialogs.open_pack.lbl_qty_open", max_qty=self.max_qty))
        self.lbl_row_loc.setText(tr("inventory.dialogs.open_pack.lbl_loc_use"))
        _retranslate_base_dialog_buttons(self)

    def open_location_picker(self):
        dlg = LocationTreeComboBox(self.location_manager, self)
        if dlg.exec():
            loc_id, loc_name = dlg.get_selected_location()
            if loc_id:
                self.selected_location_id = loc_id
                self.selected_location_name = loc_name
                self.loc_display.setText(loc_name)

    def get_data(self):
        return {
            "Batch_ID": self.batch.get('Batch_ID'),
            "Product_ID": self.batch.get('Product_ID'),
            "Qty_To_Open": self.qty_spin.value(),
            "Current_Location_ID": self.selected_location_id,
            "Calculated_Open_Expiry": self.lbl_open_expiry.text() 
        }

# ==============================================================================
# 2. Consumption Dialog 
# ==============================================================================
class ConsumptionDialog(BaseDialog):
    def __init__(self, container_data, parent=None):
        super().__init__("", parent)
        self.container = container_data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        
        self.current_rem = quantity_to_int(self.container.get('Remaining_Usage_Qty', 0))
        self.unit = self.container.get('Usage_Unit') or tr("inventory.dialogs.consumption.default_unit")
        
        self.lbl_info = QLabel(f"{self.container.get('Product_Name')} (Lot: {self.container.get('Lot_Number')})")
        
        self.usage_spin = QSpinBox()
        self.usage_spin.setRange(1, max(1, self.current_rem))
        self.usage_spin.setSuffix(f" {self.unit}")
        self.usage_spin.setValue(1)
        
        self.lbl_row_prod = QLabel()
        self.lbl_row_rem = QLabel()
        layout.addRow(self.lbl_row_prod, self.lbl_info)
        layout.addRow(self.lbl_row_rem, self.usage_spin)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.consumption.title"))
        self.lbl_row_prod.setText(tr("inventory.dialogs.consumption.lbl_product"))
        self.lbl_row_rem.setText(tr("inventory.dialogs.consumption.lbl_remaining", qty=self.current_rem, unit=self.unit))
        _retranslate_base_dialog_buttons(self)

    def get_data(self):
        return {
            "Container_ID": self.container.get('Container_ID'),
            "Qty_Used": self.usage_spin.value()
        }

# ==============================================================================
# 3. Waste Dialog
# ==============================================================================
class WasteDialog(BaseDialog):
    def __init__(self, item_data, reasons_list, source_type='Batch', parent=None):
        super().__init__("", parent)
        self.item = item_data
        self.reasons = reasons_list
        self.source_type = source_type
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        
        if self.source_type == 'Batch':
            self.max_qty = quantity_to_int(self.item.get('Quantity_Current', 0))
            if self.max_qty == 0: self.max_qty = quantity_to_int(self.item.get('Current_Stock_Qty', 0))
            unit = tr("inventory.dialogs.waste.unit_box")
        else:
            self.max_qty = quantity_to_int(self.item.get('Remaining_Usage_Qty', 0))
            unit = self.item.get('Usage_Unit') or tr("inventory.dialogs.consumption.default_unit")

        self.qty_spin = QSpinBox()
        self.qty_spin.setRange(1, max(1, self.max_qty))
        self.qty_spin.setSuffix(f" {unit}")
        self.qty_spin.setValue(self.max_qty)
        
        self.reason_combo = QComboBox()
        for r in self.reasons:
            self.reason_combo.addItem(r.get('Reason_Name'), r.get('Reason_ID'))
            
        self.notes = QLineEdit()
        
        self.lbl_row_prod = QLabel()
        self.lbl_row_avail = QLabel()
        self.lbl_row_reason = QLabel()
        self.lbl_row_notes = QLabel()
        layout.addRow(self.lbl_row_prod, QLabel())
        layout.addRow(self.lbl_row_avail, self.qty_spin)
        layout.addRow(self.lbl_row_reason, self.reason_combo)
        layout.addRow(self.lbl_row_notes, self.notes)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.waste.title"))
        self.notes.setPlaceholderText(tr("inventory.dialogs.waste.notes_placeholder"))
        self.lbl_row_prod.setText(tr("inventory.dialogs.waste.lbl_product", product=self.item.get('Product_Name')))
        self.lbl_row_avail.setText(tr("inventory.dialogs.waste.lbl_avail_qty", max_qty=self.max_qty))
        self.lbl_row_reason.setText(tr("inventory.dialogs.waste.lbl_reason"))
        self.lbl_row_notes.setText(tr("inventory.dialogs.waste.lbl_notes"))
        _retranslate_base_dialog_buttons(self)

    def get_data(self):
        return {
            "Source_ID": self.item.get('Batch_ID') if self.source_type == 'Batch' else self.item.get('Container_ID'),
            "Source_Type": self.source_type,
            "Qty_Wasted": self.qty_spin.value(),
            "Reason_ID": self.reason_combo.currentData(),
            "Notes": self.notes.text()
        }
    
# ==============================================================================
# 4. Adjustment Dialog
# ==============================================================================
class AdjustmentDialog(BaseDialog):
    def __init__(self, batch_data, reasons_list, parent=None):
        super().__init__("", parent)
        self.batch = batch_data
        self.reasons = reasons_list
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)
        
        current_qty = quantity_to_int(self.batch.get('Quantity_Current', 0))
        
        self.lbl_current = QLabel(format_quantity(current_qty))
        
        self.spin_new_qty = QSpinBox()
        self.spin_new_qty.setRange(0, 999999)
        self.spin_new_qty.setValue(current_qty)
        
        self.reason_combo = QComboBox()
        for r in self.reasons:
            self.reason_combo.addItem(r.get('Reason_Name'), r.get('Reason_ID'))
            
        self.notes = QLineEdit()
        
        self.lbl_row_curr = QLabel()
        self.lbl_row_new = QLabel()
        self.lbl_row_reason = QLabel()
        self.lbl_row_notes = QLabel()
        layout.addRow(self.lbl_row_curr, self.lbl_current)
        layout.addRow(self.lbl_row_new, self.spin_new_qty)
        layout.addRow(self.lbl_row_reason, self.reason_combo)
        layout.addRow(self.lbl_row_notes, self.notes)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.adjustment.title", product=self.batch.get('Product_Name')))
        self.notes.setPlaceholderText(tr("inventory.dialogs.adjustment.notes_placeholder"))
        self.lbl_row_curr.setText(tr("inventory.dialogs.adjustment.lbl_current_qty"))
        self.lbl_row_new.setText(tr("inventory.dialogs.adjustment.lbl_new_qty"))
        self.lbl_row_reason.setText(tr("inventory.dialogs.adjustment.lbl_reason"))
        self.lbl_row_notes.setText(tr("inventory.dialogs.adjustment.lbl_notes"))
        _retranslate_base_dialog_buttons(self)

    def get_data(self):
        current = quantity_to_int(self.lbl_current.text())
        new_val = self.spin_new_qty.value()
        diff = new_val - current
        
        return {
            "Batch_ID": self.batch.get('Batch_ID'),
            "Qty_Change": diff,
            "Reason_ID": self.reason_combo.currentData(),
            "Notes": self.notes.text()
        }

# ==============================================================================
# 5. Batch Details Dialog
# ==============================================================================
class BatchDetailsDialog(BaseDialog):
    """نافذة عرض تفاصيل المنتوج والدفعة والمخزون (للقراءة فقط)"""

    def __init__(self, batch_data, parent=None):
        super().__init__("", parent)
        self.batch = dict(batch_data or {})
        self.resize(720, 620)
        self._show_financials = self._resolve_financial_visibility(parent)
        self.init_ui()
        if hasattr(self, "save_btn") and self.save_btn:
            self.save_btn.setVisible(False)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    @staticmethod
    def _resolve_financial_visibility(parent_widget) -> bool:
        if parent_widget is None:
            return True
        try:
            from .tabs_batches._table import get_widget_user
            user = get_widget_user(parent_widget)
            if not user:
                return True
            from ui.navigation_permissions import has_permission
            return has_permission(user, "tab_inv_financials")
        except Exception:
            return True

    def _groupbox_qss(self, obj_name, title_color, border_color):
        side = "right: 10px;" if is_rtl() else "left: 10px;"
        return (
            f"QGroupBox#{obj_name} {{ font-weight: 700; color: {title_color}; border: 1px solid {border_color}; border-radius: 8px; margin-top: 10px; background: {CARD_BG}; }} "
            f"QGroupBox#{obj_name}::title {{ subcontrol-origin: margin; {side} padding: 0 6px; }}"
        )

    def init_ui(self):
        main_layout = QVBoxLayout(self.form_widget)
        main_layout.setSpacing(14)
        self._label_bindings = []

        def add_row(layout, key, value_text, is_bold=False, color=None):
            lbl_key = QLabel()
            val_str = str(value_text if value_text not in (None, "") else "—")
            lbl_val = QLabel(val_str)
            lbl_val.setWordWrap(True)
            style = "font-size: 13.5px;"
            if is_bold:
                style += " font-weight: bold;"
            if color:
                style += f" color: {color};"
            lbl_val.setStyleSheet(style)
            lbl_val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            layout.addRow(lbl_key, lbl_val)
            self._label_bindings.append((lbl_key, key))

        # 1. Informations Produit
        self.grp_basic = QGroupBox()
        self.grp_basic.setObjectName("BatchDetailBasicGroup")
        layout_basic = QFormLayout(self.grp_basic)
        layout_basic.setSpacing(8)

        ref_val = (
            self.batch.get("All_Refs")
            or self.batch.get("Ref_Code")
            or self.batch.get("Primary_Ref")
            or self.batch.get("Manuf_Cat_No")
            or "—"
        )
        bc_val = self.batch.get("Barcode") or self.batch.get("Internal_Barcode") or "—"
        add_row(layout_basic, "inventory.dialogs.batch_details.lbl_product", self.batch.get("Product_Name") or "—", True, TEXT_PRIMARY)
        add_row(layout_basic, "inventory.dialogs.batch_details.lbl_ref", ref_val, True, BRAND_TEAL)
        add_row(layout_basic, "inventory.dialogs.batch_details.lbl_brand", self.batch.get("Manuf_Name") or self.batch.get("Brand_Name") or "—")
        add_row(layout_basic, "inventory.dialogs.batch_details.lbl_family", self.batch.get("Family_Name") or self.batch.get("Category_Name") or "—")
        add_row(layout_basic, "inventory.dialogs.batch_details.lbl_color", self.batch.get("Color_Finish") or "—")
        add_row(layout_basic, "inventory.dialogs.batch_details.lbl_barcode", bc_val)
        add_row(layout_basic, "inventory.dialogs.batch_details.lbl_unit", self.batch.get("Stock_Unit") or "—")
        main_layout.addWidget(self.grp_basic)

        # 2. Stock & Logistique
        self.grp_stock = QGroupBox()
        self.grp_stock.setObjectName("BatchDetailStockGroup")
        layout_stock = QFormLayout(self.grp_stock)
        layout_stock.setSpacing(8)

        self.lbl_loc_key = QLabel()
        self.lbl_loc = QLabel(str(self.batch.get("Location_Name") or tr("inventory.common.undefined")))
        self.lbl_loc.setStyleSheet(
            f"font-size: 13.5px; font-weight: 700; color: {BRAND_TEAL}; background-color: {BRAND_TEAL_TINT}; "
            f"padding: 4px 10px; border-radius: 6px;"
        )
        layout_stock.addRow(self.lbl_loc_key, self.lbl_loc)

        qty_curr = float(self.batch.get("Quantity_Current") or 0)
        reserved = float(self.batch.get("Theoretical_Reserved_Qty") or 0)
        if self.batch.get("Available_Qty") is not None:
            qty_dispo = max(0.0, float(self.batch["Available_Qty"]))
        elif self.batch.get("Available_Theoretical_Qty") is not None:
            qty_dispo = max(0.0, float(self.batch["Available_Theoretical_Qty"]))
        else:
            qty_dispo = max(0.0, qty_curr - reserved)

        add_row(layout_stock, "inventory.dialogs.batch_details.lbl_qty_current", format_quantity(qty_curr), True, STATUS_SUCCESS)
        add_row(
            layout_stock,
            "inventory.dialogs.batch_details.lbl_qty_dispo",
            format_quantity(qty_dispo),
            True,
            BRAND_TEAL if qty_dispo > 0 else STATUS_DANGER,
        )
        add_row(layout_stock, "inventory.dialogs.batch_details.lbl_qty_reserved", format_quantity(reserved))
        add_row(layout_stock, "inventory.dialogs.batch_details.lbl_supplier", self.batch.get("Supplier_Name") or "—")
        add_row(layout_stock, "inventory.dialogs.batch_details.lbl_bl", self.batch.get("BL_Number") or "—")
        add_row(layout_stock, "inventory.dialogs.batch_details.lbl_entry_date", str(self.batch.get("Date_Received") or self.batch.get("Created_At") or "—")[:16])

        raw_note = self.batch.get("Reception_Note")
        rec_note = str(raw_note).strip() if raw_note is not None else ""
        if rec_note and rec_note.lower() not in ("none", "null"):
            add_row(layout_stock, "inventory.dialogs.batch_details.lbl_reclamation", rec_note, True, STATUS_WARN)

        main_layout.addWidget(self.grp_stock)

        # 3. Données Financières & Prix de Vente
        self.grp_financial = QGroupBox()
        self.grp_financial.setObjectName("BatchDetailFinGroup")
        layout_fin = QFormLayout(self.grp_financial)
        layout_fin.setSpacing(8)

        p = float(self.batch.get("Unit_Price_Received") or 0)
        d = float(self.batch.get("Discount_Percent") or 0) / 100.0
        t = float(self.batch.get("Tax_Rate_Percent") or 0) / 100.0
        p_ttc = (
            float(self.batch["_Grouped_Unit_Price_TTC"])
            if self.batch.get("_Grouped_Unit_Price_TTC") is not None
            else p * (1 - d) * (1 + t)
        )
        total_val = (
            float(self.batch["_Grouped_Total_Value_TTC"])
            if self.batch.get("_Grouped_Total_Value_TTC") is not None
            else (p_ttc * qty_curr)
        )

        add_row(layout_fin, "inventory.dialogs.batch_details.lbl_buy_price", format_money(p_ttc, "DA"), True)
        add_row(layout_fin, "inventory.dialogs.batch_details.lbl_total_val", format_money(total_val, "DA"), True, TEXT_PRIMARY)
        add_row(layout_fin, "inventory.dialogs.batch_details.lbl_sell_price_1", format_money(float(self.batch.get("Selling_Price_HT") or 0), "DA"), True, BRAND_TEAL)
        add_row(layout_fin, "inventory.dialogs.batch_details.lbl_sell_price_2", format_money(float(self.batch.get("Selling_Price_HT_2") or 0), "DA"))
        add_row(layout_fin, "inventory.dialogs.batch_details.lbl_sell_price_3", format_money(float(self.batch.get("Selling_Price_HT_3") or 0), "DA"))
        add_row(layout_fin, "inventory.dialogs.batch_details.lbl_sell_price_4", format_money(float(self.batch.get("Selling_Price_HT_4") or 0), "DA"))
        if self.batch.get("BR_ID"):
            add_row(layout_fin, "inventory.dialogs.batch_details.lbl_ref_br", self.batch.get("BR_ID"))

        self.grp_financial.setVisible(self._show_financials)
        main_layout.addWidget(self.grp_financial)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        prod_title = self.batch.get("Product_Name") or self.batch.get("Lot_Number") or "---"
        self.setWindowTitle(tr("inventory.dialogs.batch_details.title", lot=prod_title))
        self.grp_basic.setTitle(tr("inventory.dialogs.batch_details.grp_basic"))
        self.grp_basic.setStyleSheet(self._groupbox_qss("BatchDetailBasicGroup", TEXT_PRIMARY, BORDER_HAIRLINE))
        self.grp_stock.setTitle(tr("inventory.dialogs.batch_details.grp_stock"))
        self.grp_stock.setStyleSheet(self._groupbox_qss("BatchDetailStockGroup", BRAND_TEAL, BRAND_TEAL_BORDER))
        self.grp_financial.setTitle(tr("inventory.dialogs.batch_details.grp_financial"))
        self.grp_financial.setStyleSheet(self._groupbox_qss("BatchDetailFinGroup", TEXT_MUTED, BORDER_HAIRLINE))
        self.lbl_loc_key.setText(f"<b>{tr('inventory.dialogs.batch_details.lbl_location_upper')}</b>")
        if not self.batch.get("Location_Name"):
            self.lbl_loc.setText(tr("inventory.common.undefined"))
        for lbl_key, key in self._label_bindings:
            lbl_key.setText(f"<b>{tr(key)} :</b>")
        _retranslate_base_dialog_buttons(self)
        if hasattr(self, "cancel_btn") and self.cancel_btn:
            self.cancel_btn.setText(tr("common.close"))

# ==============================================================================
# 6. Inventory Dispatch Dialog (الحل النهائي لمشكلة المسح الضوئي)
# ==============================================================================
class InventoryDispatchDialog(BaseDialog):
    def __init__(self, products_in_stock, location_manager, parent=None):
        super().__init__("", parent)
        self.products = products_in_stock  
        self.location_manager = location_manager
        self.dispatch_data = [] 
        
        # --- المؤقت السحري (The Fix) ---
        self.scan_timer = QTimer()
        self.scan_timer.setSingleShot(True)
        self.scan_timer.timeout.connect(self.process_scan_buffer)

        self.resize(1200, 700)
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self.form_widget)
        layout.setSpacing(15)

        # 1. منطقة المسح الضوئي
        search_frame = QFrame()
        search_frame.setObjectName("QuickScanSearchFrame")
        search_frame.setStyleSheet(scoped_card_qss("QuickScanSearchFrame", bg=SUBTLE_BG, border=BORDER_HAIRLINE, radius=8))
        search_layout = QHBoxLayout(search_frame)
        search_layout.setContentsMargins(12, 10, 12, 10)
        
        self.item_search = BarcodeLineEdit()
        self.item_search.setMinimumHeight(48)
        self._item_search_base_qss = f"""
            QLineEdit {{
                font-size: 18px; font-weight: 700; border: 1px solid {BORDER_CONTROL};
                border-radius: 6px; padding-left: 12px; color: {TEXT_PRIMARY}; background-color: {CARD_BG};
            }}
            QLineEdit:focus {{ border: 1.5px solid {BRAND_TEAL}; background-color: #F0FDFA; }}
        """
        self.item_search.setStyleSheet(self._item_search_base_qss)
        
        self.item_search.textChanged.connect(self.on_text_changed)
        
        self.btn_manual = QPushButton()
        self.btn_manual.setMinimumHeight(48)
        self.btn_manual.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_manual.clicked.connect(self.process_scan_buffer)

        self.lbl_scanner = QLabel()
        search_layout.addWidget(self.lbl_scanner)
        search_layout.addWidget(self.item_search, 1)
        search_layout.addWidget(self.btn_manual)
        
        layout.addWidget(search_frame)

        # 2. الجدول
        self.stack_table = QTableWidget()
        self.stack_table.setColumnCount(8)
        
        header = self.stack_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        
        self.stack_table.verticalHeader().setDefaultSectionSize(44)
        self.stack_table.setAlternatingRowColors(True)
        self.stack_table.setStyleSheet(CLEAN_TABLE_QSS)
        
        layout.addWidget(self.stack_table)

        # 3. الأزرار السفلية
        btn_layout = QHBoxLayout()
        self.btn_process = QPushButton()
        self.btn_process.setMinimumHeight(42)
        self.btn_process.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_process.clicked.connect(self.process_all)
        
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_process)
        layout.addLayout(btn_layout)

        QTimer.singleShot(100, self.item_search.setFocus)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.inventory_dispatch.title"))
        self.item_search.setPlaceholderText(tr("inventory.dialogs.inventory_dispatch.search_placeholder"))
        self.btn_manual.setText(tr("inventory.dialogs.inventory_dispatch.btn_search"))
        self.lbl_scanner.setText(tr("inventory.dialogs.inventory_dispatch.lbl_scanner"))
        self.stack_table.setHorizontalHeaderLabels([
            tr("inventory.dialogs.inventory_dispatch.headers.product"),
            tr("inventory.dialogs.inventory_dispatch.headers.barcode"),
            tr("inventory.dialogs.inventory_dispatch.headers.lot"),
            tr("inventory.dialogs.inventory_dispatch.headers.location"),
            tr("inventory.dialogs.inventory_dispatch.headers.action"),
            tr("inventory.dialogs.inventory_dispatch.headers.destination"),
            tr("inventory.dialogs.inventory_dispatch.headers.qty"),
            tr("inventory.dialogs.inventory_dispatch.headers.delete"),
        ])
        self.btn_process.setText(tr("inventory.dialogs.inventory_dispatch.btn_execute"))
        for r in range(self.stack_table.rowCount()):
            combo = self.stack_table.cellWidget(r, 4)
            loc_picker = self.stack_table.cellWidget(r, 5)
            btn_del = self.stack_table.cellWidget(r, 7)
            if isinstance(combo, QComboBox):
                for idx in range(combo.count()):
                    code = combo.itemData(idx)
                    if code == "Consume":
                        combo.setItemText(idx, tr("inventory.dialogs.inventory_dispatch.action_consume"))
                    elif code == "Transfer":
                        combo.setItemText(idx, tr("inventory.dialogs.inventory_dispatch.action_transfer"))
                if loc_picker is not None:
                    is_tr = combo.currentData() == "Transfer"
                    set_enabled_with_reason(
                        loc_picker, is_tr,
                        tr("inventory.dialogs.inventory_dispatch.loc_disabled_tip"),
                        tr("inventory.dialogs.inventory_dispatch.loc_enabled_tip"),
                    )
            if btn_del is not None:
                btn_del.setToolTip(tr("inventory.common.remove_row"))
        _retranslate_base_dialog_buttons(self)

    def on_text_changed(self, text):
        if not text: return
        self.scan_timer.start(200)

    def process_scan_buffer(self):
        barcode = self.item_search.text().strip().lower()
        if not barcode: return

        found_batch = None
        
        for b in self.products:
            internal = str(b.get('Internal_Barcode', '')).strip().lower()
            manuf = str(b.get('Barcode', '')).strip().lower()
            lot = str(b.get('Lot_Number', '')).strip().lower()

            if barcode == internal or barcode == manuf:
                found_batch = b
                break
            
            if barcode == lot and found_batch is None:
                found_batch = b
        
        if found_batch:
            self.add_batch_to_table(found_batch)
            self.flash_feedback(True)
            self.item_search.clear()
        else:
            self.flash_feedback(False)
            self.item_search.selectAll()

        self.item_search.setFocus()

    def add_batch_to_table(self, batch):
        for r in range(self.stack_table.rowCount()):
            existing_meta = self.stack_table.item(r, 0).data(Qt.UserRole)
            if existing_meta['Batch_ID'] == batch['Batch_ID']:
                qty_widget = self.stack_table.cellWidget(r, 6)
                curr = qty_widget.value()
                if curr < qty_widget.maximum():
                    qty_widget.setValue(curr + 1)
                    self.stack_table.selectRow(r)
                return

        row = self.stack_table.rowCount()
        self.stack_table.insertRow(row)

        name_item = QTableWidgetItem(f"{batch['Product_Name']}")
        name_item.setData(Qt.UserRole, batch)
        self.stack_table.setItem(row, 0, name_item)
        
        bc_display = batch.get('Internal_Barcode') or batch.get('Barcode') or '---'
        self.stack_table.setItem(row, 1, QTableWidgetItem(str(bc_display)))
        self.stack_table.setItem(row, 2, QTableWidgetItem(str(batch['Lot_Number'])))
        self.stack_table.setItem(row, 3, QTableWidgetItem(batch.get('Location_Name', '---')))

        combo_action = QComboBox()
        combo_action.addItem(tr("inventory.dialogs.inventory_dispatch.action_consume"), "Consume")
        combo_action.addItem(tr("inventory.dialogs.inventory_dispatch.action_transfer"), "Transfer")
        self.stack_table.setCellWidget(row, 4, combo_action)

        loc_picker = LocationTreeComboBox(self.location_manager)
        set_enabled_with_reason(
            loc_picker, False,
            tr("inventory.dialogs.inventory_dispatch.loc_disabled_tip"),
        )
        loc_picker.setStyleSheet("border: none; background: transparent; color: transparent;")
        self.stack_table.setCellWidget(row, 5, loc_picker)

        def toggle_loc(idx):
            is_transfer = (combo_action.itemData(idx) == "Transfer")
            set_enabled_with_reason(
                loc_picker, is_transfer,
                tr("inventory.dialogs.inventory_dispatch.loc_disabled_tip"),
                tr("inventory.dialogs.inventory_dispatch.loc_enabled_tip"),
            )
            loc_picker.setStyleSheet("" if is_transfer else "border: none; background: transparent; color: transparent;")
        
        combo_action.currentIndexChanged.connect(toggle_loc)

        spin_qty = NumericSpinBox()
        max_q = quantity_to_int(batch['Quantity_Current'])
        spin_qty.setRange(1, max_q)
        spin_qty.setValue(1)
        self.stack_table.setCellWidget(row, 6, spin_qty)

        btn_del = QPushButton("✕")
        btn_del.setToolTip(tr("inventory.common.remove_row"))
        btn_del.setStyleSheet(f"color: {STATUS_DANGER}; border: none; font-weight: 700; font-size: 15px; background: transparent;")
        btn_del.clicked.connect(lambda: self.stack_table.removeRow(self.stack_table.currentRow()))
        self.stack_table.setCellWidget(row, 7, btn_del)

        self.stack_table.scrollToBottom()
        self.stack_table.selectRow(row)

    def flash_feedback(self, success=True):
        color = "#E6F4F1" if success else "#FEF2F2"
        self.item_search.setStyleSheet(self._item_search_base_qss + f" QLineEdit {{ background-color: {color}; }}")
        QTimer.singleShot(300, lambda: self.item_search.setStyleSheet(self._item_search_base_qss))

    def process_all(self):
        if self.stack_table.rowCount() == 0:
            return

        self.dispatch_data = []
        errors = []

        for r in range(self.stack_table.rowCount()):
            meta = self.stack_table.item(r, 0).data(Qt.UserRole)
            action_code = self.stack_table.cellWidget(r, 4).currentData()
            qty = self.stack_table.cellWidget(r, 6).value()
            
            dest_id = None
            if action_code == "Transfer":
                dest_id = self.stack_table.cellWidget(r, 5).get_current_location_id()
                if not dest_id:
                    errors.append(tr("inventory.dialogs.inventory_dispatch.err_missing_dest", product=meta['Product_Name']))
                    continue
            
            self.dispatch_data.append({
                "Batch_ID": meta['Batch_ID'],
                "Action": "Consume" if action_code == "Consume" else "Transfer",
                "Qty": qty,
                "Dest_ID": dest_id
            })

        if errors:
            QMessageBox.warning(self, tr("common.error"), "\n".join(errors))
            return

        self.accept()

# ==============================================================================
# 7. Unpack & Transfer Dialog (Déconditionnement & Transfert en Unité Détail)
# ==============================================================================
# ==============================================================================
# 7. Unpack & Transfer Dialog (Déconditionnement & Transfert en Unité Détail)
# ==============================================================================
class UnpackTransferDialog(BaseDialog):
    """
    Dialogue de déconditionnement d'un lot en sous-unités de détail avec transfert vers un emplacement magasin/rayon.
    Mise en page optimisée en 2 colonnes (largeur) pour une parfaite lisibilité sur tous types d'écrans (y compris HD 1280x720).
    """
    def __init__(self, batch_data, location_manager, product_manager=None, batch_manager=None, parent=None):
        super().__init__("", parent)
        self.batch = batch_data
        self.location_manager = location_manager
        self.product_manager = product_manager
        self.batch_manager = batch_manager

        # Charger la hiérarchie des unités et facteurs depuis Données de Base
        self.prod_units = self._load_product_units()

        self.resize(840, 520)
        self.setMinimumSize(580, 380)
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _load_product_units(self):
        prod_id = self.batch.get('Product_ID')
        p = None
        if self.product_manager and prod_id:
            try:
                p = self.product_manager.get_product_by_id(prod_id)
            except Exception:
                pass

        if not p:
            p = self.batch

        ordering_unit = str(p.get('Ordering_Unit') or tr("inventory.dialogs.unpack_transfer.unit_carton")).strip()
        stock_unit = str(p.get('Stock_Unit') or tr("inventory.dialogs.unpack_transfer.unit_box")).strip()

        try:
            stock_qty_per_order = float(p.get('Stock_Qty_Per_Order_Unit') or 1.0)
            if stock_qty_per_order <= 0:
                stock_qty_per_order = 1.0
        except Exception:
            stock_qty_per_order = 1.0

        usage_unit = str(p.get('Usage_Unit') or tr("inventory.dialogs.unpack_transfer.unit_piece")).strip()
        if not usage_unit or usage_unit.lower() in ('none', 'null'):
            usage_unit = tr("inventory.dialogs.unpack_transfer.unit_piece")

        try:
            usage_qty_per_stock = float(p.get('Usage_Qty_Per_Stock_Unit') or 1.0)
            if usage_qty_per_stock <= 0:
                usage_qty_per_stock = 1.0
        except Exception:
            usage_qty_per_stock = 1.0

        return {
            'Ordering_Unit': ordering_unit,
            'Stock_Unit': stock_unit,
            'Stock_Qty_Per_Order_Unit': stock_qty_per_order,
            'Usage_Unit': usage_unit,
            'Usage_Qty_Per_Stock_Unit': usage_qty_per_stock
        }

    def _preview_frame_qss(self):
        border_side = "border-right" if is_rtl() else "border-left"
        return f"""
            QFrame#UnpackPreviewFrame {{
                background-color: #eef9f6;
                border: none;
                {border_side}: 3px solid #007572;
                border-radius: 4px;
                padding: 8px;
            }}
            QFrame#UnpackPreviewFrame QLabel {{
                border: none;
                background: transparent;
            }}
        """

    def init_ui(self):
        self.setObjectName("UnpackTransferDialog")
        self.setStyleSheet(f"""
            {scoped_dialog_qss("UnpackTransferDialog", bg=CARD_BG)}
            QDialog#UnpackTransferDialog QScrollArea {{ background-color: {CARD_BG}; border: none; }}
            QDialog#UnpackTransferDialog QLineEdit,
            QDialog#UnpackTransferDialog QComboBox,
            QDialog#UnpackTransferDialog QSpinBox,
            QDialog#UnpackTransferDialog QDoubleSpinBox {{
                min-height: 34px; font-size: 12px; padding: 2px 8px;
                border: 1px solid {BORDER_CONTROL}; border-radius: 6px;
                background-color: {CARD_BG}; color: {TEXT_PRIMARY};
            }}
            QDialog#UnpackTransferDialog QLineEdit:focus,
            QDialog#UnpackTransferDialog QComboBox:focus,
            QDialog#UnpackTransferDialog QSpinBox:focus,
            QDialog#UnpackTransferDialog QDoubleSpinBox:focus {{
                border: 1.5px solid {BRAND_TEAL};
            }}
        """)

        self.form_widget.setStyleSheet("background-color: #ffffff;")

        # Conteneur avec scroll responsive pour s'adapter à toutes les résolutions (HD 1280x720, etc.)
        outer_layout = QVBoxLayout(self.form_widget)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background-color: #ffffff; border: none;")
        scroll.viewport().setStyleSheet("background-color: #ffffff; border: none;")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        content_widget = QWidget()
        content_widget.setStyleSheet("background-color: #ffffff;")
        cols_layout = QHBoxLayout(content_widget)
        cols_layout.setSpacing(14)
        cols_layout.setContentsMargins(6, 4, 6, 4)

        # =====================================================================
        # COLONNE GAUCHE : Informations Lot Source & Destination
        # =====================================================================
        left_widget = QWidget()
        left_widget.setStyleSheet("background-color: #ffffff;")
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(10)

        # 1. Lot Source & Référentiel Produit
        self.src_group = QGroupBox()
        src_layout = QFormLayout(self.src_group)
        src_layout.setVerticalSpacing(8)
        src_layout.setHorizontalSpacing(10)

        self.lbl_prod = QLabel(f"<b>{self.batch.get('Product_Name', '---')}</b>")
        self.lbl_lot = QLabel()
        self.lbl_curr_loc = QLabel(f"{self.batch.get('Location_Name') or tr('inventory.common.unknown')}")

        self.current_source_unit = self.batch.get('Stock_Unit') or self.prod_units['Stock_Unit'] or tr("inventory.dialogs.unpack_transfer.unit_box")
        curr_stock = quantity_to_int(self.batch.get('Quantity_Current', 0))
        self.lbl_stock_avail = QLabel(f"<b style='color: {STATUS_SUCCESS}; font-size: 13px;'>{format_quantity(curr_stock)} {self.current_source_unit}</b>")

        self.lbl_src_prod_key = QLabel()
        self.lbl_src_lot_key = QLabel()
        self.lbl_src_loc_key = QLabel()
        self.lbl_src_stock_key = QLabel()
        src_layout.addRow(self.lbl_src_prod_key, self.lbl_prod)
        src_layout.addRow(self.lbl_src_lot_key, self.lbl_lot)
        src_layout.addRow(self.lbl_src_loc_key, self.lbl_curr_loc)
        src_layout.addRow(self.lbl_src_stock_key, self.lbl_stock_avail)

        self.ref_badge = QLabel()
        self.ref_badge.setStyleSheet(f"background-color: {STATUS_INFO_BG}; border: 1px solid {STATUS_INFO_BORDER}; border-radius: 6px; padding: 5px 8px; color: {STATUS_INFO}; font-size: 11px;")
        src_layout.addRow(QLabel(), self.ref_badge)
        left_layout.addWidget(self.src_group)

        # 2. Emplacement Destination & Traçabilité
        self.dest_group = QGroupBox()
        dest_layout = QFormLayout(self.dest_group)
        dest_layout.setVerticalSpacing(8)
        dest_layout.setHorizontalSpacing(10)

        self.dest_combo = LocationTreeComboBox(self.location_manager)

        # Code-barres avec bouton Générer inline
        bc_container = QWidget()
        bc_layout = QHBoxLayout(bc_container)
        bc_layout.setContentsMargins(0, 0, 0, 0)
        bc_layout.setSpacing(6)

        self.inp_barcode = QLineEdit()
        self.inp_barcode.textChanged.connect(self._on_barcode_text_changed)

        self.btn_gen_barcode = QPushButton()
        self.btn_gen_barcode.setCursor(Qt.PointingHandCursor)
        self.btn_gen_barcode.setMinimumHeight(34)
        self.btn_gen_barcode.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_gen_barcode.clicked.connect(self._on_generate_barcode)

        bc_layout.addWidget(self.inp_barcode, 1)
        bc_layout.addWidget(self.btn_gen_barcode)

        self.lbl_barcode_status = QLabel()
        self.lbl_barcode_status.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")

        # Options d'impression
        print_container = QWidget()
        print_layout = QHBoxLayout(print_container)
        print_layout.setContentsMargins(0, 0, 0, 0)
        print_layout.setSpacing(8)

        self.cb_print = QCheckBox()
        self.cb_print.setChecked(True)

        self.spin_copies = QSpinBox()
        self.spin_copies.setRange(1, 100)
        self.spin_copies.setValue(1)
        self.cb_print.toggled.connect(self._update_print_copies_state)

        print_layout.addWidget(self.cb_print)
        print_layout.addWidget(self.spin_copies)
        print_layout.addStretch()

        self.lbl_dest_key = QLabel()
        self.lbl_bc_key = QLabel()
        self.lbl_print_key = QLabel()
        dest_layout.addRow(self.lbl_dest_key, self.dest_combo)
        dest_layout.addRow(self.lbl_bc_key, bc_container)
        dest_layout.addRow(QLabel(), self.lbl_barcode_status)
        dest_layout.addRow(self.lbl_print_key, print_container)
        left_layout.addWidget(self.dest_group)
        left_layout.addStretch()

        cols_layout.addWidget(left_widget, 1)

        # =====================================================================
        # COLONNE DROITE : Paramètres de Déconditionnement & Aperçu
        # =====================================================================
        right_widget = QWidget()
        right_widget.setStyleSheet("background-color: #ffffff;")
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(10)

        # 3. Paramètres de Déconditionnement
        self.decond_group = QGroupBox()
        decond_layout = QVBoxLayout(self.decond_group)
        decond_layout.setSpacing(8)

        # Modèle préconfiguré
        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        self.lbl_preset = QLabel()
        self.lbl_preset.setMinimumWidth(130)
        self.combo_preset = QComboBox()
        self._populate_presets()
        self.combo_preset.currentIndexChanged.connect(self._on_preset_changed)

        preset_row.addWidget(self.lbl_preset)
        preset_row.addWidget(self.combo_preset, 1)
        decond_layout.addLayout(preset_row)

        # Grille pour Quantité et Facteur côte à côte (Distribution en largeur !)
        grid_params = QGridLayout()
        grid_params.setHorizontalSpacing(12)
        grid_params.setVerticalSpacing(4)

        self.lbl_qty_to_unpack = QLabel()
        self.lbl_qty_to_unpack.setStyleSheet("font-weight: 500; font-size: 12px; color: #2c3e50;")

        self.spin_qty = QSpinBox()
        max_q = max(1, curr_stock)
        self.spin_qty.setRange(1, max_q)
        self.spin_qty.setValue(1)
        self.spin_qty.setSuffix(f" {self.current_source_unit}")
        self.spin_qty.valueChanged.connect(self._recalculate_preview)

        self.lbl_factor = QLabel()
        self.lbl_factor.setStyleSheet("font-weight: 500; font-size: 12px; color: #2c3e50;")

        self.spin_factor = QDoubleSpinBox()
        self.spin_factor.setRange(0.01, 1000000.0)
        self.spin_factor.setDecimals(2)
        self.spin_factor.setValue(self.prod_units['Usage_Qty_Per_Stock_Unit'])
        self.spin_factor.valueChanged.connect(self._recalculate_preview)

        grid_params.addWidget(self.lbl_qty_to_unpack, 0, 0)
        grid_params.addWidget(self.lbl_factor, 0, 1)
        grid_params.addWidget(self.spin_qty, 1, 0)
        grid_params.addWidget(self.spin_factor, 1, 1)
        decond_layout.addLayout(grid_params)

        # Nom Unité Détail
        unit_row = QHBoxLayout()
        unit_row.setSpacing(8)
        self.lbl_target_unit = QLabel()
        self.lbl_target_unit.setMinimumWidth(130)
        self.inp_target_unit = QLineEdit(self.prod_units['Usage_Unit'])
        self.inp_target_unit.textChanged.connect(self._recalculate_preview)
        unit_row.addWidget(self.lbl_target_unit)
        unit_row.addWidget(self.inp_target_unit, 1)
        decond_layout.addLayout(unit_row)

        right_layout.addWidget(self.decond_group)

        # 4. Aperçu du Résultat
        self.prev_group = QGroupBox()
        prev_layout = QVBoxLayout(self.prev_group)
        prev_layout.setSpacing(6)

        self.prev_frame = QFrame()
        self.prev_frame.setObjectName("UnpackPreviewFrame")
        self.prev_frame.setStyleSheet(self._preview_frame_qss())
        pf_layout = QVBoxLayout(self.prev_frame)
        pf_layout.setSpacing(6)
        pf_layout.setContentsMargins(6, 6, 6, 6)

        self.lbl_result_qty = QLabel()
        self.lbl_result_qty.setStyleSheet("font-size: 13px; font-weight: bold; color: #117a65;")
        self.lbl_result_cost = QLabel()
        self.lbl_result_cost.setStyleSheet("font-size: 12px; color: #16a085; font-weight: 500;")
        self.lbl_result_remain = QLabel()
        self.lbl_result_remain.setStyleSheet("font-size: 12px; color: #566573;")

        pf_layout.addWidget(self.lbl_result_qty)
        pf_layout.addWidget(self.lbl_result_cost)
        pf_layout.addWidget(self.lbl_result_remain)
        prev_layout.addWidget(self.prev_frame)

        self.lbl_note = QLabel()
        self.lbl_note.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        self.lbl_note.setWordWrap(True)
        prev_layout.addWidget(self.lbl_note)

        right_layout.addWidget(self.prev_group)
        right_layout.addStretch()

        cols_layout.addWidget(right_widget, 1)

        scroll.setWidget(content_widget)
        outer_layout.addWidget(scroll)

        self._recalculate_preview()

    def _populate_presets(self):
        curr_idx = self.combo_preset.currentIndex() if self.combo_preset.count() > 0 else 0
        self.combo_preset.blockSignals(True)
        self.combo_preset.clear()
        ou = self.prod_units['Ordering_Unit']
        su = self.prod_units['Stock_Unit']
        sq = self.prod_units['Stock_Qty_Per_Order_Unit']
        uu = self.prod_units['Usage_Unit']
        uq = self.prod_units['Usage_Qty_Per_Stock_Unit']
        self.combo_preset.addItem(
            tr("inventory.dialogs.unpack_transfer.preset_detail", uu=uu, su=su, uq=f"{uq:g}"),
            {"target_unit": uu, "factor": uq, "source_unit": su},
        )
        if sq > 1 and su.lower() != ou.lower():
            self.combo_preset.addItem(
                tr("inventory.dialogs.unpack_transfer.preset_stock", su=su, ou=ou, sq=f"{sq:g}"),
                {"target_unit": su, "factor": sq, "source_unit": ou},
            )
        if sq > 1 and uq > 1:
            direct_ratio = sq * uq
            self.combo_preset.addItem(
                tr("inventory.dialogs.unpack_transfer.preset_direct", uu=uu, ou=ou, ratio=f"{direct_ratio:g}"),
                {"target_unit": uu, "factor": direct_ratio, "source_unit": ou},
            )
        self.combo_preset.addItem(tr("inventory.dialogs.unpack_transfer.preset_custom"), None)
        if 0 <= curr_idx < self.combo_preset.count():
            self.combo_preset.setCurrentIndex(curr_idx)
        self.combo_preset.blockSignals(False)

    def _update_print_copies_state(self, checked=None):
        is_checked = self.cb_print.isChecked() if checked is None else bool(checked)
        set_enabled_with_reason(
            self.spin_copies,
            is_checked,
            tr("inventory.dialogs.unpack_transfer.copies_disabled_tip"),
            tr("inventory.dialogs.unpack_transfer.copies_enabled_tip"),
        )

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        prod_name = self.batch.get('Product_Name') or tr("inventory.common.product")
        self.setWindowTitle(tr("inventory.dialogs.unpack_transfer.title", product=prod_name))
        self.src_group.setTitle(tr("inventory.dialogs.unpack_transfer.grp_source"))
        self.lbl_src_prod_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_product"))
        self.lbl_src_lot_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_lot"))
        self.lbl_src_loc_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_curr_loc"))
        self.lbl_src_stock_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_stock_avail"))
        self.lbl_lot.setText(
            tr(
                "inventory.dialogs.unpack_transfer.lot_exp_fmt",
                lot=self.batch.get('Lot_Number', '---'),
                exp=str(self.batch.get('Expiry_Date', '---'))[:10],
            )
        )
        if not self.batch.get('Location_Name'):
            self.lbl_curr_loc.setText(tr("inventory.common.unknown"))
        ou = self.prod_units['Ordering_Unit']
        su = self.prod_units['Stock_Unit']
        sq = self.prod_units['Stock_Qty_Per_Order_Unit']
        uu = self.prod_units['Usage_Unit']
        uq = self.prod_units['Usage_Qty_Per_Stock_Unit']
        self.ref_badge.setText(
            tr("inventory.dialogs.unpack_transfer.ref_badge_html", ou=ou, sq=f"{sq:g}", su=su, uq=f"{uq:g}", uu=uu)
        )

        self.dest_group.setTitle(tr("inventory.dialogs.unpack_transfer.grp_dest"))
        self.lbl_dest_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_dest"))
        self.lbl_bc_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_barcode"))
        self.lbl_print_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_print"))
        self.inp_barcode.setPlaceholderText(tr("inventory.dialogs.unpack_transfer.barcode_placeholder"))
        self.btn_gen_barcode.setText(tr("inventory.dialogs.unpack_transfer.btn_gen_barcode"))
        self.btn_gen_barcode.setToolTip(tr("inventory.dialogs.unpack_transfer.btn_gen_barcode_tip"))
        self._on_barcode_text_changed(self.inp_barcode.text())
        self.cb_print.setText(tr("inventory.dialogs.unpack_transfer.chk_print"))
        self.spin_copies.setSuffix(tr("inventory.dialogs.unpack_transfer.copies_suffix"))
        self._update_print_copies_state()

        self.decond_group.setTitle(tr("inventory.dialogs.unpack_transfer.grp_order"))
        self.lbl_preset.setText(tr("inventory.dialogs.unpack_transfer.lbl_preset"))
        self._populate_presets()
        self.lbl_qty_to_unpack.setText(tr("inventory.dialogs.unpack_transfer.lbl_qty_to_unpack", unit=self.current_source_unit))
        self.lbl_factor.setText(tr("inventory.dialogs.unpack_transfer.lbl_factor"))
        self.spin_factor.setToolTip(tr("inventory.dialogs.unpack_transfer.factor_tip"))
        self.lbl_target_unit.setText(tr("inventory.dialogs.unpack_transfer.lbl_target_unit"))
        self.inp_target_unit.setPlaceholderText(tr("inventory.dialogs.unpack_transfer.target_unit_placeholder"))

        self.prev_group.setTitle(tr("inventory.dialogs.unpack_transfer.grp_preview"))
        self.prev_frame.setStyleSheet(self._preview_frame_qss())
        self.lbl_note.setText(tr("inventory.dialogs.unpack_transfer.preview_note_html"))
        self._recalculate_preview()
        _retranslate_base_dialog_buttons(self)

    def _on_generate_barcode(self):
        new_bc = None
        if self.batch_manager and hasattr(self.batch_manager, 'generate_unique_barcode'):
            try:
                new_bc = self.batch_manager.generate_unique_barcode()
            except Exception as e:
                logging.error(f"Error generating unique barcode: {e}")

        if not new_bc:
            import time
            base = "200" + str(int(time.time()))[-9:]
            odds = sum(int(base[i]) for i in range(0, 12, 2))
            evens = sum(int(base[i]) for i in range(1, 12, 2))
            check = (10 - ((odds + (evens * 3)) % 10)) % 10
            new_bc = base + str(check)

        self.inp_barcode.setText(new_bc)

    def _on_barcode_text_changed(self, text):
        clean_code = text.strip()
        if not clean_code:
            self.lbl_barcode_status.setText(tr("inventory.dialogs.unpack_transfer.barcode_auto_status"))
            self.lbl_barcode_status.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
            return

        if self.batch_manager and hasattr(self.batch_manager, 'is_barcode_available'):
            try:
                is_avail, err = self.batch_manager.is_barcode_available(clean_code)
                if is_avail:
                    self.lbl_barcode_status.setText(tr("inventory.dialogs.unpack_transfer.barcode_valid_status"))
                    self.lbl_barcode_status.setStyleSheet(f"color: {STATUS_SUCCESS}; font-size: 11px; font-weight: 700;")
                else:
                    self.lbl_barcode_status.setText(f"{err}")
                    self.lbl_barcode_status.setStyleSheet(f"color: {STATUS_DANGER}; font-size: 11px; font-weight: 700;")
            except Exception as e:
                self.lbl_barcode_status.setText(tr("inventory.dialogs.unpack_transfer.barcode_err_status", error=e))
                self.lbl_barcode_status.setStyleSheet(f"color: {STATUS_WARN}; font-size: 11px;")

    def _on_preset_changed(self, index):
        data = self.combo_preset.currentData()
        if data:
            target_unit = data.get('target_unit') or tr("inventory.dialogs.unpack_transfer.unit_piece")
            factor = float(data.get('factor', 1.0))
            source_unit = data.get('source_unit', self.current_source_unit)

            self.current_source_unit = source_unit
            self.lbl_qty_to_unpack.setText(tr("inventory.dialogs.unpack_transfer.lbl_qty_to_unpack", unit=source_unit))
            self.inp_target_unit.setText(target_unit)
            self.spin_factor.setValue(factor)
            self.spin_qty.setSuffix(f" {source_unit}")

            self._recalculate_preview()

    def _recalculate_preview(self):
        qty_src = self.spin_qty.value()
        factor = self.spin_factor.value()
        unit_tgt = self.inp_target_unit.text().strip() or tr("inventory.dialogs.unpack_transfer.unit_generic")
        src_unit = self.current_source_unit

        target_total_qty = int(qty_src * factor)

        unit_price_src = float(self.batch.get('Unit_Price_Received', 0.0))
        target_unit_cost = unit_price_src / factor if factor > 0 else 0.0

        curr_stock = quantity_to_int(self.batch.get('Quantity_Current', 0))
        remaining = max(0, curr_stock - qty_src)

        self.lbl_result_qty.setText(
            tr(
                "inventory.dialogs.unpack_transfer.preview_qty_html",
                total_qty=format_quantity(target_total_qty),
                unit_tgt=unit_tgt,
                qty_src=format_quantity(qty_src),
                src_unit=src_unit,
            )
        )
        self.lbl_result_cost.setText(
            tr(
                "inventory.dialogs.unpack_transfer.preview_cost_html",
                cost=format_money(target_unit_cost, 'DA'),
                unit_tgt=unit_tgt,
            )
        )
        self.lbl_result_remain.setText(
            tr(
                "inventory.dialogs.unpack_transfer.preview_remain_html",
                remaining=format_quantity(remaining),
                src_unit=src_unit,
            )
        )

    def accept(self):
        # 1. Validation de la quantité
        qty_to_unpack = self.spin_qty.value()
        curr_stock = quantity_to_int(self.batch.get('Quantity_Current', 0))
        if qty_to_unpack <= 0:
            QMessageBox.warning(self, tr("inventory.common.validation_title"), tr("inventory.dialogs.unpack_transfer.val_qty_positive"))
            return
        if qty_to_unpack > curr_stock:
            QMessageBox.warning(
                self,
                tr("inventory.common.validation_title"),
                tr("inventory.dialogs.unpack_transfer.val_qty_insufficient", curr_stock=curr_stock, unit=self.current_source_unit),
            )
            return

        # 2. Validation du facteur de conversion
        if self.spin_factor.value() <= 0:
            QMessageBox.warning(self, tr("inventory.common.validation_title"), tr("inventory.dialogs.unpack_transfer.val_factor_positive"))
            return

        # 3. Validation de l'unité cible
        unit_tgt = self.inp_target_unit.text().strip()
        if not unit_tgt:
            QMessageBox.warning(self, tr("inventory.common.validation_title"), tr("inventory.dialogs.unpack_transfer.val_unit_required"))
            self.inp_target_unit.setFocus()
            return

        # 4. Validation de la destination
        dest_id = self.dest_combo.get_current_location_id()
        if not dest_id:
            QMessageBox.warning(self, tr("inventory.common.validation_title"), tr("inventory.dialogs.unpack_transfer.val_dest_required"))
            return

        # 5. Validation du code-barres spécifique
        custom_bc = self.inp_barcode.text().strip()
        if custom_bc and self.batch_manager and hasattr(self.batch_manager, 'is_barcode_available'):
            is_avail, err = self.batch_manager.is_barcode_available(custom_bc)
            if not is_avail:
                QMessageBox.warning(
                    self,
                    tr("inventory.dialogs.unpack_transfer.val_barcode_title"),
                    tr("inventory.dialogs.unpack_transfer.val_barcode_msg", err=err),
                )
                self.inp_barcode.setFocus()
                return

        super().accept()

    def get_data(self):
        return {
            'qty_to_unpack': self.spin_qty.value(),
            'conversion_factor': float(self.spin_factor.value()),
            'source_unit': self.current_source_unit,
            'target_unit': self.inp_target_unit.text().strip() or tr("inventory.dialogs.unpack_transfer.unit_generic"),
            'selling_price_ht': None,  # Automatiquement calculé et hérité depuis le produit d'origine
            'dest_id': self.dest_combo.get_current_location_id(),
            'custom_barcode': self.inp_barcode.text().strip() or None,
            'print_label': self.cb_print.isChecked(),
            'print_copies': self.spin_copies.value()
        }


# ==============================================================================
# 9. Price History Dialog
# ==============================================================================

class PriceHistoryDialog(QDialog):
    """نافذة سجل تتبع تعديلات أسعار البيع للوط أو المنتج"""

    def __init__(self, manager, parent=None, batch_id=None, product_id=None, product_name=""):
        super().__init__(parent)
        self.manager = manager
        self.batch_id = batch_id
        self.product_id = product_id
        self.product_name = product_name or tr("inventory.common.product")

        self.setObjectName("PriceHistoryDialog")
        self.setModal(True)
        self.resize(880, 500)
        self.setStyleSheet(scoped_dialog_qss("PriceHistoryDialog", bg=CARD_BG))

        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_history()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet(f"font-size: 14px; color: {BRAND_TEAL}; padding: 4px 0;")
        layout.addWidget(self.lbl_title)

        self.table = QTableWidget()
        self.table.setColumnCount(8)
        header = self.table.horizontalHeader()
        for c in range(8):
            header.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(7, QHeaderView.Stretch)

        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table)

        btn_box = QHBoxLayout()
        btn_box.addStretch()
        self.btn_close = QPushButton()
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setMinimumHeight(34)
        self.btn_close.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_close.clicked.connect(self.accept)
        btn_box.addWidget(self.btn_close)
        layout.addLayout(btn_box)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.price_history.title", product=self.product_name))
        self.lbl_title.setText(tr("inventory.dialogs.price_history.header_html", product=self.product_name))
        self.table.setHorizontalHeaderLabels([
            tr("inventory.dialogs.price_history.headers.datetime"),
            tr("inventory.dialogs.price_history.headers.user"),
            tr("inventory.dialogs.price_history.headers.lot"),
            tr("inventory.dialogs.price_history.headers.price_type"),
            tr("inventory.dialogs.price_history.headers.old_price"),
            tr("inventory.dialogs.price_history.headers.new_price"),
            tr("inventory.dialogs.price_history.headers.diff"),
            tr("inventory.dialogs.price_history.headers.reason"),
        ])
        self.btn_close.setText(tr("common.close"))

    def load_history(self):
        try:
            logs = self.manager.batches.get_price_change_history(
                product_id=self.product_id,
                batch_id=self.batch_id,
                limit=200
            )
            self.table.setRowCount(0)
            if not logs:
                self.table.insertRow(0)
                item = QTableWidgetItem(tr("inventory.dialogs.price_history.empty_msg"))
                item.setTextAlignment(Qt.AlignCenter)
                item.setForeground(QColor("#7f8c8d"))
                self.table.setItem(0, 0, item)
                self.table.setSpan(0, 0, 1, 8)
                return

            for r, log in enumerate(logs):
                self.table.insertRow(r)
                dt_str = str(log.get('Changed_At', ''))[:19]
                user_str = log.get('Changed_By_Name') or tr("inventory.dialogs.price_history.system_user")
                lot_str = log.get('Lot_Number') or "---"
                price_type = log.get('Price_Type') or tr("inventory.dialogs.price_history.default_price_type")
                old_p = float(log.get('Old_Price') or 0.0)
                new_p = float(log.get('New_Price') or 0.0)
                diff = new_p - old_p
                reason = log.get('Reason') or "---"

                def _item(text, align=Qt.AlignLeft | Qt.AlignVCenter, color=None, bold=False):
                    it = QTableWidgetItem(str(text))
                    it.setTextAlignment(align)
                    if color:
                        it.setForeground(color)
                    if bold:
                        font = it.font()
                        font.setBold(True)
                        it.setFont(font)
                    return it

                self.table.setItem(r, 0, _item(dt_str))
                self.table.setItem(r, 1, _item(user_str))
                self.table.setItem(r, 2, _item(lot_str, align=Qt.AlignCenter))
                self.table.setItem(r, 3, _item(price_type, bold=True))
                self.table.setItem(r, 4, _item(format_money(old_p), align=Qt.AlignRight | Qt.AlignVCenter))
                self.table.setItem(r, 5, _item(format_money(new_p), align=Qt.AlignRight | Qt.AlignVCenter, bold=True))

                diff_color = QColor("#27ae60") if diff > 0 else (QColor("#c0392b") if diff < 0 else QColor("#7f8c8d"))
                diff_sign = "+" if diff > 0 else ""
                diff_str = f"{diff_sign}{format_money(diff)}"
                self.table.setItem(r, 6, _item(diff_str, align=Qt.AlignRight | Qt.AlignVCenter, color=diff_color, bold=True))
                self.table.setItem(r, 7, _item(reason))

        except Exception as e:
            QMessageBox.critical(self, tr("common.error"), tr("inventory.dialogs.price_history.load_error", error=e))


# ==============================================================================
# 10. Modify Sales Prices Dialog
# ==============================================================================

class ModifySalesPricesDialog(QDialog):
    """حوار تعديل أسعار البيع (Prix Vente 1, 2, 3, 4 et TVA) مع احتساب الهامش والتدقيق"""

    def __init__(self, batch_data, manager, parent=None):
        super().__init__(parent)
        self.batch_data = batch_data
        self.manager = manager
        self.current_user = getattr(parent, 'current_user', None) if parent else None

        self.setObjectName("ModifySalesPricesDialog")
        self.setModal(True)
        self.resize(650, 520)
        self.setStyleSheet(scoped_dialog_qss("ModifySalesPricesDialog", bg=CARD_BG))

        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _prices_group_qss(self):
        side = "right: 10px;" if is_rtl() else "left: 10px;"
        return f"""
            QGroupBox#ModifyPricesGroup {{
                font-weight: 700;
                color: {BRAND_TEAL};
                border: 1px solid {BORDER_HAIRLINE};
                border-radius: 8px;
                margin-top: 6px;
                padding-top: 14px;
                background-color: {CARD_BG};
            }}
            QGroupBox#ModifyPricesGroup::title {{
                subcontrol-origin: margin;
                {side}
                padding: 0 6px;
                background-color: {CARD_BG};
            }}
            QGroupBox#ModifyPricesGroup QDoubleSpinBox,
            QGroupBox#ModifyPricesGroup QComboBox,
            QGroupBox#ModifyPricesGroup QLineEdit {{
                background-color: {CARD_BG};
                border: 1px solid {BORDER_CONTROL};
                border-radius: 6px;
                padding: 4px 8px;
                min-height: 28px;
                font-size: 12px;
                color: {TEXT_PRIMARY};
            }}
            QGroupBox#ModifyPricesGroup QDoubleSpinBox:focus,
            QGroupBox#ModifyPricesGroup QComboBox:focus,
            QGroupBox#ModifyPricesGroup QLineEdit:focus {{
                border: 1.5px solid {BRAND_TEAL};
            }}
        """

    def _audit_group_qss(self):
        side = "right: 10px;" if is_rtl() else "left: 10px;"
        return f"""
            QGroupBox#ModifyAuditGroup {{
                font-weight: 700;
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_HAIRLINE};
                border-radius: 8px;
                margin-top: 6px;
                padding-top: 14px;
                background-color: {CARD_BG};
            }}
            QGroupBox#ModifyAuditGroup::title {{
                subcontrol-origin: margin;
                {side}
                padding: 0 6px;
                background-color: {CARD_BG};
            }}
        """

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(12)

        # 1. Product & Batch Summary Card
        card = QFrame()
        card.setObjectName("ModifyPriceBatchCard")
        card.setStyleSheet("""
            QFrame#ModifyPriceBatchCard {
                background-color: #f8fafc;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-radius: 4px;
                padding: 8px;
            }
            QFrame#ModifyPriceBatchCard QLabel {
                font-size: 12px;
                color: #2c3e50;
                border: none;
                background: transparent;
            }
        """)
        card_layout = QGridLayout(card)
        card_layout.setContentsMargins(5, 5, 5, 5)
        card_layout.setSpacing(8)

        prod_name = self.batch_data.get('Product_Name', '---')
        lot_no = self.batch_data.get('Lot_Number', '---')
        stock_qty = format_quantity(self.batch_data.get('Quantity_Current', 0))
        unit_str = self.batch_data.get('Stock_Unit') or tr("inventory.dialogs.unpack_transfer.unit_generic")

        # Coût d'achat pour calcul de marge
        self.unit_cost_ht = float(self.batch_data.get('Unit_Price_Received', 0.0) or 0.0)
        disc = float(self.batch_data.get('Discount_Percent', 0.0) or 0.0) / 100.0
        tax = float(self.batch_data.get('Tax_Rate_Percent', 0.0) or 0.0) / 100.0
        self.unit_cost_ttc = self.unit_cost_ht * (1 - disc) * (1 + tax)

        self.lbl_card_prod = QLabel()
        self.lbl_card_lot = QLabel()
        self.lbl_card_stock = QLabel()
        self.lbl_card_cost_ht = QLabel()
        self.lbl_card_cost_ttc = QLabel()

        card_layout.addWidget(self.lbl_card_prod, 0, 0)
        card_layout.addWidget(QLabel(f"<b>{prod_name}</b>"), 0, 1, 1, 3)

        card_layout.addWidget(self.lbl_card_lot, 1, 0)
        card_layout.addWidget(QLabel(lot_no), 1, 1)

        card_layout.addWidget(self.lbl_card_stock, 1, 2)
        card_layout.addWidget(QLabel(f"<b>{stock_qty} {unit_str}</b>"), 1, 3)

        card_layout.addWidget(self.lbl_card_cost_ht, 2, 0)
        card_layout.addWidget(QLabel(f"{format_money(self.unit_cost_ht)} DA"), 2, 1)

        card_layout.addWidget(self.lbl_card_cost_ttc, 2, 2)
        card_layout.addWidget(QLabel(f"{format_money(self.unit_cost_ttc)} DA"), 2, 3)

        main_layout.addWidget(card)

        # 2. Formulaire des Prix de Vente
        self.group_prices = QGroupBox()
        self.group_prices.setObjectName("ModifyPricesGroup")
        self.group_prices.setStyleSheet(self._prices_group_qss())

        form_layout = QGridLayout(self.group_prices)
        form_layout.setContentsMargins(12, 12, 12, 12)
        form_layout.setSpacing(10)

        # Prix Vente 1 (Principal)
        self.lbl_p1 = QLabel()
        form_layout.addWidget(self.lbl_p1, 0, 0)
        self.spin_p1 = QDoubleSpinBox()
        self.spin_p1.setRange(0.0, 99999999.99)
        self.spin_p1.setDecimals(2)
        self.spin_p1.setValue(float(self.batch_data.get('Selling_Price_HT', 0.0) or 0.0))
        self.spin_p1.setSuffix(" DA")
        self.spin_p1.valueChanged.connect(self._update_margin_label)
        form_layout.addWidget(self.spin_p1, 0, 1)

        self.lbl_margin = QLabel()
        self.lbl_margin.setStyleSheet("font-size: 11px; font-weight: bold;")
        form_layout.addWidget(self.lbl_margin, 0, 2)

        # TVA Vente (masquée — 0%)
        self.lbl_tva_v = QLabel()
        self.lbl_tva_v.setVisible(False)
        form_layout.addWidget(self.lbl_tva_v, 1, 0)
        self.spin_tva = QDoubleSpinBox()
        self.spin_tva.setRange(0.0, 100.0)
        self.spin_tva.setDecimals(2)
        self.spin_tva.setValue(0.0)
        self.spin_tva.setSuffix(" %")
        self.spin_tva.setVisible(False)
        form_layout.addWidget(self.spin_tva, 1, 1)

        # Prix Vente 2
        self.lbl_p2 = QLabel()
        form_layout.addWidget(self.lbl_p2, 2, 0)
        self.spin_p2 = QDoubleSpinBox()
        self.spin_p2.setRange(0.0, 99999999.99)
        self.spin_p2.setDecimals(2)
        self.spin_p2.setValue(float(self.batch_data.get('Selling_Price_HT_2', 0.0) or 0.0))
        self.spin_p2.setSuffix(" DA")
        form_layout.addWidget(self.spin_p2, 2, 1)

        # Prix Vente 3
        self.lbl_p3 = QLabel()
        form_layout.addWidget(self.lbl_p3, 3, 0)
        self.spin_p3 = QDoubleSpinBox()
        self.spin_p3.setRange(0.0, 99999999.99)
        self.spin_p3.setDecimals(2)
        self.spin_p3.setValue(float(self.batch_data.get('Selling_Price_HT_3', 0.0) or 0.0))
        self.spin_p3.setSuffix(" DA")
        form_layout.addWidget(self.spin_p3, 3, 1)

        # Prix Vente 4
        self.lbl_p4 = QLabel()
        form_layout.addWidget(self.lbl_p4, 4, 0)
        self.spin_p4 = QDoubleSpinBox()
        self.spin_p4.setRange(0.0, 99999999.99)
        self.spin_p4.setDecimals(2)
        self.spin_p4.setValue(float(self.batch_data.get('Selling_Price_HT_4', 0.0) or 0.0))
        self.spin_p4.setSuffix(" DA")
        form_layout.addWidget(self.spin_p4, 4, 1)

        main_layout.addWidget(self.group_prices)

        # 3. Scope & Audit Reason
        self.group_audit = QGroupBox()
        self.group_audit.setObjectName("ModifyAuditGroup")
        self.group_audit.setStyleSheet(self._audit_group_qss())
        audit_layout = QVBoxLayout(self.group_audit)
        audit_layout.setContentsMargins(12, 12, 12, 12)
        audit_layout.setSpacing(8)

        reason_layout = QHBoxLayout()
        self.lbl_reason = QLabel()
        reason_layout.addWidget(self.lbl_reason)
        self.combo_reason = QComboBox()
        self.combo_reason.setEditable(True)
        for reason_key in ("periodic", "supplier_hike", "market", "promo", "typo", "other"):
            self.combo_reason.addItem("", reason_key)
        reason_layout.addWidget(self.combo_reason, 1)
        audit_layout.addLayout(reason_layout)

        self.cb_all_batches = QCheckBox()
        self.cb_all_batches.setStyleSheet(f"font-weight: 700; color: {STATUS_WARN}; padding-top: 4px;")
        audit_layout.addWidget(self.cb_all_batches)

        main_layout.addWidget(self.group_audit)

        # 4. Action Buttons
        btn_bar = QHBoxLayout()

        self.btn_history = QPushButton()
        self.btn_history.setCursor(Qt.PointingHandCursor)
        self.btn_history.setMinimumHeight(34)
        self.btn_history.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_history.clicked.connect(self.open_history_view)
        btn_bar.addWidget(self.btn_history)

        btn_bar.addStretch()

        self.btn_cancel = QPushButton()
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setMinimumHeight(34)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_cancel.clicked.connect(self.reject)
        btn_bar.addWidget(self.btn_cancel)

        self.btn_save = QPushButton()
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.setMinimumHeight(36)
        self.btn_save.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_save.clicked.connect(self.save_prices)
        btn_bar.addWidget(self.btn_save)

        main_layout.addLayout(btn_bar)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        prod_name = self.batch_data.get('Product_Name') or tr("inventory.common.product")
        self.setWindowTitle(tr("inventory.dialogs.modify_prices.title", product=prod_name))
        self.lbl_card_prod.setText(tr("inventory.dialogs.modify_prices.lbl_product"))
        self.lbl_card_lot.setText(tr("inventory.dialogs.modify_prices.lbl_lot"))
        self.lbl_card_stock.setText(tr("inventory.dialogs.modify_prices.lbl_stock"))
        self.lbl_card_cost_ht.setText(tr("inventory.dialogs.modify_prices.lbl_cost_ht"))
        self.lbl_card_cost_ttc.setText(tr("inventory.dialogs.modify_prices.lbl_cost_ttc"))
        self.group_prices.setTitle(tr("inventory.dialogs.modify_prices.grp_prices"))
        self.group_prices.setStyleSheet(self._prices_group_qss())
        self.lbl_p1.setText(tr("inventory.dialogs.modify_prices.lbl_p1"))
        self.lbl_tva_v.setText(tr("inventory.dialogs.modify_prices.lbl_tva"))
        self.lbl_p2.setText(tr("inventory.dialogs.modify_prices.lbl_p2"))
        self.lbl_p3.setText(tr("inventory.dialogs.modify_prices.lbl_p3"))
        self.lbl_p4.setText(tr("inventory.dialogs.modify_prices.lbl_p4"))
        self.group_audit.setTitle(tr("inventory.dialogs.modify_prices.grp_audit"))
        self.group_audit.setStyleSheet(self._audit_group_qss())
        self.lbl_reason.setText(tr("inventory.dialogs.modify_prices.lbl_reason"))
        curr_idx = self.combo_reason.currentIndex()
        for idx in range(self.combo_reason.count()):
            rk = self.combo_reason.itemData(idx)
            if rk:
                self.combo_reason.setItemText(idx, tr(f"inventory.dialogs.modify_prices.reasons.{rk}"))
        if 0 <= curr_idx < self.combo_reason.count():
            self.combo_reason.setCurrentIndex(curr_idx)
        self.cb_all_batches.setText(tr("inventory.dialogs.modify_prices.chk_all_batches"))
        self.btn_history.setText(tr("inventory.dialogs.modify_prices.btn_history"))
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_save.setText(tr("inventory.dialogs.modify_prices.btn_save"))
        self._update_margin_label()

    def _update_margin_label(self):
        p1 = self.spin_p1.value()
        if self.unit_cost_ht > 0 and p1 > 0:
            margin_da = p1 - self.unit_cost_ht
            margin_pct = (margin_da / self.unit_cost_ht) * 100.0
            color = "#27ae60" if margin_da >= 0 else "#c0392b"
            sign = "+" if margin_da >= 0 else ""
            self.lbl_margin.setText(
                tr(
                    "inventory.dialogs.modify_prices.margin_fmt",
                    sign=sign,
                    amount=format_money(margin_da),
                    pct=f"{margin_pct:.1f}",
                )
            )
            self.lbl_margin.setStyleSheet(f"font-size: 11px; font-weight: bold; color: {color};")
        else:
            self.lbl_margin.setText("")

    def open_history_view(self):
        dlg = PriceHistoryDialog(
            manager=self.manager,
            parent=self,
            batch_id=self.batch_data.get('Batch_ID'),
            product_id=self.batch_data.get('Product_ID'),
            product_name=self.batch_data.get('Product_Name', '')
        )
        dlg.exec()

    def save_prices(self):
        user_id = getattr(self.current_user, 'get', lambda k, d=None: None)('User_ID') if self.current_user else None
        if not user_id and hasattr(self.parent(), 'window'):
            win = self.parent().window()
            if hasattr(win, 'current_user') and isinstance(win.current_user, dict):
                user_id = win.current_user.get('User_ID')

        new_prices = {
            'Selling_Price_HT': Decimal(str(self.spin_p1.value())),
            'Selling_Price_HT_2': Decimal(str(self.spin_p2.value())),
            'Selling_Price_HT_3': Decimal(str(self.spin_p3.value())),
            'Selling_Price_HT_4': Decimal(str(self.spin_p4.value())),
            'Selling_TVA_Percent': Decimal(str(self.spin_tva.value()))
        }

        update_all = self.cb_all_batches.isChecked()
        reason = self.combo_reason.currentText().strip()

        success, err, count = self.manager.batches.update_batch_sales_prices(
            batch_id=self.batch_data['Batch_ID'],
            new_prices=new_prices,
            update_all_product_batches=update_all,
            reason=reason,
            user_id=user_id
        )

        if success:
            msg = tr("inventory.dialogs.modify_prices.save_success", count=count)
            if update_all:
                msg += tr("inventory.dialogs.modify_prices.save_success_sync")
            QMessageBox.information(self, tr("common.success"), msg)
            super().accept()
        else:
            QMessageBox.critical(self, tr("common.error"), tr("inventory.dialogs.modify_prices.save_error", err=err))


class AdminStockAuthDialog(QDialog):
    """Dialogue d'authentification Administrateur requis pour Sortie et Ajustement de stock."""

    def __init__(self, action_label: str, item_summary: str, data_manager=None, parent=None):
        super().__init__(parent)
        self.setObjectName("AdminStockAuthDialog")
        self.action_label = action_label
        self.item_summary = item_summary
        self.resize(440, 320)
        self.setMinimumSize(340, 260)
        self.setStyleSheet(scoped_dialog_qss("AdminStockAuthDialog", bg=CARD_BG))
        self.data_manager = data_manager
        self.approved = False
        self.admin_user_id = None
        self._init_ui(action_label, item_summary)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self, action_label: str, item_summary: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 14px; font-weight: bold; color: #007572;")
        layout.addWidget(self.lbl_title)

        card = QFrame()
        card.setObjectName("AdminAuthSummaryCard")
        card.setStyleSheet(
            "QFrame#AdminAuthSummaryCard { background-color: #F8FAFC; border: 1px solid #DDE3EA; border-radius: 6px; }"
            "QFrame#AdminAuthSummaryCard QLabel { border: none; background: transparent; }"
        )
        card_form = QFormLayout(card)
        card_form.setContentsMargins(12, 8, 12, 8)
        card_form.setSpacing(4)
        self.lbl_card_action = QLabel()
        self.lbl_card_item = QLabel()
        card_form.addRow(self.lbl_card_action, QLabel(f"<b>{action_label}</b>"))
        card_form.addRow(self.lbl_card_item, QLabel(f"<b>{item_summary}</b>"))
        layout.addWidget(card)

        self.lbl_u = QLabel()
        self.lbl_u.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        layout.addWidget(self.lbl_u)
        self.txt_admin_user = QLineEdit("admin")
        self.txt_admin_user.setFixedHeight(34)
        layout.addWidget(self.txt_admin_user)

        self.lbl_p = QLabel()
        self.lbl_p.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        layout.addWidget(self.lbl_p)
        self.txt_password = QLineEdit()
        self.txt_password.setFixedHeight(34)
        self.txt_password.setEchoMode(QLineEdit.Password)
        self.txt_password.returnPressed.connect(self._verify_credentials)
        layout.addWidget(self.txt_password)

        layout.addStretch()

        btn_box = QHBoxLayout()
        btn_box.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel)

        self.btn_auth = QPushButton()
        self.btn_auth.setFixedHeight(36)
        self.btn_auth.setCursor(Qt.PointingHandCursor)
        self.btn_auth.setStyleSheet(
            "QPushButton { background-color: #007572; color: white; font-weight: bold; "
            "padding: 0 16px; border-radius: 5px; border: none; }"
            "QPushButton:hover { background-color: #005A57; }"
        )
        self.btn_auth.clicked.connect(self._verify_credentials)
        btn_box.addWidget(self.btn_auth)
        layout.addLayout(btn_box)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.admin_auth.title", action=self.action_label))
        self.lbl_title.setText(tr("inventory.dialogs.admin_auth.header", action=self.action_label))
        self.lbl_card_action.setText(tr("inventory.dialogs.admin_auth.lbl_action"))
        self.lbl_card_item.setText(tr("inventory.dialogs.admin_auth.lbl_item"))
        self.lbl_u.setText(tr("inventory.dialogs.admin_auth.lbl_user"))
        self.lbl_p.setText(tr("inventory.dialogs.admin_auth.lbl_password"))
        self.txt_password.setPlaceholderText(tr("inventory.dialogs.admin_auth.password_placeholder"))
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_auth.setText(tr("inventory.dialogs.admin_auth.btn_authorize"))

    def _verify_credentials(self) -> None:
        username = self.txt_admin_user.text().strip() or "admin"
        secret = self.txt_password.text().strip()
        if not secret:
            QMessageBox.warning(self, tr("common.required_field"), tr("inventory.dialogs.admin_auth.err_empty_password"))
            self.txt_password.setFocus()
            return

        if self.data_manager and hasattr(self.data_manager, "users"):
            user = self.data_manager.users.authenticate(username, secret)
            from ui.navigation_permissions import has_permission
            if user and has_permission(user, "tab_inv_stock_auth"):
                self.approved = True
                self.admin_user_id = int(user.get("User_ID") or 1)
                self.accept()
                return

        QMessageBox.warning(
            self,
            tr("inventory.dialogs.admin_auth.err_denied_title"),
            tr("inventory.dialogs.admin_auth.err_denied_msg"),
        )
        self.txt_password.clear()
        self.txt_password.setFocus()


class DirectBonRetourDialog(QDialog):
    """نافذة مبسطة لإنشاء Bon de Retour / Avoir مباشرة من المخزون الحالي بخانة إدخال واحدة للكمية."""

    def __init__(self, batch_data: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("DirectBonRetourDialog")
        self.batch_data = batch_data or {}
        self.resize(430, 260)
        self.setMinimumSize(340, 220)
        self.setStyleSheet(scoped_dialog_qss("DirectBonRetourDialog", bg=CARD_BG))
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 14px; font-weight: bold; color: #007572;")
        layout.addWidget(self.lbl_title)

        card = QFrame()
        card.setObjectName("AdminAuthSummaryCard")
        card.setStyleSheet(
            "QFrame#AdminAuthSummaryCard { background-color: #F8FAFC; border: 1px solid #DDE3EA; border-radius: 6px; }"
            "QFrame#AdminAuthSummaryCard QLabel { border: none; background: transparent; }"
        )
        form = QFormLayout(card)
        form.setContentsMargins(12, 10, 12, 10)
        form.setSpacing(6)

        prod_name = self.batch_data.get("Product_Name") or "---"
        sup_name = self.batch_data.get("Supplier_Name") or "---"
        br_id = self.batch_data.get("BR_ID")
        bl_ref = (
            self.batch_data.get("Supplier_BL_Ref")
            or self.batch_data.get("BL_Number")
            or self.batch_data.get("Supplier_Invoice_Ref")
            or (f"BR #{br_id}" if br_id else "---")
        )
        self.max_qty = max(1, quantity_to_int(self.batch_data.get("Quantity_Current", 1)))

        self.lbl_prod_key = QLabel()
        self.lbl_sup_key = QLabel()
        self.lbl_bl_key = QLabel()
        form.addRow(self.lbl_prod_key, QLabel(f"<b>{prod_name}</b>"))
        form.addRow(self.lbl_sup_key, QLabel(f"<b>{sup_name}</b>"))
        form.addRow(self.lbl_bl_key, QLabel(f"<b>{bl_ref}</b>"))
        layout.addWidget(card)

        qty_row = QHBoxLayout()
        self.lbl_qty = QLabel()
        qty_row.addWidget(self.lbl_qty)
        self.spin_qty_return = QSpinBox()
        self.spin_qty_return.setRange(1, self.max_qty)
        self.spin_qty_return.setValue(1)
        self.spin_qty_return.setFixedHeight(34)
        self.spin_qty_return.setMinimumWidth(110)
        qty_row.addWidget(self.spin_qty_return)
        layout.addLayout(qty_row)

        layout.addStretch()

        btn_box = QHBoxLayout()
        btn_box.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel)

        self.btn_confirm = QPushButton()
        self.btn_confirm.setFixedHeight(36)
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet(
            "QPushButton { background-color: #007572; color: white; font-weight: bold; "
            "padding: 0 16px; border-radius: 5px; border: none; }"
            "QPushButton:hover { background-color: #005A57; }"
        )
        self.btn_confirm.clicked.connect(self.accept)
        btn_box.addWidget(self.btn_confirm)
        layout.addLayout(btn_box)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.direct_bon_retour.title"))
        self.lbl_title.setText(tr("inventory.dialogs.direct_bon_retour.header"))
        self.lbl_prod_key.setText(tr("inventory.dialogs.direct_bon_retour.lbl_product"))
        self.lbl_sup_key.setText(tr("inventory.dialogs.direct_bon_retour.lbl_supplier"))
        self.lbl_bl_key.setText(tr("inventory.dialogs.direct_bon_retour.lbl_bl"))
        self.lbl_qty.setText(tr("inventory.dialogs.direct_bon_retour.lbl_qty", max_qty=self.max_qty))
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_confirm.setText(tr("inventory.dialogs.direct_bon_retour.btn_confirm"))

    def get_qty(self) -> int:
        return int(self.spin_qty_return.value())
