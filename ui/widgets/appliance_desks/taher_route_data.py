# -*- coding: utf-8 -*-
"""Static zone tariff and Jijel neighborhood distance tables for Taher route optimizer."""

from __future__ import annotations

from typing import Dict, List, Tuple


# Real Jijel market tariffs per zone: (driver_course_da, client_fee_da)
# Anchored on Taher -> Jijel = 1 000 DA, Taher Dekkara = 700 DA, El Ancer = 2 200 DA, El Milia = 3 000 DA
ZONE_TARIFFS: Dict[str, Tuple[int, int]] = {
    "الطاهير وسط المدينة": (400, 400),
    "الطاهير — دكارة / دكارة الفوق (700 DA)": (700, 600),
    "بازول (الطاهير — شرق)": (700, 600),
    "الأمير عبد القادر": (700, 600),
    "تاسوست": (800, 800),
    "شرق جيجل (المدخل)": (1000, 1000),
    "وسط/غرب جيجل": (1000, 1000),
    "العوانة": (2000, 2000),
    "زيامة منصورية": (3000, 1600),
    "إيراقن / سلمى بن زيادة": (2800, 1600),
    "قاوس (بني صابر / بني أحمد)": (900, 700),
    "تاكسنة": (1300, 900),
    "جيملة": (1800, 1200),
    "بودريعة بني ياجيس": (2500, 2500),
    "حي جيمار (الشقفة)": (700, 700),
    "الشقفة (وسط المدينة)": (700, 700),
    "الشقفة — الأحياء البعيدة": (1000, 1000),
    "القنار نوشفي": (900, 900),
    "القنار نوشفي / برج الطهر": (1000, 1000),
    "برج الطهر (وسط المدينة)": (1300, 1300),
    "برج الطهر — الأحياء القريبة": (1500, 1500),
    "برج الطهر — المداشر البعيدة": (1700, 1700),
    "بوراوي بلهادف": (3000, 3000),
    "بوسيف أولاد عسكر": (2800, 2800),
    "سيدي عبد العزيز": (1200, 1200),
    "الجناح": (1500, 1500),
    "الجمعة بني حبيبي": (1800, 1800),
    "خيري واد عجول": (1600, 1600),
    "وجانة": (800, 800),
    "القلعة (الشحنة)": (1000, 1000),
    "الشحنة": (1500, 1500),
    "وجانة / الشحنة": (1500, 1500),
    "العنصر": (2300, 2300),
    "السطارة": (2800, 2800),
    "العنصر / السطارة": (2300, 2300),
    "غبالة": (3200, 3200),
    "أولاد يحيى خدروش": (3100, 3100),
    "الميلية": (3000, 3000),
    "سيدي معروف / أولاد رابح": (3500, 3500),
}

# Calculation-only door-to-door pricing formula anchored on BOTH:
#   Taher -> Taher center (1-2 km, flat)  = 400 DA minimum
#   Taher -> Beni Metrane (3.5 km, 1.35)  = 300 + 3.5 * 35 * 1.35 = 465 -> 500 DA
#   Taher -> Jijel center (20 km, flat)   = 300 + 20 * 35 * 1.0 = 1 000 DA
# Strengthened terrain/curves multipliers:
#   1.0 = flat/coastal | 1.2 = light hills | 1.35 = medium climb/curves | 1.55 = mountain | 1.8 = steep/rough mountain
BASE_LAUNCH_FEE_DA = 300.0
BASE_DA_PER_KM = 35.0
MIN_DOOR_TARIFF_DA = 400

