# -*- coding: utf-8 -*-
"""StockLamEM JSON internationalization package."""

from .translator import (
    DEFAULT_LANGUAGE,
    Translator,
    get_available_languages,
    get_language,
    get_translator,
    is_rtl,
    load_startup_language,
    save_startup_language,
    set_language,
    tr,
)

__all__ = [
    "DEFAULT_LANGUAGE",
    "Translator",
    "get_available_languages",
    "get_language",
    "get_translator",
    "is_rtl",
    "load_startup_language",
    "save_startup_language",
    "set_language",
    "tr",
]
