# -*- coding: utf-8 -*-
"""JSON-driven internationalization (i18n) and RTL layout engine for StockLamEM."""

from __future__ import annotations

import json
import logging
import os
import sys
import types
import weakref
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QWidget

try:
    from shiboken6 import isValid as _is_qt_valid
except ImportError:
    def _is_qt_valid(_obj: Any) -> bool:
        return True

logger = logging.getLogger(__name__)

DEFAULT_LANGUAGE = "fr"


def _resolve_locales_dirs() -> List[str]:
    """Return candidate locale directories (external override first, then bundled/project)."""
    dirs: List[str] = []
    if hasattr(sys, "_MEIPASS"):
        exe_dir = os.path.dirname(sys.executable)
        dirs.append(os.path.join(exe_dir, "i18n", "locales"))
        dirs.append(os.path.join(sys._MEIPASS, "i18n", "locales"))
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    dirs.append(os.path.join(project_root, "i18n", "locales"))

    unique: List[str] = []
    for path in dirs:
        norm = os.path.normpath(path)
        if norm not in unique and os.path.isdir(norm):
            unique.append(norm)
    return unique


def _read_locale_json(lang_code: str) -> Dict[str, Any]:
    """Load and merge a locale JSON file (and optional modular directory) from available locale directories."""
    code = str(lang_code or DEFAULT_LANGUAGE).strip().lower()
    merged: Dict[str, Any] = {}
    # Load bundled first, external override second so external customizations win
    for directory in reversed(_resolve_locales_dirs()):
        candidate = os.path.join(directory, f"{code}.json")
        if os.path.isfile(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
                if isinstance(data, dict):
                    merged = _deep_merge(merged, data)
            except Exception as exc:
                logger.warning("Failed to load locale file %s: %s", candidate, exc)

        sub_dir = os.path.join(directory, code)
        if os.path.isdir(sub_dir):
            try:
                sub_files = sorted(f for f in os.listdir(sub_dir) if f.endswith(".json"))
            except OSError:
                sub_files = []
            for fname in sub_files:
                sub_path = os.path.join(sub_dir, fname)
                try:
                    with open(sub_path, "r", encoding="utf-8") as handle:
                        data = json.load(handle)
                    if isinstance(data, dict):
                        merged = _deep_merge(merged, data)
                except Exception as exc:
                    logger.warning("Failed to load modular locale file %s: %s", sub_path, exc)
    return merged


def _deep_merge(base: Dict[str, Any], overlay: Dict[str, Any]) -> Dict[str, Any]:
    result = dict(base)
    for k, v in overlay.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def _lookup_key(tree: Dict[str, Any], key: str) -> Any:
    if not isinstance(tree, dict) or not key:
        return None
    if key in tree and isinstance(tree[key], (str, list)):
        return tree[key]
    current: Any = tree
    for part in key.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current if isinstance(current, (str, list)) else None


class Translator(QObject):
    """Central singleton managing active JSON translations and Qt RTL/LTR direction."""

    language_changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._fallback_data: Dict[str, Any] = _read_locale_json(DEFAULT_LANGUAGE)
        self._data: Dict[str, Any] = dict(self._fallback_data)
        self._language: str = DEFAULT_LANGUAGE
        self._direction: str = self._extract_direction(self._data)

    @staticmethod
    def _extract_direction(data: Dict[str, Any]) -> str:
        meta = data.get("_meta") if isinstance(data, dict) else None
        if isinstance(meta, dict):
            direction = str(meta.get("direction", "ltr")).strip().lower()
            if direction in ("rtl", "ltr"):
                return direction
        return "ltr"

    @property
    def current_language(self) -> str:
        return self._language

    @property
    def direction(self) -> str:
        return self._direction

    @property
    def is_rtl(self) -> bool:
        return self._direction == "rtl"

    def available_languages(self) -> List[Dict[str, str]]:
        """Discover all available JSON languages from locales directories."""
        found: Dict[str, Dict[str, str]] = {}
        for directory in reversed(_resolve_locales_dirs()):
            try:
                filenames = sorted(os.listdir(directory))
            except OSError:
                continue
            for fname in filenames:
                if not fname.endswith(".json"):
                    continue
                code = fname[:-5].strip().lower()
                data = _read_locale_json(code)
                meta = data.get("_meta") if isinstance(data, dict) else None
                name = code.upper()
                direction = "ltr"
                if isinstance(meta, dict):
                    name = str(meta.get("name") or name)
                    direction = str(meta.get("direction") or direction).lower()
                found[code] = {"code": code, "name": name, "direction": direction}

        priority = {"fr": 0, "ar": 1}
        return sorted(found.values(), key=lambda item: (priority.get(item["code"], 99), item["code"]))

    def set_language(self, lang_code: str, apply_qt: bool = True) -> str:
        """Switch active language, apply Qt layout direction, and notify listeners."""
        code = str(lang_code or DEFAULT_LANGUAGE).strip().lower()
        if not self._fallback_data:
            self._fallback_data = _read_locale_json(DEFAULT_LANGUAGE)

        loaded = _read_locale_json(code)
        if not loaded and code != DEFAULT_LANGUAGE:
            logger.warning("Locale '%s' not found; falling back to '%s'.", code, DEFAULT_LANGUAGE)
            code = DEFAULT_LANGUAGE
            loaded = dict(self._fallback_data)

        self._language = code
        self._data = loaded if loaded else dict(self._fallback_data)
        self._direction = self._extract_direction(self._data)

        if apply_qt:
            self.apply_qt_direction()

        self.language_changed.emit(self._language)
        return self._language

    def apply_qt_direction(self, app: Optional[QApplication] = None) -> None:
        """Apply Qt.RightToLeft or Qt.LeftToRight to the running QApplication."""
        target_app = app or QApplication.instance()
        if target_app is None:
            return
        qt_dir = Qt.LayoutDirection.RightToLeft if self.is_rtl else Qt.LayoutDirection.LeftToRight
        target_app.setLayoutDirection(qt_dir)

    def t(self, key: str, default: Optional[str] = None, **kwargs: Any) -> Any:
        """Translate a dotted JSON key (str or list) with fallback to default language and safe formatting."""
        val = _lookup_key(self._data, key)
        if val is None:
            val = _lookup_key(self._fallback_data, key)
        if val is None:
            val = default if default is not None else key
        if isinstance(val, list):
            return list(val)
        if kwargs and isinstance(val, str):
            try:
                return val.format(**kwargs)
            except Exception:
                return val
        return val

    def connect_retranslate(self, owner: QWidget, callback: Callable[[], None]) -> None:
        """Connect a widget's retranslate callback using weak references and auto-disconnect on destroy."""
        owner_ref = weakref.ref(owner) if owner is not None else None
        is_bound = isinstance(callback, types.MethodType)
        cb_ref = weakref.WeakMethod(callback) if is_bound else None
        # Do not capture bound `callback` in _slot's closure, or it keeps `owner` alive.
        raw_callback = None if is_bound else callback

        def _slot(_lang: str) -> None:
            if owner_ref is not None:
                obj = owner_ref()
                if obj is None or not _is_qt_valid(obj):
                    self._safe_disconnect(_slot)
                    return
            fn = cb_ref() if cb_ref is not None else raw_callback
            if fn is None:
                self._safe_disconnect(_slot)
                return
            try:
                fn()
            except RuntimeError:
                self._safe_disconnect(_slot)

        self.language_changed.connect(_slot)
        if owner is not None and hasattr(owner, "destroyed"):
            try:
                owner.destroyed.connect(lambda *_args: self._safe_disconnect(_slot))
            except (RuntimeError, TypeError):
                pass

    def _safe_disconnect(self, slot: Callable[[str], None]) -> None:
        try:
            self.language_changed.disconnect(slot)
        except (RuntimeError, TypeError):
            pass


_TRANSLATOR: Optional[Translator] = None


def get_translator() -> Translator:
    global _TRANSLATOR
    if _TRANSLATOR is None:
        _TRANSLATOR = Translator()
    return _TRANSLATOR


def tr(key: str, default: Optional[str] = None, **kwargs: Any) -> str:
    return get_translator().t(key, default=default, **kwargs)


def set_language(lang_code: str, apply_qt: bool = True) -> str:
    return get_translator().set_language(lang_code, apply_qt=apply_qt)


def get_language() -> str:
    return get_translator().current_language


def is_rtl() -> bool:
    return get_translator().is_rtl


def get_available_languages() -> List[Dict[str, str]]:
    return get_translator().available_languages()


def load_startup_language() -> str:
    """Read the persisted startup language from default LocalSettingsStore."""
    try:
        from ui.widgets.settings.local_settings import LocalSettingsStore
        data = LocalSettingsStore("default").load_general({})
        lang = str(data.get("language") or DEFAULT_LANGUAGE).strip().lower()
        return lang or DEFAULT_LANGUAGE
    except Exception as exc:
        logger.debug("Could not read startup language: %s", exc)
        return DEFAULT_LANGUAGE


def save_startup_language(lang_code: str, user_store=None) -> None:
    """Persist selected language to both default startup store and optional user store."""
    code = str(lang_code or DEFAULT_LANGUAGE).strip().lower()
    try:
        from ui.widgets.settings.local_settings import LocalSettingsStore
        default_store = LocalSettingsStore("default")
        default_cfg = default_store.load_general({})
        default_cfg["language"] = code
        default_store.save_general(default_cfg)

        if user_store is not None and getattr(user_store, "user_key", None) != "default":
            user_cfg = user_store.load_general({})
            user_cfg["language"] = code
            user_store.save_general(user_cfg)
    except Exception as exc:
        logger.warning("Could not persist startup language '%s': %s", code, exc)
