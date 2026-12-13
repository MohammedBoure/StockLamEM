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
import re
from datetime import datetime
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

PDF_DOC_TYPE_SPECS: Dict[str, Dict[str, Any]] = {
    "BON_C": {"badge": "PC", "title_key": "pdf_docs.bon_c", "accent": "#0F766E"},
    "BON_LIVRAISON": {"badge": "PL", "title_key": "pdf_docs.bon_livraison", "accent": "#B45309"},
    "BON_CREDIT": {"badge": "CR", "title_key": "pdf_docs.bon_credit", "accent": "#1D4ED8"},
    "BON_VERSEMENT": {"badge": "VER", "title_key": "pdf_docs.bon_versement", "accent": "#0369A1"},
    "BON_SORTIE": {"badge": "BS", "title_key": "pdf_docs.bon_sortie", "accent": "#007572"},
    "BON_ROUGE": {"badge": "BRG", "title_key": "pdf_docs.bon_rouge", "accent": "#B91C1C"},
    "SAV": {"badge": "SAV", "title_key": "pdf_docs.bon_sav", "accent": "#7C3AED"},
}


def default_doc_type_config(doc_type_key: str) -> Dict[str, Any]:
    key = str(doc_type_key or "BON_C").strip().upper()
    spec = PDF_DOC_TYPE_SPECS.get(key, PDF_DOC_TYPE_SPECS["BON_C"])
    return {
        "title": "",
        "title_font_size": 12,
        "badge_code": spec["badge"],
        "badge_font_size": 23,
        "reste_font_size": 21,
        "accent_color": spec["accent"],
        "paper_size": "",
        "doc_language": "",
        "show_barcode": True,
        "show_barcode_text": False,
        "show_client_phone": False,
        "show_delivery_address": True,
        "show_reste_prominent": True,
        "show_store_stamp": True,
        "show_client_signature": False,
        "store_sign_label": "",
        "company_phone_slots": [1, 2, 3, 4],
    }


def resolve_doc_type_config(prefs: Dict[str, Any], doc_type_key: str) -> Dict[str, Any]:
    """Return merged per-document-type PDF configuration with safe defaults."""
    key = str(doc_type_key or "BON_C").strip().upper()
    cfg = default_doc_type_config(key)
    settings = prefs.get("settings") or {}
    all_types = settings.get("doc_types") or {}
    if isinstance(all_types, dict) and isinstance(all_types.get(key), dict):
        for k, v in all_types[key].items():
            if k in cfg and v is not None:
                cfg[k] = v
    return cfg

try:
    import arabic_reshaper
    from bidi.algorithm import get_display

    HAS_ARABIC_BIDI = True
except Exception:
    arabic_reshaper = None
    get_display = None
    HAS_ARABIC_BIDI = False

try:
    from reportlab.graphics.barcode import code128
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4, A5, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image, Paragraph, Spacer, Table, TableStyle

    HAS_REPORTLAB = True
except Exception as _rl_err:
    import logging as _rl_logging
    _rl_logging.getLogger("StockLam.PDF").error(f"ReportLab import failed: {_rl_err}", exc_info=True)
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
    import sys
    proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
    meipass = getattr(sys, "_MEIPASS", None)
    assets_fonts = os.path.join(proj_root, "assets", "fonts")
    meipass_fonts = os.path.join(meipass, "assets", "fonts") if meipass else None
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
    if meipass_fonts:
        candidates.insert(0, (os.path.join(meipass_fonts, "Cairo.ttf"), os.path.join(meipass_fonts, "Cairo.ttf")))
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
    if _has_arabic(s_clean):
        import re
        # Preserve thousands-grouped numbers (e.g. "120 582,42") as atomic BiDi runs
        s_norm = re.sub(r"(?<=\d) (?=\d)", "\xa0", s_clean)
        if HAS_ARABIC_BIDI:
            try:
                vis = get_display(arabic_reshaper.reshape(s_norm))
                return re.sub(r"(\d[\d\xa0\-]*)\+", r"+\1", vis)
            except Exception:
                pass
        try:
            from database.label_text_utils import _reshape_arabic_builtin, _bidi_visual_rtl_builtin
            vis = _bidi_visual_rtl_builtin(_reshape_arabic_builtin(s_norm))
            return re.sub(r"(\d[\d\xa0\-]*)\+", r"+\1", vis)
        except Exception:
            return s_clean
    return s_clean


