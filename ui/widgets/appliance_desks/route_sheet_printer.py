# -*- coding: utf-8 -*-
"""Direct route-sheet printer triggered by scanning a driver's RT-... barcode.

Option 1 (warehouse-safe): prints the full Feuille de Route directly to the
default printer with ORIGINAL / COPIE #N tracking, WITHOUT changing order
statuses or serial numbers — stock confirmation stays in Sortie de Magasin.
"""

from __future__ import annotations

import base64
import html as _html
import io
from datetime import datetime
from typing import Any, Dict, List, Optional

from PySide6.QtGui import QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QMessageBox, QWidget


def is_route_barcode(raw_scan: str) -> bool:
    """Return True if a scanned code looks like a driver route code (RT-...)."""
    s = str(raw_scan or "").strip().upper()
    if s.startswith("ROUTE:"):
        s = s[6:].strip()
    return s.startswith("RT-") and len(s) >= 6


def _fmt_da(amount: Any) -> str:
    try:
        val = float(amount or 0.0)
    except Exception:
        val = 0.0
    # Use commas (NOT spaces) so Qt QTextDocument RTL never reverses digit groups
    if abs(val - round(val)) < 0.01:
        return f"{int(round(val)):,} DA"
    return f"{val:,.2f} DA"


def _make_code128_data_uri(code: str) -> str:
    """Render a Code128 barcode as a PNG data URI using python-barcode."""
    clean = str(code or "").strip().upper()
    if not clean:
        return ""
    try:
        import barcode
        from barcode.writer import ImageWriter
        buf = io.BytesIO()
        c128 = barcode.get("code128", clean, writer=ImageWriter())
        c128.write(
            buf,
            options={
                "write_text": True,
                "module_height": 11.0,
                "module_width": 0.35,
                "font_size": 9,
                "text_distance": 3.0,
                "quiet_zone": 3.0,
            },
        )
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    except Exception:
        return ""


