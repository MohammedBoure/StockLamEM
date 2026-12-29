# -*- coding: utf-8 -*-
"""A4/A5 page metrics, RTL mirroring, styles, headers, barcodes, info cards, and table styles."""

from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ._config import (
    A4, A5, HAS_REPORTLAB, Image, ImageReader, PAPER_DIMENSIONS_CM, ParagraphStyle,
    Spacer, TA_CENTER, TA_LEFT, TA_RIGHT, Table, TableStyle, cm, code128, colors,
    doc_tr, format_doc_money, has_top_banner, landscape, logger, normalize_doc_language,
    normalize_paper_size, resolve_company_info, resolve_doc_type_config,
)
from ._fonts_bidi import make_paragraph, register_pdf_fonts, shape_line

def get_pagesize(paper_size: str, landscape_mode: bool = False):
    ps = normalize_paper_size(paper_size)
    base = A5 if ps == "A5" else A4
    return landscape(base) if (HAS_REPORTLAB and landscape_mode) else base

def get_doc_metrics(paper_size: str, landscape_mode: bool = False) -> Dict[str, Any]:
    """Return consistent page dimensions, margins, scale factor, and typography for A4/A5."""
    ps = normalize_paper_size(paper_size)
    pagesize = get_pagesize(ps, landscape_mode=landscape_mode)
    page_w, page_h = float(pagesize[0]), float(pagesize[1])
    is_a5 = ps == "A5"
    scale = 0.71 if is_a5 else 1.0
    margin_cm = 0.65 if is_a5 else 0.85
    margin_pt = margin_cm * (28.3464567 if not HAS_REPORTLAB else cm)
    avail_w = max(120.0, page_w - 2.0 * margin_pt)
    return {
        "paper_size": ps,
        "pagesize": pagesize,
        "page_w": page_w,
        "page_h": page_h,
        "is_a5": is_a5,
        "scale": scale,
        "margin_cm": margin_cm,
        "margin_pt": margin_pt,
        "avail_w": avail_w,
        "title_size": 12.5 if is_a5 else 16.0,
        "subtitle_size": 8.0 if is_a5 else 10.0,
        "body_size": 7.5 if is_a5 else 9.5,
        "table_font_size": 7.0 if is_a5 else 8.8,
        "small_size": 6.5 if is_a5 else 8.0,
        "cell_pad": 3.5 if is_a5 else 6.0,
        "spacer_sm": (0.22 if is_a5 else 0.35) * (28.3464567 if not HAS_REPORTLAB else cm),
        "spacer_md": (0.32 if is_a5 else 0.5) * (28.3464567 if not HAS_REPORTLAB else cm),
    }

def scale_widths(widths: Sequence[float], target_total_pt: float) -> List[float]:
    """Proportionally scale table column widths so their sum equals `target_total_pt`."""
    total = float(sum(widths))
    if total <= 0:
        count = max(1, len(widths))
        return [target_total_pt / count] * count
    factor = target_total_pt / total
    return [float(w) * factor for w in widths]

def rtl_row(cells: Sequence[Any], doc_lang: str) -> List[Any]:
    return list(reversed(cells)) if normalize_doc_language(doc_lang) == "ar" else list(cells)

def rtl_widths(widths: Sequence[float], doc_lang: str) -> List[float]:
    return list(reversed(widths)) if normalize_doc_language(doc_lang) == "ar" else list(widths)

