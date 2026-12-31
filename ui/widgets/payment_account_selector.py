# -*- coding: utf-8 -*-
"""
Shared low-noise sub-account selector helpers for payment receivers
(Bureaux -> Caisse, Versement, Paiement Livraison, Décharges, Trésorerie).

Keeps the main 4 method tiles (`Cash`, `BaridiMob`, `TPE`, `CCP`) untouched and
reveals a compact account/terminal picker ONLY when more than one active CCP
account or TPE terminal exists.
"""

import functools
import threading
import time
import weakref
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from database.treasury_manager import (
    DEFAULT_TREASURY_ACCOUNTS,
    TreasuryManager,
    normalize_treasury_method,
)
from i18n import is_rtl, tr
from ui.formatting import format_money_ltr
from ui.icons import get_duotone_icon

_ACCOUNTS_CACHE_TTL_S: float = 15.0
_ACCOUNTS_CACHE_LOCK = threading.Lock()
# Keyed by (id(scope_obj), bool(active_only)) -> (expires_at, weakref_to_scope, rows)
_ACCOUNTS_CACHE: Dict[Tuple[int, bool], Tuple[float, Any, List[Dict[str, Any]]]] = {}


def invalidate_treasury_accounts_cache() -> None:
    """Clear the cached Treasury accounts list (call after account CRUD mutations)."""
    with _ACCOUNTS_CACHE_LOCK:
        _ACCOUNTS_CACHE.clear()


def _install_treasury_crud_invalidation_hooks() -> None:
    """Auto-invalidate the short TTL cache whenever TreasuryManager mutates accounts."""
    if getattr(TreasuryManager, "_accounts_cache_hooked", False):
        return
    for method_name in ("create_account", "update_account", "delete_or_deactivate_account"):
        orig = getattr(TreasuryManager, method_name, None)
        if orig is None or getattr(orig, "_invalidates_accounts_cache", False):
            continue

        @functools.wraps(orig)
        def _wrapped(self, *args, __orig=orig, **kwargs):
            result = __orig(self, *args, **kwargs)
            invalidate_treasury_accounts_cache()
            return result

        _wrapped._invalidates_accounts_cache = True  # type: ignore[attr-defined]
        setattr(TreasuryManager, method_name, _wrapped)
    TreasuryManager._accounts_cache_hooked = True  # type: ignore[attr-defined]


_install_treasury_crud_invalidation_hooks()


def _resolve_cache_scope(data_manager: Any) -> Tuple[List[Any], Any, Any]:
    """Return (mgr_candidates, db, scope_obj) for safe cache keying without cross-mock leakage."""
    if data_manager is None:
        return [], None, None

    db = getattr(data_manager, "db", None)

    if isinstance(data_manager, TreasuryManager):
        scope_obj = db if db is not None else data_manager
        return [data_manager], db, scope_obj

    treasury = getattr(data_manager, "treasury", None)
    if isinstance(treasury, TreasuryManager):
        mgr_db = getattr(treasury, "db", None) or db
        scope_obj = mgr_db if mgr_db is not None else treasury
        return [treasury], mgr_db, scope_obj

    candidates: List[Any] = []
    if treasury is not None and hasattr(treasury, "list_accounts"):
        candidates.append(treasury)
    if hasattr(data_manager, "list_accounts") and data_manager not in candidates:
        candidates.append(data_manager)

    if candidates:
        return candidates, db, data_manager
    if db is not None:
        return [], db, db
    return [], None, None


def _filter_active_accounts(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        dict(a)
        for a in rows
        if int(a.get("Is_Active") if a.get("Is_Active") is not None else 1)
    ]