# (distance_km_from_taher, terrain_multiplier, keywords[])
# Separated purely for calculation — checked before generic commune fallback.
NEIGHBORHOOD_DOOR_RULES: List[Tuple[float, float, List[str]]] = [
    # --- Taher (الطاهير) — real distances from shop (فوق محطة المسافرين) ---
    (1.0, 1.0, ["بني مراد", "beni mourad", "التكوين المهني", "cfpa", "بوشرشور", "bouchechour", "boucherchour"]),
    (2.0, 1.2, ["tleta", "الثلاثة"]),
    (2.5, 1.0, ["tassift", "تاسيفت"]),
    (3.5, 1.35, ["beni metrane", "بني متران"]),
    (3.5, 1.0, ["ouled salah", "أولاد صلاح", "ouled souici", "أولاد سويسي"]),
    (6.0, 1.0, ["port djen djen", "djen djen", "جن جن"]),
    (4.0, 1.55, ["dekkara", "dekara", "دكارة", "الدكارة"]),
    (4.5, 1.2, ["bazoul", "بازول"]),
    (4.5, 1.35, ["demina", "الدمينة", "el kedia", "الكدية"]),
    (5.0, 1.0, ["aéroport", "aeroport", "ferhat abbas", "المطار"]),
    (8.0, 1.8, ["bouachir", "بوعشير"]),
    (5.0, 1.55, ["thar ouassaf", "ظهر وصاف", "bouazzem", "بوعزام", "merdj el bir", "مرج البير", "oum djelal", "أم جلال"]),
    # --- El Aouana (العوانة) ---
    (38.0, 1.35, ["aftis", "أفتيس"]),
    (30.0, 1.0, ["kissir", "كيسير", "واد كيسير"]),
    (38.0, 1.55, ["timizer", "تيمزيرت", "el khnak", "الخنق", "el hbika", "الحبيقة", "taghnimet", "تغنيمت", "bouyacoub", "بويعقوب", "hamza beni kettit", "حمزة بني كطيط", "boughoula", "بوغولة", "laakiba"]),
    # --- Jijel outer heights ---
    (23.0, 1.35, ["ouled bounar", "أولاد بوالنار", "leghrifet", "لغريفت", "المنارة الكبرى", "grand phare", "el djarf", "الجرف", "boughdir", "بوغدير", "boukhenous", "بوخنوس", "amezoui", "أمزاوي", "assoule", "أصول", "thora", "ثورة"]),
    # --- Ziama Mansouriah (زيامة منصورية) ---
    (48.0, 1.35, ["taza", "تاذة", "ghar el baz", "غار الباز", "boublatène", "boublatene", "بوبلاطن", "plage rouge", "الشاطئ الأحمر"]),
    (58.0, 1.55, ["aït achour", "ait achour", "آيت عاشور", "aït saadallah", "ait saadallah", "آيت سعد الله", "aït issad", "ait issad", "آيت عيساد", "aït khalfellah", "ait khalfellah", "آيت خلف الله", "bougherda", "بوغردة", "bir ghezala", "بئر غزالة", "taghzoult", "تاغزولت"]),
    # --- Erraguene / Selma (إيراقن / سلمى) ---
    (48.0, 1.8, ["aïn lebna", "ain lebna", "عين لبنة", "assoumar", "أسومار", "bouamara", "بوعمارة", "el kouf", "الكوف", "hadjer ennahl", "حجر النحل", "merdj el ghoul", "مرج الغول", "ouled bourenane", "أولاد بورنان", "serghina", "سرغينة", "tighladène", "tighladene", "تيغلادان", "zenata", "زناتة"]),
    # --- El Kennar Nouchfi (القنار نشفي) ---
    (20.0, 1.35, ["amridj", "أمريج", "beni hamza", "بني حمزة", "bouazzoun", "بوعزون", "debbouche", "دبوش", "el chorta", "الشرطة", "el m'zaïr", "el mzair", "المزاير", "ghedir", "غدير", "ras arssa", "رأس عرصة"]),
    (17.0, 1.2, ["faza", "فازة", "nouchfi", "نشفي", "نوشفي"]),
    # --- Chahna (الشحنة) ---
    (16.0, 1.55, ["khoula", "خولة"]),
    (26.0, 1.55, ["aïn deffel", "ain deffel", "عين الدفل", "aïn tiri", "ain tiri", "عين تيري", "el moudja", "الموجة", "lahfira", "الحفيرة", "tafrent", "تافرنت", "tamyest", "تامياست"]),
    # --- Oudjana outer villages (قرى وجانة) ---
    (22.0, 1.35, ["aïn soltane", "ain soltane", "عين سلطان", "aïn lahmam", "ain lahmam", "عين الحمام", "amzour", "أمزار", "assemar", "أسمار", "ben khettab", "بن خطاب", "bir ali", "بئر علي", "bouafroune", "بوعفرون", "el kandoula", "القندولة", "el maïda", "el maida", "المايدة"]),
    # --- Texenna outer (تاكسنة) ---
    (27.0, 1.55, ["el merdja", "المرجة", "el ouldja", "الولجة", "horma", "حرمة", "merdj youcef", "مرج يوسف", "sidi saadallah", "سيدي سعد الله", "tazrout", "تازروت", "el hout", "الحوت"]),
    (23.0, 1.45, ["ahebassa", "أحباسة", "aïn serrak", "ain serrak", "عين السراق", "amalou", "أمالو", "assaka", "أسكا", "belaïdène", "belaidene", "بلعيدان", "beni mehrez", "بني محرز", "boukhlef", "بوخلف", "el gzira", "الجزيرة", "el hammara", "الحمارة"]),
    # --- Bouraoui Belhadef (القلعة المروج) ---
    (29.0, 1.55, ["el kelaâ el mroudj", "el kelaa el mroudj", "القلعة المروج", "قلعة المروج"]),
    # --- El Milia outer (الميلية) ---
    (53.0, 1.55, ["beni ferguène", "بني فرقان", "aïn el kebira", "ain el kebira", "عين الكبيرة", "el khemis", "الخميس"]),
    (50.0, 1.2, ["bellara", "بلارة", "tanafdour", "تانفدور"]),
    # --- Ouled Rabah / Sidi Maarouf outer ---
    (54.0, 1.8, ["aghaouar", "أغوار", "boumessaoud", "بومسعود", "el aanab", "العناب", "el belada", "البلادة", "ghar ed diba", "غار الذيبة", "ghedir el kettane", "غدير الكتان", "laïssaoui", "العيساوي", "meriouma", "مريومة", "ras laâoued", "رأس العود", "tamakhert", "تاماخرت"]),
    # --- Boudriaa Ben Yadjis outer ---
    (36.0, 1.8, ["afoudjou", "أفوجو", "aghaldène", "aghaldene", "أغالدان", "agrour", "أغرور", "beni faren", "بني فارن", "bouchekaïf", "bouchkaif", "بوشكايف", "boudjouada", "بوجوادة", "boukrama", "بوكرامة", "ghedir m'sila", "غدير مسيلة", "nador", "الناظور", "ras el bour", "رأس البور", "setitra", "ستيترة", "tamra", "تمرة"]),
    # --- Kheiri Oued Adjoul outer ---
    (27.0, 1.55, ["beni merouane", "بني مروان", "boulahdjar", "بولحجار", "el ghalta", "الغلطة", "el merbaa", "المربعة", "er rahala", "الرحالة", "er remila", "الرميلة", "ouled idris", "أولاد إدريس", "ouled izel", "أولاد إيزل", "ouled kaïd", "أولاد قايد", "ouled mebarek", "أولاد مبارك", "ouled m'hamed", "أولاد امحمد", "ouled yacoub", "أولاد يعقوب"]),
    # --- Djemaa Beni Habibi outer ---
    (31.0, 1.55, ["aïlel", "عيلل", "boulaaneb", "بولعنب", "boualoui", "بوعلوي", "el aouiana", "العوينة", "el bacira", "البصيرة", "el houch", "الحوش", "hamdoun", "حمدون", "ihedadane", "إحدادان", "rouinet", "الروينات", "tamezrar", "تامزرار"]),
    # --- Ouled Yahia Khedrouche outer ---
    (43.0, 1.8, ["achbou", "أشبو", "aghebou", "أغبو", "aïn ahbil", "عين أحبيل", "beni hammou", "بني حمو", "beni souik", "بني سويك", "boumaâd", "بومعاد", "boumendjel", "بومنجل", "boussafsaf", "بوصفصاف", "messaïka", "مسايكة", "ouled askri", "أولاد عسكري", "ouled soltane", "أولاد سلطان", "ouled zidane", "أولاد زيدان", "talleft", "تالفت", "tamadna", "تامدنة"]),
]


