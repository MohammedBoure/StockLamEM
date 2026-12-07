# -*- coding: utf-8 -*-
"""
Shared low-noise sub-account selector helpers for payment receivers
(Bureaux -> Caisse, Versement, Paiement Livraison, Décharges, Trésorerie).

Keeps the main 4 method tiles (`Cash`, `BaridiMob`, `TPE`, `CCP`) untouched and
reveals a compact account/terminal picker ONLY when more than one active CCP
account or TPE terminal exists.
"""

from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from database.treasury_manager import (
    DEFAULT_TREASURY_ACCOUNTS,
    TreasuryManager,
    normalize_treasury_method,
)
from i18n import is_rtl, tr
from ui.formatting import format_money, format_money_ltr
from ui.icons import get_duotone_icon


def fetch_treasury_accounts(data_manager: Any, active_only: bool = True) -> List[Dict[str, Any]]:
    """Safely loads configured Treasury accounts with fallback to defaults."""
    mgr = (
        data_manager
        if (data_manager is not None and hasattr(data_manager, "list_accounts"))
        else (getattr(data_manager, "treasury", None) if data_manager is not None else None)
    )
    if mgr is not None and hasattr(mgr, "list_accounts"):
        try:
            rows = mgr.list_accounts(active_only=active_only)
            if isinstance(rows, list) and rows:
                return rows
        except Exception:
            pass
    db = getattr(data_manager, "db", None) if data_manager is not None else None
    if db is not None:
        try:
            rows = TreasuryManager(db).list_accounts(active_only=active_only)
            if isinstance(rows, list) and rows:
                return rows
        except Exception:
            pass
    return [dict(a, Account_ID=a["Sort_Order"]) for a in DEFAULT_TREASURY_ACCOUNTS]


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

    def refresh_accounts(self) -> None:
        curr_code = self.combo.currentData()
        self._accounts = fetch_treasury_accounts(self.data_manager, active_only=True)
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
