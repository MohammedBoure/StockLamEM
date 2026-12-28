# ui/widgets/inventory/quick_actions.py

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
                               QDialog, QVBoxLayout, QFormLayout, QDialogButtonBox, QSpinBox,
                               QLabel,
)
from i18n import get_translator, is_rtl, tr
from ui.formatting import quantity_to_int
from ui.theme_tokens import STATUS_DANGER, scoped_dialog_qss
from .location_tree_combo import LocationTreeComboBox # تأكد من المسار الصحيح

class QuickTransferDialog(QDialog):
    """
    نافذة صغيرة للتحويل السريع (Transfert)
    تطلب: الوجهة + الكمية
    """
    def __init__(self, batch_data, location_manager, parent=None):
        super().__init__(parent)
        self.batch_data = batch_data or {}
        self.setObjectName("QuickTransferDialog")
        self.setModal(True)
        self.resize(360, 210)
        self.setStyleSheet(scoped_dialog_qss("QuickTransferDialog"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # 1. عرض معلومات المنتج واللوت
        self.lbl_info = QLabel()
        layout.addWidget(self.lbl_info)

        # 2. نموذج الإدخال
        form = QFormLayout()

        # اختيار الوجهة
        self.lbl_dest = QLabel()
        self.dest_combo = LocationTreeComboBox(location_manager)
        form.addRow(self.lbl_dest, self.dest_combo)

        # اختيار الكمية
        self.lbl_qty = QLabel()
        self.qty_spin = QSpinBox()
        max_qty = quantity_to_int(self.batch_data.get('Quantity_Current', 0))
        self.qty_spin.setRange(1, max_qty) # لا يمكن تجاوز الكمية المتوفرة
        self.qty_spin.setValue(1)
        self.qty_spin.setSuffix("")
        self.qty_spin.setStyleSheet("font-weight: bold; font-size: 14px;")
        form.addRow(self.lbl_qty, self.qty_spin)

        layout.addLayout(form)

        # 3. الأزرار (OK / Cancel)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.quick_transfer.title"))
        self.lbl_info.setText(
            tr(
                "inventory.quick_transfer.info_html",
                product=self.batch_data.get('Product_Name'),
                lot=self.batch_data.get('Lot_Number'),
                location=self.batch_data.get('Location_Name'),
            )
        )
        self.dest_combo.setPlaceholderText(tr("inventory.quick_transfer.dest_placeholder"))
        self.lbl_dest.setText(tr("inventory.quick_transfer.dest_label"))
        self.lbl_qty.setText(tr("inventory.quick_transfer.qty_label"))
        ok_btn = self.buttons.button(QDialogButtonBox.Ok)
        if ok_btn:
            ok_btn.setText(tr("inventory.common.ok"))
        cancel_btn = self.buttons.button(QDialogButtonBox.Cancel)
        if cancel_btn:
            cancel_btn.setText(tr("common.cancel"))

    def get_data(self):
        """إرجاع البيانات المدخلة"""
        return {
            'dest_id': self.dest_combo.get_current_location_id(),
            'qty': self.qty_spin.value()
        }

class QuickConsumeDialog(QDialog):
    """
    نافذة صغيرة للاستهلاك السريع (Consommation)
    تطلب: الكمية فقط
    """
    def __init__(self, batch_data, parent=None):
        super().__init__(parent)
        self.batch_data = batch_data or {}
        self.setObjectName("QuickConsumeDialog")
        self.setModal(True)
        self.resize(320, 165)
        self.setStyleSheet(scoped_dialog_qss("QuickConsumeDialog"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # 1. معلومات
        self.lbl_info = QLabel()
        layout.addWidget(self.lbl_info)

        # 2. الكمية
        form = QFormLayout()
        self.lbl_qty = QLabel()
        self.qty_spin = QSpinBox()
        max_qty = quantity_to_int(self.batch_data.get('Quantity_Current', 0))
        self.qty_spin.setRange(1, max_qty)
        self.qty_spin.setValue(1)
        self.qty_spin.setSuffix("")
        self.qty_spin.setStyleSheet(f"font-weight: 700; font-size: 14px; color: {STATUS_DANGER};")
        form.addRow(self.lbl_qty, self.qty_spin)
        layout.addLayout(form)

        # 3. الأزرار
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.quick_consume.title"))
        self.lbl_info.setText(
            tr(
                "inventory.quick_consume.info_html",
                product=self.batch_data.get('Product_Name'),
                lot=self.batch_data.get('Lot_Number'),
            )
        )
        self.lbl_qty.setText(tr("inventory.quick_consume.qty_label"))
        ok_btn = self.buttons.button(QDialogButtonBox.Ok)
        if ok_btn:
            ok_btn.setText(tr("inventory.common.ok"))
        cancel_btn = self.buttons.button(QDialogButtonBox.Cancel)
        if cancel_btn:
            cancel_btn.setText(tr("common.cancel"))

    def get_qty(self):
        return self.qty_spin.value()