def _enrich_stops_from_db(db: Any, stops: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Fetch live items, gas-type notes, and delivery details for each Order_Number on the route."""
    order_nums = [str(s.get("order_number") or "").strip() for s in stops if s.get("order_number")]
    if not db or not order_nums:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                placeholders = ",".join(["%s"] * len(order_nums))
                cur.execute(
                    f"""
                    SELECT o.Order_ID, o.Order_Number, o.Bond_Type, o.Delivery_Notes,
                           o.Delivery_Address, o.Delivery_Phone, o.Total_Amount_TTC,
                           (SELECT si.Amount_Remaining_Credit FROM Sales_Invoices si
                            WHERE si.Order_ID = o.Order_ID ORDER BY si.Invoice_ID DESC LIMIT 1) AS rem_due
                    FROM Sales_Orders_Theoretical o
                    WHERE o.Order_Number IN ({placeholders})
                    """,
                    tuple(order_nums),
                )
                orders = cur.fetchall() or []
                id_to_num: Dict[int, str] = {}
                for o in orders:
                    onum = str(o.get("Order_Number") or "")
                    oid = int(o.get("Order_ID") or 0)
                    id_to_num[oid] = onum
                    rem_raw = o.get("rem_due")
                    out[onum] = {
                        "order_id": oid,
                        "notes": str(o.get("Delivery_Notes") or ""),
                        "address": str(o.get("Delivery_Address") or ""),
                        "phone": str(o.get("Delivery_Phone") or ""),
                        "bond_type": str(o.get("Bond_Type") or ""),
                        "rem_due": float(rem_raw) if rem_raw is not None else None,
                        "items": [],
                    }
                if id_to_num:
                    oid_ph = ",".join(["%s"] * len(id_to_num))
                    cur.execute(
                        f"""
                        SELECT l.Order_ID,
                               COALESCE(
                                   NULLIF(TRIM(p.Split_Base_Name), ''),
                                   p.Product_Name,
                                   CONCAT('Produit #', l.Product_ID)
                               ) AS Product_Name,
                               l.Quantity_Ordered,
                               COALESCE(l.Quantity_Dispatched, 0) AS Quantity_Dispatched
                        FROM Sales_Order_Lines_Theoretical l
                        LEFT JOIN Products_Master p ON p.Product_ID = l.Product_ID
                        WHERE l.Order_ID IN ({oid_ph})
                          AND NOT (
                              COALESCE(p.Split_Role, '') = 'EXT'
                              AND p.Split_Partner_ID IS NOT NULL
                              AND COALESCE(l.Unit_Price_TTC, 0) = 0
                          )
                        ORDER BY l.Line_ID ASC
                        """,
                        tuple(id_to_num.keys()),
                    )
                    for ln in (cur.fetchall() or []):
                        onum = id_to_num.get(int(ln.get("Order_ID") or 0))
                        if onum and onum in out:
                            out[onum]["items"].append(ln)
            finally:
                cur.close()
    except Exception:
        return out
    return out


def _fetch_pending_be_slips(db: Any) -> List[Dict[str, Any]]:
    """Fetch pending non-urgent warehouse pickup slips (BE) to show at bottom of sheet."""
    try:
        from database.warehouse_slip_manager import list_pending_slips
        slips = list_pending_slips(db=db) or []
        return [s for s in slips if not bool(int(s.get("Is_Urgent") or 0))]
    except Exception:
        return []


def build_route_sheet_html(
    route: Dict[str, Any],
    enriched: Optional[Dict[str, Dict[str, Any]]] = None,
    be_slips: Optional[List[Dict[str, Any]]] = None,
    copy_label: str = "ORIGINAL",
    printed_by: str = "",
) -> str:
    """Build printable RTL Arabic A4 HTML for a Driver_Routes_Board route."""
    enriched = enriched or {}
    be_slips = be_slips or []
    code = _html.escape(str(route.get("Route_Code") or ""))
    corridor = _html.escape(str(route.get("Corridor_Label") or ""))
    period = _html.escape(str(route.get("Period_Label") or ""))
    load_type = _html.escape(str(route.get("Load_Type") or ""))
    drv_name = _html.escape(str(route.get("Claimed_By_Name") or "—"))
    drv_phone = _html.escape(str(route.get("Claimed_By_Phone") or ""))
    drv_disp = f"{drv_name} (<span dir='ltr'>{drv_phone}</span>)" if drv_phone else drv_name
    drv_fee = _fmt_da(route.get("Driver_Fee_DA") or 0)
    cod_total = _fmt_da(route.get("COD_Total_DA") or 0)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    by_str = _html.escape(str(printed_by or "—"))
    is_orig = copy_label == "ORIGINAL"
    badge_bg = "#065F46" if is_orig else "#B45309"

    checkbox_cell = (
        "<td align='center'>"
        "<span style='display:inline-block;width:12px;height:12px;border:1.5px solid #334155;'>&nbsp;</span>"
        "</td>"
    )

    rows_html: List[str] = []
    stops = route.get("stops") or []
    total_stops = len(stops)
    live_cod_sum = 0.0
    pl_stops_count = 0

    for idx, s in enumerate(stops, start=1):
        onum_raw = str(s.get("order_number") or "").strip()
        enr = enriched.get(onum_raw) or {}
        onum = _html.escape(onum_raw or "—")
        zone = _html.escape(str(s.get("zone") or ""))
        cli = _html.escape(str(s.get("client_name") or ""))
        tel = _html.escape(str(s.get("client_phone") or enr.get("phone") or "—"))
        addr = _html.escape(str(s.get("address") or enr.get("address") or "—"))
        pay_lbl_raw = str(s.get("pay_label") or "—")
        load_seq = total_stops - idx + 1

        # Determine exact PL / COD amount for THIS stop
        stop_rem = enr.get("rem_due")
        if stop_rem is None:
            import re as _re
            _m_cod = _re.search(r"(\d[\d\s,]*)\s*DA", pay_lbl_raw)
            if _m_cod and ("PL" in pay_lbl_raw.upper() or "متبقي" in pay_lbl_raw or "تحصيل" in pay_lbl_raw or "RESTE" in pay_lbl_raw.upper() or "COD" in pay_lbl_raw.upper()):
                try:
                    stop_rem = float(_m_cod.group(1).replace(" ", "").replace(",", ""))
                except Exception:
                    stop_rem = 0.0
            else:
                stop_rem = 0.0
        stop_rem = max(0.0, float(stop_rem or 0.0))
        if stop_rem > 0.01:
            live_cod_sum += stop_rem
            pl_stops_count += 1
            pay_cell = (
                f"<td align='center' dir='ltr' style='background:#FEE2E2;border:2px solid #DC2626;'>"
                f"<div style='font-size:8pt;color:#991B1B;font-weight:bold;'>تحصيل PL</div>"
                f"<div style='font-size:11.5pt;color:#991B1B;font-weight:900;'>{_fmt_da(stop_rem)}</div>"
                f"</td>"
            )
            row_bg = "#FFFBEB"
        else:
            pay_cell = (
                "<td align='center' style='background:#ECFDF5;'>"
                "<b style='color:#065F46;font-size:9pt;'>✓ خالص (PC)</b><br/>"
                "<span dir='ltr' style='color:#047857;font-size:8.5pt;'>0 DA</span>"
                "</td>"
            )
            row_bg = "#FFFFFF" if idx % 2 == 1 else "#F8FAFC"

        parts: List[str] = []
        for ln in (enr.get("items") or []):
            rem_q = max(0, int(ln.get("Quantity_Ordered") or 0) - int(ln.get("Quantity_Dispatched") or 0))
            if rem_q <= 0:
                rem_q = int(ln.get("Quantity_Ordered") or 1)
            parts.append(f"{_html.escape(str(ln.get('Product_Name') or ''))} <b>×{rem_q}</b>")
        notes_raw = str(enr.get("notes") or "")
        if "[BACS_GAZ_NATUREL]" in notes_raw:
            parts.append("<b style='color:#B45309;'>[غاز طبيعي — Gaz Naturel]</b>")
        elif "[BACS_BOUTEILLE]" in notes_raw:
            parts.append("<span style='color:#0F766E;'><b>[غاز القارورة — Butane]</b></span>")
        prods_txt = "<br/>".join(parts) if parts else "—"

        rows_html.append(
            f"<tr style='background:{row_bg};'>"
            f"{checkbox_cell}"
            f"<td align='center' style='font-size:11pt;'><b>{idx}</b></td>"
            f"<td align='center' style='background:#E0F2FE;color:#0369A1;'><b>#{load_seq}</b></td>"
            f"<td align='center' dir='ltr'><b>{onum}</b></td>"
            f"<td><b>{zone}</b></td>"
            f"<td><b>{cli}</b><br/><span dir='ltr' style='font-size:8.5pt;color:#334155;'>{tel}</span></td>"
            f"<td>{addr}</td>"
            f"<td>{prods_txt}</td>"
            f"{pay_cell}"
            f"</tr>"
        )

    for sl in be_slips:
        sref = _html.escape(str(sl.get("Slip_Ref") or ""))
        src = _html.escape(str(sl.get("Source_Short") or ""))
        saddr = _html.escape(str(sl.get("Source_Address") or "—"))
        its = "<br/>".join(
            f"{_html.escape(str(it.get('name') or ''))} ×{int(it.get('qty') or 1)}"
            for it in (sl.get("items") or [])
        )
        rows_html.append(
            f"<tr style='background:#DCFCE7;'>"
            f"{checkbox_cell}"
            f"<td align='center'><b>BE</b></td>"
            f"<td align='center'>—</td>"
            f"<td align='center' dir='ltr'><b>{sref}</b></td>"
            f"<td>{src}</td>"
            f"<td>جلب من المخزن</td>"
            f"<td>{saddr}</td>"
            f"<td>{its or '—'}</td>"
            f"<td align='center'><b>إرجاع للمتجر</b></td>"
            f"</tr>"
        )

    # Prefer live sum if enriched; otherwise fall back to board COD_Total_DA
    final_cod_val = live_cod_sum if (enriched or live_cod_sum > 0) else float(route.get("COD_Total_DA") or 0.0)
    cod_total = _fmt_da(final_cod_val)
    cod_box_bg = "#FEE2E2" if final_cod_val > 0.01 else "#ECFDF5"
    cod_box_bc = "#DC2626" if final_cod_val > 0.01 else "#10B981"
    cod_box_fg = "#991B1B" if final_cod_val > 0.01 else "#065F46"

    bc_uri = _make_code128_data_uri(str(route.get("Route_Code") or ""))
    bc_html = (
        f"<div style='text-align:center;margin-top:12px;'>"
        f"<div style='font-size:8pt;color:#475569;margin-bottom:2px;'>باركود الجولة للمسح عند العودة / المراجعة</div>"
        f"<img src='{bc_uri}' height='56'/>"
        f"</div>"
        if bc_uri
        else f"<div style='text-align:center;margin-top:12px;font-weight:bold;' dir='ltr'>{code}</div>"
    )

    return f"""
    <html dir='rtl'>
    <body style='font-family: Cairo, Segoe UI, Arial; font-size: 9pt; color: #0F172A;'>
      <table width='100%' cellspacing='0' cellpadding='0' style='border-bottom:2.5px solid #0F766E;padding-bottom:6px;margin-bottom:10px;'>
        <tr>
          <td style='text-align:right;'>
            <h1 style='margin:0;color:#0F766E;font-size:16pt;'>ورقة الجولة والتحميل — Feuille de Route &amp; Chargement</h1>
            <div style='font-size:9pt;color:#334155;margin-top:2px;'>
              <b dir='ltr'>{code}</b> &nbsp;|&nbsp; {corridor} &nbsp;|&nbsp; {period} &nbsp;|&nbsp; {load_type}
            </div>
          </td>
          <td style='text-align:left;vertical-align:top;'>
            <span style='background:{badge_bg};color:#FFFFFF;padding:5px 12px;font-weight:bold;font-size:10pt;'>{copy_label}</span>
          </td>
        </tr>
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='7' style='border-collapse:collapse;margin-bottom:10px;'>
        <tr>
          <td width='28%' style='background:#F8FAFC;'>
            <div style='font-size:8pt;color:#475569;'>السائق / الناقل</div>
            <div style='font-size:10.5pt;font-weight:bold;'>{drv_disp}</div>
            <div style='font-size:7.5pt;color:#64748B;' dir='ltr'>{now_str} • {by_str}</div>
          </td>
          <td width='16%' align='center' style='background:#F8FAFC;'>
            <div style='font-size:8pt;color:#475569;'>عدد المحطات</div>
            <div style='font-size:14pt;font-weight:900;color:#0F172A;' dir='ltr'>{total_stops}</div>
            <div style='font-size:7.5pt;color:#64748B;'>منها {pl_stops_count} PL</div>
          </td>
          <td width='22%' align='center' dir='ltr' style='background:#E0F2FE;border:1.5px solid #0284C7;'>
            <div style='font-size:8pt;color:#0369A1;font-weight:bold;'>أجرة السائق (الجولة)</div>
            <div style='font-size:14pt;font-weight:900;color:#0C4A6E;'>{drv_fee}</div>
          </td>
          <td width='34%' align='center' dir='ltr' style='background:{cod_box_bg};border:2.5px solid {cod_box_bc};'>
            <div style='font-size:9pt;color:{cod_box_fg};font-weight:bold;'>★ المطلوب تحصيله من الزبائن (TOTAL PL)</div>
            <div style='font-size:17pt;font-weight:900;color:{cod_box_fg};'>{cod_total}</div>
          </td>
        </tr>
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='5' style='border-collapse:collapse;'>
        <tr style='background:#0F172A;color:#FFFFFF;'>
          <th width='4%'>تم</th>
          <th width='5%'>نزول</th>
          <th width='6%'>تحميل</th>
          <th width='10%'>البون</th>
          <th width='11%'>المنطقة</th>
          <th width='15%'>الزبون / الهاتف</th>
          <th width='16%'>العنوان</th>
          <th width='18%'>السلع والملاحظات</th>
          <th width='15%' style='background:#991B1B;'>★ تحصيل PL</th>
        </tr>
        {''.join(rows_html) if rows_html else "<tr><td colspan='9' align='center'>لا توجد محطات مسجلة</td></tr>"}
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='6' style='border-collapse:collapse;margin-top:10px;background:#F8FAFC;'>
        <tr>
          <td width='50%'><b>تسوية العودة:</b> المبلغ المُحصَّل فعلياً من الزبائن: &nbsp;&nbsp;&nbsp;&nbsp; <span dir='ltr'>________________ DA</span></td>
          <td width='50%' align='center' dir='ltr'><b>المطلوب مطابقـته (TOTAL PL): <span style='color:{cod_box_fg};font-size:11pt;'>{cod_total}</span></b></td>
        </tr>
      </table>

      <table width='100%' cellspacing='0' cellpadding='10' style='margin-top:16px;'>
        <tr>
          <td width='33%' align='center' style='border-top:1px dashed #64748B;'><b>توقيع السائق (عند التحميل)</b></td>
          <td width='33%' align='center' style='border-top:1px dashed #64748B;'><b>توقيع أمين المخزن</b></td>
          <td width='34%' align='center' style='border-top:1px dashed #64748B;'><b>توقيع الكاس (تسليم دراهم PL)</b></td>
        </tr>
      </table>

      <p style='font-size:7.5pt;color:#64748B;margin-top:6px;text-align:center;'>
        <b>ملاحظة:</b> ترتيب التحميل <b>(#N)</b> عكس ترتيب النزول — يُحمَّل رقم <b>#1</b> في عمق الهاربين أولاً. طباعة الورقة لا تغيّر حالة المخزون.
      </p>
      {bc_html}
    </body>
    </html>
    """


def print_html_direct(html: str, job_name: str = "Route_Sheet") -> None:
    """Print HTML straight to the default OS printer with no save-file dialog."""
    printer = QPrinter(QPrinter.HighResolution)
    printer.setDocName(job_name)
    doc = QTextDocument()
    doc.setHtml(html)
    doc.print_(printer)


def handle_route_barcode_scan(
    parent: Optional[QWidget],
    data_manager: Any,
    raw_scan: str,
    printed_by: str = "",
) -> bool:
    """Lookup a scanned RT-... barcode and auto-print its Feuille de Route (print-only)."""
    from api.driver_portal import get_route_by_code, mark_route_sheet_printed

    db = getattr(data_manager, "db", None)
    if not db:
        QMessageBox.warning(parent, "خطأ", "قاعدة البيانات غير متاحة حالياً.")
        return False

    route = get_route_by_code(db, raw_scan)
    if not route:
        QMessageBox.warning(
            parent,
            "جولة غير موجودة",
            f"لم يتم العثور على جولة بالرمز:\n{raw_scan}",
        )
        return False

    code = str(route.get("Route_Code") or raw_scan)
    status = str(route.get("Status") or "").upper()
    if status == "OPEN":
        QMessageBox.warning(
            parent,
            "جولة غير محجوزة",
            f"الجولة {code} مازالت مفتوحة ولم يقبلها أي سائق بعد.",
        )
        return False
    if status == "CANCELLED":
        QMessageBox.warning(
            parent,
            "جولة ملغاة",
            f"الجولة {code} ملغاة ولا يمكن طباعتها.",
        )
        return False

    prev_count = int(route.get("Sheet_Print_Count") or 0)
    if prev_count > 0:
        prev_at = str(route.get("Sheet_Printed_At") or "—")[:16]
        prev_by = str(route.get("Sheet_Printed_By") or "—")
        ans = QMessageBox.question(
            parent,
            "نسخة مكررة",
            f"هذه الجولة ({code}) طُبعت مسبقاً {prev_count} مرة.\n"
            f"آخر طباعة: {prev_at} بواسطة {prev_by}\n\n"
            f"هل تريد طباعة نسخة إضافية (COPIE #{prev_count + 1})؟",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return False
        copy_label = f"COPIE #{prev_count + 1}"
    else:
        copy_label = "ORIGINAL"

    enriched = _enrich_stops_from_db(db, route.get("stops") or [])
    be_slips = _fetch_pending_be_slips(db)
    html = build_route_sheet_html(
        route,
        enriched=enriched,
        be_slips=be_slips,
        copy_label=copy_label,
        printed_by=printed_by,
    )
    try:
        print_html_direct(html, job_name=f"Feuille_Route_{code}")
    except Exception as exc:
        QMessageBox.warning(
            parent,
            "تعذرت الطباعة",
            f"فشلت طباعة ورقة الجولة {code} على الطابعة الافتراضية:\n{exc}",
        )
        return False

    mark_route_sheet_printed(db, int(route["Route_ID"]), printed_by=printed_by)
    drv_name = str(route.get("Claimed_By_Name") or "—")
    QMessageBox.information(
        parent,
        "تمت طباعة الجولة",
        f"تم إرسال ورقة الجولة ({code} — {copy_label}) إلى الطابعة بنجاح.\n"
        f"السائق: {drv_name}\n\n"
        f"ملاحظة: حالة المخزون لم تتغير — يرجى تأكيد خروج السلع والسيريات من Sortie de Magasin.",
    )
    return True
