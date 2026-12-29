# -*- coding: utf-8 -*-

"""Direct voucher printing and SAV repair voucher PDF exporter."""

import os
import tempfile
from datetime import datetime
from typing import Any, Dict, List, Optional
from PySide6.QtWidgets import QMessageBox
from i18n import tr
from ui.widgets.settings.pdf.pdf_document_service import (
    HAS_REPORTLAB,
    build_document_header,
    build_info_card,
    doc_tr,
    get_doc_metrics,
    has_top_banner,
    make_doc_styles,
    make_paragraph,
    make_stamp_header_drawer,
    resolve_doc_type_config,
    sanitize_barcode_value,
    scale_widths,
)
import sys
from ._helpers import _build_signature_block, _resolve_save_path, logger
from ._order_bon_pdf import export_order_bon_to_pdf

if HAS_REPORTLAB:
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Spacer


def _pkg():
    return sys.modules[__package__]


def print_bon_directly(
    data_manager: Any,
    order_data: Dict[str, Any],
    parent_widget=None,
    paper_size: Optional[str] = None,
    doc_language: Optional[str] = None,
) -> Optional[str]:
    """Generate a temporary Bon PDF and send it directly to the default system printer."""
    order_id = order_data.get("Order_ID") or order_data.get("order_id")
    order_num = str(order_data.get("Order_Number") or order_data.get("order_number") or f"BON-{order_id or 0}")
    safe_name = order_num.replace("/", "-").replace("\\", "-").replace(" ", "_")
    fd, tmp_path = tempfile.mkstemp(prefix=f"{safe_name}_", suffix=".pdf")
    os.close(fd)

    pdf_path = export_order_bon_to_pdf(
        data_manager,
        order_data,
        parent_widget=parent_widget,
        output_path=tmp_path,
        paper_size=paper_size,
        doc_language=doc_language,
        open_after=False,
    )
    if not pdf_path:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        return None

    if not os.environ.get("PYTEST_CURRENT_TEST") and hasattr(os, "startfile"):
        try:
            os.startfile(pdf_path, "print")
        except Exception as err:
            logger.warning(f"Direct PDF print failed ({err}); opening PDF in default viewer instead.")
            _pkg()._open_pdf_if_interactive(pdf_path)

    return pdf_path


