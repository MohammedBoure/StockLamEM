# -*- coding: utf-8 -*-

"""Shared QSS and permission constants for Dispatch Bon scan dialogs."""

BON_ROUGE_CTA_QSS = """
    QPushButton {
        background-color: #B91C1C;
        color: #FFFFFF;
        border: none;
        border-radius: 6px;
        font-size: 13px;
        font-weight: 700;
        padding: 0px 18px;
    }
    QPushButton:hover { background-color: #991B1B; }
    QPushButton:pressed { background-color: #7F1D1D; }
    QPushButton:disabled {
        background-color: #E2E8F0;
        color: #94A3B8;
    }
"""


_FORCE_AUTH_PERM_KEYS = (
    "tab_desk_dispatch_force_auth",
    "tab_inv_stock_auth",
    "tab_desk_credit_auth",
    "CREDIT_ADMIN_AUTHORIZE",
)
