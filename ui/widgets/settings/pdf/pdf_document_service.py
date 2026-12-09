# -*- coding: utf-8 -*-
"""
Unified PDF Document & Bon Engine for StockLam.

Provides a single source of truth for ALL exported/printed PDF documents:
- Independent document paper size (`A4` or `A5`) and document print language (`fr` or `ar`),
  stored in LocalSettingsStore (`pdf.json`) completely decoupled from UI language.
- Reliable Unicode TTF font registration (`Arial` / `Tahoma` / bundled fallbacks) with full
  Arabic Presentation Forms support (no tofu glyphs) alongside French accents.
- Logical line wrapping BEFORE `arabic_reshaper` + `python-bidi` `get_display`, so multi-line
  Arabic/mixed paragraphs wrap top-to-bottom cleanly and numbers/codes (`FAC-C-260010`) stay intact.
- Proportional A4 / A5 layout metrics, RTL table column mirroring, and bilingual `pdf_docs.*` lookup.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as _xml_escape

from i18n.translator import _deep_merge, _lookup_key, _read_locale_json
from ui.formatting import format_money
from ui.widgets.settings.local_settings import get_local_settings_store

logger = logging.getLogger("StockLam.PDFService")

DEFAULT_PAPER_SIZE = "A4"
DEFAULT_DOC_LANGUAGE = "fr"
SUPPORTED_PAPER_SIZES = ("A4", "A5")
SUPPORTED_DOC_LANGUAGES = ("fr", "ar")

PAPER_DIMENSIONS_CM: Dict[str, Tuple[float, float]] = {
    "A4": (21.0, 29.7),
    "A5": (14.8, 21.0),
}

try:
    import arabic_reshaper
    from bidi.algorithm import get_display

    HAS_ARABIC_BIDI = True
except Exception:
    arabic_reshaper = None
    get_display = None
    HAS_ARABIC_BIDI = False

try:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4, A5, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph

    HAS_REPORTLAB = True
except Exception:
    HAS_REPORTLAB = False
    A4 = (595.27559, 841.88976)
    A5 = (419.52756, 595.27559)


_FONT_PAIR_CACHE: Optional[Tuple[str, str]] = None
_LOCALE_CACHE: Dict[str, Dict[str, Any]] = {}


def normalize_paper_size(value: Any) -> str:
    raw = str(value or DEFAULT_PAPER_SIZE).strip().upper()
    return "A5" if raw == "A5" else "A4"


def normalize_doc_language(value: Any) -> str:
    raw = str(value or DEFAULT_DOC_LANGUAGE).strip().lower()
    return "ar" if raw == "ar" else "fr"


def _has_arabic(text: str) -> bool:
    for ch in text:
        cp = ord(ch)
        if (
            0x0600 <= cp <= 0x06FF
            or 0x0750 <= cp <= 0x077F
            or 0x08A0 <= cp <= 0x08FF
            or 0xFB50 <= cp <= 0xFDFF
            or 0xFE70 <= cp <= 0xFEFF
        ):
            return True
    return False


def _candidate_font_pairs() -> List[Tuple[str, Optional[str]]]:
    """Return ordered `(regular_path, bold_path)` TTF candidates supporting Arabic Presentation Forms."""
    proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
    assets_fonts = os.path.join(proj_root, "assets", "fonts")
    win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    candidates: List[Tuple[str, Optional[str]]] = [
        (os.path.join(assets_fonts, "arial.ttf"), os.path.join(assets_fonts, "arialbd.ttf")),
        (os.path.join(assets_fonts, "tahoma.ttf"), os.path.join(assets_fonts, "tahomabd.ttf")),
        (os.path.join(win_fonts, "arial.ttf"), os.path.join(win_fonts, "arialbd.ttf")),
        (os.path.join(win_fonts, "tahoma.ttf"), os.path.join(win_fonts, "tahomabd.ttf")),
        (os.path.join(win_fonts, "DejaVuSans.ttf"), os.path.join(win_fonts, "DejaVuSans-Bold.ttf")),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        (os.path.join(assets_fonts, "Cairo.ttf"), os.path.join(assets_fonts, "Cairo.ttf")),
    ]
    return candidates


def register_pdf_fonts() -> Tuple[str, str]:
    """Register Unicode Arabic+French Regular & Bold TTF fonts once and return `(regular, bold)`."""
    global _FONT_PAIR_CACHE
    if _FONT_PAIR_CACHE is not None:
        return _FONT_PAIR_CACHE
    if not HAS_REPORTLAB:
        return ("Helvetica", "Helvetica-Bold")

    reg_name = "SLPdfFont"
    bold_name = "SLPdfFontBold"
    registered = set(pdfmetrics.getRegisteredFontNames())
    if reg_name in registered and bold_name in registered:
        _FONT_PAIR_CACHE = (reg_name, bold_name)
        return _FONT_PAIR_CACHE

    for reg_path, bold_path in _candidate_font_pairs():
        if reg_path and os.path.isfile(reg_path):
            try:
                if reg_name not in registered:
                    pdfmetrics.registerFont(TTFont(reg_name, reg_path))
                b_file = bold_path if (bold_path and os.path.isfile(bold_path)) else reg_path
                if bold_name not in registered:
                    pdfmetrics.registerFont(TTFont(bold_name, b_file))
                try:
                    pdfmetrics.registerFontFamily(
                        reg_name,
                        normal=reg_name,
                        bold=bold_name,
                        italic=reg_name,
                        boldItalic=bold_name,
                    )
                except Exception:
                    pass
                _FONT_PAIR_CACHE = (reg_name, bold_name)
                return _FONT_PAIR_CACHE
            except Exception as exc:
                logger.warning("Failed to register TTF font %s: %s", reg_path, exc)

    _FONT_PAIR_CACHE = ("Helvetica", "Helvetica-Bold")
    return _FONT_PAIR_CACHE


def shape_line(text: Any) -> str:
    """Shape a single plain line cleanly for ReportLab Arabic + BiDi display."""
    s = "" if text is None else str(text)
    if not s:
        return ""
    s_clean = s.replace("\u2066", "").replace("\u2069", "")
    if HAS_ARABIC_BIDI and _has_arabic(s_clean):
        try:
            import re
            # Preserve thousands-grouped numbers (e.g. "120 582,42") as atomic BiDi runs
            s_norm = re.sub(r"(?<=\d) (?=\d)", "\xa0", s_clean)
            return get_display(arabic_reshaper.reshape(s_norm))
        except Exception:
            return s_clean
    return s_clean


def _wrap_logical_line(line: str, max_width_pt: float, font_name: str, font_size: float) -> List[str]:
    """Word-wrap logical text into lines fitting `max_width_pt` BEFORE BiDi visual reordering."""
    if not line or max_width_pt <= 0 or not HAS_REPORTLAB:
        return [line]
    words = line.split(" ")
    wrapped: List[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip() if cur else w
        cand_vis = shape_line(cand)
        try:
            width = pdfmetrics.stringWidth(cand_vis, font_name, font_size)
        except Exception:
            width = len(cand_vis) * font_size * 0.55
        if cur and width > max_width_pt:
            wrapped.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        wrapped.append(cur)
    return wrapped or [""]


def shape_paragraph_html(
    text: Any,
    max_width_pt: Optional[float] = None,
    font_name: Optional[str] = None,
    font_size: float = 9.5,
) -> str:
    """Convert logical text (possibly multi-line and mixed Arabic/French) into safe ReportLab XML."""
    s = "" if text is None else str(text)
    if not s:
        return ""
    reg_font, _ = register_pdf_fonts()
    f_name = font_name or reg_font
    logical_lines = s.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out_lines: List[str] = []
    for raw_line in logical_lines:
        if max_width_pt and max_width_pt > 0:
            segments = _wrap_logical_line(raw_line, max_width_pt, f_name, font_size)
        else:
            segments = [raw_line]
        for seg in segments:
            out_lines.append(_xml_escape(shape_line(seg)))
    return "<br/>".join(out_lines)


def make_paragraph(
    text: Any,
    style: Any,
    max_width_pt: Optional[float] = None,
    bold: bool = False,
) -> Paragraph:
    """Build a ReportLab Paragraph with Arabic shaping, wrapping, and bold font selection (no broken BiDi tags)."""
    reg_font, bold_font = register_pdf_fonts()
    use_style = style
    if bold and getattr(style, "fontName", "") != bold_font:
        use_style = ParagraphStyle(
            f"{getattr(style, 'name', 'P')}__B",
            parent=style,
            fontName=bold_font,
        )
    html = shape_paragraph_html(
        text,
        max_width_pt=max_width_pt,
        font_name=getattr(use_style, "fontName", reg_font),
        font_size=float(getattr(use_style, "fontSize", 9.5) or 9.5),
    )
    return Paragraph(html, use_style)


def make_paragraphs_block(
    lines: Sequence[Tuple[str, bool]],
    style: Any,
    max_width_pt: Optional[float] = None,
) -> List[Paragraph]:
    """Build a compact vertical stack of Paragraphs from `(text, is_bold)` tuples."""
    return [make_paragraph(txt, style, max_width_pt=max_width_pt, bold=is_b) for txt, is_b in lines if txt]


def _get_doc_locale(doc_lang: str) -> Dict[str, Any]:
    code = normalize_doc_language(doc_lang)
    if code not in _LOCALE_CACHE:
        base = _read_locale_json("fr")
        if code == "fr":
            _LOCALE_CACHE[code] = base
        else:
            overlay = _read_locale_json(code)
            _LOCALE_CACHE[code] = _deep_merge(base, overlay)
    return _LOCALE_CACHE[code]


def doc_tr(key: str, doc_lang: str = DEFAULT_DOC_LANGUAGE, default: Optional[str] = None, **kwargs: Any) -> str:
    """Translate a dotted key strictly in `doc_lang` ('fr' or 'ar'), independent of UI language."""
    tree = _get_doc_locale(doc_lang)
    text = _lookup_key(tree, key)
    if text is None and normalize_doc_language(doc_lang) != "fr":
        text = _lookup_key(_get_doc_locale("fr"), key)
    if text is None:
        text = default if default is not None else key
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text


def currency_unit(doc_lang: str) -> str:
    return doc_tr("pdf_docs.currency", doc_lang, default=("دج" if normalize_doc_language(doc_lang) == "ar" else "DA"))


def format_doc_money(value: Any, doc_lang: str, include_currency: bool = True) -> str:
    core = format_money(value)
    if not include_currency:
        return core
    return f"{core} {currency_unit(doc_lang)}"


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
    margin_cm = 0.9 if is_a5 else 1.5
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


def resolve_company_info(data_manager: Any, settings: Dict[str, Any], doc_lang: str) -> Dict[str, str]:
    """Resolve store/company identity consistently across company_settings & general settings."""
    info = {
        "name": doc_tr("pdf_docs.default_company", doc_lang),
        "address": "",
        "phone": "",
        "email": "",
    }
    if isinstance(settings, dict):
        info["name"] = settings.get("lab_name") or settings.get("company_name") or info["name"]
        info["address"] = settings.get("lab_address") or info["address"]
        info["phone"] = settings.get("lab_phone") or info["phone"]
        info["email"] = settings.get("lab_email") or info["email"]
    if data_manager and hasattr(data_manager, "company_settings") and data_manager.company_settings is not None:
        try:
            st = data_manager.company_settings.get_settings() or {}
            if isinstance(st, dict):
                info["name"] = (
                    st.get("Company_Name")
                    or st.get("lab_name")
                    or st.get("company_name")
                    or info["name"]
                )
                info["address"] = st.get("Address") or st.get("lab_address") or st.get("address") or info["address"]
                info["phone"] = st.get("Phone") or st.get("lab_phone") or st.get("phone") or info["phone"]
                info["email"] = st.get("Email") or st.get("lab_email") or st.get("email") or info["email"]
        except Exception:
            pass
    return info


def resolve_pdf_preferences(
    data_manager: Any = None,
    paper_override: Optional[str] = None,
    lang_override: Optional[str] = None,
    current_user: Any = None,
) -> Dict[str, Any]:
    """
    Resolve active PDF settings strictly separating `document_language` from app UI language.

    `document_paper_size` ('A4' | 'A5') and `document_language` ('fr' | 'ar') are loaded from
    `LocalSettingsStore.load_pdf()` (user's `pdf.json`), optionally merged with non-language
    general fields (e.g., lab identity) without ever leaking `general.language` into PDFs.
    """
    local_store = get_local_settings_store(data_manager, current_user=current_user)
    general_cfg = local_store.load_general() or {}
    pdf_cfg = local_store.load_pdf() or {}

    merged = dict(general_cfg)
    merged.pop("language", None)  # Keep UI language strictly isolated from document print language
    merged.update(pdf_cfg)

    paper_size = normalize_paper_size(paper_override or pdf_cfg.get("document_paper_size") or DEFAULT_PAPER_SIZE)
    doc_lang = normalize_doc_language(lang_override or pdf_cfg.get("document_language") or DEFAULT_DOC_LANGUAGE)

    return {
        "paper_size": paper_size,
        "doc_lang": doc_lang,
        "theme_color": str(merged.get("theme_color") or "#007572"),
        "settings": merged,
        "pdf_settings": pdf_cfg,
        "local_store": local_store,
        "company": resolve_company_info(data_manager, merged, doc_lang),
    }


def make_stamp_header_drawer(prefs: Dict[str, Any], metrics: Dict[str, Any]):
    """Build an `onFirstPage`/`onLaterPages` callback that draws optional configured banner scaled for A4/A5."""
    settings = prefs.get("settings") or {}
    local_store = prefs.get("local_store")
    page_w = metrics["page_w"]
    page_h = metrics["page_h"]
    scale_x = page_w / (21.0 * cm) if HAS_REPORTLAB else 1.0
    scale_y = metrics["scale"]

    def _draw_banner(canvas, _doc):
        if not HAS_REPORTLAB or local_store is None:
            return
        img_bytes = local_store.load_banner_bytes(settings)
        if not img_bytes:
            return
        try:
            import io
            from reportlab.lib.utils import ImageReader

            img_x = float(settings.get("banner_img_x_cm", 0.0) or 0.0) * cm * scale_x
            img_w = float(settings.get("banner_img_w_cm", 21.0) or 21.0) * cm * scale_x
            img_h = float(settings.get("banner_img_h_cm", 4.8) or 4.8) * cm * scale_y
            img_y = page_h - img_h - (float(settings.get("banner_img_y_cm", 0.0) or 0.0) * cm * scale_y)
            canvas.saveState()
            canvas.drawImage(ImageReader(io.BytesIO(img_bytes)), img_x, img_y, width=img_w, height=img_h, mask="auto")
            canvas.restoreState()
        except Exception as exc:
            logger.warning("Failed to draw PDF banner: %s", exc)

    return _draw_banner
