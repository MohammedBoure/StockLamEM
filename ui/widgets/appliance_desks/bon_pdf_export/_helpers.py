# -*- coding: utf-8 -*-

"""Shared constants, logger, save/open helpers, and layout block builders for Bon PDF exports."""

import logging
import os
from typing import Any, Dict, List, Optional
from PySide6.QtWidgets import QFileDialog
from ui.widgets.settings.pdf.pdf_document_service import HAS_REPORTLAB, doc_tr, make_paragraph
from ui.widgets.settings.pdf.pdf_stamp import SignatureFooter, get_active_stamp

logger = logging.getLogger("StockLam.UI.BonPDFExport")

if HAS_REPORTLAB:
    from reportlab.lib import colors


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
    mask_phone: bool = False,
) -> List[List[Any]]:
    """Builds complete delivery & transporter rows for PDF info cards."""
    rows: List[List[Any]] = []
    d_mode = str(order_dict.get("Delivery_Mode") or "").upper()
    d_phone = str(order_dict.get("Delivery_Phone") or order_dict.get("Client_Phone") or "").strip()
    d_sched = str(order_dict.get("Delivery_Schedule_Type") or "").upper()
    d_req = str(order_dict.get("Delivery_Requested_At") or "").strip()[:16]
    d_notes = str(order_dict.get("Delivery_Notes") or "").strip()

    if doc_lang == "ar" and delivery_addr:
        addr_cell_txt = f"{doc_tr(addr_label_key, doc_lang)} {delivery_mode_badge}\n{delivery_addr}"
    else:
        addr_detail = f"{delivery_mode_badge}  •  {delivery_addr}" if delivery_addr else delivery_mode_badge
        addr_cell_txt = f"{doc_tr(addr_label_key, doc_lang)} {addr_detail}"
    if mask_phone:
        # Mask last 4 digits on Customer Copy so a lost bon cannot expose the QR verification digits
        d_phone_display = (d_phone[:-4] + "****") if len(d_phone) >= 6 else ("****" if d_phone else "")
    else:
        # Full buyer phone on Store/Driver Copy so the driver can call the client
        d_phone_display = d_phone
    deliv_phone_txt = f"{doc_tr('pdf_docs.tel', doc_lang)} {d_phone_display}" if (d_mode == "WITH_DELIVERY" and d_phone_display) else ""
    rows.append([
        make_paragraph(addr_cell_txt, styles["body"], max_width_pt=c_col0),
        make_paragraph(deliv_phone_txt, styles["body"], max_width_pt=c_col1),
    ])

    if "[BACS_GAZ_NATUREL]" in d_notes or "[BACS_BOUTEILLE]" in d_notes:
        from reportlab.lib.styles import ParagraphStyle as _PStyleGas
        is_gn = "[BACS_GAZ_NATUREL]" in d_notes
        gas_style = _PStyleGas(
            f"{getattr(styles['body'], 'name', 'Body')}__GasType",
            parent=styles["body"],
            textColor=colors.HexColor("#B45309" if is_gn else "#0F766E"),
        )
        if is_gn:
            gas_lbl = (
                "تنبيه للمخزن: آلة الطبخ — (غاز طبيعي / Gaz Naturel)"
                if doc_lang == "ar"
                else "ATTENTION STOCK : Cuisinière / Plaque — (Gaz Naturel)"
            )
        else:
            gas_lbl = (
                "تنبيه للمخزن: آلة الطبخ — (غاز القارورة / Butane)"
                if doc_lang == "ar"
                else "ATTENTION STOCK : Cuisinière / Plaque — (Gaz Butane / Carora)"
            )
        rows.append([
            make_paragraph(gas_lbl, gas_style, max_width_pt=c_col0 + c_col1, bold=True),
            make_paragraph("", styles["body"], max_width_pt=0),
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
        # Never leak internal system/audit tags onto printed customer/store bons!
        _clean_lines = []
        for _ln in d_notes.splitlines():
            _s = _re_pdf.sub(
                r"\[(?:TRANSPORT_FEE:\d+|URGENT|MONTER_MAGASIN|CLIENT_APPELÉ|DÉLIVRÉ|MAGASIN\s*→\s*CLIENT[^\]]*|QR_VER:[^\]]+|QR_CONFIRMED|QR_REVOKED|QR_REPLACED|TARIF_CLIENT:[^\]]*|BACS_GAZ_NATUREL|BACS_BOUTEILLE)\]",
                "",
                _ln,
            )
            _s = _re_pdf.sub(r"⚠?\s*اتصل بالرقم الأصلي قبل الإرسال", "", _s)
            _s = _re_pdf.sub(r"(?:URGENT\s*[—\-]\s*)?Client a appelé le\s+\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}(?:\s*\([^)]*\))?", "", _s, flags=_re_pdf.IGNORECASE)
            _s = _re_pdf.sub(r"^Avec livraison\s*\|\s*(?:Client|Magasin)(?:\s*\|\s*[^|]*)*$", "", _s.strip(), flags=_re_pdf.IGNORECASE)
            _s = _re_pdf.sub(r"(\s*\|\s*){2,}", " | ", _s).strip(" |—-")
            if _s:
                _clean_lines.append(_s)
        d_notes_clean = " | ".join(_clean_lines).strip(" |")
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


def _build_product_name_cell(
    pname_base: str,
    fulfillment_source: str,
    styles: Dict[str, Any],
    max_width_pt: float,
):
    """Render product name with a bold, high-contrast pickup warehouse banner when outside TAHER."""
    base_p = make_paragraph(pname_base, styles["tbl_cell"], max_width_pt=max_width_pt)
    f_src = str(fulfillment_source or "TAHER").strip().upper()
    if f_src == "ETS_KENIOUA":
        tag_txt = "★ من مخزن بوشرقة — أمام مستشفى مجذوب السعيد"
        fg_hex, bg_hex, bd_hex = "#78350F", "#FEF3C7", "#D97706"
    elif f_src == "JIJEL_CASINO":
        tag_txt = "★ من محل جيجل كنيوة — مدخل الكازينو"
        fg_hex, bg_hex, bd_hex = "#1E3A8A", "#DBEAFE", "#2563EB"
    else:
        return base_p

    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from ui.widgets.settings.pdf.pdf_document_service import (
        make_modern_table_style,
        rtl_row,
        rtl_widths,
        scale_widths,
        shape_line,
    )
    from ui.widgets.settings.pdf.pdf_document_service._fonts_bidi import register_pdf_fonts

    _reg_font, bold_font = register_pdf_fonts()
    base_style = styles["tbl_cell"]
    base_fs = float(getattr(base_style, "fontSize", 8.5) or 8.5)
    tag_fs = max(9.2, base_fs + 1.1)
    tag_style = ParagraphStyle(
        f"PickupSrcBadge_{f_src}",
        parent=base_style,
        fontName=bold_font,
        fontSize=tag_fs,
        leading=tag_fs + 2.8,
        textColor=colors.HexColor(fg_hex),
        backColor=colors.HexColor(bg_hex),
        borderWidth=0.75,
        borderColor=colors.HexColor(bd_hex),
        borderPadding=(2, 4, 2, 4),
        spaceBefore=2.5,
        spaceAfter=1,
    )
    tag_p = make_paragraph(tag_txt, tag_style, max_width_pt=max(32.0, max_width_pt - 8.0), bold=True)
    return [base_p, tag_p]


def append_external_pickup_slip_pages(
    elements: List[Any],
    data_manager: Any,
    order_data: Dict[str, Any],
    lines: List[Dict[str, Any]],
    styles: Dict[str, Any],
    metrics: Dict[str, Any],
    client_name: str,
    exit_num: str = "",
) -> int:
    """Append 1 tear-off A4 external pickup slip page (with one-time QR `/pickup`) per external warehouse.

    Returns the number of warehouse pickup pages appended. Works identically on Desktop & `/manager`.
    """
    ext_groups: Dict[str, List[Dict[str, Any]]] = {}
    for item in (lines or []):
        fs = str(item.get("Fulfillment_Source") or item.get("fulfillment_source") or "TAHER").strip().upper()
        if fs in ("JIJEL_CASINO", "ETS_KENIOUA"):
            ext_groups.setdefault(fs, []).append(item)
    if not ext_groups:
        return 0

    from datetime import datetime as _dt
    from reportlab.graphics.barcode import qr as _rl_qr
    from reportlab.graphics.shapes import Drawing as _Drawing
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle as _PStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import PageBreak, Spacer, Table, TableStyle
    from api.driver_portal import get_lan_ip
    from database.external_pickup_manager import get_or_create_pickup_token
    from ui.widgets.settings.pdf.pdf_document_service import (
        make_modern_table_style,
        rtl_row,
        rtl_widths,
        scale_widths,
        shape_line,
    )
    from ui.widgets.settings.pdf.pdf_document_service._fonts_bidi import register_pdf_fonts

    _reg_f, _bold_f = register_pdf_fonts()
    _db_ep = getattr(data_manager, "db", None) if data_manager else None
    _lan_host = get_lan_ip() or "127.0.0.1"
    appended = 0

    for fs, grp_items in ext_groups.items():
        is_jijel = fs == "JIJEL_CASINO"
        src_short = "محل جيجل كنيوة" if is_jijel else "مخزن بوشرقة"
        src_full = (
            "محل جيجل كنيوة (مدخل الكازينو)"
            if is_jijel
            else "مخزن بوشرقة (أمام مستشفى مجذوب السعيد — الطاهير)"
        )
        ext_accent = "#1D4ED8" if is_jijel else "#B45309"
        ext_bg = "#DBEAFE" if is_jijel else "#FEF3C7"

        ep_token = get_or_create_pickup_token(
            _db_ep,
            order_id=order_data.get("Order_ID"),
            order_number=str(order_data.get("Order_Number") or ""),
            exit_number=str(exit_num or ""),
            source_code=fs,
            client_name=str(client_name or ""),
            items=grp_items,
        )
        ep_url = f"http://{_lan_host}:8787/pickup?code={ep_token}"
        _qr_w = _rl_qr.QrCodeWidget(ep_url)
        _qb = _qr_w.getBounds()
        _q_sz = 2.55 * cm
        _qr_draw = _Drawing(
            _q_sz,
            _q_sz,
            transform=[
                _q_sz / max(1.0, _qb[2] - _qb[0]),
                0,
                0,
                _q_sz / max(1.0, _qb[3] - _qb[1]),
                0,
                0,
            ],
        )
        _qr_draw.add(_qr_w)

        elements.append(PageBreak())

        def _half(copy_label: str) -> List[Any]:
            blk: List[Any] = []
            _t_st = _PStyle("EpTitleO", parent=styles["body"], fontName=_bold_f, fontSize=11.5, leading=15, textColor=colors.HexColor("#0F172A"))
            _qr_cap = _PStyle("EpQrCapO", parent=styles["tbl_cell_center"], fontName=_bold_f, fontSize=6.8, leading=9, textColor=colors.HexColor("#991B1B"))
            ref_txt = f"البون: {order_data.get('Order_Number') or ''}"
            if exit_num:
                ref_txt += f"  |  الخروج: {exit_num}"
            ref_txt += f"  |  الزبون: {client_name}"
            _info_stack = [
                make_paragraph(f"وصل استلام (الزبون / السائق) — {src_short}", _t_st, bold=True, max_width_pt=metrics["avail_w"] * 0.66),
                Spacer(1, 2),
                make_paragraph(ref_txt, styles["body"], max_width_pt=metrics["avail_w"] * 0.66),
                Spacer(1, 2),
                make_paragraph(f"{copy_label}  •  {_dt.now().strftime('%Y-%m-%d %H:%M')}", styles["tbl_cell"], bold=True, max_width_pt=metrics["avail_w"] * 0.66),
            ]
            _qr_stack = [
                _qr_draw,
                make_paragraph("امسح بالهاتف للتحقق", _qr_cap, bold=True),
                make_paragraph(ep_token, _PStyle("EpTokO", parent=styles["tbl_cell_center"], fontName=_bold_f, fontSize=6.8, textColor=colors.HexColor("#0F172A"))),
            ]
            _hdr_t = Table(
                [rtl_row([_info_stack, _qr_stack], "ar")],
                colWidths=rtl_widths([metrics["avail_w"] * 0.78, metrics["avail_w"] * 0.22], "ar"),
            )
            _hdr_t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(ext_bg)),
                ("BOX", (0, 0), (-1, -1), 1.4, colors.HexColor(ext_accent)),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]))
            blk.append(_hdr_t)
            blk.append(Spacer(1, 4))
            _warn_t = Table(
                [[make_paragraph("تنبيه أمني: يُسلَّم هذا الوصل مرة واحدة فقط بعد مسح رمز QR وتأكيده عبر /pickup", _PStyle("EpWarnO", parent=styles["tbl_cell_center"], fontName=_bold_f, fontSize=8.0, leading=11, textColor=colors.HexColor("#991B1B")), bold=True, max_width_pt=metrics["avail_w"] - 12)]],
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
            _inst_t = Table(
                [[make_paragraph(f"للمستلم (الزبون / السائق): توجه إلى {src_full} واستلم هذه السلعة", styles["tbl_cell_center"], bold=True, max_width_pt=metrics["avail_w"] - 16)]],
                colWidths=[metrics["avail_w"]],
                style=TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(ext_bg)),
                    ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor(ext_accent)),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]),
            )
            blk.append(_inst_t)
            blk.append(Spacer(1, 4))

            w_ext = rtl_widths(scale_widths([8.0, 3.6, 1.5, 4.7], metrics["avail_w"]), "ar")
            t_rows = [rtl_row([
                make_paragraph("المنتج / الموديل", styles["tbl_header"], bold=True),
                make_paragraph("المرجع / الكود", styles["tbl_header_center"], bold=True),
                make_paragraph("الكمية", styles["tbl_header_center"], bold=True),
                make_paragraph("Numéro de Série", styles["tbl_header_center"], bold=True),
            ], "ar")]
            for it in grp_items:
                pn = str(it.get("product_name") or it.get("Product_Name") or "")
                cd = str(it.get("code_display") or it.get("Barcode") or it.get("Manuf_Cat_No") or "—")
                qt = int(it.get("qty_required") or it.get("Quantity_Ordered") or it.get("quantity") or 1)
                t_rows.append(rtl_row([
                    make_paragraph(pn, styles["tbl_cell"], bold=True, max_width_pt=metrics["avail_w"] * 0.42),
                    make_paragraph(cd, styles["tbl_cell_center"]),
                    make_paragraph(str(qt), styles["tbl_cell_center"], bold=True),
                    make_paragraph(shape_line("__________________"), styles["tbl_cell_center"]),
                ], "ar"))
            t_ext = Table(t_rows, colWidths=w_ext)
            t_ext.setStyle(TableStyle(make_modern_table_style(ext_accent, metrics)))
            blk.append(t_ext)
            blk.append(Spacer(1, 10))

            s_cols = rtl_widths(scale_widths([5.9, 6.0, 5.9], metrics["avail_w"]), "ar")
            s_tbl = Table([
                rtl_row([
                    make_paragraph(f"مسؤول {src_short} (المُسلّم)", styles["sign"], bold=True),
                    make_paragraph("المستلم (الزبون / السائق)", styles["sign"], bold=True),
                    make_paragraph("مسؤول محل الطاهير (المراقبة)", styles["sign"], bold=True),
                ], "ar"),
                rtl_row([
                    make_paragraph(shape_line("__________________"), styles["sign"]),
                    make_paragraph(shape_line("__________________"), styles["sign"]),
                    make_paragraph(shape_line("__________________"), styles["sign"]),
                ], "ar"),
            ], colWidths=s_cols)
            s_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 1), (-1, 1), 14)]))
            blk.append(s_tbl)
            return blk

        elements.extend(_half(f"نسخة {src_short}"))
        elements.append(Spacer(1, 12))
        elements.append(Table(
            [[make_paragraph("- - - - - - - - - -   قص هنا   - - - - - - - - - -", _PStyle("EpCutO", parent=styles["tbl_cell_center"], fontName=_bold_f, fontSize=8.0, textColor=colors.HexColor("#64748B")))]],
            colWidths=[metrics["avail_w"]],
        ))
        elements.append(Spacer(1, 12))
        elements.extend(_half("نسخة المستلم (الزبون / السائق)"))
        appended += 1
    return appended
