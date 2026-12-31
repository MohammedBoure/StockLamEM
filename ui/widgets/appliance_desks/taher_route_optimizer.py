# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/taher_route_optimizer.py
===================================================
Practical delivery route clustering & Harbin mini-truck bin-packing optimizer
centered on **Taher Centre Ville (الطاهير — وسط المدينة)**, Wilaya de Jijel (18).

Features:
- Neighborhood-level (Quartiers) sub-ranks for accurate ordering inside Jijel,
  Taher, Chekfa/Djimmar, and Kaous.
- **Djimmar / جيمار** explicitly placed in the **Chekfa (الشقفة)** eastern axis.
- **Harbin Top-Up (تكملة الهاربين):** automatically adds fitting `LOCAL_TAHER`
  orders onto an outgoing Harbin that still has spare capacity.
- **Same-client / same-neighborhood stop grouping:** merges nearby stops into a
  single stop sequence and estimates total trip duration in minutes.
- **LIFO truck loading order:** farthest stop loaded #1 (deepest in truck).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_HARBIN_CAPACITY_PTS = 14.0
DEFAULT_DRIVER_COUNT = 3

# Official business locations (names only — no transfer workflow)
BRANCH_LOCATIONS: Dict[str, str] = {
    "TAHER": "محل الطاهير — المدخل الغربي (فوق محطة المسافرين)",
    "JIJEL_KENIOUA": "محل جيجل كنيوة — مدخل الكازينو",
    "BOUCHERGA": "مخزن بوشرقة — أمام مستشفى مجذوب السعيد (الطاهير)",
}

_SOURCE_SHORT: Dict[str, str] = {
    "JIJEL_CASINO": "📍 محل جيجل كنيوة",
    "ETS_KENIOUA": "🏭 مخزن بوشرقة",
}


def compute_pickup_surcharges(
    corridor_key: str,
    pickup_sources: List[str],
    base_driver_cost: int,
) -> Tuple[int, List[str]]:
    """
    Geography-based pickup surcharge rules anchored on:
      [محل جيجل كنيوة — الكازينو] <- غرباً <- [محل الطاهير — فوق محطة المسافرين] -> شرقاً -> [مخزن بوشرقة — أمام مستشفى مجذوب السعيد]
    """
    srcs = {str(s or "").strip().upper() for s in pickup_sources if str(s or "").strip().upper() in ("JIJEL_CASINO", "ETS_KENIOUA")}
    if not srcs:
        return 0, []
    extra = 0
    notes: List[str] = []
    if "ETS_KENIOUA" in srcs:
        if corridor_key in ("EAST_CHEKFA", "SE_ELMILIA"):
            notes.append("مخزن بوشرقة: 0 DA (في الطريق شرقاً)")
        else:
            extra += 200
            notes.append("مخزن بوشرقة: +200 DA (أمام مستشفى مجذوب السعيد)")
    if "JIJEL_CASINO" in srcs:
        if corridor_key in ("WEST_JIJEL", "SW_KAOUS"):
            notes.append("محل جيجل كنيوة: 0 DA (في الطريق غرباً)")
        elif corridor_key == "LOCAL_TAHER":
            needed = max(0, 1000 - int(base_driver_cost + extra))
            if needed > 0:
                extra += needed
                notes.append(f"محل جيجل كنيوة: +{needed} DA (وصول إلى 1 000 DA)")
            else:
                notes.append("محل جيجل كنيوة: 0 DA (ضمن حد 1 000 DA)")
        else:
            extra += 500
            notes.append("محل جيجل كنيوة: +500 DA (عبور محور جيجل)")
    return extra, notes


def _fetch_external_sources_map(order_ids: List[int]) -> Dict[int, List[str]]:
    """Read Fulfillment_Source directly from Sales_Order_Lines_Theoretical (zero extra tables)."""
    ids = [int(i) for i in order_ids if i]
    if not ids:
        return {}
    out: Dict[int, set] = {}
    try:
        from database.base.database import Database
        with Database().get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            ph = ",".join(["%s"] * len(ids))
            cur.execute(
                f"""
                SELECT DISTINCT Order_ID, COALESCE(Fulfillment_Source, 'TAHER') AS src
                FROM Sales_Order_Lines_Theoretical
                WHERE Order_ID IN ({ph})
                  AND COALESCE(Fulfillment_Source, 'TAHER') IN ('JIJEL_CASINO', 'ETS_KENIOUA')
                """,
                tuple(ids),
            )
            for r in cur.fetchall() or []:
                out.setdefault(int(r["Order_ID"]), set()).add(str(r["src"]).strip().upper())
    except Exception:
        return {}
    return {k: sorted(v) for k, v in out.items()}


