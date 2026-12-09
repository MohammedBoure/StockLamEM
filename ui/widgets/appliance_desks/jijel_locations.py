# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/jijel_locations.py
=============================================
Optional 2-step Wilaya de Jijel (18) location selector:
1. Choose a Commune (البلدية - optionnel)
2. Once a Commune is chosen, choose a Quartier / Village (الحي)
3. Editable QLineEdit with substring autocomplete for free manual entry at any time.
"""

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QStringListModel
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)


# Structured map of all 28 official communes of Wilaya de Jijel (18) -> neighborhoods/areas.
JIJEL_COMMUNES_MAP: Dict[str, List[str]] = {
    "Jijel (جيجل)": [
        "Centre Ville (وسط المدينة)",
        "Cité Moussa (حي موسى)",
        "Cité 5 Juillet (حي 5 جويلية)",
        "40 Hectares (40 هكتار)",
        "300 Logements (300 مسكن)",
        "1000 Logements (1000 مسكن)",
        "Ouled Aissa (أولاد عيسى)",
        "El Akabi (العقيبة)",
        "El Kantara (القنطرة)",
        "Rabta (الرابطة)",
        "Ayouf (أيوف)",
        "Tassift (تاسيفت)",
        "Harratene (حراثن)",
        "Mezghitane (مزغيطان)",
        "Beaumarchais / Corniche (الكورنيش)",
        "Camp Chevalier (كامب شوفاليي)",
        "Kissir (كيسير)",
        "El Haddada (الحدادة)",
        "Ouled Bounar (أولاد بوالنار)",
    ],
    "Taher (الطاهير)": [
        "Centre Ville (وسط المدينة)",
        "Bazoul (بازول)",
        "Boukhartoum (بوخرتوم)",
        "Tanafdour (تانفدور)",
        "Dekara (الدكارة)",
        "Cité 1er Novembre (حي 1 نوفمبر)",
        "Cité 8 Mai (حي 8 ماي)",
        "Zouitna (الزويتنة)",
        "Achmi (أشمي)",
        "Aéroport (المطار)",
    ],
    "El Milia (الميلية)": [
        "Centre Ville (وسط المدينة)",
        "Cité 20 Août (حي 20 أوت)",
        "Bouhadid (بوحديد)",
        "Ouled Ali (أولاد علي)",
        "Tamendjar (تامندجر)",
        "Bellara (بلارة)",
        "Cité 5 Juillet (حي 5 جويلية)",
        "Sedaria (السدارية)",
    ],
    "El Aouana (العوانة)": [
        "Centre Ville (وسط المدينة)",
        "Aftis (أفتيس)",
        "Timizert (تيمزريت)",
        "El Aouana Plage (العوانة الساحل)",
        "Dar El Oued (دار الواد)",
        "Boukrich (بوقريش)",
    ],
    "Emir Abdelkader (الأمير عبد القادر)": [
        "Centre Ville (وسط المدينة)",
        "Oued Kissir (واد الكيسير)",
        "Tassift (تاسيفت)",
        "Meharka (المحارقة)",
        "Taher Ouest (الطاهير الغربي)",
    ],
    "Kaous (قاوس)": [
        "Centre Ville (وسط المدينة)",
        "Beni Ahmed (بني أحمد)",
        "Tamezguida (تامزغيدة)",
        "Cheria (الشريعة)",
        "El Merdj (المرج)",
        "Bouassem (بوعاصم)",
    ],
    "Texenna (تاكسنة)": [
        "Centre Ville (وسط المدينة)",
        "Tamentout (تامنتوت)",
        "Bouafroun (بوعفرون)",
        "Tizi (تيزي)",
        "Ouled Askeur (أولاد عسكر)",
    ],
    "Chekfa (الشقفة)": [
        "Centre Ville (وسط المدينة)",
        "Zouitna (الزويتنة)",
        "Ouled Salah (أولاد صالح)",
        "Tamezguida (تامزغيدة)",
        "Bouachir (بوعشير)",
    ],
    "Ziama Mansouriah (زيامة منصورية)": [
        "Centre Ville (وسط المدينة)",
        "Mansouriah (المنصورية)",
        "Taza (تاذة)",
        "Aftis (أفتيس)",
        "El Ghar El Baz (الغار الباز)",
    ],
    "El Ancer (العنصر)": [
        "Centre Ville (وسط المدينة)",
        "Sidi Ali (سيدي علي)",
        "Oued Zhour (واد زهور)",
        "Bellara (بلارة)",
    ],
    "Sidi Abdelaziz (سيدي عبد العزيز)": [
        "Centre Ville (وسط المدينة)",
        "Sidi Abdelaziz Plage (الساحل)",
        "Ouled Aissa (أولاد عيسى)",
    ],
    "Sidi Maarouf (سيدي معروف)": [
        "Centre Ville (وسط المدينة)",
        "Ouled Ali (أولاد علي)",
        "Bouafia (بوعافية)",
    ],
    "Settara (السطارة)": [
        "Centre Ville (وسط المدينة)",
        "Beni Meslem (بني مسلم)",
        "Dar El Oued (دار الواد)",
    ],
    "Ghebala (غبالة)": [
        "Centre Ville (وسط المدينة)",
        "Ouled Rabah (أولاد رابح)",
        "Beni Fetah (بني فتح)",
    ],
    "Chahna (الشحنة)": [
        "Centre Ville (وسط المدينة)",
        "Beni Yadjis (بني ياجيس)",
        "Ouled Bounar (أولاد بوالنار)",
    ],
    "Oudjana (وجانة)": [
        "Centre Ville (وسط المدينة)",
        "Tassift (تاسيفت)",
        "Dar Ben Yadjis (دار بن ياجيس)",
    ],
    "El Kennar Nouchfi (القنار نشفي)": [
        "Centre Ville (وسط المدينة)",
        "El Kennar (القنار)",
        "Nouchfi (نشفي)",
        "Plage (الساحل)",
    ],
    "Bordj T'har (برج الطهر)": [
        "Centre Ville (وسط المدينة)",
        "Ouled Aissa (أولاد عيسى)",
        "Tassift (تاسيفت)",
    ],
    "Kheiri Oued Adjoul (خيري واد عجول)": [
        "Centre Ville (وسط المدينة)",
        "Oued Adjoul (واد عجول)",
        "Plage (الساحل)",
    ],
    "Djemaa Beni Habibi (الجمعة بني حبيبي)": [
        "Centre Ville (وسط المدينة)",
        "Beni Habibi (بني حبيبي)",
        "Ouled Salah (أولاد صالح)",
    ],
    "Ouled Yahia Khadrouch (أولاد يحيى خدروش)": [
        "Centre Ville (وسط المدينة)",
        "Khadrouch (خدروش)",
        "Ouled Yahia (أولاد يحيى)",
    ],
    "Ouled Rabah (أولاد رابح)": [
        "Centre Ville (وسط المدينة)",
        "Beni Khattab (بني خطاب)",
    ],
    "Bouraoui Belhadef (بوراوي بلهادف)": [
        "Centre Ville (وسط المدينة)",
        "Belhadef (بلهادف)",
    ],
    "Boudriaa Ben Yadjis (بودريعة بن ياجيس)": [
        "Centre Ville (وسط المدينة)",
        "Ben Yadjis (بن ياجيس)",
    ],
    "Djimla (جيملة)": [
        "Centre Ville (وسط المدينة)",
        "Tamentout (تامنتوت)",
        "Beni Fetah (بني فتح)",
    ],
    "Selma Benziada (سلمى بن زيادة)": [
        "Centre Ville (وسط المدينة)",
        "Benziada (بن زيادة)",
    ],
    "Erraguene (إيراقن سويسي)": [
        "Centre Ville (وسط المدينة)",
        "Souissi (سويسي)",
    ],
    "Boucif Ouled Askeur (بوسيف أولاد عسكر)": [
        "Centre Ville (وسط المدينة)",
        "Ouled Askeur (أولاد عسكر)",
    ],
}

# Flat list derived from the structured map for QCompleter substring search
JIJEL_LOCATIONS: List[str] = [
    f"{commune} - {quartier}"
    for commune, quartiers in JIJEL_COMMUNES_MAP.items()
    for quartier in quartiers
] + list(JIJEL_COMMUNES_MAP.keys())


def attach_jijel_location_completer(line_edit: QLineEdit) -> QCompleter:
    """Attach a non-restrictive substring QCompleter with all Jijel communes & neighborhoods."""
    model = QStringListModel(JIJEL_LOCATIONS, line_edit)
    completer = QCompleter(model, line_edit)
    completer.setCaseSensitivity(Qt.CaseInsensitive)
    completer.setFilterMode(Qt.MatchContains)
    completer.setCompletionMode(QCompleter.PopupCompletion)
    completer.setMaxVisibleItems(10)
    line_edit.setCompleter(completer)
    return completer


class JijelLocationPicker(QWidget):
    """Desktop optional 2-step Jijel location selector:
    1) Commune dropdown (البلدية - optionnel)
    2) Quartier dropdown (الحي) revealed dynamically once a Commune is chosen
    3) Free-text QLineEdit (with autocomplete) so the user can always type manually.
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Row 1: Optional Commune -> Quartier cascading dropdowns
        combos_row = QHBoxLayout()
        combos_row.setContentsMargins(0, 0, 0, 0)
        combos_row.setSpacing(6)

        self.cbo_commune = QComboBox(self)
        self.cbo_commune.addItem("— Commune / البلدية (optionnel) —", None)
        for commune in JIJEL_COMMUNES_MAP.keys():
            self.cbo_commune.addItem(commune, commune)
        self.cbo_commune.currentIndexChanged.connect(self._on_commune_changed)
        combos_row.addWidget(self.cbo_commune, 1)

        self.cbo_quartier = QComboBox(self)
        self.cbo_quartier.addItem("— Quartier / الحي —", None)
        self.cbo_quartier.setVisible(False)
        self.cbo_quartier.currentIndexChanged.connect(self._on_quartier_changed)
        combos_row.addWidget(self.cbo_quartier, 1)

        layout.addLayout(combos_row)

        # Row 2: Free-text editable field (optional manual entry or override)
        self.line_edit = QLineEdit(self)
        self.line_edit.setClearButtonEnabled(True)
        self.completer = attach_jijel_location_completer(self.line_edit)
        layout.addWidget(self.line_edit)

    def _on_commune_changed(self, _index: int) -> None:
        commune = self.cbo_commune.currentData()
        self.cbo_quartier.blockSignals(True)
        self.cbo_quartier.clear()
        self.cbo_quartier.addItem("— Quartier / الحي —", None)
        if commune and commune in JIJEL_COMMUNES_MAP:
            for q in JIJEL_COMMUNES_MAP[commune]:
                self.cbo_quartier.addItem(q, q)
            self.cbo_quartier.setVisible(True)
            self.line_edit.setText(commune)
        else:
            self.cbo_quartier.setVisible(False)
        self.cbo_quartier.blockSignals(False)

    def _on_quartier_changed(self, _index: int) -> None:
        commune = self.cbo_commune.currentData()
        quartier = self.cbo_quartier.currentData()
        if commune and quartier:
            self.line_edit.setText(f"{commune} - {quartier}")
        elif commune:
            self.line_edit.setText(commune)

    def text(self) -> str:
        return self.line_edit.text()

    def setText(self, value: str) -> None:
        clean = str(value or "").strip()
        self.line_edit.setText(clean)
        self.cbo_commune.blockSignals(True)
        self.cbo_quartier.blockSignals(True)
        matched_commune = None
        matched_quartier = None
        for commune, quartiers in JIJEL_COMMUNES_MAP.items():
            if clean == commune:
                matched_commune = commune
                break
            prefix = f"{commune} - "
            if clean.startswith(prefix):
                matched_commune = commune
                rest = clean[len(prefix):].strip()
                if rest in quartiers:
                    matched_quartier = rest
                break
        if matched_commune:
            idx = self.cbo_commune.findData(matched_commune)
            if idx >= 0:
                self.cbo_commune.setCurrentIndex(idx)
            self.cbo_quartier.clear()
            self.cbo_quartier.addItem("— Quartier / الحي —", None)
            for q in JIJEL_COMMUNES_MAP[matched_commune]:
                self.cbo_quartier.addItem(q, q)
            self.cbo_quartier.setVisible(True)
            if matched_quartier:
                q_idx = self.cbo_quartier.findData(matched_quartier)
                if q_idx >= 0:
                    self.cbo_quartier.setCurrentIndex(q_idx)
        else:
            self.cbo_commune.setCurrentIndex(0)
            self.cbo_quartier.setVisible(False)
        self.cbo_commune.blockSignals(False)
        self.cbo_quartier.blockSignals(False)

    def setPlaceholderText(self, text: str) -> None:
        self.line_edit.setPlaceholderText(text)