def make_doc_styles(doc_lang: str, metrics: Dict[str, Any], accent_hex: str = "#007572") -> Dict[str, Any]:
    """Build standard Regular/Bold ParagraphStyles aligned appropriately for LTR or RTL."""
    reg_font, bold_font = register_pdf_fonts()
    is_ar = normalize_doc_language(doc_lang) == "ar"
    align_text = TA_RIGHT if is_ar else TA_LEFT
    align_opposite = TA_LEFT if is_ar else TA_RIGHT
    accent = colors.HexColor(accent_hex)
    slate = colors.HexColor("#334155")
    muted = colors.HexColor("#64748B")
    body_sz = metrics["body_size"]
    tbl_sz = metrics["table_font_size"]

    return {
        "reg_font": reg_font,
        "bold_font": bold_font,
        "align_text": align_text,
        "align_opposite": align_opposite,
        "is_ar": is_ar,
        "title": ParagraphStyle(
            "SLDocTitle",
            fontName=bold_font,
            fontSize=metrics["title_size"],
            leading=metrics["title_size"] + 4,
            textColor=accent,
            alignment=align_text,
        ),
        "title_center": ParagraphStyle(
            "SLDocTitleCenter",
            fontName=bold_font,
            fontSize=metrics["title_size"],
            leading=metrics["title_size"] + 4,
            textColor=accent,
            alignment=TA_CENTER,
        ),
        "subtitle_center": ParagraphStyle(
            "SLDocSubCenter",
            fontName=reg_font,
            fontSize=metrics["subtitle_size"],
            leading=metrics["subtitle_size"] + 3,
            textColor=muted,
            alignment=TA_CENTER,
        ),
        "body": ParagraphStyle(
            "SLDocBody",
            fontName=reg_font,
            fontSize=body_sz,
            leading=body_sz + 3.5,
            textColor=slate,
            alignment=align_text,
        ),
        "body_opposite": ParagraphStyle(
            "SLDocBodyOpp",
            fontName=reg_font,
            fontSize=body_sz,
            leading=body_sz + 3.5,
            textColor=slate,
            alignment=align_opposite,
        ),
        "meta": ParagraphStyle(
            "SLDocMeta",
            fontName=reg_font,
            fontSize=metrics["small_size"],
            leading=metrics["small_size"] + 3,
            textColor=muted,
            alignment=align_text,
        ),
        "tbl_header": ParagraphStyle(
            "SLTblHeader",
            fontName=bold_font,
            fontSize=tbl_sz,
            leading=tbl_sz + 2.5,
            textColor=colors.white,
            alignment=align_text,
        ),
        "tbl_header_center": ParagraphStyle(
            "SLTblHeaderC",
            fontName=bold_font,
            fontSize=tbl_sz,
            leading=tbl_sz + 2.5,
            textColor=colors.white,
            alignment=TA_CENTER,
        ),
        "tbl_cell": ParagraphStyle(
            "SLTblCell",
            fontName=reg_font,
            fontSize=tbl_sz,
            leading=tbl_sz + 2.5,
            textColor=colors.HexColor("#1E293B"),
            alignment=align_text,
        ),
        "tbl_cell_center": ParagraphStyle(
            "SLTblCellC",
            fontName=reg_font,
            fontSize=tbl_sz,
            leading=tbl_sz + 2.5,
            textColor=colors.HexColor("#1E293B"),
            alignment=TA_CENTER,
        ),
        "tbl_cell_num": ParagraphStyle(
            "SLTblCellN",
            fontName=reg_font,
            fontSize=tbl_sz,
            leading=tbl_sz + 2.5,
            textColor=colors.HexColor("#1E293B"),
            alignment=TA_LEFT if is_ar else TA_RIGHT,
        ),
        "total_label": ParagraphStyle(
            "SLTotLabel",
            fontName=bold_font,
            fontSize=body_sz + 0.5,
            leading=body_sz + 3.5,
            textColor=accent,
            alignment=align_text,
        ),
        "total_value": ParagraphStyle(
            "SLTotValue",
            fontName=bold_font,
            fontSize=body_sz + 0.5,
            leading=body_sz + 3.5,
            textColor=accent,
            alignment=TA_LEFT if is_ar else TA_RIGHT,
        ),
        "sign": ParagraphStyle(
            "SLSign",
            fontName=bold_font,
            fontSize=metrics["small_size"] + 0.5,
            leading=metrics["small_size"] + 3,
            textColor=slate,
            alignment=TA_CENTER,
        ),
    }

