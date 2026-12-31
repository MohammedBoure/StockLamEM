# -*- coding: utf-8 -*-
"""Clean A4 bilingual RTL Arabic/French PDF generators for DRH paperwork (La Paperasse)."""

from __future__ import annotations

import html as _html
import os
from datetime import datetime
from typing import Any, Dict, Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QTextDocument
from PySide6.QtPrintSupport import QPrinter


def _fmt_da(amount: Any) -> str:
    try:
        val = float(amount or 0.0)
    except Exception:
        val = 0.0
    if abs(val - round(val)) < 0.01:
        return f"{int(round(val)):,} DA"
    return f"{val:,.2f} DA"


def _save_pdf(html: str, filename: str, output_path: Optional[str] = None, open_after: bool = True) -> str:
    out = output_path or os.path.join(os.path.expanduser("~"), "Desktop", filename)
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(out)
    doc = QTextDocument()
    doc.setHtml(html)
    doc.print_(printer)
    if open_after:
        QDesktopServices.openUrl(QUrl.fromLocalFile(out))
    return out


def export_fiche_de_paie_pdf(
    payroll_row: Dict[str, Any],
    period_ym: str,
    company_name: str = "StockLam",
    output_path: Optional[str] = None,
    open_after: bool = True,
) -> str:
    nm = _html.escape(str(payroll_row.get("full_name") or ""))
    job = _html.escape(str(payroll_row.get("job_title") or "—"))
    cnas = _html.escape(str(payroll_row.get("cnas_number") or "—"))
    pt = "بالساعة (HORAIRE)" if payroll_row.get("pay_type") == "HOURLY" else "شهري (MENSUEL)"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    html = f"""
    <html dir='rtl'>
    <body style='font-family: Cairo, Segoe UI, Arial; font-size: 10pt; color:#0F172A;'>
      <table width='100%' style='border-bottom:2.5px solid #0F766E; padding-bottom:8px; margin-bottom:14px;'>
        <tr>
          <td style='text-align:right;'>
            <h1 style='margin:0;color:#0F766E;font-size:17pt;'>كشف الراتب — Fiche de Paie</h1>
            <div style='font-size:9.5pt;color:#475569;'>{_html.escape(company_name)} &nbsp;|&nbsp; الفترة: <b dir='ltr'>{period_ym}</b> &nbsp;|&nbsp; التاريخ: <span dir='ltr'>{now_str}</span></div>
          </td>
        </tr>
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='7' style='border-collapse:collapse;background:#F8FAFC;margin-bottom:14px;'>
        <tr>
          <td width='50%'><b>العامل:</b> {nm}</td>
          <td width='50%'><b>المنصب:</b> {job}</td>
        </tr>
        <tr>
          <td><b>نظام الأجر:</b> {pt}</td>
          <td><b>رقم CNAS:</b> <span dir='ltr'>{cnas}</span></td>
        </tr>
        <tr>
          <td dir='ltr' align='center'><b>أيام الحضور:</b> {int(payroll_row.get('days_worked') or 0)}</td>
          <td dir='ltr' align='center'><b>مجموع الساعات:</b> {float(payroll_row.get('total_hours') or 0):.2f} h (إضافي: {float(payroll_row.get('overtime_hours') or 0):.2f} h)</td>
        </tr>
      </table>

      <table width='100%' border='1' cellspacing='0' cellpadding='8' style='border-collapse:collapse;margin-bottom:16px;'>
        <tr style='background:#E6F4F1;color:#0F766E;'>
          <th width='65%' align='right'>البيان</th>
          <th width='35%' align='center'>المبلغ (DA)</th>
        </tr>
        <tr><td>الأجر الأساسي (Base)</td><td dir='ltr' align='center'>{_fmt_da(payroll_row.get('base_pay_da'))}</td></tr>
        <tr><td>الساعات الإضافية (Heures supplémentaires)</td><td dir='ltr' align='center'>{_fmt_da(payroll_row.get('overtime_pay_da'))}</td></tr>
        <tr><td>مكافآت المبيعات (Points & Primes)</td><td dir='ltr' align='center'>{_fmt_da(payroll_row.get('points_bonus_da'))}</td></tr>
        <tr style='background:#F1F5F9;'><td><b>الإجمالي الخام (Brut)</b></td><td dir='ltr' align='center'><b>{_fmt_da(payroll_row.get('gross_da'))}</b></td></tr>
        <tr><td>(−) السلف المسحوبة (Avances)</td><td dir='ltr' align='center' style='color:#B45309;'>-{_fmt_da(payroll_row.get('advances_da'))}</td></tr>
        <tr><td>(−) المبالغ المدفوعة مسبقاً</td><td dir='ltr' align='center' style='color:#475569;'>-{_fmt_da(payroll_row.get('already_paid_da'))}</td></tr>
        <tr style='background:#DCFCE7;color:#065F46;'>
          <td><b style='font-size:12pt;'>الصافي للدفع (Net à payer)</b></td>
          <td dir='ltr' align='center'><b style='font-size:12.5pt;'>{_fmt_da(payroll_row.get('net_to_pay_da'))}</b></td>
        </tr>
      </table>

      <table width='100%' cellspacing='0' cellpadding='16' style='margin-top:26px;'>
        <tr>
          <td width='50%' align='center' style='border-top:1px dashed #94A3B8;'><b>توقيع العامل</b></td>
          <td width='50%' align='center' style='border-top:1px dashed #94A3B8;'><b>توقيع وختم الإدارة</b></td>
        </tr>
      </table>
    </body>
    </html>
    """
    safe_nm = "".join(c for c in str(payroll_row.get("emp_id") or "emp") if c.isalnum())
    return _save_pdf(html, f"Fiche_Paie_{period_ym}_E{safe_nm}.pdf", output_path=output_path, open_after=open_after)


