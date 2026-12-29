# -*- coding: utf-8 -*-
"""Bilingual (French + Arabic) A4 PDF export & direct print via Qt HarfBuzz."""

import html
import os
from typing import Any, Dict, Optional

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from database.commercial_document_manager import DOC_TYPES

_PAYMENT_LABELS = {
    "ESPECES": "Espèces / نقدًا",
    "CHEQUE": "Chèque / شيك",
    "VIREMENT": "Virement bancaire / تحويل بنكي",
    "TERME": "À terme / لأجل",
}


def _fmt(val: Any) -> str:
    try:
        return f"{float(val or 0):,.2f}".replace(",", " ")
    except (TypeError, ValueError):
        return "0.00"


def _esc(val: Any) -> str:
    return html.escape(str(val or ""))


def _int_to_fr(n: int) -> str:
    """Minimal, accurate French integer-to-words converter for Algerian Dinar invoices."""
    units = [
        "zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf",
        "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize",
    ]
    tens = ["", "dix", "vingt", "trente", "quarante", "cinquante", "soixante", "soixante", "quatre-vingt", "quatre-vingt"]
    if n < 17:
        return units[n]
    if n < 20:
        return f"dix-{units[n - 10]}"
    if n < 70:
        q, r = divmod(n, 10)
        if r == 0:
            return tens[q]
        return f"{tens[q]} et un" if r == 1 else f"{tens[q]}-{units[r]}"
    if n < 80:
        r = n - 60
        return f"soixante et onze" if r == 11 else f"soixante-{_int_to_fr(r)}"
    if n < 100:
        r = n - 80
        return "quatre-vingts" if r == 0 else f"quatre-vingt-{_int_to_fr(r)}"
    if n < 1000:
        q, r = divmod(n, 100)
        head = "cent" if q == 1 else f"{units[q]} cent{'s' if r == 0 else ''}"
        return head if r == 0 else f"{head} {_int_to_fr(r)}"
    if n < 1_000_000:
        q, r = divmod(n, 1000)
        head = "mille" if q == 1 else f"{_int_to_fr(q)} mille"
        return head if r == 0 else f"{head} {_int_to_fr(r)}"
    q, r = divmod(n, 1_000_000)
    head = "un million" if q == 1 else f"{_int_to_fr(q)} millions"
    return head if r == 0 else f"{head} {_int_to_fr(r)}"


def amount_to_french_words(amount: Any) -> str:
    try:
        val = max(0.0, float(amount or 0))
    except (TypeError, ValueError):
        val = 0.0
    dinars = int(val)
    centimes = int(round((val - dinars) * 100))
    text = f"{_int_to_fr(dinars).capitalize()} dinar{'s' if dinars > 1 else ''} algérien{'s' if dinars > 1 else ''}"
    if centimes > 0:
        text += f" et {_int_to_fr(centimes)} centime{'s' if centimes > 1 else ''}"
    return text + "."


def _load_company_info(data_manager) -> Dict[str, str]:
    info = {
        "name": "StockLam",
        "address": "",
        "phone": "",
        "rc": "",
        "nif": "",
        "nis": "",
        "ai": "",
    }
    if not data_manager or not hasattr(data_manager, "company_settings"):
        return info
    try:
        cs = data_manager.company_settings
        raw = None
        if hasattr(cs, "get_settings"):
            raw = cs.get_settings()
        elif hasattr(cs, "get_company_info"):
            raw = cs.get_company_info()
        if isinstance(raw, dict):
            info["name"] = str(raw.get("company_name") or raw.get("Company_Name") or raw.get("name") or info["name"])
            info["address"] = str(raw.get("address") or raw.get("Address") or "")
            info["phone"] = str(raw.get("phone") or raw.get("Phone") or "")
            info["rc"] = str(raw.get("rc") or raw.get("RC") or raw.get("commercial_reg") or "")
            info["nif"] = str(raw.get("nif") or raw.get("NIF") or raw.get("tax_id") or "")
            info["nis"] = str(raw.get("nis") or raw.get("NIS") or "")
            info["ai"] = str(raw.get("ai") or raw.get("AI") or "")
    except Exception:
        pass
    return info


