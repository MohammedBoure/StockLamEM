# -*- coding: utf-8 -*-
"""
api/customer_delivery_portal.py
===============================
Secure, bilingual (AR/FR) tap-friendly Customer QR Delivery Tracking &
Confirmation Web Portal mounted on StockLam's existing LAN HTTP server (8787).

Designed for zero-friction mobile use: customers tap big icon buttons for
Commune -> Neighborhood (Quartier) -> Delivery Time Slot (or Urgent NOW)
without having to type their address.

Security:
- Access is gated by an HMAC-SHA256 signed per-order token (no sequential IDs).
- Confirming/modifying delivery requires matching the last 4 digits of the
  client's stored phone number (when a phone number exists on file).
"""

from __future__ import annotations

import ast
import base64
import hashlib
import hmac
import html
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_DEFAULT_SECRET = "stocklam-jijel-delivery-portal-v1"
_JIJEL_CACHE: Optional[Dict[str, List[str]]] = None

# 6 most popular communes shown upfront as big icon tap-cards
_FEATURED_COMMUNE_KEYS = [
    "Taher (الطاهير)",
    "Chekfa (الشقفة)",
    "Kaous (قاوس)",
    "Jijel (جيجل)",
    "Emir Abdelkader (الأمير عبد القادر)",
    "El Milia (الميلية)",
]


def _load_jijel_communes() -> Dict[str, List[str]]:
    """Load all 28 Jijel communes & neighborhoods via AST (no Qt dependency)."""
    global _JIJEL_CACHE
    if _JIJEL_CACHE is not None:
        return _JIJEL_CACHE

    fallback: Dict[str, List[str]] = {
        "Taher (الطاهير)": ["Centre Ville (وسط المدينة)", "Bazoul (بازول)", "Nouvelle Ville Tassift (المدينة الجديدة تاسيفت)"],
        "Chekfa (الشقفة)": ["Djimmar (جيمار)", "Centre Ville (وسط المدينة)", "Amazit (أمازيت)"],
        "Kaous (قاوس)": ["Centre Ville (وسط المدينة)", "Beni Ahmed (بني أحمد)", "Beni Saber (بني صابر)"],
        "Jijel (جيجل)": ["Centre Ville (وسط المدينة)", "Cité Moussa (حي موسى)", "El Kantara (القنطرة)"],
        "Emir Abdelkader (الأمير عبد القادر)": ["Tassoust (تاسوست)", "Centre Ville (وسط المدينة)", "El Achouat (الأشواط)"],
        "El Milia (الميلية)": ["Centre Ville (وسط المدينة)", "Bellara (بلارة)", "Tanafdour (تانفدور)"],
    }

    try:
        loc_path = Path(__file__).resolve().parent.parent / "ui" / "widgets" / "appliance_desks" / "jijel_locations.py"
        if loc_path.exists():
            src = loc_path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            for node in tree.body:
                if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "JIJEL_COMMUNES_MAP":
                    data = ast.literal_eval(node.value)
                    if isinstance(data, dict) and data:
                        cleaned: Dict[str, List[str]] = {}
                        for k, v in data.items():
                            items = [str(x) for x in (v or [])]
                            if "Chekfa" in str(k) and not any("جيمار" in q or "Djim" in q for q in items):
                                items.insert(0, "Djimmar (جيمار)")
                            cleaned[str(k)] = items
                        _JIJEL_CACHE = cleaned
                        return cleaned
    except Exception:
        pass

    _JIJEL_CACHE = fallback
    return fallback


# Single-source reference tariff rules: (keywords_list, scheduled_grouped_fee_da, urgent_solo_course_da)
# Synced with real Jijel market rates (Taher -> Jijel = 1000 DA, Dekkara = 700 DA, El Milia = 3000 DA)
_TARIFF_RULES: List[Tuple[List[str], int, int]] = [
    (["dekkara", "dekara", "دكارة", "دكارة الفوق", "الدكارة"], 600, 700),
    (["el milia", "الميلية", "ouled yahia", "أولاد يحيى"], 1500, 3000),
    (["sidi maarouf", "سيدي معروف", "ouled rabah", "أولاد رابح"], 1800, 3500),
    (["el ancer", "العنصر", "settara", "السطارة"], 1300, 2200),
    (["erraguene", "إيراقن", "selma", "سلمى"], 1600, 2800),
    (["ziama", "زيامة", "mansouriah", "منصورية", "taza", "تاذة"], 1600, 3000),
    (["djimla", "جيملة", "boudriaa", "بودريعة", "beni yadjis", "بني ياجيس"], 1200, 1800),
    (["el aouana", "العوانة", "kissir", "كيسير", "aftis", "أفتيس"], 1200, 1500),
    (["sidi abdelaziz", "سيدي عبد العزيز", "kheiri", "خيري", "oued adjoul", "واد عجول"], 1000, 1200),
    (["chahna", "الشحنة"], 1000, 1500),
    (["oudjana", "وجانة"], 900, 1200),
    (["texenna", "تاكسنة"], 900, 1300),
    (["kennar", "القنار", "nouchfi", "نوشفي", "bordj t'har", "برج الطهر", "bouraoui", "بوراوي"], 800, 1200),
    (["djimmar", "djimar", "جيمار", "chekfa", "الشقفة", "شقفة"], 700, 900),
    (["kaous", "قاوس", "beni saber", "بني صابر", "beni ahmed", "بني أحمد"], 700, 900),
    (["jijel", "جيجل", "moussa", "موسى", "5 juillet", "5 جويلية", "kantara", "القنطرة", "kotama", "كتامة", "mezghitane", "مزغيطان", "haddada", "الحدادة", "ouled aissa", "أولاد عيسى"], 1000, 1000),
    (["tassoust", "تاسوست"], 600, 700),
    (["emir abdelkader", "الأمير عبد القادر", "الأمير"], 600, 700),
    (["taher", "الطاهير", "طاهر", "bazoul", "بازول", "tassift", "تاسيفت"], 400, 400),
]


