# ui/icons.py
"""Modern 2026 rounded duotone vector icon system for StockLam ERP."""

from typing import Dict, Optional
from PySide6.QtGui import QPixmap, QPainter, QColor, QIcon
from PySide6.QtCore import Qt, QByteArray
from PySide6.QtSvg import QSvgRenderer

_icon_cache: Dict[str, QIcon] = {}

# Brand palette for icons (synchronized with ui/theme_tokens.py)
_TEAL = "#0D9488"
_TEAL_DARK = "#0F766E"
_TEAL_FILL = "#CCFBF1"
_TEAL_SOFT = "#F0FDFA"
_SLATE = "#334155"
_SLATE_FILL = "#F1F5F9"
_RED = "#DC2626"
_RED_FILL = "#FEE2E2"
_GREEN = "#059669"
_GREEN_FILL = "#D1FAE5"
_BLUE = "#2563EB"
_AMBER = "#D97706"

DUOTONE_SVGS: Dict[str, str] = {
    # 0: Dashboard (modern rounded bento grid)
    "dashboard": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <rect x="4" y="4" width="11" height="14" rx="3.2" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <rect x="18" y="4" width="10" height="8" rx="3" fill="{_SLATE_FILL}" stroke="{_SLATE}" stroke-width="2.1"/>
        <rect x="18" y="15" width="10" height="13" rx="3.2" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <rect x="4" y="21" width="11" height="7" rx="2.8" fill="{_SLATE_FILL}" stroke="{_SLATE}" stroke-width="2.1"/>
    </svg>''',

    # 1: Master Data (clean stacked database cylinders)
    "master_data": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <ellipse cx="16" cy="7.5" rx="10.5" ry="4" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <path d="M5.5 7.5v8.5c0 2.2 4.7 4 10.5 4s10.5-1.8 10.5-4V7.5" fill="none" stroke="{_SLATE}" stroke-width="2.1" stroke-linecap="round"/>
        <path d="M5.5 16v8.5c0 2.2 4.7 4 10.5 4s10.5-1.8 10.5-4V16" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.1" stroke-linecap="round"/>
        <circle cx="10.5" cy="13.5" r="1.4" fill="{_TEAL}"/>
        <circle cx="10.5" cy="22" r="1.4" fill="{_SLATE}"/>
    </svg>''',

    # 2: Procurement (modern shopping bag)
    "procurement": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <path d="M7.5 5h17l3 6.5V25a3 3 0 0 1-3 3h-17a3 3 0 0 1-3-3V11.5L7.5 5z" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1" stroke-linejoin="round"/>
        <line x1="4.5" y1="11.5" x2="27.5" y2="11.5" stroke="{_SLATE}" stroke-width="2.1" stroke-linecap="round"/>
        <path d="M21 16.5a5 5 0 0 1-10 0" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.2" stroke-linecap="round"/>
    </svg>''',

    # 3: Inventory (warehouse shelves)
    "inventory": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <rect x="4" y="5" width="24" height="22" rx="3.2" fill="{_SLATE_FILL}" stroke="{_SLATE}" stroke-width="2.1"/>
        <line x1="4" y1="16" x2="28" y2="16" stroke="{_SLATE}" stroke-width="2.1"/>
        <rect x="7.5" y="8.5" width="7" height="4.8" rx="1.5" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="1.9"/>
        <rect x="17.5" y="8.5" width="7" height="4.8" rx="1.5" fill="#FFFFFF" stroke="{_SLATE}" stroke-width="1.8"/>
        <rect x="7.5" y="19" width="8" height="4.8" rx="1.5" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="1.9"/>
        <rect x="18" y="19" width="6.5" height="4.8" rx="1.5" fill="#FFFFFF" stroke="{_SLATE}" stroke-width="1.8"/>
    </svg>''',

    # 6: Services / Partners
    "services": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <circle cx="12" cy="11" r="4.8" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <path d="M4.5 26.5v-1.5a7.5 7.5 0 0 1 15 0v1.5" fill="none" stroke="{_SLATE}" stroke-width="2.1" stroke-linecap="round"/>
        <circle cx="22.5" cy="12" r="3.4" fill="{_SLATE_FILL}" stroke="{_SLATE}" stroke-width="1.9"/>
        <path d="M20.5 25a4.5 4.5 0 0 1 7 0" fill="none" stroke="{_TEAL_DARK}" stroke-width="1.9" stroke-linecap="round"/>
    </svg>''',

    # 8: Reclamations / Alerts
    "reclamations": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <path d="M16 4.5L28.5 26.5H3.5L16 4.5z" fill="{_RED_FILL}" stroke="{_RED}" stroke-width="2.1" stroke-linejoin="round"/>
        <line x1="16" y1="12" x2="16" y2="18.5" stroke="{_RED}" stroke-width="2.4" stroke-linecap="round"/>
        <circle cx="16" cy="22.6" r="1.5" fill="{_RED}"/>
    </svg>''',

    # 9: Stock Count / Inventaire
    "inventaire": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <rect x="6" y="5.5" width="20" height="22.5" rx="3" fill="{_SLATE_FILL}" stroke="{_SLATE}" stroke-width="2.1"/>
        <rect x="11" y="2.5" width="10" height="5" rx="2" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2"/>
        <path d="M10.5 14l3 3 6.5-6.5" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>
        <line x1="10.5" y1="22" x2="21.5" y2="22" stroke="{_SLATE}" stroke-width="2.1" stroke-linecap="round"/>
    </svg>''',

    # 10: POS
    "pos": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <rect x="4" y="5.5" width="24" height="15" rx="3" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <line x1="4" y1="11.5" x2="28" y2="11.5" stroke="{_SLATE}" stroke-width="2"/>
        <rect x="8" y="15" width="6.5" height="2.4" rx="1" fill="{_TEAL_DARK}"/>
        <path d="M6.5 24.5h19l2 3H4.5l2-3z" fill="{_SLATE_FILL}" stroke="{_SLATE}" stroke-width="2" stroke-linejoin="round"/>
    </svg>''',

    # 11: Wholesale B2B
    "wholesale": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <rect x="4" y="8.5" width="24" height="18.5" rx="3" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <path d="M4 9l12-5 12 5" fill="none" stroke="{_SLATE}" stroke-width="2.1" stroke-linejoin="round"/>
        <line x1="16" y1="4" x2="16" y2="27" stroke="{_TEAL_DARK}" stroke-width="1.9"/>
        <line x1="10" y1="15.5" x2="10" y2="21" stroke="{_SLATE}" stroke-width="2.1" stroke-linecap="round"/>
        <line x1="22" y1="15.5" x2="22" y2="21" stroke="{_SLATE}" stroke-width="2.1" stroke-linecap="round"/>
    </svg>''',

    # 12: Sales History
    "sales_history": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <rect x="4" y="4" width="24" height="24" rx="3.2" fill="{_SLATE_FILL}" stroke="{_SLATE}" stroke-width="2.1"/>
        <polyline points="7.5 21.5 13 15 18 19 24.5 10.5" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
        <circle cx="24.5" cy="10.5" r="2.2" fill="{_TEAL}"/>
    </svg>''',

    # 7: History / Audit Trail
    "history": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <circle cx="16" cy="16" r="11.5" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <polyline points="16 9.5 16 16 21 18.5" fill="none" stroke="{_SLATE}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>''',

    # 5: Users
    "users": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <circle cx="13" cy="10.5" r="4.8" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <path d="M5 26.5v-1.5a8 8 0 0 1 16 0v1.5" fill="none" stroke="{_SLATE}" stroke-width="2.1" stroke-linecap="round"/>
        <circle cx="23.2" cy="11.5" r="3.2" fill="{_SLATE_FILL}" stroke="{_TEAL_DARK}" stroke-width="1.9"/>
        <path d="M21 18.5a4.8 4.8 0 0 1 6.2 4.5" fill="none" stroke="{_TEAL_DARK}" stroke-width="1.9" stroke-linecap="round"/>
    </svg>''',

    # 4: Settings (sleek modern sliders)
    "settings": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <line x1="5" y1="9" x2="27" y2="9" stroke="{_SLATE}" stroke-width="2.2" stroke-linecap="round"/>
        <circle cx="12" cy="9" r="3.2" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <line x1="5" y1="16" x2="27" y2="16" stroke="{_SLATE}" stroke-width="2.2" stroke-linecap="round"/>
        <circle cx="20" cy="16" r="3.2" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <line x1="5" y1="23" x2="27" y2="23" stroke="{_SLATE}" stroke-width="2.2" stroke-linecap="round"/>
        <circle cx="10.5" cy="23" r="3.2" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
    </svg>''',

    # Logout
    "logout": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <path d="M16 5.5v9.5" stroke="{_RED}" stroke-width="2.6" stroke-linecap="round"/>
        <path d="M10.2 9.2A11 11 0 1 0 21.8 9.2" fill="none" stroke="{_RED}" stroke-width="2.5" stroke-linecap="round"/>
    </svg>''',

    # Collapse / Expand Sidebar
    "collapse": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <rect x="4" y="6" width="24" height="20" rx="3.2" fill="{_SLATE_FILL}" stroke="{_SLATE}" stroke-width="2.1"/>
        <line x1="12" y1="6" x2="12" y2="26" stroke="{_SLATE}" stroke-width="2"/>
        <path d="M21 12.5L17.5 16L21 19.5" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>''',

    "expand": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <rect x="4" y="6" width="24" height="20" rx="3.2" fill="{_SLATE_FILL}" stroke="{_SLATE}" stroke-width="2.1"/>
        <line x1="12" y1="6" x2="12" y2="26" stroke="{_SLATE}" stroke-width="2"/>
        <path d="M17.5 12.5L21 16L17.5 19.5" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>''',

    "menu": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <line x1="6" y1="9" x2="26" y2="9" stroke="{_SLATE}" stroke-width="2.4" stroke-linecap="round"/>
        <line x1="6" y1="16" x2="26" y2="16" stroke="{_TEAL_DARK}" stroke-width="2.4" stroke-linecap="round"/>
        <line x1="6" y1="23" x2="26" y2="23" stroke="{_SLATE}" stroke-width="2.4" stroke-linecap="round"/>
    </svg>''',

    "trash": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <path d="M7.5 9.5h17v15.5a3 3 0 0 1-3 3h-11a3 3 0 0 1-3-3V9.5z" fill="{_RED_FILL}" stroke="{_RED}" stroke-width="2.1" stroke-linejoin="round"/>
        <line x1="4.5" y1="9.5" x2="27.5" y2="9.5" stroke="{_RED}" stroke-width="2.2" stroke-linecap="round"/>
        <path d="M11.5 9.5V6a1.5 1.5 0 0 1 1.5-1.5h6A1.5 1.5 0 0 1 20.5 6v3.5" fill="none" stroke="{_RED}" stroke-width="2.1" stroke-linejoin="round"/>
        <line x1="13" y1="14.5" x2="13" y2="22.5" stroke="{_RED}" stroke-width="2" stroke-linecap="round"/>
        <line x1="19" y1="14.5" x2="19" y2="22.5" stroke="{_RED}" stroke-width="2" stroke-linecap="round"/>
    </svg>''',

    "debts": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <rect x="5" y="4.5" width="22" height="23" rx="3.2" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <line x1="9.5" y1="10.5" x2="22.5" y2="10.5" stroke="{_SLATE}" stroke-width="2" stroke-linecap="round"/>
        <line x1="9.5" y1="15.5" x2="22.5" y2="15.5" stroke="{_SLATE}" stroke-width="2" stroke-linecap="round"/>
        <line x1="9.5" y1="20.5" x2="16" y2="20.5" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round"/>
        <circle cx="22.5" cy="22" r="5" fill="#FFFFFF" stroke="{_TEAL_DARK}" stroke-width="2"/>
        <text x="22.5" y="24.8" font-family="sans-serif" font-size="6.8" font-weight="bold" fill="{_TEAL_DARK}" text-anchor="middle">D</text>
    </svg>''',

    # KPI Icons
    "kpi_wallet": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="2" y="5" width="20" height="14" rx="3" fill="{_TEAL_FILL}"/>
        <line x1="2" y1="10" x2="22" y2="10" stroke="{_SLATE}"/>
        <circle cx="17" cy="14.2" r="1.5" fill="{_TEAL_DARK}" stroke="none"/>
    </svg>''',

    "kpi_overdue": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_RED}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="9" fill="{_RED_FILL}"/>
        <polyline points="12 7 12 12 15.5 15"/>
    </svg>''',

    "kpi_debtors": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_SLATE}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" fill="{_SLATE_FILL}"/>
        <circle cx="8.5" cy="7" r="3.8"/>
        <path d="M22 21v-2a4 4 0 0 0-3-3.85" stroke="{_TEAL_DARK}"/>
        <path d="M15.5 3.3a4 4 0 0 1 0 7.4" stroke="{_TEAL_DARK}"/>
    </svg>''',

    "kpi_recovered": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_GREEN}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="9" fill="{_GREEN_FILL}"/>
        <polyline points="8 12.2 11 15.2 16.5 9"/>
    </svg>''',

    "empty_invoices": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none" stroke="#94A3B8" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="16" y="8" width="32" height="48" rx="6" fill="#F8FAFC" stroke="#CBD5E1"/>
        <line x1="24" y1="20" x2="40" y2="20" stroke="#CBD5E1"/>
        <line x1="24" y1="28" x2="36" y2="28" stroke="#CBD5E1"/>
        <circle cx="32" cy="42" r="9.5" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}"/>
        <polyline points="28 42 31 45 36.5 39" stroke="{_TEAL_DARK}" stroke-width="2.6"/>
    </svg>''',

    "success_circle": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" fill="none">
        <circle cx="24" cy="24" r="21" fill="{_GREEN_FILL}" stroke="{_GREEN}" stroke-width="2.4"/>
        <polyline points="15 24.5 21 30.5 33 17.5" fill="none" stroke="{_GREEN}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>''',

    "client_select": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" fill="none">
        <circle cx="24" cy="24" r="21" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.2"/>
        <circle cx="24" cy="18" r="6" stroke="{_TEAL_DARK}" stroke-width="2.4" fill="#FFFFFF"/>
        <path d="M14 36c0-5.5 4.5-10 10-10s10 4.5 10 10" stroke="{_TEAL_DARK}" stroke-width="2.4" stroke-linecap="round"/>
    </svg>''',

    "filter": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{_TEAL_SOFT}" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/>
    </svg>''',

    "refresh": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="23 4 23 10 17 10"/>
        <polyline points="1 20 1 14 7 14"/>
        <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/>
    </svg>''',

    "refresh_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="23 4 23 10 17 10"/>
        <polyline points="1 20 1 14 7 14"/>
        <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/>
    </svg>''',

    "export": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_SLATE}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
        <polyline points="7 10 12 15 17 10" stroke="{_TEAL_DARK}"/>
        <line x1="12" y1="15" x2="12" y2="3" stroke="{_TEAL_DARK}"/>
    </svg>''',

    "payment": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="2" y="4.5" width="20" height="15" rx="3" fill="{_TEAL_FILL}"/>
        <line x1="2" y1="10" x2="22" y2="10" stroke="{_SLATE}"/>
    </svg>''',

    "payment_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="2" y="5" width="20" height="14" rx="2.8"/>
        <line x1="2" y1="10" x2="22" y2="10"/>
        <rect x="5" y="14" width="4.5" height="2" rx="0.6" fill="#FFFFFF" stroke="none"/>
    </svg>''',

    "statement": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" fill="{_TEAL_SOFT}"/>
        <polyline points="14 2 14 8 20 8"/>
        <line x1="16" y1="13" x2="8" y2="13" stroke="{_SLATE}"/>
        <line x1="16" y1="17" x2="8" y2="17" stroke="{_SLATE}"/>
    </svg>''',

    "audit": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="11" cy="11" r="7.5" fill="{_TEAL_SOFT}"/>
        <line x1="21" y1="21" x2="16.4" y2="16.4" stroke="{_SLATE}"/>
        <line x1="11" y1="8" x2="11" y2="14"/>
        <line x1="8" y1="11" x2="14" y2="11"/>
    </svg>''',

    "print": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_SLATE}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="6 9 6 2.5 18 2.5 18 9"/>
        <path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2" fill="{_SLATE_FILL}"/>
        <rect x="6" y="14" width="12" height="7.5" rx="1" fill="#FFFFFF" stroke="{_TEAL_DARK}"/>
    </svg>''',

    "print_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="6 9 6 2.5 18 2.5 18 9"/>
        <path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/>
        <rect x="6" y="14" width="12" height="7.5" rx="1"/>
    </svg>''',

    "search": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="11" cy="11" r="7" fill="{_TEAL_SOFT}"/>
        <line x1="21" y1="21" x2="16.2" y2="16.2"/>
    </svg>''',

    "search_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="11" cy="11" r="7"/>
        <line x1="21" y1="21" x2="16.2" y2="16.2"/>
    </svg>''',

    "fifo_alloc": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M4 6h16M4 12h10M4 18h14"/>
        <polyline points="15 9 18 12 15 15"/>
    </svg>''',

    "alert_warning": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_RED}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
        <path d="M10.3 3.9L1.9 18a2 2 0 0 0 1.7 3h16.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" fill="{_RED_FILL}"/>
        <line x1="12" y1="9" x2="12" y2="13"/>
        <circle cx="12" cy="17" r="1.1" fill="{_RED}" stroke="none"/>
    </svg>''',

    "edit_lots": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" fill="{_TEAL_FILL}"/>
        <polyline points="3.3 7 12 12 20.7 7" stroke="{_SLATE}"/>
        <line x1="12" y1="22" x2="12" y2="12" stroke="{_SLATE}"/>
    </svg>''',

    "barcode_scan": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
        <path d="M3 7.5V5.5A2.5 2.5 0 0 1 5.5 3h2"/>
        <path d="M16.5 3h2A2.5 2.5 0 0 1 21 5.5v2"/>
        <path d="M21 16.5v2a2.5 2.5 0 0 1-2.5 2.5h-2"/>
        <path d="M7.5 21h-2A2.5 2.5 0 0 1 3 18.5v-2"/>
        <line x1="7" y1="8" x2="7" y2="16" stroke="{_SLATE}"/>
        <line x1="10.3" y1="8" x2="10.3" y2="16" stroke="{_TEAL}"/>
        <line x1="13.7" y1="8" x2="13.7" y2="16" stroke="{_SLATE}"/>
        <line x1="17" y1="8" x2="17" y2="16" stroke="{_TEAL}"/>
    </svg>''',

    "barcode_scan_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
        <path d="M3 7.5V5.5A2.5 2.5 0 0 1 5.5 3h2"/>
        <path d="M16.5 3h2A2.5 2.5 0 0 1 21 5.5v2"/>
        <path d="M21 16.5v2a2.5 2.5 0 0 1-2.5 2.5h-2"/>
        <path d="M7.5 21h-2A2.5 2.5 0 0 1 3 18.5v-2"/>
        <line x1="7" y1="8" x2="7" y2="16"/>
        <line x1="10.3" y1="8" x2="10.3" y2="16"/>
        <line x1="13.7" y1="8" x2="13.7" y2="16"/>
        <line x1="17" y1="8" x2="17" y2="16"/>
    </svg>''',

    "wrench_sav": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" fill="{_TEAL_FILL}"/>
    </svg>''',

    "truck_delivery": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="1" y="4" width="14" height="12" rx="2" fill="{_TEAL_FILL}"/>
        <polygon points="15 8.5 19.5 8.5 22.5 11.5 22.5 16 15 16 15 8.5" fill="{_SLATE_FILL}" stroke="{_SLATE}"/>
        <circle cx="5.5" cy="18.5" r="2.4" fill="#FFFFFF" stroke="{_SLATE}"/>
        <circle cx="18.2" cy="18.5" r="2.4" fill="#FFFFFF" stroke="{_SLATE}"/>
    </svg>''',

    "truck_delivery_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="1" y="4" width="14" height="12" rx="2"/>
        <polygon points="15 8.5 19.5 8.5 22.5 11.5 22.5 16 15 16 15 8.5"/>
        <circle cx="5.5" cy="18.5" r="2.4"/>
        <circle cx="18.2" cy="18.5" r="2.4"/>
    </svg>''',

    "shield_admin": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" fill="{_TEAL_FILL}"/>
        <polyline points="9 12 11 14.2 15.5 9.5"/>
    </svg>''',

    "shield_admin_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
        <polyline points="9 12 11 14.2 15.5 9.5"/>
    </svg>''',

    "return_arrow": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="9 14 4 9 9 4"/>
        <path d="M20 20v-7a4 4 0 0 0-4-4H4" stroke="{_SLATE}"/>
    </svg>''',

    "return_arrow_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="9 14 4 9 9 4"/>
        <path d="M20 20v-7a4 4 0 0 0-4-4H4"/>
    </svg>''',

    # 16: Clients
    "clients": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <circle cx="12" cy="10.5" r="4.8" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <path d="M4.5 26.5v-1.5a7.5 7.5 0 0 1 15 0v1.5" fill="none" stroke="{_SLATE}" stroke-width="2.1" stroke-linecap="round"/>
        <circle cx="22.5" cy="11.5" r="3.4" fill="{_SLATE_FILL}" stroke="{_TEAL_DARK}" stroke-width="1.9"/>
        <path d="M19.5 26v-1a4.8 4.8 0 0 1 7.5-3.5" fill="none" stroke="{_TEAL_DARK}" stroke-width="1.9" stroke-linecap="round"/>
    </svg>''',

    "add_client": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <circle cx="12" cy="10.5" r="4.8" fill="{_TEAL_FILL}" stroke="{_TEAL_DARK}" stroke-width="2.1"/>
        <path d="M4.5 26.5v-1.5a7.5 7.5 0 0 1 15 0v1.5" fill="none" stroke="{_SLATE}" stroke-width="2.1" stroke-linecap="round"/>
        <circle cx="23.5" cy="20.5" r="6.2" fill="{_TEAL}"/>
        <line x1="23.5" y1="17" x2="23.5" y2="24" stroke="#FFFFFF" stroke-width="2.1" stroke-linecap="round"/>
        <line x1="20" y1="20.5" x2="27" y2="20.5" stroke="#FFFFFF" stroke-width="2.1" stroke-linecap="round"/>
    </svg>''',

    "edit": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M11 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-6"/>
        <path d="M18.5 2.5a2.1 2.1 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" fill="{_TEAL_FILL}"/>
    </svg>''',

    # Payment Methods
    "pay_cash": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="2" y="6" width="20" height="12" rx="2.5" fill="{_TEAL_FILL}"/>
        <circle cx="12" cy="12" r="2.8" fill="#FFFFFF" stroke="{_TEAL_DARK}"/>
        <line x1="5.5" y1="9.5" x2="5.5" y2="14.5" stroke="{_SLATE}"/>
        <line x1="18.5" y1="9.5" x2="18.5" y2="14.5" stroke="{_SLATE}"/>
    </svg>''',

    "pay_baridimob": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="6" y="2" width="12" height="20" rx="3" fill="{_TEAL_FILL}"/>
        <line x1="10" y1="18" x2="14" y2="18" stroke="{_SLATE}"/>
        <path d="M9.5 10.5l2 2 3.5-4" stroke="{_TEAL_DARK}" stroke-width="2.2"/>
    </svg>''',

    "pay_tpe": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="2" y="5" width="20" height="14" rx="2.8" fill="{_TEAL_FILL}"/>
        <line x1="2" y1="10" x2="22" y2="10" stroke="{_SLATE}" stroke-width="2.2"/>
        <rect x="5" y="13.5" width="5" height="2.6" rx="0.8" fill="{_TEAL_DARK}" stroke="none"/>
    </svg>''',

    "pay_ccp": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="3" y="4" width="18" height="16" rx="2.8" fill="{_TEAL_FILL}"/>
        <line x1="7" y1="9" x2="17" y2="9" stroke="{_SLATE}"/>
        <line x1="7" y1="13" x2="13" y2="13" stroke="{_TEAL_DARK}"/>
        <line x1="14.5" y1="15.5" x2="17.5" y2="15.5" stroke="{_SLATE}"/>
    </svg>''',

    # Treasury
    "treasury": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="2" y="4" width="20" height="16" rx="3" fill="{_TEAL_FILL}"/>
        <path d="M6 12h12" stroke="{_SLATE}"/>
        <path d="M9 8.5l3-2.5 3 2.5" stroke="{_TEAL_DARK}"/>
        <path d="M9 15.5l3 2.5 3-2.5" stroke="{_TEAL_DARK}"/>
    </svg>''',

    # Analytics & Dashboard
    "profit_chart": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="3" y="13" width="4" height="8" rx="1.4" fill="{_TEAL_SOFT}"/>
        <rect x="10" y="9" width="4" height="12" rx="1.4" fill="{_TEAL_FILL}"/>
        <rect x="17" y="4" width="4" height="17" rx="1.4" fill="{_GREEN_FILL}" stroke="{_GREEN}"/>
        <polyline points="3 9 10 5.5 16 2.5" stroke="{_GREEN}" stroke-width="2.2"/>
    </svg>''',

    "consumption": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_BLUE}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="22 12 18 12 15 20.5 9 3.5 6 12 2 12"/>
    </svg>''',

    "valuation": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <ellipse cx="12" cy="6" rx="8" ry="3" fill="{_TEAL_FILL}"/>
        <path d="M4 6v6c0 1.66 3.58 3 8 3s8-1.34 8-3V6"/>
        <path d="M4 12v6c0 1.66 3.58 3 8 3s8-1.34 8-3v-6" stroke="{_SLATE}"/>
    </svg>''',

    "waste_bin": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_RED}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="3 6 5 6 21 6"/>
        <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" fill="{_RED_FILL}"/>
        <path d="M10 11v6M14 11v6"/>
        <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>
    </svg>''',

    "trophy_best": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_GREEN}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/>
        <path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/>
        <path d="M4 22h16"/>
        <path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/>
        <path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/>
        <path d="M18 2H6v7a6 6 0 0 0 12 0V2z" fill="{_GREEN_FILL}"/>
    </svg>''',

    "calendar": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="3" y="4" width="18" height="18" rx="3" fill="{_TEAL_FILL}"/>
        <line x1="16" y1="2" x2="16" y2="6" stroke="{_SLATE}"/>
        <line x1="8" y1="2" x2="8" y2="6" stroke="{_SLATE}"/>
        <line x1="3" y1="10" x2="21" y2="10" stroke="{_SLATE}"/>
    </svg>''',

    # Master Data
    "box_product": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" fill="{_TEAL_FILL}"/>
        <polyline points="3.3 7 12 12 20.7 7" stroke="{_SLATE}"/>
        <line x1="12" y1="22" x2="12" y2="12" stroke="{_SLATE}"/>
    </svg>''',

    "tag_family": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z" fill="{_TEAL_FILL}"/>
        <circle cx="7" cy="7" r="1.6" fill="{_SLATE}" stroke="none"/>
    </svg>''',

    "package_unit": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="3" y="3" width="18" height="18" rx="3" fill="{_TEAL_FILL}"/>
        <line x1="3" y1="9" x2="21" y2="9" stroke="{_SLATE}"/>
        <line x1="9" y1="21" x2="9" y2="9" stroke="{_SLATE}"/>
    </svg>''',

    "supplier": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M3 21h18" stroke="{_SLATE}"/>
        <path d="M5 21V7l8-4v18" fill="{_TEAL_FILL}"/>
        <path d="M19 21V11l-6-4" stroke="{_SLATE}"/>
        <line x1="9" y1="10" x2="9" y2="10.01" stroke="{_SLATE}" stroke-width="2.6"/>
        <line x1="9" y1="14" x2="9" y2="14.01" stroke="{_SLATE}" stroke-width="2.6"/>
    </svg>''',

    "brand_badge": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="8" r="6" fill="{_TEAL_FILL}"/>
        <path d="M15.48 12.9L17 22l-5-3-5 3 1.52-9.1" stroke="{_SLATE}"/>
    </svg>''',

    "cpu_automate": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="5" y="5" width="14" height="14" rx="3" fill="{_TEAL_FILL}"/>
        <rect x="9" y="9" width="6" height="6" rx="1" stroke="{_SLATE}"/>
        <line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/>
        <line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/>
        <line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="14" x2="23" y2="14"/>
        <line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="14" x2="4" y2="14"/>
    </svg>''',

    "location_pin": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z" fill="{_TEAL_FILL}"/>
        <circle cx="12" cy="10" r="3" stroke="{_SLATE}"/>
    </svg>''',

    "palette_color": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="13.5" cy="6.5" r="1.3" fill="{_RED}" stroke="none"/>
        <circle cx="17.5" cy="10.5" r="1.3" fill="{_AMBER}" stroke="none"/>
        <circle cx="8.5" cy="7.5" r="1.3" fill="{_BLUE}" stroke="none"/>
        <circle cx="6.5" cy="12.5" r="1.3" fill="{_GREEN}" stroke="none"/>
        <path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.93 0 1.65-.75 1.65-1.69 0-.44-.18-.84-.44-1.13-.29-.29-.44-.65-.44-1.12a1.64 1.64 0 0 1 1.67-1.67h2c3.05 0 5.56-2.5 5.56-5.55C21.97 6.01 17.46 2 12 2z" fill="{_TEAL_SOFT}"/>
    </svg>''',

    # Procurement & Stock
    "order_doc": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" fill="{_TEAL_FILL}"/>
        <rect x="8" y="2" width="8" height="4" rx="1.5" stroke="{_SLATE}"/>
        <line x1="8" y1="11" x2="16" y2="11" stroke="{_SLATE}"/>
        <line x1="8" y1="15" x2="13" y2="15"/>
    </svg>''',

    "receipt_in": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/>
        <path d="M5.45 5.11L2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z" fill="{_TEAL_FILL}"/>
        <line x1="12" y1="2" x2="12" y2="10" stroke="{_GREEN}"/>
        <polyline points="9 7 12 10 15 7" stroke="{_GREEN}"/>
    </svg>''',

    "transfer_arrows": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="17 1 21 5 17 9"/>
        <path d="M3 11V9a4 4 0 0 1 4-4h14"/>
        <polyline points="7 23 3 19 7 15" stroke="{_SLATE}"/>
        <path d="M21 13v2a4 4 0 0 1-4 4H3" stroke="{_SLATE}"/>
    </svg>''',

    # Settings
    "lab_info": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="4" y="2" width="16" height="20" rx="3" fill="{_TEAL_FILL}"/>
        <line x1="9" y1="6" x2="15" y2="6" stroke="{_SLATE}"/>
        <line x1="9" y1="10" x2="15" y2="10" stroke="{_SLATE}"/>
        <line x1="9" y1="14" x2="12" y2="14"/>
        <rect x="9" y="18" width="6" height="4" stroke="{_SLATE}"/>
    </svg>''',

    "cloud_backup": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z" fill="{_TEAL_FILL}"/>
        <polyline points="12 12 12 17" stroke="{_SLATE}"/>
        <polyline points="9.5 14.5 12 12 14.5 14.5" stroke="{_SLATE}"/>
    </svg>''',

    "database_icon": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <ellipse cx="12" cy="5" rx="9" ry="3" fill="{_TEAL_FILL}"/>
        <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" stroke="{_SLATE}"/>
        <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>
    </svg>''',

    "label_tag": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="2" y="5" width="20" height="14" rx="3" fill="{_TEAL_FILL}"/>
        <line x1="6" y1="9" x2="6" y2="15" stroke="{_SLATE}"/>
        <line x1="9" y1="9" x2="9" y2="15"/>
        <line x1="13" y1="9" x2="13" y2="15" stroke="{_SLATE}"/>
        <line x1="17" y1="9" x2="17" y2="15"/>
    </svg>''',

    "receipt_thermal": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1-2-1z" fill="{_TEAL_FILL}"/>
        <line x1="8" y1="8" x2="16" y2="8" stroke="{_SLATE}"/>
        <line x1="8" y1="12" x2="16" y2="12" stroke="{_SLATE}"/>
        <line x1="8" y1="16" x2="12" y2="16"/>
    </svg>''',

    "pdf_doc": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_RED}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" fill="{_RED_FILL}"/>
        <polyline points="14 2 14 8 20 8"/>
        <line x1="8" y1="13" x2="16" y2="13"/>
        <line x1="8" y1="17" x2="13" y2="17"/>
    </svg>''',

    "pdf_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
        <polyline points="14 2 14 8 20 8"/>
        <line x1="8" y1="13" x2="16" y2="13"/>
        <line x1="8" y1="17" x2="13" y2="17"/>
    </svg>''',

    "excel_doc": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_GREEN}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" fill="{_GREEN_FILL}"/>
        <polyline points="14 2 14 8 20 8"/>
        <line x1="8" y1="13" x2="16" y2="13"/>
        <line x1="8" y1="17" x2="16" y2="17"/>
        <line x1="12" y1="11" x2="12" y2="19"/>
    </svg>''',

    "stock_out": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" fill="{_TEAL_FILL}"/>
        <polyline points="16 17 21 12 16 7" stroke="{_SLATE}"/>
        <line x1="21" y1="12" x2="9" y2="12" stroke="{_SLATE}"/>
    </svg>''',

    "stock_adjust": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <line x1="4" y1="7" x2="20" y2="7" stroke="{_SLATE}"/>
        <circle cx="9" cy="7" r="2.6" fill="{_TEAL_FILL}"/>
        <line x1="4" y1="17" x2="20" y2="17" stroke="{_SLATE}"/>
        <circle cx="15" cy="17" r="2.6" fill="{_TEAL_FILL}"/>
        <line x1="4" y1="12" x2="20" y2="12" stroke="{_TEAL}"/>
    </svg>''',

    "terminal_logs": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="2" y="4" width="20" height="16" rx="3" fill="{_TEAL_FILL}"/>
        <polyline points="6 9 10 12 6 15" stroke="{_SLATE}"/>
        <line x1="12" y1="15" x2="18" y2="15" stroke="{_TEAL_DARK}"/>
    </svg>''',

    # Common Actions
    "plus_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
        <line x1="12" y1="5" x2="12" y2="19"/>
        <line x1="5" y1="12" x2="19" y2="12"/>
    </svg>''',

    "plus_teal": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_TEAL_DARK}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
        <line x1="12" y1="5" x2="12" y2="19"/>
        <line x1="5" y1="12" x2="19" y2="12"/>
    </svg>''',

    "save_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
        <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>
        <polyline points="17 21 17 13 7 13 7 21"/>
        <polyline points="7 3 7 8 15 8"/>
    </svg>''',

    "check_white": '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="20 6 9 17 4 12"/>
    </svg>''',

    "close_slate": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{_SLATE}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
        <line x1="18" y1="6" x2="6" y2="18"/>
        <line x1="6" y1="6" x2="18" y2="18"/>
    </svg>''',
}


