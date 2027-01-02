# -*- coding: utf-8 -*-

"""Sortie Magasin exit voucher PDF exporter (BON_SORTIE, BON_ROUGE)."""

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from PySide6.QtWidgets import QMessageBox
from i18n import tr
from ui.widgets.settings.pdf.pdf_document_service import (
    HAS_REPORTLAB,
    build_document_header,
    build_info_card,
    doc_tr,
    get_doc_metrics,
    has_top_banner,
    make_barcode_block,
    make_doc_styles,
    make_modern_table_style,
    make_paragraph,
    make_stamp_header_drawer,
    resolve_doc_type_config,
    rtl_row,
    rtl_widths,
    sanitize_barcode_value,
    scale_widths,
    shape_line,
)
import sys
from ._helpers import _build_delivery_card_rows, _build_product_name_cell, _resolve_save_path, logger

if HAS_REPORTLAB:
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle


def _pkg():
    return sys.modules[__package__]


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

    base_prefs = _pkg().resolve_pdf_preferences(data_manager, paper_override=paper_size, lang_override=doc_language)
    type_cfg = resolve_doc_type_config(base_prefs, doc_type)
    eff_paper = paper_size or (type_cfg.get("paper_size") or None)
    eff_lang = doc_language or (type_cfg.get("doc_language") or None)
    prefs = _pkg().resolve_pdf_preferences(data_manager, paper_override=eff_paper, lang_override=eff_lang)
    doc_lang = prefs["doc_lang"]
    metrics = get_doc_metrics(prefs["paper_size"])
    accent_hex = "#DC2626" if is_rouge else str(type_cfg.get("accent_color") or "#0F172A")
    accent_bg_hex = "#FEF2F2" if is_rouge else "#F1F5F9"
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

        accent = colors.HexColor(accent_hex)
        border_gray = colors.HexColor("#CBD5E1")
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
                ref_code = str(item.get("code_display") or "—")
                codes_str = ", ".join(item.get("scanned_codes") or []) or verified_txt
            else:
                qty = int(item.get("Quantity_Ordered") or 1)
                pname = str(item.get("Product_Name") or "")
                f_src = str(item.get("Fulfillment_Source") or item.get("fulfillment_source") or "TAHER").strip().upper()
                ref_code = str(item.get("Barcode") or item.get("Manuf_Cat_No") or "—")
                codes_str = verified_txt
            total_units += qty

            pname_cell = _build_product_name_cell(pname, f_src, styles, max(36.0, w_ltr[1] - 2 * pad))
            row_cells = [
                make_paragraph(str(idx), styles["tbl_cell_center"]),
                pname_cell,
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

                # Generate/reuse persistent one-time pickup QR token for `/pickup`
                from database.external_pickup_manager import get_or_create_pickup_token
                from api.driver_portal import get_lan_ip
                from reportlab.graphics.barcode import qr as _rl_qr
                from reportlab.graphics.shapes import Drawing as _Drawing
                from reportlab.lib.styles import ParagraphStyle as _PStyle
                from ui.widgets.settings.pdf.pdf_document_service._fonts_bidi import register_pdf_fonts

                _db_ep = getattr(data_manager, "db", None) if data_manager else None
                ep_token = get_or_create_pickup_token(
                    _db_ep,
                    order_id=order_data.get("Order_ID"),
                    order_number=str(order_data.get("Order_Number") or ""),
                    exit_number=str(exit_num or ""),
                    source_code=fs,
                    client_name=str(client_name or ""),
                    items=grp_items,
                )
                _lan_host = get_lan_ip() or "127.0.0.1"
                ep_url = f"http://{_lan_host}:8787/pickup?code={ep_token}"
                _qr_w = _rl_qr.QrCodeWidget(ep_url)
                _qb = _qr_w.getBounds()
                _q_sz = 2.55 * cm
                _qr_draw = _Drawing(_q_sz, _q_sz, transform=[_q_sz / max(1.0, _qb[2] - _qb[0]), 0, 0, _q_sz / max(1.0, _qb[3] - _qb[1]), 0, 0])
                _qr_draw.add(_qr_w)
                _reg_f, _bold_f = register_pdf_fonts()

                elements.append(PageBreak())

                def _build_half_block(copy_label: str) -> List[Any]:
                    blk: List[Any] = []
                    _t_st = _PStyle("EpTitle", parent=styles["body"], fontName=_bold_f, fontSize=11.5, leading=15, textColor=colors.HexColor("#0F172A"))
                    _qr_cap = _PStyle("EpQrCap", parent=styles["tbl_cell_center"], fontName=_bold_f, fontSize=6.8, leading=9, textColor=colors.HexColor("#991B1B"))
                    _info_stack = [
                        make_paragraph(
                            f"وصل استلام (الزبون / السائق) — {src_short}",
                            _t_st,
                            bold=True,
                            max_width_pt=metrics["avail_w"] * 0.66,
                        ),
                        Spacer(1, 2),
                        make_paragraph(
                            f"البون: {order_data.get('Order_Number') or ''}  |  الخروج: {exit_num}  |  الزبون: {client_name}",
                            styles["body"],
                            max_width_pt=metrics["avail_w"] * 0.66,
                        ),
                        Spacer(1, 2),
                        make_paragraph(
                            f"{copy_label}  •  {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                            styles["tbl_cell"],
                            bold=True,
                            max_width_pt=metrics["avail_w"] * 0.66,
                        ),
                    ]
                    _qr_stack = [
                        _qr_draw,
                        make_paragraph("امسح بالهاتف للتحقق", _qr_cap, bold=True),
                        make_paragraph(ep_token, _PStyle("EpTok", parent=styles["tbl_cell_center"], fontName=_bold_f, fontSize=6.8, textColor=colors.HexColor("#0F172A"))),
                    ]
                    _hdr_t = Table(
                        [rtl_row([_info_stack, _qr_stack], "ar")],
                        colWidths=rtl_widths([metrics["avail_w"] * 0.78, metrics["avail_w"] * 0.22], "ar"),
                    )
                    _hdr_t.setStyle(
                        TableStyle([
                            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(ext_bg)),
                            ("BOX", (0, 0), (-1, -1), 1.4, colors.HexColor(ext_accent)),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("ALIGN", (0, 0), (0, -1), "CENTER"),
                            ("TOPPADDING", (0, 0), (-1, -1), 5),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                            ("LEFTPADDING", (0, 0), (-1, -1), 7),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                        ])
                    )
                    blk.append(_hdr_t)
                    blk.append(Spacer(1, 4))
                    _warn_t = Table(
                        [[make_paragraph("تنبيه أمني: يُسلَّم هذا الوصل مرة واحدة فقط بعد مسح رمز QR وتأكيده عبر /pickup", _PStyle("EpWarn", parent=styles["tbl_cell_center"], fontName=_bold_f, fontSize=8.0, leading=11, textColor=colors.HexColor("#991B1B")), bold=True, max_width_pt=metrics["avail_w"] - 12)]],
                        colWidths=[metrics["avail_w"]],
                        style=TableStyle([
                            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEE2E2")),
                            ("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor("#DC2626")),
                            ("TOPPADDING", (0, 0), (-1, -1), 3),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                        ]),
                    )
                    blk.append(_warn_t)
                    blk.append(Spacer(1, 4))
                    order_tbl = Table(
                        [[make_paragraph(f"للمستلم (الزبون / السائق): توجه إلى {src_full} واستلم هذه السلعة", styles["tbl_cell_center"], bold=True, max_width_pt=metrics["avail_w"] - 16)]],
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
                                    make_paragraph("المستلم (الزبون / السائق)", styles["sign"], bold=True),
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
        _pkg()._open_pdf_if_interactive(path)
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
