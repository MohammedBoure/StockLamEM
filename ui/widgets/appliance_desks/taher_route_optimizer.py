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

from .taher_route_data import (
    BASE_DA_PER_KM,
    BASE_LAUNCH_FEE_DA,
    COMMUNE_DOOR_SCOPED,
    COMMUNE_KEYS,
    COMMUNE_TIER_OVERRIDES,
    MIN_DOOR_TARIFF_DA,
    NEIGHBORHOOD_DOOR_RULES,
    ZONE_TARIFFS,
)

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


def _classify_addr_text(raw_addr: str) -> Optional[Tuple[str, int, str]]:
    """Classify a single address string into (corridor_key, rank, zone_label), or None if unmatched."""
    addr = str(raw_addr or "").strip().lower()
    if not addr:
        return None

    # Check exact commune match first to prevent neighborhood keyword collisions
    # (e.g. "Larbaa" inside Ouled Rabah, "Boutaleb" inside Djimla, "Beni Ahmed" inside Jijel).
    commune = _detect_commune(addr)
    if commune:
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
    return None


def classify_order_location(order: Dict[str, Any]) -> Tuple[str, int, str]:
    """Return (corridor_key, distance_rank_from_taher, zone_label) for an order.

    STRICT PRIORITY: the bon's actual `Delivery_Address` ALWAYS wins over the
    client's saved home profile (`Client_Address` / `Client_City`). We NEVER
    concatenate them, so a client living in Djimla ordering to Jijel is
    correctly routed to WEST_JIJEL instead of SW_KAOUS.
    """
    d_addr = str(order.get("Delivery_Address") or "").strip()
    c_addr = str(order.get("Client_Address") or "").strip()
    c_city = str(order.get("Client_City") or "").strip()

    for candidate in (d_addr, c_addr, c_city):
        hit = _classify_addr_text(candidate)
        if hit is not None:
            return hit

    if not (d_addr or c_addr or c_city):
        return ("LOCAL_TAHER", 0, "الطاهير وسط المدينة")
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


def _extract_scheduled_date(order: Dict[str, Any]) -> Optional[date]:
    """Return the order's scheduled delivery date from Delivery_Requested_At or Delivery_Notes."""
    import re as _re_dt

    d_req = str(order.get("Delivery_Requested_At") or "").strip()
    if len(d_req) >= 10 and d_req[4] == "-" and d_req[7] == "-":
        try:
            return date.fromisoformat(d_req[:10])
        except Exception:
            pass
    notes = str(order.get("Delivery_Notes") or "")
    m = _re_dt.search(r"\b(20\d{2}-\d{2}-\d{2})\b", notes)
    if m:
        try:
            return date.fromisoformat(m.group(1))
        except Exception:
            pass
    return None


def is_order_ready_for_routing(
    order: Dict[str, Any],
    target_date: Optional[date] = None,
) -> bool:
    """Only pending WITH_DELIVERY orders due on or before `target_date` (default: today).

    Orders waiting on ON_CALL / MONTER_MAGASIN, or scheduled for a future date
    (without [URGENT] or [CLIENT_APPELÉ]), are EXCLUDED from today's routes.
    """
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
    if "[URGENT]" not in notes and "[CLIENT_APPELÉ]" not in notes:
        sched_dt = _extract_scheduled_date(order)
        if sched_dt is not None and sched_dt > (target_date or date.today()):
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

    # Automatic zone-based driver payout: farthest stop course + 300 DA per extra stop (200 DA en-route)
    stop_driver_rates: Dict[str, int] = {}
    client_fees_total = 0
    for o in trip_orders:
        # Strict priority: use Delivery_Address alone when present so saved profile address never skews pricing
        _o_addr = (
            str(o.get("Delivery_Address") or "").strip()
            or str(o.get("Client_Address") or "").strip()
            or str(o.get("Client_City") or "").strip()
        )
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
        # along a distant route (>= 1500 DA), pays the symbolic 200 DA unloading fee instead of EXTRA_STOP_BONUS_DA.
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
    target_date: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Build up to `max_drivers` optimized Harbin routes departing from Taher Centre Ville.
    Applies neighborhood ordering, LIFO load sequencing, future-date exclusion, and automatic LOCAL_TAHER Top-Up.
    """
    cap = max(2.0, float(truck_capacity_pts or DEFAULT_HARBIN_CAPACITY_PTS))
    eff_date = target_date or date.today()
    ready = [o for o in (orders or []) if is_order_ready_for_routing(o, target_date=eff_date)]
    scheduled_later = [
        o for o in (orders or [])
        if str(o.get("Delivery_Mode") or "").upper() == "WITH_DELIVERY"
        and not bool(o.get("Is_Completed"))
        and str(o.get("Status") or "").upper() not in ("COMPLETED", "DISPATCHED_PENDING_COD", "CANCELLED")
        and _extract_scheduled_date(o) is not None
        and _extract_scheduled_date(o) > eff_date
        and "[URGENT]" not in str(o.get("Delivery_Notes") or "")
        and "[CLIENT_APPELÉ]" not in str(o.get("Delivery_Notes") or "")
    ]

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
            east_item["_dist_rank"] = 0  # Delivered before El Ancer / El Milia on RN43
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

            # Automatic Top-Up (تكملة الهاربين) from LOCAL_TAHER ONLY for non-urgent trips
            trip_has_urgent = any("[URGENT]" in str(x.get("Delivery_Notes") or "") for x in trip_orders)
            if not trip_has_urgent:
                still_local: List[Dict[str, Any]] = []
                for loc_item in local_pool:
                    pts = float(loc_item["_vol_pts"])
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
        "scheduled_later": scheduled_later,
        "total_ready": len(ready),
    }
