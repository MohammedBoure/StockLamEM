# -*- coding: utf-8 -*-
"""
database/monthly_accounting_report.py
=====================================
Generates a clean monthly Admin & Accountant (G50) summary directly from live DB data:
  - Separates TPE/Card (bank — Régime du Réel) from Cash and Transfer/Versement
  - Computes HT / TVA 19% / TTC breakdown
  - Aggregates store expenses / Décharges (if available)
  - Summarizes Cash Session closing discrepancies (Blind Close audit!)
  - Exports a crisp 1-page RTL A4 PDF ready to hand to the Comptable.
"""

from __future__ import annotations

import logging
import os
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from database.base.database import Database


def _split_ttc(ttc: float, vat_rate: float = 0.19) -> Dict[str, float]:
    val = round(float(ttc or 0.0), 2)
    ht = round(val / (1.0 + vat_rate), 2)
    tva = round(val - ht, 2)
    return {"ht": ht, "tva": tva, "ttc": val}


def build_monthly_accounting_summary(
    year: int,
    month: int,
    db: Optional[Database] = None,
) -> Dict[str, Any]:
    database = db or Database()
    totals_by_method: Dict[str, float] = {
        "Cash": 0.0,
        "Card": 0.0,
        "Transfer": 0.0,
        "Versement": 0.0,
        "Credit": 0.0,
        "Other": 0.0,
    }
    invoice_count = 0
    total_expenses = 0.0
    sessions_count = 0
    cash_diff_total = 0.0
    card_diff_total = 0.0
    discrepancy_sessions: List[Dict[str, Any]] = []

    try:
        with database.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)

            # 1) Sales invoices / payments by method
            try:
                cur.execute(
                    """
                    SELECT COUNT(DISTINCT i.Invoice_ID) AS inv_cnt,
                           COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) = 'Cash' THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Cash_Sum,
                           COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) IN ('Card', 'TPE') THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Card_Sum,
                           COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) IN ('Transfer', 'Virement', 'CCP') THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Transfer_Sum,
                           COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) = 'Versement' THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Versement_Sum,
                           COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) = 'Credit' THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Credit_Sum,
                           COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) NOT IN ('Cash','Card','TPE','Transfer','Virement','CCP','Versement','Credit') THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Other_Sum
                    FROM Sales_Invoices i
                    LEFT JOIN Client_Payments p ON p.Invoice_ID = i.Invoice_ID AND p.Amount > 0
                    WHERE i.Status != 'Cancelled'
                      AND YEAR(i.Invoice_Date) = %s
                      AND MONTH(i.Invoice_Date) = %s
                    """,
                    (int(year), int(month)),
                )
                row = cur.fetchone() or {}
                invoice_count = int(row.get("inv_cnt") or 0)
                totals_by_method["Cash"] = float(row.get("Cash_Sum") or 0)
                totals_by_method["Card"] = float(row.get("Card_Sum") or 0)
                totals_by_method["Transfer"] = float(row.get("Transfer_Sum") or 0)
                totals_by_method["Versement"] = float(row.get("Versement_Sum") or 0)
                totals_by_method["Credit"] = float(row.get("Credit_Sum") or 0)
                totals_by_method["Other"] = float(row.get("Other_Sum") or 0)
            except Exception as exc:
                logging.warning("monthly report sales query warning: %s", exc)

            # 2) Expenses / Decharges (best-effort across existing schema)
            try:
                cur.execute(
                    """
                    SELECT COALESCE(SUM(Amount), 0) AS exp_sum
                    FROM Decharges
                    WHERE YEAR(Created_At) = %s AND MONTH(Created_At) = %s
                      AND COALESCE(Status, 'ACTIVE') NOT IN ('CANCELLED', 'DELETED')
                    """,
                    (int(year), int(month)),
                )
                er = cur.fetchone() or {}
                total_expenses = float(er.get("exp_sum") or 0)
            except Exception:
                total_expenses = 0.0

            # 3) Cash session Blind Close discrepancies
            try:
                cur.execute(
                    """
                    SELECT Cash_Session_ID, Opened_At, Closed_At,
                           COALESCE(Cash_Difference, 0) AS Cash_Difference,
                           COALESCE(Card_Difference, 0) AS Card_Difference,
                           Notes
                    FROM POS_Cash_Sessions
                    WHERE Status = 'Closed'
                      AND YEAR(Opened_At) = %s AND MONTH(Opened_At) = %s
                    ORDER BY Opened_At DESC
                    """,
                    (int(year), int(month)),
                )
                sess_rows = cur.fetchall() or []
                sessions_count = len(sess_rows)
                for sr in sess_rows:
                    cd = float(sr.get("Cash_Difference") or 0)
                    kd = float(sr.get("Card_Difference") or 0)
                    cash_diff_total += cd
                    card_diff_total += kd
                    if abs(cd) > 0.01 or abs(kd) > 0.01:
                        discrepancy_sessions.append(sr)
            except Exception as exc:
                logging.warning("monthly report sessions query warning: %s", exc)
    except Exception as exc:
        logging.error("build_monthly_accounting_summary error: %s", exc)

    total_ttc = round(sum(totals_by_method.values()), 2)
    bank_ttc = round(totals_by_method["Card"] + totals_by_method["Transfer"], 2)
    cash_ttc = round(totals_by_method["Cash"], 2)
    overall_split = _split_ttc(total_ttc, 0.19)
    bank_split = _split_ttc(bank_ttc, 0.19)
    cash_split = _split_ttc(cash_ttc, 0.19)

    return {
        "year": int(year),
        "month": int(month),
        "period_label": f"{int(year):04d}-{int(month):02d}",
        "invoice_count": invoice_count,
        "totals_by_method": totals_by_method,
        "total": overall_split,
        "bank_tpe": bank_split,
        "cash": cash_split,
        "total_expenses": round(total_expenses, 2),
        "sessions_count": sessions_count,
        "cash_diff_total": round(cash_diff_total, 2),
        "card_diff_total": round(card_diff_total, 2),
        "discrepancy_sessions": discrepancy_sessions,
    }