def fetch_treasury_accounts(
    data_manager: Any,
    active_only: bool = True,
    force_refresh: bool = False,
) -> List[Dict[str, Any]]:
    """Safely loads configured Treasury accounts with a short thread-safe TTL cache."""
    candidates, db, scope_obj = _resolve_cache_scope(data_manager)
    if scope_obj is None:
        return [dict(a, Account_ID=a["Sort_Order"]) for a in DEFAULT_TREASURY_ACCOUNTS]

    active_flag = bool(active_only)
    scope_id = id(scope_obj)
    scope_ref = None
    try:
        scope_ref = weakref.ref(scope_obj)
    except TypeError:
        scope_ref = None

    now = time.monotonic()
    if not force_refresh and scope_ref is not None:
        with _ACCOUNTS_CACHE_LOCK:
            entry = _ACCOUNTS_CACHE.get((scope_id, active_flag))
            if entry is not None:
                expires_at, ref, cached_rows = entry
                if now < expires_at and ref() is scope_obj:
                    return [dict(a) for a in cached_rows]
            # Derive active_only=True from a fresh active_only=False entry without an extra DB hit.
            if active_flag:
                all_entry = _ACCOUNTS_CACHE.get((scope_id, False))
                if all_entry is not None:
                    expires_at, ref, cached_all = all_entry
                    if now < expires_at and ref() is scope_obj:
                        return _filter_active_accounts(cached_all)

    fetched: Optional[List[Dict[str, Any]]] = None
    for mgr in candidates:
        try:
            rows = mgr.list_accounts(active_only=active_flag)
            if isinstance(rows, list) and rows:
                fetched = [dict(a) for a in rows]
                break
        except Exception:
            pass
    if fetched is None and db is not None:
        try:
            rows = TreasuryManager(db).list_accounts(active_only=active_flag)
            if isinstance(rows, list) and rows:
                fetched = [dict(a) for a in rows]
        except Exception:
            pass

    if fetched is None:
        return [dict(a, Account_ID=a["Sort_Order"]) for a in DEFAULT_TREASURY_ACCOUNTS]

    if scope_ref is not None:
        expires_at = time.monotonic() + _ACCOUNTS_CACHE_TTL_S
        with _ACCOUNTS_CACHE_LOCK:
            # Prune stale/GC'd entries so test suites never grow the cache dict.
            stale_keys = [
                k
                for k, (exp, ref, _rows) in _ACCOUNTS_CACHE.items()
                if exp <= now or ref() is None
            ]
            for k in stale_keys:
                _ACCOUNTS_CACHE.pop(k, None)
            _ACCOUNTS_CACHE[(scope_id, active_flag)] = (
                expires_at,
                scope_ref,
                [dict(a) for a in fetched],
            )

    return fetched


def format_account_label(
    account: Dict[str, Any],
    show_number: bool = True,
    balance: Optional[float] = None,
) -> str:
    """Formats a concise human-readable label for a CCP or TPE account."""
    name = str(account.get("Account_Name") or account.get("Account_Code") or "").strip()
    num = str(account.get("Account_Number") or "").strip()
    parts = [name]
    if show_number and num:
        parts.append(num)
    label = " • ".join(parts)
    if balance is not None:
        label = f"{label} ({format_money_ltr(float(balance), 'DA')})"
    return label


def resolve_account_display_name(
    accounts: List[Dict[str, Any]],
    raw_code: Optional[str],
    translated_defaults: Optional[Dict[str, str]] = None,
) -> str:
    """Resolves a persisted Payment_Method / Account_Code to its clean UI name."""
    code = str(raw_code or "Cash").strip() or "Cash"
    for acc in accounts:
        if str(acc.get("Account_Code") or "").strip().lower() == code.lower():
            name = str(acc.get("Account_Name") or code).strip()
            # If built-in default hasn't been renamed, allow caller localization
            if translated_defaults and code in translated_defaults and name == code:
                return translated_defaults[code]
            return name
    if translated_defaults and code in translated_defaults:
        return translated_defaults[code]
    return code


