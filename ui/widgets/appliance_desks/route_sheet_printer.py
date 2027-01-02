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

from PySide6.QtCore import QMarginsF, QRectF, QSizeF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QTextDocument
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
                           o.Delivery_Address, o.Delivery_Phone, o.Delivery_Cost_Payer, o.Total_Amount_TTC,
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
                        "payer": str(o.get("Delivery_Cost_Payer") or "CLIENT").upper(),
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
                               COALESCE(l.Quantity_Dispatched, 0) AS Quantity_Dispatched,
                               COALESCE(l.Fulfillment_Source, 'TAHER') AS Fulfillment_Source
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
        "<td align='center' valign='middle' style='font-size:15pt;color:#334155;'>&#9744;</td>"
    )

    rows_html: List[str] = []
    stops = route.get("stops") or []
    total_stops = len(stops)
    live_cod_sum = 0.0
    live_fee_sum = 0.0
    collect_stops_count = 0
    pl_stops_count = 0
    import re as _re

    # Crisp, readable typography — print_html_direct() auto-fits height to EXACTLY 1 A4 page!
    is_dense = (total_stops + len(be_slips)) >= 9
    tbl_pad = "4" if is_dense else "6"
    body_fs = "8.8pt" if is_dense else "9.4pt"
    bc_h = "38" if is_dense else "46"

    for idx, s in enumerate(stops, start=1):
        onum_raw = str(s.get("order_number") or "").strip()
        enr = enriched.get(onum_raw) or {}
        onum = _html.escape(onum_raw or "—")
        zone = _html.escape(str(s.get("zone") or ""))
        cli = _html.escape(str(s.get("client_name") or ""))
        tel = _html.escape(str(s.get("client_phone") or enr.get("phone") or "—"))
        addr = _html.escape(str(s.get("address") or enr.get("address") or "—"))
        pay_lbl_raw = str(s.get("pay_label") or "—")
        notes_raw = str(enr.get("notes") or "")
        payer_up = str(enr.get("payer") or s.get("payer") or "CLIENT").upper()
        load_seq = total_stops - idx + 1

        # 1) Determine exact PL / COD goods balance for THIS stop
        stop_rem = enr.get("rem_due")
        if stop_rem is None:
            _m_cod = _re.search(r"(\d[\d\s,]*)\s*DA", pay_lbl_raw)
            if _m_cod and ("PL" in pay_lbl_raw.upper() or "متبقي" in pay_lbl_raw or "تحصيل" in pay_lbl_raw or "RESTE" in pay_lbl_raw.upper() or "COD" in pay_lbl_raw.upper()):
                try:
                    stop_rem = float(_m_cod.group(1).replace(" ", "").replace(",", ""))
                except Exception:
                    stop_rem = 0.0
            else:
                stop_rem = 0.0
        stop_rem = max(0.0, float(stop_rem or 0.0))

        # 2) Determine exact delivery fee to collect from buyer ([TRANSPORT_FEE:X] when payer != MAGASIN)
        stop_fee = 0.0
        if payer_up != "MAGASIN":
            _m_fee = _re.search(r"\[TRANSPORT_FEE:(\d+)\]", notes_raw)
            if _m_fee:
                stop_fee = float(_m_fee.group(1))
            elif s.get("transport_fee_da") is not None:
                try:
                    stop_fee = max(0.0, float(s.get("transport_fee_da") or 0.0))
                except Exception:
                    stop_fee = 0.0

        stop_collect = stop_rem + stop_fee
        if stop_rem > 0.01:
            live_cod_sum += stop_rem
            pl_stops_count += 1
        if stop_fee > 0.01:
            live_fee_sum += stop_fee

        if stop_collect > 0.01:
            collect_stops_count += 1
            # Show ONLY the single total to collect — NEVER expose transport fee breakdown to the driver
            pay_cell = (
                f"<td align='center' valign='middle' dir='ltr' style='background:#FEE2E2;border:2px solid #DC2626;padding:4px;'>"
                f"<div style='font-size:8.5pt;color:#991B1B;font-weight:bold;'>تحصيل</div>"
                f"<div style='font-size:12.5pt;color:#991B1B;font-weight:900;'>{_fmt_da(stop_collect)}</div>"
                f"</td>"
            )
            row_bg = "#FFFBEB"
        else:
            free_lbl = "✓ خالص"
            pay_cell = (
                f"<td align='center' valign='middle' style='background:#ECFDF5;padding:4px;'>"
                f"<div style='color:#065F46;font-size:9.5pt;font-weight:bold;'>{free_lbl}</div>"
                f"<div dir='ltr' style='color:#047857;font-size:8.5pt;'>0 DA</div>"
                f"</td>"
            )
            row_bg = "#FFFFFF" if idx % 2 == 1 else "#F8FAFC"

        parts: List[str] = []
        for ln in (enr.get("items") or []):
            rem_q = max(0, int(ln.get("Quantity_Ordered") or 0) - int(ln.get("Quantity_Dispatched") or 0))
            if rem_q <= 0:
                rem_q = int(ln.get("Quantity_Ordered") or 1)
            f_src = str(ln.get("Fulfillment_Source") or "TAHER").strip().upper()
            src_tag = ""
            if f_src == "ETS_KENIOUA":
                src_tag = " <b style='color:#92400E;background:#FEF3C7;'>&nbsp;★ مخزن بوشرقة&nbsp;</b>"
            elif f_src == "JIJEL_CASINO":
                src_tag = " <b style='color:#1E40AF;background:#DBEAFE;'>&nbsp;★ محل جيجل&nbsp;</b>"
            parts.append(f"<b>• {_html.escape(str(ln.get('Product_Name') or ''))}</b> <b style='color:#0F766E;'>×{rem_q}</b>{src_tag}")
        if "[BACS_GAZ_NATUREL]" in notes_raw:
            parts.append("<b style='color:#B45309;'>[غاز طبيعي]</b>")
        elif "[BACS_BOUTEILLE]" in notes_raw:
            parts.append("<b style='color:#0F766E;'>[غاز القارورة]</b>")
        if "[URGENT]" in notes_raw:
            parts.append("<b style='color:#DC2626;'>[★ مستعجل]</b>")
        prods_txt = "<br/>".join(parts) if parts else "—"

        rows_html.append(
            f"<tr style='background:{row_bg};'>"
            f"{checkbox_cell}"
            f"<td align='center' valign='middle' style='background:#EFF6FF;border-left:1.5px solid #93C5FD;border-right:1.5px solid #93C5FD;'>"
            f"<div style='color:#1E3A8A;font-size:13pt;font-weight:900;'>{idx}</div>"
            f"<div style='color:#0369A1;font-size:8.2pt;font-weight:bold;'>تحميل #{load_seq}</div>"
            f"</td>"
            f"<td align='center' valign='middle'>"
            f"<div dir='ltr' style='font-size:9.5pt;font-weight:900;color:#0F172A;'>{onum}</div>"
            f"<div style='font-size:8.5pt;color:#0F766E;font-weight:bold;margin-top:2px;'>{zone}</div>"
            f"</td>"
            f"<td valign='middle'>"
            f"<div style='font-size:9.5pt;font-weight:900;color:#0F172A;'>{cli}</div>"
            f"<div dir='ltr' style='font-size:9.2pt;color:#1D4ED8;font-weight:bold;text-align:right;'>{tel}</div>"
            f"<div style='font-size:8.3pt;color:#334155;'>{addr}</div>"
            f"</td>"
            f"<td valign='middle' style='font-size:8.8pt;line-height:1.35;'>{prods_txt}</td>"
            f"{pay_cell}"
            f"</tr>"
        )

    for sl in be_slips:
        sref = _html.escape(str(sl.get("Slip_Ref") or ""))
        src = _html.escape(str(sl.get("Source_Short") or ""))
        saddr = _html.escape(str(sl.get("Source_Address") or "—"))
        its = "<br/>".join(
            f"<b>• {_html.escape(str(it.get('name') or ''))}</b> ×{int(it.get('qty') or 1)}"
            for it in (sl.get("items") or [])
        )
        rows_html.append(
            f"<tr style='background:#DCFCE7;'>"
            f"{checkbox_cell}"
            f"<td align='center' valign='middle'><b>BE</b></td>"
            f"<td align='center' valign='middle'><div dir='ltr'><b>{sref}</b></div><div>{src}</div></td>"
            f"<td valign='middle'><b>جلب من المخزن</b><br/><span style='font-size:8.2pt;'>{saddr}</span></td>"
            f"<td valign='middle' style='font-size:8.6pt;'>{its or '—'}</td>"
            f"<td align='center' valign='middle'><b>إرجاع للمتجر</b></td>"
            f"</tr>"
        )

    # Prefer live sum if enriched; otherwise fall back to board COD_Total_DA
    final_cod_val = live_cod_sum if (enriched or live_cod_sum > 0) else float(route.get("COD_Total_DA") or 0.0)
    final_fee_val = live_fee_sum
    final_grand_val = final_cod_val + final_fee_val
    cod_total = _fmt_da(final_cod_val)
    fee_total = _fmt_da(final_fee_val)
    grand_total = _fmt_da(final_grand_val)
    cod_box_bg = "#FEE2E2" if final_grand_val > 0.01 else "#ECFDF5"
    cod_box_bc = "#DC2626" if final_grand_val > 0.01 else "#10B981"
    cod_box_fg = "#991B1B" if final_grand_val > 0.01 else "#065F46"

    bc_uri = _make_code128_data_uri(str(route.get("Route_Code") or ""))
    bc_html = (
        f"<div style='text-align:center;margin-top:6px;'>"
        f"<img src='{bc_uri}' height='{bc_h}'/>"
        f"</div>"
        if bc_uri
        else f"<div style='text-align:center;margin-top:6px;font-weight:bold;' dir='ltr'>{code}</div>"
    )

    return f"""
    <html dir='rtl'>
    <body style='font-family: Cairo, Segoe UI, Arial; font-size: {body_fs}; color: #0F172A; margin:0; padding:0;'>
      <table width='100%' cellspacing='0' cellpadding='0' style='border-bottom:3px solid #0F766E;padding-bottom:5px;margin-bottom:8px;'>
        <tr>
          <td style='text-align:right;vertical-align:middle;'>
            <div style='margin:0;color:#0F766E;font-size:16pt;font-weight:900;'>ورقة الجولة والتحميل — Feuille de Route &amp; Chargement</div>
            <div style='font-size:9.2pt;color:#334155;margin-top:2px;'>
              <b dir='ltr' style='color:#0F172A;'>{code}</b> &nbsp;|&nbsp; {corridor} &nbsp;|&nbsp; {period} &nbsp;|&nbsp; {load_type} &nbsp;|&nbsp; <span dir='ltr'>{now_str}</span> • {by_str}
            </div>
          </td>
          <td style='text-align:left;vertical-align:middle;' width='19%'>
            <table cellspacing='0' cellpadding='5' style='background:{badge_bg};color:#FFFFFF;'><tr><td align='center' style='font-weight:900;font-size:10pt;white-space:nowrap;'>&nbsp;{copy_label}&nbsp;</td></tr></table>
          </td>
        </tr>
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='6' style='border-collapse:collapse;border:1.5px solid #CBD5E1;margin-bottom:8px;'>
        <tr>
          <td width='36%' style='background:#F8FAFC;' valign='middle'>
            <div style='font-size:8pt;color:#475569;'>السائق / الناقل</div>
            <div style='font-size:11.5pt;font-weight:900;color:#0F172A;'>{drv_disp}</div>
            <div style='font-size:8.5pt;color:#334155;margin-top:2px;'><b>{total_stops}</b> محطات • منها <b>{collect_stops_count}</b> للتحصيل</div>
          </td>
          <td width='22%' align='center' valign='middle' dir='ltr' style='background:#E0F2FE;border:2px solid #0284C7;'>
            <div style='font-size:8.5pt;color:#0369A1;font-weight:bold;'>أجرة السائق</div>
            <div style='font-size:15pt;font-weight:900;color:#0C4A6E;'>{drv_fee}</div>
          </td>
          <td width='42%' align='center' valign='middle' dir='ltr' style='background:{cod_box_bg};border:3px solid {cod_box_bc};'>
            <div style='font-size:9pt;color:{cod_box_fg};font-weight:bold;'>★ المطلوب تحصيله وإرجاعه للصندوق</div>
            <div style='font-size:18pt;font-weight:900;color:{cod_box_fg};'>{grand_total}</div>
          </td>
        </tr>
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='{tbl_pad}' style='border-collapse:collapse;border:1.5px solid #334155;'>
        <tr style='background:#0F172A;color:#FFFFFF;font-size:9.4pt;font-weight:bold;'>
          <th width='4%' style='padding:6px 2px;'>تم</th>
          <th width='9%' style='padding:6px 2px;background:#1E3A8A;'>نزول / تحميل</th>
          <th width='12%' style='padding:6px 3px;'>البون والمنطقة</th>
          <th width='26%' style='padding:6px 4px;'>الزبون / الهاتف / العنوان</th>
          <th width='32%' style='padding:6px 4px;'>السلع والملاحظات</th>
          <th width='17%' style='padding:6px 3px;background:#991B1B;font-size:10pt;'>★ التحصيل</th>
        </tr>
        {''.join(rows_html) if rows_html else "<tr><td colspan='6' align='center' style='padding:12px;'>لا توجد محطات مسجلة</td></tr>"}
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='6' style='border-collapse:collapse;margin-top:8px;background:#F8FAFC;font-size:9.5pt;'>
        <tr>
          <td width='56%' valign='middle'><b>تسوية العودة:</b> المبلغ المُحصَّل فعلياً: &nbsp;&nbsp; <span dir='ltr'><b>________________ DA</b></span></td>
          <td width='44%' align='center' valign='middle' dir='ltr' style='background:{cod_box_bg};border:2px solid {cod_box_bc};'><b>المطلوب مطابقته: <span style='color:{cod_box_fg};font-size:13pt;'>{grand_total}</span></b></td>
        </tr>
      </table>

      <table width='100%' cellspacing='0' cellpadding='8' style='margin-top:12px;font-size:9pt;'>
        <tr>
          <td width='33%' align='center' style='border-top:1.5px dashed #64748B;'><b>توقيع السائق (التحميل)</b></td>
          <td width='33%' align='center' style='border-top:1.5px dashed #64748B;'><b>توقيع أمين المخزن</b></td>
          <td width='34%' align='center' style='border-top:1.5px dashed #64748B;'><b>توقيع الصندوق (استلام {grand_total})</b></td>
        </tr>
      </table>

      <div style='font-size:7.8pt;color:#64748B;margin-top:4px;text-align:center;'>
        ترتيب التحميل <b>(#N)</b> عكس ترتيب النزول — يُحمَّل رقم <b>#1</b> في عمق الشاحنة أولاً. طباعة الورقة لا تغيّر حالة المخزون.
      </div>
      {bc_html}
    </body>
    </html>
    """


