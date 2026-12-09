# -*- coding: utf-8 -*-
"""
Professional Bilingual (Arabic RTL / French LTR) & A4/A5 PDF Exporter for Desk Vouchers:
- Order Desk vouchers (`BON_C`, `BON_CREDIT`, `BON_LIVRAISON`, `BON_VERSEMENT`)
- Sortie Magasin vouchers (`BON_SORTIE`, `BON_ROUGE`)
"""

import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtWidgets import QFileDialog, QMessageBox

from i18n import tr
from ui.widgets.settings.pdf.pdf_document_service import (
    HAS_REPORTLAB,
    doc_tr,
    format_doc_money,
    get_doc_metrics,
    make_doc_styles,
    make_paragraph,
    make_paragraphs_block,
    make_stamp_header_drawer,
    resolve_pdf_preferences,
    rtl_row,
    rtl_widths,
    scale_widths,
    shape_line,
)
from ui.widgets.settings.pdf.pdf_stamp import SignatureFooter, get_active_stamp

logger = logging.getLogger("StockLam.UI.BonPDFExport")

if HAS_REPORTLAB:
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle


BOND_TITLE_KEYS = {
    "BON_C": "pdf_docs.bon_c",
    "BON_CREDIT": "pdf_docs.bon_credit",
    "BON_LIVRAISON": "pdf_docs.bon_livraison",
    "BON_VERSEMENT": "pdf_docs.bon_versement",
}


def _resolve_save_path(parent_widget: Any, dialog_title: str, default_name: str, pdf_filter: str) -> Optional[str]:
    path, _ = QFileDialog.getSaveFileName(parent_widget, dialog_title, default_name, pdf_filter)
    return path or None


def _open_pdf_if_interactive(path: str) -> None:
    if not os.environ.get("PYTEST_CURRENT_TEST") and hasattr(os, "startfile"):
        try:
            os.startfile(path)
        except Exception:
            pass


def _build_two_col_header(
    store_lines: List[Tuple[str, bool]],
    bon_lines: List[Tuple[str, bool]],
    doc_lang: str,
    metrics: Dict[str, Any],
    styles: Dict[str, Any],
    accent_hex: str,
    bg_hex: str = "#F8FAFC",
    border_hex: str = "#CBD5E1",
) -> Table:
    """Create a symmetric 2-column header block mirrored properly for RTL Arabic or LTR French."""
    avail_w = metrics["avail_w"]
    col_w = [avail_w * 0.50, avail_w * 0.50]
    pad = metrics["cell_pad"] + 2.0
    col_inner_w = col_w[0] - (2 * pad)

    left_flow = make_paragraphs_block(store_lines, styles["body"], max_width_pt=col_inner_w)
    right_flow = make_paragraphs_block(bon_lines, styles["body_opposite"], max_width_pt=col_inner_w)
    row = rtl_row([left_flow, right_flow], doc_lang)

    tbl = Table([row], colWidths=col_w)
    tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg_hex)),
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor(border_hex)),
                ("LINEABOVE", (0, 0), (-1, 0), 2.0, colors.HexColor(accent_hex)),
                ("LEFTPADDING", (0, 0), (-1, -1), pad),
                ("RIGHTPADDING", (0, 0), (-1, -1), pad),
                ("TOPPADDING", (0, 0), (-1, -1), pad),
                ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
            ]
        )
    )
    return tbl


def _build_signature_block(
    data_manager: Any,
    prefs: Dict[str, Any],
    metrics: Dict[str, Any],
    left_label: str,
    right_label: str,
) -> Optional[Any]:
    settings = prefs["settings"]
    local_store = prefs["local_store"]
    stamp_provider = getattr(data_manager, "company_settings", None) or local_store
    active_stamp = get_active_stamp(stamp_provider)
    return SignatureFooter(
        left_label,
        right_label,
        float(settings.get("footer_left_x_cm", 1.0)),
        float(settings.get("footer_right_x_cm", 12.0)),
        float(settings.get("footer_height_cm", 2.2)),
        active_stamp,
        float(settings.get("footer_stamp_gap_cm", 0.3)),
        float(settings.get("footer_stamp_area_w_cm", 5.5)),
        float(settings.get("footer_stamp_area_h_cm", 3.0)),
        doc_lang=prefs["doc_lang"],
        paper_size=prefs["paper_size"],
    )


