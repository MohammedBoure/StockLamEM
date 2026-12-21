# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/taher_route_optimizer.py
===================================================
Practical delivery route clustering & Harbin mini-truck bin-packing optimizer
centered on **Taher Centre Ville (الطاهير — وسط المدينة)**, Wilaya de Jijel (18).

- Places **Djimmar / جيمار** inside the **Chekfa (الشقفة)** eastern axis.
- Groups ready pending delivery orders into coherent road corridors.
- Estimates appliance volume points (no schema change required).
- Respects Harbin truck capacity (default: 8 points) and up to 3 drivers.
- Orders stops nearest-to-farthest from Taher and returns LIFO loading order
  (farthest stop loaded FIRST at the back of the truck).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Tuple


DEFAULT_HARBIN_CAPACITY_PTS = 8.0
DEFAULT_DRIVER_COUNT = 3


# Each corridor: key -> {label, color, stops: [(rank_from_taher, [keywords...])]}
CORRIDORS: Dict[str, Dict[str, Any]] = {
    "LOCAL_TAHER": {
        "label": "الطاهير (محلي)",
        "color": "#0F766E",
        "bg": "#CCFBF1",
        "border": "#5EEAD4",
        "stops": [
            (0, ["taher", "الطاهير", "طاهر", "centre ville taher", "بوزعرورة", "bouzaraa", "تاسوست"]),
        ],
    },
    "WEST_JIJEL": {
        "label": "الغرب (الأمير عبد القادر ← تاسوست ← جيجل)",
        "color": "#1D4ED8",
        "bg": "#DBEAFE",
        "border": "#93C5FD",
        "stops": [
            (1, ["emir abdelkader", "الأمير عبد القادر", "تاسوست", "tassoust"]),
            (2, ["jijel", "جيجل", "40 hectares", "40 هكتار", "300 log", "1000 log", "موسى", "moussa", "5 juillet", "5 جويلية", "mezghitane", "مزغيطان", "camp chevalier", "كامب شوفاليي", "el akabi", "العقيبة", "haddada", "الحدادة", "kantra", "قنطرة", "rabta", "الرابطة"]),
            (3, ["el aouana", "العوانة", "kissir", "كيسير", "aftis", "أفتيس"]),
            (4, ["ziama", "زيامة", "mansouriah", "منصورية", "taza", "تاذة"]),
            (5, ["erraguene", "إيراقن", "selma", "سلمى"]),
        ],
    },
    "SW_KAOUS": {
        "label": "الجنوب الغربي (قاوس ← تاكسنة)",
        "color": "#6D28D9",
        "bg": "#EDE9FE",
        "border": "#C4B5FD",
        "stops": [
            (1, ["kaous", "قاوس", "beni saber", "بني صابر", "beni ahmed", "بني أحمد"]),
            (2, ["texenna", "تاكسنة"]),
            (3, ["djimla", "جيملة"]),
            (4, ["boudriaa", "بودريعة", "beni yadjis", "بني ياجيس"]),
        ],
    },
    "EAST_CHEKFA": {
        "label": "الشرق (الشقفة / جيمار ← القنار ← سيدي عبد العزيز)",
        "color": "#B45309",
        "bg": "#FEF3C7",
        "border": "#FCD34D",
        "stops": [
            (1, ["chekfa", "الشقفة", "شقفة", "djimmar", "djimar", "جيمار", "حي جيمار"]),
            (2, ["kennar", "القنار", "nouchfi", "نوشفي", "bordj t'har", "برج الطهر", "bouraoui", "بوراوي"]),
            (3, ["sidi abdelaziz", "سيدي عبد العزيز"]),
            (4, ["kheiri", "خيري", "oued adjoul", "واد عجول"]),
        ],
    },
    "SE_ELMILIA": {
        "label": "الجنوب الشرقي (وجانة ← العنصر ← الميلية)",
        "color": "#BE123C",
        "bg": "#FFE4E6",
        "border": "#FDA4AF",
        "stops": [
            (1, ["oudjana", "وجانة", "chahna", "الشحنة"]),
            (2, ["el ancer", "العنصر", "settara", "السطارة"]),
            (3, ["el milia", "الميلية", "ouled yahia", "أولاد يحيى"]),
            (4, ["sidi maarouf", "سيدي معروف", "ouled rabah", "أولاد رابح"]),
        ],
    },
}


