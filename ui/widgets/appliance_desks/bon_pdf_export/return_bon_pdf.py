# -*- coding: utf-8 -*-
"""Clean printable A4 RTL Arabic/French PDF generator for Bon de Retour (BR-RET-...)."""

from __future__ import annotations

import base64
import html as _html
import io
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter


def _fmt_da(amount: Any) -> str:
    try:
        val = float(amount or 0.0)
    except Exception:
        val = 0.0
    # Use commas (NOT spaces) so Qt QTextDocument RTL never flips digit groups
    if abs(val - round(val)) < 0.01:
        return f"{int(round(val)):,} DA"
    return f"{val:,.2f} DA"


def _make_barcode_uri(code: str) -> str:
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
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return ""


def _cond_label(cond: str) -> str:
    c = str(cond or "").upper()
    if c in ("LIKE_NEW_RESTOCK", "MINOR_BLEMISH_RESTOCK"):
        return "<span style='color:#065F46;font-weight:bold;'>سليمة — عادت للمخزون (IN_STOCK)</span>"
    if c == "DEFECTIVE_NEEDS_SAV":
        return "<span style='color:#92400E;font-weight:bold;'>معطوبة — صيانة (SAV)</span>"
    return "<span style='color:#991B1B;font-weight:bold;'>تالفة — إتلاف (Waste)</span>"


def build_return_bon_html(
    return_bond_number: str,
    order_number: str,
    client_name: str,
    client_phone: str,
    invoice_label: str,
    return_mode: str,
    reason: str,
    items: List[Dict[str, Any]],
    original_total: float = 0.0,
    return_total: float = 0.0,
    approved_by: str = "",
    refund_mode: str = "WALLET",
) -> str:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    br_no = _html.escape(str(return_bond_number or "BR-RET-0001"))
    ord_no = _html.escape(str(order_number or "—"))
    cli_nm = _html.escape(str(client_name or "—"))
    cli_ph = _html.escape(str(client_phone or "—"))
    inv_lbl = _html.escape(str(invoice_label or "—"))
    rsn = _html.escape(str(reason or "—"))
    adm = _html.escape(str(approved_by or "Admin"))
    mode_txt = "إرجاع كلي (TOTAL)" if str(return_mode).upper() == "TOTAL" else "إرجاع جزئي (PARTIEL)"
    mode_bg = "#991B1B" if str(return_mode).upper() == "TOTAL" else "#B45309"
    net_after = max(0.0, round(float(original_total or 0.0) - float(return_total or 0.0), 2))
    is_cash = str(refund_mode).upper() == "CASH"

    rows_html: List[str] = []
    for idx, it in enumerate(items, start=1):
        nm = _html.escape(str(it.get("name") or f"Produit #{it.get('product_id') or ''}"))
        qty = max(1, int(it.get("quantity") or 1))
        sn = _html.escape(str(it.get("serial_number") or "—"))
        cond_html = _cond_label(str(it.get("inspection_condition") or "LIKE_NEW_RESTOCK"))
        amt = _fmt_da(it.get("unit_credit_value") or 0.0)
        rows_html.append(
            f"<tr>"
            f"<td align='center'><b>{idx}</b></td>"
            f"<td><b>{nm}</b></td>"
            f"<td align='center' dir='ltr'><b>{qty}</b></td>"
            f"<td align='center' dir='ltr'>{sn}</td>"
            f"<td align='center'>{cond_html}</td>"
            f"<td align='center' dir='ltr'><b>{amt}</b></td>"
            f"</tr>"
        )

    bc_uri = _make_barcode_uri(str(return_bond_number or ""))
    bc_html = (
        f"<div style='text-align:center;margin-top:16px;'>"
        f"<img src='{bc_uri}' height='60'/>"
        f"</div>"
        if bc_uri
        else f"<div style='text-align:center;margin-top:14px;font-weight:bold;' dir='ltr'>{br_no}</div>"
    )

    refund_col_hdr = "صُرف كاش مباشر" if is_cash else "المُضاف لمحفظة الزبون"
    refund_col_color = "#991B1B" if is_cash else "#065F46"
    refund_sign = "-" if is_cash else "+"
    footer_note = (
        "تم استرجاع المبلغ نقداً (كاش) مباشرةً من جلسة الكاس المفتوحة (Movement: Refund)."
        if is_cash
        else "الأثر على صندوق الكاس الفعلي: <b dir='ltr'>0 DA</b> — يُقيّد المبلغ كرصيد افتراضي (Versement Virtuel) في محفظة الزبون."
    )

    return f"""
    <html dir='rtl'>
    <body style='font-family: Cairo, Segoe UI, Arial; font-size: 9.5pt; color: #0F172A;'>
      <table width='100%' cellspacing='0' cellpadding='0' style='border-bottom:2.5px solid #BE185D; padding-bottom:8px; margin-bottom:12px;'>
        <tr>
          <td style='text-align:right;'>
            <h1 style='margin:0;color:#9D174D;font-size:17pt;'>سند إرجاع بضاعة — Bon de Retour (RET)</h1>
            <div style='font-size:9.5pt;color:#475569;margin-top:3px;'>مرجع السند: <b dir='ltr'>{br_no}</b> &nbsp;|&nbsp; التاريخ: <span dir='ltr'>{now_str}</span></div>
          </td>
          <td style='text-align:left;vertical-align:top;'>
            <span style='background:{mode_bg};color:#FFFFFF;padding:5px 12px;font-weight:bold;font-size:10pt;'>{mode_txt}</span>
          </td>
        </tr>
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='6' style='border-collapse:collapse;background:#F8FAFC;margin-bottom:12px;'>
        <tr>
          <td width='50%'><b>البون الأصلي (مغلوق):</b> <span dir='ltr'>{ord_no}</span></td>
          <td width='50%'><b>الفاتورة الأصلية:</b> <span dir='ltr'>{inv_lbl}</span></td>
        </tr>
        <tr>
          <td><b>الزبون:</b> {cli_nm}</td>
          <td><b>الهاتف:</b> <span dir='ltr'>{cli_ph}</span></td>
        </tr>
        <tr>
          <td><b>سبب الإرجاع:</b> {rsn}</td>
          <td><b>موافقة المدير:</b> {adm}</td>
        </tr>
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='6' style='border-collapse:collapse;margin-bottom:14px;'>
        <tr style='background:#FEF3C7;color:#92400E;'>
          <th width='5%'>#</th>
          <th width='31%'>المنتج</th>
          <th width='9%'>الكمية</th>
          <th width='16%'>الرقم التسلسلي</th>
          <th width='24%'>حالة الفحص والمخزون</th>
          <th width='15%'>القيمة TTC</th>
        </tr>
        {''.join(rows_html) if rows_html else "<tr><td colspan='6' align='center'>—</td></tr>"}
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='7' style='border-collapse:collapse;background:#ECFDF5;margin-bottom:18px;'>
        <tr>
          <td width='25%' align='center' dir='ltr'><b>المجموع الأصلي للبون</b><br/>{_fmt_da(original_total)}</td>
          <td width='25%' align='center' dir='ltr' style='background:#FEE2E2;'><b>قيمة سند الإرجاع</b><br/><span style='color:#991B1B;font-size:11pt;font-weight:bold;'>-{_fmt_da(return_total)}</span></td>
          <td width='25%' align='center' dir='ltr'><b>الصافي بعد الإرجاع</b><br/><span style='font-size:11pt;font-weight:bold;'>{_fmt_da(net_after)}</span></td>
          <td width='25%' align='center' dir='ltr'><b>{refund_col_hdr}</b><br/><span style='color:{refund_col_color};font-size:11pt;font-weight:bold;'>{refund_sign}{_fmt_da(return_total)}</span></td>
        </tr>
      </table>

      <p style='font-size:8.5pt;color:#475569;text-align:center;margin:6px 0 18px 0;'>
        {footer_note}<br/>
        البون الأصلي <span dir='ltr'>{ord_no}</span> يبقى مغلوقاً وسليماً كمرجع محاسبي دائم.
      </p>

      <table width='100%' cellspacing='0' cellpadding='10' style='margin-top:16px;'>
        <tr>
          <td width='33%' align='center' style='border-top:1px dashed #94A3B8;'><b>توقيع الزبون</b></td>
          <td width='33%' align='center' style='border-top:1px dashed #94A3B8;'><b>توقيع أمين المخزن</b></td>
          <td width='34%' align='center' style='border-top:1px dashed #94A3B8;'><b>توقيع المدير (Admin)</b></td>
        </tr>
      </table>
      {bc_html}
    </body>
    </html>
    """


