# -*- coding: utf-8 -*-
"""PDF configuration, preferences, ReportLab/BiDi availability probes, and bilingual lookup."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Tuple
from i18n.translator import _deep_merge, _lookup_key, _read_locale_json
from ui.formatting import format_money
from ui.widgets.settings.local_settings import get_local_settings_store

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
    code128 = colors = TA_CENTER = TA_LEFT = TA_RIGHT = landscape = None
    ParagraphStyle = cm = ImageReader = pdfmetrics = TTFont = None
    Image = Paragraph = Spacer = Table = TableStyle = None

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
    "BON_C": {"badge": "PC", "title_key": "pdf_docs.bon_c", "accent": "#059669"},            # أخضر زمردي (خالص)
    "BON_LIVRAISON": {"badge": "PL", "title_key": "pdf_docs.bon_livraison", "accent": "#D97706"},  # برتقالي كهرماني (توصيل/تحصيل)
    "BON_CREDIT": {"badge": "CR", "title_key": "pdf_docs.bon_credit", "accent": "#4338CA"},   # نيلي داكن (كريدي)
    "BON_VERSEMENT": {"badge": "VER", "title_key": "pdf_docs.bon_versement", "accent": "#0891B2"}, # تركواز (فيرسمون)
    "BON_SORTIE": {"badge": "BS", "title_key": "pdf_docs.bon_sortie", "accent": "#0F172A"},   # كحلي داكن (إخراج مخزن)
    "BON_ROUGE": {"badge": "BRG", "title_key": "pdf_docs.bon_rouge", "accent": "#DC2626"},    # أحمر قاني (إخراج استثنائي)
    "BON_RETOUR": {"badge": "RET", "title_key": "pdf_docs.bon_retour", "accent": "#BE185D"},  # وردي غامق (مرتجع)
    "SAV": {"badge": "SAV", "title_key": "pdf_docs.bon_sav", "accent": "#7C3AED"},            # بنفسجي (صيانة)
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

_LOCALE_CACHE: Dict[str, Dict[str, Any]] = {}

def normalize_paper_size(value: Any) -> str:
    raw = str(value or DEFAULT_PAPER_SIZE).strip().upper()
    return "A5" if raw == "A5" else "A4"

def normalize_doc_language(value: Any) -> str:
    raw = str(value or DEFAULT_DOC_LANGUAGE).strip().lower()
    return "ar" if raw == "ar" else "fr"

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
