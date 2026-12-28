# -*- coding: utf-8 -*-
"""
Professional Bilingual (Arabic RTL / French LTR) & A4/A5 PDF Exporter for Desk Vouchers:
- Order Desk vouchers (`BON_C`, `BON_CREDIT`, `BON_LIVRAISON`, `BON_VERSEMENT`)
- Sortie Magasin vouchers (`BON_SORTIE`, `BON_ROUGE`)
"""

import logging
import os
import tempfile
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtWidgets import QFileDialog, QMessageBox

from i18n import tr
from ui.widgets.settings.pdf.pdf_document_service import (
    HAS_REPORTLAB,
    build_document_header,
    build_info_card,
    doc_tr,
    format_doc_money,
    get_doc_metrics,
    has_top_banner,
    make_barcode_block,
    make_doc_styles,
    make_modern_table_style,
    make_paragraph,
    make_stamp_header_drawer,
    measure_shaped_width,
    resolve_doc_type_config,
    resolve_pdf_preferences,
    rtl_row,
    rtl_widths,
    sanitize_barcode_value,
    scale_widths,
    shape_line,
)
from ui.widgets.settings.pdf.pdf_stamp import SignatureFooter, get_active_stamp

logger = logging.getLogger("StockLam.UI.BonPDFExport")

if HAS_REPORTLAB:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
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


def _build_delivery_card_rows(
    order_dict: Dict[str, Any],
    doc_lang: str,
    styles: Dict[str, Any],
    c_col0: float,
    c_col1: float,
    delivery_mode_badge: str,
    delivery_addr: str,
    transporter_name: str = "",
    transporter_phone: str = "",
    addr_label_key: str = "pdf_docs.delivery",
) -> List[List[Any]]:
    """Builds complete delivery & transporter rows for PDF info cards."""
    rows: List[List[Any]] = []
    d_mode = str(order_dict.get("Delivery_Mode") or "").upper()
    d_phone = str(order_dict.get("Delivery_Phone") or "").strip()
    d_sched = str(order_dict.get("Delivery_Schedule_Type") or "").upper()
    d_req = str(order_dict.get("Delivery_Requested_At") or "").strip()[:16]
    d_notes = str(order_dict.get("Delivery_Notes") or "").strip()

    if doc_lang == "ar" and delivery_addr:
        addr_cell_txt = f"{doc_tr(addr_label_key, doc_lang)} {delivery_mode_badge}\n{delivery_addr}"
    else:
        addr_detail = f"{delivery_mode_badge}  •  {delivery_addr}" if delivery_addr else delivery_mode_badge
        addr_cell_txt = f"{doc_tr(addr_label_key, doc_lang)} {addr_detail}"
    # Mask last 4 digits on printed paper so a lost bon cannot expose the QR verification digits
    d_phone_masked = (d_phone[:-4] + "****") if len(d_phone) >= 6 else ("****" if d_phone else "")
    deliv_phone_txt = f"{doc_tr('pdf_docs.tel', doc_lang)} {d_phone_masked}" if (d_mode == "WITH_DELIVERY" and d_phone_masked) else ""
    rows.append([
        make_paragraph(addr_cell_txt, styles["body"], max_width_pt=c_col0),
        make_paragraph(deliv_phone_txt, styles["body"], max_width_pt=c_col1),
    ])

    if d_mode == "WITH_DELIVERY":
        if "[URGENT]" in d_notes:
            urg_lbl = "URGENT — مستعجل"
            from reportlab.lib.styles import ParagraphStyle as _PStyle
            urg_style = _PStyle(
                f"{getattr(styles['body'], 'name', 'Body')}__Urgent",
                parent=styles["body"],
                textColor=colors.HexColor("#DC2626"),
            )
            rows.append([
                make_paragraph(urg_lbl, urg_style, max_width_pt=c_col0, bold=True),
                make_paragraph("", styles["body"], max_width_pt=c_col1),
            ])
        sched_txt = ""
        if d_sched == "ON_CALL":
            sched_lbl = "Sur appel client" if doc_lang != "ar" else "حتى يتصل العميل"
            sched_txt = f"{'Horaire :' if doc_lang != 'ar' else 'الموعد :'} {sched_lbl}"
        elif d_sched == "ON_STORE_CALL":
            sched_lbl = "Appel du magasin" if doc_lang != "ar" else "حتى يتصل المحل"
            sched_txt = f"{'Horaire :' if doc_lang != 'ar' else 'الموعد :'} {sched_lbl}"
        elif d_req:
            sched_txt = f"{'Livraison prévue :' if doc_lang != 'ar' else 'موعد التوصيل :'} {d_req}"
        import re as _re_pdf
        # Never leak internal system tags (especially [TRANSPORT_FEE:...]) onto printed bons!
        d_notes_clean = _re_pdf.sub(r"\[(?:TRANSPORT_FEE:\d+|URGENT|MONTER_MAGASIN|CLIENT_APPELÉ|DÉLIVRÉ|MAGASIN\s*→\s*CLIENT|QR_VER:[^\]]+)\]", "", d_notes)
        d_notes_clean = _re_pdf.sub(r"(\s*\|\s*){2,}", " | ", d_notes_clean).strip(" |")
        notes_txt = f"{'Notes :' if doc_lang != 'ar' else 'ملاحظات :'} {d_notes_clean}" if d_notes_clean else ""
        if sched_txt or notes_txt:
            rows.append([
                make_paragraph(sched_txt or notes_txt, styles["body"], max_width_pt=c_col0),
                make_paragraph(notes_txt if sched_txt else "", styles["body"], max_width_pt=c_col1),
            ])

    tr_n = str(transporter_name or "").strip()
    tr_p = str(transporter_phone or "").strip()
    if tr_n:
        rows.append([
            make_paragraph(f"{doc_tr('pdf_docs.transporter', doc_lang)} {tr_n}", styles["body"], max_width_pt=c_col0, bold=True),
            make_paragraph(f"{doc_tr('pdf_docs.tel', doc_lang)} {tr_p or '—'}", styles["body"], max_width_pt=c_col1),
        ])
    return rows


