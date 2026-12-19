# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/_theme.py
====================================
Shared Enterprise UI & UX Design System for the Bureaux Opérationnels workspace
(Commandes, Caisse, Sortie Magasin, and Modal Dialogs).
"""

from ui.theme_tokens import (
    BRAND_TEAL,
    BRAND_TEAL_ALT,
    BRAND_TEAL_HOVER,
    BRAND_TEAL_PRESSED,
    BRAND_TEAL_TINT,
    BRAND_TEAL_BORDER,
    CANVAS_BG,
    CARD_BG,
    SUBTLE_BG,
    BORDER_SUBTLE,
    BORDER_CONTROL,
    TEXT_PRIMARY,
    TEXT_BODY,
    TEXT_MUTED,
    STATUS_SUCCESS,
    STATUS_SUCCESS_BG,
    STATUS_SUCCESS_BORDER,
    STATUS_INFO,
    STATUS_INFO_BG,
    STATUS_INFO_BORDER,
    STATUS_WARN,
    STATUS_WARN_BG,
    STATUS_WARN_BORDER,
    STATUS_DANGER,
    STATUS_DANGER_BG,
    STATUS_DANGER_BORDER,
    CLEAN_TABLE_QSS as BUREAUX_TABLE_QSS,
    INPUT_QSS,
    COMBO_QSS,
    FILTER_CHIP_QSS,
    PRIMARY_CTA_QSS,
    SECONDARY_OUTLINE_QSS,
    SLATE_OUTLINE_QSS,
    DANGER_OUTLINE_QSS,
    AMBER_OUTLINE_QSS,
    SPLITTER_QSS,
    CHECKBOX_QSS,
)

# ---------------------------------------------------------------------------
# Bond Type Badge Metadata
# ---------------------------------------------------------------------------
BOND_TYPE_BADGES = {
    "BON_C": {
        "label": "Paiement complet",
        "short": "Paiement complet",
        "fg": BRAND_TEAL,
        "bg": BRAND_TEAL_TINT,
        "border": BRAND_TEAL_BORDER,
    },
    "BON_CREDIT": {
        "label": "Paiement à crédit",
        "short": "Paiement à crédit",
        "fg": STATUS_INFO,
        "bg": STATUS_INFO_BG,
        "border": STATUS_INFO_BORDER,
    },
    "BON_LIVRAISON": {
        "label": "Paiement à la livraison",
        "short": "Paiement à la livraison",
        "fg": STATUS_WARN,
        "bg": STATUS_WARN_BG,
        "border": STATUS_WARN_BORDER,
    },
    "BON_VERSEMENT": {
        "label": "Versement",
        "short": "Versement",
        "fg": STATUS_SUCCESS,
        "bg": STATUS_SUCCESS_BG,
        "border": STATUS_SUCCESS_BORDER,
    },
}

DIALOG_BASE_QSS = f"""
    QDialog {{
        background-color: {CARD_BG};
        color: {TEXT_PRIMARY};
    }}
    QLabel {{
        border: none;
        background: transparent;
    }}
    {CHECKBOX_QSS}
"""

# ---------------------------------------------------------------------------
# Minimalist Calm Surface & Touch-Ready POS Tokens (Caisse / Bureaux)
# ---------------------------------------------------------------------------
CLEAN_PANEL_QSS = f"""
    background-color: {CARD_BG};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 8px;
"""

TOUCH_FILTER_CHIP_QSS = f"""
    QPushButton {{
        background-color: {CARD_BG};
        color: {TEXT_BODY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: 8px;
        padding: 0 12px;
        font-size: 12px;
        font-weight: 600;
        min-height: 38px;
    }}
    QPushButton:hover {{
        background-color: {SUBTLE_BG};
        border-color: {BORDER_CONTROL};
        color: {TEXT_PRIMARY};
    }}
    QPushButton:checked {{
        background-color: {BRAND_TEAL_TINT};
        color: {BRAND_TEAL};
        border: 1.5px solid {BRAND_TEAL};
        font-weight: 700;
    }}
"""

TOUCH_NUMPAD_BTN_QSS = f"""
    QPushButton {{
        background-color: {CARD_BG};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: 8px;
        font-size: 16px;
        font-weight: 700;
        padding: 0px;
        min-height: 36px;
    }}
    QPushButton:hover {{
        background-color: {SUBTLE_BG};
        border-color: {BORDER_CONTROL};
    }}
    QPushButton:pressed {{
        background-color: {BRAND_TEAL_TINT};
        border-color: {BRAND_TEAL};
        color: {BRAND_TEAL};
    }}
    QPushButton:disabled {{
        background-color: {SUBTLE_BG};
        color: {TEXT_MUTED};
        border-color: {BORDER_SUBTLE};
    }}
"""

TOUCH_NUMPAD_ACCENT_BTN_QSS = f"""
    QPushButton {{
        background-color: {SUBTLE_BG};
        color: {TEXT_BODY};
        border: 1px solid {BORDER_CONTROL};
        border-radius: 8px;
        font-size: 13px;
        font-weight: 700;
        padding: 0px;
        min-height: 36px;
    }}
    QPushButton:hover {{
        background-color: {BRAND_TEAL_TINT};
        color: {BRAND_TEAL};
        border-color: {BRAND_TEAL};
    }}
    QPushButton:pressed {{
        background-color: {BRAND_TEAL};
        color: #FFFFFF;
    }}
    QPushButton:disabled {{
        background-color: {SUBTLE_BG};
        color: {TEXT_MUTED};
        border-color: {BORDER_SUBTLE};
    }}
"""