# Each corridor: key -> {label, color, bg, border, base_travel_min, stops: [(rank, zone_label, [keywords...])]}
CORRIDORS: Dict[str, Dict[str, Any]] = {
    "LOCAL_TAHER": {
        "label": "الطاهير (محلي)",
        "color": "#0F766E",
        "bg": "#CCFBF1",
        "border": "#5EEAD4",
        "base_travel_min": 15,
        "default_driver_cost": 400,
        "default_client_fee": 400,
        "stops": [
            (1, "الطاهير — دكارة / دكارة الفوق (700 DA)", ["dekkara", "dekara", "دكارة", "دكارة الفوق", "الدكارة"]),
            (0, "الطاهير وسط المدينة", ["taher", "الطاهير", "طاهر", "centre ville taher", "بوزعرورة", "bouzaraa"]),
        ],
    },
    "WEST_JIJEL": {
        "label": "الغرب (الأمير عبد القادر ← تاسوست ← شرق جيجل ← وسط/غرب جيجل)",
        "color": "#1D4ED8",
        "bg": "#DBEAFE",
        "border": "#93C5FD",
        "base_travel_min": 35,
        "default_driver_cost": 1000,
        "default_client_fee": 1000,
        "stops": [
            (1, "الأمير عبد القادر", ["emir abdelkader", "الأمير عبد القادر", "الأمير"]),
            (2, "تاسوست", ["تاسوست", "tassoust"]),
            (3, "شرق جيجل (المدخل)", ["rabta", "الرابطة", "kantara", "القنطرة", "قنطرة", "camp chevalier", "كامب شوفاليي", "ayouf", "أيوف", "harratene", "حراثن"]),
            (4, "وسط/غرب جيجل", ["mezghitane", "مزغيطان", "40 hectares", "40 هكتار", "300 log", "300 مسكن", "1000 log", "1000 مسكن", "moussa", "موسى", "5 juillet", "5 جويلية", "el akabi", "العقيبة", "haddada", "الحدادة", "ouled aïssa", "ouled aissa", "أولاد عيسى", "kotama", "كتامة", "jijel", "جيجل"]),
            (5, "العوانة", ["el aouana", "العوانة", "kissir", "كيسير", "aftis", "أفتيس"]),
            (6, "زيامة منصورية", ["ziama", "زيامة", "mansouriah", "منصورية", "taza", "تاذة"]),
            (7, "إيراقن / سلمى بن زيادة", ["erraguene", "إيراقن", "selma", "سلمى"]),
        ],
    },
    "SOUTH_OUDJANA": {
        "label": "الجنوب (وجانة ← القلعة ← الشحنة)",
        "color": "#0284C7",
        "bg": "#E0F2FE",
        "border": "#7DD3FC",
        "base_travel_min": 25,
        "default_driver_cost": 1200,
        "default_client_fee": 1000,
        "stops": [
            (1, "وجانة", ["oudjana", "وجانة"]),
            (2, "القلعة (الشحنة)", ["el kalaa", "kalaa", "القلعة", "قلعة"]),
            (3, "الشحنة", ["chahna", "الشحنة"]),
        ],
    },
    "SW_KAOUS": {
        "label": "الجنوب الغربي (قاوس ← تاكسنة ← جيملة)",
        "color": "#6D28D9",
        "bg": "#EDE9FE",
        "border": "#C4B5FD",
        "base_travel_min": 30,
        "default_driver_cost": 900,
        "default_client_fee": 700,
        "stops": [
            (1, "قاوس (بني صابر / بني أحمد)", ["kaous", "قاوس", "beni saber", "بني صابر", "beni ahmed", "بني أحمد"]),
            (2, "تاكسنة", ["texenna", "تاكسنة"]),
            (3, "جيملة", ["djimla", "جيملة"]),
            (4, "بودريعة بني ياجيس", ["boudriaa", "بودريعة", "beni yadjis", "بني ياجيس"]),
        ],
    },
    "EAST_CHEKFA": {
        "label": "الشرق (جيمار / الشقفة ← القنار ← سيدي عبد العزيز)",
        "color": "#B45309",
        "bg": "#FEF3C7",
        "border": "#FCD34D",
        "base_travel_min": 30,
        "default_driver_cost": 700,
        "default_client_fee": 700,
        "stops": [
            (0, "بني متران (الطاهير — شرق)", ["beni metrane", "بني متران"]),
            (0, "بازول (الطاهير — شرق)", ["bazoul", "بازول"]),
            (1, "حي جيمار (الشقفة)", ["djimmar", "djimar", "جيمار", "حي جيمار"]),
            (2, "الشقفة — الأحياء البعيدة", [
                "amazit", "أمازيت", "azroud", "أزرود", "ben amarouche", "بن عمروش",
                "berkas", "بركاس", "bouasfour", "بوعصفور", "boudekak", "بودكاك",
                "boumlih", "بومليح", "bounaim", "بونعيم", "boutaleb", "بوطالب",
                "es sebt", "السبت",
                "hidous", "حيدوس", "k'siba", "ksiba", "القصيبة", "قصيبة",
                "larbâa", "larbaa", "الأربعاء", "ouled saïd", "ouled said", "أولاد سعيد",
                "ouled zekri", "أولاد زكري", "timelouka", "تيملوكة",
            ]),
            (3, "الجناح", ["el djenah", "djenah", "djennah", "jnah", "الجناح", "جناح", "دجناح"]),
            (2, "الشقفة (وسط المدينة)", ["chekfa", "الشقفة", "شقفة"]),
            (4, "القنار نوشفي", ["kennar", "القنار", "nouchfi", "نشفي", "نوشفي"]),
            (4, "برج الطهر — المداشر البعيدة", [
                "acherar", "أشرار", "amerzoui", "أمرزوي", "anchid", "أنشيد",
                "azrar", "أزرار", "bouhalouane", "بوحلوان", "boumidoul", "بوميدول",
                "boutabet", "بوطابت", "mekhled", "مخلد", "ouled brihmouche", "أولاد بريهموش",
                "ouled chelli", "أولاد شلي", "taghrast", "تاغراست",
            ]),
            (4, "برج الطهر — الأحياء القريبة", [
                "sidi brahim", "سيدي إبراهيم", "m'sala", "msala", "مسالة",
                "badis", "باديس", "ben harout", "بن حاروت", "ksar ennedjma", "قصر النجمة",
            ]),
            (4, "برج الطهر (وسط المدينة)", ["bordj t'har", "bordj tahar", "برج الطهر"]),
            (5, "بوراوي بلهادف", ["bouraoui belhadef", "bouraoui", "belhadef", "بوراوي بلهادف", "بوراوي"]),
            (6, "بوسيف أولاد عسكر", ["boussif", "ouled askeur", "ouled asker", "بوسيف أولاد عسكر", "بوسيف", "أولاد عسكر"]),
            (7, "سيدي عبد العزيز", ["sidi abdelaziz", "سيدي عبد العزيز"]),
            (8, "الجمعة بني حبيبي", ["djemaa beni habibi", "beni habibi", "الجمعة بني حبيبي", "جمعة بني حبيبي", "بني حبيبي"]),
            (9, "خيري واد عجول", ["kheiri", "خيري", "oued adjoul", "واد عجول"]),
        ],
    },
    "SE_ELMILIA": {
        "label": "الشرق البعيد RN43 (سيدي عبد العزيز ← العنصر ← الميلية)",
        "color": "#BE123C",
        "bg": "#FFE4E6",
        "border": "#FDA4AF",
        "base_travel_min": 50,
        "default_driver_cost": 3000,
        "default_client_fee": 1500,
        "stops": [
            (1, "العنصر", ["el ancer", "العنصر", "لانصر", "lancer", "l'ancer"]),
            (2, "السطارة", ["settara", "السطارة"]),
            (3, "غبالة", ["ghebala", "غبالة"]),
            (4, "أولاد يحيى خدروش", ["ouled yahia khadrouche", "ouled yahia", "أولاد يحيى خدروش", "أولاد يحيى"]),
            (5, "الميلية", ["el milia", "الميلية"]),
            (6, "سيدي معروف / أولاد رابح", ["sidi maarouf", "سيدي معروف", "ouled rabah", "أولاد رابح"]),
        ],
    },
}