def export_order_bon_to_pdf(
    data_manager: Any,
    order_data: Dict[str, Any],
    parent_widget=None,
    output_path: Optional[str] = None,
    paper_size: Optional[str] = None,
    doc_language: Optional[str] = None,
    open_after: bool = True,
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
        if not full_order.get("lines") or not full_order.get("Client_Name") or full_order.get("Delivery_Mode") is None:
            fetched = data_manager.bonds.get_order_by_id(int(order_id))
            if isinstance(fetched, dict):
                merged = dict(fetched)
                merged.update({k: v for k, v in full_order.items() if v is not None and k != "lines"})
                if not merged.get("lines"):
                    merged["lines"] = fetched.get("lines") or []
                full_order = merged

    order_num = str(full_order.get("Order_Number") or full_order.get("order_number") or f"BON-{order_id or 0}")
    bond_type = str(full_order.get("Bond_Type") or full_order.get("bond_type") or "BON_C").upper()

    # If the bon's QR was revoked (lost paper), upgrade QR version BEFORE drawing header Notes:
    _raw_notes_early = str(full_order.get("Delivery_Notes") or "")
    if order_id and "[QR_REVOKED]" in _raw_notes_early and data_manager and hasattr(data_manager, "db"):
        try:
            from api.customer_delivery_portal import get_order_qr_version as _get_qr_ver
            _new_qr_ver = _get_qr_ver(_raw_notes_early) + 1
            _upgraded_notes = _raw_notes_early.replace(
                "[QR_REVOKED]", f"[QR_VER:{_new_qr_ver}] [QR_REPLACED]"
            )
            with data_manager.db.get_db_connection() as _conn_qr:
                _cur_qr = _conn_qr.cursor()
                try:
                    _cur_qr.execute(
                        "UPDATE Sales_Orders_Theoretical SET Delivery_Notes = %s WHERE Order_ID = %s",
                        (_upgraded_notes, int(order_id)),
                    )
                    _conn_qr.commit()
                    full_order["Delivery_Notes"] = _upgraded_notes
                    order_data["Delivery_Notes"] = _upgraded_notes
                finally:
                    _cur_qr.close()
        except Exception:
            pass

    base_prefs = resolve_pdf_preferences(data_manager, paper_override=paper_size, lang_override=doc_language)
    type_cfg = resolve_doc_type_config(base_prefs, bond_type)
    eff_paper = paper_size or (type_cfg.get("paper_size") or None)
    eff_lang = doc_language or (type_cfg.get("doc_language") or None)
    prefs = resolve_pdf_preferences(data_manager, paper_override=eff_paper, lang_override=eff_lang)
    doc_lang = prefs["doc_lang"]
    metrics = get_doc_metrics(prefs["paper_size"])
    accent_hex = str(type_cfg.get("accent_color") or prefs["theme_color"] or "#007572")
    styles = make_doc_styles(doc_lang, metrics, accent_hex=accent_hex)
    company = prefs["company"]

    custom_title = str(type_cfg.get("title") or "").strip()
    doc_title = custom_title or doc_tr(BOND_TITLE_KEYS.get(bond_type, "pdf_docs.bon_commande"), doc_lang)
    badge_code = str(type_cfg.get("badge_code") or "").strip().upper()
    client_name = str(full_order.get("Client_Name") or doc_tr("pdf_docs.default_client", doc_lang))
    d_mode = str(full_order.get("Delivery_Mode") or "").upper()
    d_phone_hdr = str(full_order.get("Delivery_Phone") or "").strip()
    client_phone = d_phone_hdr if (d_mode == "WITH_DELIVERY" and d_phone_hdr) else str(full_order.get("Client_Phone") or d_phone_hdr or "")
    d_payer = str(full_order.get("Delivery_Cost_Payer") or "").upper()
    delivery_addr = str(full_order.get("Delivery_Address") or "") if d_mode == "WITH_DELIVERY" else ""
    if d_mode == "WITH_DELIVERY":
        delivery_mode_badge = (
            doc_tr("pdf_docs.delivery_with_store_paid", doc_lang)
            if d_payer == "MAGASIN"
            else doc_tr("pdf_docs.delivery_with_client_paid", doc_lang)
        )
    else:
        delivery_mode_badge = doc_tr("pdf_docs.delivery_none", doc_lang)
    raw_date = str(full_order.get("Order_Date") or datetime.now().strftime("%Y-%m-%d %H:%M"))
    # Always refresh live Status & Invoice paid/remaining from DB so a freshly-validated bon
    # NEVER prints with a stale pre-validation status ("Bon de Commande")!
    if order_id and data_manager is not None and hasattr(data_manager, "db"):
        try:
            with data_manager.db.get_db_connection() as _conn_st:
                _cur_st = _conn_st.cursor(dictionary=True)
                try:
                    _cur_st.execute(
                        """
                        SELECT o.Status, o.Bond_Type, o.Total_Amount_TTC,
                               inv.Amount_Paid, inv.Amount_Remaining_Credit
                        FROM Sales_Orders_Theoretical o
                        LEFT JOIN Sales_Invoices inv ON inv.Order_ID = o.Order_ID
                        WHERE o.Order_ID = %s
                        ORDER BY inv.Invoice_ID DESC
                        LIMIT 1
                        """,
                        (int(order_id),),
                    )
                    _st_row = _cur_st.fetchone()
                    if _st_row:
                        full_order["Status"] = _st_row.get("Status") or full_order.get("Status")
                        if _st_row.get("Bond_Type"):
                            full_order["Bond_Type"] = _st_row.get("Bond_Type")
                            bond_type = str(_st_row.get("Bond_Type")).upper()
                        if _st_row.get("Amount_Paid") is not None:
                            _db_paid = float(_st_row.get("Amount_Paid") or 0.0)
                            _cur_paid = float(full_order.get("Amount_Paid_So_Far") or full_order.get("Total_Paid") or 0.0)
                            if _db_paid >= _cur_paid:
                                full_order["Amount_Paid_So_Far"] = _db_paid
                                full_order["Total_Paid"] = _db_paid
                                if _st_row.get("Amount_Remaining_Credit") is not None:
                                    full_order["Amount_Remaining_Credit"] = float(_st_row.get("Amount_Remaining_Credit") or 0.0)
                finally:
                    _cur_st.close()
        except Exception:
            pass

    total_ttc = float(full_order.get("Total_Amount_TTC") or full_order.get("total_ttc") or 0.0)
    paid_so_far = float(
        full_order.get("Amount_Paid_So_Far")
        if full_order.get("Amount_Paid_So_Far") is not None
        else (full_order.get("Total_Paid") or 0.0)
    )
    rem_credit = max(0.0, round(total_ttc - paid_so_far, 2))
    surplus_amt = max(0.0, round(paid_so_far - total_ttc, 2))
    raw_rem_field = (
        full_order.get("Amount_Remaining_Credit")
        if full_order.get("Amount_Remaining_Credit") is not None
        else full_order.get("Remaining_Amount")
    )
    if raw_rem_field is not None and surplus_amt <= 0.01:
        rem_credit = max(0.0, float(raw_rem_field or 0.0))
    if paid_so_far <= 0.01 and total_ttc > 0.01 and rem_credit <= 0.01:
        rem_credit = round(total_ttc, 2)

    # CRITICAL GUARD: NEVER print "دفع كامل (PC)" / "PAIEMENT COMPLET (PC)" on an unpaid bon!
    order_status_up = str(full_order.get("Status") or full_order.get("status") or "").strip().upper()
    _is_validated_paid = (
        order_status_up in ("PAID_PENDING_DISPATCH", "PAID", "COMPLETED", "DISPATCHED_PENDING_COD", "DELIVERED", "PARTIALLY_DISPATCHED")
        and (total_ttc <= 0.01 or rem_credit <= 0.01)
    )
    if bond_type == "BON_C" and not _is_validated_paid and (
        order_status_up in ("DRAFT", "PENDING_PAYMENT", "CONFIRMED_PENDING_PAYMENT")
        or (total_ttc > 0.01 and rem_credit > 0.01)
    ):
        doc_title = doc_tr("pdf_docs.bon_commande", doc_lang)
        badge_code = ""
        accent_hex = "#B45309"
        styles = make_doc_styles(doc_lang, metrics, accent_hex=accent_hex)
    else:
        # Refresh doc_title/badge_code in case bond_type was updated from DB
        type_cfg = resolve_doc_type_config(base_prefs, bond_type)
        custom_title = str(type_cfg.get("title") or "").strip()
        doc_title = custom_title or doc_tr(BOND_TITLE_KEYS.get(bond_type, "pdf_docs.bon_commande"), doc_lang)
        badge_code = str(type_cfg.get("badge_code") or "").strip().upper()
        # Make "PC avec livraison" unmistakably visible on the FULL ReportLab PDF header
        if bond_type == "BON_C" and d_mode == "WITH_DELIVERY":
            doc_title = (
                "دفع كامل (PC) — مع التوصيل"
                if doc_lang == "ar"
                else "Paiement Complet (PC) — Avec Livraison"
            )
            badge_code = "PC+L"
    lines = full_order.get("lines") or []
    # Guarantee Fulfillment_Source (محل جيجل كنيوة / مخزن بوشرقة) is always loaded from DB on print/reprint
    if lines and order_id and data_manager is not None and hasattr(data_manager, "db"):
        try:
            with data_manager.db.get_db_connection() as _conn_fs:
                _cur_fs = _conn_fs.cursor(dictionary=True)
                _cur_fs.execute(
                    "SELECT Line_ID, Product_ID, COALESCE(Fulfillment_Source, 'TAHER') AS src "
                    "FROM Sales_Order_Lines_Theoretical WHERE Order_ID = %s",
                    (int(order_id),),
                )
                _fs_rows = _cur_fs.fetchall() or []
            _by_lid = {int(r["Line_ID"]): str(r["src"]).strip().upper() for r in _fs_rows if r.get("Line_ID")}
            _by_pid = {int(r["Product_ID"]): str(r["src"]).strip().upper() for r in _fs_rows if r.get("Product_ID")}
            for _ln in lines:
                if not str(_ln.get("Fulfillment_Source") or _ln.get("fulfillment_source") or "").strip():
                    _lid = int(_ln.get("Line_ID") or _ln.get("line_id") or 0)
                    _pid = int(_ln.get("Product_ID") or _ln.get("product_id") or 0)
                    _src = _by_lid.get(_lid) or _by_pid.get(_pid) or "TAHER"
                    _ln["Fulfillment_Source"] = _src
        except Exception:
            pass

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

        accent = colors.HexColor(accent_hex)
        border_gray = colors.HexColor("#CBD5E1")
        bg_light = colors.HexColor("#F8FAFC")
        pad = metrics["cell_pad"]
        elements: List[Any] = []

        # Big unmistakable copy banner for delivery orders (PL & PC+L)
        if bond_type == "BON_LIVRAISON" or (bond_type == "BON_C" and d_mode == "WITH_DELIVERY"):
            from reportlab.lib.styles import ParagraphStyle
            _copy_lbl_style = ParagraphStyle(
                "CopyBannerTitle",
                parent=styles["tbl_header_center"],
                fontSize=15.5,
                leading=20,
                textColor=colors.white,
                alignment=1,
            )
            _shop_banner_txt = (
                "نسخة خاصة بالمحل والمخزن — EXEMPLAIRE MAGASIN"
                if doc_lang == "ar"
                else "EXEMPLAIRE MAGASIN — نسخة خاصة بالمحل والمخزن"
            )
            _shop_banner = Table(
                [[make_paragraph(_shop_banner_txt, _copy_lbl_style, max_width_pt=metrics["avail_w"] - 16, bold=True)]],
                colWidths=[metrics["avail_w"]],
            )
            _shop_banner.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#1D4ED8")),
                ("BOX", (0, 0), (-1, -1), 1.5, colors.HexColor("#1E3A8A")),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]))
            elements.append(_shop_banner)
            elements.append(Spacer(1, metrics["spacer_sm"]))

        bc_val = sanitize_barcode_value(order_num) or f"BON-{order_id or 0}"
        elements.append(
            build_document_header(
                doc_title=doc_title,
                doc_ref=f"{doc_tr('pdf_docs.bon_no', doc_lang)} {order_num}",
                doc_date=f"{doc_tr('pdf_docs.date', doc_lang)} {raw_date}",
                barcode_value=bc_val,
                prefs=prefs,
                metrics=metrics,
                styles=styles,
                accent_hex=accent_hex,
                data_manager=data_manager,
                type_badge=badge_code,
                badge_font_size=type_cfg.get("badge_font_size"),
                title_font_size=type_cfg.get("title_font_size"),
                show_barcode=bool(type_cfg.get("show_barcode", True)),
                show_barcode_text=bool(type_cfg.get("show_barcode_text", False)),
                company_phone_slots=type_cfg.get("company_phone_slots"),
            )
        )
        elements.append(Spacer(1, metrics["spacer_sm"]))

        # Second Code128 Barcode for modified bons (6-digit unique revision code required at Dispatch)
        rev_code = str(full_order.get("Current_Revision_Code") or full_order.get("revision_code") or "").strip()
        if rev_code:
            rev_label = (
                f"رمز التحقق للنسخة الصالحة (الإخراج) : {rev_code}"
                if doc_lang == "ar"
                else f"Code de vérification — Version valide (Sortie) : {rev_code}"
            )
            rev_bc = make_barcode_block(
                rev_code,
                max_width_pt=metrics["avail_w"] * 0.56,
                metrics=metrics,
                styles=styles,
                caption=rev_code,
                accent_hex="#B45309",
                show_caption=True,
            )
            if rev_bc is not None:
                rev_txt_p = make_paragraph(rev_label, styles["body"], max_width_pt=metrics["avail_w"] * 0.40, bold=True)
                rev_row = rtl_row([rev_txt_p, rev_bc], doc_lang)
                rev_widths = rtl_widths([metrics["avail_w"] * 0.42, metrics["avail_w"] * 0.58], doc_lang)
                rev_tbl = Table([rev_row], colWidths=rev_widths)
                rev_tbl.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFFBEB")),
                            ("BOX", (0, 0), (-1, -1), 1.4, colors.HexColor("#D97706")),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                            ("LEFTPADDING", (0, 0), (-1, -1), pad + 4),
                            ("RIGHTPADDING", (0, 0), (-1, -1), pad + 4),
                            ("TOPPADDING", (0, 0), (-1, -1), pad + 2),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), pad + 2),
                        ]
                    )
                )
                elements.append(rev_tbl)
                elements.append(Spacer(1, metrics["spacer_sm"]))

        c_col0 = max(40.0, metrics["avail_w"] * 0.56 - 2 * pad)
        c_col1 = max(40.0, metrics["avail_w"] * 0.44 - 2 * pad)
        type_cell_txt = f"{badge_code}  •  {doc_title}" if badge_code else doc_title
        client_card_rows = [
            [
                make_paragraph(f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}", styles["body"], max_width_pt=c_col0, bold=True),
                make_paragraph(type_cell_txt, styles["body"], max_width_pt=c_col1, bold=True),
            ],
        ]
        if type_cfg.get("show_delivery_address", True) or d_mode == "WITH_DELIVERY":
            client_card_rows.extend(
                _build_delivery_card_rows(
                    full_order,
                    doc_lang,
                    styles,
                    c_col0,
                    c_col1,
                    delivery_mode_badge=delivery_mode_badge,
                    delivery_addr=delivery_addr,
                    transporter_name=str(full_order.get("Transporter_Name") or ""),
                    transporter_phone=str(full_order.get("Transporter_Phone") or ""),
                    addr_label_key="pdf_docs.delivery",
                )
            )
        else:
            tr_name_ord = str(full_order.get("Transporter_Name") or "").strip()
            tr_phone_ord = str(full_order.get("Transporter_Phone") or "").strip()
            if tr_name_ord:
                client_card_rows.append([
                    make_paragraph(f"{doc_tr('pdf_docs.transporter', doc_lang)} {tr_name_ord}", styles["body"], max_width_pt=c_col0, bold=True),
                    make_paragraph(f"{doc_tr('pdf_docs.tel', doc_lang)} {tr_phone_ord or '—'}", styles["body"], max_width_pt=c_col1),
                ])
        elements.append(
            build_info_card(
                client_card_rows,
                [10.0, 7.8],
                doc_lang,
                metrics,
                accent_hex=accent_hex,
            )
        )
        elements.append(Spacer(1, metrics["spacer_md"]))

        # Articles Table (scaled & ordered cleanly for A4/A5 and FR/AR; without Marque & Couleur)
        base_weights = [0.8, 5.75, 2.7, 1.65, 2.5, 2.6]
        col_widths = rtl_widths(scale_widths(base_weights, metrics["avail_w"]), doc_lang)
        w_ltr = scale_widths(base_weights, metrics["avail_w"])

        raw_headers = [
            doc_tr("pdf_docs.col_num", doc_lang),
            doc_tr("pdf_docs.col_designation", doc_lang),
            doc_tr("pdf_docs.col_ref_barcode", doc_lang),
            doc_tr("pdf_docs.col_qty", doc_lang),
            doc_tr("pdf_docs.col_unit_ttc", doc_lang),
            doc_tr("pdf_docs.col_total_ttc", doc_lang),
        ]
        hdr_cells = [
            make_paragraph(h, styles["tbl_header_center"] if i in (0, 2, 3) else styles["tbl_header"], bold=True)
            for i, h in enumerate(raw_headers)
        ]
        table_rows: List[List[Any]] = [rtl_row(hdr_cells, doc_lang)]

        for idx, ln in enumerate(lines, start=1):
            p_name = str(ln.get("Product_Name") or ln.get("name") or "")
            f_src = str(ln.get("Fulfillment_Source") or ln.get("fulfillment_source") or "TAHER").strip().upper()
            if f_src == "JIJEL_CASINO":
                p_name = f"{p_name}  [من محل جيجل كنيوة — مدخل الكازينو]"
            elif f_src == "ETS_KENIOUA":
                p_name = f"{p_name}  [من مخزن بوشرقة — أمام مستشفى مجذوب السعيد]"
            bc_str = str(ln.get("Barcode") or ln.get("barcode") or "").strip()
            ref_str = str(ln.get("Manuf_Cat_No") or ln.get("Primary_Ref") or ln.get("ref") or "").strip()
            if bc_str and ref_str and bc_str != ref_str:
                code_str = f"{bc_str} | {ref_str}"
            else:
                code_str = bc_str or ref_str or "—"
            qty = int(ln.get("Quantity_Ordered") or ln.get("quantity") or 1)
            u_ttc = float(ln.get("Unit_Price_TTC") or ln.get("unit_price_ttc") or 0.0)
            l_ttc = float(ln.get("Line_Total_TTC") or (qty * u_ttc))

            row_cells = [
                make_paragraph(str(idx), styles["tbl_cell_center"]),
                make_paragraph(p_name, styles["tbl_cell"], max_width_pt=max(40.0, w_ltr[1] - 2 * pad)),
                make_paragraph(code_str, styles["tbl_cell_center"], max_width_pt=max(24.0, w_ltr[2] - 2 * pad)),
                make_paragraph(str(qty), styles["tbl_cell_center"]),
                make_paragraph(format_doc_money(u_ttc, doc_lang), styles["tbl_cell_num"]),
                make_paragraph(format_doc_money(l_ttc, doc_lang), styles["tbl_cell_num"], bold=True),
            ]
            table_rows.append(rtl_row(row_cells, doc_lang))

        items_table = Table(table_rows, colWidths=col_widths, repeatRows=1)
        items_table.setStyle(TableStyle(make_modern_table_style(accent_hex, metrics)))
        elements.append(items_table)
        elements.append(Spacer(1, metrics["spacer_md"]))

        # Summary Totals
        tot_rows_raw: List[List[Any]] = [
            [
                make_paragraph(doc_tr("pdf_docs.total_ttc", doc_lang), styles["total_label"], bold=True),
                make_paragraph(format_doc_money(total_ttc, doc_lang), styles["total_value"], bold=True),
            ]
        ]
        if paid_so_far > 0 or rem_credit > 0 or bond_type in ("BON_LIVRAISON", "BON_CREDIT", "BON_VERSEMENT"):
            tot_rows_raw.append([
                make_paragraph(doc_tr("pdf_docs.advance_paid", doc_lang), styles["body"], bold=True),
                make_paragraph(format_doc_money(paid_so_far, doc_lang), styles["tbl_cell_num"], bold=True),
            ])
        if surplus_amt > 0.01:
            surplus_lbl = "فائض / رصيد" if doc_lang == "ar" else "Surplus / Avoir"
            tot_rows_raw.append([
                make_paragraph(surplus_lbl, styles["body"], bold=True),
                make_paragraph(format_doc_money(surplus_amt, doc_lang), styles["tbl_cell_num"], bold=True),
            ])

        tot_rows = [rtl_row(r, doc_lang) for r in tot_rows_raw]
        tot_pad_x = 2.0 * (pad + 2.0)
        tot_val_w = max(
            metrics["avail_w"] * 0.25,
            measure_shaped_width(format_doc_money(total_ttc, doc_lang), styles["bold_font"], metrics["body_size"] + 1.0) + tot_pad_x + 8.0,
            measure_shaped_width(format_doc_money(paid_so_far, doc_lang), styles["bold_font"], metrics["body_size"]) + tot_pad_x + 8.0,
        )
        tot_lbl_w = max(
            metrics["avail_w"] * 0.28,
            measure_shaped_width(doc_tr("pdf_docs.total_ttc", doc_lang), styles["bold_font"], metrics["body_size"]) + tot_pad_x + 8.0,
            measure_shaped_width(doc_tr("pdf_docs.advance_paid", doc_lang), styles["bold_font"], metrics["body_size"]) + tot_pad_x + 8.0,
        )
        tot_box_w = min(metrics["avail_w"], max(metrics["avail_w"] * 0.54, tot_lbl_w + tot_val_w))
        tot_widths = rtl_widths(scale_widths([tot_lbl_w, tot_val_w], tot_box_w), doc_lang)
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

        # Prominent, large RESTE À PAYER block (user-requested emphasis)
        show_reste = bool(type_cfg.get("show_reste_prominent", True)) and (
            rem_credit > 0.009 or bond_type in ("BON_LIVRAISON", "BON_CREDIT", "BON_VERSEMENT")
        )
        if show_reste:
            elements.append(Spacer(1, metrics["spacer_sm"]))
            is_a5 = bool(metrics.get("is_a5"))
            base_reste_sz = float(type_cfg.get("reste_font_size") or 21.0)
            eff_reste_val_sz = max(10.0, base_reste_sz * (0.76 if is_a5 else 1.0))
            eff_reste_lbl_sz = max(9.0, eff_reste_val_sz - 4.0)
            lbl_text = doc_tr("pdf_docs.remaining_due", doc_lang)
            val_text = format_doc_money(rem_credit, doc_lang)
            bold_font = styles["bold_font"]
            h_pad = 2.0 * (pad + 6.0)
            max_box_w = float(metrics["avail_w"])

            for _ in range(12):
                lbl_w = measure_shaped_width(lbl_text, bold_font, eff_reste_lbl_sz)
                val_w = measure_shaped_width(val_text, bold_font, eff_reste_val_sz)
                if lbl_w + val_w + (2.0 * h_pad) + 16.0 <= max_box_w or eff_reste_val_sz <= 10.5:
                    break
                avail_txt_w = max(40.0, max_box_w - (2.0 * h_pad) - 16.0)
                shrink = max(0.80, min(0.95, avail_txt_w / max(1.0, lbl_w + val_w)))
                eff_reste_val_sz = max(10.5, eff_reste_val_sz * shrink)
                eff_reste_lbl_sz = max(9.0, min(eff_reste_lbl_sz * shrink, eff_reste_val_sz - 2.5))

            lbl_w = measure_shaped_width(lbl_text, bold_font, eff_reste_lbl_sz)
            val_w = measure_shaped_width(val_text, bold_font, eff_reste_val_sz)
            col_lbl_w = lbl_w + h_pad + 8.0
            col_val_w = val_w + h_pad + 10.0
            box_w = min(max_box_w, max(max_box_w * 0.56, col_lbl_w + col_val_w))
            extra_w = max(0.0, box_w - (col_lbl_w + col_val_w))
            col_lbl_w += extra_w * 0.45
            col_val_w += extra_w * 0.55

            reste_lbl_style = ParagraphStyle(
                "SLResteLabelBig",
                fontName=bold_font,
                fontSize=eff_reste_lbl_sz,
                leading=eff_reste_lbl_sz + 4.0,
                textColor=colors.HexColor("#7C2D12"),
                alignment=TA_RIGHT if doc_lang == "ar" else TA_LEFT,
            )
            reste_val_style = ParagraphStyle(
                "SLResteValueBig",
                fontName=bold_font,
                fontSize=eff_reste_val_sz,
                leading=eff_reste_val_sz + 4.0,
                textColor=colors.HexColor("#B91C1C") if rem_credit > 0.009 else colors.HexColor("#15803D"),
                alignment=TA_LEFT if doc_lang == "ar" else TA_RIGHT,
            )
            reste_row = rtl_row(
                [
                    make_paragraph(lbl_text, reste_lbl_style, bold=True),
                    make_paragraph(val_text, reste_val_style, bold=True),
                ],
                doc_lang,
            )
            reste_widths = rtl_widths([col_lbl_w, col_val_w], doc_lang)
            reste_tbl = Table([reste_row], colWidths=reste_widths, hAlign="LEFT" if doc_lang == "ar" else "RIGHT")
            reste_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF2F2") if rem_credit > 0.009 else colors.HexColor("#F0FDF4")),
                        ("BOX", (0, 0), (-1, -1), 1.6, colors.HexColor("#DC2626") if rem_credit > 0.009 else colors.HexColor("#16A34A")),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("LEFTPADDING", (0, 0), (-1, -1), pad + 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), pad + 6),
                        ("TOPPADDING", (0, 0), (-1, -1), pad + 3),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), pad + 3),
                    ]
                )
            )
            elements.append(reste_tbl)

        elements.append(Spacer(1, metrics["spacer_md"]))

        if type_cfg.get("show_store_stamp", True) or type_cfg.get("show_client_signature", False):
            store_lbl = (
                str(type_cfg.get("store_sign_label") or "").strip()
                or doc_tr("pdf_docs.sign_store", doc_lang)
            ) if type_cfg.get("show_store_stamp", True) else ""
            client_lbl = (
                doc_tr("pdf_docs.sign_client", doc_lang)
                if type_cfg.get("show_client_signature", False)
                else ""
            )
            elements.append(
                _build_signature_block(
                    data_manager,
                    prefs,
                    metrics,
                    store_lbl,
                    client_lbl,
                )
            )

        # Customer QR Code block for instant delivery confirmation by phone camera
        try:
            oid_qr = int(order_data.get("Order_ID") or 0)
            ord_no_qr = str(order_data.get("Order_Number") or "")
            if oid_qr > 0:
                import socket
                from reportlab.graphics.barcode import qr as _rl_qr
                from reportlab.graphics.shapes import Drawing as _rl_drawing
                from api.customer_delivery_portal import get_order_qr_version, make_order_token

                try:
                    _s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    _s.connect(("8.8.8.8", 80))
                    _lan_ip = _s.getsockname()[0]
                    _s.close()
                except Exception:
                    _lan_ip = "127.0.0.1"
                _port = os.getenv("INVENTORY_MOBILE_API_PORT", "8787")

                # Use notes already upgraded before header rendering (ensures PDF header and QR match v2+)
                _raw_notes_qr = str(full_order.get("Delivery_Notes") or order_data.get("Delivery_Notes") or "")
                _qr_ver = get_order_qr_version(_raw_notes_qr)

                _tok = make_order_token(oid_qr, ord_no_qr, version=_qr_ver)
                _pub_base = str(os.getenv("STOCKLAM_PUBLIC_URL") or "").strip().rstrip("/")
                _portal_url = f"{_pub_base}/livraison/{_tok}" if _pub_base else f"http://{_lan_ip}:{_port}/livraison/{_tok}"

                _qr_cw = float(metrics.get("avail_w") or metrics.get("content_w") or 360.0)
                _qr_size = 58.0 if _qr_cw < 430.0 else 64.0
                _qr_col_w = _qr_size + 14.0
                _qr_txt_w = max(120.0, _qr_cw - _qr_col_w)
                _qr_inner_txt_w = max(100.0, _qr_txt_w - 16.0)

                _qr_w = _rl_qr.QrCodeWidget(_portal_url)
                _b = _qr_w.getBounds()
                _d = _rl_drawing(
                    _qr_size,
                    _qr_size,
                    transform=[_qr_size / (_b[2] - _b[0]), 0, 0, _qr_size / (_b[3] - _b[1]), 0, 0],
                )
                _d.add(_qr_w)
                _qr_caption = (
                    "امسح الرمز لتأكيد التوصيل وتتبع طلبيتك"
                    if doc_lang == "ar"
                    else "Scannez ce QR pour confirmer votre livraison et suivre votre commande"
                )
                from reportlab.lib.styles import ParagraphStyle as _QrPStyle
                from reportlab.lib.enums import TA_LEFT as _TA_LEFT
                from reportlab.platypus import Paragraph as _QrParagraph
                _url_style = _QrPStyle(
                    f"{getattr(styles['body'], 'name', 'Body')}__QrUrl",
                    parent=styles.get("small", styles["body"]),
                    fontSize=6.8,
                    leading=9.0,
                    textColor=colors.HexColor("#475569"),
                    alignment=_TA_LEFT,
                    wordWrap="CJK",
                )
                _qr_text_col = [
                    make_paragraph(_qr_caption, styles["body"], max_width_pt=_qr_inner_txt_w, bold=True),
                    Spacer(1, 3),
                    _QrParagraph(_portal_url, _url_style),
                ]
                _qr_cells = rtl_row([_d, _qr_text_col], doc_lang)
                _qr_widths = rtl_widths([_qr_col_w, _qr_txt_w], doc_lang)
                _qr_tbl = Table(
                    [_qr_cells],
                    colWidths=_qr_widths,
                )
                _qr_tbl.setStyle(TableStyle([
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                    ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#CBD5E1")),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ]))
                elements.append(Spacer(1, 12))
                elements.append(_qr_tbl)
        except Exception as _qr_err:
            import logging as _lg
            _lg.warning(f"QR block skipped in bon PDF: {_qr_err}")

        # For delivery orders ONLY (PL & PC+L), append a FULL Page 2:
        #   "نسخة الزبون (Reçu Client)" — full details, NO exit barcode, clear security stamp
        #   so the client has complete proof of payment & order without any risk of double-exit!
        if bond_type == "BON_LIVRAISON" or (bond_type == "BON_C" and d_mode == "WITH_DELIVERY"):
            from reportlab.platypus import PageBreak
            elements.append(PageBreak())

            _rc_title = (
                "وصل الزبون — Reçu Client (مع التوصيل)"
                if doc_lang == "ar"
                else "Reçu Client — Avec Livraison"
            )
            _rc_banner_txt = (
                "نسخة خاصة بالزبون — EXEMPLAIRE CLIENT"
                if doc_lang == "ar"
                else "EXEMPLAIRE CLIENT — نسخة خاصة بالزبون"
            )
            _rc_warn = (
                "⚠ وصل إثبات دفع وطلب فقط — لا يُخوّل إخراج السلعة من المخزن (بدون باركود خروج)"
                if doc_lang == "ar"
                else "⚠ Justificatif de paiement uniquement — N'autorise pas la sortie du magasin (sans code-barres)"
            )
            from reportlab.lib.styles import ParagraphStyle as _PS
            _client_banner_style = _PS(
                "ClientCopyBannerTitle",
                parent=styles["tbl_header_center"],
                fontSize=15.5,
                leading=20,
                textColor=colors.white,
                alignment=1,
            )
            _warn_tbl = Table(
                [
                    [make_paragraph(_rc_banner_txt, _client_banner_style, max_width_pt=metrics["avail_w"] - 16, bold=True)],
                    [make_paragraph(_rc_warn, styles["tbl_cell_center"], max_width_pt=metrics["avail_w"] - 16, bold=True)],
                ],
                colWidths=[metrics["avail_w"]],
            )
            _warn_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#B91C1C")),
                ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#FEE2E2")),
                ("TEXTCOLOR", (0, 1), (-1, 1), colors.HexColor("#991B1B")),
                ("BOX", (0, 0), (-1, -1), 1.5, colors.HexColor("#991B1B")),
                ("TOPPADDING", (0, 0), (-1, 0), 8),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                ("TOPPADDING", (0, 1), (-1, 1), 5),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 5),
            ]))
            elements.append(_warn_tbl)
            elements.append(Spacer(1, metrics["spacer_sm"]))

            # Header WITHOUT barcode (security: Page 2 cannot be scanned at warehouse/gate)
            elements.append(
                build_document_header(
                    doc_title=_rc_title,
                    doc_ref=f"{doc_tr('pdf_docs.bon_no', doc_lang)} {order_num}",
                    doc_date=f"{doc_tr('pdf_docs.date', doc_lang)} {raw_date[:16]}",
                    barcode_value="",
                    prefs=prefs,
                    metrics=metrics,
                    styles=styles,
                    accent_hex=accent_hex,
                    data_manager=data_manager,
                    type_badge="REÇU",
                    show_barcode=False,
                    show_barcode_text=False,
                    company_phone_slots=type_cfg.get("company_phone_slots"),
                )
            )
            elements.append(Spacer(1, metrics["spacer_sm"]))

            # Full client & delivery card
            elements.append(
                build_info_card(
                    client_rows_raw,
                    [10.5, 7.3],
                    doc_lang,
                    metrics,
                    accent_hex=accent_hex,
                    bg_hex="#F8FAFC",
                )
            )
            elements.append(Spacer(1, metrics["spacer_sm"]))

            # Full items table (complete, airy, same readable size as Page 1!)
            _rc_items_tbl = Table(table_rows, colWidths=col_widths, repeatRows=1)
            _rc_items_tbl.setStyle(TableStyle(make_modern_table_style(accent_hex, metrics)))
            elements.append(_rc_items_tbl)
            elements.append(Spacer(1, metrics["spacer_md"]))

            # Full totals card
            elements.append(tot_table)
            elements.append(Spacer(1, metrics["spacer_md"]))

            # Include Customer Delivery QR on Page 2 (safe: ONLY lets client confirm/change delivery time
            # from home using HMAC token + phone check — CANNOT authorize warehouse exit!)
            if "_qr_tbl" in locals() and _qr_tbl is not None:
                elements.append(_qr_tbl)
                elements.append(Spacer(1, metrics["spacer_sm"]))

            # Client copy signature row
            _rc_sig = Table(
                [
                    rtl_row(
                        [
                            make_paragraph(
                                "ختم وإمضاء المحل (إثبات الدفع)" if doc_lang == "ar" else "Cachet & Visa Magasin",
                                styles["sign"],
                                bold=True,
                            ),
                            make_paragraph(
                                "توقيع الزبون عند الاستلام" if doc_lang == "ar" else "Signature Client à la réception",
                                styles["sign"],
                                bold=True,
                            ),
                        ],
                        doc_lang,
                    ),
                    rtl_row(
                        [
                            make_paragraph(shape_line("__________________"), styles["sign"]),
                            make_paragraph(shape_line("__________________"), styles["sign"]),
                        ],
                        doc_lang,
                    ),
                ],
                colWidths=rtl_widths(scale_widths([8.9, 8.9], metrics["avail_w"]), doc_lang),
            )
            _rc_sig.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 1), (-1, 1), 16)]))
            elements.append(_rc_sig)

        banner_drawer = make_stamp_header_drawer(prefs, metrics, accent_hex=accent_hex)
        doc.build(elements, onFirstPage=banner_drawer, onLaterPages=banner_drawer)
        if open_after:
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
            _open_pdf_if_interactive(pdf_path)

    return pdf_path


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

    base_prefs = resolve_pdf_preferences(data_manager, paper_override=paper_size, lang_override=doc_language)
    type_cfg = resolve_doc_type_config(base_prefs, doc_type)
    eff_paper = paper_size or (type_cfg.get("paper_size") or None)
    eff_lang = doc_language or (type_cfg.get("doc_language") or None)
    prefs = resolve_pdf_preferences(data_manager, paper_override=eff_paper, lang_override=eff_lang)
    doc_lang = prefs["doc_lang"]
    metrics = get_doc_metrics(prefs["paper_size"])
    accent_hex = "#B91C1C" if is_rouge else str(type_cfg.get("accent_color") or prefs["theme_color"] or "#007572")
    accent_bg_hex = "#FEF2F2" if is_rouge else "#F0FDFA"
    styles = make_doc_styles(doc_lang, metrics, accent_hex=accent_hex)
    company = prefs["company"]

    custom_title = str(type_cfg.get("title") or "").strip()
    doc_title = custom_title or doc_tr("pdf_docs.bon_rouge" if is_rouge else "pdf_docs.bon_sortie", doc_lang)
    badge_code = str(type_cfg.get("badge_code") or ("BRG" if is_rouge else "BS")).strip().upper()
    exit_num = str(
        exit_info.get("exit_bond_number")
        or order_data.get("Exit_Bond_Number")
        or f"{'BRG' if is_rouge else 'BS'}-{order_data.get('Order_ID', 0)}"
    )
    gate_pass = str(exit_info.get("gate_pass") or "")
    order_num = str(order_data.get("Order_Number") or f"#{order_data.get('Order_ID', 0)}")
    client_name = str(order_data.get("Client_Name") or doc_tr("pdf_docs.default_client", doc_lang))
    d_mode = str(order_data.get("Delivery_Mode") or "").upper()
    d_phone_ex = str(order_data.get("Delivery_Phone") or "").strip()
    client_phone = d_phone_ex if (d_mode == "WITH_DELIVERY" and d_phone_ex) else str(order_data.get("Client_Phone") or d_phone_ex or "")
    d_payer = str(order_data.get("Delivery_Cost_Payer") or "").upper()
    delivery_addr = str(order_data.get("Delivery_Address") or "") if d_mode == "WITH_DELIVERY" else ""
    if d_mode == "WITH_DELIVERY":
        delivery_mode_badge = (
            doc_tr("pdf_docs.delivery_with_store_paid", doc_lang)
            if d_payer == "MAGASIN"
            else doc_tr("pdf_docs.delivery_with_client_paid", doc_lang)
        )
    else:
        delivery_mode_badge = doc_tr("pdf_docs.delivery_none", doc_lang)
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

        pad = metrics["cell_pad"]
        elements: List[Any] = []

        extra_meta: List[Tuple[str, bool]] = [
            (f"{doc_tr('pdf_docs.order_bon_ref', doc_lang)} {order_num}", True),
        ]
        if gate_pass:
            extra_meta.append((f"{doc_tr('pdf_docs.gate_pass', doc_lang)} {gate_pass}", False))

        bc_exit = sanitize_barcode_value(exit_num) or f"BS-{order_data.get('Order_ID', 0)}"
        elements.append(
            build_document_header(
                doc_title=doc_title,
                doc_ref=f"{doc_tr('pdf_docs.bon_no', doc_lang)} {exit_num}",
                doc_date=f"{doc_tr('pdf_docs.date', doc_lang)} {now_str}",
                barcode_value=bc_exit,
                prefs=prefs,
                metrics=metrics,
                styles=styles,
                accent_hex=accent_hex,
                extra_meta_lines=extra_meta,
                data_manager=data_manager,
                type_badge=badge_code,
                badge_font_size=type_cfg.get("badge_font_size"),
                title_font_size=type_cfg.get("title_font_size"),
                show_barcode=bool(type_cfg.get("show_barcode", True)),
                show_barcode_text=bool(type_cfg.get("show_barcode_text", False)),
                company_phone_slots=type_cfg.get("company_phone_slots"),
            )
        )
        elements.append(Spacer(1, metrics["spacer_sm"]))

        # Client Summary Card (without user/client phone)
        c_col0 = max(40.0, metrics["avail_w"] * 0.58 - 2 * pad)
        c_col1 = max(40.0, metrics["avail_w"] * 0.42 - 2 * pad)
        client_rows_raw = [
            [
                make_paragraph(f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}", styles["body"], max_width_pt=c_col0, bold=True),
                make_paragraph(
                    f"{doc_tr('pdf_docs.status', doc_lang)} {doc_tr('pdf_docs.status_exit_validated', doc_lang)}",
                    styles["body"],
                    max_width_pt=c_col1,
                    bold=True,
                ),
            ],
        ]
        client_rows_raw.extend(
            _build_delivery_card_rows(
                order_data,
                doc_lang,
                styles,
                c_col0,
                c_col1,
                delivery_mode_badge=delivery_mode_badge,
                delivery_addr=delivery_addr,
                transporter_name=str(exit_info.get("transporter_name") or order_data.get("Transporter_Name") or ""),
                transporter_phone=str(exit_info.get("transporter_phone") or order_data.get("Transporter_Phone") or ""),
                addr_label_key="pdf_docs.delivery_address",
            )
        )
        elements.append(
            build_info_card(
                client_rows_raw,
                [10.5, 7.3],
                doc_lang,
                metrics,
                accent_hex=accent_hex,
                bg_hex=accent_bg_hex,
            )
        )
        elements.append(Spacer(1, metrics["spacer_sm"]))

        # Scanned Items Table (without Marque & Couleur)
        scanned_lines = exit_info.get("scanned_lines") or []
        raw_lines = order_data.get("lines") or []
        col_widths = rtl_widths(scale_widths([0.9, 6.9, 3.2, 1.3, 5.5], metrics["avail_w"]), doc_lang)
        w_ltr = scale_widths([0.9, 6.9, 3.2, 1.3, 5.5], metrics["avail_w"])

        raw_headers = [
            doc_tr("pdf_docs.col_num", doc_lang),
            doc_tr("pdf_docs.col_product", doc_lang),
            doc_tr("pdf_docs.col_ref_barcode", doc_lang),
            doc_tr("pdf_docs.col_qty", doc_lang),
            doc_tr("pdf_docs.col_scanned_codes", doc_lang),
        ]
        table_rows: List[List[Any]] = [
            rtl_row(
                [
                    make_paragraph(h, styles["tbl_header_center"] if i in (0, 3) else styles["tbl_header"], bold=True)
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
                f_src = str(item.get("fulfillment_source") or item.get("Fulfillment_Source") or "TAHER").strip().upper()
                if f_src == "JIJEL_CASINO":
                    pname = f"{pname}  [من محل جيجل كنيوة — مدخل الكازينو]"
                elif f_src == "ETS_KENIOUA":
                    pname = f"{pname}  [من مخزن بوشرقة — أمام مستشفى مجذوب السعيد]"
                ref_code = str(item.get("code_display") or "—")
                codes_str = ", ".join(item.get("scanned_codes") or []) or verified_txt
            else:
                qty = int(item.get("Quantity_Ordered") or 1)
                pname = str(item.get("Product_Name") or "")
                f_src = str(item.get("Fulfillment_Source") or item.get("fulfillment_source") or "TAHER").strip().upper()
                if f_src == "JIJEL_CASINO":
                    pname = f"{pname}  [من محل جيجل كنيوة — مدخل الكازينو]"
                elif f_src == "ETS_KENIOUA":
                    pname = f"{pname}  [من مخزن بوشرقة — أمام مستشفى مجذوب السعيد]"
                ref_code = str(item.get("Barcode") or item.get("Manuf_Cat_No") or "—")
                codes_str = verified_txt
            total_units += qty

            row_cells = [
                make_paragraph(str(idx), styles["tbl_cell_center"]),
                make_paragraph(pname, styles["tbl_cell"], max_width_pt=max(36.0, w_ltr[1] - 2 * pad)),
                make_paragraph(ref_code, styles["tbl_cell_center"], max_width_pt=max(24.0, w_ltr[2] - 2 * pad)),
                make_paragraph(str(qty), styles["tbl_cell_center"]),
                make_paragraph(codes_str, styles["tbl_cell"], max_width_pt=max(36.0, w_ltr[4] - 2 * pad)),
            ]
            table_rows.append(rtl_row(row_cells, doc_lang))

        items_tbl = Table(table_rows, colWidths=col_widths, repeatRows=1)
        items_tbl.setStyle(TableStyle(make_modern_table_style(accent_hex, metrics)))
        elements.append(items_tbl)
        elements.append(Spacer(1, metrics["spacer_sm"]))

        summary_txt = doc_tr("pdf_docs.total_units_out", doc_lang, count=total_units)
        elements.append(make_paragraph(summary_txt, styles["body"], max_width_pt=metrics["avail_w"], bold=True))
        elements.append(Spacer(1, metrics["spacer_md"] * 1.4))

        # Signatures (mirrored for RTL; omit client signature unless enabled)
        sig_cols_w = [8.9, 8.9] if not type_cfg.get("show_client_signature", False) else [5.9, 5.9, 6.0]
        sig_cols = scale_widths(sig_cols_w, metrics["avail_w"])
        sig_titles = [
            make_paragraph(doc_tr("pdf_docs.sign_warehouse", doc_lang), styles["sign"], bold=True),
            make_paragraph(doc_tr("pdf_docs.sign_security", doc_lang), styles["sign"], bold=True),
        ]
        if type_cfg.get("show_client_signature", False):
            sig_titles.append(make_paragraph(doc_tr("pdf_docs.sign_client_driver", doc_lang), styles["sign"], bold=True))
        sig_lines = [make_paragraph(shape_line("__________________"), styles["sign"]) for _ in sig_titles]
        sig_tbl = Table([rtl_row(sig_titles, doc_lang), rtl_row(sig_lines, doc_lang)], colWidths=rtl_widths(sig_cols, doc_lang))
        sig_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 1), (-1, 1), 16)]))
        elements.append(sig_tbl)

        # Tear-off Gatekeeper Stub (`قسيمة خروج للباب / Souche Porte`) kept at the door & scanned once via `/gate`
        try:
            stub_code = sanitize_barcode_value(gate_pass or exit_num) or bc_exit
            stub_qty = len(scanned_lines) if scanned_lines else sum(
                int(ln.get("Quantity_Ordered") or ln.get("quantity") or 1) for ln in raw_lines
            )
            stub_title = (
                "✂ قسيمة خروج للباب — تبقى عند الحارس وتُمسح مرة واحدة فقط (/gate)"
                if doc_lang == "ar"
                else "✂ Souche Porte — À conserver par le gardien et scanner 1 seule fois (/gate)"
            )
            stub_bc = make_barcode_block(
                stub_code,
                width_pt=min(150.0, metrics["avail_w"] * 0.34),
                height_pt=28.0,
                show_text=True,
                font_size=7.0,
            )
            stub_meta = (
                f"البون: {exit_num}   |   الطلب: {order_num}   |   العدد: {stub_qty}\n"
                f"الزبون: {client_name}\n"
                f"تأكيد الحارس: __________________   الساعة: ______"
                if doc_lang == "ar"
                else f"Bon: {exit_num}   |   Cmd: {order_num}   |   Qté: {stub_qty}\n"
                     f"Client: {client_name}\n"
                     f"Visa Gardien: __________________   Heure: ______"
            )
            cut_lbl = "— — — — — — — — — — خط القص للباب / Découpe Porte — — — — — — — — — —"
            elements.append(Spacer(1, 14))
            elements.append(make_paragraph(cut_lbl, styles["tbl_cell_center"]))
            elements.append(Spacer(1, 5))
            stub_w_ltr = scale_widths([11.6, 6.2], metrics["avail_w"])
            stub_info_col = [
                make_paragraph(stub_title, styles["body"], max_width_pt=stub_w_ltr[0] - 12, bold=True),
                Spacer(1, 3),
                make_paragraph(stub_meta, styles["body"], max_width_pt=stub_w_ltr[0] - 12),
            ]
            stub_row = rtl_row([stub_info_col, stub_bc], doc_lang)
            stub_tbl = Table([stub_row], colWidths=rtl_widths(stub_w_ltr, doc_lang))
            stub_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                        ("BOX", (0, 0), (-1, -1), 1.0, accent),
                        ("LINEBEFORE" if doc_lang == "ar" else "LINEAFTER", (0, 0), (0, -1), 0.6, border_gray),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("ALIGN", (1 if doc_lang != "ar" else 0, 0), (1 if doc_lang != "ar" else 0, -1), "CENTER"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                        ("TOPPADDING", (0, 0), (-1, -1), 7),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ]
                )
            )
            elements.append(stub_tbl)
        except Exception as stub_err:
            logger.warning("Could not append Souche Porte stub: %s", stub_err)

        # Append Page 2+: 2-copy cut-ready A4 pickup voucher(s) directly inside the SAME PDF
        # for external sources (محل جيجل كنيوة / مخزن بوشرقة) so ONE click opens & prints BOTH!
        ext_groups: Dict[str, List[Dict[str, Any]]] = {}
        for item in src_items:
            fs = str(item.get("fulfillment_source") or item.get("Fulfillment_Source") or "TAHER").strip().upper()
            if fs in ("JIJEL_CASINO", "ETS_KENIOUA"):
                ext_groups.setdefault(fs, []).append(item)
        if ext_groups:
            from reportlab.platypus import PageBreak
            for fs, grp_items in ext_groups.items():
                is_jijel = fs == "JIJEL_CASINO"
                src_short = "محل جيجل كنيوة" if is_jijel else "مخزن بوشرقة"
                src_full = (
                    "محل جيجل كنيوة (مدخل الكازينو)"
                    if is_jijel
                    else "مخزن بوشرقة (أمام مستشفى مجذوب السعيد — الطاهير)"
                )
                ext_accent = "#B45309" if is_jijel else "#1D4ED8"
                ext_bg = "#FEF3C7" if is_jijel else "#DBEAFE"
                elements.append(PageBreak())

                def _build_half_block(copy_label: str) -> List[Any]:
                    blk: List[Any] = []
                    hdr_card = [
                        [
                            make_paragraph(
                                f"وصل استلام للسائق (Bon de Sortie) — {src_short}",
                                styles["body"],
                                bold=True,
                                max_width_pt=metrics["avail_w"] * 0.65,
                            ),
                            make_paragraph(
                                copy_label,
                                styles["tbl_header_center"],
                                bold=True,
                                max_width_pt=metrics["avail_w"] * 0.30,
                            ),
                        ],
                        [
                            make_paragraph(
                                f"البون: {order_data.get('Order_Number') or ''}  |  الخروج: {exit_num}  |  الزبون: {client_name}",
                                styles["body"],
                                max_width_pt=metrics["avail_w"] * 0.65,
                            ),
                            make_paragraph(
                                datetime.now().strftime("%Y-%m-%d %H:%M"),
                                styles["tbl_cell_center"],
                                max_width_pt=metrics["avail_w"] * 0.30,
                            ),
                        ],
                    ]
                    blk.append(
                        build_info_card(
                            hdr_card,
                            [11.8, 6.0],
                            "ar",
                            metrics,
                            accent_hex=ext_accent,
                            bg_hex=ext_bg,
                        )
                    )
                    blk.append(Spacer(1, 5))
                    order_tbl = Table(
                        [[make_paragraph(f"للسائق: توجه إلى {src_full} وخذ هذه السلعة", styles["tbl_cell_center"], bold=True, max_width_pt=metrics["avail_w"] - 16)]],
                        colWidths=[metrics["avail_w"]],
                    )
                    order_tbl.setStyle(
                        TableStyle([
                            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(ext_bg)),
                            ("BOX", (0, 0), (-1, -1), 1.2, colors.HexColor(ext_accent)),
                            ("TOPPADDING", (0, 0), (-1, -1), 6),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                        ])
                    )
                    blk.append(order_tbl)
                    blk.append(Spacer(1, 5))

                    w_ext = rtl_widths(scale_widths([8.0, 3.6, 1.5, 4.7], metrics["avail_w"]), "ar")
                    t_rows = [
                        rtl_row(
                            [
                                make_paragraph("المنتج / الموديل", styles["tbl_header"], bold=True),
                                make_paragraph("المرجع / الكود", styles["tbl_header_center"], bold=True),
                                make_paragraph("الكمية", styles["tbl_header_center"], bold=True),
                                make_paragraph("Numéro de Série", styles["tbl_header_center"], bold=True),
                            ],
                            "ar",
                        )
                    ]
                    for it in grp_items:
                        pn = str(it.get("product_name") or it.get("Product_Name") or "")
                        cd = str(it.get("code_display") or it.get("Barcode") or it.get("Manuf_Cat_No") or "—")
                        qt = int(it.get("qty_required") or it.get("Quantity_Ordered") or 1)
                        t_rows.append(
                            rtl_row(
                                [
                                    make_paragraph(pn, styles["tbl_cell"], bold=True, max_width_pt=metrics["avail_w"] * 0.42),
                                    make_paragraph(cd, styles["tbl_cell_center"]),
                                    make_paragraph(str(qt), styles["tbl_cell_center"], bold=True),
                                    make_paragraph(shape_line("__________________"), styles["tbl_cell_center"]),
                                ],
                                "ar",
                            )
                        )
                    t_ext = Table(t_rows, colWidths=w_ext)
                    t_ext.setStyle(TableStyle(make_modern_table_style(ext_accent, metrics)))
                    blk.append(t_ext)
                    blk.append(Spacer(1, 10))

                    s_cols = rtl_widths(scale_widths([5.9, 6.0, 5.9], metrics["avail_w"]), "ar")
                    s_tbl = Table(
                        [
                            rtl_row(
                                [
                                    make_paragraph(f"مسؤول {src_short} (المُسلّم)", styles["sign"], bold=True),
                                    make_paragraph("السائق (الناقل)", styles["sign"], bold=True),
                                    make_paragraph("مسؤول محل الطاهير (المستلم)", styles["sign"], bold=True),
                                ],
                                "ar",
                            ),
                            rtl_row(
                                [
                                    make_paragraph(shape_line("__________________"), styles["sign"]),
                                    make_paragraph(shape_line("__________________"), styles["sign"]),
                                    make_paragraph(shape_line("__________________"), styles["sign"]),
                                ],
                                "ar",
                            ),
                        ],
                        colWidths=s_cols,
                    )
                    s_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 1), (-1, 1), 16)]))
                    blk.append(s_tbl)
                    return blk

                elements.extend(_build_half_block("نسخة 1: ترجع موقّعة لمحل الطاهير"))
                elements.append(Spacer(1, 18))
                elements.append(
                    make_paragraph(
                        "---------------------------------------- خط القص ----------------------------------------",
                        styles["tbl_cell_center"],
                    )
                )
                elements.append(Spacer(1, 18))
                elements.extend(_build_half_block(f"نسخة 2: تبقى عند {src_short}"))

        banner_drawer = make_stamp_header_drawer(prefs, metrics, accent_hex=accent_hex)
        doc.build(elements, onFirstPage=banner_drawer, onLaterPages=banner_drawer)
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


