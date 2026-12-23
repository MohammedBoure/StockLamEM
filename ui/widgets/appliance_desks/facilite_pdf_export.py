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

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QFileDialog, QWidget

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
        body {{ font-family: 'Segoe UI', Tahoma, Arial; color: #0F172A; font-size: 10pt; }}
        h1 {{ color: #0F766E; font-size: 16pt; margin: 0 0 4px 0; text-align: center; }}
        h2 {{ color: #0F766E; font-size: 11.5pt; margin: 12px 0 4px 0; border-bottom: 1.5px solid #0D9488; padding-bottom: 2px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 6px; }}
        th {{ background: #F0FDFA; color: #0F766E; border: 1px solid #99F6E4; padding: 5px; font-size: 9.5pt; }}
        td {{ border: 1px solid #CBD5E1; padding: 5px; font-size: 9.5pt; }}
        .meta {{ background: #F8FAFC; border: 1px solid #CBD5E1; padding: 8px; margin-bottom: 8px; }}
        .warn {{ background: #FFFBEB; border: 1px solid #FCD34D; color: #92400E; padding: 7px; font-size: 9pt; margin-top: 10px; }}
        .sig td {{ height: 65px; vertical-align: top; width: 33%; text-align: center; font-weight: bold; }}
      </style>
    </head>
    <body>
      <h1>عقد بيع بالتقسيط وإقرار بالدين — {html.escape(d_num)}</h1>
      <p style='text-align:center; color:#475569; margin:0 0 10px 0;'>
        نظام البيع بالتقسيط التجاري (CCP Commercial / Business Cashless) • التاريخ: {today_s}
      </p>

      <h2>1. بيانات المشتري والكفيل</h2>
      <table>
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
      <table>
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
      <table>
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
      <table class='sig'>
        <tr>
          <td>إمضاء وختم البائع (المحل)<br/><br/><br/><br/>&nbsp;</td>
          <td>إمضاء المشتري وبصمته<br/><br/><br/><br/>&nbsp;</td>
          <td>إمضاء الكفيل / الضامن<br/><br/><br/><br/>&nbsp;</td>
        </tr>
      </table>
    </body>
    </html>
    """

    doc = QTextDocument()
    doc.setHtml(doc_html)
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(output_path)
    doc.print_(printer)

    if open_after and os.path.exists(output_path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(output_path))
    return output_path
