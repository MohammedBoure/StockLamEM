# -*- coding: utf-8 -*-
"""GPS Geofence verification for Wilaya de Jijel communes (anti-fraud check).

Compares a driver's live phone GPS coordinates against the expected delivery
commune center so Admin can immediately spot when a delivery claims a distant
commune (e.g. Chahna) while the driver is actually in Taher.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

# (commune_ar, lat, lng, radius_km, keywords[])
JIJEL_COMMUNE_COORDS: List[Tuple[str, float, float, float, List[str]]] = [
    ("الطاهير", 36.7717, 5.8992, 6.0, ["taher", "الطاهير", "طاهر", "bazoul", "بازول", "dekkara", "دكارة", "tassift", "تاسيفت", "tleta", "الثلاثة", "beni metrane", "بني متران", "bouachir", "بوعشير"]),
    ("الأمير عبد القادر", 36.7878, 5.8475, 5.5, ["emir abdelkader", "الأمير عبد القادر", "الأمير", "tassoust", "تاسوست"]),
    ("جيجل", 36.8206, 5.7667, 7.0, ["jijel", "جيجل"]),
    ("العوانة", 36.7753, 5.6050, 7.0, ["el aouana", "العوانة", "kissir", "كيسير", "aftis", "أفتيس"]),
    ("زيامة منصورية", 36.6667, 5.4833, 9.0, ["ziama", "زيامة", "mansouriah", "منصورية", "taza", "تاذة"]),
    ("إيراقن سويسي", 36.5789, 5.5706, 9.0, ["erraguene", "إيراقن"]),
    ("سلمى بن زيادة", 36.6333, 5.6333, 8.0, ["selma", "سلمى"]),
    ("الشقفة", 36.7667, 5.9667, 6.5, ["chekfa", "الشقفة", "djimmar", "جيمار", "jnah", "الجناح"]),
    ("القنار نشفي", 36.7833, 6.0167, 6.0, ["el kennar", "القنار", "nouchfi", "نشفي"]),
    ("برج الطهر", 36.7167, 6.0333, 6.5, ["bordj tahar", "برج الطهر"]),
    ("سيدي عبد العزيز", 36.8167, 6.0833, 6.5, ["sidi abdelaziz", "سيدي عبد العزيز"]),
    ("وجانة", 36.7208, 5.9136, 6.0, ["oudjana", "وجانة"]),
    ("الشحنة", 36.6850, 5.9500, 7.0, ["chahna", "الشحنة", "el kalaa", "القلعة", "khoula", "خولة"]),
    ("قاوس", 36.7333, 5.7917, 6.5, ["kaous", "قاوس"]),
    ("تاكسنة", 36.6667, 5.7833, 7.5, ["texenna", "تاكسنة"]),
    ("جيملة", 36.5833, 5.8333, 8.0, ["djimla", "جيملة"]),
    ("بودريعة بن ياجيس", 36.5500, 5.7667, 8.5, ["boudriaa", "بودريعة", "beni yadjis", "بني ياجيس"]),
    ("بوسيف أولاد عسكر", 36.6667, 6.0500, 8.0, ["boucif", "بوسيف", "ouled askeur", "أولاد عسكر"]),
    ("خيري واد عجول", 36.7833, 6.1333, 7.0, ["kheiri", "kheïri", "خيري", "oued adjoul", "واد عجول"]),
    ("الجمعة بني حبيبي", 36.7333, 6.1333, 7.5, ["djemaa beni habibi", "beni habibi", "الجمعة بني حبيبي", "بني حبيبي"]),
    ("بوراوي بلهادف", 36.6900, 6.1100, 7.0, ["bouraoui", "بوراوي"]),
    ("العنصر", 36.8167, 6.1833, 7.5, ["el ancer", "العنصر"]),
    ("السطارة", 36.7167, 6.3167, 8.0, ["settara", "السطارة"]),
    ("غبالة", 36.6500, 6.3500, 8.5, ["ghebala", "غبالة"]),
    ("أولاد يحيى خدروش", 36.6667, 6.2333, 8.5, ["ouled yahia", "أولاد يحيى"]),
    ("الميلية", 36.7500, 6.2667, 8.0, ["el milia", "الميلية"]),
    ("سيدي معروف", 36.6500, 6.3000, 8.5, ["sidi maarouf", "سيدي معروف"]),
    ("أولاد رابح", 36.6167, 6.3167, 8.5, ["ouled rabah", "أولاد رابح"]),
]


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, a)))


def nearest_commune(lat: float, lng: float) -> Tuple[str, float]:
    best_name = ""
    best_d = 9999.0
    for name, c_lat, c_lng, _rad, _kws in JIJEL_COMMUNE_COORDS:
        d = haversine_km(lat, lng, c_lat, c_lng)
        if d < best_d:
            best_d = d
            best_name = name
    return best_name, round(best_d, 1)


def find_expected_commune(address_text: str) -> Optional[Tuple[str, float, float, float]]:
    low = str(address_text or "").strip().lower()
    if not low:
        return None
    best_len = 0
    best_match = None
    for name, c_lat, c_lng, rad, kws in JIJEL_COMMUNE_COORDS:
        for kw in kws:
            kl = kw.lower()
            if kl in low and len(kl) > best_len:
                best_len = len(kl)
                best_match = (name, c_lat, c_lng, rad)
    return best_match


def verify_driver_gps_for_zone(
    lat: Optional[float],
    lng: Optional[float],
    address_or_zone: str,
) -> Dict[str, Any]:
    """Verify whether (lat, lng) lies within the claimed commune/zone geofence."""
    if lat is None or lng is None:
        return {
            "gps_ok": None,
            "gps_expected_commune": None,
            "gps_detected_commune": None,
            "gps_distance_km": None,
            "gps_warning": None,
        }
    det_name, det_dist = nearest_commune(float(lat), float(lng))
    exp = find_expected_commune(address_or_zone)
    if not exp:
        return {
            "gps_ok": None,
            "gps_expected_commune": None,
            "gps_detected_commune": det_name,
            "gps_distance_km": det_dist,
            "gps_warning": None,
        }
    exp_name, e_lat, e_lng, e_rad = exp
    dist_km = round(haversine_km(float(lat), float(lng), e_lat, e_lng), 1)
    ok = dist_km <= e_rad
    warning = (
        None
        if ok
        else f"⚠️ السائق خارج منطقة {exp_name} ({dist_km} كم بعيدًا — أقرب بلدية له: {det_name})"
    )
    return {
        "gps_ok": ok,
        "gps_expected_commune": exp_name,
        "gps_detected_commune": det_name,
        "gps_distance_km": dist_km,
        "gps_warning": warning,
    }
