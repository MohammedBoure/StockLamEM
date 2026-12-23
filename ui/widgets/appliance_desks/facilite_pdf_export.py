# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/facilite_pdf_export.py
=================================================
Arabic RTL printable Installment Sales Contract & Échéancier PDF generator
(using Qt QTextDocument + QPrinter for crisp connected Arabic rendering).
"""

from __future__ import annotations

import html
import os
from datetime import datetime
from typing import Any, Dict, List

from PySide6.QtCore import QMarginsF, QUrl
from PySide6.QtGui import QDesktopServices, QPageLayout, QPageSize, QPainter, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QFileDialog, QWidget

from database.installment_manager import compute_rip_from_ccp
from ui.formatting import format_money


def _money_ltr(val: float) -> str:
    return f"<span dir='ltr'>\u2066{format_money(val)} DA\u2069</span>"


def _mode_label(code: str) -> str:
    return {
        "CCP_PRELEVEMENT": "اقتطاع شهري آلي — CCP Commercial (Business Cashless)",
        "CCP_VIREMENT": "تحويل شهري عبر CCP / BaridiMob",
        "CASH_MENSUEL": "دفع نقدي شهري في المحل مقابل وصل رسمي",
    }.get(str(code or "").upper(), str(code or ""))


def export_facilite_contract_pdf(
    dossier: Dict[str, Any],
    installments: List[Dict[str, Any]],
    parent: QWidget | None = None,
    output_path: str | None = None,
    open_after: bool = True,
) -> str | None:
    """Export a clean Arabic RTL Contract + Échéancier PDF for one installment dossier."""
    d_num = str(dossier.get("Dossier_Number") or "FAC")
    if not output_path:
        default_name = f"Contrat_Facilite_{d_num}.pdf"
        output_path, _ = QFileDialog.getSaveFileName(
            parent,
            "حفظ عقد البيع بالتقسيط PDF",
            default_name,
            "PDF Files (*.pdf)",
        )
        if not output_path:
            return None

    rows_html = []
    for inst in installments:
        no = int(inst.get("Installment_No") or 0)
        due = str(inst.get("Due_Date") or "")[:10]
        amt_due = float(inst.get("Amount_Due") or 0.0)
        amt_paid = float(inst.get("Amount_Paid") or 0.0)
        st = str(inst.get("Effective_Status") or inst.get("Status") or "PENDING").upper()
        st_ar = {
            "PAID": "مدفوع ✓",
            "PARTIAL": "مدفوع جزئياً",
            "OVERDUE": "متأخر ⚠",
            "PENDING": "قادم",
        }.get(st, st)
        ref = html.escape(str(inst.get("CCP_Ref") or "—"))
        bg = "#ECFDF5" if st == "PAID" else ("#FEF2F2" if st == "OVERDUE" else "#FFFFFF")
        rows_html.append(
            f"<tr style='background:{bg};'>"
            f"<td align='center'><b>{no}</b></td>"
            f"<td align='center'>{html.escape(due)}</td>"
            f"<td align='center'>{_money_ltr(amt_due)}</td>"
            f"<td align='center'>{_money_ltr(amt_paid)}</td>"
            f"<td align='center'>{st_ar}</td>"
            f"<td align='center'>{ref}</td>"
            f"</tr>"
        )

    cli_name = html.escape(str(dossier.get("Client_Name") or ""))
    cli_phone = html.escape(str(dossier.get("Client_Phone") or ""))
    cli_cni = html.escape(str(dossier.get("Client_CNI") or "—"))
    cli_addr = html.escape(str(dossier.get("Client_Address") or "—"))
    ccp_acc = html.escape(str(dossier.get("CCP_Account") or "—"))
    ccp_key = html.escape(str(dossier.get("CCP_Key") or ""))
    ccp_full = f"\u2066{ccp_acc} / {ccp_key}\u2069" if ccp_key else f"\u2066{ccp_acc}\u2069"
    employer = html.escape(str(dossier.get("Employer") or "—"))
    g_name = html.escape(str(dossier.get("Guarantor_Name") or "غير محدد"))
    g_phone = html.escape(str(dossier.get("Guarantor_Phone") or "—"))
    g_cni = html.escape(str(dossier.get("Guarantor_CNI") or "—"))
    prod = html.escape(str(dossier.get("Product_Name") or ""))
    qty = int(dossier.get("Quantity") or 1)
    serial = html.escape(str(dossier.get("Serial_Number") or "—"))
    mode_lbl = html.escape(_mode_label(str(dossier.get("Payment_Mode") or "")))
    today_s = f"\u2066{datetime.now().strftime('%Y-%m-%d %H:%M')}\u2069"

    doc_html = f"""
    <html dir='rtl' lang='ar'>
    <head>
      <meta charset='utf-8'/>
      <style>
        body {{ font-family: 'Cairo', 'Segoe UI', Tahoma, Arial; color: #0F172A; font-size: 8.2pt; margin: 0; padding: 0; }}
        h1 {{ color: #0F766E; font-size: 13pt; margin: 0 0 2px 0; text-align: center; }}
        h2 {{ color: #0F766E; font-size: 9pt; margin: 5px 0 2px 0; border-bottom: 1.2px solid #0D9488; padding-bottom: 1px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 2px; }}
        th {{ background: #F0FDFA; color: #0F766E; border: 1px solid #99F6E4; padding: 2px 4px; font-size: 7.8pt; }}
        td {{ border: 1px solid #CBD5E1; padding: 2px 4px; font-size: 7.8pt; }}
        .warn {{ background: #FFFBEB; border: 1px solid #FCD34D; color: #92400E; padding: 4px 6px; font-size: 7.5pt; margin-top: 5px; line-height: 1.25; }}
        .sig td {{ vertical-align: top; width: 33%; text-align: center; font-weight: bold; height: 48px; padding-top: 4px; }}
      </style>
    </head>
    <body>
      <h1>عقد بيع بالتقسيط وإقرار بالدين — {html.escape(d_num)}</h1>
      <p style='text-align:center; color:#475569; margin:0 0 5px 0; font-size:7.8pt;'>
        نظام البيع بالتقسيط التجاري (CCP Commercial / Business Cashless) • التاريخ: {today_s}
      </p>

      <h2>1. بيانات المشتري والكفيل</h2>
      <table width='100%'>
        <tr>
          <td><b>المشتري:</b> {cli_name}</td>
          <td><b>الهاتف:</b> {cli_phone}</td>
          <td><b>رقم بطاقة التعريف (CNI):</b> {cli_cni}</td>
        </tr>
        <tr>
          <td><b>العنوان:</b> {cli_addr}</td>
          <td><b>الحساب البريدي (CCP):</b> {ccp_full}</td>
          <td><b>جهة العمل:</b> {employer}</td>
        </tr>
        <tr>
          <td><b>الكفيل / الضامن:</b> {g_name}</td>
          <td><b>هاتف الكفيل:</b> {g_phone}</td>
          <td><b>CNI الكفيل:</b> {g_cni}</td>
        </tr>
      </table>

      <h2>2. تفاصيل السلعة والشروط المالية الثابتة</h2>
      <table width='100%'>
        <tr>
          <td colspan='2'><b>المنتج:</b> {prod} (×{qty})</td>
          <td><b>الرقم التسلسلي:</b> {serial}</td>
        </tr>
        <tr>
          <td><b>سعر البيع بالتقسيط (ثابت):</b> {_money_ltr(float(dossier.get('Total_Facilite_TTC') or 0))}</td>
          <td><b>الدفعة الأولى (Apport):</b> {_money_ltr(float(dossier.get('Apport_Amount') or 0))}</td>
          <td><b>الباقي على أقساط:</b> {_money_ltr(float(dossier.get('Remaining_Principal') or 0))}</td>
        </tr>
        <tr>
          <td><b>عدد الأقساط:</b> {int(dossier.get('Months_Count') or 0)} شهر</td>
          <td><b>القسط الشهري:</b> {_money_ltr(float(dossier.get('Monthly_Installment') or 0))}</td>
          <td><b>يوم الاستحقاق:</b> يوم {int(dossier.get('Due_Day') or 25)} من كل شهر</td>
        </tr>
        <tr>
          <td colspan='3'><b>طريقة التحصيل المعتمدة:</b> {mode_lbl}</td>
        </tr>
      </table>

      <h2>3. جدول الأقساط (Échéancier)</h2>
      <table width='100%'>
        <thead>
          <tr>
            <th>القسط</th>
            <th>تاريخ الاستحقاق</th>
            <th>المبلغ المطلوب</th>
            <th>المبلغ المدفوع</th>
            <th>الحالة</th>
            <th>مرجع CCP / الوصل</th>
          </tr>
        </thead>
        <tbody>
          {''.join(rows_html)}
        </tbody>
      </table>

      <div class='warn'>
        <b>ملاحظة قانونية هامة (القانون الجزائري):</b>
        السعر الإجمالي المذكور أعلاه ثابت ونهائي ولا يخضع لأي زيادات خفية أو غرامات عشوائية بعد التوقيع.
        تتم تسوية الأقساط حصراً عبر القناة المعتمدة (اقتطاع/تحويل CCP أو وصل قبض رسمي)، ولا يُستخدم «شيك ضمان على بياض» في هذا العقد.
        يلتزم المشتري (والكفيل عند الاقتضاء) بتسديد جميع الأقساط في مواعيدها المحددة.
      </div>

      <h2>4. التوقيعات والموافقة</h2>
      <table class='sig' width='100%'>
        <tr>
          <td>إمضاء وختم البائع (المحل)<br/><br/>&nbsp;</td>
          <td>إمضاء المشتري وبصمته<br/><br/>&nbsp;</td>
          <td>إمضاء الكفيل / الضامن<br/><br/>&nbsp;</td>
        </tr>
      </table>
    </body>
    </html>
    """

    return _write_html_pdf(doc_html, output_path, open_after=open_after)


def _write_html_pdf(doc_html: str, output_path: str, open_after: bool = True, fit_one_page: bool = True) -> str:
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setPageSize(QPageSize(QPageSize.A4))
    printer.setPageMargins(QMarginsF(8, 8, 8, 8), QPageLayout.Millimeter)
    printer.setOutputFileName(output_path)

    doc = QTextDocument()
    doc.setDocumentMargin(4)
    doc.setHtml(doc_html)

    # Lay out at crisp A4 logical width (96 DPI equivalent) so CSS pt/px match desktop rendering
    logical_w = 735.0
    doc.setTextWidth(logical_w)
    doc_sz = doc.size()

    page_rect = printer.pageRect(QPrinter.DevicePixel)
    scale_x = page_rect.width() / max(1.0, logical_w)
    scale_y = page_rect.height() / max(1.0, doc_sz.height())
    scale = min(scale_x, scale_y) if fit_one_page else scale_x

    painter = QPainter()
    if painter.begin(printer):
        try:
            painter.scale(scale, scale)
            doc.drawContents(painter)
        finally:
            painter.end()

    if open_after and os.path.exists(output_path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(output_path))
    return output_path


def export_ccp_autorisation_pdf(
    dossier: Dict[str, Any],
    parent: QWidget | None = None,
    output_path: str | None = None,
    open_after: bool = True,
) -> str | None:
    """Export a 1-page Arabic RTL Algérie Poste monthly CCP deduction authorization PDF."""
    d_num = str(dossier.get("Dossier_Number") or "FAC")
    if not output_path:
        output_path, _ = QFileDialog.getSaveFileName(
            parent,
            "حفظ وثيقة الترخيص بالاقتطاع CCP PDF",
            f"Autorisation_CCP_{d_num}.pdf",
            "PDF Files (*.pdf)",
        )
        if not output_path:
            return None

    cli_name = html.escape(str(dossier.get("Client_Name") or ""))
    cli_phone = html.escape(str(dossier.get("Client_Phone") or ""))
    cli_cni = html.escape(str(dossier.get("Client_CNI") or "—"))
    cli_addr = html.escape(str(dossier.get("Client_Address") or "—"))
    ccp_acc = html.escape(str(dossier.get("CCP_Account") or ""))
    ccp_key = html.escape(str(dossier.get("CCP_Key") or ""))
    ccp_full = f"\u2066{ccp_acc} / {ccp_key}\u2069" if ccp_key else f"\u2066{ccp_acc}\u2069"
    rip = compute_rip_from_ccp(ccp_acc) or "—"
    rip_ltr = f"<span dir='ltr'>\u2066{rip}\u2069</span>"
    prod = html.escape(str(dossier.get("Product_Name") or ""))
    months = int(dossier.get("Months_Count") or 0)
    monthly = float(dossier.get("Monthly_Installment") or 0.0)
    total_rem = float(dossier.get("Remaining_Principal") or 0.0)
    due_day = int(dossier.get("Due_Day") or 25)
    start_dt = str(dossier.get("Start_Date") or "")[:10]
    today_s = f"\u2066{datetime.now().strftime('%Y-%m-%d')}\u2069"

    doc_html = f"""
    <html dir='rtl' lang='ar'>
    <head>
      <meta charset='utf-8'/>
      <style>
        body {{ font-family: 'Cairo', 'Segoe UI', Tahoma, Arial; color: #0F172A; font-size: 9.2pt; line-height: 1.4; margin: 0; padding: 0; }}
        h1 {{ color: #0F766E; font-size: 13pt; margin: 0 0 2px 0; text-align: center; }}
        .sub {{ text-align: center; color: #475569; font-size: 8.6pt; margin-bottom: 10px; }}
        h2 {{ color: #0F766E; font-size: 10pt; margin: 9px 0 3px 0; border-bottom: 1.5px solid #0D9488; padding-bottom: 2px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 4px; }}
        td {{ border: 1px solid #CBD5E1; padding: 5px 7px; font-size: 9pt; }}
        .box {{ background: #F0FDFA; border: 1.5px solid #0D9488; padding: 8px 10px; margin: 10px 0; font-size: 9pt; }}
        .sig td {{ width: 50%; text-align: center; vertical-align: top; font-weight: bold; padding-top: 6px; }}
      </style>
    </head>
    <body>
      <h1>ترخيص بالاقتطاع الشهري من الحساب البريدي الجاري (CCP)</h1>
      <div class='sub'>Autorisation de Prélèvement Mensuel — رقم الملف: {html.escape(d_num)} • التاريخ: {today_s}</div>

      <h2>1. هوية صاحب الحساب (الزبون)</h2>
      <table width='100%'>
        <tr>
          <td><b>الاسم واللقب:</b> {cli_name}</td>
          <td><b>رقم بطاقة التعريف (CNI):</b> {cli_cni}</td>
        </tr>
        <tr>
          <td><b>الهاتف:</b> {cli_phone}</td>
          <td><b>العنوان:</b> {cli_addr}</td>
        </tr>
        <tr>
          <td><b>رقم الحساب البريدي (CCP):</b> {ccp_full}</td>
          <td><b>رقم الـ RIP (20 رقماً):</b> {rip_ltr}</td>
        </tr>
      </table>

      <h2>2. تفاصيل الاقتطاع المرخّص به</h2>
      <table width='100%'>
        <tr>
          <td colspan='2'><b>السلعة / العقد المرتبط:</b> {prod} (ملف {html.escape(d_num)})</td>
        </tr>
        <tr>
          <td><b>المبلغ الشهري الثابت:</b> {_money_ltr(monthly)}</td>
          <td><b>عدد الأقساط:</b> {months} شهر</td>
        </tr>
        <tr>
          <td><b>المبلغ الإجمالي المقسّط:</b> {_money_ltr(total_rem)}</td>
          <td><b>يوم الاقتطاع وتاريخ البداية:</b> يوم {due_day} ابتداءً من <span dir='ltr'>\u2066{html.escape(start_dt)}\u2069</span></td>
        </tr>
      </table>

      <div class='box'>
        أنا الممضي أسفله، <b>{cli_name}</b>، صاحب الحساب البريدي الجاري المبيّن أعلاه،
        أرخّص بموجب هذه الوثيقة وبكامل إرادتي لمؤسسة <b>بريد الجزائر</b> وللمحل التجاري المتعاقد
        باقتطاع مبلغ شهري ثابت قدره <b>{_money_ltr(monthly)}</b> لمدة <b>{months} شهراً</b> متتالياً،
        وذلك تسديداً لمستحقات عقد البيع بالتقسيط رقم <b>{html.escape(d_num)}</b>.<br/>
        كما ألتزم بتوفير الرصيد الكافي في حسابي بتاريخ الاستحقاق، ولا يسري هذا الترخيص إلا على المبلغ والمدة المذكورين أعلاه.
      </div>

      <h2>3. الإمضاء والمصادقة</h2>
      <table class='sig' width='100%'>
        <tr>
          <td>إمضاء وختم البائع (المحل)<br/><br/><br/>&nbsp;</td>
          <td>إمضاء صاحب الحساب وبصمته (قرئ وصودق عليه)<br/><br/><br/>&nbsp;</td>
        </tr>
      </table>
    </body>
    </html>
    """
    return _write_html_pdf(doc_html, output_path, open_after=open_after)


def export_mise_en_demeure_pdf(
    dossier: Dict[str, Any],
    overdue_installments: List[Dict[str, Any]],
    parent: QWidget | None = None,
    output_path: str | None = None,
    open_after: bool = True,
) -> str | None:
    """Export a 1-page Arabic RTL formal overdue notice (إعذار رسمي بالتسديد — Mise en demeure)."""
    d_num = str(dossier.get("Dossier_Number") or "FAC")
    if not output_path:
        output_path, _ = QFileDialog.getSaveFileName(
            parent,
            "حفظ الإعذار الرسمي PDF",
            f"Mise_En_Demeure_{d_num}.pdf",
            "PDF Files (*.pdf)",
        )
        if not output_path:
            return None

    cli_name = html.escape(str(dossier.get("Client_Name") or ""))
    cli_phone = html.escape(str(dossier.get("Client_Phone") or ""))
    cli_cni = html.escape(str(dossier.get("Client_CNI") or "—"))
    cli_addr = html.escape(str(dossier.get("Client_Address") or "—"))
    g_name = html.escape(str(dossier.get("Guarantor_Name") or "—"))
    today_s = f"\u2066{datetime.now().strftime('%Y-%m-%d')}\u2069"

    rows_html = []
    total_due = 0.0
    for inst in overdue_installments:
        no = int(inst.get("Installment_No") or 0)
        due = str(inst.get("Due_Date") or "")[:10]
        rem = max(0.0, float(inst.get("Amount_Due") or 0.0) - float(inst.get("Amount_Paid") or 0.0))
        days_late = int(inst.get("Days_Late") or 0)
        total_due += rem
        note = html.escape(str(inst.get("Notes") or "—"))
        rows_html.append(
            f"<tr>"
            f"<td align='center'><b>{no}</b></td>"
            f"<td align='center'><span dir='ltr'>\u2066{html.escape(due)}\u2069</span></td>"
            f"<td align='center'>{_money_ltr(rem)}</td>"
            f"<td align='center' style='color:#DC2626;'><b>{days_late} يوم</b></td>"
            f"<td align='center'>{note}</td>"
            f"</tr>"
        )

    doc_html = f"""
    <html dir='rtl' lang='ar'>
    <head>
      <meta charset='utf-8'/>
      <style>
        body {{ font-family: 'Cairo', 'Segoe UI', Tahoma, Arial; color: #0F172A; font-size: 9pt; line-height: 1.38; margin: 0; padding: 0; }}
        h1 {{ color: #B91C1C; font-size: 14pt; margin: 0 0 2px 0; text-align: center; }}
        .sub {{ text-align: center; color: #475569; font-size: 8.6pt; margin-bottom: 9px; }}
        h2 {{ color: #991B1B; font-size: 10pt; margin: 8px 0 3px 0; border-bottom: 1.5px solid #DC2626; padding-bottom: 2px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 4px; }}
        th {{ background: #FEF2F2; color: #991B1B; border: 1px solid #FCA5A5; padding: 4px; font-size: 8.6pt; }}
        td {{ border: 1px solid #CBD5E1; padding: 4px 5px; font-size: 8.6pt; }}
        .alert {{ background: #FEF2F2; border: 1.5px solid #DC2626; color: #7F1D1D; padding: 8px 10px; margin: 10px 0; font-size: 9pt; }}
        .sig td {{ width: 50%; text-align: center; vertical-align: top; font-weight: bold; padding-top: 6px; }}
      </style>
    </head>
    <body>
      <h1>إعذار رسمي بالتسديد (Mise en demeure)</h1>
      <div class='sub'>عقد البيع بالتقسيط رقم: {html.escape(d_num)} • حرر بتاريخ: {today_s}</div>

      <h2>1. موجّه إلى</h2>
      <table width='100%'>
        <tr>
          <td><b>السيد(ة):</b> {cli_name}</td>
          <td><b>الهاتف:</b> {cli_phone}</td>
        </tr>
        <tr>
          <td><b>رقم بطاقة التعريف (CNI):</b> {cli_cni}</td>
          <td><b>العنوان:</b> {cli_addr}</td>
        </tr>
        <tr>
          <td colspan='2'><b>نسخة إعلام للكفيل / الضامن:</b> {g_name}</td>
        </tr>
      </table>

      <h2>2. كشف الأقساط المتأخرة والمستحقة فوراً</h2>
      <table width='100%'>
        <thead>
          <tr>
            <th>القسط</th>
            <th>تاريخ الاستحقاق</th>
            <th>المبلغ المتأخر</th>
            <th>مدة التأخير</th>
            <th>ملاحظة / سبب الرفض</th>
          </tr>
        </thead>
        <tbody>
          {''.join(rows_html)}
          <tr style='background:#FEE2E2;'>
            <td colspan='2' align='center'><b>إجمالي المبلغ المطلوب فوراً</b></td>
            <td colspan='3' align='center'><b>{_money_ltr(total_due)}</b></td>
          </tr>
        </tbody>
      </table>

      <div class='alert'>
        بناءً على عقد البيع بالتقسيط وإقرار بالدين الموقع بيننا تحت رقم <b>{html.escape(d_num)}</b>،
        ونظراً لتخلفكم عن تسديد الأقساط المبيّنة في الجدول أعلاه رغم حلول آجالها،
        فإننا نوجه لكم هذا <b>الإعذار الرسمي الودي</b> لتسوية المبلغ المستحق وقدره <b>{_money_ltr(total_due)}</b>
        في أجل أقصاه <b>ثمانية (08) أيام</b> من تاريخ استلامه، وذلك تفادياً لاتخاذ الإجراءات القانونية اللازمة لاستيفاء الدين.
      </div>

      <h2>3. الإشعار والاستلام</h2>
      <table class='sig' width='100%'>
        <tr>
          <td>ختم وإمضاء الدائن (المحل)<br/><br/><br/>&nbsp;</td>
          <td>إمضاء المستلم وتاريخ الاستلام<br/><br/><br/>&nbsp;</td>
        </tr>
      </table>
    </body>
    </html>
    """
    return _write_html_pdf(doc_html, output_path, open_after=open_after)


def export_ccp_cancellation_pdf(
    dossier: Dict[str, Any],
    refund_amount: float = 0.0,
    reason: str = "",
    parent: QWidget | None = None,
    output_path: str | None = None,
    open_after: bool = True,
) -> str | None:
    """Export a 1-page Arabic RTL Contract Cancellation & CCP Deduction Stop PDF."""
    d_num = str(dossier.get("Dossier_Number") or "FAC")
    if not output_path:
        output_path, _ = QFileDialog.getSaveFileName(
            parent,
            "حفظ وثيقة إلغاء العقد وإيقاف الاقتطاع CCP PDF",
            f"Annulation_CCP_{d_num}.pdf",
            "PDF Files (*.pdf)",
        )
        if not output_path:
            return None

    cli_name = html.escape(str(dossier.get("Client_Name") or ""))
    cli_phone = html.escape(str(dossier.get("Client_Phone") or ""))
    cli_cni = html.escape(str(dossier.get("Client_CNI") or "—"))
    ccp_acc = html.escape(str(dossier.get("CCP_Account") or "—"))
    ccp_key = html.escape(str(dossier.get("CCP_Key") or ""))
    ccp_full = f"\u2066{ccp_acc} / {ccp_key}\u2069" if ccp_key else f"\u2066{ccp_acc}\u2069"
    rip = compute_rip_from_ccp(ccp_acc) or "—"
    rip_ltr = f"<span dir='ltr'>\u2066{rip}\u2069</span>"
    prod = html.escape(str(dossier.get("Product_Name") or ""))
    serial = html.escape(str(dossier.get("Serial_Number") or "—"))
    reason_esc = html.escape(str(reason or "إرجاع المنتج وإلغاء عملية البيع بالتقسيط"))
    today_s = f"\u2066{datetime.now().strftime('%Y-%m-%d')}\u2069"

    doc_html = f"""
    <html dir='rtl' lang='ar'>
    <head>
      <meta charset='utf-8'/>
      <style>
        body {{ font-family: 'Segoe UI', Tahoma, Arial; color: #0F172A; font-size: 10.5pt; line-height: 1.55; }}
        h1 {{ color: #334155; font-size: 15.5pt; margin: 0 0 2px 0; text-align: center; }}
        .sub {{ text-align: center; color: #475569; font-size: 9.5pt; margin-bottom: 14px; }}
        h2 {{ color: #334155; font-size: 11pt; margin: 12px 0 4px 0; border-bottom: 1.5px solid #64748B; padding-bottom: 2px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 6px; }}
        td {{ border: 1px solid #CBD5E1; padding: 6px 8px; font-size: 10pt; }}
        .box {{ background: #F1F5F9; border: 1.5px solid #64748B; padding: 10px; margin: 12px 0; font-size: 10pt; }}
        .sig td {{ width: 50%; text-align: center; vertical-align: top; font-weight: bold; }}
      </style>
    </head>
    <body>
      <h1>وثيقة إلغاء عقد بيع بالتقسيط وإيقاف الاقتطاع (CCP)</h1>
      <div class='sub'>Attestation d'annulation et d'arrêt de prélèvement — رقم الملف: {html.escape(d_num)} • التاريخ: {today_s}</div>

      <h2>1. بيانات العقد والزبون</h2>
      <table>
        <tr>
          <td><b>الزبون:</b> {cli_name}</td>
          <td><b>رقم بطاقة التعريف (CNI):</b> {cli_cni}</td>
        </tr>
        <tr>
          <td><b>الهاتف:</b> {cli_phone}</td>
          <td><b>الحساب البريدي (CCP):</b> {ccp_full}</td>
        </tr>
        <tr>
          <td colspan='2'><b>رقم الـ RIP (20 رقماً):</b> {rip_ltr}</td>
        </tr>
      </table>

      <h2>2. تفاصيل الإلغاء والتسوية المالية</h2>
      <table>
        <tr>
          <td><b>السلعة المسترجعة:</b> {prod}</td>
          <td><b>الرقم التسلسلي (N° Série):</b> {serial}</td>
        </tr>
        <tr>
          <td><b>سبب الإلغاء:</b> {reason_esc}</td>
          <td><b>المبلغ المسترجع للزبون من لاكيس:</b> {_money_ltr(float(refund_amount or 0.0))}</td>
        </tr>
      </table>

      <div class='box'>
        يُشهد بموجب هذه الوثيقة أنه تم <b>إلغاء عقد البيع بالتقسيط رقم {html.escape(d_num)}</b> بالتراضي بعد استرجاع السلعة المبيّنة أعلاه،
        كما يُلغى فوراً <b>الترخيص بالاقتطاع الشهري من الحساب البريدي الجاري (CCP)</b> المرتبط بهذا العقد،
        ولا تترتب على الزبون أي أقساط مستقبلية بعد تاريخ هذه الوثيقة. تمت تصفية المبلغ المسترجع نقداً/رسمياً من <b>الصندوق (La Caisse)</b>.
      </div>

      <h2>3. الإمضاء والمصادقة</h2>
      <table class='sig'>
        <tr>
          <td>إمضاء وختم المحل (البائع)<br/><br/><br/><br/>&nbsp;</td>
          <td>إمضاء الزبون وبصمته (تأكيد الاستلام)<br/><br/><br/><br/>&nbsp;</td>
        </tr>
      </table>
    </body>
    </html>
    """
    return _write_html_pdf(doc_html, output_path, open_after=open_after)