# Commune-scoped keyword rules to prevent cross-commune collisions
# (e.g. "El Kedia" in Settara vs Taher, "Souk Tleta" in Boucif vs Taher,
# "Ghedir" in Ouled Rabah vs El Kennar, "Beni Ahmed" in Jijel vs Kaous).
COMMUNE_KEYS: List[Tuple[str, List[str]]] = [
    ("Taher", ["taher", "الطاهير"]),
    ("Emir Abdelkader", ["emir abdelkader", "الأمير عبد القادر"]),
    ("Jijel", ["jijel", "جيجل"]),
    ("El Aouana", ["el aouana", "العوانة"]),
    ("Ziama Mansouriah", ["ziama", "زيامة", "mansouriah", "منصورية"]),
    ("Erraguene", ["erraguene", "إيراقن"]),
    ("Selma Benziada", ["selma", "سلمى"]),
    ("Chekfa", ["chekfa", "الشقفة"]),
    ("El Kennar Nouchfi", ["el kennar", "القنار", "nouchfi", "نشفي"]),
    ("Bordj Tahar", ["bordj tahar", "برج الطهر"]),
    ("Oudjana", ["oudjana", "وجانة"]),
    ("Chahna", ["chahna", "الشحنة"]),
    ("Kaous", ["kaous", "قاوس"]),
    ("Texenna", ["texenna", "تاكسنة"]),
    ("Djimla", ["djimla", "جيملة"]),
    ("Bouraoui Belhadef", ["bouraoui", "بوراوي"]),
    ("Boudriaa Ben Yadjis", ["boudriaa", "بودريعة"]),
    ("El Milia", ["el milia", "الميلية"]),
    ("Sidi Maarouf", ["sidi maarouf", "سيدي معروف"]),
    ("Ouled Rabah", ["ouled rabah", "أولاد رابح"]),
    ("Ouled Yahia Khedrouche", ["ouled yahia khedrouche", "أولاد يحيى خدروش", "ouled yahia", "أولاد يحيى"]),
    ("Boucif Ouled Askeur", ["boucif", "بوسيف", "ouled askeur", "أولاد عسكر"]),
    ("Kheïri Oued Adjoul", ["kheiri", "kheïri", "خيري", "oued adjoul", "واد عجول"]),
    ("Djemaa Beni Habibi", ["djemaa beni habibi", "beni habibi", "الجمعة بني حبيبي", "بني حبيبي"]),
    ("Sidi Abdelaziz", ["sidi abdelaziz", "سيدي عبد العزيز"]),
    ("El Ancer", ["el ancer", "العنصر"]),
    ("Settara", ["settara", "السطارة"]),
    ("Ghebala", ["ghebala", "غبالة"]),
]

