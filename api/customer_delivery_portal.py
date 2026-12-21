# -*- coding: utf-8 -*-
"""
api/customer_delivery_portal.py
===============================
Lightweight, mobile-first bilingual (Arabic + French) Customer Delivery
Confirmation Web Portal mounted on StockLam's existing LAN HTTP server (8787).

Security:
- Access is gated by an HMAC-SHA256 signed per-order token (no sequential IDs).
- Confirming/modifying delivery requires matching the last 4 digits of the
  registered client phone number (if a phone is on file).
- Zero direct database exposure from the browser; updates go through
  `data_manager.bonds.mark_delivery_client_called(...)`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple


_SECRET = os.getenv("STOCKLAM_PORTAL_SECRET", "StockLam-Taher-Delivery-Portal-v1").encode("utf-8")


def make_order_token(order_id: int, order_number: str = "") -> str:
    """Create a compact URL-safe HMAC-signed token for one order."""
    payload = f"{int(order_id)}:{str(order_number or '').strip()}".encode("utf-8")
    sig = hmac.new(_SECRET, payload, hashlib.sha256).digest()[:12]
    raw = payload + b"|" + sig
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def verify_order_token(token: str) -> Optional[Tuple[int, str]]:
    """Verify token and return (order_id, order_number) or None if invalid/tampered."""
    try:
        tok = str(token or "").strip()
        if not tok:
            return None
        pad = "=" * ((4 - len(tok) % 4) % 4)
        raw = base64.urlsafe_b64decode(tok + pad)
        if b"|" not in raw:
            return None
        payload, sig = raw.rsplit(b"|", 1)
        expected = hmac.new(_SECRET, payload, hashlib.sha256).digest()[:12]
        if not hmac.compare_digest(sig, expected):
            return None
        oid_str, ord_num = payload.decode("utf-8").split(":", 1)
        return (int(oid_str), ord_num)
    except Exception:
        return None


def _digits_only(s: str) -> str:
    return re.sub(r"\D+", "", str(s or ""))


def fetch_order_for_portal(data_manager: Any, order_id: int) -> Optional[Dict[str, Any]]:
    """Fetch order header + lines + paid total safely via data_manager.db."""
    if not data_manager or not getattr(data_manager, "db", None):
        return None
    with data_manager.db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT o.Order_ID, o.Order_Number, o.Client_ID, o.Bond_Type, o.Status,
                   o.Total_Amount_TTC, o.Delivery_Mode, o.Delivery_Schedule_Type,
                   o.Delivery_Requested_At, o.Delivery_Address, o.Delivery_Phone,
                   o.Delivery_Cost_Payer, o.Delivery_Notes,
                   c.Client_Name, c.Phone AS Client_Phone, c.Address AS Client_Address, c.City AS Client_City
            FROM Sales_Orders_Theoretical o
            LEFT JOIN Clients c ON c.Client_ID = o.Client_ID
            WHERE o.Order_ID = %s
            LIMIT 1
            """,
            (int(order_id),),
        )
        order = cur.fetchone()
        if not order:
            cur.close()
            return None

        cur.execute(
            """
            SELECT l.Quantity_Ordered, l.Quantity_Dispatched,
                   COALESCE(p.Product_Name, 'Article') AS Product_Name
            FROM Sales_Order_Lines_Theoretical l
            LEFT JOIN Products_Master p ON p.Product_ID = l.Product_ID
            WHERE l.Order_ID = %s
            """,
            (int(order_id),),
        )
        order["lines"] = cur.fetchall() or []

        paid = 0.0
        try:
            if hasattr(data_manager, "bonds") and hasattr(data_manager.bonds, "get_bon_payments"):
                pays = data_manager.bonds.get_bon_payments(int(order_id)) or []
                paid = sum(float(p.get("Amount") or p.get("Amount_Paid") or 0.0) for p in pays)
        except Exception:
            paid = 0.0
        order["Amount_Paid_Total"] = paid
        cur.close()
        return order