def export_order_bon_to_pdf(
    data_manager: Any,
    order_data: Dict[str, Any],
    parent_widget=None,
    output_path: Optional[str] = None,
    paper_size: Optional[str] = None,
    doc_language: Optional[str] = None,
) -> Optional[str]:
    """Export any Order Desk bon (BC, BCredit, BL, Versement) to bilingual A4/A5 PDF."""
    if not HAS_REPORTLAB:
        if parent_widget:
            QMessageBox.warning(
                parent_widget,
                tr("desks.pdf.unavailable_title"),
                tr("desks.pdf.unavailable_body"),
            )
        return None

    order_id = order_data.get("Order_ID") or order_data.get("order_id")
    full_order = dict(order_data)
    if data_manager and hasattr(data_manager, "bonds") and order_id:
        if not full_order.get("lines") or not full_order.get("Client_Name"):
            fetched = data_manager.bonds.get_order_by_id(int(order_id))
            if isinstance(fetched, dict):
                merged = dict(fetched)
                merged.update({k: v for k, v in full_order.items() if v is not None and k != "lines"})
                if not merged.get("lines"):
                    merged["lines"] = fetched.get("lines") or []
                full_order = merged

    prefs = resolve_pdf_preferences(data_manager, paper_override=paper_size, lang_override=doc_language)
    doc_lang = prefs["doc_lang"]
    metrics = get_doc_metrics(prefs["paper_size"])
    accent_hex = prefs["theme_color"]
    styles = make_doc_styles(doc_lang, metrics, accent_hex=accent_hex)
    company = prefs["company"]

    order_num = str(full_order.get("Order_Number") or full_order.get("order_number") or f"BON-{order_id or 0}")
    bond_type = str(full_order.get("Bond_Type") or full_order.get("bond_type") or "BON_C").upper()
    doc_title = doc_tr(BOND_TITLE_KEYS.get(bond_type, "pdf_docs.bon_commande"), doc_lang)
    client_name = str(full_order.get("Client_Name") or doc_tr("pdf_docs.default_client", doc_lang))
    client_phone = str(full_order.get("Client_Phone") or "")
    delivery_addr = str(full_order.get("Delivery_Address") or "")
    raw_date = str(full_order.get("Order_Date") or datetime.now().strftime("%Y-%m-%d %H:%M"))
    total_ttc = float(full_order.get("Total_Amount_TTC") or full_order.get("total_ttc") or 0.0)
    paid_so_far = float(full_order.get("Amount_Paid_So_Far") or 0.0)
    rem_credit = float(
        full_order.get("Amount_Remaining_Credit")
        if full_order.get("Amount_Remaining_Credit") is not None
        else total_ttc
    )
    lines = full_order.get("lines") or []

    path = output_path or _resolve_save_path(
        parent_widget,
        tr("desks.pdf.save_bon_title"),
        f"{order_num.replace('/', '-').replace(' ', '_')}.pdf",
        tr("desks.pdf.pdf_filter"),
    )
    if not path:
        return None

    try:
        margin_pt = metrics["margin_pt"]
        has_banner = bool(prefs["local_store"].load_banner_bytes(prefs["settings"]))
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

        accent = colors.HexColor(accent_hex)
        border_gray = colors.HexColor("#CBD5E1")
        bg_light = colors.HexColor("#F8FAFC")
        elements: List[Any] = []

        elements.append(make_paragraph(doc_title, styles["title"], max_width_pt=metrics["avail_w"], bold=True))
        elements.append(Spacer(1, metrics["spacer_sm"]))

        store_lines: List[Tuple[str, bool]] = [(company["name"], True)]
        if company["address"]:
            store_lines.append((company["address"], False))
        if company["phone"]:
            store_lines.append((f"{doc_tr('pdf_docs.tel', doc_lang)} {company['phone']}", False))
        store_lines.append((f"{doc_tr('pdf_docs.date', doc_lang)} {raw_date}", False))

        bon_lines: List[Tuple[str, bool]] = [
            (f"{doc_tr('pdf_docs.bon_no', doc_lang)} {order_num}", True),
            (f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}", True),
        ]
        if client_phone:
            bon_lines.append((f"{doc_tr('pdf_docs.tel', doc_lang)} {client_phone}", False))
        if delivery_addr:
            bon_lines.append((f"{doc_tr('pdf_docs.delivery', doc_lang)} {delivery_addr}", False))

        elements.append(_build_two_col_header(store_lines, bon_lines, doc_lang, metrics, styles, accent_hex))
        elements.append(Spacer(1, metrics["spacer_md"]))

        # Articles Table (scaled & ordered cleanly for A4/A5 and FR/AR)
        base_weights = [0.8, 4.4, 2.2, 2.0, 1.7, 1.0, 2.5, 2.6]
        col_widths = rtl_widths(scale_widths(base_weights, metrics["avail_w"]), doc_lang)
        w_ltr = scale_widths(base_weights, metrics["avail_w"])
        pad = metrics["cell_pad"]

        raw_headers = [
            doc_tr("pdf_docs.col_num", doc_lang),
            doc_tr("pdf_docs.col_designation", doc_lang),
            doc_tr("pdf_docs.col_ref_barcode", doc_lang),
            doc_tr("pdf_docs.col_brand", doc_lang),
            doc_tr("pdf_docs.col_color", doc_lang),
            doc_tr("pdf_docs.col_qty", doc_lang),
            doc_tr("pdf_docs.col_unit_ttc", doc_lang),
            doc_tr("pdf_docs.col_total_ttc", doc_lang),
        ]
        hdr_cells = [
            make_paragraph(h, styles["tbl_header_center"] if i in (0, 2, 5) else styles["tbl_header"], bold=True)
            for i, h in enumerate(raw_headers)
        ]
        table_rows: List[List[Any]] = [rtl_row(hdr_cells, doc_lang)]

        for idx, ln in enumerate(lines, start=1):
            p_name = str(ln.get("Product_Name") or ln.get("name") or "")
            bc_str = str(ln.get("Barcode") or ln.get("barcode") or "").strip()
            ref_str = str(ln.get("Manuf_Cat_No") or ln.get("Primary_Ref") or ln.get("ref") or "").strip()
            if bc_str and ref_str and bc_str != ref_str:
                code_str = f"{bc_str} | {ref_str}"
            else:
                code_str = bc_str or ref_str or "—"
            brand = str(ln.get("Brand_Mark") or ln.get("mark") or "-")
            color = str(ln.get("Color_Finish") or ln.get("coloure") or ln.get("color") or "-")
            qty = int(ln.get("Quantity_Ordered") or ln.get("quantity") or 1)
            u_ttc = float(ln.get("Unit_Price_TTC") or ln.get("unit_price_ttc") or 0.0)
            l_ttc = float(ln.get("Line_Total_TTC") or (qty * u_ttc))

            row_cells = [
                make_paragraph(str(idx), styles["tbl_cell_center"]),
                make_paragraph(p_name, styles["tbl_cell"], max_width_pt=max(40.0, w_ltr[1] - 2 * pad)),
                make_paragraph(code_str, styles["tbl_cell_center"], max_width_pt=max(24.0, w_ltr[2] - 2 * pad)),
                make_paragraph(brand, styles["tbl_cell_center"], max_width_pt=max(24.0, w_ltr[3] - 2 * pad)),
                make_paragraph(color, styles["tbl_cell_center"], max_width_pt=max(24.0, w_ltr[4] - 2 * pad)),
                make_paragraph(str(qty), styles["tbl_cell_center"]),
                make_paragraph(format_doc_money(u_ttc, doc_lang), styles["tbl_cell_num"]),
                make_paragraph(format_doc_money(l_ttc, doc_lang), styles["tbl_cell_num"], bold=True),
            ]
            table_rows.append(rtl_row(row_cells, doc_lang))

        items_table = Table(table_rows, colWidths=col_widths, repeatRows=1)
        items_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), accent),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("GRID", (0, 0), (-1, -1), 0.5, border_gray),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, bg_light]),
                    ("LEFTPADDING", (0, 0), (-1, -1), pad),
                    ("RIGHTPADDING", (0, 0), (-1, -1), pad),
                    ("TOPPADDING", (0, 0), (-1, -1), pad),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
                ]
            )
        )
        elements.append(items_table)
        elements.append(Spacer(1, metrics["spacer_md"]))

        # Summary Totals
        tot_rows_raw: List[List[Any]] = [
            [
                make_paragraph(doc_tr("pdf_docs.total_ttc", doc_lang), styles["total_label"], bold=True),
                make_paragraph(format_doc_money(total_ttc, doc_lang), styles["total_value"], bold=True),
            ]
        ]
        if bond_type == "BON_LIVRAISON" and (paid_so_far > 0 or rem_credit < total_ttc):
            tot_rows_raw.append([
                make_paragraph(doc_tr("pdf_docs.advance_paid", doc_lang), styles["body"], bold=True),
                make_paragraph(format_doc_money(paid_so_far, doc_lang), styles["tbl_cell_num"], bold=True),
            ])
            tot_rows_raw.append([
                make_paragraph(doc_tr("pdf_docs.remaining_due", doc_lang), styles["body"], bold=True),
                make_paragraph(format_doc_money(rem_credit, doc_lang), styles["tbl_cell_num"], bold=True),
            ])

        tot_rows = [rtl_row(r, doc_lang) for r in tot_rows_raw]
        tot_widths = rtl_widths(scale_widths([4.4, 3.8], metrics["avail_w"] * 0.52), doc_lang)
        tot_table = Table(tot_rows, colWidths=tot_widths, hAlign="LEFT" if doc_lang == "ar" else "RIGHT")
        tot_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), bg_light),
                    ("BOX", (0, 0), (-1, -1), 0.7, accent),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, border_gray),
                    ("LEFTPADDING", (0, 0), (-1, -1), pad + 2),
                    ("RIGHTPADDING", (0, 0), (-1, -1), pad + 2),
                    ("TOPPADDING", (0, 0), (-1, -1), pad),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
                ]
            )
        )
        elements.append(tot_table)
        elements.append(Spacer(1, metrics["spacer_md"]))

        elements.append(
            _build_signature_block(
                data_manager,
                prefs,
                metrics,
                doc_tr("pdf_docs.sign_store", doc_lang),
                doc_tr("pdf_docs.sign_client", doc_lang),
            )
        )

        banner_drawer = make_stamp_header_drawer(prefs, metrics)
        doc.build(elements, onFirstPage=banner_drawer, onLaterPages=banner_drawer)
        _open_pdf_if_interactive(path)
        return path
    except Exception as err:
        logger.error(f"Failed to generate Bon PDF: {err}", exc_info=True)
        if parent_widget:
            QMessageBox.critical(
                parent_widget,
                tr("desks.pdf.error_title"),
                tr("desks.pdf.error_bon_body", err=err),
            )
        return None