def export_sav_bon_to_pdf(
    data_manager: Any,
    ticket: Dict[str, Any],
    parent_widget=None,
    output_path: Optional[str] = None,
    paper_size: Optional[str] = None,
    doc_language: Optional[str] = None,
) -> Optional[str]:
    """Export SAV Repair Ticket ('Bon de Réparation') to bilingual A4/A5 PDF."""
    if not HAS_REPORTLAB:
        if parent_widget:
            QMessageBox.warning(
                parent_widget,
                tr("desks.pdf.unavailable_title"),
                tr("desks.pdf.unavailable_body"),
            )
        return None

    prefs = _pkg().resolve_pdf_preferences(data_manager, paper_override=paper_size, lang_override=doc_language)
    doc_lang = prefs["doc_lang"]
    metrics = get_doc_metrics(prefs["paper_size"])
    accent_hex = prefs["theme_color"]
    styles = make_doc_styles(doc_lang, metrics, accent_hex=accent_hex)
    company = prefs["company"]
    pad = metrics["cell_pad"]

    ticket_no = str(ticket.get("Ticket_Number") or f"SAV-{ticket.get('Ticket_ID', 0)}")
    bon_barcode = str(ticket.get("Bon_Reparation_Barcode") or ticket_no)
    doc_title = doc_tr("pdf_docs.sav_title", doc_lang)
    client_name = str(ticket.get("Client_Name") or doc_tr("pdf_docs.default_client", doc_lang))
    product_name = str(ticket.get("Product_Name") or "—")
    serial_num = str(ticket.get("Serial_Number") or "—")
    symptom = str(ticket.get("Customer_Stated_Symptom") or "—")
    rec_date = str(ticket.get("Reception_Date") or datetime.now().strftime("%Y-%m-%d %H:%M"))[:16]
    warranty_str = doc_tr(
        "pdf_docs.warranty_yes" if ticket.get("Is_Under_Warranty") else "pdf_docs.warranty_no",
        doc_lang,
    )

    path = output_path or _resolve_save_path(
        parent_widget,
        tr("desks.pdf.save_bon_title"),
        f"{bon_barcode.replace('/', '-').replace(' ', '_')}.pdf",
        tr("desks.pdf.pdf_filter"),
    )
    if not path:
        return None

    try:
        margin_pt = metrics["margin_pt"]
        has_banner = has_top_banner(prefs)
        top_margin = (
            max(margin_pt, float(prefs["settings"].get("banner_height_cm", 4.8)) * cm * metrics["scale"] + 8)
            if has_banner
            else margin_pt
        )
        doc = SimpleDocTemplate(
            path,
            pagesize=metrics["pagesize"],
            leftMargin=margin_pt,
            rightMargin=margin_pt,
            topMargin=top_margin,
            bottomMargin=margin_pt,
        )
        bc_sav = sanitize_barcode_value(bon_barcode) or sanitize_barcode_value(ticket_no) or f"SAV-{ticket.get('Ticket_ID', 0)}"
        sav_cfg = resolve_doc_type_config(prefs, "SAV")
        elements: List[Any] = [
            build_document_header(
                doc_title=str(sav_cfg.get("title") or "").strip() or doc_title,
                doc_ref=f"{doc_tr('pdf_docs.ticket_no', doc_lang)} {ticket_no}",
                doc_date=f"{doc_tr('pdf_docs.date', doc_lang)} {rec_date}",
                barcode_value=bc_sav,
                prefs=prefs,
                metrics=metrics,
                styles=styles,
                accent_hex=str(sav_cfg.get("accent_color") or accent_hex),
                data_manager=data_manager,
                type_badge=str(sav_cfg.get("badge_code") or "SAV").strip().upper(),
                badge_font_size=sav_cfg.get("badge_font_size"),
                title_font_size=sav_cfg.get("title_font_size"),
                show_barcode=bool(sav_cfg.get("show_barcode", True)),
                show_barcode_text=bool(sav_cfg.get("show_barcode_text", False)),
                company_phone_slots=sav_cfg.get("company_phone_slots"),
            ),
            Spacer(1, metrics["spacer_sm"]),
            build_info_card(
                [[
                    make_paragraph(f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}", styles["body"], bold=True),
                    make_paragraph(f"{doc_tr('pdf_docs.barcode', doc_lang)} {bon_barcode}", styles["body"]),
                ]],
                [10.0, 7.8],
                doc_lang,
                metrics,
                accent_hex=accent_hex,
            ),
            Spacer(1, metrics["spacer_md"]),
        ]

        w_ltr = scale_widths([5.5, 12.3], metrics["avail_w"])
        details_rows = [
            [
                make_paragraph(doc_tr("pdf_docs.product", doc_lang), styles["body"], max_width_pt=w_ltr[0] - 2 * pad, bold=True),
                make_paragraph(product_name, styles["body"], max_width_pt=w_ltr[1] - 2 * pad),
            ],
            [
                make_paragraph(doc_tr("pdf_docs.serial", doc_lang), styles["body"], max_width_pt=w_ltr[0] - 2 * pad, bold=True),
                make_paragraph(serial_num, styles["body"], max_width_pt=w_ltr[1] - 2 * pad),
            ],
            [
                make_paragraph(doc_tr("pdf_docs.warranty", doc_lang), styles["body"], max_width_pt=w_ltr[0] - 2 * pad, bold=True),
                make_paragraph(warranty_str, styles["body"], max_width_pt=w_ltr[1] - 2 * pad, bold=True),
            ],
            [
                make_paragraph(doc_tr("pdf_docs.symptom", doc_lang), styles["body"], max_width_pt=w_ltr[0] - 2 * pad, bold=True),
                make_paragraph(symptom, styles["body"], max_width_pt=w_ltr[1] - 2 * pad),
            ],
        ]
        elements.append(
            build_info_card(
                details_rows,
                [5.5, 12.3],
                doc_lang,
                metrics,
                accent_hex=accent_hex,
                bg_hex="#FFFFFF",
                border_hex="#CBD5E1",
            )
        )
        elements.append(Spacer(1, metrics["spacer_md"]))

        elements.append(
            _build_signature_block(
                data_manager,
                prefs,
                metrics,
                doc_tr("pdf_docs.sign_tech", doc_lang),
                doc_tr("pdf_docs.sign_client_sav", doc_lang),
            )
        )

        banner_drawer = make_stamp_header_drawer(prefs, metrics, accent_hex=accent_hex)
        doc.build(elements, onFirstPage=banner_drawer, onLaterPages=banner_drawer)
        _pkg()._open_pdf_if_interactive(path)
        return path
    except Exception as err:
        logger.error(f"Failed to generate SAV Bon PDF: {err}", exc_info=True)
        if parent_widget:
            QMessageBox.critical(
                parent_widget,
                tr("desks.pdf.error_title"),
                tr("desks.pdf.error_bon_body", err=err),
            )
        return None