def _render_pc_livraison_two_copy_pdf(
    full_order: Dict[str, Any],
    output_path: str,
    total_ttc: float,
    paid_so_far: float,
    company: Dict[str, Any],
    is_pl: bool = False,
) -> Optional[str]:
    """
    Render a 1-page A4 RTL voucher split into TWO cut-ready halves (✂ خط القص):
      - PC+L (`is_pl=False`): نسخة الزبون (مدفوع 100% ✓) + نسخة المحل ولاكيس
      - PL   (`is_pl=True`):  نسخة الزبون (المبلغ المتبقي عند التوصيل) + نسخة السائق / المحل
    """
    import re as _re
    from html import escape
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
    from PySide6.QtPrintSupport import QPrinter

    try:
        comp_name = str((company or {}).get("Company_Name") or "StockLam").strip()
        order_num = str(full_order.get("Order_Number") or f"#{full_order.get('Order_ID', '')}")
        client_name = str(full_order.get("Client_Name") or "زبون عابر")
        d_addr = str(full_order.get("Delivery_Address") or "").strip() or "—"
        d_phone = str(full_order.get("Delivery_Phone") or full_order.get("Client_Phone") or "").strip() or "—"
        raw_notes = str(full_order.get("Delivery_Notes") or "")
        clean_notes = _re.sub(r"\[[^\]]+\]", "", raw_notes).strip()
        dt_str = str(full_order.get("Order_Date") or datetime.now().strftime("%Y-%m-%d %H:%M"))[:16]
        rem_amt = max(0.0, round(float(total_ttc) - float(paid_so_far), 2))

        rows_html = []
        for idx, ln in enumerate(full_order.get("lines") or [], start=1):
            pname = str(ln.get("Product_Name") or ln.get("name") or "")
            qty = int(ln.get("Quantity_Ordered") or ln.get("quantity") or 1)
            u_ttc = float(ln.get("Unit_Price_TTC") or ln.get("unit_price_ttc") or 0.0)
            l_ttc = float(ln.get("Line_Total_TTC") or (qty * u_ttc))
            rows_html.append(
                f"<tr>"
                f"<td style='border:1px solid #CBD5E1;padding:4px 6px;text-align:center;'>{idx}</td>"
                f"<td style='border:1px solid #CBD5E1;padding:4px 6px;font-weight:bold;'>{escape(pname)}</td>"
                f"<td style='border:1px solid #CBD5E1;padding:4px 6px;text-align:center;font-weight:bold;'>{qty}</td>"
                f"<td style='border:1px solid #CBD5E1;padding:4px 6px;text-align:left;direction:ltr;'>{u_ttc:,.2f} DA</td>"
                f"<td style='border:1px solid #CBD5E1;padding:4px 6px;text-align:left;direction:ltr;font-weight:bold;'>{l_ttc:,.2f} DA</td>"
                f"</tr>"
            )
        tbl_body = "\n".join(rows_html) or "<tr><td colspan='5' style='padding:6px;text-align:center;'>—</td></tr>"

        title_kind = "دفع عند التوصيل (PL)" if is_pl else "دفع كامل (PC) مع التوصيل"
        status_html = (
            f"<span style='color:#B45309;font-weight:bold;'>الباقي عند التوصيل: {rem_amt:,.2f} DA</span>"
            if is_pl and rem_amt > 0.01
            else "<span style='color:#047857;font-weight:bold;'>مدفوع بالكامل ✓</span>"
        )
        pay_bar_bg = "#FFFBEB" if (is_pl and rem_amt > 0.01) else "#ECFDF5"
        pay_bar_br = "#D97706" if (is_pl and rem_amt > 0.01) else "#047857"
        pay_bar_fg = "#92400E" if (is_pl and rem_amt > 0.01) else "#065F46"

        def _half(badge_txt: str, accent: str, soft_bg: str, sig_html: str) -> str:
            notes_html = f"<div style='font-size:8pt;color:#475569;margin-top:3px;'><b>ملاحظة:</b> {escape(clean_notes)}</div>" if clean_notes else ""
            return f"""
            <div style="border:1.8px solid {accent};border-radius:7px;padding:9px 12px;">
              <table style="width:100%;border-collapse:collapse;">
                <tr>
                  <td style="border:none;padding:0;vertical-align:top;">
                    <div style="font-size:12pt;font-weight:bold;color:{accent};">{escape(comp_name)} — {title_kind}</div>
                    <div style="font-size:8.5pt;color:#334155;margin-top:2px;">
                      <b>رقم البون:</b> <span dir="ltr">{escape(order_num)}</span> &nbsp;|&nbsp;
                      <b>التاريخ:</b> <span dir="ltr">{escape(dt_str)}</span> &nbsp;|&nbsp;
                      <b>الحالة:</b> {status_html}
                    </div>
                  </td>
                  <td style="border:none;padding:0;text-align:left;width:195px;vertical-align:top;">
                    <div style="background:{soft_bg};color:{accent};border:1.2px solid {accent};border-radius:5px;padding:4px 7px;font-size:8.2pt;font-weight:bold;text-align:center;">
                      {escape(badge_txt)}
                    </div>
                  </td>
                </tr>
              </table>

              <div style="background:{soft_bg};border:1px solid {accent};border-radius:5px;padding:5px 8px;margin-top:6px;font-size:8.5pt;color:#0F172A;">
                <b>الزبون:</b> {escape(client_name)} &nbsp;|&nbsp;
                <b>الهاتف:</b> <span dir="ltr">{escape(d_phone)}</span> &nbsp;|&nbsp;
                <b>عنوان التوصيل:</b> {escape(d_addr)}
                {notes_html}
              </div>

              <table style="width:100%;border-collapse:collapse;margin-top:6px;font-size:8.2pt;">
                <thead>
                  <tr style="background:#F1F5F9;">
                    <th style="border:1px solid #CBD5E1;padding:4px;width:28px;">#</th>
                    <th style="border:1px solid #CBD5E1;padding:4px;">المنتج</th>
                    <th style="border:1px solid #CBD5E1;padding:4px;width:44px;">الكمية</th>
                    <th style="border:1px solid #CBD5E1;padding:4px;width:95px;">سعر الوحدة</th>
                    <th style="border:1px solid #CBD5E1;padding:4px;width:100px;">المجموع</th>
                  </tr>
                </thead>
                <tbody>{tbl_body}</tbody>
              </table>

              <table style="width:100%;border-collapse:collapse;margin-top:6px;font-size:8.8pt;">
                <tr>
                  <td style="border:1px solid {pay_bar_br};background:{pay_bar_bg};color:{pay_bar_fg};padding:5px 9px;font-weight:bold;">
                    التسبيق / المدفوع: <span dir="ltr">{paid_so_far:,.2f} DA</span> &nbsp;|&nbsp;
                    المتبقي عند التوصيل: <span dir="ltr">{rem_amt:,.2f} DA</span>
                  </td>
                  <td style="border:1px solid {accent};background:{soft_bg};color:{accent};padding:5px 9px;font-weight:bold;text-align:left;width:170px;">
                    الإجمالي: <span dir="ltr">{total_ttc:,.2f} DA</span>
                  </td>
                </tr>
              </table>

              {sig_html}
            </div>
            """

        sig_client = """
        <table style="width:100%;border-collapse:collapse;margin-top:7px;font-size:7.8pt;color:#475569;">
          <tr>
            <td style="border:1px dashed #94A3B8;padding:4px 6px 20px 6px;width:50%;text-align:center;"><b>ختم وإمضاء المحل (إثبات الدفع)</b></td>
            <td style="border:1px dashed #94A3B8;padding:4px 6px 20px 6px;width:50%;text-align:center;"><b>تأكيد الاستلام من طرف الزبون</b></td>
          </tr>
        </table>
        """
        sig_shop = """
        <table style="width:100%;border-collapse:collapse;margin-top:7px;font-size:7.8pt;color:#475569;">
          <tr>
            <td style="border:1px dashed #94A3B8;padding:4px 6px 20px 6px;width:33%;text-align:center;"><b>الكاشيي (قبض المبلغ)</b></td>
            <td style="border:1px dashed #94A3B8;padding:4px 6px 20px 6px;width:34%;text-align:center;"><b>مسؤول المخزن (التحضير)</b></td>
            <td style="border:1px dashed #94A3B8;padding:4px 6px 20px 6px;width:33%;text-align:center;"><b>السائق (المستلم للتوصيل)</b></td>
          </tr>
        </table>
        """

        top_badge = "نسخة 1: للزبون — Reçu Client" if is_pl else "نسخة 1: للزبون — Reçu Client ✓"
        bot_badge = "نسخة 2: للسائق / المحل — تحصيل عند التوصيل" if is_pl else "نسخة 2: للمحل ولاكيس — Souche Magasin"
        top_accent = "#B45309" if is_pl else "#0F766E"
        top_bg = "#FFFBEB" if is_pl else "#F0FDFA"
        html = f"""
        <html dir="rtl" lang="ar">
        <head><meta charset="utf-8">
        <style>body {{ font-family:'Segoe UI','Tahoma',sans-serif; color:#0F172A; margin:0; padding:0; }}</style>
        </head>
        <body>
          {_half(top_badge, top_accent, top_bg, sig_client)}
          <div style="text-align:center;color:#64748B;font-size:8pt;margin:10px 0;letter-spacing:2px;">
            ✂ - - - - - - - - - - - - - - - - - - - - خط القص - - - - - - - - - - - - - - - - - - - - ✂
          </div>
          {_half(bot_badge, "#1D4ED8", "#EFF6FF", sig_shop)}
        </body>
        </html>
        """

        doc = QTextDocument()
        doc.setHtml(html)
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(os.path.abspath(output_path))
        printer.setPageLayout(
            QPageLayout(
                QPageSize(QPageSize.PageSizeId.A4),
                QPageLayout.Orientation.Portrait,
                QMarginsF(8, 8, 8, 8),
            )
        )
        doc.print_(printer)
        return os.path.abspath(output_path)
    except Exception as exc:
        logger.error("Failed to generate 2-copy PC+Livraison PDF: %s", exc, exc_info=True)
        return None


