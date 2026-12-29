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

from i18n import get_translator, is_rtl, tr
from PySide6.QtCore import Qt, QStringListModel
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)


# Structured map of all 28 official communes of Wilaya de Jijel (18) -> verified localities & neighborhoods.
JIJEL_COMMUNES_MAP: Dict[str, List[str]] = {
    "Jijel (جيجل)": [
        "Centre Ville (وسط المدينة)",
        "Cité Moussa (حي موسى)",
        "Cité 5 Juillet (حي 5 جويلية)",
        "40 Hectares (40 هكتار)",
        "300 Logements (300 مسكن)",
        "1000 Logements (1000 مسكن)",
        "Ouled Aïssa (أولاد عيسى)",
        "Ouled Bounar (أولاد بوالنار)",
        "El Akabi (العقيبة)",
        "El Kantara (القنطرة)",
        "Rabta (الرابطة)",
        "Ayouf (أيوف)",
        "Harratene (حراثن)",
        "Mezghitane (مزغيطان)",
        "Beaumarchais / Corniche (بومارشي / الكورنيش)",
        "Camp Chevalier (كامب شوفاليي)",
        "Kotama (كتامة)",
        "El Haddada (الحدادة)",
        "El Djarf (الجرف)",
        "Boughdir (بوغدير)",
        "Boukhenous (بوخنوس)",
        "Amezoui (أمزاوي)",
        "Assoule (أصول)",
        "Beni Ahmed (بني أحمد)",
        "Leghrifet / Grand Phare (لغريفت / المنارة الكبرى)",
        "Thora (ثورة)",
    ],
    "Erraguene (إيراقن سويسي)": [
        "Erraguene Souici (إيراقن سويسي)",
        "Boughdir (بوغدير)",
        "Aïn Diba (عين الديبة)",
        "Aïn Lebna (عين لبنة)",
        "Assoumar (أسومار)",
        "Bouamara (بوعمارة)",
        "El Kouf (الكوف)",
        "Hadjer Ennahl (حجر النحل)",
        "Merdj El Ghoul (مرج الغول)",
        "Ouled Bourenane (أولاد بورنان)",
        "Serghina (سرغينة)",
        "Tighladène (تيغلادان)",
        "Zaouia (الزاوية)",
        "Zenata (زناتة)",
    ],
    "El Aouana (العوانة)": [
        "Centre Ville (وسط المدينة)",
        "Kissir / Oued Kissir (كيسير / واد كيسير)",
        "Aftis (أفتيس)",
        "Timizer (تيمزيرت)",
        "El Khnak (الخنق)",
        "El Hbika (الحبيقة)",
        "Taghnimet (تغنيمت)",
        "Bouyacoub (بويعقوب)",
        "Hamza Beni Kettit (حمزة بني كطيط)",
        "Boughoula (بوغولة)",
        "Laakiba (العقيبة)",
        "T'Boula (طبولة)",
        "Zitouna (زيتونة)",
    ],
    "Ziama Mansouriah (زيامة منصورية)": [
        "Centre Ville (وسط المدينة)",
        "Mansouriah (المنصورية)",
        "Boublatène / Plage Rouge (بوبلاطن / الشاطئ الأحمر)",
        "Taza (تاذة)",
        "Ghar El Baz (غار الباز)",
        "Aït Achour (آيت عاشور)",
        "Aït Saadallah (آيت سعد الله)",
        "Aït Issad (آيت عيساد)",
        "Aït Khalfellah (آيت خلف الله)",
        "Bougherda (بوغردة)",
        "Bir Ghezala (بئر غزالة)",
        "Cheria (الشريعة)",
        "Sahel (الساحل)",
        "Taghzoult (تاغزولت)",
    ],
    "Taher (الطاهير)": [
        "Centre Ville (وسط المدينة)",
        "Bazoul (بازول)",
        "Nouvelle Ville Tassift (المدينة الجديدة تاسيفت)",
        "Port Djen Djen (ميناء جن جن)",
        "Aéroport Ferhat Abbas (المطار)",
        "Dekkara (الدكارة)",
        "Ouled Salah (أولاد صلاح)",
        "Ouled Souici (أولاد سويسي)",
        "Beni Metrane (بني متران)",
        "Tleta (الثلاثة)",
        "Thar Ouassaf (ظهر وصاف)",
        "Bouachir (بوعشير)",
        "Bouazzem (بوعزام)",
        "Dar El Oued (دار الواد)",
        "Merdj El Bir (مرج البير)",
        "Oum Djelal (أم جلال)",
        "Demina (الدمينة)",
        "El Kedia (الكدية)",
        "Cité 1er Novembre (حي 1 نوفمبر)",
        "Cité 8 Mai (حي 8 ماي)",
    ],
    "Emir Abdelkader (الأمير عبد القادر)": [
        "Centre Ville (وسط المدينة)",
        "Tassoust (تاسوست)",
        "El Achouat (الأشواط)",
        "Bouhamdoune (بوحمدون)",
        "Boutro (بوطرو)",
        "Hedjira (هجيرة)",
        "Hemara (حمارة)",
        "Medechra (مدشرة)",
        "Ouled Ali (أولاد علي)",
        "Tamilla (تاميلة)",
        "Zone d'Activité (المنطقة الصناعية)",
    ],
    "Chekfa (الشقفة)": [
        "Centre Ville (وسط المدينة)",
        "Amazit (أمازيت)",
        "Azroud (أزرود)",
        "Ben Amarouche (بن عمروش)",
        "Berkas (بركاس)",
        "Bouasfour (بوعصفور)",
        "Boudekak (بودكاك)",
        "Boumlih (بومليح)",
        "Bounaim (بونعيم)",
        "Boutaleb (بوطالب)",
        "Es Sebt (السبت)",
        "Hidous (حيدوس)",
        "Jnah (الجناح)",
        "K'Siba (القصيبة)",
        "Larbâa (الأربعاء)",
        "Ouled Saïd (أولاد سعيد)",
        "Ouled Zekri (أولاد زكري)",
        "Timelouka (تيملوكة)",
    ],
    "Chahna (الشحنة)": [
        "Centre Ville (وسط المدينة)",
        "Aïalène (عيالان)",
        "Aïn Deffel (عين الدفل)",
        "Aïn Tiri (عين تيري)",
        "Asarès (أساراس)",
        "Boutouil (بوطويل)",
        "Dar Braham (دار براهم)",
        "El Kalaa (القلعة)",
        "El Moudja (الموجة)",
        "Khoula (خولة)",
        "Lahfira (الحفيرة)",
        "Tafrent (تافرنت)",
        "Tamyest (تامياست)",
    ],
    "El Milia (الميلية)": [
        "Centre Ville (وسط المدينة)",
        "Bellara (بلارة)",
        "Tanafdour (تانفدور)",
        "Ouled Ali (أولاد علي)",
        "Ouled Braham (أولاد براهم)",
        "Ouled Arbi (أولاد العربي)",
        "Ouled Annane (أولاد عنان)",
        "Ouled Boufaha (أولاد بوفاحة)",
        "Ouled Bouzid (أولاد بوزيد)",
        "Ouled Djaballah (أولاد جاب الله)",
        "Ouled Yahia (أولاد يحيى)",
        "Beni Ferguène (بني فرقان)",
        "Aïn El Kebira (عين الكبيرة)",
        "El Khemis (الخميس)",
        "El Khenak (الخنق)",
        "El Sahridj (الصهريج)",
        "Remila (الرميلة)",
        "Sidi Yahia (سيدي يحيى)",
        "Tarsat (تارصات)",
        "Zarzour (زرزور)",
        "Cité 20 Août (حي 20 أوت)",
        "Cité 5 Juillet (حي 5 جويلية)",
    ],
    "Sidi Maarouf (سيدي معروف)": [
        "Centre Ville (وسط المدينة)",
        "Sidi Zerrouk (سيدي الزروق)",
        "Beni Ghelb (بني غلب)",
        "Beni Hay (بني حي)",
        "Boulahmame (بولحمام)",
        "Bouzghar (بوزغار)",
        "Chekrida (شكريدة)",
        "Dardar (دردار)",
        "El Akbia (العقبية)",
        "El Kitoune (القيتون)",
        "Er Rouachda (الرواشدة)",
        "Es Sahel (الساحل)",
        "Hamouda (حمودة)",
        "Lebhaïr (البحاير)",
        "Lemroudj (المروج)",
        "Ouled Lehdar (أولاد لحضر)",
        "Sessenane (سسنان)",
    ],
    "Settara (السطارة)": [
        "Centre Ville (وسط المدينة)",
        "Dar El Oued (دار الواد)",
        "Aggouf (أقوف)",
        "Bordj Ali (برج علي)",
        "Boucharef (بوشارف)",
        "Boufara (بوفارة)",
        "Bouketène (بوكاتان)",
        "Boulaarouk (بولعروق)",
        "Bourouh (بوروح)",
        "El Akbia (العقبية)",
        "El Ghech (الغش)",
        "El Kedia (الكدية)",
        "Oudjelil (وجليل)",
        "Tayrou (تايرو)",
    ],
    "El Ancer (العنصر)": [
        "Centre Ville (وسط المدينة)",
        "Belghimouz (بلغيموز)",
        "Tamandjer (تامندجر)",
        "Beni Oudjhane (بني وجان)",
        "Beni Sidhoum (بني سيدهم)",
        "Boulahdaïd (بولحدايد)",
        "Boulbalout (بولبلوط)",
        "El Kaada (القعدة)",
        "El Kaïtoune (القيتون)",
        "El Maharka (المحارقة)",
        "Ezzaouia (الزاوية)",
        "Laâraba (العرابة)",
        "Ouled Amor (أولاد عمر)",
        "Ouled Boukrina (أولاد بوكرينة)",
        "Ouled Chebana (أولاد شبانة)",
        "Ouled Echeli (أولاد الشلي)",
        "Ouled Slimane (أولاد سليمان)",
        "Ouled Zaïd (أولاد زايد)",
    ],
    "Sidi Abdelaziz (سيدي عبد العزيز)": [
        "Centre Ville (وسط المدينة)",
        "Sidi Ali (سيدي علي)",
        "Beni Salah (بني صالح)",
        "Aïn Tafalkout (عين تفلكوت)",
        "Boudjenah (بوجناح)",
        "Bouhader (بوحضر)",
        "Chebouta (شبوطة)",
        "El Azib (العزيب)",
        "El Ma Echerkia (الماء الشرقية)",
        "El Ma El Gharbia (الماء الغربية)",
        "El Oued El Kebir (الواد الكبير)",
        "Laaraba (العرابة)",
        "R'Mila (الرميلة)",
        "Takerbouss (تاكربوص)",
    ],
    "Kaous (قاوس)": [
        "Centre Ville (وسط المدينة)",
        "Beni Ahmed (بني أحمد)",
        "Beni Saber (بني صابر)",
        "Bouhlel (بوهلال)",
        "Bouyassa (بوياسة)",
        "Chaddia (الشادية)",
        "Chemachma (شماشمة)",
        "El Kelaâ El Mroudj (القلعة المروج)",
        "Laayoune (العيون)",
        "Laâïchia (العائشية)",
        "Merabet Moussa (مرابط موسى)",
        "Merchicha (مرشيشة)",
        "Ouled Djaballah (أولاد جاب الله)",
        "Ouled Haroun (أولاد هارون)",
        "Ouled Hank (أولاد حنك)",
        "Souk Larbaa (سوق الأربعاء)",
        "Tadrert (تادررت)",
    ],
    "Ghebala (غبالة)": [
        "Centre Ville (وسط المدينة)",
        "Adjissa (عجيسة)",
        "Andlou (أندلو)",
        "Beni Daoud (بني داود)",
        "Beni Mouya (بني موية)",
        "Beni Sbih (بني صبيح)",
        "Beni Yezzar (بني يزار)",
        "Bouhamed (بوحامد)",
        "Dar Ahmed (دار أحمد)",
        "Dzira (دزيرة)",
        "Hadika (حديقة)",
        "Lakliaa (القلية)",
        "Ouled Aliouane (أولاد عليوان)",
        "Ouled Rabah (أولاد رابح)",
    ],
    "Bouraoui Belhadef (بوراوي بلهادف)": [
        "Centre Ville (وسط المدينة)",
        "Beni Mimoune (بني ميمون)",
        "Bouhamed (بوحامد)",
        "Bousbaa (بوسبع)",
        "Bouyamène (بويامان)",
        "Dar Ahmed (دار أحمد)",
        "El Dechra (الدشرة)",
        "El Kitoune (القيتون)",
        "Es Sebt (السبت)",
        "Ghedir El Kabch (غدير الكبش)",
        "Ouled Amrane (أولاد عمران)",
        "Ouled Khellas (أولاد خلاص)",
        "Ouled Maafi (أولاد معافي)",
        "Ouled Messaouda (أولاد مسعودة)",
        "Ouled Mezni (أولاد مزني)",
    ],
    "Djimla (جيملة)": [
        "Centre Ville (وسط المدينة)",
        "Tamentout (تامنتوت)",
        "Mechtat El Adhama (مشتة العظامة)",
        "Ouled Aïssa (أولاد عيسى)",
        "Ouled Ahssen (أولاد أحسن)",
        "Ouled Boutaleb (أولاد بوطالب)",
        "Ben Daoud (بن داود)",
        "Boudjouada (بوجوادة)",
        "El Kebibat (الكبيبات)",
        "Fedouless (فدولس)",
        "Laïoune (العيون)",
        "Mardj Abd Allah (مرج عبد الله)",
        "Mardj El Oued (مرج الواد)",
        "Stitra (ستيترة)",
    ],
    "Selma Benziada (سلمى بن زيادة)": [
        "Centre Ville (وسط المدينة)",
        "Aïn Aghdou (عين أغدو)",
        "Aïn Foukka (عين فوكة)",
        "Boucerfane (بوسرفان)",
        "Boulechbour (بولشبورة)",
        "Boussafsaf (بوصفصاف)",
        "Djemaâ (الجمعة)",
        "El Ayoun (العيون)",
        "El Ouldja (الولجة)",
        "Kaa El Merdj (قاع المرج)",
        "Kebaba (كبابة)",
        "Mansourah (منصورة)",
        "Nechma (نشمة)",
        "Tamdichet (تامديشت)",
    ],
    "Boucif Ouled Askeur (بوسيف أولاد عسكر)": [
        "Centre Ville (وسط المدينة)",
        "Aïn Barouk (عين باروك)",
        "Dar El Kebir (دار الكبير)",
        "Douilat (دويلات)",
        "El Arta (الأرطى)",
        "El Kaada (القعدة)",
        "El Oued (الواد)",
        "Ighil Moulah (إغيل مولاح)",
        "Nechma (نشمة)",
        "Ouled Allaoua (أولاد علاوة)",
        "Ouled Larbi (أولاد العربي)",
        "Safsaf (صفصاف)",
        "Souk Tleta (سوق الثلاثاء)",
        "Taghast (تاغاست)",
        "Touta (توتة)",
    ],
    "El Kennar Nouchfi (القنار نشفي)": [
        "Centre Ville (وسط المدينة)",
        "El Kennar (القنار)",
        "Nouchfi (نشفي)",
        "Faza (فازة)",
        "Amridj (أمريج)",
        "Beni Hamza (بني حمزة)",
        "Bouazzoun (بوعزون)",
        "Boutouil (بوطويل)",
        "Debbouche (دبوش)",
        "El Chorta (الشرطة)",
        "El M'Zaïr (المزاير)",
        "Ghedir (غدير)",
        "Ras Arssa (رأس عرصة)",
    ],
    "Ouled Yahia Khedrouche (أولاد يحيى خدروش)": [
        "Centre Ville (وسط المدينة)",
        "Achbou (أشبو)",
        "Aghebou (أغبو)",
        "Aïn Ahbil (عين أحبيل)",
        "Assoul (أصول)",
        "Beni Hammou (بني حمو)",
        "Beni Souik (بني سويك)",
        "Bouakba (بوعقبة)",
        "Boumaâd (بومعاد)",
        "Boumendjel (بومنجل)",
        "Boussafsaf (بوصفصاف)",
        "Chouf Letnine (شوف الاثنين)",
        "Messaïka (مسايكة)",
        "Ouled Askri (أولاد عسكري)",
        "Ouled Soltane (أولاد سلطان)",
        "Ouled Zidane (أولاد زيدان)",
        "Talleft (تالفت)",
        "Tamadna (تامدنة)",
    ],
    "Boudriaa Ben Yadjis (بودريعة بن ياجيس)": [
        "Centre Ville (وسط المدينة)",
        "Afoudjou (أفوجو)",
        "Aghaldène (أغالدان)",
        "Agrour (أغرور)",
        "Beni Faren (بني فارن)",
        "Bouchekaïf (بوشكايف)",
        "Boudjouada (بوجوادة)",
        "Boukrama (بوكرامة)",
        "Ghedir M'Sila (غدير مسيلة)",
        "Nador (الناظور)",
        "Ras El Bour (رأس البور)",
        "Sahel (الساحل)",
        "Saïda (سعيدة)",
        "Setitra (ستيترة)",
        "Tamra (تمرة)",
    ],
    "Kheïri Oued Adjoul (خيري واد عجول)": [
        "Centre Ville (وسط المدينة)",
        "Beni Merouane (بني مروان)",
        "Boulahdjar (بولحجار)",
        "El Ghalta (الغلطة)",
        "El Had (الأحد)",
        "El Kharouba (الخروبة)",
        "El Merbaa (المربعة)",
        "Er Rahala (الرحالة)",
        "Er Remila (الرميلة)",
        "Laâzib (العزيب)",
        "Ouled El Hadj (أولاد الحاج)",
        "Ouled Idris (أولاد إدريس)",
        "Ouled Izel (أولاد إيزل)",
        "Ouled Kaïd (أولاد قايد)",
        "Ouled Mebarek (أولاد مبارك)",
        "Ouled M'Hamed (أولاد امحمد)",
        "Ouled Yacoub (أولاد يعقوب)",
    ],
    "Texenna (تاكسنة)": [
        "Centre Ville (وسط المدينة)",
        "Gheriana (غريانة)",
        "Ahebassa (أحباسة)",
        "Aïn Serrak (عين السراق)",
        "Amalou (أمالو)",
        "Assaka (أسكا)",
        "Belaïdène (بلعيدان)",
        "Beni Mehrez (بني محرز)",
        "Boukhlef (بوخلف)",
        "El Gzira (الجزيرة)",
        "El Hammara (الحمارة)",
        "El Hout (الحوت)",
        "El Merdja (المرجة)",
        "El Ouldja (الولجة)",
        "Horma (حرمة)",
        "Ksir Moussa (كسير موسى)",
        "Merdj Youcef (مرج يوسف)",
        "Sidi Saadallah (سيدي سعد الله)",
        "Tazrout (تازروت)",
        "Zaouia (الزاوية)",
    ],
    "Djemaa Beni Habibi (الجمعة بني حبيبي)": [
        "Centre Ville / El Kaada (وسط المدينة / القعدة)",
        "Aïlel (عيلل)",
        "Boulaaneb (بولعنب)",
        "Boualoui (بوعلوي)",
        "El Aouiana (العوينة)",
        "El Bacira (البصيرة)",
        "El Houch (الحوش)",
        "Hamdoun (حمدون)",
        "Ihedadane (إحدادان)",
        "Ouled Moussa (أولاد موسى)",
        "Rouinet (الروينات)",
        "Souk El Djammaa (سوق الجمعة)",
        "Tamezrar (تامزرار)",
        "Zaouia (الزاوية)",
    ],
    "Bordj Tahar (برج الطهر)": [
        "Centre Ville (وسط المدينة)",
        "Acherar (أشرار)",
        "Amerzoui (أمرزوي)",
        "Anchid (أنشيد)",
        "Azrar (أزرار)",
        "Badis (باديس)",
        "Ben Harout (بن حاروت)",
        "Bouhalouane (بوحلوان)",
        "Boumidoul (بوميدول)",
        "Boutabet (بوطابت)",
        "Ksar Ennedjma (قصر النجمة)",
        "M'Sala (مسالة)",
        "Mekhled (مخلد)",
        "Ouled Brihmouche (أولاد بريهموش)",
        "Ouled Chelli (أولاد شلي)",
        "Ouled Moussa (أولاد موسى)",
        "Sidi Brahim (سيدي إبراهيم)",
        "Taghrast (تاغراست)",
    ],
    "Ouled Rabah (أولاد رابح)": [
        "Centre Ville / Larbaa (وسط المدينة / الأربعاء)",
        "Aghaouar (أغوار)",
        "Boumessaoud (بومسعود)",
        "Boutouil (بوطويل)",
        "El Aanab (العناب)",
        "El Belada (البلادة)",
        "El Merdja (المرجة)",
        "Ezzaouya (الزاوية)",
        "Ghar Ed Diba (غار الذيبة)",
        "Ghedir El Kettane (غدير الكتان)",
        "Laïssaoui (العيساوي)",
        "Meriouma (مريومة)",
        "Ras Laâoued (رأس العود)",
        "Tamakhert (تاماخرت)",
    ],
    "Oudjana (وجانة)": [
        "Centre Ville (وسط المدينة)",
        "Oudjana Ancienne (وجانة القديمة)",
        "Aïn Soltane (عين سلطان)",
        "Aïn Lahmam (عين الحمام)",
        "Amzour (أمزار)",
        "Assemar (أسمار)",
        "Ben Khettab (بن خطاب)",
        "Bir Ali (بئر علي)",
        "Bouafroune (بوعفرون)",
        "Dar Braham (دار براهم)",
        "Dar El Hadj (دار الحاج)",
        "Dar El Hocine (دار الحسين)",
        "El Kandoula (القندولة)",
        "El Maïda (المايدة)",
        "El Mersa (المرسى)",
        "Ouled Ali (أولاد علي)",
        "Ouled Rabah (أولاد رابح)",
        "Sahel (الساحل)",
        "Zaouia (الزاوية)",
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
    """Desktop optional Jijel location selector:
    When commune_only=False (default):
      1) Commune dropdown (البلدية - optionnel)
      2) Quartier dropdown (الحي) revealed dynamically once a Commune is chosen
      3) Free-text QLineEdit (with autocomplete) so the user can always type manually.
    When commune_only=True:
      Shows only the Commune dropdown (البلدية) while keeping ``line_edit`` synced programmatically.
    """

    def __init__(self, parent: Optional[QWidget] = None, commune_only: bool = False):
        super().__init__(parent)
        self.commune_only = bool(commune_only)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Row 1: Optional Commune (-> Quartier when commune_only=False) cascading dropdowns
        combos_row = QHBoxLayout()
        combos_row.setContentsMargins(0, 0, 0, 0)
        combos_row.setSpacing(6)

        self.cbo_commune = QComboBox(self)
        self.cbo_commune.addItem(tr("desks.jijel_locations.commune_placeholder"), None)
        for commune in JIJEL_COMMUNES_MAP.keys():
            self.cbo_commune.addItem(commune, commune)
        self.cbo_commune.currentIndexChanged.connect(self._on_commune_changed)
        combos_row.addWidget(self.cbo_commune, 1)

        self.cbo_quartier = QComboBox(self)
        self.cbo_quartier.addItem(tr("desks.jijel_locations.quartier_placeholder"), None)
        self.cbo_quartier.setVisible(False)
        self.cbo_quartier.currentIndexChanged.connect(self._on_quartier_changed)
        combos_row.addWidget(self.cbo_quartier, 1)

        layout.addLayout(combos_row)

        # Row 2: Free-text editable field (hidden visually when commune_only=True)
        self.line_edit = QLineEdit(self)
        self.line_edit.setClearButtonEnabled(True)
        if self.commune_only:
            self.line_edit.setVisible(False)
        else:
            self.completer = attach_jijel_location_completer(self.line_edit)
        layout.addWidget(self.line_edit)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        if self.cbo_commune.count() > 0 and self.cbo_commune.itemData(0) is None:
            self.cbo_commune.setItemText(0, tr("desks.jijel_locations.commune_placeholder"))
        if self.cbo_quartier.count() > 0 and self.cbo_quartier.itemData(0) is None:
            self.cbo_quartier.setItemText(0, tr("desks.jijel_locations.quartier_placeholder"))

    def _clear_legacy_commune_item(self) -> None:
        base_count = 1 + len(JIJEL_COMMUNES_MAP)
        while self.cbo_commune.count() > base_count:
            self.cbo_commune.removeItem(self.cbo_commune.count() - 1)

    def _on_commune_changed(self, _index: int) -> None:
        commune = self.cbo_commune.currentData()
        self.cbo_quartier.blockSignals(True)
        self.cbo_quartier.clear()
        self.cbo_quartier.addItem(tr("desks.jijel_locations.quartier_placeholder"), None)
        if self.commune_only:
            self.cbo_quartier.setVisible(False)
            if commune and commune in JIJEL_COMMUNES_MAP:
                self.line_edit.setText(commune)
            elif isinstance(commune, str) and commune.strip():
                self.line_edit.setText(commune.strip())
            else:
                self.line_edit.clear()
        else:
            if commune and commune in JIJEL_COMMUNES_MAP:
                for q in JIJEL_COMMUNES_MAP[commune]:
                    self.cbo_quartier.addItem(q, q)
                self.cbo_quartier.setVisible(True)
                self.line_edit.setText(commune)
            else:
                self.cbo_quartier.setVisible(False)
        self.cbo_quartier.blockSignals(False)

    def _on_quartier_changed(self, _index: int) -> None:
        if self.commune_only:
            return
        commune = self.cbo_commune.currentData()
        quartier = self.cbo_quartier.currentData()
        if commune and quartier:
            self.line_edit.setText(f"{commune} - {quartier}")
        elif commune:
            self.line_edit.setText(commune)

    def text(self) -> str:
        raw = self.line_edit.text().strip()
        if not self.commune_only:
            commune = self.cbo_commune.currentData()
            if isinstance(commune, str) and commune.strip():
                c_clean = commune.strip()
                if not raw:
                    return c_clean
                if not raw.startswith(c_clean):
                    return f"{c_clean} - {raw}"
        return self.line_edit.text()

    def setText(self, value: str) -> None:
        clean = str(value or "").strip()
        self.line_edit.setText(clean)
        self.cbo_commune.blockSignals(True)
        self.cbo_quartier.blockSignals(True)
        self._clear_legacy_commune_item()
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
            if self.commune_only:
                self.cbo_quartier.setVisible(False)
            else:
                self.cbo_quartier.clear()
                self.cbo_quartier.addItem(tr("desks.jijel_locations.quartier_placeholder"), None)
                for q in JIJEL_COMMUNES_MAP[matched_commune]:
                    self.cbo_quartier.addItem(q, q)
                self.cbo_quartier.setVisible(True)
                if matched_quartier:
                    q_idx = self.cbo_quartier.findData(matched_quartier)
                    if q_idx >= 0:
                        self.cbo_quartier.setCurrentIndex(q_idx)
        else:
            if self.commune_only and clean:
                self.cbo_commune.addItem(clean, clean)
                self.cbo_commune.setCurrentIndex(self.cbo_commune.count() - 1)
            else:
                self.cbo_commune.setCurrentIndex(0)
            self.cbo_quartier.setVisible(False)
        self.cbo_commune.blockSignals(False)
        self.cbo_quartier.blockSignals(False)

    def setPlaceholderText(self, text: str) -> None:
        self.line_edit.setPlaceholderText(text)