def make_stamp_header_drawer(
    prefs: Dict[str, Any],
    metrics: Dict[str, Any],
    accent_hex: Optional[str] = None,
):
    """Build an `onFirstPage`/`onLaterPages` callback that draws optional top banner or accent strip + unified page footer."""
    settings = prefs.get("settings") or {}
    local_store = prefs.get("local_store")
    doc_lang = normalize_doc_language(prefs.get("doc_lang"))
    company_name = str((prefs.get("company") or {}).get("name") or "").strip()
    bar_hex = accent_hex or prefs.get("theme_color") or "#007572"
    banner_placement = str(settings.get("banner_placement") or "header_opposite").strip().lower()
    page_w = metrics["page_w"]
    page_h = metrics["page_h"]
    margin_pt = float(metrics.get("margin_pt", 28.0))
    scale_x = page_w / (21.0 * cm) if HAS_REPORTLAB else 1.0
    scale_y = metrics["scale"]
    printed_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    def _draw_chrome(canvas, doc):
        if not HAS_REPORTLAB:
            return
        cw, ch = getattr(canvas, "_pagesize", (page_w, page_h))
        cw = float(cw or page_w)
        ch = float(ch or page_h)
        canvas.saveState()

        # 1. Top Banner (only when placement == 'top') or Sleek Accent Bar
        img_bytes = (
            local_store.load_banner_bytes(settings)
            if (local_store is not None and banner_placement == "top")
            else None
        )
        drew_banner = False
        if isinstance(img_bytes, (bytes, bytearray)) and img_bytes:
            try:
                import io

                img_x = float(settings.get("banner_img_x_cm", 0.0) or 0.0) * cm * scale_x
                img_w = float(settings.get("banner_img_w_cm", 21.0) or 21.0) * cm * scale_x
                img_h = float(settings.get("banner_img_h_cm", 4.8) or 4.8) * cm * scale_y
                img_y = ch - img_h - (float(settings.get("banner_img_y_cm", 0.0) or 0.0) * cm * scale_y)
                canvas.drawImage(
                    ImageReader(io.BytesIO(img_bytes)),
                    img_x,
                    img_y,
                    width=img_w,
                    height=img_h,
                    mask="auto",
                    preserveAspectRatio=True,
                    anchor="n",
                )
                drew_banner = True
            except Exception as exc:
                logger.warning("Failed to draw PDF banner: %s", exc)

        if not drew_banner:
            try:
                canvas.setFillColor(colors.HexColor(bar_hex))
                canvas.rect(0, ch - 3.0, cw, 3.0, stroke=0, fill=1)
            except Exception:
                pass

        # 2. Subtle Page Footer (hairline + company/date + page number mirrored for RTL)
        try:
            reg_font, _ = register_pdf_fonts()
            font_sz = 6.5 if metrics.get("is_a5") else 7.5
            y_txt = max(9.0, margin_pt * 0.42)
            line_y = y_txt + font_sz + 3.0

            canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
            canvas.setLineWidth(0.5)
            canvas.line(margin_pt, line_y, cw - margin_pt, line_y)

            page_num = getattr(doc, "page", 1) or 1
            page_txt = doc_tr("pdf_docs.page_num", doc_lang, default=f"Page {page_num}", page=page_num)
            meta_txt = f"{company_name}  •  {printed_at}" if company_name else printed_at

            if doc_lang == "ar":
                left_vis = shape_line(page_txt)
                right_vis = shape_line(meta_txt)
            else:
                left_vis = shape_line(meta_txt)
                right_vis = shape_line(page_txt)

            canvas.setFont(reg_font, font_sz)
            canvas.setFillColor(colors.HexColor("#64748B"))
            canvas.drawString(margin_pt, y_txt, left_vis)
            canvas.drawRightString(cw - margin_pt, y_txt, right_vis)
        except Exception as exc:
            logger.debug("Failed to draw PDF page footer: %s", exc)

        canvas.restoreState()

    return _draw_chrome