def build_document_html(doc: Dict[str, Any], company: Dict[str, str]) -> str:
    dtype = str(doc.get("Doc_Type") or "PROFORMA").upper()
    _, fr_title, ar_title = DOC_TYPES.get(dtype, ("DOC", "Document Commercial", "وثيقة تجارية"))
    doc_num = _esc(doc.get("Doc_Number") or "")
    doc_date = _esc(str(doc.get("Doc_Date") or "")[:10])
    pay_mode = _PAYMENT_LABELS.get(str(doc.get("Payment_Mode") or "ESPECES").upper(), str(doc.get("Payment_Mode") or ""))
    src_num = str(doc.get("Source_Doc_Number") or "").strip()

    comp_meta = []
    if company.get("address"):
        comp_meta.append(_esc(company["address"]))
    if company.get("phone"):
        comp_meta.append(f"Tél : <span dir='ltr'>{_esc(company['phone'])}</span>")
    fiscal_parts = []
    if company.get("rc"):
        fiscal_parts.append(f"RC : {_esc(company['rc'])}")
    if company.get("nif"):
        fiscal_parts.append(f"NIF : {_esc(company['nif'])}")
    if company.get("nis"):
        fiscal_parts.append(f"NIS : {_esc(company['nis'])}")
    if company.get("ai"):
        fiscal_parts.append(f"AI : {_esc(company['ai'])}")
    if fiscal_parts:
        comp_meta.append(" &nbsp;|&nbsp; ".join(fiscal_parts))

    client_meta = []
    if doc.get("Client_Address"):
        client_meta.append(f"Adresse / العنوان : {_esc(doc['Client_Address'])}")
    if doc.get("Client_Phone"):
        client_meta.append(f"Tél / الهاتف : <span dir='ltr'>{_esc(doc['Client_Phone'])}</span>")
    c_fiscal = []
    if doc.get("Client_RC"):
        c_fiscal.append(f"RC : {_esc(doc['Client_RC'])}")
    if doc.get("Client_NIF"):
        c_fiscal.append(f"NIF : {_esc(doc['Client_NIF'])}")
    if doc.get("Client_NIS"):
        c_fiscal.append(f"NIS : {_esc(doc['Client_NIS'])}")
    if doc.get("Client_AI"):
        c_fiscal.append(f"AI : {_esc(doc['Client_AI'])}")
    if c_fiscal:
        client_meta.append(" &nbsp;|&nbsp; ".join(c_fiscal))

    rows_html = []
    for idx, ln in enumerate(doc.get("lines") or [], start=1):
        bg = "#F8FAFC" if idx % 2 == 0 else "#FFFFFF"
        disc = float(ln.get("Discount_Pct") or ln.get("discount_pct") or 0)
        disc_str = f"{disc:.1f}%" if disc > 0 else "—"
        rows_html.append(
            f"""
            <tr style="background-color:{bg};">
                <td style="text-align:center; padding:6px; border:1px solid #CBD5E1;">{idx}</td>
                <td style="padding:6px; border:1px solid #CBD5E1;">{_esc(ln.get('Designation') or ln.get('designation') or '')}</td>
                <td style="text-align:center; padding:6px; border:1px solid #CBD5E1;">{_esc(ln.get('Unit_Label') or ln.get('unit_label') or 'U')}</td>
                <td style="text-align:center; padding:6px; border:1px solid #CBD5E1;"><span dir="ltr">{_fmt(ln.get('Quantity') if ln.get('Quantity') is not None else ln.get('quantity'))}</span></td>
                <td style="text-align:right; padding:6px; border:1px solid #CBD5E1;"><span dir="ltr">{_fmt(ln.get('Unit_Price_HT') if ln.get('Unit_Price_HT') is not None else ln.get('unit_price_ht'))}</span></td>
                <td style="text-align:center; padding:6px; border:1px solid #CBD5E1;">{disc_str}</td>
                <td style="text-align:right; padding:6px; border:1px solid #CBD5E1; font-weight:bold;"><span dir="ltr">{_fmt(ln.get('Line_Total_HT') if ln.get('Line_Total_HT') is not None else ln.get('line_total_ht'))}</span></td>
            </tr>
            """
        )

    apply_tva = bool(doc.get("Apply_TVA"))
    tva_rate = float(doc.get("TVA_Rate") or 19.0)
    apply_timbre = bool(doc.get("Apply_Timbre"))
    totals_rows = [
        f"""
        <tr>
            <td style="padding:6px 10px; border:1px solid #CBD5E1; font-weight:bold;">Total HT / المجموع خارج الرسم</td>
            <td style="padding:6px 10px; border:1px solid #CBD5E1; text-align:right; font-weight:bold;"><span dir="ltr">{_fmt(doc.get('Total_HT'))} DA</span></td>
        </tr>
        """
    ]
    if apply_tva:
        totals_rows.append(
            f"""
            <tr>
                <td style="padding:6px 10px; border:1px solid #CBD5E1;">TVA ({tva_rate:.0f}%) / الرسم على القيمة المضافة</td>
                <td style="padding:6px 10px; border:1px solid #CBD5E1; text-align:right;"><span dir="ltr">{_fmt(doc.get('Total_TVA'))} DA</span></td>
            </tr>
            """
        )
    if apply_timbre:
        totals_rows.append(
            f"""
            <tr>
                <td style="padding:6px 10px; border:1px solid #CBD5E1;">Timbre Fiscal / الطابع الجبائي</td>
                <td style="padding:6px 10px; border:1px solid #CBD5E1; text-align:right;"><span dir="ltr">{_fmt(doc.get('Timbre_Amount'))} DA</span></td>
            </tr>
            """
        )
    totals_rows.append(
        f"""
        <tr style="background-color:#0F766E; color:#FFFFFF;">
            <td style="padding:8px 10px; border:1px solid #0F766E; font-weight:bold; font-size:12pt;">Total TTC / المجموع بكل الرسوم</td>
            <td style="padding:8px 10px; border:1px solid #0F766E; text-align:right; font-weight:bold; font-size:12pt;"><span dir="ltr">{_fmt(doc.get('Total_TTC'))} DA</span></td>
        </tr>
        """
    )

    ref_line = f"<div style='font-size:9pt; color:#475569; margin-top:3px;'>Réf. origine / مرجع : <b>{_esc(src_num)}</b></div>" if src_num else ""
    stock_badge = (
        "<div style='font-size:8.5pt; color:#0F766E; margin-top:3px;'>✓ Stock déduit / تم خصم المخزون</div>"
        if doc.get("Stock_Deducted")
        else ""
    )
    notes_html = (
        f"""
        <div style="margin-top:12px; padding:8px 10px; background:#F8FAFC; border:1px solid #E2E8F0; font-size:9pt; color:#334155;">
            <b>Notes / ملاحظات :</b> {_esc(doc.get('Notes'))}
        </div>
        """
        if str(doc.get("Notes") or "").strip()
        else ""
    )

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <style>
            body {{ font-family: 'Cairo', 'Segoe UI', 'Arial', sans-serif; color: #0F172A; font-size: 9.5pt; }}
            table {{ border-collapse: collapse; width: 100%; }}
        </style>
    </head>
    <body>
        <table style="border-bottom:3px solid #0F766E; margin-bottom:14px;">
            <tr>
                <td style="width:58%; vertical-align:top; padding-bottom:10px;">
                    <div style="font-size:16pt; font-weight:bold; color:#0F766E;">{_esc(company.get('name') or 'StockLam')}</div>
                    <div style="font-size:8.5pt; color:#475569; margin-top:4px;">{'<br>'.join(comp_meta)}</div>
                </td>
                <td style="width:42%; text-align:right; vertical-align:top; padding-bottom:10px;">
                    <div style="font-size:13pt; font-weight:bold; color:#0F172A;">{_esc(fr_title)}</div>
                    <div style="font-size:12pt; font-weight:bold; color:#0F766E;">{_esc(ar_title)}</div>
                    <div style="font-size:10pt; margin-top:4px;">N° : <b dir="ltr">{doc_num}</b></div>
                    <div style="font-size:9pt; color:#475569;">Date / التاريخ : <b dir="ltr">{doc_date}</b></div>
                    {ref_line}
                    {stock_badge}
                </td>
            </tr>
        </table>

        <table style="margin-bottom:14px;">
            <tr>
                <td style="background:#F0FDFA; border:1px solid #99F6E4; padding:10px 12px;">
                    <div style="font-size:9pt; font-weight:bold; color:#0F766E; margin-bottom:3px;">CLIENT / الزبون</div>
                    <div style="font-size:11pt; font-weight:bold; color:#0F172A;">{_esc(doc.get('Client_Name') or '—')}</div>
                    <div style="font-size:8.5pt; color:#334155; margin-top:3px;">{'<br>'.join(client_meta) if client_meta else '—'}</div>
                    <div style="font-size:8.5pt; color:#475569; margin-top:4px;"><b>Mode de paiement / طريقة الدفع :</b> {_esc(pay_mode)}</div>
                </td>
            </tr>
        </table>

        <table style="margin-bottom:14px;">
            <thead>
                <tr style="background-color:#0F172A; color:#FFFFFF;">
                    <th style="width:6%; padding:7px; border:1px solid #0F172A;">N°</th>
                    <th style="width:42%; padding:7px; border:1px solid #0F172A; text-align:left;">Désignation / البيان</th>
                    <th style="width:8%; padding:7px; border:1px solid #0F172A;">U</th>
                    <th style="width:10%; padding:7px; border:1px solid #0F172A;">Qté / الكمية</th>
                    <th style="width:14%; padding:7px; border:1px solid #0F172A; text-align:right;">P.U. HT</th>
                    <th style="width:7%; padding:7px; border:1px solid #0F172A;">Rem.</th>
                    <th style="width:13%; padding:7px; border:1px solid #0F172A; text-align:right;">Total HT</th>
                </tr>
            </thead>
            <tbody>
                {''.join(rows_html)}
            </tbody>
        </table>

        <table style="margin-top:8px;">
            <tr>
                <td style="width:52%; vertical-align:top; padding-right:14px;">
                    {notes_html}
                </td>
                <td style="width:48%; vertical-align:top;">
                    <table>
                        {''.join(totals_rows)}
                    </table>
                </td>
            </tr>
        </table>

        <div style="margin-top:12px; padding:8px 12px; background:#F8FAFC; border-left:3px solid #0F766E; font-size:9.5pt; color:#0F172A;">
            <b>Arrêté le présent document à la somme de / حُدّد المبلغ بـ :</b><br>
            <i>{_esc(amount_to_french_words(doc.get('Total_TTC')))}</i>
        </div>

        <table style="margin-top:36px;">
            <tr>
                <td style="width:50%; text-align:center; padding-top:12px; border-top:1px dashed #94A3B8; font-size:9.5pt; font-weight:bold; color:#334155;">
                    Le Fournisseur / المورّد (Cachet &amp; Signature)
                </td>
                <td style="width:50%; text-align:center; padding-top:12px; border-top:1px dashed #94A3B8; font-size:9.5pt; font-weight:bold; color:#334155;">
                    Le Client / الزبون (Bon pour accord)
                </td>
            </tr>
        </table>
    </body>
    </html>
    """


def _configure_a4_printer(printer: QPrinter) -> None:
    layout = QPageLayout(
        QPageSize(QPageSize.A4),
        QPageLayout.Portrait,
        QMarginsF(10, 10, 10, 10),
        QPageLayout.Millimeter,
    )
    printer.setPageLayout(layout)


def export_document_to_pdf(
    data_manager,
    doc: Dict[str, Any],
    parent: Optional[QWidget] = None,
    output_path: Optional[str] = None,
) -> Optional[str]:
    default_name = f"{doc.get('Doc_Number') or 'document'}.pdf"
    if not output_path:
        output_path, _ = QFileDialog.getSaveFileName(
            parent,
            "Exporter en PDF / تصدير PDF",
            default_name,
            "PDF Files (*.pdf)",
        )
    if not output_path:
        return None
    company = _load_company_info(data_manager)
    html_content = build_document_html(doc, company)
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(output_path)
    _configure_a4_printer(printer)
    text_doc = QTextDocument()
    text_doc.setHtml(html_content)
    text_doc.print_(printer)
    if parent and os.path.exists(output_path):
        QMessageBox.information(
            parent,
            "PDF Exporté / تم التصدير",
            f"Fichier créé avec succès :\n{output_path}",
        )
    return output_path


def print_document_directly(
    data_manager,
    doc: Dict[str, Any],
    parent: Optional[QWidget] = None,
) -> bool:
    printer = QPrinter(QPrinter.HighResolution)
    _configure_a4_printer(printer)
    dlg = QPrintDialog(printer, parent)
    dlg.setWindowTitle("Imprimer / طباعة الوثيقة")
    if dlg.exec() != QPrintDialog.Accepted:
        return False
    company = _load_company_info(data_manager)
    html_content = build_document_html(doc, company)
    text_doc = QTextDocument()
    text_doc.setHtml(html_content)
    text_doc.print_(printer)
    return True