def export_return_bon_pdf(
    return_bond_number: str,
    order_number: str,
    client_name: str,
    client_phone: str,
    invoice_label: str,
    return_mode: str,
    reason: str,
    items: List[Dict[str, Any]],
    original_total: float = 0.0,
    return_total: float = 0.0,
    approved_by: str = "",
    refund_mode: str = "WALLET",
    output_path: Optional[str] = None,
    open_after: bool = True,
) -> str:
    """Export the clean A4 Bon de Retour PDF and optionally open it."""
    safe_no = "".join(c for c in str(return_bond_number or "BR-RET") if c.isalnum() or c in ("-", "_")) or "BR-RET"
    out = output_path or os.path.join(os.path.expanduser("~"), "Desktop", f"{safe_no}.pdf")
    parent_dir = os.path.dirname(os.path.abspath(out))
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    html = build_return_bon_html(
        return_bond_number=return_bond_number,
        order_number=order_number,
        client_name=client_name,
        client_phone=client_phone,
        invoice_label=invoice_label,
        return_mode=return_mode,
        reason=reason,
        items=items,
        original_total=original_total,
        return_total=return_total,
        approved_by=approved_by,
        refund_mode=refund_mode,
    )
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setPageSize(QPageSize(QPageSize.A4))
    printer.setOutputFileName(out)
    doc = QTextDocument()
    doc.setHtml(html)
    doc.print_(printer)
    if open_after and not os.environ.get("PYTEST_CURRENT_TEST"):
        QDesktopServices.openUrl(QUrl.fromLocalFile(out))
    return out