# Explicit commune-scoped distance/terrain overrides for collision-free accuracy
# Format: commune_name -> [(km_from_taher, terrain_multiplier, keywords[])]
COMMUNE_DOOR_SCOPED: Dict[str, List[Tuple[float, float, List[str]]]] = {
    "Taher": [
        (1.0, 1.0, ["بني مراد", "beni mourad", "التكوين المهني", "cfpa", "بوشرشور", "bouchechour", "boucherchour", "centre ville", "وسط المدينة", "1er novembre", "1 نوفمبر", "8 mai", "8 ماي"]),
        (2.0, 1.2, ["tleta", "الثلاثة"]),
        (2.5, 1.0, ["tassift", "تاسيفت"]),
        (3.5, 1.35, ["beni metrane", "بني متران"]),
        (3.5, 1.0, ["ouled salah", "أولاد صلاح", "ouled souici", "أولاد سويسي"]),
        (6.0, 1.0, ["port djen djen", "djen djen", "جن جن"]),
        (4.0, 1.55, ["dekkara", "dekara", "دكارة", "الدكارة"]),
        (4.5, 1.2, ["bazoul", "بازول"]),
        (4.5, 1.35, ["demina", "الدمينة", "el kedia", "الكدية"]),
        (5.0, 1.0, ["aéroport", "aeroport", "ferhat abbas", "المطار"]),
        (8.0, 1.8, ["bouachir", "بوعشير"]),
        (5.0, 1.55, ["thar ouassaf", "ظهر وصاف", "bouazzem", "بوعزام", "merdj el bir", "مرج البير", "oum djelal", "أم جلال", "dar el oued", "دار الواد"]),
    ],
    "Jijel": [
        (23.0, 1.35, ["ouled bounar", "أولاد بوالنار", "leghrifet", "لغريفت", "المنارة الكبرى", "grand phare", "el djarf", "الجرف", "boughdir", "بوغدير", "boukhenous", "بوخنوس", "amezoui", "أمزاوي", "assoule", "أصول", "thora", "ثورة"]),
        (20.0, 1.0, ["centre ville", "موسى", "moussa", "5 juillet", "5 جويلية", "40 hectares", "40 هكتار", "300 log", "1000 log", "ouled aïssa", "أولاد عيسى", "el akabi", "العقيبة", "kantara", "القنطرة", "rabta", "الرابطة", "ayouf", "أيوف", "harratene", "حراثن", "mezghitane", "مزغيطان", "beaumarchais", "بومارشي", "camp chevalier", "كامب شوفاليي", "kotama", "كتامة", "haddada", "الحدادة", "beni ahmed", "بني أحمد"]),
    ],
    "Emir Abdelkader": [
        (11.0, 1.0, ["centre ville", "tassoust", "تاسوست", "el achouat", "الأشواط", "bouhamdoune", "بوحمدون", "boutro", "بوطرو", "hedjira", "هجيرة", "hemara", "حمارة", "medechra", "مدشرة", "ouled ali", "أولاد علي", "tamilla", "تاميلة", "zone d'activité", "المنطقة الصناعية"]),
    ],
    "El Aouana": [
        (30.0, 1.0, ["kissir", "كيسير", "واد كيسير"]),
        (38.0, 1.35, ["aftis", "أفتيس"]),
        (38.0, 1.55, ["timizer", "تيمزيرت", "el khnak", "الخنق", "el hbika", "الحبيقة", "taghnimet", "تغنيمت", "bouyacoub", "بويعقوب", "hamza beni kettit", "حمزة بني كطيط", "boughoula", "بوغولة", "laakiba", "العقيبة"]),
        (32.0, 1.0, ["t'boula", "tboula", "طبولة", "zitouna", "زيتونة"]),
    ],
    "Ziama Mansouriah": [
        (48.0, 1.35, ["taza", "تاذة", "ghar el baz", "غار الباز", "boublatène", "boublatene", "بوبلاطن", "plage rouge", "الشاطئ الأحمر"]),
        (58.0, 1.55, ["aït achour", "ait achour", "آيت عاشور", "aït saadallah", "ait saadallah", "آيت سعد الله", "aït issad", "ait issad", "آيت عيساد", "aït khalfellah", "ait khalfellah", "آيت خلف الله", "bougherda", "بوغردة", "bir ghezala", "بئر غزالة", "taghzoult", "تاغزولت"]),
        (52.0, 1.35, ["cheria", "الشريعة"]),
    ],
    "Erraguene": [
        (48.0, 1.8, ["aïn lebna", "ain lebna", "عين لبنة", "assoumar", "أسومار", "bouamara", "بوعمارة", "el kouf", "الكوف", "hadjer ennahl", "حجر النحل", "merdj el ghoul", "مرج الغول", "ouled bourenane", "أولاد بورنان", "serghina", "سرغينة", "tighladène", "tighladene", "تيغلادان", "zenata", "زناتة"]),
    ],
    "El Kennar Nouchfi": [
        (20.0, 1.35, ["amridj", "أمريج", "beni hamza", "بني حمزة", "bouazzoun", "بوعزون", "debbouche", "دبوش", "el chorta", "الشرطة", "el m'zaïr", "el mzair", "المزاير", "ghedir", "غدير", "ras arssa", "رأس عرصة"]),
        (17.0, 1.2, ["faza", "فازة", "centre ville", "boutouil", "بوطويل"]),
    ],
    "Chahna": [
        (26.0, 1.55, ["aïn deffel", "ain deffel", "عين الدفل", "aïn tiri", "ain tiri", "عين تيري", "el moudja", "الموجة", "lahfira", "الحفيرة", "tafrent", "تافرنت", "tamyest", "تامياست"]),
    ],
    "Oudjana": [
        (15.0, 1.35, ["aïn soltane", "ain soltane", "عين سلطان", "aïn lahmam", "ain lahmam", "عين الحمام", "amzour", "أمزار", "assemar", "أسمار", "ben khettab", "بن خطاب", "bir ali", "بئر علي", "bouafroune", "بوعفرون", "el kandoula", "القندولة", "el maïda", "el maida", "المايدة"]),
        (12.0, 1.2, ["dar el hadj", "دار الحاج", "dar el hocine", "دار الحسين", "el mersa", "المرسى"]),
    ],
    "Texenna": [
        (27.0, 1.55, ["el merdja", "المرجة", "el ouldja", "الولجة", "horma", "حرمة", "merdj youcef", "مرج يوسف", "sidi saadallah", "سيدي سعد الله", "tazrout", "تازروت", "el hout", "الحوت"]),
        (23.0, 1.45, ["ahebassa", "أحباسة", "aïn serrak", "ain serrak", "عين السراق", "amalou", "أمالو", "assaka", "أسكا", "belaïdène", "belaidene", "بلعيدان", "beni mehrez", "بني محرز", "boukhlef", "بوخلف", "el gzira", "الجزيرة", "el hammara", "الحمارة"]),
        (20.0, 1.4, ["gheriana", "غريانة"]),
    ],
    "Kaous": [
        (29.0, 1.55, ["el kelaâ el mroudj", "el kelaa el mroudj", "القلعة المروج", "قلعة المروج"]),
    ],
    "El Milia": [
        (50.0, 1.2, ["bellara", "بلارة", "tanafdour", "تانفدور"]),
        (53.0, 1.55, ["beni ferguène", "بني فرقان", "aïn el kebira", "ain el kebira", "عين الكبيرة", "el khemis", "الخميس", "el khenak", "الخنق"]),
        (50.0, 1.55, ["ouled braham", "أولاد براهم", "ouled annane", "أولاد عنان", "ouled boufaha", "أولاد بوفاحة", "ouled bouzid", "أولاد بوزيد", "el sahridj", "الصهريج", "sidi yahia", "سيدي يحيى", "tarsat", "تارصات", "zarzour", "زرزور", "cité 20 août", "حي 20 أوت"]),
    ],
    "Ouled Rabah": [
        (54.0, 1.8, ["aghaouar", "أغوار", "boumessaoud", "بومسعود", "el aanab", "العناب", "el belada", "البلادة", "ghar ed diba", "غار الذيبة", "ghedir el kettane", "غدير الكتان", "laïssaoui", "العيساوي", "meriouma", "مريومة", "ras laâoued", "رأس العود", "tamakhert", "تاماخرت", "el merdja", "المرجة"]),
    ],
    "Boudriaa Ben Yadjis": [
        (36.0, 1.8, ["afoudjou", "أفوجو", "aghaldène", "aghaldene", "أغالدان", "agrour", "أغرور", "beni faren", "بني فارن", "bouchekaïf", "bouchkaif", "بوشكايف", "boudjouada", "بوجوادة", "boukrama", "بوكرامة", "ghedir m'sila", "غدير مسيلة", "nador", "الناظور", "ras el bour", "رأس البور", "setitra", "ستيترة", "tamra", "تمرة"]),
        (27.0, 1.6, ["saïda", "saida", "سعيدة"]),
    ],
    "Kheïri Oued Adjoul": [
        (27.0, 1.55, ["beni merouane", "بني مروان", "boulahdjar", "بولحجار", "el ghalta", "الغلطة", "el merbaa", "المربعة", "er rahala", "الرحالة", "er remila", "الرميلة", "ouled idris", "أولاد إدريس", "ouled izel", "أولاد إيزل", "ouled kaïd", "أولاد قايد", "ouled mebarek", "أولاد مبارك", "ouled m'hamed", "أولاد امحمد", "ouled yacoub", "أولاد يعقوب"]),
        (24.0, 1.55, ["el had", "الأحد", "el kharouba", "الخروبة", "ouled el hadj", "أولاد الحاج"]),
    ],
    "Djemaa Beni Habibi": [
        (31.0, 1.55, ["aïlel", "عيلل", "boulaaneb", "بولعنب", "boualoui", "بوعلوي", "el aouiana", "العوينة", "el bacira", "البصيرة", "el houch", "الحوش", "hamdoun", "حمدون", "ihedadane", "إحدادان", "rouinet", "الروينات", "tamezrar", "تامزرار"]),
    ],
    "Ouled Yahia Khedrouche": [
        (43.0, 1.8, ["achbou", "أشبو", "aghebou", "أغبو", "aïn ahbil", "عين أحبيل", "beni hammou", "بني حمو", "beni souik", "بني سويك", "boumaâd", "بومعاد", "boumendjel", "بومنجل", "boussafsaf", "بوصفصاف", "messaïka", "مسايكة", "ouled askri", "أولاد عسكري", "ouled soltane", "أولاد سلطان", "ouled zidane", "أولاد زيدان", "talleft", "تالفت", "tamadna", "تامدنة"]),
        (44.5, 1.8, ["bouakba", "بوعقبة", "chouf letnine", "شوف الاثنين"]),
    ],
}

