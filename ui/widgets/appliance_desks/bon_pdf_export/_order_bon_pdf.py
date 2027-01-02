# -*- coding: utf-8 -*-

"""Order Desk voucher PDF exporter (BON_C, BON_CREDIT, BON_LIVRAISON, BON_VERSEMENT)."""

import os
from datetime import datetime
from typing import Any, Dict, List, Optional
from PySide6.QtWidgets import QMessageBox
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
    rtl_row,
    rtl_widths,
    sanitize_barcode_value,
    scale_widths,
    shape_line,
)
import sys
from ._helpers import BOND_TITLE_KEYS, _build_delivery_card_rows, _build_product_name_cell, _build_signature_block, _resolve_save_path, append_external_pickup_slip_pages, logger

if HAS_REPORTLAB:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle


def _pkg():
    return sys.modules[__package__]


def export_order_bon_to_pdf(
    data_manager: Any,
    order_data: Dict[str, Any],
    parent_widget=None,
    output_path: Optional[str] = None,
    paper_size: Optional[str] = None,
    doc_language: Optional[str] = None,
    open_after: bool = True,
    allow_pending_commande: bool = False,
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

    # CRITICAL BUSINESS RULE: Block printing any final bon while still CONFIRMED_PENDING_PAYMENT
    # (must first be validated at Caisse — even PL with 0.00 DA advance unlocks printing).
    if not allow_pending_commande:
        _pre_st = str(full_order.get("Status") or full_order.get("status") or "").strip().upper()
        if order_id and data_manager is not None and hasattr(data_manager, "db"):
            try:
                with data_manager.db.get_db_connection() as _conn_chk:
                    _cur_chk = _conn_chk.cursor(dictionary=True)
                    try:
                        _cur_chk.execute("SELECT Status FROM Sales_Orders_Theoretical WHERE Order_ID = %s", (int(order_id),))
                        _row_chk = _cur_chk.fetchone()
                        if _row_chk and _row_chk.get("Status"):
                            _pre_st = str(_row_chk["Status"]).strip().upper()
                            full_order["Status"] = _pre_st
                    finally:
                        _cur_chk.close()
            except Exception:
                pass
        if _pre_st == "CONFIRMED_PENDING_PAYMENT":
            if parent_widget:
                QMessageBox.warning(
                    parent_widget,
                    "لا يمكن الطباعة قبل الصندوق",
                    "لا يمكن طباعة البون النهائي قبل تأكيده في الصندوق (Caisse) — ما زال Bon de Commande.\n"
                    "(حتى لو كان PL بعربون 0.00 DA، يكفي اعتماده في الصندوق أولاً ليُفتح زر الطباعة.)",
                )
            return None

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

    base_prefs = _pkg().resolve_pdf_preferences(data_manager, paper_override=paper_size, lang_override=doc_language)
    type_cfg = resolve_doc_type_config(base_prefs, bond_type)
    eff_paper = paper_size or (type_cfg.get("paper_size") or None)
    eff_lang = doc_language or (type_cfg.get("doc_language") or None)
    prefs = _pkg().resolve_pdf_preferences(data_manager, paper_override=eff_paper, lang_override=eff_lang)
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
                               (COALESCE(inv.Amount_Paid_Cash, 0) + COALESCE(inv.Amount_Paid_Card, 0) + COALESCE(inv.Amount_Paid_Wallet, 0)) AS Amount_Paid,
                               inv.Amount_Remaining_Credit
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
                _lid = int(_ln.get("Line_ID") or _ln.get("line_id") or 0)
                _pid = int(_ln.get("Product_ID") or _ln.get("product_id") or 0)
                _fresh_src = _by_lid.get(_lid) or _by_pid.get(_pid)
                if _fresh_src:
                    # ALWAYS overwrite stale in-memory Fulfillment_Source (e.g. "TAHER") with live DB value!
                    _ln["Fulfillment_Source"] = _fresh_src
                    _ln["fulfillment_source"] = _fresh_src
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
            _copy_lbl_style = ParagraphStyle(
                "CopyBannerTitle",
                parent=styles["tbl_header_center"],
                fontSize=12.5,
                leading=16,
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
                ("BOX", (0, 0), (-1, -1), 1.3, colors.HexColor("#1E3A8A")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            elements.append(_shop_banner)
            elements.append(Spacer(1, 5))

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
        # Rendered at the bottom of the page (far from the header barcode) to prevent accidental mis-scans.
        pending_rev_tbl = None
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
                pending_rev_tbl = Table([rev_row], colWidths=rev_widths)
                pending_rev_tbl.setStyle(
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
                    mask_phone=False,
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
        rc_table_rows: List[List[Any]] = [rtl_row(hdr_cells, doc_lang)]

        _ord_dnotes = str(order_data.get("Delivery_Notes") or "")
        for idx, ln in enumerate(lines, start=1):
            p_name_base = str(ln.get("Product_Name") or ln.get("name") or "")
            _p_low = p_name_base.lower()
            if (
                any(k in _p_low for k in ("cuisin", "feux", "plaque", "طباخة", "كويزينيير", "كوشة"))
                and "غاز طبيعي" not in p_name_base
                and "غاز القارورة" not in p_name_base
            ):
                if "[BACS_GAZ_NATUREL]" in _ord_dnotes:
                    p_name_base = f"{p_name_base} (غاز طبيعي)"
                elif "[BACS_BOUTEILLE]" in _ord_dnotes:
                    p_name_base = f"{p_name_base} (غاز القارورة)"
            # Store/Driver copy (Page 1) shows bold pickup warehouse badge; Client copy (Page 2) hides internal pickup warehouse!
            f_src = str(ln.get("Fulfillment_Source") or ln.get("fulfillment_source") or "TAHER").strip().upper()
            p_name_cell = _build_product_name_cell(p_name_base, f_src, styles, max(40.0, w_ltr[1] - 2 * pad))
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
                p_name_cell,
                make_paragraph(code_str, styles["tbl_cell_center"], max_width_pt=max(24.0, w_ltr[2] - 2 * pad)),
                make_paragraph(str(qty), styles["tbl_cell_center"]),
                make_paragraph(format_doc_money(u_ttc, doc_lang), styles["tbl_cell_num"]),
                make_paragraph(format_doc_money(l_ttc, doc_lang), styles["tbl_cell_num"], bold=True),
            ]
            table_rows.append(rtl_row(row_cells, doc_lang))

            rc_row_cells = [
                make_paragraph(str(idx), styles["tbl_cell_center"]),
                make_paragraph(p_name_base, styles["tbl_cell"], max_width_pt=max(40.0, w_ltr[1] - 2 * pad)),
                make_paragraph(code_str, styles["tbl_cell_center"], max_width_pt=max(24.0, w_ltr[2] - 2 * pad)),
                make_paragraph(str(qty), styles["tbl_cell_center"]),
                make_paragraph(format_doc_money(u_ttc, doc_lang), styles["tbl_cell_num"]),
                make_paragraph(format_doc_money(l_ttc, doc_lang), styles["tbl_cell_num"], bold=True),
            ]
            rc_table_rows.append(rtl_row(rc_row_cells, doc_lang))

        _tbl_metrics = dict(metrics)
        if len(lines) >= 6:
            _tbl_metrics["cell_pad"] = max(2.8, float(metrics["cell_pad"]) - 2.6)
        elif len(lines) >= 4:
            _tbl_metrics["cell_pad"] = max(3.5, float(metrics["cell_pad"]) - 1.8)
        items_table = Table(table_rows, colWidths=col_widths, repeatRows=1)
        items_table.setStyle(TableStyle(make_modern_table_style(accent_hex, _tbl_metrics)))
        elements.append(items_table)
        elements.append(Spacer(1, 6))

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

        # Prominent, large RESTE À PAYER block ALWAYS shown on every bon (including PC = 0 DA in green)
        # so drivers & storekeepers always build the habit of checking the exact same box!
        show_reste = bool(type_cfg.get("show_reste_prominent", True))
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

        if pending_rev_tbl is not None:
            elements.append(Spacer(1, 6))
            elements.append(pending_rev_tbl)
            elements.append(Spacer(1, 4))

        # Customer QR Code block for instant delivery confirmation by phone camera
        # SECURITY: Do NOT print the remote delivery confirmation QR on unpaid/unvalidated drafts
        # (CONFIRMED_PENDING_PAYMENT / CANCELLED) — only after Caisse validation.
        try:
            oid_qr = int(order_data.get("Order_ID") or 0)
            ord_no_qr = str(order_data.get("Order_Number") or "")
            _st_qr = str(full_order.get("Status") or order_data.get("Status") or "").strip().upper()
            if oid_qr > 0 and _st_qr not in ("CONFIRMED_PENDING_PAYMENT", "CANCELLED"):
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
                _qr_size = 46.0 if _qr_cw < 430.0 else 50.0
                _qr_col_w = _qr_size + 12.0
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
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]))
                _has_client_copy = (bond_type == "BON_LIVRAISON" or (bond_type == "BON_C" and d_mode == "WITH_DELIVERY"))
                if not _has_client_copy:
                    elements.append(Spacer(1, 6))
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
                fontSize=12.5,
                leading=16,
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
                ("BOX", (0, 0), (-1, -1), 1.3, colors.HexColor("#991B1B")),
                ("TOPPADDING", (0, 0), (-1, 0), 4),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 4),
                ("TOPPADDING", (0, 1), (-1, 1), 3),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 3),
            ]))
            elements.append(_warn_tbl)
            elements.append(Spacer(1, 5))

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

            # Full client & delivery card (mask last 4 digits of phone on Client Copy for QR security)
            _rc_client_card_rows = [
                [
                    make_paragraph(f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}", styles["body"], max_width_pt=c_col0, bold=True),
                    make_paragraph(type_cell_txt, styles["body"], max_width_pt=c_col1, bold=True),
                ],
            ]
            if type_cfg.get("show_delivery_address", True) or d_mode == "WITH_DELIVERY":
                _rc_client_card_rows.extend(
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
                        mask_phone=True,
                    )
                )
            else:
                _rc_client_card_rows = client_card_rows
            elements.append(
                build_info_card(
                    _rc_client_card_rows,
                    [10.5, 7.3],
                    doc_lang,
                    metrics,
                    accent_hex=accent_hex,
                    bg_hex="#F8FAFC",
                )
            )
            elements.append(Spacer(1, metrics["spacer_sm"]))

            # Full items table (NO internal warehouse pickup tags on Client Copy!)
            _rc_items_tbl = Table(rc_table_rows, colWidths=col_widths, repeatRows=1)
            _rc_items_tbl.setStyle(TableStyle(make_modern_table_style(accent_hex, _tbl_metrics)))
            elements.append(_rc_items_tbl)
            elements.append(Spacer(1, 6))

            # Full totals card
            elements.append(tot_table)
            elements.append(Spacer(1, 6))

            # Include Customer Delivery QR on Page 2 (safe: ONLY lets client confirm/change delivery time
            # from home using HMAC token + phone check — CANNOT authorize warehouse exit!)
            if "_qr_tbl" in locals() and _qr_tbl is not None:
                elements.append(_qr_tbl)
                elements.append(Spacer(1, 6))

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

        # Auto-append tear-off External Pickup Slip(s) with one-time QR `/pickup` whenever ANY line
        # comes from Boucharka (ETS_KENIOUA) or Jijel (JIJEL_CASINO) — synced on Desktop AND /manager!
        try:
            append_external_pickup_slip_pages(
                elements=elements,
                data_manager=data_manager,
                order_data=full_order,
                lines=lines,
                styles=styles,
                metrics=metrics,
                client_name=client_name,
            )
        except Exception as _ep_err:
            logger.warning(f"External pickup slip append skipped: {_ep_err}")

        banner_drawer = make_stamp_header_drawer(prefs, metrics, accent_hex=accent_hex)
        doc.build(elements, onFirstPage=banner_drawer, onLaterPages=banner_drawer)
        if open_after:
            _pkg()._open_pdf_if_interactive(path)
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
