# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/jijel_locations.py
=============================================
Predefined Wilaya de Jijel (18) communes and well-known city neighborhoods
for fast autocomplete + one-click quick chips in delivery location fields
while allowing free-text manual entry at any time.
"""

from typing import List, Optional

from PySide6.QtCore import Qt, QStringListModel
from PySide6.QtWidgets import (
    QCompleter,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.widgets.flow_layout import FlowLayout


# All 28 official communes of Wilaya de Jijel (18) + major Jijel city areas.
# Bilingual labels allow searching in either French or Arabic.
JIJEL_LOCATIONS: List[str] = [
    # Jijel Centre & Quartiers
    "Jijel - Centre Ville (جيجل وسط المدينة)",
    "Jijel - Cité Moussa (حي موسى)",
    "Jijel - Cité 5 Juillet (حي 5 جويلية)",
    "Jijel - 40 Hectares (40 هكتار)",
    "Jijel - 300 Logements (300 مسكن)",
    "Jijel - 1000 Logements (1000 مسكن)",
    "Jijel - Ouled Aissa (أولاد عيسى)",
    "Jijel - El Akabi (العقيبة)",
    "Jijel - El Kantara (القنطرة)",
    "Jijel - Rabta (الرابطة)",
    "Jijel - Ayouf (أيوف)",
    "Jijel - Tassift (تاسيفت)",
    "Jijel - Harratene (حراثن)",
    "Jijel - Mezghitane (مزغيطان)",
    "Jijel - Beaumarchais / Corniche (الكورنيش)",
    "Jijel - Camp Chevalier (كامب شوفاليي)",
    "Jijel - Kissir (كيسير)",
    # Les 28 Communes de la Wilaya de Jijel
    "Jijel (جيجل)",
    "El Aouana (العوانة)",
    "Ziama Mansouriah (زيامة منصورية)",
    "Erraguene (إيراقن سويسي)",
    "Selma Benziada (سلمى بن زيادة)",
    "Texenna (تاكسنة)",
    "Kaous (قاوس)",
    "Emir Abdelkader (الأمير عبد القادر)",
    "Taher (الطاهير)",
    "Chekfa (الشقفة)",
    "Chahna (الشحنة)",
    "Oudjana (وجانة)",
    "Sidi Abdelaziz (سيدي عبد العزيز)",
    "El Kennar Nouchfi (القنار نشفي)",
    "Bordj T'har (برج الطهر)",
    "El Ancer (العنصر)",
    "Kheiri Oued Adjoul (خيري واد عجول)",
    "Djemaa Beni Habibi (الجمعة بني حبيبي)",
    "El Milia (الميلية)",
    "Ouled Yahia Khadrouch (أولاد يحيى خدروش)",
    "Settara (السطارة)",
    "Ghebala (غبالة)",
    "Sidi Maarouf (سيدي معروف)",
    "Ouled Rabah (أولاد رابح)",
    "Bouraoui Belhadef (بوراوي بلهادف)",
    "Boudriaa Ben Yadjis (بودريعة بن ياجيس)",
    "Djimla (جيملة)",
    "Boucif Ouled Askeur (بوسيف أولاد عسكر)",
]

# Most frequently selected Jijel communes/areas for one-click quick chips
JIJEL_QUICK_CHIPS: List[str] = [
    "Jijel - Centre Ville (جيجل وسط المدينة)",
    "Taher (الطاهير)",
    "El Milia (الميلية)",
    "El Aouana (العوانة)",
    "Emir Abdelkader (الأمير عبد القادر)",
    "Kaous (قاوس)",
    "Texenna (تاكسنة)",
    "Chekfa (الشقفة)",
    "Ziama Mansouriah (زيامة منصورية)",
]


def attach_jijel_location_completer(line_edit: QLineEdit) -> QCompleter:
    """Attach a non-restrictive substring QCompleter with Jijel locations.

    Users can pick any suggested commune/neighborhood or type any custom
    delivery address manually without restriction.
    """
    model = QStringListModel(JIJEL_LOCATIONS, line_edit)
    completer = QCompleter(model, line_edit)
    completer.setCaseSensitivity(Qt.CaseInsensitive)
    completer.setFilterMode(Qt.MatchContains)
    completer.setCompletionMode(QCompleter.PopupCompletion)
    completer.setMaxVisibleItems(10)
    line_edit.setCompleter(completer)
    return completer


class JijelLocationPicker(QWidget):
    """Desktop equivalent of mobile JijelLocationField: editable input with
    live Jijel commune/neighborhood autocomplete + one-click quick-pick chips.
    """

    _CHIP_QSS = """
        QPushButton#JijelQuickChip {
            background-color: #F8FAFC;
            color: #334155;
            border: 1px solid #CBD5E1;
            border-radius: 12px;
            padding: 3px 10px;
            font-size: 11px;
            font-weight: 600;
            min-height: 24px;
        }
        QPushButton#JijelQuickChip:hover {
            background-color: #E6F4F1;
            color: #007572;
            border-color: #007572;
        }
        QPushButton#JijelQuickChip:pressed {
            background-color: #CCFBF1;
        }
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.line_edit = QLineEdit(self)
        self.line_edit.setClearButtonEnabled(True)
        self.completer = attach_jijel_location_completer(self.line_edit)
        layout.addWidget(self.line_edit)

        self.chips_layout = FlowLayout(margin=0, h_spacing=5, v_spacing=5)
        self.quick_buttons: List[QPushButton] = []
        for full_loc in JIJEL_QUICK_CHIPS:
            short_label = full_loc.split(" (")[0]
            btn = QPushButton(short_label, self)
            btn.setObjectName("JijelQuickChip")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(full_loc)
            btn.setStyleSheet(self._CHIP_QSS)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.clicked.connect(lambda _checked=False, loc=full_loc: self._select_location(loc))
            self.chips_layout.addWidget(btn)
            self.quick_buttons.append(btn)
        layout.addLayout(self.chips_layout)

    def _select_location(self, location: str) -> None:
        self.line_edit.setText(location)
        self.line_edit.setFocus()

    def text(self) -> str:
        return self.line_edit.text()

    def setText(self, value: str) -> None:
        self.line_edit.setText(value)

    def setPlaceholderText(self, text: str) -> None:
        self.line_edit.setPlaceholderText(text)