def _neighborhood_surcharge(address: str, is_urgent: bool = False) -> int:
    """Return 3-tier surcharge: Centre Ville=0, near suburb=+100, far village/hill=+200 (+300 urgent)."""
    t = str(address or "").lower()
    if any(
        k in t
        for k in (
            "dekkara", "dekara", "دكارة",
            "legrift", "لغريفت",
            "menara", "المنارة",
            "boukhennous", "بوخنوس",
            "ouled yahia", "أولاد يحيى",
            "tanfedour", "تانفدور",
            "taza", "تاذة",
            "boublatene", "بوبلاطن",
            "settara", "السطارة",
            "boughdir", "بوغدير",
        )
    ):
        return 300 if is_urgent else 200
    if any(k in t for k in ("centre ville", "وسط المدينة", "centre-ville")):
        return 0
    return 100


def _estimate_delivery_tariff(address: str, is_urgent: bool = False) -> Tuple[int, int]:
    """Return (scheduled_fee_da, urgent_solo_fee_da) for any Jijel address + neighborhood surcharge."""
    txt = str(address or "").lower()
    for kws, sched_fee, urg_fee in _TARIFF_RULES:
        if any(kw.lower() in txt for kw in kws):
            # Dekkara already includes its hill tariff directly
            if any(k in txt for k in ("dekkara", "dekara", "دكارة")):
                return (sched_fee, urg_fee)
            return (
                sched_fee + _neighborhood_surcharge(txt, False),
                urg_fee + _neighborhood_surcharge(txt, True),
            )
    return (700, 1000)


def _short_ar_label(full_label: str) -> str:
    """Extract clean Arabic label from 'French (العربية)' strings for friendly buttons."""
    m = re.search(r"\(([^)]+)\)", str(full_label or ""))
    return m.group(1).strip() if m else str(full_label or "").strip()


def _portal_secret() -> bytes:
    return str(os.getenv("DELIVERY_PORTAL_SECRET") or _DEFAULT_SECRET).encode("utf-8")


def get_order_qr_version(delivery_notes: str) -> int:
    """Return the active QR version for an order from Delivery_Notes (default 1)."""
    matches = re.findall(r"\[QR_VER:(\d+)\]", str(delivery_notes or ""))
    if not matches:
        return 1
    try:
        return max(1, max(int(m) for m in matches))
    except Exception:
        return 1


def make_order_token(order_id: int, order_number: str = "", version: int = 1) -> str:
    """Create a compact URL-safe HMAC-signed token for one order (versioned)."""
    ver = max(1, int(version or 1))
    base = f"{int(order_id)}:{str(order_number or '').strip()}"
    payload = base if ver == 1 else f"{base}:v{ver}"
    sig = hmac.new(_portal_secret(), payload.encode("utf-8"), hashlib.sha256).digest()[:12]
    raw = payload.encode("utf-8") + b"|" + sig
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def verify_order_token_with_version(token: str) -> Optional[Tuple[int, str, int]]:
    """Verify token and return (order_id, order_number, version) or None if invalid/tampered."""
    try:
        tok = str(token or "").strip()
        if not tok:
            return None
        pad = "=" * (-len(tok) % 4)
        raw = base64.urlsafe_b64decode(tok + pad)
        if b"|" not in raw:
            return None
        payload_bytes, sig = raw.rsplit(b"|", 1)
        expected = hmac.new(_portal_secret(), payload_bytes, hashlib.sha256).digest()[:12]
        if not hmac.compare_digest(sig, expected):
            return None
        decoded = payload_bytes.decode("utf-8")
        parts = decoded.split(":")
        oid = int(parts[0])
        ver = 1
        if len(parts) >= 3 and parts[-1].startswith("v") and parts[-1][1:].isdigit():
            ver = max(1, int(parts[-1][1:]))
            ord_num = ":".join(parts[1:-1])
        else:
            ord_num = ":".join(parts[1:])
        return (oid, ord_num, ver)
    except Exception:
        return None


def _digits_only(s: str) -> str:
    return "".join(ch for ch in str(s or "") if ch.isdigit())


