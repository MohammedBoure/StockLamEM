# ui/widgets/master_data/dialogs/_base.py

import logging
from PySide6.QtCore import QDate, QEvent, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from database.client_manager import generate_unique_client_code
from database.product_manager import generate_random_barcode_candidate
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon


class BaseDialog(QDialog):
    """Fenêtre de dialogue de base unifiée avec thème blanc épuré"""
    def __init__(self, title_key, parent=None, title_kwargs=None):
        super().__init__(parent)
        self._title_key = title_key
        self._title_kwargs = title_kwargs or {}
        self._form_label_bindings = []
        self.setObjectName("MasterBaseDialog")
        self.setModal(True)
        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, CARD_BG, TEXT_PRIMARY
        self.setStyleSheet(f"""
            QDialog#MasterBaseDialog {{
                background-color: {CARD_BG};
            }}
            QDialog#MasterBaseDialog QLabel {{
                color: {TEXT_PRIMARY};
                border: none;
                background: transparent;
            }}
        """)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(12, 12, 12, 12)
        self.layout.setSpacing(10)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setStyleSheet("QScrollArea { background-color: #ffffff; border: none; }")
        self.form_widget = QWidget()
        self.form_widget.setStyleSheet("background-color: #ffffff;")
        self.scroll_area.setWidget(self.form_widget)
        self.layout.addWidget(self.scroll_area, 1)
        
        # Boutons Enregistrer et Annuler (traduits et stylisés au thème de l'application)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.setStyleSheet("background-color: #ffffff;")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.layout.addWidget(self.buttons)

        self.save_btn = self.buttons.button(QDialogButtonBox.Save)
        if self.save_btn:
            self.save_btn.setCursor(Qt.PointingHandCursor)
            self.save_btn.setMinimumHeight(34)
            self.save_btn.setMinimumWidth(100)
            self.save_btn.setStyleSheet(PRIMARY_CTA_QSS)

        self.cancel_btn = self.buttons.button(QDialogButtonBox.Cancel)
        if self.cancel_btn:
            self.cancel_btn.setCursor(Qt.PointingHandCursor)
            self.cancel_btn.setMinimumHeight(34)
            self.cancel_btn.setMinimumWidth(100)
            self.cancel_btn.setStyleSheet(SLATE_OUTLINE_QSS)

    def _add_form_row(self, layout: QFormLayout, key: str, field) -> QLabel:
        lbl = QLabel(tr(key) if key else "")
        layout.addRow(lbl, field)
        if key:
            self._form_label_bindings.append((lbl, key))
        return lbl

    def _bind_label(self, key: str) -> QLabel:
        lbl = QLabel(tr(key))
        self._form_label_bindings.append((lbl, key))
        return lbl

    def _groupbox_qss(self, color: str) -> str:
        side = "right: 10px;" if is_rtl() else "left: 10px;"
        return f"""
            QGroupBox {{
                font-weight: 700; border: 1px solid #E2E8F0;
                border-radius: 8px; margin-top: 10px; padding-top: 12px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin; {side} padding: 0 6px; color: {color};
            }}
        """

    def retranslate_base_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        if self._title_key:
            self.setWindowTitle(tr(self._title_key, **self._title_kwargs))
        if self.save_btn:
            self.save_btn.setText(tr("master_data.dialogs.btn_save"))
        if self.cancel_btn:
            self.cancel_btn.setText(tr("master_data.dialogs.btn_cancel"))
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))

    def retranslate_ui(self):
        self.retranslate_base_ui()

    def make_combo_searchable(self, combo):
        """Rendre un QComboBox filtrable par recherche"""
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.NoInsert)
        combo.completer().setFilterMode(Qt.MatchContains)
        combo.completer().setCaseSensitivity(Qt.CaseInsensitive)


