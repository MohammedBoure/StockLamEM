# -*- coding: utf-8 -*-
"""Waste, adjustment, and batch details inspection dialogs."""

from PySide6.QtWidgets import (
    QVBoxLayout, QFormLayout, QLineEdit, QComboBox, QSpinBox, QLabel, QGroupBox,
)
from PySide6.QtCore import Qt
from i18n import get_translator, is_rtl, tr
from ui.widgets.master_data.dialogs import BaseDialog
from ui.formatting import format_money, format_quantity, quantity_to_int
from ui.theme_tokens import (
    BRAND_TEAL, BRAND_TEAL_TINT, BRAND_TEAL_BORDER, CARD_BG, BORDER_HAIRLINE, TEXT_PRIMARY,
    TEXT_MUTED, STATUS_SUCCESS, STATUS_WARN, STATUS_DANGER,
)

from ._base_widgets import NumericSpinBox, _retranslate_base_dialog_buttons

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
            from ..tabs_batches._table import get_widget_user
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