def classify_order_corridor(order: Dict[str, Any]) -> Tuple[str, int]:
    """Return (corridor_key, distance_rank_from_taher) for an order."""
    addr = " ".join([
        str(order.get("Delivery_Address") or ""),
        str(order.get("Client_Address") or ""),
        str(order.get("Client_City") or ""),
    ]).strip().lower()

    if not addr:
        return ("LOCAL_TAHER", 0)

    # Check Djimmar / Chekfa / Kaous / West / SE first before generic Taher match
    check_order = ("EAST_CHEKFA", "SW_KAOUS", "SE_ELMILIA", "WEST_JIJEL", "LOCAL_TAHER")
    for key in check_order:
        for rank, keywords in CORRIDORS[key]["stops"]:
            for kw in keywords:
                if kw.lower() in addr:
                    return (key, int(rank))

    return ("LOCAL_TAHER", 99)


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


def build_harbin_routes(
    orders: List[Dict[str, Any]],
    truck_capacity_pts: float = DEFAULT_HARBIN_CAPACITY_PTS,
    max_drivers: int = DEFAULT_DRIVER_COUNT,
) -> Dict[str, Any]:
    """
    Build up to `max_drivers` optimized Harbin routes departing from Taher Centre Ville.

    Returns dict with:
      - routes: list of route dicts sorted by urgency & stop count
      - unassigned_orders: orders that couldn't fit in the current `max_drivers` wave
      - depot: "الطاهير — وسط المدينة"
    """
    cap = max(2.0, float(truck_capacity_pts or DEFAULT_HARBIN_CAPACITY_PTS))
    ready = [o for o in (orders or []) if is_order_ready_for_routing(o)]

    # Bucket ready orders by road corridor
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    for o in ready:
        c_key, d_rank = classify_order_corridor(o)
        o_meta = dict(o)
        o_meta["_corridor_key"] = c_key
        o_meta["_dist_rank"] = d_rank
        o_meta["_vol_pts"] = estimate_order_points(o)
        o_meta["_prio"] = _order_priority_tuple(o)
        buckets.setdefault(c_key, []).append(o_meta)

    # Sort corridors by highest priority order first, then largest order count
    corridor_scores = []
    for c_key, items in buckets.items():
        items.sort(key=lambda x: x["_prio"])
        best_prio = items[0]["_prio"][0]
        corridor_scores.append((best_prio, -len(items), c_key))
    corridor_scores.sort()

    routes: List[Dict[str, Any]] = []
    overflow: List[Dict[str, Any]] = []

    for _, _, c_key in corridor_scores:
        items = buckets[c_key]
        c_info = CORRIDORS.get(c_key, CORRIDORS["LOCAL_TAHER"])
        # Pack items into Harbin trips (best-fit greedy in priority order)
        remaining = list(items)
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

            # Delivery order: nearest to Taher first; LIFO loading order is the reverse
            trip_orders.sort(key=lambda x: (x["_dist_rank"], x["_prio"]))
            cod_total = 0.0
            has_urgent = False
            for idx, item in enumerate(trip_orders, start=1):
                item["_stop_seq"] = idx
                item["_load_seq"] = len(trip_orders) - idx + 1  # LIFO: farthest loaded #1
                if "[URGENT]" in str(item.get("Delivery_Notes") or ""):
                    has_urgent = True
                b_type = str(item.get("Bond_Type") or "").upper()
                if b_type == "BON_LIVRAISON":
                    tot_ttc = float(item.get("Total_Amount_TTC") or 0.0)
                    paid = float(item.get("Amount_Paid_Total") or item.get("Deposit_Paid") or 0.0)
                    cod_total += max(0.0, tot_ttc - paid)

            fill_pct = min(100, int(round((used_pts / cap) * 100)))
            routes.append({
                "corridor_key": c_key,
                "corridor_label": c_info["label"],
                "color": c_info["color"],
                "bg": c_info["bg"],
                "border": c_info["border"],
                "orders": trip_orders,
                "used_pts": used_pts,
                "capacity_pts": cap,
                "fill_pct": fill_pct,
                "cod_total": cod_total,
                "has_urgent": has_urgent,
            })

    return {
        "depot": "الطاهير — وسط المدينة",
        "routes": routes,
        "unassigned_orders": overflow,
        "total_ready": len(ready),
    }