def print_html_direct(html: str, job_name: str = "Route_Sheet") -> None:
    """Print HTML straight to the default OS printer, guaranteed to fit EXACTLY 1 A4 page."""
    printer = QPrinter(QPrinter.HighResolution)
    printer.setDocName(job_name)
    printer.setPageLayout(
        QPageLayout(
            QPageSize(QPageSize.A4),
            QPageLayout.Portrait,
            QMarginsF(6, 5, 6, 5),
            QPageLayout.Millimeter,
        )
    )
    page_rect_px = printer.pageRect(QPrinter.DevicePixel)
    target_w = float(page_rect_px.width())
    target_h = float(page_rect_px.height())

    # Lay out the HTML at a clean fixed CSS width (740px ≈ crisp A4 proportions)
    layout_w = 740.0
    doc = QTextDocument()
    doc.setDocumentMargin(4)
    doc.setTextWidth(layout_w)
    doc.setHtml(html)
    doc_h = max(1.0, float(doc.size().height()))

    # Uniformly fit to 1 single A4 page (never spill to Page 2!)
    scale_w = target_w / layout_w
    scale_h = target_h / doc_h
    scale = min(scale_w, scale_h)

    painter = QPainter()
    if not painter.begin(printer):
        # Fallback to native doc.print_ if painter cannot open printer
        doc.setPageSize(QSizeF(target_w, target_h))
        doc.print_(printer)
        return
    try:
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        # Center horizontally if constrained by height
        x_offset = max(0.0, (target_w - layout_w * scale) / 2.0)
        painter.translate(x_offset, 0.0)
        painter.scale(scale, scale)
        doc.drawContents(painter, QRectF(0.0, 0.0, layout_w, doc_h))
    finally:
        painter.end()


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