def _render_external_two_copy_pdf(
    source_code: str,
    items: List[Dict[str, Any]],
    order_data: Dict[str, Any],
    exit_info: Dict[str, Any],
) -> Optional[str]:
    """
    Render a 1-page A4 RTL voucher split into TWO identical cut-ready halves (✂ خط القص ✂):
      - Copy 1: تبقى عند محل جيجل كنيوة / مخزن بوشرقة
      - Copy 2: ترجع موقّعة مع السائق إلى محل الطاهير
    Zero prices/margins shown (safe for drivers & branch staff).
    """
    from html import escape
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
    from PySide6.QtPrintSupport import QPrinter

    try:
        is_jijel = source_code == "JIJEL_CASINO"
        if is_jijel:
            src_short = "محل جيجل كنيوة"
            src_full = "محل جيجل كنيوة (مدخل الكازينو)"
            accent = "#B45309"
            soft_bg = "#FEF3C7"
        else:
            src_short = "مخزن بوشرقة"
            src_full = "مخزن بوشرقة (أمام مستشفى مجذوب السعيد — الطاهير)"
            accent = "#1D4ED8"
            soft_bg = "#DBEAFE"

        order_num = str(order_data.get("Order_Number") or f"#{order_data.get('Order_ID', '')}")
        exit_num = str(exit_info.get("exit_bond_number") or "—")
        client_name = str(order_data.get("Client_Name") or "—")
        dt_str = datetime.now().strftime("%Y-%m-%d %H:%M")

        rows_html = []
        for it in items:
            pname = str(it.get("product_name") or it.get("Product_Name") or "")
            code = str(it.get("code_display") or it.get("Barcode") or it.get("Manuf_Cat_No") or "—")
            qty = int(it.get("qty_required") or it.get("Quantity_Ordered") or 1)
            rows_html.append(
                f"<tr>"
                f"<td style='border:1px solid #94A3B8; padding:6px; font-weight:bold; font-size:9pt;'>{escape(pname)}</td>"
                f"<td style='border:1px solid #94A3B8; padding:6px; text-align:center; font-size:8.5pt;'>{escape(code)}</td>"
                f"<td style='border:1px solid #94A3B8; padding:6px; text-align:center; font-weight:bold; font-size:10pt;'>{qty}</td>"
                f"<td style='border:1px solid #94A3B8; padding:6px; width:170px;'>&nbsp;</td>"
                f"</tr>"
            )
        tbl_body = "\n".join(rows_html)

        def _half(copy_badge: str) -> str:
            return f"""
            <div style="border:1.5px solid {accent}; border-radius:6px; padding:10px 12px;">
                <table style="width:100%; border-collapse:collapse;">
                    <tr>
                        <td style="border:none; padding:0;">
                            <div style="font-size:12.5pt; font-weight:bold; color:{accent};">Bon de Sortie — وصل استلام للسائق</div>
                            <div style="font-size:8.5pt; color:#334155; margin-top:2px;">
                                <b>البون:</b> {escape(order_num)} &nbsp;|&nbsp;
                                <b>الخروج:</b> {escape(exit_num)} &nbsp;|&nbsp;
                                <b>الزبون:</b> {escape(client_name)} &nbsp;|&nbsp;
                                <b>التاريخ:</b> {escape(dt_str)}
                            </div>
                        </td>
                        <td style="border:none; padding:0; text-align:left; width:185px;">
                            <div style="background:{soft_bg}; color:{accent}; border:1px solid {accent}; border-radius:4px; padding:4px 6px; font-size:8pt; font-weight:bold; text-align:center;">
                                {escape(copy_badge)}
                            </div>
                        </td>
                    </tr>
                </table>

                <div style="background:{soft_bg}; border:1.5px solid {accent}; border-radius:4px; padding:6px 8px; margin-top:7px; font-size:10pt; font-weight:bold; color:#0F172A; text-align:center;">
                    👉 للسائق: توجه إلى {escape(src_full)} وخذ هذه السلعة
                </div>

                <table style="width:100%; border-collapse:collapse; margin-top:7px;">
                    <thead>
                        <tr>
                            <th style="border:1px solid #94A3B8; background:{soft_bg}; color:#0F172A; padding:5px; font-size:8.5pt;">المنتج / الموديل</th>
                            <th style="border:1px solid #94A3B8; background:{soft_bg}; color:#0F172A; padding:5px; font-size:8.5pt; width:110px;">المرجع / الكود</th>
                            <th style="border:1px solid #94A3B8; background:{soft_bg}; color:#0F172A; padding:5px; font-size:8.5pt; width:55px;">الكمية</th>
                            <th style="border:1px solid #94A3B8; background:{soft_bg}; color:#0F172A; padding:5px; font-size:8.5pt; width:170px;">Numéro de Série</th>
                        </tr>
                    </thead>
                    <tbody>{tbl_body}</tbody>
                </table>

                <table style="width:100%; border-collapse:collapse; margin-top:9px; font-size:8pt;">
                    <tr>
                        <td style="border:1px dashed #94A3B8; padding:5px 6px 26px 6px; width:33%; text-align:center; vertical-align:top;">
                            <b>مسؤول {escape(src_short)} (المُسلّم)</b>
                        </td>
                        <td style="border:1px dashed #94A3B8; padding:5px 6px 26px 6px; width:34%; text-align:center; vertical-align:top;">
                            <b>السائق (الناقل)</b>
                        </td>
                        <td style="border:1px dashed #94A3B8; padding:5px 6px 26px 6px; width:33%; text-align:center; vertical-align:top;">
                            <b>مسؤول محل الطاهير (المستلم)</b>
                        </td>
                    </tr>
                </table>
            </div>
            """

        html = f"""
        <html dir="rtl" lang="ar">
        <head><meta charset="utf-8">
        <style>body {{ font-family: "Segoe UI", "Tahoma", sans-serif; color: #0F172A; margin:0; padding:0; }}</style>
        </head>
        <body>
            {_half("نسخة 1: ترجع موقّعة لمحل الطاهير")}
            <div style="text-align:center; color:#64748B; font-size:8pt; margin:10px 0; letter-spacing:2px;">
                ✂ - - - - - - - - - - - - - - - - - - - - - - خط القص - - - - - - - - - - - - - - - - - - - - - - ✂
            </div>
            {_half(f"نسخة 2: تبقى عند {src_short}")}
        </body></html>
        """

        fd, out_path = tempfile.mkstemp(prefix=f"bon_sortie_{source_code.lower()}_", suffix=".pdf")
        os.close(fd)
        doc = QTextDocument()
        doc.setHtml(html)
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(os.path.abspath(out_path))
        printer.setPageLayout(
            QPageLayout(
                QPageSize(QPageSize.PageSizeId.A4),
                QPageLayout.Orientation.Portrait,
                QMarginsF(8, 8, 8, 8),
            )
        )
        doc.print_(printer)
        return os.path.abspath(out_path)
    except Exception as exc:
        logger.error("Failed to generate 2-copy external exit PDF: %s", exc, exc_info=True)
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