def export_exit_bon_to_pdf(
    data_manager: Any,
    order_data: Dict[str, Any],
    exit_info: Optional[Dict[str, Any]] = None,
    parent_widget=None,
    output_path: Optional[str] = None,
    paper_size: Optional[str] = None,
    doc_language: Optional[str] = None,
) -> Optional[str]:
    """Export Sortie Magasin voucher ('Bon de Sortie' or 'Bon Rouge') to bilingual A4/A5 PDF."""
    if not HAS_REPORTLAB:
        if parent_widget:
            QMessageBox.warning(
                parent_widget,
                tr("desks.pdf.unavailable_title"),
                tr("desks.pdf.unavailable_body"),
            )
        return None

    exit_info = dict(exit_info or {})
    doc_type = str(exit_info.get("exit_doc_type") or "BON_SORTIE").strip().upper()
    is_rouge = doc_type == "BON_ROUGE"

    prefs = resolve_pdf_preferences(data_manager, paper_override=paper_size, lang_override=doc_language)
    doc_lang = prefs["doc_lang"]
    metrics = get_doc_metrics(prefs["paper_size"])
    accent_hex = "#B91C1C" if is_rouge else prefs["theme_color"]
    accent_bg_hex = "#FEF2F2" if is_rouge else "#F0FDFA"
    styles = make_doc_styles(doc_lang, metrics, accent_hex=accent_hex)
    company = prefs["company"]

    doc_title = doc_tr("pdf_docs.bon_rouge" if is_rouge else "pdf_docs.bon_sortie", doc_lang)
    exit_num = str(
        exit_info.get("exit_bond_number")
        or order_data.get("Exit_Bond_Number")
        or f"{'BRG' if is_rouge else 'BS'}-{order_data.get('Order_ID', 0)}"
    )
    gate_pass = str(exit_info.get("gate_pass") or "")
    order_num = str(order_data.get("Order_Number") or f"#{order_data.get('Order_ID', 0)}")
    client_name = str(order_data.get("Client_Name") or doc_tr("pdf_docs.default_client", doc_lang))
    client_phone = str(order_data.get("Client_Phone") or "")
    delivery_addr = str(order_data.get("Delivery_Address") or "")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    path = output_path or _resolve_save_path(
        parent_widget,
        tr("desks.pdf.save_exit_title", doc_title=doc_title),
        f"{exit_num.replace('/', '-').replace(' ', '_')}.pdf",
        tr("desks.pdf.pdf_filter"),
    )
    if not path:
        return None

    try:
        margin_pt = metrics["margin_pt"]
        doc = SimpleDocTemplate(
            path,
            pagesize=metrics["pagesize"],
            leftMargin=margin_pt,
            rightMargin=margin_pt,
            topMargin=margin_pt,
            bottomMargin=margin_pt,
        )

        accent = colors.HexColor(accent_hex)
        accent_bg = colors.HexColor(accent_bg_hex)
        border_gray = colors.HexColor("#CBD5E1")
        bg_light = colors.HexColor("#F8FAFC")
        pad = metrics["cell_pad"]
        elements: List[Any] = []

        # Title + Metadata header
        store_lines: List[Tuple[str, bool]] = [(company["name"], True)]
        if company["address"]:
            store_lines.append((company["address"], False))
        if company["phone"]:
            store_lines.append((f"{doc_tr('pdf_docs.tel', doc_lang)} {company['phone']}", False))

        meta_lines: List[Tuple[str, bool]] = [
            (doc_title, True),
            (f"{doc_tr('pdf_docs.bon_no', doc_lang)} {exit_num}", True),
            (f"{doc_tr('pdf_docs.order_bon_ref', doc_lang)} {order_num}", False),
            (f"{doc_tr('pdf_docs.date', doc_lang)} {now_str}", False),
        ]
        if gate_pass:
            meta_lines.append((f"{doc_tr('pdf_docs.gate_pass', doc_lang)} {gate_pass}", False))

        elements.append(
            _build_two_col_header(
                store_lines,
                meta_lines,
                doc_lang,
                metrics,
                styles,
                accent_hex,
                bg_hex="#FFFFFF",
                border_hex=accent_hex,
            )
        )
        elements.append(Spacer(1, metrics["spacer_sm"]))

        # Client Summary Card
        c_widths = rtl_widths(scale_widths([10.5, 7.3], metrics["avail_w"]), doc_lang)
        client_rows_raw = [
            [
                make_paragraph(f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}", styles["body"], bold=True),
                make_paragraph(f"{doc_tr('pdf_docs.tel', doc_lang)} {client_phone or '—'}", styles["body"]),
            ],
            [
                make_paragraph(f"{doc_tr('pdf_docs.delivery_address', doc_lang)} {delivery_addr or '—'}", styles["body"]),
                make_paragraph(
                    f"{doc_tr('pdf_docs.status', doc_lang)} {doc_tr('pdf_docs.status_exit_validated', doc_lang)}",
                    styles["body"],
                    bold=True,
                ),
            ],
        ]
        c_tbl = Table([rtl_row(r, doc_lang) for r in client_rows_raw], colWidths=c_widths)
        c_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), accent_bg),
                    ("BOX", (0, 0), (-1, -1), 0.7, border_gray),
                    ("LEFTPADDING", (0, 0), (-1, -1), pad + 2),
                    ("RIGHTPADDING", (0, 0), (-1, -1), pad + 2),
                    ("TOPPADDING", (0, 0), (-1, -1), pad),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
                ]
            )
        )
        elements.append(c_tbl)
        elements.append(Spacer(1, metrics["spacer_sm"]))

        # Scanned Items Table
        scanned_lines = exit_info.get("scanned_lines") or []
        raw_lines = order_data.get("lines") or []
        col_widths = rtl_widths(scale_widths([0.9, 5.5, 2.8, 3.0, 1.3, 4.3], metrics["avail_w"]), doc_lang)
        w_ltr = scale_widths([0.9, 5.5, 2.8, 3.0, 1.3, 4.3], metrics["avail_w"])

        raw_headers = [
            doc_tr("pdf_docs.col_num", doc_lang),
            doc_tr("pdf_docs.col_product", doc_lang),
            doc_tr("pdf_docs.col_brand_color", doc_lang),
            doc_tr("pdf_docs.col_ref_barcode", doc_lang),
            doc_tr("pdf_docs.col_qty", doc_lang),
            doc_tr("pdf_docs.col_scanned_codes", doc_lang),
        ]
        table_rows: List[List[Any]] = [
            rtl_row(
                [
                    make_paragraph(h, styles["tbl_header_center"] if i in (0, 4) else styles["tbl_header"], bold=True)
                    for i, h in enumerate(raw_headers)
                ],
                doc_lang,
            )
        ]

        total_units = 0
        verified_txt = doc_tr("pdf_docs.verified", doc_lang)
        src_items = scanned_lines if scanned_lines else raw_lines
        for idx, item in enumerate(src_items, 1):
            if scanned_lines:
                qty = int(item.get("qty_required") or item.get("qty_ordered") or 1)
                pname = str(item.get("product_name") or "")
                meta = " / ".join(p for p in (item.get("brand", ""), item.get("color", "")) if p) or "—"
                ref_code = str(item.get("code_display") or "—")
                codes_str = ", ".join(item.get("scanned_codes") or []) or verified_txt
            else:
                qty = int(item.get("Quantity_Ordered") or 1)
                pname = str(item.get("Product_Name") or "")
                meta = " / ".join(p for p in (item.get("Brand_Mark", ""), item.get("Color_Finish", "")) if p) or "—"
                ref_code = str(item.get("Barcode") or item.get("Manuf_Cat_No") or "—")
                codes_str = verified_txt
            total_units += qty

            row_cells = [
                make_paragraph(str(idx), styles["tbl_cell_center"]),
                make_paragraph(pname, styles["tbl_cell"], max_width_pt=max(36.0, w_ltr[1] - 2 * pad)),
                make_paragraph(meta, styles["tbl_cell_center"], max_width_pt=max(24.0, w_ltr[2] - 2 * pad)),
                make_paragraph(ref_code, styles["tbl_cell_center"], max_width_pt=max(24.0, w_ltr[3] - 2 * pad)),
                make_paragraph(str(qty), styles["tbl_cell_center"]),
                make_paragraph(codes_str, styles["tbl_cell"], max_width_pt=max(36.0, w_ltr[5] - 2 * pad)),
            ]
            table_rows.append(rtl_row(row_cells, doc_lang))

        items_tbl = Table(table_rows, colWidths=col_widths, repeatRows=1)
        items_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), accent),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("GRID", (0, 0), (-1, -1), 0.5, border_gray),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, bg_light]),
                    ("LEFTPADDING", (0, 0), (-1, -1), pad),
                    ("RIGHTPADDING", (0, 0), (-1, -1), pad),
                    ("TOPPADDING", (0, 0), (-1, -1), pad),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
                ]
            )
        )
        elements.append(items_tbl)
        elements.append(Spacer(1, metrics["spacer_sm"]))

        summary_txt = doc_tr("pdf_docs.total_units_out", doc_lang, count=total_units)
        elements.append(make_paragraph(summary_txt, styles["body"], max_width_pt=metrics["avail_w"], bold=True))
        elements.append(Spacer(1, metrics["spacer_md"] * 1.4))

        # 3-Column Signatures (mirrored for RTL)
        sig_cols = scale_widths([5.9, 5.9, 6.0], metrics["avail_w"])
        sig_titles = [
            make_paragraph(doc_tr("pdf_docs.sign_warehouse", doc_lang), styles["sign"], bold=True),
            make_paragraph(doc_tr("pdf_docs.sign_security", doc_lang), styles["sign"], bold=True),
            make_paragraph(doc_tr("pdf_docs.sign_client_driver", doc_lang), styles["sign"], bold=True),
        ]
        sig_lines = [make_paragraph(shape_line("__________________"), styles["sign"]) for _ in range(3)]
        sig_tbl = Table([rtl_row(sig_titles, doc_lang), rtl_row(sig_lines, doc_lang)], colWidths=rtl_widths(sig_cols, doc_lang))
        sig_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 1), (-1, 1), 16)]))
        elements.append(sig_tbl)

        doc.build(elements)
        _open_pdf_if_interactive(path)
        return path
    except Exception as err:
        logger.error(f"Failed to generate Exit Bon PDF: {err}", exc_info=True)
        if parent_widget:
            QMessageBox.critical(
                parent_widget,
                tr("desks.pdf.error_title"),
                tr("desks.pdf.error_exit_body", doc_title=doc_title, err=err),
            )
        return None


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

    prefs = resolve_pdf_preferences(data_manager, paper_override=paper_size, lang_override=doc_language)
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
        has_banner = bool(prefs["local_store"].load_banner_bytes(prefs["settings"]))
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
        elements: List[Any] = [
            make_paragraph(doc_title, styles["title"], max_width_pt=metrics["avail_w"], bold=True),
            Spacer(1, metrics["spacer_sm"]),
        ]

        store_lines: List[Tuple[str, bool]] = [(company["name"], True)]
        if company["address"]:
            store_lines.append((company["address"], False))
        if company["phone"]:
            store_lines.append((f"{doc_tr('pdf_docs.tel', doc_lang)} {company['phone']}", False))
        store_lines.append((f"{doc_tr('pdf_docs.date', doc_lang)} {rec_date}", False))

        ticket_lines: List[Tuple[str, bool]] = [
            (f"{doc_tr('pdf_docs.ticket_no', doc_lang)} {ticket_no}", True),
            (f"{doc_tr('pdf_docs.barcode', doc_lang)} {bon_barcode}", False),
            (f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}", True),
        ]
        elements.append(_build_two_col_header(store_lines, ticket_lines, doc_lang, metrics, styles, accent_hex))
        elements.append(Spacer(1, metrics["spacer_md"]))

        col_w = rtl_widths(scale_widths([5.5, 12.3], metrics["avail_w"]), doc_lang)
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
        det_tbl = Table([rtl_row(r, doc_lang) for r in details_rows], colWidths=col_w)
        det_tbl.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                    ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), pad),
                    ("RIGHTPADDING", (0, 0), (-1, -1), pad),
                    ("TOPPADDING", (0, 0), (-1, -1), pad),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
                ]
            )
        )
        elements.append(det_tbl)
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

        banner_drawer = make_stamp_header_drawer(prefs, metrics)
        doc.build(elements, onFirstPage=banner_drawer, onLaterPages=banner_drawer)
        _open_pdf_if_interactive(path)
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