EXTRA_STOP_BONUS_DA = 300
ON_WAY_LOCAL_STOP_BONUS_DA = 200  # Symbolic unloading fee for near/LOCAL_TAHER stops on the way of a distant route

# Real Jijel market tariffs per zone: (driver_course_da, client_fee_da)
# Anchored on Taher -> Jijel = 1 000 DA, Taher Dekkara = 700 DA, El Ancer = 2 200 DA, El Milia = 3 000 DA
ZONE_TARIFFS: Dict[str, Tuple[int, int]] = {
    "الطاهير وسط المدينة": (400, 400),
    "الطاهير — دكارة / دكارة الفوق (700 DA)": (700, 600),
    "بني متران (الطاهير — شرق)": (500, 500),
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


def _detect_commune(low_addr: str) -> Optional[str]:
    for commune_name, kws in COMMUNE_KEYS:
        if any(kw.lower() in low_addr for kw in kws):
            return commune_name
    return None


def compute_door_to_door_tariff(address: str) -> Optional[int]:
    """Calculation-only helper: return fair rounded tariff (DA) from Taher hub
    using commune-scoped rules:
      1) COMMUNE_TIER_OVERRIDES (3-tier Ouled Askeur pattern: Center / +200 / +400 DA)
      2) COMMUNE_DOOR_SCOPED (unified formula: max(400, 300 + km * 35 * terrain_multiplier))
      3) NEIGHBORHOOD_DOOR_RULES fallback for free-text addresses without commune name."""
    low = str(address or "").strip().lower()
    if not low:
        return None
    commune = _detect_commune(low)
    if commune is not None:
        tiers = COMMUNE_TIER_OVERRIDES.get(commune) or []
        for tariff_da, kws in tiers:
            if any(kw.lower() in low for kw in kws):
                return int(tariff_da)
        rules = COMMUNE_DOOR_SCOPED.get(commune) or []
        for km, mult, kws in rules:
            if any(kw.lower() in low for kw in kws):
                raw = max(MIN_DOOR_TARIFF_DA, BASE_LAUNCH_FEE_DA + km * BASE_DA_PER_KM * mult)
                return int(round(raw / 100.0) * 100)
        return None
    # Free-text address without commune name:
    # Pick the LONGEST matching keyword across COMMUNE_TIER_OVERRIDES & COMMUNE_DOOR_SCOPED
    # so specific names (e.g. "ghedir el kettane", "ouled aliouane", "ouled askri")
    # always beat shorter substrings ("ghedir", "ouled ali", "ouled askeur").
    best_len = 0
    best_price: Optional[int] = None
    for _c_name, tiers in COMMUNE_TIER_OVERRIDES.items():
        for tariff_da, kws in tiers:
            for kw in kws:
                kl = kw.lower()
                if kl in low and len(kl) > best_len:
                    best_len = len(kl)
                    best_price = int(tariff_da)
    for _c_name, rules in COMMUNE_DOOR_SCOPED.items():
        for km, mult, kws in rules:
            for kw in kws:
                kl = kw.lower()
                if kl in low and len(kl) > best_len:
                    best_len = len(kl)
                    raw = max(MIN_DOOR_TARIFF_DA, BASE_LAUNCH_FEE_DA + km * BASE_DA_PER_KM * mult)
                    best_price = int(round(raw / 100.0) * 100)
    if best_price is not None:
        return best_price
    for km, mult, kws in NEIGHBORHOOD_DOOR_RULES:
        if any(kw.lower() in low for kw in kws):
            raw = max(MIN_DOOR_TARIFF_DA, BASE_LAUNCH_FEE_DA + km * BASE_DA_PER_KM * mult)
            return int(round(raw / 100.0) * 100)
    return None


def _extract_liters(text: str) -> int:
    """Extract capacity in liters (e.g. '280L', '320 l', '250 لتر') if mentioned."""
    import re
    m = re.search(r"(\d{2,4})\s*(?:l|lt|litres?|لتر)\b", str(text or "").lower())
    return int(m.group(1)) if m else 0


def can_fit_employee_car(order: Dict[str, Any]) -> bool:
    """
    Exact owner-approved rule for optional evening employee car delivery:
      - ALLOWED (fits in car): TV, 4-burner stove, normal washing machine (lave-linge),
        freezer (congélateur) <= 280L, microwave & small appliances.
      - FORBIDDEN (Harbin only): refrigerator (frigo/réfrigérateur), freezer > 280L.
    """
    items = order.get("items") or order.get("Items") or order.get("lines") or []
    if not items:
        names = [str(order.get("Products_Summary") or order.get("Product_Name") or "")]
    else:
        names = [
            str(it.get("Product_Name") or it.get("product_name") or it.get("name") or "")
            for it in items
        ]
    # Too many units for a passenger car
    total_qty = sum(int(it.get("Quantity_Ordered") or it.get("qty") or it.get("quantity") or 1) for it in items) if items else 1
    if total_qty > 2:
        return False

    for raw in names:
        low = raw.strip().lower()
        if not low:
            continue
        # Refrigerators NEVER fit in an employee car
        if any(w in low for w in ("refrig", "réfrig", "frigo", "ثلاجة", "فريجو")):
            return False
        # Freezers fit ONLY up to 280L
        if any(w in low for w in ("congel", "congél", "مجمد", "كونجيل")):
            liters = _extract_liters(low)
            if liters == 0 or liters > 280:
                return False
        # 5-burner / oversized cooking ranges
        if ("cuisin" in low or "طباخة" in low) and any(x in low for x in ("5 feu", "5 شعل", "90cm", "90 cm")):
            return False
    return True


def estimate_zone_rates(zone_label: str, corridor_key: str, address: str = "") -> Tuple[int, int]:
    """Return (driver_course_da, client_fee_da) for a neighborhood zone label.
    By default, the customer pays the normal/standard course tariff (not a hidden discounted fee).
    When a specific neighborhood/address matches `NEIGHBORHOOD_DOOR_RULES`, uses the
    calculation-only distance × terrain/curves tariff (anchored on Taher -> Jijel 20km = 1000 DA).
    """
    door_price = compute_door_to_door_tariff(address or zone_label)
    if door_price is not None:
        return (door_price, door_price)
    z = str(zone_label or "").strip()
    if z in ZONE_TARIFFS:
        drv = int(ZONE_TARIFFS[z][0])
        return (drv, drv)
    for k, val in ZONE_TARIFFS.items():
        if k and (k in z or z in k):
            drv = int(val[0])
            return (drv, drv)
    c_info = CORRIDORS.get(corridor_key, CORRIDORS["LOCAL_TAHER"])
    drv = int(c_info.get("default_driver_cost") or 1000)
    return (drv, drv)


def classify_order_location(order: Dict[str, Any]) -> Tuple[str, int, str]:
    """Return (corridor_key, distance_rank_from_taher, zone_label) for an order."""
    addr = " ".join([
        str(order.get("Delivery_Address") or ""),
        str(order.get("Client_Address") or ""),
        str(order.get("Client_City") or ""),
    ]).strip().lower()

    if not addr:
        return ("LOCAL_TAHER", 0, "الطاهير وسط المدينة")

    # Check exact commune match first to prevent neighborhood keyword collisions
    # (e.g. "Larbaa" inside Ouled Rabah, "Boutaleb" inside Djimla, "Beni Ahmed" inside Jijel).
    commune = _detect_commune(addr)
    if commune:
        if commune == "Taher":
            for kw_east, lbl_east in (
                (("beni metrane", "بني متران"), "بني متران (الطاهير — شرق)"),
                (("bazoul", "بازول"), "بازول (الطاهير — شرق)"),
            ):
                if any(k in addr for k in kw_east):
                    return ("EAST_CHEKFA", 0, lbl_east)
        c_low = commune.lower()
        for key in ("EAST_CHEKFA", "SOUTH_OUDJANA", "SW_KAOUS", "SE_ELMILIA", "WEST_JIJEL", "LOCAL_TAHER"):
            for rank, zone_label, keywords in CORRIDORS[key]["stops"]:
                if any(kw.lower() in c_low or c_low in kw.lower() for kw in keywords):
                    # Within the matched commune's corridor, refine stop if another stop matches the full addr
                    if commune in ("Chekfa", "Bordj Tahar", "Taher", "Chahna"):
                        for r2, z2, kws2 in CORRIDORS[key]["stops"]:
                            if any(kw2.lower() in addr for kw2 in kws2):
                                return (key, int(r2), z2)
                    return (key, int(rank), zone_label)

    # Specific neighborhoods/axes checked before generic Taher match
    check_order = ("EAST_CHEKFA", "SOUTH_OUDJANA", "SW_KAOUS", "SE_ELMILIA", "WEST_JIJEL", "LOCAL_TAHER")
    for key in check_order:
        for rank, zone_label, keywords in CORRIDORS[key]["stops"]:
            for kw in keywords:
                if kw.lower() in addr:
                    return (key, int(rank), zone_label)

    return ("LOCAL_TAHER", 99, "منطقة غير محددة")


def estimate_item_points(product_name: str, qty: int) -> float:
    """Heuristic Harbin volume points per appliance unit."""
    n = str(product_name or "").lower()
    q = max(1, int(qty or 1))
    if any(k in n for k in ("side by side", "side-by-side", "américain", "americain", "congélateur", "congelateur", "chest", "مجمد")):
        unit_pts = 3.0
    elif any(k in n for k in ("réfrigérateur", "refrigerateur", "frigo", "ثلاجة", "lave-linge", "lave linge", "machine à laver", "غسالة ملابس", "climatiseur", "split", "btu", "مكيف", "cuisinière", "cuisiniere", "طباخة", "chambre", "صالون")):
        unit_pts = 2.0
    elif any(k in n for k in ("lave-vaisselle", "lave vaisselle", "غسالة صحون", "tv", "télé", "تلفاز", "hotte", "شفاط", "plaque", "four", "فرن", "chauffage", "مدفأة")):
        unit_pts = 1.0
    elif any(k in n for k in ("aspirateur", "مكنسة", "micro-onde", "micro onde", "ميكروويف", "mixeur", "خلاط", "cafetière", "cafetiere", "fer à repasser", "مكواة", "batteur", "robot", "bouilloire")):
        unit_pts = 0.5
    else:
        unit_pts = 1.0
    return round(unit_pts * q, 1)


def estimate_order_points(order: Dict[str, Any]) -> float:
    lines = order.get("lines") or []
    if not lines:
        return 1.0
    total = 0.0
    for ln in lines:
        q_ord = int(ln.get("Quantity_Ordered") or 0)
        q_disp = int(ln.get("Quantity_Dispatched") or 0)
        rem = max(0, q_ord - q_disp)
        if rem > 0:
            total += estimate_item_points(str(ln.get("Product_Name") or ""), rem)
    return round(max(0.5, total), 1)


def _order_priority_tuple(order: Dict[str, Any]) -> Tuple[int, str, int]:
    """Lower tuple = higher priority."""
    notes = str(order.get("Delivery_Notes") or "")
    d_req = str(order.get("Delivery_Requested_At") or "").strip()[:19]
    oid = int(order.get("Order_ID") or 0)
    is_urg = "[URGENT]" in notes
    is_called = "[CLIENT_APPELÉ]" in notes
    is_overdue = False
    if len(d_req) >= 10 and d_req[4] == "-" and d_req[7] == "-":
        try:
            tgt = date.fromisoformat(d_req[:10])
            if tgt < date.today():
                is_overdue = True
            elif tgt == date.today() and len(d_req) >= 16:
                try:
                    t_dt = datetime.strptime(d_req[:16], "%Y-%m-%d %H:%M")
                    if t_dt < datetime.now():
                        is_overdue = True
                except Exception:
                    pass
        except Exception:
            pass
    if is_urg:
        rank = 0
    elif is_overdue:
        rank = 1
    elif is_called:
        rank = 2
    else:
        rank = 3
    return (rank, d_req or "9999-99-99 99:99:99", oid)


def is_order_ready_for_routing(order: Dict[str, Any]) -> bool:
    """Only pending WITH_DELIVERY orders that are NOT waiting on ON_CALL or MONTER_MAGASIN."""
    if bool(order.get("Is_Completed")):
        return False
    st_up = str(order.get("Status") or "").upper()
    if st_up in ("COMPLETED", "DISPATCHED_PENDING_COD", "CANCELLED"):
        return False
    d_mode = str(order.get("Delivery_Mode") or "").upper()
    d_sched = str(order.get("Delivery_Schedule_Type") or "").upper()
    notes = str(order.get("Delivery_Notes") or "")
    if "[MONTER_MAGASIN]" in notes:
        return False
    if d_mode != "WITH_DELIVERY":
        return False
    if d_sched == "ON_CALL" and "[URGENT]" not in notes and "[CLIENT_APPELÉ]" not in notes:
        return False
    return True


def _finalize_trip(
    c_key: str,
    trip_orders: List[Dict[str, Any]],
    cap: float,
) -> Dict[str, Any]:
    """Sort stops nearest-to-farthest, group same client/neighborhood, compute LIFO load order & duration."""
    c_info = CORRIDORS.get(c_key, CORRIDORS["LOCAL_TAHER"])
    trip_orders.sort(
        key=lambda x: (
            0 if "[URGENT]" in str(x.get("Delivery_Notes") or "") else 1,  # URGENT is ALWAYS absolute Stop #1!
            0 if x.get("_is_topup") else 1,
            x["_dist_rank"],
            x["_zone_label"],
            x["_prio"],
        )
    )

    # Group orders by same client OR same neighborhood zone label into logical stops
    group_key_to_stop: Dict[str, int] = {}
    group_counts: Dict[str, int] = {}
    for item in trip_orders:
        cid = int(item.get("Client_ID") or 0)
        z_lbl = str(item.get("_zone_label") or "").strip()
        g_key = f"C:{cid}" if (cid and sum(1 for o in trip_orders if int(o.get("Client_ID") or 0) == cid) > 1) else f"Z:{z_lbl}"
        if g_key not in group_key_to_stop:
            group_key_to_stop[g_key] = len(group_key_to_stop) + 1
        item["_stop_group_key"] = g_key
        group_counts[g_key] = group_counts.get(g_key, 0) + 1

    unique_stops = len(group_key_to_stop)
    used_pts = round(sum(float(x["_vol_pts"]) for x in trip_orders), 1)
    cod_total = 0.0
    has_urgent = False
    has_topup = False
    heavy_bonus_min = 0

    for item in trip_orders:
        gk = item["_stop_group_key"]
        item["_stop_seq"] = group_key_to_stop[gk]
        item["_is_grouped"] = group_counts[gk] > 1
        item["_load_seq"] = unique_stops - item["_stop_seq"] + 1  # LIFO: farthest stop loaded #1
        if "[URGENT]" in str(item.get("Delivery_Notes") or ""):
            has_urgent = True
        if item.get("_is_topup"):
            has_topup = True
        if float(item["_vol_pts"]) >= 2.0:
            heavy_bonus_min += 5
        b_type = str(item.get("Bond_Type") or "").upper()
        if b_type == "BON_LIVRAISON":
            tot_ttc = float(item.get("Total_Amount_TTC") or 0.0)
            paid = float(item.get("Amount_Paid_Total") or item.get("Deposit_Paid") or 0.0)
            cod_total += max(0.0, tot_ttc - paid)

    base_min = int(c_info.get("base_travel_min") or 30)
    est_duration_min = base_min + (unique_stops * 10) + heavy_bonus_min
    fill_pct = min(100, int(round((used_pts / cap) * 100)))

    client_paid_count = sum(
        1 for o in trip_orders if str(o.get("Delivery_Cost_Payer") or "CLIENT").upper() != "MAGASIN"
    )
    store_paid_count = len(trip_orders) - client_paid_count

    # Automatic zone-based driver payout: farthest stop course + 400 DA per extra stop
    stop_driver_rates: Dict[str, int] = {}
    client_fees_total = 0
    for o in trip_orders:
        _o_addr = " ".join([
            str(o.get("Delivery_Address") or ""),
            str(o.get("Client_Address") or ""),
            str(o.get("Client_City") or ""),
        ]).strip()
        drv_r, cli_r = estimate_zone_rates(
            o.get("_zone_label") or "",
            str(o.get("_corridor_key") or c_key),
            address=_o_addr,
        )
        o["_zone_driver_rate"] = drv_r
        o["_zone_client_rate"] = cli_r
        gk = str(o.get("_stop_group_key") or "")
        stop_driver_rates[gk] = max(stop_driver_rates.get(gk, 0), drv_r)
        if str(o.get("Delivery_Cost_Payer") or "CLIENT").upper() != "MAGASIN":
            client_fees_total += cli_r

    max_stop_driver = max(stop_driver_rates.values()) if stop_driver_rates else int(c_info.get("default_driver_cost") or 1000)
    extra_stops = max(0, unique_stops - 1)
    if c_key == "LOCAL_TAHER":
        local_stops = len({
            f"C:{int(o.get('Client_ID') or 0)}"
            if int(o.get("Client_ID") or 0) > 0
            else f"A:{str(o.get('Delivery_Address') or o.get('Order_ID') or '').strip()}"
            for o in trip_orders
        })
        if local_stops >= 2:
            # Inside Taher commune itself: 300 DA per distinct client/address (e.g. 2 stops = 300 + 300 = 600 DA)
            if max_stop_driver > 500:
                default_driver_cost = max_stop_driver + ((local_stops - 1) * 300)
                driver_formula = (
                    f"أوتوماتيكي (الطاهير — مرتفعات): أبعد محطة {max_stop_driver:,} + {local_stops - 1} × 300 = {default_driver_cost:,} DA".replace(",", " ")
                )
            else:
                default_driver_cost = local_stops * 300
                driver_formula = (
                    f"أوتوماتيكي (نفس البلدية — الطاهير): {local_stops} محطات × 300 = {default_driver_cost:,} DA".replace(",", " ")
                )
        else:
            default_driver_cost = max_stop_driver
            driver_formula = f"أوتوماتيكي: تعريفة المسار {max_stop_driver:,} DA".replace(",", " ")
    else:
        farthest_gk = max(stop_driver_rates, key=lambda k: stop_driver_rates[k]) if stop_driver_rates else ""
        # Any stop that is purely LOCAL_TAHER/top-up, OR a near on-the-way stop (<= 900 DA)
        # along a distant route (>= 1500 DA), pays the symbolic 200 DA unloading fee instead of 400 DA.
        gk_is_onway: Dict[str, bool] = {}
        is_distant_trip = max_stop_driver >= 1500
        for gk in stop_driver_rates:
            gk_orders = [o for o in trip_orders if str(o.get("_stop_group_key") or "") == gk]
            is_local = bool(gk_orders) and all(
                bool(o.get("_is_topup")) or str(o.get("_corridor_key") or "") == "LOCAL_TAHER"
                for o in gk_orders
            )
            is_near_on_distant = is_distant_trip and stop_driver_rates[gk] <= 900
            gk_is_onway[gk] = is_local or is_near_on_distant
        extra_normal = 0
        extra_onway = 0
        for gk in stop_driver_rates:
            if gk == farthest_gk:
                continue
            if gk_is_onway.get(gk):
                extra_onway += 1
            else:
                extra_normal += 1
        default_driver_cost = (
            max_stop_driver
            + (extra_normal * EXTRA_STOP_BONUS_DA)
            + (extra_onway * ON_WAY_LOCAL_STOP_BONUS_DA)
        )
        parts_f: List[str] = []
        if extra_normal > 0:
            parts_f.append(f"{extra_normal} محطة إضافية × {EXTRA_STOP_BONUS_DA}")
        if extra_onway > 0:
            parts_f.append(f"{extra_onway} على الطريق × {ON_WAY_LOCAL_STOP_BONUS_DA}")
        if parts_f:
            driver_formula = (
                f"أوتوماتيكي: أبعد محطة {max_stop_driver:,} + "
                + " + ".join(parts_f)
                + f" = {default_driver_cost:,} DA"
            ).replace(",", " ")
        else:
            driver_formula = f"أوتوماتيكي: تعريفة المسار {max_stop_driver:,} DA".replace(",", " ")
    default_client_fee = (
        int(round(client_fees_total / client_paid_count))
        if client_paid_count > 0
        else int(c_info.get("default_client_fee") or 700)
    )

    # Apply geography-based pickup surcharges for محل جيجل كنيوة / مخزن بوشرقة
    trip_pickup_sources: List[str] = []
    seen_src = set()
    for o in trip_orders:
        for s in (o.get("_pickup_sources") or []):
            su = str(s or "").strip().upper()
            if su in ("JIJEL_CASINO", "ETS_KENIOUA") and su not in seen_src:
                seen_src.add(su)
                trip_pickup_sources.append(su)
    pickup_surcharge_da = 0
    pickup_notes: List[str] = []
    if trip_pickup_sources:
        pickup_surcharge_da, pickup_notes = compute_pickup_surcharges(
            c_key, trip_pickup_sources, default_driver_cost
        )
        if pickup_surcharge_da:
            default_driver_cost += pickup_surcharge_da
        if pickup_notes:
            driver_formula = f"{driver_formula} | " + " + ".join(pickup_notes)

    return {
        "corridor_key": c_key,
        "corridor_label": c_info["label"],
        "color": c_info["color"],
        "bg": c_info["bg"],
        "border": c_info["border"],
        "orders": trip_orders,
        "unique_stops": unique_stops,
        "used_pts": used_pts,
        "capacity_pts": cap,
        "fill_pct": fill_pct,
        "est_duration_min": est_duration_min,
        "cod_total": cod_total,
        "has_urgent": has_urgent,
        "has_topup": has_topup,
        "client_paid_count": client_paid_count,
        "store_paid_count": store_paid_count,
        "default_driver_cost": default_driver_cost,
        "default_client_fee": default_client_fee,
        "driver_formula": driver_formula,
        "extra_stops": extra_stops,
        "max_stop_driver": max_stop_driver,
        "pickup_sources": trip_pickup_sources,
        "pickup_surcharge_da": pickup_surcharge_da,
        "pickup_notes": pickup_notes,
        "employee_car_eligible": (len(trip_orders) == 1 and can_fit_employee_car(trip_orders[0])),
    }


def build_harbin_routes(
    orders: List[Dict[str, Any]],
    truck_capacity_pts: float = DEFAULT_HARBIN_CAPACITY_PTS,
    max_drivers: int = DEFAULT_DRIVER_COUNT,
) -> Dict[str, Any]:
    """
    Build up to `max_drivers` optimized Harbin routes departing from Taher Centre Ville.
    Applies neighborhood ordering, LIFO load sequencing, and automatic LOCAL_TAHER Top-Up.
    """
    cap = max(2.0, float(truck_capacity_pts or DEFAULT_HARBIN_CAPACITY_PTS))
    ready = [o for o in (orders or []) if is_order_ready_for_routing(o)]

    ext_sources_map = _fetch_external_sources_map([int(o["Order_ID"]) for o in ready if o.get("Order_ID")])

    buckets: Dict[str, List[Dict[str, Any]]] = {}
    for o in ready:
        c_key, d_rank, z_lbl = classify_order_location(o)
        o_meta = dict(o)
        o_meta["_corridor_key"] = c_key
        o_meta["_dist_rank"] = d_rank
        o_meta["_zone_label"] = z_lbl
        o_meta["_vol_pts"] = estimate_order_points(o)
        o_meta["_prio"] = _order_priority_tuple(o)
        o_meta["_is_topup"] = False
        if not o_meta.get("_pickup_sources"):
            o_meta["_pickup_sources"] = ext_sources_map.get(int(o.get("Order_ID") or 0), [])
        buckets.setdefault(c_key, []).append(o_meta)

    # Merge EAST_CHEKFA stops into SE_ELMILIA when both exist on the same eastern RN43 axis
    if buckets.get("SE_ELMILIA") and buckets.get("EAST_CHEKFA"):
        for east_item in buckets.pop("EAST_CHEKFA"):
            # Preserve exact west->east order before SE_ELMILIA (ranks 1..6)
            east_item["_dist_rank"] = int(east_item.get("_dist_rank") or 0) - 20
            buckets["SE_ELMILIA"].append(east_item)

    routes: List[Dict[str, Any]] = []
    overflow: List[Dict[str, Any]] = []

    # Sort non-local corridors first by highest priority then size; local Taher last so it can top up outgoing Harbins
    corridor_scores = []
    for c_key, items in buckets.items():
        items.sort(key=lambda x: x["_prio"])
        if c_key == "LOCAL_TAHER":
            continue
        best_prio = items[0]["_prio"][0]
        corridor_scores.append((best_prio, -len(items), c_key))
    corridor_scores.sort()

    local_pool = list(buckets.get("LOCAL_TAHER", []))

    for _, _, c_key in corridor_scores:
        remaining = list(buckets[c_key])
        while remaining:
            trip_orders: List[Dict[str, Any]] = []
            used_pts = 0.0
            skipped: List[Dict[str, Any]] = []
            for item in remaining:
                pts = float(item["_vol_pts"])
                if not trip_orders or used_pts + pts <= cap + 0.001:
                    trip_orders.append(item)
                    used_pts = round(used_pts + pts, 1)
                else:
                    skipped.append(item)
            remaining = skipped

            if len(routes) >= max(1, int(max_drivers)):
                overflow.extend(trip_orders)
                continue

            # Automatic Top-Up (تكملة الهاربين) from LOCAL_TAHER ONLY for non-urgent trips.
            # NEVER pull uphill/non-coastal stops (e.g. Dekkara, Bouachir, _dist_rank > 0) into coastal routes!
            is_coastal_corridor = c_key in ("SE_ELMILIA", "WEST_JIJEL", "EAST_CHEKFA")
            trip_has_urgent = any("[URGENT]" in str(x.get("Delivery_Notes") or "") for x in trip_orders)
            if not trip_has_urgent:
                still_local: List[Dict[str, Any]] = []
                for loc_item in local_pool:
                    pts = float(loc_item["_vol_pts"])
                    loc_addr_low = str(loc_item.get("Delivery_Address") or "").lower()
                    is_uphill_local = (
                        int(loc_item.get("_dist_rank") or 0) > 0
                        or any(k in loc_addr_low for k in ("dekkara", "dekara", "دكارة", "bouachir", "بوعشير"))
                    )
                    if is_coastal_corridor and is_uphill_local:
                        still_local.append(loc_item)
                        continue
                    if used_pts + pts <= cap + 0.001:
                        loc_copy = dict(loc_item)
                        loc_copy["_is_topup"] = True
                        loc_copy["_dist_rank"] = 0
                        trip_orders.append(loc_copy)
                        used_pts = round(used_pts + pts, 1)
                    else:
                        still_local.append(loc_item)
                local_pool = still_local

            routes.append(_finalize_trip(c_key, trip_orders, cap))

    # Any remaining LOCAL_TAHER orders get their own local Harbin trip(s)
    while local_pool:
        trip_orders = []
        used_pts = 0.0
        skipped = []
        for item in local_pool:
            pts = float(item["_vol_pts"])
            if not trip_orders or used_pts + pts <= cap + 0.001:
                trip_orders.append(item)
                used_pts = round(used_pts + pts, 1)
            else:
                skipped.append(item)
        local_pool = skipped
        if len(routes) >= max(1, int(max_drivers)):
            overflow.extend(trip_orders)
            continue
        routes.append(_finalize_trip("LOCAL_TAHER", trip_orders, cap))

    return {
        "depot": BRANCH_LOCATIONS["TAHER"],
        "routes": routes,
        "unassigned_orders": overflow,
        "total_ready": len(ready),
    }
