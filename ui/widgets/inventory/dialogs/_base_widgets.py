# -*- coding: utf-8 -*-
"""Shared input widgets and base button retranslation helpers for inventory dialogs."""

from PySide6.QtWidgets import QLineEdit, QSpinBox, QDialogButtonBox
from PySide6.QtCore import Qt, QTimer
from i18n import tr
from ui.widgets.master_data.dialogs import BaseDialog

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