def _status_badge_info(order: Dict[str, Any]) -> Tuple[str, str, str, bool]:
    """Return (label_html, fg, bg, can_confirm)."""
    st = str(order.get("Status") or "").upper()
    notes = str(order.get("Delivery_Notes") or "")
    lines = order.get("lines") or []
    q_ord = sum(int(ln.get("Quantity_Ordered") or 0) for ln in lines)
    q_disp = sum(int(ln.get("Quantity_Dispatched") or 0) for ln in lines)
    if st == "CANCELLED":
        return ("ملغى / Annulé", "#991B1B", "#FEE2E2", False)
    if "[DÉLIVRÉ]" in notes:
        return ("✓ تم التسليم / Livré", "#065F46", "#D1FAE5", False)
    if q_ord > 0 and q_disp >= q_ord:
        return ("🚚 خرج مع السائق / En livraison", "#1E40AF", "#DBEAFE", False)
    if "[URGENT]" in notes:
        return ("🚨 مستعجل — قيد التجهيز / Urgent", "#B91C1C", "#FEE2E2", True)
    if "[CLIENT_APPELÉ]" in notes:
        return ("✓ تم تأكيد التوصيل / Confirmé", "#047857", "#D1FAE5", True)
    return ("⏳ في انتظار تأكيد التوصيل / En attente", "#92400E", "#FEF3C7", True)


def _fmt_int(val: float) -> str:
    return f"{int(round(float(val or 0))):,}".replace(",", " ")


