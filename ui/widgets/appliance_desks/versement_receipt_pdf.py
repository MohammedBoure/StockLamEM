# -*- coding: utf-8 -*-
"""
Clean printable PDF receipt for Client Versement (free Portefeuille deposit OR allocated to a Bon).
"""

from __future__ import annotations

import logging
import os
import tempfile
from datetime import datetime
from typing import Any, Dict, Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from i18n import is_rtl
from ui.formatting import format_money

logger = logging.getLogger("StockLam.VersementReceiptPDF")


def export_versement_receipt_pdf(
    *,
    client_name: str,
    client_id: int,
    amount: float,
    payment_method: str,
    prev_balance: float,
    new_balance: float,
    notes: str = "",
    allocated_order_num: str = "",
    allocated_amount: float = 0.0,
    output_path: Optional[str] = None,
    open_after: bool = True,
) -> Optional[str]:
    """Generate a clean A5 printable PDF receipt for a client Versement and open it."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A5
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
        from ui.widgets.settings.pdf.pdf_document_service import (
            make_paragraph,
            resolve_pdf_preferences,
        )
    except Exception as exc:
        logger.warning("ReportLab unavailable for versement receipt: %s", exc)
        return None

    ar = is_rtl()
    ts = datetime.now()
    ref_code = f"VR-{ts.strftime('%y%m%d-%H%M%S')}"
    if not output_path:
        output_path = os.path.join(tempfile.gettempdir(), f"StockLam_Recu_Versement_{client_id}_{ts.strftime('%H%M%S')}.pdf")

    try:
        prefs = resolve_pdf_preferences(None)
        font_reg = prefs.get("font_regular") or "Helvetica"
        font_bold = prefs.get("font_bold") or "Helvetica-Bold"
    except Exception:
        font_reg = "Helvetica"
        font_bold = "Helvetica-Bold"

    st_title = ParagraphStyle("VrTitle", fontName=font_bold, fontSize=15, leading=19, textColor=colors.HexColor("#0F766E"), alignment=1)
    st_sub = ParagraphStyle("VrSub", fontName=font_reg, fontSize=9.5, leading=13, textColor=colors.HexColor("#475569"), alignment=1)
    st_lbl = ParagraphStyle("VrLbl", fontName=font_bold, fontSize=10, leading=14, textColor=colors.HexColor("#334155"), alignment=2 if ar else 0)
    st_val = ParagraphStyle("VrVal", fontName=font_reg, fontSize=10, leading=14, textColor=colors.HexColor("#0F172A"), alignment=0 if ar else 2)
    st_amt = ParagraphStyle("VrAmt", fontName=font_bold, fontSize=14, leading=18, textColor=colors.HexColor("#047857"), alignment=1)
    st_note = ParagraphStyle("VrNote", fontName=font_reg, fontSize=9, leading=13, textColor=colors.HexColor("#64748B"), alignment=1)

    def _p(txt: str, st: ParagraphStyle, bold: bool = False):
        try:
            return make_paragraph(txt, st, bold=bold)
        except Exception:
            return Paragraph(txt, st)

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A5,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )

    elements = [
        _p("وصل إيداع مالي (Versement)" if ar else "REÇU DE VERSEMENT", st_title, bold=True),
        _p(f"StockLam  •  {ref_code}  •  {ts.strftime('%Y-%m-%d %H:%M')}", st_sub),
        Spacer(1, 5 * mm),
    ]

    # Big highlighted amount box
    amt_tbl = Table(
        [[_p(f"{format_money(amount)} DA", st_amt, bold=True)]],
        colWidths=[doc.width],
    )
    amt_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#ECFDF5")),
            ("BOX", (0, 0), (-1, -1), 1.4, colors.HexColor("#10B981")),
            ("TOPPADDING", (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ])
    )
    elements.append(amt_tbl)
    elements.append(Spacer(1, 5 * mm))

    alloc_txt = (
        (
            f"تسوية البون {allocated_order_num} ({format_money(allocated_amount)} DA)"
            if allocated_order_num
            else "رصيد حر في Portefeuille"
        )
        if ar
        else (
            f"Affecté au bon {allocated_order_num} ({format_money(allocated_amount)} DA)"
            if allocated_order_num
            else "Dépôt libre en Portefeuille"
        )
    )

    rows_data = [
        ("الزبون :" if ar else "Client :", client_name),
        ("طريقة الدفع :" if ar else "Mode de paiement :", str(payment_method)),
        ("الوجهة :" if ar else "Affectation :", alloc_txt),
        ("الرصيد السابق :" if ar else "Ancien solde :", f"{format_money(prev_balance)} DA"),
        ("الرصيد الجديد :" if ar else "Nouveau solde :", f"{format_money(new_balance)} DA"),
    ]
    if notes:
        rows_data.append(("ملاحظة :" if ar else "Observation :", notes))

    tbl_rows = []
    for k, v in rows_data:
        if ar:
            tbl_rows.append([_p(v, st_val), _p(k, st_lbl, bold=True)])
        else:
            tbl_rows.append([_p(k, st_lbl, bold=True), _p(v, st_val)])

    info_tbl = Table(tbl_rows, colWidths=[doc.width * 0.56, doc.width * 0.44] if ar else [doc.width * 0.44, doc.width * 0.56])
    info_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
            ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#CBD5E1")),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ])
    )
    elements.append(info_tbl)
    elements.append(Spacer(1, 8 * mm))

    # Signature line
    sig_row = (
        [_p("إمضاء الزبون", st_note), _p("إمضاء وختم المحل", st_note)]
        if ar
        else [_p("Signature client", st_note), _p("Cachet & signature magasin", st_note)]
    )
    sig_tbl = Table([sig_row], colWidths=[doc.width * 0.5, doc.width * 0.5])
    sig_tbl.setStyle(
        TableStyle([
            ("LINEABOVE", (0, 0), (0, 0), 0.7, colors.HexColor("#94A3B8")),
            ("LINEABOVE", (1, 0), (1, 0), 0.7, colors.HexColor("#94A3B8")),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
        ])
    )
    elements.append(sig_tbl)
    elements.append(Spacer(1, 4 * mm))
    elements.append(
        _p(
            "هذا الوصل يثبت استلام المبلغ في حساب الزبون (Portefeuille Client)."
            if ar
            else "Ce reçu atteste le versement enregistré sur le Portefeuille Client.",
            st_note,
        )
    )

    doc.build(elements)
    if open_after:
        QDesktopServices.openUrl(QUrl.fromLocalFile(output_path))
    return output_path