class SubAccountPickerRow(QWidget):
    """
    Compact contextual account dropdown shown ONLY when the active payment type
    ('CCP' or 'TPE') has multiple active accounts/terminals.
    """

    def __init__(
        self,
        data_manager: Any = None,
        on_changed: Optional[Callable[[], None]] = None,
        balances_by_account: Optional[Dict[str, float]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._on_changed = on_changed
        self._balances: Dict[str, float] = dict(balances_by_account or {})
        self._accounts: List[Dict[str, Any]] = fetch_treasury_accounts(data_manager, active_only=True)
        self._current_type: str = "Cash"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)

        self.lbl_account = QLabel(tr("treasury.sub_account_lbl"))
        self.lbl_account.setStyleSheet(
            "font-size: 11.5px; font-weight: 700; color: #0E7471; border: none; background: transparent;"
        )
        lay.addWidget(self.lbl_account)

        self.combo = QComboBox()
        self.combo.setObjectName("SubAccountCombo")
        self.combo.setMinimumHeight(38)
        self.combo.setMinimumWidth(180)
        self.combo.setIconSize(QSize(14, 14))
        self._apply_combo_style()
        self.combo.currentIndexChanged.connect(self._handle_combo_changed)
        lay.addWidget(self.combo, 1)

        self.setVisible(False)

    def _apply_combo_style(self) -> None:
        rtl = is_rtl()
        pad = "5px 10px 5px 28px" if rtl else "5px 28px 5px 10px"
        arrow_pos = "center left" if rtl else "center right"
        self.combo.setStyleSheet(
            f"""
            QComboBox#SubAccountCombo {{
                background-color: #FFFFFF;
                border: 1.5px solid #0E7471;
                border-radius: 6px;
                padding: {pad};
                min-height: 24px;
                font-size: 12.5px;
                font-weight: 600;
                color: #0F172A;
            }}
            QComboBox#SubAccountCombo:focus {{
                border: 1.5px solid #0A5C59;
            }}
            QComboBox#SubAccountCombo::drop-down {{
                subcontrol-origin: border;
                subcontrol-position: {arrow_pos};
                width: 26px;
                border: none;
                background: transparent;
            }}
            """
        )

    def _handle_combo_changed(self, _idx: int) -> None:
        if callable(self._on_changed):
            self._on_changed()

    def set_data_manager(self, data_manager: Any) -> None:
        self.data_manager = data_manager
        self.refresh_accounts()

    def set_balances(self, balances_by_account: Optional[Dict[str, float]]) -> None:
        self._balances = dict(balances_by_account or {})
        self.sync_for_type(self._current_type, preferred_code=self.combo.currentData())

    def refresh_accounts(self, force_refresh: bool = False) -> None:
        curr_code = self.combo.currentData()
        self._accounts = fetch_treasury_accounts(
            self.data_manager,
            active_only=True,
            force_refresh=force_refresh,
        )
        self.sync_for_type(self._current_type, preferred_code=curr_code)

    def retranslate_ui(self) -> None:
        self.lbl_account.setText(tr("treasury.sub_account_lbl"))
        self._apply_combo_style()

    def accounts_for_type(self, account_type: str) -> List[Dict[str, Any]]:
        norm_t = normalize_treasury_method(account_type)
        return [a for a in self._accounts if a.get("Account_Type") == norm_t]

    def sync_for_type(self, account_type: str, preferred_code: Optional[str] = None) -> None:
        self._current_type = normalize_treasury_method(account_type)
        matches = self.accounts_for_type(self._current_type)
        show_picker = self._current_type in ("CCP", "TPE") and len(matches) > 1

        self.combo.blockSignals(True)
        self.combo.clear()
        icon_name = "pay_ccp" if self._current_type == "CCP" else "pay_tpe"
        for acc in matches:
            code = str(acc.get("Account_Code") or self._current_type)
            bal = self._balances.get(code) if code in self._balances else None
            lbl = format_account_label(acc, show_number=True, balance=bal)
            self.combo.addItem(get_duotone_icon(icon_name, 14), lbl, code)

        if preferred_code:
            idx = self.combo.findData(str(preferred_code))
            if idx >= 0:
                self.combo.setCurrentIndex(idx)
        self.combo.blockSignals(False)
        self.setVisible(show_picker)

    def selected_code(self, fallback_type: str) -> str:
        norm_t = normalize_treasury_method(fallback_type)
        if not self.isHidden() and self.combo.count() > 0:
            code = self.combo.currentData()
            if code:
                return str(code)
        matches = self.accounts_for_type(norm_t)
        if len(matches) == 1:
            return str(matches[0].get("Account_Code") or norm_t)
        return norm_t