def sanitize_barcode_value(value: Any) -> str:
    """Normalize any document reference into a clean printable-ASCII Code128 value."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    ascii_only = "".join(ch if 32 <= ord(ch) <= 126 else " " for ch in raw)
    collapsed = re.sub(r"\s+", "-", ascii_only).strip("-")
    return collapsed[:40]

def make_barcode_block(
    code_value: Any,
    max_width_pt: float,
    metrics: Dict[str, Any],
    styles: Dict[str, Any],
    caption: Optional[str] = None,
    accent_hex: str = "#007572",
    show_caption: bool = False,
) -> Optional[Any]:
    """Build a centered, auto-scaled vector Code128 barcode card safe for A4 and A5."""
    if not HAS_REPORTLAB:
        return None
    clean_code = sanitize_barcode_value(code_value)
    if not clean_code:
        return None

    is_a5 = bool(metrics.get("is_a5"))
    bar_h = 24.0 if is_a5 else 32.0
    inner_w = max(60.0, float(max_width_pt) - 8.0)

    try:
        probe = code128.Code128(clean_code, barHeight=bar_h, barWidth=1.0, quiet=True, lquiet=4, rquiet=4)
        nat_w = max(1.0, float(getattr(probe, "width", 100.0) or 100.0))
        max_bw = 0.85 if is_a5 else 1.15
        scaled_bw = max(0.45, min(max_bw, (inner_w / nat_w) * 0.96))
        bc_flow = code128.Code128(clean_code, barHeight=bar_h, barWidth=scaled_bw, quiet=True, lquiet=4, rquiet=4)
        bc_flow.hAlign = "CENTER"
    except Exception as exc:
        logger.warning("Failed to build Code128 barcode for '%s': %s", clean_code, exc)
        return None

    card_w = min(float(max_width_pt), max(96.0, float(getattr(bc_flow, "width", inner_w)) + 12.0))
    rows: List[List[Any]] = [[bc_flow]]
    style_cmds: List[Any] = [
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
        ("LINEABOVE", (0, 0), (-1, 0), 1.5, colors.HexColor(accent_hex)),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, 0), 4),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 4 if not show_caption else 1),
    ]

    if show_caption:
        caption_text = str(caption if caption is not None else clean_code).strip()
        if caption_text:
            cap_style = ParagraphStyle(
                "SLBarcodeCaption",
                fontName=styles["bold_font"],
                fontSize=max(6.5, float(metrics.get("small_size", 8.0)) - 0.3),
                leading=max(8.0, float(metrics.get("small_size", 8.0)) + 1.5),
                textColor=colors.HexColor("#0F172A"),
                alignment=TA_CENTER,
            )
            cap_para = make_paragraph(caption_text, cap_style, max_width_pt=inner_w, bold=True)
            rows.append([cap_para])
            style_cmds.extend([
                ("TOPPADDING", (0, 1), (-1, 1), 1),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 3),
            ])

    tbl = Table(rows, colWidths=[card_w], hAlign="CENTER")
    tbl.setStyle(TableStyle(style_cmds))
    return tbl

def _resolve_optional_logo_path(data_manager: Any) -> Optional[str]:
    try:
        cs = getattr(data_manager, "company_settings", None)
        if cs is not None and hasattr(cs, "get_logo_path"):
            p = cs.get_logo_path()
            if isinstance(p, (str, os.PathLike)) and os.path.isfile(p):
                return str(p)
    except Exception:
        pass
    try:
        from branding import get_logo_path

        p = get_logo_path()
        if isinstance(p, (str, os.PathLike)) and os.path.isfile(p):
            return str(p)
    except Exception:
        pass
    return None

def build_document_header(
    doc_title: str,
    doc_ref: str,
    doc_date: str,
    barcode_value: Any,
    prefs: Dict[str, Any],
    metrics: Dict[str, Any],
    styles: Dict[str, Any],
    accent_hex: Optional[str] = None,
    subtitle: Optional[str] = None,
    extra_meta_lines: Optional[List[Tuple[str, bool]]] = None,
    data_manager: Any = None,
    avail_w_override: Optional[float] = None,
    type_badge: Optional[str] = None,
    badge_font_size: Optional[float] = None,
    title_font_size: Optional[float] = None,
    show_barcode: bool = True,
    show_barcode_text: bool = False,
    company_phone_slots: Optional[List[int]] = None,
) -> Any:
    """Build a full-width 2-column document header with large type badge & Code128 barcode, mirrored for RTL."""
    if not HAS_REPORTLAB:
        return None

    doc_lang = normalize_doc_language(prefs.get("doc_lang"))
    is_ar = doc_lang == "ar"
    is_a5 = bool(metrics.get("is_a5"))
    use_accent = accent_hex or prefs.get("theme_color") or "#007572"
    avail_w = float(avail_w_override if avail_w_override is not None else metrics["avail_w"])
    pad = 4.0 if is_a5 else 5.5

    w_left_col = avail_w * 0.48
    w_right_col = avail_w * 0.52
    inner_company_w = max(60.0, w_left_col - 2 * pad)
    inner_doc_w = max(60.0, w_right_col - 2 * pad)

    # 1. Company Identity Column (with uploaded header image opposite bon title, or compact logo fallback)
    company = prefs.get("company") or {}
    settings = prefs.get("settings") or {}
    banner_placement = str(settings.get("banner_placement") or "header_opposite").strip().lower()
    local_store = prefs.get("local_store")
    raw_banner = local_store.load_banner_bytes(settings) if local_store else None
    has_banner = isinstance(raw_banner, (bytes, bytearray)) and bool(raw_banner)
    company_flow: List[Any] = []

    if has_banner and banner_placement != "top":
        try:
            import io

            img_buf = io.BytesIO(bytes(raw_banner))
            ir = ImageReader(img_buf)
            iw, ih = ir.getSize()
            if iw > 0 and ih > 0:
                img_scale = float(metrics.get("scale", 1.0))
                req_w_cm = float(settings.get("banner_img_w_cm") or 4.5)
                req_h_cm = float(settings.get("banner_img_h_cm") or 2.2)
                max_w_pt = min(inner_company_w, max(24.0, req_w_cm * cm * img_scale))
                max_h_pt = min(72.0 if not is_a5 else 54.0, max(18.0, req_h_cm * cm * img_scale))
                fit_scale = min(max_w_pt / float(iw), max_h_pt / float(ih))
                draw_w = max(14.0, float(iw) * fit_scale)
                draw_h = max(14.0, float(ih) * fit_scale)
                img_buf.seek(0)
                img_flow = Image(img_buf, width=draw_w, height=draw_h)
                img_flow.hAlign = "RIGHT" if is_ar else "LEFT"
                company_flow.append(img_flow)
                company_flow.append(Spacer(1, 4.0))
        except Exception as exc:
            logger.warning("Failed to embed header opposite image: %s", exc)
    elif not has_banner:
        logo_path = _resolve_optional_logo_path(data_manager)
        if logo_path:
            try:
                ir = ImageReader(logo_path)
                iw, ih = ir.getSize()
                if iw > 0 and ih > 0:
                    max_h = 24.0 if is_a5 else 32.0
                    max_w = inner_company_w * 0.38
                    sc = min(max_h / float(ih), max_w / float(iw))
                    img_flow = Image(logo_path, width=float(iw) * sc, height=float(ih) * sc)
                    img_flow.hAlign = "RIGHT" if is_ar else "LEFT"
                    company_flow.append(img_flow)
                    company_flow.append(Spacer(1, 3.0))
            except Exception:
                pass

    comp_name_style = ParagraphStyle(
        "SLHeaderCompany",
        fontName=styles["bold_font"],
        fontSize=float(metrics.get("body_size", 9.5)) + (1.2 if is_a5 else 2.0),
        leading=float(metrics.get("body_size", 9.5)) + 4.5,
        textColor=colors.HexColor("#0F172A"),
        alignment=styles["align_text"],
    )
    comp_meta_style = ParagraphStyle(
        "SLHeaderCompanyMeta",
        fontName=styles["reg_font"],
        fontSize=float(metrics.get("small_size", 8.0)),
        leading=float(metrics.get("small_size", 8.0)) + 2.8,
        textColor=colors.HexColor("#475569"),
        alignment=styles["align_text"],
    )

    if company.get("name"):
        company_flow.append(make_paragraph(company["name"], comp_name_style, max_width_pt=inner_company_w, bold=True))
    if company.get("address"):
        company_flow.append(make_paragraph(company["address"], comp_meta_style, max_width_pt=inner_company_w))
    phones_by_slot = company.get("phones_by_slot") or {}
    if company_phone_slots is not None and phones_by_slot:
        active_phones = [phones_by_slot[int(s)] for s in company_phone_slots if int(s) in phones_by_slot]
    else:
        active_phones = list(company.get("phones") or ([company["phone"]] if company.get("phone") else []))

    contact_parts = []
    if active_phones:
        contact_parts.append(f"{doc_tr('pdf_docs.tel', doc_lang)} {' / '.join(active_phones)}")
    if company.get("email"):
        contact_parts.append(f"{doc_tr('pdf_docs.email', doc_lang)} {company['email']}")
    if contact_parts:
        company_flow.append(make_paragraph("  |  ".join(contact_parts), comp_meta_style, max_width_pt=inner_company_w))

    id_parts = []
    if company.get("nic"):
        id_parts.append(f"NIC: {company['nic']}")
    if company.get("nif"):
        id_parts.append(f"NIF: {company['nif']}")
    if company.get("rc"):
        id_parts.append(f"RC: {company['rc']}")
    if id_parts:
        company_flow.append(make_paragraph("  |  ".join(id_parts), comp_meta_style, max_width_pt=inner_company_w))
    if extra_meta_lines:
        company_flow.append(Spacer(1, 3.0))
        for line_txt, is_b in extra_meta_lines:
            if line_txt:
                company_flow.append(make_paragraph(line_txt, comp_meta_style, max_width_pt=inner_company_w, bold=is_b))

    # 2. Document Identity + Big Type Badge + Vector Barcode Column
    doc_flow: List[Any] = []
    base_title_sz = float(title_font_size or (float(metrics.get("title_size", 14.0)) - (1.5 if is_a5 else 2.5)))
    eff_title_sz = max(7.0, base_title_sz * (0.82 if is_a5 else 1.0))
    badge_style = ParagraphStyle(
        "SLHeaderDocBadge",
        fontName=styles["bold_font"],
        fontSize=eff_title_sz,
        leading=eff_title_sz + 3.0,
        textColor=colors.white,
        alignment=TA_CENTER,
    )
    clean_badge = str(type_badge or "").strip().upper()
    if clean_badge:
        base_badge_sz = float(badge_font_size or 23.0)
        eff_badge_sz = max(10.0, base_badge_sz * (0.75 if is_a5 else 1.0))
        code_badge_style = ParagraphStyle(
            "SLHeaderTypeCode",
            fontName=styles["bold_font"],
            fontSize=eff_badge_sz,
            leading=eff_badge_sz + 3.0,
            textColor=colors.HexColor(use_accent),
            alignment=TA_CENTER,
        )
        est_badge_w = (len(clean_badge) * eff_badge_sz * 0.72) + 18.0
        code_w = min(inner_doc_w * 0.48, max(44.0, inner_doc_w * 0.28, est_badge_w))
        title_w = max(50.0, inner_doc_w - code_w)
        code_cell = make_paragraph(clean_badge, code_badge_style, max_width_pt=code_w - 6.0, bold=True)
        title_cell = make_paragraph(doc_title, badge_style, max_width_pt=title_w - 10.0, bold=True)
        banner_cells = rtl_row([title_cell, code_cell], doc_lang)
        banner_widths = rtl_widths([title_w, code_w], doc_lang)
        badge_tbl = Table([banner_cells], colWidths=banner_widths)
        if is_ar:
            code_col_idx, title_col_idx = 0, 1
        else:
            title_col_idx, code_col_idx = 0, 1
        badge_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (title_col_idx, 0), (title_col_idx, 0), colors.HexColor(use_accent)),
                    ("BACKGROUND", (code_col_idx, 0), (code_col_idx, 0), colors.HexColor("#F8FAFC")),
                    ("BOX", (0, 0), (-1, -1), 1.2, colors.HexColor(use_accent)),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 4.0 if is_a5 else 6.0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4.0 if is_a5 else 6.0),
                ]
            )
        )
    else:
        badge_tbl = Table(
            [[make_paragraph(doc_title, badge_style, max_width_pt=max(40.0, inner_doc_w - 10.0), bold=True)]],
            colWidths=[inner_doc_w],
        )
        badge_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(use_accent)),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5 if is_a5 else 5.0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5 if is_a5 else 5.0),
                ]
            )
        )
    doc_flow.append(badge_tbl)
    doc_flow.append(Spacer(1, 4.0))

    doc_meta_style = ParagraphStyle(
        "SLHeaderDocMeta",
        fontName=styles["reg_font"],
        fontSize=float(metrics.get("small_size", 8.0)) + 0.5,
        leading=float(metrics.get("small_size", 8.0)) + 3.0,
        textColor=colors.HexColor("#1E293B"),
        alignment=TA_CENTER,
    )
    if subtitle:
        doc_flow.append(make_paragraph(subtitle, doc_meta_style, max_width_pt=inner_doc_w))
    if doc_ref:
        doc_flow.append(make_paragraph(doc_ref, doc_meta_style, max_width_pt=inner_doc_w, bold=True))
    if doc_date:
        doc_flow.append(make_paragraph(doc_date, doc_meta_style, max_width_pt=inner_doc_w))

    bc_block = (
        make_barcode_block(
            barcode_value,
            max_width_pt=inner_doc_w,
            metrics=metrics,
            styles=styles,
            accent_hex=use_accent,
            show_caption=show_barcode_text,
        )
        if show_barcode
        else None
    )
    if bc_block is not None:
        doc_flow.append(Spacer(1, 4.0))
        doc_flow.append(bc_block)

    row = rtl_row([company_flow, doc_flow], doc_lang)
    col_widths = rtl_widths([w_left_col, w_right_col], doc_lang)

    hdr_tbl = Table([row], colWidths=col_widths)
    hdr_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#E2E8F0")),
                ("LINEABOVE", (0, 0), (-1, 0), 2.5, colors.HexColor(use_accent)),
                ("LEFTPADDING", (0, 0), (-1, -1), pad),
                ("RIGHTPADDING", (0, 0), (-1, -1), pad),
                ("TOPPADDING", (0, 0), (-1, -1), pad),
                ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
            ]
        )
    )
    return hdr_tbl

def build_info_card(
    rows_raw: List[List[Any]],
    col_weights: Sequence[float],
    doc_lang: str,
    metrics: Dict[str, Any],
    accent_hex: str = "#007572",
    bg_hex: str = "#F8FAFC",
    border_hex: str = "#E2E8F0",
    avail_w_override: Optional[float] = None,
) -> Any:
    """Build a uniform tinted metadata info card with a mirrored RTL/LTR accent edge."""
    avail_w = float(avail_w_override if avail_w_override is not None else metrics["avail_w"])
    col_w = rtl_widths(scale_widths(col_weights, avail_w), doc_lang)
    pad = float(metrics.get("cell_pad", 5.0))
    is_ar = normalize_doc_language(doc_lang) == "ar"

    tbl = Table([rtl_row(r, doc_lang) for r in rows_raw], colWidths=col_w)
    edge_cmd = ("LINERIGHT", (-1, 0), (-1, -1), 2.2, colors.HexColor(accent_hex)) if is_ar else (
        "LINELEFT", (0, 0), (0, -1), 2.2, colors.HexColor(accent_hex)
    )
    tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg_hex)),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor(border_hex)),
                ("LINEBELOW", (0, 0), (-1, -2), 0.35, colors.HexColor("#E2E8F0")),
                edge_cmd,
                ("LEFTPADDING", (0, 0), (-1, -1), pad + 1.5),
                ("RIGHTPADDING", (0, 0), (-1, -1), pad + 1.5),
                ("TOPPADDING", (0, 0), (-1, -1), pad * 0.75),
                ("BOTTOMPADDING", (0, 0), (-1, -1), pad * 0.75),
            ]
        )
    )
    return tbl

def make_modern_table_style(
    accent_hex: str,
    metrics: Dict[str, Any],
    header_dark: bool = False,
    has_total_row: bool = False,
    compact_pad: bool = False,
) -> List[Tuple[Any, ...]]:
    """Return a clean, cohesive ReportLab TableStyle matching StockLam's desktop theme."""
    pad = float(metrics.get("cell_pad", 5.0))
    if compact_pad:
        pad = max(2.0, pad * 0.55)
    hdr_bg = colors.HexColor("#0F172A" if header_dark else (accent_hex or "#007572"))
    row_end = -2 if has_total_row else -1

    cmds: List[Tuple[Any, ...]] = [
        ("BACKGROUND", (0, 0), (-1, 0), hdr_bg),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#CBD5E1")),
        ("LINEBELOW", (0, 0), (-1, 0), 1.0, hdr_bg),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, colors.HexColor("#E2E8F0")),
        ("LINEBEFORE", (1, 1), (-1, -1), 0.3, colors.HexColor("#F1F5F9")),
        ("ROWBACKGROUNDS", (0, 1), (-1, row_end), [colors.white, colors.HexColor("#F8FAFC")]),
        ("LEFTPADDING", (0, 0), (-1, -1), pad),
        ("RIGHTPADDING", (0, 0), (-1, -1), pad),
        ("TOPPADDING", (0, 0), (-1, -1), pad * 0.85),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad * 0.85),
    ]
    if has_total_row:
        cmds.extend([
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E6F4F1")),
            ("LINEABOVE", (0, -1), (-1, -1), 1.0, colors.HexColor(accent_hex or "#007572")),
        ])
    return cmds