def get_duotone_icon(
    name: str,
    arg1: Optional[object] = None,
    arg2: Optional[str] = None,
    size: int = 64,
) -> QIcon:
    """Returns a cached high-resolution QIcon in the modern rounded duotone theme."""
    if isinstance(arg1, int):
        size = arg1
    cache_key = f"{name}_{size}"
    if cache_key in _icon_cache:
        return _icon_cache[cache_key]

    svg_content = DUOTONE_SVGS.get(name)
    if not svg_content:
        return QIcon()

    render_size = max(int(size), 32)
    renderer = QSvgRenderer(QByteArray(svg_content.encode("utf-8")))
    pixmap = QPixmap(render_size, render_size)
    pixmap.fill(Qt.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    renderer.render(painter)
    painter.end()

    icon = QIcon(pixmap)
    if name.endswith("_white") or name == "fifo_alloc":
        disabled_pm = QPixmap(render_size, render_size)
        disabled_pm.fill(Qt.transparent)
        dp = QPainter(disabled_pm)
        dp.drawPixmap(0, 0, pixmap)
        dp.setCompositionMode(QPainter.CompositionMode_SourceIn)
        dp.fillRect(disabled_pm.rect(), QColor("#64748B"))
        dp.end()
        icon.addPixmap(disabled_pm, QIcon.Disabled, QIcon.Off)

    _icon_cache[cache_key] = icon
    return icon


def get_reclamation_icon() -> QIcon:
    """Compatibility helper for existing reclamation views."""
    return get_duotone_icon("reclamations", 32)


def get_trash_icon(size: int = 24) -> QIcon:
    """Returns a vector trash / delete icon."""
    return get_duotone_icon("trash", size)


def get_warning_icon(size: int = 24) -> QIcon:
    """Returns a vector warning / alert icon."""
    return get_duotone_icon("alert_warning", size)


def get_edit_lots_icon(size: int = 24) -> QIcon:
    """Returns a vector edit lots / box icon."""
    return get_duotone_icon("edit_lots", size)


def get_colored_tile_icon(name: str, bg_hex: str, size: int = 64, fg_hex: str = "#FFFFFF") -> QIcon:
    """
    Modern SaaS-style rounded-square colored badge icon with a crisp white vector glyph inside.
    Uses QtSvgRenderer + CompositionMode_SourceIn to recolor the glyph cleanly onto a rounded tile.
    """
    cache_key = f"tile:{name}:{bg_hex}:{fg_hex}:{size}"
    if cache_key in _icon_cache:
        return _icon_cache[cache_key]

    from PySide6.QtCore import QRectF
    render_size = max(size, 64)
    tile = QPixmap(render_size, render_size)
    tile.fill(Qt.transparent)

    # 1. Draw rounded square colored background
    p = QPainter(tile)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    radius = render_size * 0.26
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(bg_hex))
    p.drawRoundedRect(QRectF(0, 0, render_size, render_size), radius, radius)

    # 2. Render SVG as crisp white outline glyph (strip soft duotone background fills first)
    svg_data = DUOTONE_SVGS.get(name) or DUOTONE_SVGS.get("dashboard")
    glyph_size = int(render_size * 0.64)
    glyph_pm = QPixmap(glyph_size, glyph_size)
    glyph_pm.fill(Qt.transparent)
    if svg_data:
        clean_svg = svg_data
        for fill_hex in (_TEAL_FILL, _TEAL_SOFT, _SLATE_FILL, _RED_FILL, _GREEN_FILL, "#FFFFFF", "#ffffff"):
            clean_svg = clean_svg.replace(f'fill="{fill_hex}"', 'fill="none"')
        for stroke_hex in (_TEAL, _TEAL_DARK, _SLATE, _RED, _GREEN, _BLUE, _AMBER, "#0E7471", "#0F172A", "#1E293B", "#475569", "#64748B"):
            clean_svg = clean_svg.replace(f'stroke="{stroke_hex}"', f'stroke="{fg_hex}"')
            clean_svg = clean_svg.replace(f'fill="{stroke_hex}"', f'fill="{fg_hex}"')
        renderer = QSvgRenderer(QByteArray(clean_svg.encode("utf-8")))
        gp = QPainter(glyph_pm)
        gp.setRenderHint(QPainter.Antialiasing)
        gp.setRenderHint(QPainter.SmoothPixmapTransform)
        renderer.render(gp)
        gp.end()

    offset = (render_size - glyph_size) // 2
    p.drawPixmap(offset, offset, glyph_pm)
    p.end()

    icon = QIcon(tile)
    _icon_cache[cache_key] = icon
    return icon


def apply_button_icon(button, icon_name: str, size: int = 16) -> None:
    """Applies a crisp cached duotone vector icon with standard QSize to any QAbstractButton."""
    from PySide6.QtCore import QSize
    button.setIcon(get_duotone_icon(icon_name, size))
    button.setIconSize(QSize(size, size))