def export_monthly_accounting_pdf(filepath: str, summary: Dict[str, Any], tpe_only: bool = False) -> str:
    """Export a clean 1-page RTL A4 PDF summary for the Admin & Comptable (G50)."""
    from html import escape
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
    from PySide6.QtPrintSupport import QPrinter

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    t = summary["bank_tpe"] if tpe_only else summary["total"]
    b = summary["bank_tpe"]
    c = summary["cash"]
    m = summary["totals_by_method"]
    mode_badge = " (TPE / البنك فقط — بدون Cash)" if tpe_only else " (شامل الكاش و TPE)"

    cash_row_html = (
        ""
        if tpe_only
        else f"""
                <tr>
                    <td><b>💵 الكاش (الدرج)</b></td>
                    <td dir="ltr" style="text-align:center">{c['ht']:,.2f} DA</td>
                    <td dir="ltr" style="text-align:center">{c['tva']:,.2f} DA</td>
                    <td dir="ltr" style="text-align:center"><b>{c['ttc']:,.2f} DA</b></td>
                </tr>"""
    )

    disc_rows = []
    for sr in summary.get("discrepancy_sessions") or []:
        disc_rows.append(
            f"<tr>"
            f"<td>{escape('CS-' + str(sr.get('Cash_Session_ID') or ''))}</td>"
            f"<td>{escape(str(sr.get('Opened_At') or '')[:16])}</td>"
            f"<td dir='ltr' style='text-align:center'>{float(sr.get('Cash_Difference') or 0):+,.2f} DA</td>"
            f"<td dir='ltr' style='text-align:center'>{float(sr.get('Card_Difference') or 0):+,.2f} DA</td>"
            f"</tr>"
        )
    disc_html = (
        f"<h3>تنبيهات فروقات إغلاق لاكاس (Blind Close)</h3>"
        f"<table><thead><tr><th>الجلسة</th><th>التاريخ</th><th>فرق الكاش</th><th>فرق TPE</th></tr></thead>"
        f"<tbody>{''.join(disc_rows)}</tbody></table>"
        if disc_rows
        else "<p style='color:#065F46;font-weight:bold;'>✅ لا توجد فروقات إغلاق لاكاس في هذا الشهر.</p>"
    )

    html = f"""
    <html dir="rtl" lang="ar">
    <head><meta charset="utf-8">
    <style>
        body {{ font-family: "Segoe UI", "Tahoma", sans-serif; font-size: 9.5pt; color: #0F172A; }}
        h1 {{ font-size: 14pt; color: #1E3A8A; margin: 0 0 4px 0; }}
        h3 {{ font-size: 11pt; color: #0F766E; margin: 12px 0 4px 0; }}
        .meta {{ color: #475569; font-size: 8.5pt; margin-bottom: 10px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 6px; }}
        th, td {{ border: 1px solid #CBD5E1; padding: 6px 8px; font-size: 9pt; }}
        th {{ background: #EFF6FF; color: #1E3A8A; }}
        .box {{ background: #F8FAFC; border: 1.5px solid #1E3A8A; border-radius: 6px; padding: 8px 10px; margin-top: 10px; }}
    </style></head>
    <body>
        <h1>التقرير الشهري للمحاسبة و G50 — الفترة: {escape(summary['period_label'])}{mode_badge}</h1>
        <div class="meta">عدد الفواتير: {summary['invoice_count']} &nbsp;|&nbsp; جلسات لاكاس المغلقة: {summary['sessions_count']} &nbsp;|&nbsp; تاريخ الطباعة: {now_str}</div>

        <h3>1. ملخص المبيعات حسب القناة (جاهز لتصريح G50)</h3>
        <table>
            <thead>
                <tr><th>القناة</th><th>المبلغ HT</th><th>TVA (19%)</th><th>المبلغ TTC</th></tr>
            </thead>
            <tbody>
                <tr>
                    <td><b>💳 البنك (TPE + التحويلات)</b></td>
                    <td dir="ltr" style="text-align:center">{b['ht']:,.2f} DA</td>
                    <td dir="ltr" style="text-align:center">{b['tva']:,.2f} DA</td>
                    <td dir="ltr" style="text-align:center"><b>{b['ttc']:,.2f} DA</b></td>
                </tr>{cash_row_html}
                <tr style="background:#F0FDFA;font-weight:bold;">
                    <td>{'أساس G50 (TPE / البنك فقط)' if tpe_only else 'إجمالي المبيعات (شامل Crédit / Versement)'}</td>
                    <td dir="ltr" style="text-align:center">{t['ht']:,.2f} DA</td>
                    <td dir="ltr" style="text-align:center">{t['tva']:,.2f} DA</td>
                    <td dir="ltr" style="text-align:center">{t['ttc']:,.2f} DA</td>
                </tr>
            </tbody>
        </table>

        <h3>2. تفصيل وسائل الدفع</h3>
        <table>
            <tbody>
                <tr>
                    <td>Cash: <b dir="ltr">{m['Cash']:,.2f} DA</b></td>
                    <td>TPE / Card: <b dir="ltr">{m['Card']:,.2f} DA</b></td>
                    <td>Transfer / CCP: <b dir="ltr">{m['Transfer']:,.2f} DA</b></td>
                </tr>
                <tr>
                    <td>Versement: <b dir="ltr">{m['Versement']:,.2f} DA</b></td>
                    <td>Crédit: <b dir="ltr">{m['Credit']:,.2f} DA</b></td>
                    <td>Other: <b dir="ltr">{m['Other']:,.2f} DA</b></td>
                </tr>
            </tbody>
        </table>

        <div class="box">
            <div>إجمالي المصاريف / Décharges المسجلة: <b dir="ltr">{summary['total_expenses']:,.2f} DA</b></div>
            <div>مجموع فرق الكاش (الشهر): <b dir="ltr">{summary['cash_diff_total']:+,.2f} DA</b> &nbsp;|&nbsp; مجموع فرق TPE: <b dir="ltr">{summary['card_diff_total']:+,.2f} DA</b></div>
            <div style="font-size:8pt;color:#64748B;margin-top:4px;">ملاحظة: مبيعات TPE بدون Timbre fiscal. يُسلّم هذا الكشف للمحاسب المعتمد للمراجعة وتحضير تصريح G50 الرسمي.</div>
        </div>

        {disc_html}
    </body></html>
    """

    doc = QTextDocument()
    doc.setHtml(html)
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(os.path.abspath(filepath))
    printer.setPageLayout(
        QPageLayout(
            QPageSize(QPageSize.PageSizeId.A4),
            QPageLayout.Orientation.Portrait,
            QMarginsF(10, 10, 10, 10),
        )
    )
    doc.print_(printer)
    return os.path.abspath(filepath)
