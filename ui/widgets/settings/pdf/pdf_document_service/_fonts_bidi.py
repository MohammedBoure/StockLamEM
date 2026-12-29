# -*- coding: utf-8 -*-
"""Unicode TTF font registration, Arabic/BiDi shaping, logical wrapping, and ReportLab Paragraph helpers."""

from __future__ import annotations

import os
import re
from typing import Any, List, Optional, Tuple
from xml.sax.saxutils import escape as _xml_escape

from ._config import (
    HAS_ARABIC_BIDI, HAS_REPORTLAB, Paragraph, ParagraphStyle, arabic_reshaper, get_display, logger, pdfmetrics, TTFont,
)

_FONT_PAIR_CACHE: Optional[Tuple[str, str]] = None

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
    proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", ".."))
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