def fetch_order_for_portal(data_manager: Any, order_id: int) -> Optional[Dict[str, Any]]:
    """Fetch order header + lines + computed paid total safely."""
    if not data_manager or not hasattr(data_manager, "db"):
        return None
    try:
        with data_manager.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT
                        o.Order_ID, o.Order_Number, o.Bond_Type, o.Status,
                        o.Order_Date, o.Total_Amount_TTC,
                        o.Delivery_Mode, o.Delivery_Cost_Payer,
                        o.Delivery_Schedule_Type, o.Delivery_Requested_At,
                        o.Delivery_Address, o.Delivery_Phone, o.Delivery_Notes,
                        c.Client_Name, c.Phone AS Client_Phone, c.Address AS Client_Address, c.City AS Client_City
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON c.Client_ID = o.Client_ID
                    WHERE o.Order_ID = %s
                    """,
                    (int(order_id),),
                )
                order = cur.fetchone()
                if not order:
                    return None
                cur.execute(
                    """
                    SELECT l.Quantity_Ordered, p.Product_Name
                    FROM Sales_Order_Lines_Theoretical l
                    LEFT JOIN Products_Master p ON p.Product_ID = l.Product_ID
                    WHERE l.Order_ID = %s
                    """,
                    (int(order_id),),
                )
                order["lines"] = cur.fetchall() or []
            finally:
                cur.close()
        paid_total = 0.0
        try:
            if hasattr(data_manager, "bonds") and hasattr(data_manager.bonds, "get_bon_payments"):
                res_p = data_manager.bonds.get_bon_payments(int(order_id))
                if isinstance(res_p, dict):
                    bon_d = res_p.get("bon") if isinstance(res_p.get("bon"), dict) else res_p
                    if bon_d.get("Total_Paid") is not None or bon_d.get("total_paid") is not None:
                        paid_total = float(bon_d.get("Total_Paid") or bon_d.get("total_paid") or 0.0)
                    else:
                        for p in (res_p.get("payments") or []):
                            if isinstance(p, dict):
                                paid_total += float(p.get("Amount_Paid") or p.get("Amount") or 0.0)
                elif isinstance(res_p, list):
                    for p in res_p:
                        if isinstance(p, dict):
                            paid_total += float(p.get("Amount_Paid") or p.get("Amount") or 0.0)
        except Exception:
            paid_total = 0.0
        order["Amount_Paid_Total"] = paid_total
        return order
    except Exception:
        return None


def _status_badge_info(order: Dict[str, Any]) -> Tuple[str, str, str, bool]:
    """Return (label_html, fg, bg, can_confirm)."""
    st = str(order.get("Status") or "").upper()
    btype = str(order.get("Bond_Type") or "").upper()
    notes = str(order.get("Delivery_Notes") or "")
    if st == "CANCELLED":
        return ("✕ ملغى / Annulé", "#B91C1C", "#FEE2E2", False)
    if st == "CONFIRMED_PENDING_PAYMENT":
        return ("⏳ بانتظار التأكيد والدفع في الصندوق / En attente Caisse", "#92400E", "#FEF3C7", False)
    if "[QR_REVOKED]" in notes:
        return ("🔒 تم إيقاف رابط هذا البون (بلاغ ضياع)", "#B91C1C", "#FEE2E2", False)
    if "[DÉLIVRÉ]" in notes:
        return ("✓ تم التسليم / Livré", "#047857", "#D1FAE5", False)
    # NOTE: Caisse stores Status='COMPLETED' on validated BON_VERSEMENT (V) orders waiting for client delivery call!
    if st == "COMPLETED" and btype != "BON_VERSEMENT":
        return ("🚚 خرج مع السائق / En livraison", "#1E40AF", "#DBEAFE", False)
    if "[URGENT]" in notes:
        if "[QR_CONFIRMED]" in notes:
            return ("🚨 مستعجل — تم التأكيد وقفله للأمان", "#B91C1C", "#FEE2E2", False)
        return ("🚨 مستعجل — قيد التجهيز", "#B91C1C", "#FEE2E2", True)
    if "[QR_CONFIRMED]" in notes:
        return ("✓ تم تأكيد التوصيل وقفله للأمان", "#047857", "#D1FAE5", False)
    if "[CLIENT_APPELÉ]" in notes:
        return ("✓ تم تأكيد التوصيل", "#047857", "#D1FAE5", True)
    return ("⏳ بانتظار تأكيد مكانك", "#92400E", "#FEF3C7", True)


def _fmt_int(val: float) -> str:
    return f"{int(round(float(val or 0))):,}".replace(",", " ")


def render_portal_html(order: Dict[str, Any], token: str) -> str:
    """Render ultra-simple, icon-guided AR/FR tap wizard for the customer."""
    ord_num = html.escape(str(order.get("Order_Number") or ""))
    cli_name = html.escape(str(order.get("Client_Name") or "الزبون"))
    addr_raw = str(
        order.get("Delivery_Address") or order.get("Client_Address") or order.get("Client_City") or ""
    ).strip()
    phone_raw = str(order.get("Delivery_Phone") or order.get("Client_Phone") or "").strip()
    phone_masked = html.escape(phone_raw[:-4] + "****" if len(phone_raw) >= 6 else phone_raw)
    has_phone = len(_digits_only(phone_raw)) >= 4

    tot_ttc = float(order.get("Total_Amount_TTC") or 0.0)
    paid = float(order.get("Amount_Paid_Total") or 0.0)
    rem = max(0.0, tot_ttc - paid)

    st_lbl, st_fg, st_bg, can_confirm = _status_badge_info(order)

    items_html = "".join(
        f"<div class='item'><span>📦 {html.escape(str(ln.get('Product_Name') or ''))}</span>"
        f"<b>×{int(ln.get('Quantity_Ordered') or 1)}</b></div>"
        for ln in (order.get("lines") or [])
    )

    communes_map = _load_jijel_communes()
    # Prepare clean JSON payload for instant tap-based selection (no page reload, no typing)
    js_communes = {
        key: {
            "ar": _short_ar_label(key),
            "quartiers": [{"full": q, "ar": _short_ar_label(q)} for q in qlist],
        }
        for key, qlist in communes_map.items()
    }
    featured_keys = [k for k in _FEATURED_COMMUNE_KEYS if k in js_communes]
    all_keys = sorted(js_communes.keys(), key=lambda k: js_communes[k]["ar"])

    today = date.today()
    tmr = today + timedelta(days=1)
    slot_cards = [
        (f"{today.isoformat()} 10:00:00", "🌅", "اليوم صباحاً", "08:00 – 12:00 • سعر مبرمج", False),
        (f"{today.isoformat()} 15:00:00", "🌇", "اليوم مساءً", "14:00 – 18:00 • سعر مبرمج", False),
        (f"{tmr.isoformat()} 10:00:00", "☀️", "غداً صباحاً", "08:00 – 12:00 • سعر مبرمج", False),
        (f"{tmr.isoformat()} 15:00:00", "🌆", "غداً مساءً", "14:00 – 18:00 • سعر مبرمج", False),
        ("", "🚨", "مستعجل — الآن!", "سعر الكورس الكامل (خاص)", True),
    ]
    slots_html = "".join(
        f"<button type='button' class='slot-btn {'urgent-slot' if is_urg else ''}' "
        f"data-slot='{html.escape(val)}' data-urgent='{'1' if is_urg else '0'}' "
        f"data-label='{html.escape(title)}'>"
        f"<span class='slot-ico'>{ico}</span>"
        f"<span class='slot-txt'><b>{html.escape(title)}</b><small>{html.escape(sub)}</small></span>"
        f"</button>"
        for val, ico, title, sub, is_urg in slot_cards
    )

    featured_btns_html = "".join(
        f"<button type='button' class='chip-btn commune-btn' data-key='{html.escape(k)}'>"
        f"<span>📍</span><b>{html.escape(js_communes[k]['ar'])}</b></button>"
        for k in featured_keys
    )
    other_keys = [k for k in all_keys if k not in featured_keys]
    other_btns_html = "".join(
        f"<button type='button' class='chip-btn commune-btn small-chip' data-key='{html.escape(k)}'>"
        f"<b>{html.escape(js_communes[k]['ar'])}</b></button>"
        for k in other_keys
    )

    phone_verify_block = (
        f"""
        <div class='step-card'>
          <div class='step-hdr'><span class='step-num'>1</span><b>تأكيد هويتك (رقمك المسجل)</b></div>
          <div class='hint'>أدخل آخر 4 أرقام من هاتفك المسجل ({phone_masked}) — لا يمكن تغيير الرقم من هذا الرابط لحمايتك</div>
          <input type='tel' id='phoneLast4' class='pin-input' maxlength='4' placeholder='• • • •' inputmode='numeric' required />
          <div class='lock-note'>🔒 لحمايتك: أي تغيير في رقم الهاتف يتم عند الكاشير فقط.</div>
        </div>
        """
        if has_phone
        else """
        <div class='step-card'>
          <div class='step-hdr'><span class='step-num'>1</span><b>حماية الطلب</b></div>
          <input type='hidden' id='phoneLast4' value='' />
          <div class='lock-note'>🔒 لا يمكن تغيير رقم الهاتف من هذا الرابط — سيتصل بك المحل على رقمك المسجل.</div>
        </div>
        """
    )

    form_html = (
        f"""
        <form id='confirmForm'>
          {phone_verify_block}

          <div class='step-card'>
            <div class='step-hdr'><span class='step-num'>2</span><b>اختر البلدية بالضغط</b></div>
            <div class='hint'>اضغط على اسم بلديتك — لا داعي للكتابة</div>
            <div class='chip-grid' id='featuredCommunes'>{featured_btns_html}</div>
            <button type='button' class='toggle-more' id='btnMoreCommunes'>🗺️ عرض باقي بلديات جيجل ({len(other_keys)})</button>
            <div class='chip-grid more-grid hidden' id='otherCommunes'>{other_btns_html}</div>
          </div>

          <div class='step-card hidden' id='quartierStep'>
            <div class='step-hdr'><span class='step-num'>3</span><b>اختر الحي أو المنطقة</b></div>
            <div class='hint' id='quartierHint'>اضغط على أقرب حي إليك</div>
            <div class='chip-grid' id='quartierGrid'></div>
            <button type='button' class='toggle-more' id='btnExtraNote'>✏️ أضف علامة أو توضيح (اختياري)</button>
            <input type='text' id='extraNote' class='hidden' placeholder='مثال: بجانب المسجد / العمارة رقم 3...' />
          </div>

          <div class='step-card'>
            <div class='step-hdr'><span class='step-num'>4</span><b>متى تريد أن تصلك؟</b></div>
            <div class='slot-grid' id='slotGrid'>{slots_html}</div>
            <button type='button' class='toggle-more' id='btnCustomDateTime'>📅 أو اختر يوماً وساعة محددة</button>
            <div id='customDtBox' class='hidden' style='margin-top:8px;display:grid;grid-template-columns:1fr 1fr;gap:8px;'>
              <div>
                <div style='font-size:11.5px;font-weight:700;color:#475569;margin-bottom:3px;'>اليوم المحدد</div>
                <input type='date' id='customDate' min='{today.isoformat()}' value='{tmr.isoformat()}' style='width:100%;padding:9px;border:1.5px solid #0D9488;border-radius:10px;background:#F0FDFA;font-size:14px;font-weight:700;' />
              </div>
              <div>
                <div style='font-size:11.5px;font-weight:700;color:#475569;margin-bottom:3px;'>الساعة المحددة</div>
                <select id='customHour' style='width:100%;padding:9px;border:1.5px solid #0D9488;border-radius:10px;background:#F0FDFA;font-size:14px;font-weight:700;'>
                  {"".join(f"<option value='{h:02d}:00:00' {'selected' if h==10 else ''}>{h:02d}:00</option>" for h in range(8, 21))}
                </select>
              </div>
            </div>
          </div>

          <div class='summary-strip' id='summaryStrip'>
            <span id='sumAddr'>📍 لم تختر المكان بعد</span>
            <span id='sumTime'>⏰ غداً صباحاً</span>
            <span id='sumPrice' class='sum-price'>🚚 اختر البلدية لمعرفة سعر التوصيل</span>
          </div>

          <button type='submit' id='submitBtn' class='submit-btn'>✅ تأكيد وطلب التوصيل</button>
          <div id='msg'></div>
        </form>

        <script>
        const COMMUNES = {json.dumps(js_communes, ensure_ascii=False)};
        const TARIFF_RULES = {json.dumps(_TARIFF_RULES, ensure_ascii=False)};
        const INITIAL_ADDR = {json.dumps(addr_raw, ensure_ascii=False)};
        const IS_MAGASIN_PAYER = {"true" if str(order.get("Delivery_Cost_Payer") or "").strip().upper() == "MAGASIN" else "false"};
        let selectedCommuneKey = "";
        let selectedQuartier = "";
        let selectedSlot = "{tmr.isoformat()} 10:00:00";
        let selectedSlotLabel = "غداً صباحاً";
        let selectedUrgent = false;

        const qStep = document.getElementById('quartierStep');
        const qGrid = document.getElementById('quartierGrid');
        const qHint = document.getElementById('quartierHint');
        const sumAddr = document.getElementById('sumAddr');
        const sumTime = document.getElementById('sumTime');
        const sumPrice = document.getElementById('sumPrice');
        const sumStrip = document.getElementById('summaryStrip');
        const extraNote = document.getElementById('extraNote');

        function calcSurcharge(addrText, isUrg) {{
          const t = String(addrText || "").toLowerCase();
          if (["dekkara","dekara","دكارة","لغريفت","المنارة","بوخنوس","أولاد يحيى","تانفدور","تاذة","بوبلاطن","السطارة","بوغدير"].some(k => t.includes(k))) {{
            return isUrg ? 300 : 200;
          }}
          if (["centre ville","وسط المدينة","centre-ville","centre","سنتر","وسط"].some(k => t.includes(k))) return 0;
          return 100;
        }}

        function calcTariff(addrText) {{
          const t = String(addrText || "").toLowerCase();
          for (const [kws, schedFee, urgFee] of TARIFF_RULES) {{
            if (kws.some(kw => t.includes(String(kw).toLowerCase()))) {{
              if (["dekkara","dekara","دكارة"].some(k => t.includes(k))) {{
                return [schedFee, urgFee];
              }}
              return [schedFee + calcSurcharge(t, false), urgFee + calcSurcharge(t, true)];
            }}
          }}
          return [700, 1000];
        }}

        function fmtDa(n) {{
          const num = String(Math.round(n)).replace(/\\B(?=(\\d{{3}})+(?!\\d))/g, " ");
          return '<bdi dir="ltr" style="direction:ltr;unicode-bidi:isolate;font-weight:900;white-space:nowrap;">' + num + ' دج</bdi>';
        }}

        function updateSummary() {{
          const extra = extraNote.value.trim();
          let activeAddr = "";
          if (selectedCommuneKey) {{
            const cAr = COMMUNES[selectedCommuneKey].ar;
            const qAr = selectedQuartier ? COMMUNES[selectedCommuneKey].quartiers.find(x => x.full === selectedQuartier)?.ar || selectedQuartier : "";
            activeAddr = selectedCommuneKey + " " + (selectedQuartier || "");
            let txt = "📍 " + cAr + (qAr ? " — " + qAr : "");
            if (extra) txt += " (" + extra + ")";
            sumAddr.textContent = txt;
          }} else if (INITIAL_ADDR) {{
            activeAddr = INITIAL_ADDR;
            sumAddr.textContent = "📍 " + INITIAL_ADDR;
          }} else {{
            sumAddr.textContent = "📍 اضغط لاختيار البلدية";
          }}
          sumTime.textContent = (selectedUrgent ? "🚨 " : "⏰ ") + selectedSlotLabel;
          // Only reveal the delivery price AFTER the customer picks a neighborhood OR Urgent
          const canShowPrice = Boolean(selectedQuartier) || (selectedUrgent && Boolean(activeAddr));
          if (canShowPrice) {{
            const [schedFee, urgFee] = calcTariff(activeAddr);
            if (selectedUrgent) {{
              if (IS_MAGASIN_PAYER) {{
                sumPrice.innerHTML = "🚨 التوصيل العادي مجاني على المحل — أما المستعجل (كُورس خاص الآن) فيُدفع للسائق: " + fmtDa(urgFee);
              }} else {{
                sumPrice.innerHTML = "🚨 سعر التوصيل المستعجل (كُورس كامل): " + fmtDa(urgFee);
              }}
              sumStrip.classList.add('urg');
            }} else {{
              if (IS_MAGASIN_PAYER) {{
                sumPrice.innerHTML = "🚚 التوصيل العادي: مجاني (على المحل — " + fmtDa(0) + ")";
              }} else {{
                sumPrice.innerHTML = "🚚 سعر التوصيل (مبرمج / مساعد): " + fmtDa(schedFee);
              }}
              sumStrip.classList.remove('urg');
            }}
          }} else if (selectedCommuneKey) {{
            sumPrice.textContent = "🏘️ اضغط على الحي (أو مستعجل) لإظهار السعر";
            sumStrip.classList.remove('urg');
          }} else {{
            sumPrice.textContent = "🚚 اختر البلدية والحي لإظهار سعر التوصيل";
            sumStrip.classList.remove('urg');
          }}
        }}

        function selectCommune(key) {{
          selectedCommuneKey = key;
          selectedQuartier = "";
          document.querySelectorAll('.commune-btn').forEach(b => {{
            b.classList.toggle('active', b.dataset.key === key);
          }});
          const info = COMMUNES[key];
          qHint.textContent = "أحياء بلدية " + info.ar + " — اضغط على حيك:";
          qGrid.innerHTML = "";
          info.quartiers.forEach(q => {{
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'chip-btn q-btn';
            btn.innerHTML = "<span>🏘️</span><b>" + q.ar + "</b>";
            btn.addEventListener('click', () => {{
              selectedQuartier = q.full;
              document.querySelectorAll('.q-btn').forEach(x => x.classList.remove('active'));
              btn.classList.add('active');
              updateSummary();
            }});
            qGrid.appendChild(btn);
          }});
          qStep.classList.remove('hidden');
          updateSummary();
          qStep.scrollIntoView({{ behavior: 'smooth', block: 'nearest' }});
        }}

        document.querySelectorAll('.commune-btn').forEach(btn => {{
          btn.addEventListener('click', () => selectCommune(btn.dataset.key));
        }});

        document.getElementById('btnMoreCommunes').addEventListener('click', (e) => {{
          const grid = document.getElementById('otherCommunes');
          const hidden = grid.classList.toggle('hidden');
          e.target.textContent = hidden ? '🗺️ عرض باقي بلديات جيجل' : '▲ إخفاء باقي البلديات';
        }});

        document.getElementById('btnExtraNote').addEventListener('click', () => {{
          extraNote.classList.toggle('hidden');
          if (!extraNote.classList.contains('hidden')) extraNote.focus();
        }});
        extraNote.addEventListener('input', updateSummary);

        document.querySelectorAll('.slot-btn').forEach(btn => {{
          if (btn.dataset.slot === selectedSlot && btn.dataset.urgent === '0') btn.classList.add('active');
          btn.addEventListener('click', () => {{
            selectedSlot = btn.dataset.slot;
            selectedSlotLabel = btn.dataset.label;
            selectedUrgent = btn.dataset.urgent === '1';
            document.querySelectorAll('.slot-btn').forEach(x => x.classList.remove('active'));
            btn.classList.add('active');
            document.getElementById('customDtBox').classList.add('hidden');
            updateSummary();
          }});
        }});

        function applyCustomDateTime() {{
          const dVal = document.getElementById('customDate').value;
          const hVal = document.getElementById('customHour').value;
          if (!dVal || !hVal) return;
          selectedSlot = dVal + ' ' + hVal;
          selectedSlotLabel = dVal + ' الساعة ' + hVal.slice(0, 5);
          selectedUrgent = false;
          document.querySelectorAll('.slot-btn').forEach(x => x.classList.remove('active'));
          updateSummary();
        }}
        document.getElementById('btnCustomDateTime').addEventListener('click', () => {{
          const box = document.getElementById('customDtBox');
          const willShow = box.classList.toggle('hidden') === false;
          if (willShow) applyCustomDateTime();
        }});
        document.getElementById('customDate').addEventListener('change', applyCustomDateTime);
        document.getElementById('customHour').addEventListener('change', applyCustomDateTime);

        updateSummary();

        document.getElementById('confirmForm').addEventListener('submit', async (e) => {{
          e.preventDefault();
          const btn = document.getElementById('submitBtn');
          const msg = document.getElementById('msg');
          msg.className = '';

          let finalAddr = "";
          if (selectedCommuneKey) {{
            const cAr = COMMUNES[selectedCommuneKey].ar;
            const qAr = selectedQuartier ? COMMUNES[selectedCommuneKey].quartiers.find(x => x.full === selectedQuartier)?.ar || selectedQuartier : "";
            finalAddr = qAr ? (cAr + " — " + qAr) : cAr;
            const ex = extraNote.value.trim();
            if (ex) finalAddr += " (" + ex + ")";
          }} else if (INITIAL_ADDR) {{
            finalAddr = INITIAL_ADDR;
          }}

          if (!finalAddr) {{
            msg.className = 'err';
            msg.textContent = '⚠️ من فضلك اضغط على بلديتك أولاً في الخطوة 2';
            document.getElementById('featuredCommunes').scrollIntoView({{ behavior: 'smooth', block: 'center' }});
            return;
          }}

          btn.disabled = true;
          msg.textContent = 'جاري الإرسال...';
          try {{
            const resp = await fetch('/api/public/delivery/{html.escape(token)}/confirm', {{
              method: 'POST',
              headers: {{ 'Content-Type': 'application/json' }},
              body: JSON.stringify({{
                phone_last4: document.getElementById('phoneLast4').value.trim(),
                delivery_address: finalAddr,
                scheduled_datetime: selectedUrgent ? '' : selectedSlot,
                is_urgent: selectedUrgent,
              }})
            }});
            const data = await resp.json();
            if (data.success) {{
              msg.className = 'ok';
              msg.textContent = '🎉 تم تسجيل طلب التوصيل بنجاح! سنتصل بك قريباً.';
              setTimeout(() => location.reload(), 1400);
            }} else {{
              msg.className = 'err';
              msg.textContent = '❌ ' + (data.error || 'تعذّر التأكيد، تأكد من آخر 4 أرقام');
              btn.disabled = false;
            }}
          }} catch (err) {{
            msg.className = 'err';
            msg.textContent = '❌ خطأ في الاتصال بالمحل';
            btn.disabled = false;
          }}
        }});
        </script>
        """
        if can_confirm
        else "<div class='step-card'><p class='done-note'>🔒 تم تأكيد هذا الطلب وقفله للأمان — لأي تعديل يرجى الاتصال بالمحل مباشرةً.</p></div>"
    )

    return f"""<!DOCTYPE html>