def export_recu_paiement_pdf(
    emp_name: str,
    pay_kind_label: str,
    amount_da: float,
    period_ym: str,
    reference: str,
    notes: str = "",
    output_path: Optional[str] = None,
    open_after: bool = True,
) -> str:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    html = f"""
    <html dir='rtl'>
    <body style='font-family: Cairo, Segoe UI, Arial; font-size: 10.5pt; color:#0F172A;'>
      <h1 style='color:#B45309;border-bottom:2px solid #B45309;padding-bottom:6px;'>وصل صرف — {_html.escape(pay_kind_label)}</h1>
      <p><b>المرجع:</b> <span dir='ltr'>{_html.escape(reference)}</span> &nbsp;|&nbsp; <b>التاريخ:</b> <span dir='ltr'>{now_str}</span></p>
      <table width='100%' border='1' cellspacing='0' cellpadding='9' style='border-collapse:collapse;background:#F8FAFC;margin:14px 0;'>
        <tr><td width='35%'><b>العامل المستفيد:</b></td><td>{_html.escape(emp_name)}</td></tr>
        <tr><td><b>الفترة:</b></td><td dir='ltr'>{_html.escape(period_ym)}</td></tr>
        <tr><td><b>المبلغ المصروف من الكاس:</b></td><td dir='ltr'><b style='font-size:13pt;color:#065F46;'>{_fmt_da(amount_da)}</b></td></tr>
        <tr><td><b>ملاحظات:</b></td><td>{_html.escape(notes or '—')}</td></tr>
      </table>
      <table width='100%' cellspacing='0' cellpadding='16' style='margin-top:30px;'>
        <tr>
          <td width='50%' align='center' style='border-top:1px dashed #94A3B8;'><b>توقيع العامل (أقرّ بالاستلام)</b></td>
          <td width='50%' align='center' style='border-top:1px dashed #94A3B8;'><b>توقيع أمين الصندوق / المدير</b></td>
        </tr>
      </table>
    </body>
    </html>
    """
    return _save_pdf(html, f"{reference}.pdf", output_path=output_path, open_after=open_after)


def export_attestation_travail_pdf(
    emp_name: str,
    job_title: str,
    hire_date: str,
    cnas_number: str = "",
    company_name: str = "StockLam",
    output_path: Optional[str] = None,
    open_after: bool = True,
) -> str:
    today_str = datetime.now().strftime("%Y-%m-%d")
    html = f"""
    <html dir='rtl'>
    <body style='font-family: Cairo, Segoe UI, Arial; font-size: 11.5pt; color:#0F172A; line-height:1.9;'>
      <h1 align='center' style='color:#0F172A;margin-bottom:2px;'>شهادة عمل</h1>
      <h3 align='center' style='color:#0F766E;margin-top:0;border-bottom:2px solid #0F766E;padding-bottom:10px;'>ATTESTATION DE TRAVAIL</h3>
      <p style='margin-top:30px;'>
        يشهد الموقّع أسفله، مدير مؤسسة <b>{_html.escape(company_name)}</b>، أن السيد(ة):
      </p>
      <p align='center' style='font-size:14pt;font-weight:bold;background:#F1F5F9;padding:10px;border-radius:6px;'>
        {_html.escape(emp_name)}
      </p>
      <p>
        يعمل بمؤسستنا بصفة: <b>{_html.escape(job_title or 'موظف')}</b><br/>
        ابتداءً من تاريخ: <b dir='ltr'>{_html.escape(hire_date or today_str)}</b> إلى غاية يومنا هذا.<br/>
        رقم الضمان الاجتماعي (CNAS): <b dir='ltr'>{_html.escape(cnas_number or '—')}</b>
      </p>
      <p style='margin-top:20px;'>سُلّمت هذه الشهادة للمعني(ة) بالأمر لاستعمالها فيما يسمح به القانون.</p>
      <p align='left' style='margin-top:40px;'>حُرّر بتاريخ: <b dir='ltr'>{today_str}</b><br/><br/><b>إمضاء وختم الإدارة</b></p>
    </body>
    </html>
    """
    safe = "".join(c for c in str(emp_name) if c.isalnum())[:20] or "emp"
    return _save_pdf(html, f"Attestation_{safe}_{today_str}.pdf", output_path=output_path, open_after=open_after)
