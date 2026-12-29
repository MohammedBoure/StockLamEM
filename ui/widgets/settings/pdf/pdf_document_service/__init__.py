# -*- coding: utf-8 -*-
"""Unified PDF document and voucher engine package (`ui.widgets.settings.pdf.pdf_document_service`)."""

from ._config import (
    A4, A5, DEFAULT_DOC_LANGUAGE, DEFAULT_PAPER_SIZE, HAS_ARABIC_BIDI, HAS_REPORTLAB,
    PAPER_DIMENSIONS_CM, PDF_DOC_TYPE_SPECS, SUPPORTED_DOC_LANGUAGES, SUPPORTED_PAPER_SIZES,
    _LOCALE_CACHE, _get_doc_locale, currency_unit, default_doc_type_config, doc_tr,
    format_doc_money, has_top_banner, logger, normalize_doc_language, normalize_paper_size,
    resolve_company_info, resolve_doc_type_config, resolve_pdf_preferences,
)
from ._fonts_bidi import (
    _FONT_PAIR_CACHE, _candidate_font_pairs, _has_arabic, _wrap_logical_line,
    make_paragraph, measure_shaped_width, register_pdf_fonts, shape_line, shape_paragraph_html,
)
from ._layout import (
    _resolve_optional_logo_path, build_document_header, build_info_card, get_doc_metrics,
    get_pagesize, make_barcode_block, make_doc_styles, make_modern_table_style,
    make_stamp_header_drawer, rtl_row, rtl_widths, sanitize_barcode_value, scale_widths,
)

__all__ = [
    "A4", "A5", "DEFAULT_DOC_LANGUAGE", "DEFAULT_PAPER_SIZE", "HAS_ARABIC_BIDI",
    "HAS_REPORTLAB", "PAPER_DIMENSIONS_CM", "PDF_DOC_TYPE_SPECS", "SUPPORTED_DOC_LANGUAGES",
    "SUPPORTED_PAPER_SIZES", "build_document_header", "build_info_card", "currency_unit",
    "default_doc_type_config", "doc_tr", "format_doc_money", "get_doc_metrics", "get_pagesize",
    "has_top_banner", "logger", "make_barcode_block", "make_doc_styles",
    "make_modern_table_style", "make_paragraph", "make_stamp_header_drawer",
    "measure_shaped_width", "normalize_doc_language", "normalize_paper_size",
    "register_pdf_fonts", "resolve_company_info", "resolve_doc_type_config",
    "resolve_pdf_preferences", "rtl_row", "rtl_widths", "sanitize_barcode_value",
    "scale_widths", "shape_line", "shape_paragraph_html",
]
