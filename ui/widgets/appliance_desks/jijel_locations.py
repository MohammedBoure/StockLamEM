# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/jijel_locations.py
=============================================
Predefined Wilaya de Jijel (18) communes and well-known city neighborhoods
for fast autocomplete in delivery location fields while allowing free-text
manual entry at any time.
"""

from typing import List

from PySide6.QtCore import Qt, QStringListModel
from PySide6.QtWidgets import QCompleter, QLineEdit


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