# Market-anchored 3-tier pattern built on Boucif Ouled Askeur:
#   Center (market tariff) | Near villages (+200 DA) | Far / high-mountain villages (+400 DA)
COMMUNE_TIER_OVERRIDES: Dict[str, List[Tuple[int, List[str]]]] = {
    "Chahna": [
        (1200, ["khoula", "خولة"]),
        (1500, ["aïalène", "عيالان", "asarès", "أساراس", "dar braham", "دار براهم"]),
        (1800, ["aïn deffel", "ain deffel", "عين الدفل", "aïn tiri", "ain tiri", "عين تيري", "lahfira", "الحفيرة"]),
        (1900, ["el moudja", "الموجة", "tafrent", "تافرنت", "tamyest", "تامياست"]),
    ],
    "Emir Abdelkader": [
        (800, ["tassoust", "تاسوست"]),
        (900, ["bouhamdoune", "بوحمدون", "boutro", "بوطرو", "hedjira", "هجيرة", "hemara", "حمارة", "medechra", "مدشرة", "tamilla", "تاميلة"]),
        (700, ["centre ville", "وسط المدينة", "el achouat", "الأشواط", "ouled ali", "أولاد علي", "zone d'activité", "المنطقة الصناعية"]),
    ],
    "Boucif Ouled Askeur": [
        (2800, ["centre ville", "وسط المدينة", "souk tleta", "سوق الثلاثاء", "el kaada", "القعدة", "el oued", "الواد"]),
        (3000, ["ouled allaoua", "أولاد علاوة", "ouled larbi", "أولاد العربي", "dar el kebir", "دار الكبير", "safsaf", "صفصاف", "touta", "توتة", "el arta", "الأرطى"]),
        (3200, ["aïn barouk", "ain barouk", "عين باروك", "douilat", "دويلات", "ighil moulah", "إغيل مولاح", "nechma", "نشمة", "taghast", "تاغاست"]),
    ],
    "Erraguene": [
        (3200, ["el kouf", "الكوف", "hadjer ennahl", "حجر النحل", "merdj el ghoul", "مرج الغول", "ouled bourenane", "أولاد بورنان", "serghina", "سرغينة", "tighladène", "تيغلادان", "zenata", "زناتة"]),
        (3000, ["boughdir", "بوغدير", "aïn diba", "عين الديبة", "aïn lebna", "عين لبنة", "assoumar", "أسومار", "bouamara", "بوعمارة"]),
        (2800, ["erraguene souici", "إيراقن سويسي", "zaouia", "الزاوية"]),
    ],
    "Selma Benziada": [
        (2800, ["centre ville", "وسط المدينة", "djemaâ", "الجمعة", "mansourah", "منصورة"]),
        (3000, ["aïn aghdou", "عين أغدو", "aïn foukka", "عين فوكة", "el ayoun", "العيون", "el ouldja", "الولجة", "kebaba", "كبابة"]),
        (3200, ["boucerfane", "بوسرفان", "boulechbour", "بولشبورة", "boussafsaf", "بوصفصاف", "kaa el merdj", "قاع المرج", "nechma", "نشمة", "tamdichet", "تامديشت"]),
    ],
    "Bouraoui Belhadef": [
        (3000, ["centre ville", "وسط المدينة", "es sebt", "السبت", "el dechra", "الدشرة"]),
        (3200, ["beni mimoune", "بني ميمون", "bouhamed", "بوحامد", "bousbaa", "بوسبع", "dar ahmed", "دار أحمد", "el kitoune", "القيتون", "ouled amrane", "أولاد عمران"]),
        (3500, ["bouyamène", "بويامان", "ghedir el kabch", "غدير الكبش", "ouled khellas", "أولاد خلاص", "ouled maafi", "أولاد معافي", "ouled messaouda", "أولاد مسعودة", "ouled mezni", "أولاد مزني"]),
    ],
    "Djimla": [
        (1800, ["centre ville", "وسط المدينة", "tamentout", "تامنتوت", "ouled aïssa", "أولاد عيسى"]),
        (2000, ["mechtat el adhama", "مشتة العظامة", "ouled ahssen", "أولاد أحسن", "ouled boutaleb", "أولاد بوطالب", "ben daoud", "بن داود", "laïoune", "العيون"]),
        (2200, ["boudjouada", "بوجوادة", "el kebibat", "الكبيبات", "fedouless", "فدولس", "mardj abd allah", "مرج عبد الله", "mardj el oued", "مرج الواد", "stitra", "ستيترة"]),
    ],
    "El Aouana": [
        (2000, ["centre ville", "وسط المدينة", "kissir", "كيسير", "واد كيسير", "t'boula", "tboula", "طبولة", "zitouna", "زيتونة"]),
        (2200, ["aftis", "أفتيس"]),
        (2400, ["timizer", "تيمزيرت", "el khnak", "الخنق", "el hbika", "الحبيقة", "taghnimet", "تغنيمت", "bouyacoub", "بويعقوب", "hamza beni kettit", "حمزة بني كطيط", "boughoula", "بوغولة", "laakiba", "العقيبة"]),
    ],
    "Boudriaa Ben Yadjis": [
        (2500, ["centre ville", "وسط المدينة"]),
        (2700, ["saïda", "saida", "سعيدة"]),
        (2900, ["afoudjou", "أفوجو", "aghaldène", "aghaldene", "أغالدان", "agrour", "أغرور", "beni faren", "بني فارن", "bouchekaïf", "bouchkaif", "بوشكايف", "boudjouada", "بوجوادة", "boukrama", "بوكرامة", "ghedir m'sila", "غدير مسيلة", "nador", "الناظور", "ras el bour", "رأس البور", "setitra", "ستيترة", "tamra", "تمرة"]),
    ],
    "Ghebala": [
        (3200, ["centre ville", "وسط المدينة", "dar ahmed", "دار أحمد", "dzira", "دزيرة", "hadika", "حديقة"]),
        (3400, ["adjissa", "عجيسة", "andlou", "أندلو", "beni daoud", "بني داود", "beni mouya", "بني موية", "lakliaa", "القلية"]),
        (3600, ["beni sbih", "بني صبيح", "beni yezzar", "بني يزار", "bouhamed", "بوحامد", "ouled aliouane", "أولاد عليوان", "ouled rabah", "أولاد رابح"]),
    ],
    "Settara": [
        (2800, ["centre ville", "وسط المدينة", "dar el oued", "دار الواد", "bordj ali", "برج علي"]),
        (3000, ["aggouf", "أقوف", "boucharef", "بوشارف", "boufara", "بوفارة", "el akbia", "العقبية", "el kedia", "الكدية"]),
        (3200, ["bouketène", "بوكاتان", "boulaarouk", "بولعروق", "bourouh", "بوروح", "el ghech", "الغش", "oudjelil", "وجليل", "tayrou", "تايرو"]),
    ],
    "Sidi Maarouf": [
        (3500, ["centre ville", "وسط المدينة", "sidi zerrouk", "سيدي الزروق", "es sahel", "الساحل", "hamouda", "حمودة"]),
        (3700, ["beni ghelb", "بني غلب", "beni hay", "بني حي", "el akbia", "العقبية", "el kitoune", "القيتون", "lemroudj", "المروج", "ouled lehdar", "أولاد لحضر"]),
        (3900, ["boulahmame", "بولحمام", "bouzghar", "بوزغار", "chekrida", "شكريدة", "dardar", "دردار", "er rouachda", "الرواشدة", "lebhaïr", "البحاير", "sessenane", "سسنان"]),
    ],
    "El Ancer": [
        (2300, ["centre ville", "وسط المدينة", "belghimouz", "بلغيموز", "el kaada", "القعدة", "ezzaouia", "الزاوية", "laâraba", "العرابة"]),
        (2500, ["tamandjer", "تامندجر", "beni oudjhane", "بني وجان", "el kaïtoune", "القيتون", "ouled amor", "أولاد عمر", "ouled slimane", "أولاد سليمان", "ouled zaïd", "أولاد زايد"]),
        (2700, ["beni sidhoum", "بني سيدهم", "boulahdaïd", "بولحدايد", "boulbalout", "بولبلوط", "el maharka", "المحارقة", "ouled boukrina", "أولاد بوكرينة", "ouled chebana", "أولاد شبانة", "ouled echeli", "أولاد الشلي"]),
    ],
    "Sidi Abdelaziz": [
        (1200, ["centre ville", "وسط المدينة", "sidi ali", "سيدي علي", "el azib", "العزيب", "laaraba", "العرابة"]),
        (1400, ["beni salah", "بني صالح", "el ma echerkia", "الماء الشرقية", "el ma el gharbia", "الماء الغربية", "el oued el kebir", "الواد الكبير", "r'mila", "الرميلة"]),
        (1600, ["aïn tafalkout", "عين تفلكوت", "boudjenah", "بوجناح", "bouhader", "بوحضر", "chebouta", "شبوطة", "takerbouss", "تاكربوص"]),
    ],
    "Kaous": [
        (900, ["centre ville", "وسط المدينة", "beni ahmed", "بني أحمد", "beni saber", "بني صابر", "souk larbaa", "سوق الأربعاء"]),
        (1100, ["bouhlel", "بوهلال", "bouyassa", "بوياسة", "chaddia", "الشادية", "chemachma", "شماشمة", "laayoune", "العيون", "laâïchia", "العائشية"]),
        (1300, ["merabet moussa", "مرابط موسى", "merchicha", "مرشيشة", "ouled djaballah", "أولاد جاب الله", "ouled haroun", "أولاد هارون", "ouled hank", "أولاد حنك", "tadrert", "تادررت"]),
        (1900, ["el kelaâ el mroudj", "el kelaa el mroudj", "القلعة المروج", "قلعة المروج"]),
    ],
}