<html lang='ar' dir='rtl'>
<head>
<meta charset='utf-8'/>
<meta name='viewport' content='width=device-width, initial-scale=1'/>
<title>StockLam — البون {ord_num}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: 'Segoe UI', Tahoma, Arial, sans-serif; background:#F3F6FA; margin:0; padding:12px; color:#0F172A; }}
  .wrap {{ max-width:520px; margin:0 auto; padding-bottom:28px; }}
  .hdr {{ background:linear-gradient(135deg,#0D9488,#0F766E); color:#fff; border-radius:16px; padding:18px 14px; text-align:center; margin-bottom:12px; box-shadow:0 6px 18px rgba(13,148,136,0.22); }}
  .hdr h1 {{ margin:0; font-size:21px; font-weight:900; }}
  .hdr p {{ margin:4px 0 0; font-size:14px; opacity:0.95; font-weight:600; }}
  .badge {{ display:inline-block; background:{st_bg}; color:{st_fg}; padding:6px 16px; border-radius:99px; font-weight:800; font-size:13px; margin-top:10px; }}
  .step-card {{ background:#fff; border:1px solid #E2E8F0; border-radius:14px; padding:14px; margin-bottom:12px; box-shadow:0 2px 6px rgba(15,23,42,0.04); }}
  .step-hdr {{ display:flex; align-items:center; gap:9px; font-size:15.5px; color:#0F172A; margin-bottom:4px; }}
  .step-num {{ width:26px; height:26px; border-radius:50%; background:#0D9488; color:#fff; display:inline-flex; align-items:center; justify-content:center; font-size:13.5px; font-weight:900; flex-shrink:0; }}
  .hint {{ font-size:12.5px; color:#64748B; margin:0 0 10px 0; }}
  .item {{ display:flex; justify-content:space-between; padding:7px 0; border-bottom:1px solid #F1F5F9; font-size:14px; }}
  .totals {{ display:grid; grid-template-columns:1fr 1fr 1fr; gap:8px; margin-top:10px; text-align:center; }}
  .tbox {{ background:#F8FAFC; border:1px solid #E2E8F0; border-radius:10px; padding:8px 4px; font-size:11.5px; color:#475569; }}
  .tbox b {{ display:block; font-size:14px; margin-top:2px; color:#0F172A; }}
  .tbox.rem {{ background:#FEF2F2; border-color:#FCA5A5; color:#B91C1C; }}
  .tbox.rem b {{ color:#B91C1C; }}
  .pin-input {{ width:100%; padding:13px; font-size:24px; letter-spacing:10px; text-align:center; font-weight:900; border:2px solid #99F6E4; border-radius:12px; background:#F0FDFA; color:#0F766E; }}
  .mini-row {{ display:flex; align-items:center; gap:8px; margin-top:10px; }}
  .mini-row label {{ font-size:12.5px; font-weight:700; color:#475569; white-space:nowrap; }}
  input[type=tel], input[type=text] {{ width:100%; padding:10px 12px; border:1.5px solid #CBD5E1; border-radius:10px; font-size:14.5px; background:#F8FAFC; color:#0F172A; }}
  input[type=tel]:focus, input[type=text]:focus {{ outline:none; border-color:#0D9488; background:#fff; }}
  .chip-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:8px; }}
  .more-grid {{ margin-top:8px; }}
  .chip-btn {{ display:flex; align-items:center; justify-content:center; gap:6px; padding:13px 10px; background:#F8FAFC; border:1.5px solid #CBD5E1; border-radius:12px; font-size:14.5px; color:#0F172A; cursor:pointer; transition:all .15s; font-family:inherit; }}
  .chip-btn.small-chip {{ padding:10px 8px; font-size:13px; }}
  .chip-btn:active {{ transform:scale(0.97); }}
  .chip-btn.active {{ background:#CCFBF1; border-color:#0D9488; color:#0F766E; box-shadow:0 0 0 2px rgba(13,148,136,0.18); }}
  .toggle-more {{ width:100%; margin-top:10px; padding:10px; background:#F1F5F9; border:1px dashed #94A3B8; border-radius:10px; color:#334155; font-weight:700; font-size:13px; cursor:pointer; font-family:inherit; }}
  .lock-note {{ margin-top:8px; background:#F0FDFA; border:1px solid #99F6E4; color:#0F766E; border-radius:8px; padding:7px 10px; font-size:12px; font-weight:700; text-align:center; }}
  #extraNote {{ margin-top:8px; }}
  .slot-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:8px; }}
  .slot-btn {{ display:flex; align-items:center; gap:8px; padding:12px 10px; background:#F8FAFC; border:1.5px solid #CBD5E1; border-radius:12px; text-align:right; cursor:pointer; font-family:inherit; color:#0F172A; }}
  .slot-btn.urgent-slot {{ grid-column:1 / -1; background:#FEF2F2; border-color:#FCA5A5; color:#B91C1C; justify-content:center; }}
  .slot-btn.active {{ background:#CCFBF1; border-color:#0D9488; color:#0F766E; box-shadow:0 0 0 2px rgba(13,148,136,0.18); }}
  .slot-btn.urgent-slot.active {{ background:#DC2626; border-color:#B91C1C; color:#fff; }}
  .slot-btn.urgent-slot.active small {{ color:#FEE2E2; }}
  .slot-ico {{ font-size:22px; line-height:1; }}
  .slot-txt b {{ display:block; font-size:13.5px; }}
  .slot-txt small {{ display:block; font-size:11px; color:#64748B; margin-top:2px; }}
  .summary-strip {{ background:#F0FDFA; border:1.5px solid #99F6E4; border-radius:12px; padding:11px 12px; display:flex; flex-direction:column; gap:5px; font-size:13.5px; font-weight:800; color:#0F766E; margin-bottom:10px; text-align:center; }}
  .summary-strip.urg {{ background:#FEF2F2; border-color:#FCA5A5; color:#B91C1C; }}
  .sum-price {{ font-size:15px; font-weight:900; padding-top:4px; border-top:1px dashed currentColor; }}
  .submit-btn {{ width:100%; padding:15px; background:#0D9488; color:#fff; border:none; border-radius:14px; font-size:16.5px; font-weight:900; cursor:pointer; box-shadow:0 4px 12px rgba(13,148,136,0.28); font-family:inherit; }}
  .submit-btn:active {{ transform:scale(0.98); }}
  .submit-btn:disabled {{ opacity:0.6; }}
  #msg {{ margin-top:10px; text-align:center; font-weight:800; font-size:14px; }}
  #msg.ok {{ color:#047857; }} #msg.err {{ color:#DC2626; }}
  .hidden {{ display:none !important; }}
  .done-note {{ text-align:center; color:#047857; font-weight:800; margin:6px 0; font-size:15px; }}
</style>
</head>
<body>
  <div class='wrap'>
    <div class='hdr'>
      <h1>StockLam • البون {ord_num}</h1>
      <p>أهلاً {cli_name}</p>
      <div class='badge'>{st_lbl}</div>
    </div>
    <div class='step-card'>
      <div class='step-hdr'><b>🛍️ مشترياتك</b></div>
      {items_html}
      <div class='totals'>
        <div class='tbox'>المجموع<b>{_fmt_int(tot_ttc)} DA</b></div>
        <div class='tbox'>المدفوع<b>{_fmt_int(paid)} DA</b></div>
        <div class='tbox rem'>الباقي<b>{_fmt_int(rem)} DA</b></div>
      </div>
    </div>
    {form_html}
  </div>
</body>
</html>"""


def handle_confirm_delivery(
    data_manager: Any,
    order_id: int,
    payload: Dict[str, Any],
    token_version: int = 1,
) -> Tuple[int, Dict[str, Any]]:
    """Validate phone suffix and apply customer delivery confirmation via BondLifecycleManager."""
    order = fetch_order_for_portal(data_manager, order_id)
    if not order:
        return (404, {"success": False, "error": "البون غير موجود / Bon introuvable"})
    st = str(order.get("Status") or "").upper()
    existing_notes = str(order.get("Delivery_Notes") or "")
    cur_qr_ver = get_order_qr_version(existing_notes)
    if int(token_version or 1) < cur_qr_ver:
        return (403, {"success": False, "error": "🔒 تم استبدال هذه الورقة القديمة بنسخة جديدة — يرجى مسح الـ QR الجديد."})
    if st in ("CANCELLED", "CONFIRMED_PENDING_PAYMENT") or "[DÉLIVRÉ]" in existing_notes:
        if st == "CONFIRMED_PENDING_PAYMENT":
            return (400, {"success": False, "error": "لا يمكن تأكيد التوصيل عن بُعد قبل مرور البون على الصندوق / Bon non validé en caisse"})
        return (400, {"success": False, "error": "هذا البون مكتمل أو ملغى / Action non disponible"})
    if "[QR_REVOKED]" in existing_notes:
        return (403, {"success": False, "error": "🔒 تم إيقاف رابط هذا البون بناءً على بلاغ ضياع — يرجى التواصل مع المحل."})
    if "[QR_CONFIRMED]" in existing_notes:
        return (409, {"success": False, "error": "🔒 تم تأكيد هذا البون وقفله مسبقاً — لأي تعديل اتصل بالمحل."})

    stored_phone = str(order.get("Delivery_Phone") or order.get("Client_Phone") or "").strip()
    stored_digits = _digits_only(stored_phone)
    if len(stored_digits) >= 4:
        provided = _digits_only(payload.get("phone_last4") or "")
        if provided != stored_digits[-4:]:
            return (403, {"success": False, "error": "آخر 4 أرقام من الهاتف غير مطابقة / Téléphone incorrect"})

    # SECURITY: Never let the public web portal replace the registered phone number.
    d_phone = stored_phone or None
    d_addr = str(payload.get("delivery_address") or "").strip()
    is_urgent = bool(payload.get("is_urgent"))
    sched_dt = None if is_urgent else (str(payload.get("scheduled_datetime") or "").strip() or None)

    if not d_addr:
        return (400, {"success": False, "error": "يرجى اختيار البلدية أو العنوان / Adresse requise"})

    try:
        res = data_manager.bonds.mark_delivery_client_called(
            order_id=int(order_id),
            is_urgent=is_urgent,
            user_id=1,
            delivery_address=d_addr,
            delivery_phone=d_phone,
            scheduled_datetime=sched_dt,
            allow_type_conversion=True,
        )
        # Lock QR link after 1st confirmation + attach exact tariff & protect MAGASIN payer on URGENT
        orig_payer = str(order.get("Delivery_Cost_Payer") or "").strip().upper()
        sched_fee, urg_fee = _estimate_delivery_tariff(d_addr, is_urgent=is_urgent)
        if orig_payer == "MAGASIN" and not is_urgent:
            agreed_fee = 0
            mode_lbl = "مبرمج — مجاني على المحل"
            audit_line = f"[QR_CONFIRMED] [TARIF_CLIENT: 0 DA — {mode_lbl}] — ⚠️ اتصل بالرقم الأصلي قبل الإرسال"
            payer_override_sql = ""
        elif orig_payer == "MAGASIN" and is_urgent:
            agreed_fee = urg_fee
            mode_lbl = "مستعجل — كُورس خاص (طلب الزبون)"
            audit_line = (
                f"[QR_CONFIRMED] [MAGASIN→CLIENT: طلب الزبون مستعجل] "
                f"[TARIF_CLIENT: {agreed_fee} DA — {mode_lbl}] — ⚠️ اتصل بالرقم الأصلي قبل الإرسال"
            )
            payer_override_sql = ", Delivery_Cost_Payer = 'CLIENT'"
        else:
            agreed_fee = urg_fee if is_urgent else sched_fee
            mode_lbl = "مستعجل — كُورس كامل" if is_urgent else "مبرمج — مساعد"
            audit_line = f"[QR_CONFIRMED] [TARIF_CLIENT: {agreed_fee} DA — {mode_lbl}] — ⚠️ اتصل بالرقم الأصلي قبل الإرسال"
            payer_override_sql = ""
        if agreed_fee > 0:
            audit_line = f"[TRANSPORT_FEE:{int(agreed_fee)}] {audit_line}"
        try:
            with data_manager.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                try:
                    cur.execute(
                        "SELECT Delivery_Notes FROM Sales_Orders_Theoretical WHERE Order_ID = %s",
                        (int(order_id),),
                    )
                    _cur_notes = str((cur.fetchone() or {}).get("Delivery_Notes") or "")
                    _clean_notes = re.sub(r"\s*\[TRANSPORT_FEE:\d+\]\s*", " ", _cur_notes).strip()
                    _final_notes = f"{_clean_notes}\n{audit_line}".strip()
                    cur.execute(
                        "UPDATE Sales_Orders_Theoretical "
                        f"SET Delivery_Notes = %s{payer_override_sql} "
                        "WHERE Order_ID = %s",
                        (_final_notes, int(order_id)),
                    )
                    conn.commit()
                finally:
                    cur.close()
        except Exception:
            pass
        return (200, {"success": True, "result": res, "locked": True})
    except Exception as exc:
        return (400, {"success": False, "error": str(exc)})