def measure_shaped_width(text: Any, font_name: Optional[str], font_size: float) -> float:
    """Measure the exact visual rendered width (in points) of shaped/BiDi text."""
    vis = shape_line(text)
    if not vis:
        return 0.0
    if HAS_REPORTLAB:
        reg_font, _ = register_pdf_fonts()
        use_font = font_name or reg_font
        try:
            return float(pdfmetrics.stringWidth(vis, use_font, float(font_size)))
        except Exception:
            pass
    return float(len(vis)) * float(font_size) * 0.6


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


def resolve_company_info(data_manager: Any, settings: Dict[str, Any], doc_lang: str) -> Dict[str, Any]:
    """Resolve store/company identity consistently across company_settings & general settings."""
    info: Dict[str, Any] = {
        "name": doc_tr("pdf_docs.default_company", doc_lang),
        "address": "",
        "phone": "",
        "phones": [],
        "phones_by_slot": {},
        "email": "",
        "nic": "",
        "nif": "",
        "rc": "",
    }
    slots: Dict[int, str] = {}
    if isinstance(settings, dict):
        info["name"] = settings.get("lab_name") or settings.get("company_name") or info["name"]
        info["address"] = settings.get("lab_address") or info["address"]
        info["email"] = settings.get("lab_email") or info["email"]
        info["nic"] = str(settings.get("lab_nic") or settings.get("nic") or "").strip()
        info["nif"] = str(settings.get("lab_nif") or settings.get("nif") or "").strip()
        info["rc"] = str(settings.get("lab_rc") or settings.get("rc") or "").strip()
        for idx in range(1, 5):
            val = str(settings.get(f"lab_phone_{idx}") or "").strip()
            if val:
                slots[idx] = val
        if not slots and settings.get("lab_phone"):
            slots[1] = str(settings.get("lab_phone")).strip()
    if data_manager and hasattr(data_manager, "company_settings") and data_manager.company_settings is not None:
        try:
            st = data_manager.company_settings.get_settings() or {}
            if isinstance(st, dict):
                local_name = str(settings.get("lab_name") or settings.get("company_name") or "").strip() if isinstance(settings, dict) else ""
                local_addr = str(settings.get("lab_address") or "").strip() if isinstance(settings, dict) else ""
                if not local_name or local_name == "Laboratoire Algérie":
                    info["name"] = (
                        st.get("Company_Name")
                        or st.get("lab_name")
                        or st.get("company_name")
                        or info["name"]
                    )
                if not local_addr or local_addr == "Alger, Algérie":
                    info["address"] = st.get("Address") or st.get("lab_address") or st.get("address") or info["address"]
                info["email"] = info["email"] or st.get("Email") or st.get("lab_email") or st.get("email") or ""
                info["nic"] = info["nic"] or str(st.get("NIC") or st.get("lab_nic") or st.get("nic") or "").strip()
                info["nif"] = info["nif"] or str(st.get("NIF") or st.get("lab_nif") or st.get("nif") or "").strip()
                info["rc"] = info["rc"] or str(st.get("RC") or st.get("lab_rc") or st.get("rc") or "").strip()
                for idx in range(1, 5):
                    val = str(st.get(f"lab_phone_{idx}") or st.get(f"Phone_{idx}") or "").strip()
                    if val and idx not in slots:
                        slots[idx] = val
                db_p = str(st.get("Phone") or st.get("lab_phone") or st.get("phone") or "").strip()
                if db_p and not slots:
                    slots[1] = db_p
        except Exception:
            pass
    info["phones_by_slot"] = slots
    info["phones"] = [slots[k] for k in sorted(slots.keys()) if slots[k]]
    info["phone"] = " / ".join(info["phones"])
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


def has_top_banner(prefs: Dict[str, Any]) -> bool:
    """Return True only when an uploaded banner is configured to render as a full-width top banner."""
    settings = (prefs or {}).get("settings") or {}
    placement = str(settings.get("banner_placement") or "header_opposite").strip().lower()
    if placement != "top":
        return False
    local_store = (prefs or {}).get("local_store")
    if local_store is None:
        return False
    return bool(local_store.load_banner_bytes(settings))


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


# ---------------------------------------------------------------------------
# Unified Vector Code128 Barcode, Header & Theme Helpers
# ---------------------------------------------------------------------------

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