def render_portal_html(order: Dict[str, Any], token: str) -> str:
    """Render sleek responsive AR/FR HTML page for the customer."""
    ord_num = html.escape(str(order.get("Order_Number") or ""))
    cli_name = html.escape(str(order.get("Client_Name") or "الزبون"))
    addr = html.escape(
        str(order.get("Delivery_Address") or order.get("Client_Address") or order.get("Client_City") or "").strip()
    )
    phone_raw = str(order.get("Delivery_Phone") or order.get("Client_Phone") or "").strip()
    phone_masked = html.escape(phone_raw[:-4] + "****" if len(phone_raw) >= 6 else phone_raw)
    has_phone = len(_digits_only(phone_raw)) >= 4

    tot_ttc = float(order.get("Total_Amount_TTC") or 0.0)
    paid = float(order.get("Amount_Paid_Total") or 0.0)
    rem = max(0.0, tot_ttc - paid)

    st_lbl, st_fg, st_bg, can_confirm = _status_badge_info(order)

    items_html = "".join(
        f"<div class='item'><span>{html.escape(str(ln.get('Product_Name') or ''))}</span>"
        f"<b>×{int(ln.get('Quantity_Ordered') or 1)}</b></div>"
        for ln in (order.get("lines") or [])
    )

    today = date.today()
    tmr = today + timedelta(days=1)
    slot_options = [
        (f"{today.isoformat()} 10:00:00", "اليوم صباحاً (08:00 – 12:00) / Aujourd'hui matin"),
        (f"{today.isoformat()} 15:00:00", "اليوم مساءً (14:00 – 18:00) / Aujourd'hui après-midi"),
        (f"{tmr.isoformat()} 10:00:00", "غداً صباحاً (08:00 – 12:00) / Demain matin"),
        (f"{tmr.isoformat()} 15:00:00", "غداً مساءً (14:00 – 18:00) / Demain après-midi"),
    ]
    slots_html = "".join(f"<option value='{v}'>{html.escape(lbl)}</option>" for v, lbl in slot_options)

    phone_verify_block = (
        f"""
        <label>آخر 4 أرقام من هاتفك للتأكيد / 4 derniers chiffres du téléphone ({phone_masked})</label>
        <input type='tel' id='phoneLast4' maxlength='4' placeholder='مثال: 1122' inputmode='numeric' required />
        """
        if has_phone
        else "<input type='hidden' id='phoneLast4' value='' />"
    )

    form_html = (
        f"""
        <form id='confirmForm' class='card'>
          <h3>تأكيد وطلب التوصيل / Confirmer la livraison</h3>
          {phone_verify_block}
          <label>رقم الهاتف للتوصيل / Téléphone</label>
          <input type='tel' id='deliveryPhone' value='{html.escape(phone_raw)}' placeholder='05 / 06 / 07 ...' required />
          <label>البلدية / الحي / العنوان — Commune / Quartier</label>
          <input type='text' id='deliveryAddress' value='{addr}' placeholder='مثال: الطاهير، جيمار - الشقفة، قاوس، جيجل...' required />
          <label>وقت التوصيل المفضّل / Créneau souhaité</label>
          <select id='slotSelect'>{slots_html}</select>
          <label class='urgent-box'>
            <input type='checkbox' id='isUrgent' />
            <span>🚨 توصيل مستعجل الآن (يُحدَّد السعر عند الاتصال) / Livraison urgente (tarif confirmé par appel)</span>
          </label>
          <button type='submit' id='submitBtn'>تأكيد وطلب التوصيل / Confirmer</button>
          <div id='msg'></div>
        </form>
        <script>
        document.getElementById('confirmForm').addEventListener('submit', async (e) => {{
          e.preventDefault();
          const btn = document.getElementById('submitBtn');
          const msg = document.getElementById('msg');
          btn.disabled = true;
          msg.className = '';
          msg.textContent = '...';
          try {{
            const resp = await fetch('/api/public/delivery/{html.escape(token)}/confirm', {{
              method: 'POST',
              headers: {{ 'Content-Type': 'application/json' }},
              body: JSON.stringify({{
                phone_last4: document.getElementById('phoneLast4').value.trim(),
                delivery_phone: document.getElementById('deliveryPhone').value.trim(),
                delivery_address: document.getElementById('deliveryAddress').value.trim(),
                scheduled_datetime: document.getElementById('slotSelect').value,
                is_urgent: document.getElementById('isUrgent').checked,
              }})
            }});
            const data = await resp.json();
            if (data.success) {{
              msg.className = 'ok';
              msg.textContent = '✓ تم تأكيد طلب التوصيل بنجاح! / Livraison confirmée.';
              setTimeout(() => location.reload(), 1200);
            }} else {{
              msg.className = 'err';
              msg.textContent = data.error || 'تعذّر التأكيد';
              btn.disabled = false;
            }}
          }} catch (err) {{
            msg.className = 'err';
            msg.textContent = 'خطأ في الاتصال / Erreur réseau';
            btn.disabled = false;
          }}
        }});
        </script>
        """
        if can_confirm
        else "<div class='card'><p class='done-note'>لا يمكن تعديل التوصيل لهذا البون حالياً.</p></div>"
    )

    return f"""<!DOCTYPE html>
<html lang='ar' dir='rtl'>
<head>
<meta charset='utf-8'/>
<meta name='viewport' content='width=device-width, initial-scale=1'/>
<title>StockLam — البون {ord_num}</title>
<style>
  body {{ font-family: 'Segoe UI', Tahoma, Arial, sans-serif; background:#F1F5F9; margin:0; padding:14px; color:#0F172A; }}
  .wrap {{ max-width:520px; margin:0 auto; }}
  .hdr {{ background:#0E7471; color:#fff; border-radius:14px; padding:16px; text-align:center; margin-bottom:12px; }}
  .hdr h1 {{ margin:0; font-size:20px; }}
  .hdr p {{ margin:4px 0 0; font-size:13px; opacity:0.92; }}
  .badge {{ display:inline-block; background:{st_bg}; color:{st_fg}; padding:6px 14px; border-radius:99px; font-weight:800; font-size:13px; margin-top:10px; }}
  .card {{ background:#fff; border:1px solid #E2E8F0; border-radius:12px; padding:15px; margin-bottom:12px; box-shadow:0 1px 3px rgba(0,0,0,0.04); }}
  .card h3 {{ margin:0 0 10px; font-size:15px; color:#0F766E; }}
  .item {{ display:flex; justify-content:space-between; padding:7px 0; border-bottom:1px solid #F1F5F9; font-size:13.5px; }}
  .totals {{ display:grid; grid-template-columns:1fr 1fr 1fr; gap:8px; margin-top:10px; text-align:center; }}
  .tbox {{ background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; padding:8px 4px; font-size:11.5px; }}
  .tbox b {{ display:block; font-size:13.5px; margin-top:2px; }}
  .tbox.rem {{ background:#FEF2F2; border-color:#FCA5A5; color:#B91C1C; }}
  label {{ display:block; font-size:12.5px; font-weight:700; margin:10px 0 4px; color:#334155; }}
  input[type=text], input[type=tel], select {{ width:100%; box-sizing:border-box; padding:10px 12px; border:1.5px solid #CBD5E1; border-radius:8px; font-size:14px; background:#F8FAFC; }}
  .urgent-box {{ display:flex; align-items:center; gap:8px; background:#FEF2F2; border:1px solid #FCA5A5; color:#B91C1C; padding:10px; border-radius:8px; margin-top:12px; font-weight:800; }}
  button {{ width:100%; margin-top:14px; padding:13px; background:#0E7471; color:#fff; border:none; border-radius:10px; font-size:15px; font-weight:800; cursor:pointer; }}
  button:disabled {{ opacity:0.6; }}
  #msg {{ margin-top:10px; text-align:center; font-weight:800; font-size:13.5px; }}
  #msg.ok {{ color:#047857; }} #msg.err {{ color:#DC2626; }}
  .done-note {{ text-align:center; color:#475569; font-weight:700; margin:4px 0; }}
</style>
</head>
<body>
  <div class='wrap'>
    <div class='hdr'>
      <h1>StockLam • البون {ord_num}</h1>
      <p>{cli_name}</p>
      <div class='badge'>{st_lbl}</div>
    </div>
    <div class='card'>
      <h3>تفاصيل الطلبية / Articles</h3>
      {items_html}
      <div class='totals'>
        <div class='tbox'>المجموع / Total<b>{_fmt_int(tot_ttc)} DA</b></div>
        <div class='tbox'>المدفوع / Payé<b>{_fmt_int(paid)} DA</b></div>
        <div class='tbox rem'>الباقي PL / Reste<b>{_fmt_int(rem)} DA</b></div>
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
) -> Tuple[int, Dict[str, Any]]:
    """Validate phone suffix and apply customer delivery confirmation via BondLifecycleManager."""
    order = fetch_order_for_portal(data_manager, order_id)
    if not order:
        return (404, {"success": False, "error": "البون غير موجود / Bon introuvable"})
    st = str(order.get("Status") or "").upper()
    if st == "CANCELLED" or "[DÉLIVRÉ]" in str(order.get("Delivery_Notes") or ""):
        return (400, {"success": False, "error": "هذا البون مكتمل أو ملغى / Action non disponible"})

    stored_digits = _digits_only(order.get("Delivery_Phone") or order.get("Client_Phone") or "")
    if len(stored_digits) >= 4:
        provided = _digits_only(payload.get("phone_last4") or "")
        if provided != stored_digits[-4:]:
            return (403, {"success": False, "error": "آخر 4 أرقام من الهاتف غير مطابقة / Téléphone incorrect"})

    d_phone = str(payload.get("delivery_phone") or "").strip()
    d_addr = str(payload.get("delivery_address") or "").strip()
    is_urgent = bool(payload.get("is_urgent"))
    sched_dt = None if is_urgent else (str(payload.get("scheduled_datetime") or "").strip() or None)

    if not d_addr:
        return (400, {"success": False, "error": "يرجى إدخال العنوان / Adresse requise"})

    try:
        res = data_manager.bonds.mark_delivery_client_called(
            order_id=int(order_id),
            is_urgent=is_urgent,
            user_id=1,
            delivery_address=d_addr,
            delivery_phone=d_phone or None,
            scheduled_datetime=sched_dt,
        )
        return (200, {"success": True, "result": res})
    except Exception as exc:
        return (400, {"success": False, "error": str(exc)})
