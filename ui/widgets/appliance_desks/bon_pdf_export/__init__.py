# -*- coding: utf-8 -*-

"""
Professional Bilingual (Arabic RTL / French LTR) & A4/A5 PDF Exporter package for Desk Vouchers:
- Order Desk vouchers (`BON_C`, `BON_CREDIT`, `BON_LIVRAISON`, `BON_VERSEMENT`)
- Sortie Magasin vouchers (`BON_SORTIE`, `BON_ROUGE`)
- SAV repair vouchers (`export_sav_bon_to_pdf`) and direct printing (`print_bon_directly`)
"""

from ui.widgets.settings.pdf.pdf_document_service import HAS_REPORTLAB, resolve_pdf_preferences

from ._exit_bon_pdf import export_exit_bon_to_pdf
from ._helpers import (
    BOND_TITLE_KEYS,
    _build_delivery_card_rows,
    _build_signature_block,
    _open_pdf_if_interactive,
    _resolve_save_path,
    logger,
)
from ._order_bon_pdf import export_order_bon_to_pdf
from ._sav_and_print import export_sav_bon_to_pdf, print_bon_directly
from .return_bon_pdf import build_return_bon_html, export_return_bon_pdf

if HAS_REPORTLAB:
    from reportlab.platypus import SimpleDocTemplate

__all__ = [
    "HAS_REPORTLAB",
    "BOND_TITLE_KEYS",
    "logger",
    "resolve_pdf_preferences",
    "_resolve_save_path",
    "_open_pdf_if_interactive",
    "_build_signature_block",
    "_build_delivery_card_rows",
    "export_order_bon_to_pdf",
    "print_bon_directly",
    "export_exit_bon_to_pdf",
    "export_sav_bon_to_pdf",
    "build_return_bon_html",
    "export_return_bon_pdf",
]
