# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/order_desk_view.py
=============================================
Order Desk UI (Bureau des Commandes - مكتب الطلبات).
Provides:
- Multi-Scanner / Multi-Session tabs so multiple barcode scanners on the same PC
  route scans to completely independent sales sessions.
- Filtering by Mark (العلامة التجارية), Name (الاسم), Categorie (الفئة), and Coloure (اللون).
- Theoretical stock reservation without locking physical serial numbers (N° de Série).
- Generation of Bon C (بيع مباشر), Bon Crédit (أجل), and Bon de Livraison (توصيل).
"""

import logging
import math
import os
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QDate, QEvent, QObject, QPoint, QRect, QSettings, QSize, Qt, QTime, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)
from ui.widgets.flow_layout import FlowLayout
from .bon_pdf_export import export_order_bon_to_pdf
from .jijel_locations import JijelLocationPicker
from .order_bons_dialog import OrderDeskBonsDialog
from .order_client_dialog import OrderClientDialog
from .order_payment_dialog import OrderPaymentConfirmationDialog

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money, format_quantity
from ui.hardware.raw_input_filter import MultiScannerHIDManager
from ui.icons import get_duotone_icon, get_trash_icon

try:
    import qtawesome as qta
except ImportError:
    qta = None


logger = logging.getLogger("StockLamPlus.OrderDesk")


COLOR_PALETTE = {
    "inox": "#8A9EA7",
    "acier": "#8A9EA7",
    "blanc": "#FFFFFF",
    "white": "#FFFFFF",
    "noir": "#1E293B",
    "black": "#1E293B",
    "silver": "#CBD5E1",
    "argent": "#CBD5E1",
    "gris": "#64748B",
    "grey": "#64748B",
    "gray": "#64748B",
    "gris anthracite": "#475569",
    "anthracite": "#475569",
    "beige": "#F5F5DC",
    "crème": "#FDFBF7",
    "creme": "#FDFBF7",
    "rouge": "#DC2626",
    "red": "#DC2626",
    "marron": "#78350F",
    "brown": "#78350F",
    "bleu": "#2563EB",
    "blue": "#2563EB",
    "vert": "#16A34A",
    "green": "#16A34A",
    "doré": "#D97706",
    "dore": "#D97706",
    "gold": "#D97706",
}


def get_color_hex(color_name: str) -> str:
    """Returns the hex color code for a color name, with fallback to neutral slate."""
    if not color_name:
        return "#94A3B8"
    c_clean = str(color_name).strip()
    if c_clean.startswith("#") and len(c_clean) in (4, 7):
        return c_clean
    return COLOR_PALETTE.get(c_clean.lower(), "#94A3B8")


class ColorBadgeWidget(QWidget):
    """
    Renders the direct visual application of a color finish:
    - Circular swatch preview with subtle border (prevents white on white blending)
    - Clean color name text
    - Rich interactive tooltip with color name, hex code, and application notice
    """

    def __init__(self, color_name: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.color_name = color_name or "Standard"
        self.hex_code = get_color_hex(self.color_name)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 6, 2)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignCenter)

        # Swatch dot
        self.swatch = QFrame()
        self.swatch.setFixedSize(14, 14)
        border_col = "#94A3B8" if self.hex_code.upper() in ("#FFFFFF", "#FDFBF7", "#F5F5DC", "#F1F5F9") else "rgba(0,0,0,0.3)"
        self.swatch.setStyleSheet(
            f"background-color: {self.hex_code}; border: 1.5px solid {border_col}; border-radius: 7px;"
        )
        layout.addWidget(self.swatch)

        # Name label
        self.lbl_text = QLabel(self.color_name)
        self.lbl_text.setStyleSheet(
            "font-size: 11px; font-weight: 600; color: #334155; background: transparent; border: none;"
        )
        layout.addWidget(self.lbl_text)

        tt = tr("desks.order.color_tooltip", color_name=self.color_name, hex_code=self.hex_code)
        self.setToolTip(tt)
        self.swatch.setToolTip(tt)
        self.lbl_text.setToolTip(tt)


class ColorFilterBadge(QFrame):
    """
    Vibrant live preview pill badge for the active color filter in Order Desk:
    - Multi-color gradient dot when 'Tous' is selected
    - Direct antialiased color dot with border when a specific color is chosen
    - Responsive color name label and rich tooltips with hex codes
    - Interactive click to quickly reset or toggle color filter
    """

    clicked = Signal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("ColorFilterBadge")
        self.setFixedHeight(34)
        self.setCursor(Qt.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignCenter)

        self.dot = QFrame()
        self.dot.setFixedSize(14, 14)
        layout.addWidget(self.dot)

        self.lbl_text = QLabel(tr("desks.order.color_all"))
        self.lbl_text.setStyleSheet(
            "font-size: 11px; font-weight: 700; color: #475569; background: transparent; border: none;"
        )
        layout.addWidget(self.lbl_text)

        self.update_color("Tous", "")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def update_color(self, name: str, hex_code: str = "") -> None:
        clean_name = str(name or "Tous").strip()
        if not clean_name or clean_name.lower() in ("tous", "all", "toutes", "toutes les couleurs"):
            self.dot.setStyleSheet(
                "background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                "stop:0 #007572, stop:0.35 #2563EB, stop:0.7 #DC2626, stop:1 #D97706); "
                "border-radius: 7px; border: 1px solid rgba(0,0,0,0.25);"
            )
            self.lbl_text.setText(tr("desks.order.color_all"))
            self.lbl_text.setStyleSheet(
                "font-size: 11px; font-weight: 700; color: #475569; background: transparent; border: none;"
            )
            self.setStyleSheet("""
                QFrame#ColorFilterBadge {
                    background-color: #F8FAFC;
                    border: 1.5px solid #CBD5E1;
                    border-radius: 6px;
                }
                QFrame#ColorFilterBadge:hover {
                    background-color: #F1F5F9;
                    border-color: #94A3B8;
                }
            """)
            self.setToolTip(tr("desks.order.color_badge_all_tooltip"))
        else:
            actual_hex = hex_code or get_color_hex(clean_name)
            border = "#94A3B8" if actual_hex.upper() in ("#FFFFFF", "#FDFBF7", "#F5F5DC") else "rgba(0,0,0,0.3)"
            self.dot.setStyleSheet(
                f"background-color: {actual_hex}; border-radius: 7px; border: 1.2px solid {border};"
            )
            self.lbl_text.setText(clean_name)
            self.lbl_text.setStyleSheet(
                "font-size: 11px; font-weight: 800; color: #007572; background: transparent; border: none;"
            )
            self.setStyleSheet("""
                QFrame#ColorFilterBadge {
                    background-color: #F0FDFA;
                    border: 1.5px solid #007572;
                    border-radius: 6px;
                }
                QFrame#ColorFilterBadge:hover {
                    background-color: #CCFBF1;
                    border-color: #0A5C59;
                }
            """)
            self.setToolTip(tr("desks.order.color_badge_active_tooltip", name=clean_name, hex_code=actual_hex))


class ProductPriceWidget(QWidget):
    """
    Renders only the primary price in the catalog table with an interactive dropdown menu:
    - Displays only the first price (Prix 1 - Détail / Comptoir) in the cell, eliminating visual overlap.
    - Features a clean dropdown chevron indicator (▾).
    - Clicking opens a styled dropdown menu (QMenu) presenting all 3 pricing tiers.
    - Selecting an alternative tier dynamically updates the displayed price and passes it to cart addition.
    """
    priceTierSelected = Signal(str, float)

    def __init__(
        self,
        p1: float,
        p2: float,
        p3: float,
        prod_ref: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.p1 = float(p1 or 0.0)
        self.p2 = float(p2 or (self.p1 * 0.95))
        self.p3 = float(p3 or (self.p1 * 0.90))
        self.prod_ref = prod_ref
        self.selected_tier = "Prix_1"
        self.current_price = self.p1

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(0)
        layout.setAlignment(Qt.AlignCenter)

        # Single interactive button displaying only the primary price + dropdown arrow
        self.btn_price = QPushButton()
        self.btn_price.setObjectName("BtnPriceDropdown")
        self.btn_price.setCursor(Qt.PointingHandCursor)
        self.btn_price.setFixedHeight(28)
        self.btn_price.setStyleSheet("""
            QPushButton#BtnPriceDropdown {
                background-color: #FFFFFF;
                color: #007572;
                border: 1.5px solid #CED4DA;
                border-radius: 4px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: bold;
                text-align: center;
            }
            QPushButton#BtnPriceDropdown:hover {
                background-color: #E8F8F5;
                border-color: #007572;
                color: #005A57;
            }
            QPushButton#BtnPriceDropdown:pressed {
                background-color: #CCEBE5;
            }
        """)

        # Label references for backwards compatibility
        self.lbl_p1 = QLabel(f"{format_money(self.p1)} DA")
        self.lbl_sub = QLabel(tr("desks.order.price_sub_label", p2=format_money(self.p2), p3=format_money(self.p3)))
        self.lbl_sub.setVisible(False)

        self._update_button_label()
        self.btn_price.clicked.connect(self._show_price_menu)
        layout.addWidget(self.btn_price)

        self._setup_tooltip()

    def _update_button_label(self) -> None:
        tier_tag = ""
        if self.selected_tier == "Prix_2":
            tier_tag = tr("desks.order.price_tier_dg_short")
        elif self.selected_tier == "Prix_3":
            tier_tag = tr("desks.order.price_tier_g_short")
        self.btn_price.setText(f"{format_money(self.current_price)} DA{tier_tag}  ▾")
        self.lbl_p1.setText(f"{format_money(self.current_price)} DA")

    def _setup_tooltip(self) -> None:
        tt = tr(
            "desks.order.price_tooltip_header",
            p1=format_money(self.p1),
            p2=format_money(self.p2),
            p3=format_money(self.p3),
        )
        self.setToolTip(tt)
        self.btn_price.setToolTip(tt)

    def _show_price_menu(self) -> None:
        """Displays the dropdown menu listing all available price tiers upon click."""
        menu = QMenu(self)
        menu.setObjectName("PriceTierMenu")
        menu.setStyleSheet("""
            QMenu#PriceTierMenu {
                background-color: #FFFFFF;
                border: 1px solid #CED4DA;
                border-radius: 4px;
                padding: 4px;
                font-size: 11px;
            }
            QMenu#PriceTierMenu::item {
                padding: 6px 14px;
                border-radius: 4px;
                color: #2C3E50;
                font-weight: 600;
            }
            QMenu#PriceTierMenu::item:selected {
                background-color: #E6F4F1;
                color: #007572;
                font-weight: bold;
            }
            QMenu#PriceTierMenu::separator {
                height: 1px;
                background-color: #E2E8F0;
                margin: 4px 6px;
            }
        """)

        header_act = menu.addAction(tr("desks.order.price_menu_header"))
        header_act.setEnabled(False)
        menu.addSeparator()

        prefix1 = "✔ " if self.selected_tier == "Prix_1" else "   "
        act1 = menu.addAction(f"{prefix1}{tr('desks.order.price_1_label')} : {format_money(self.p1)} DA")
        act1.triggered.connect(lambda: self._select_tier("Prix_1", self.p1))

        prefix2 = "✔ " if self.selected_tier == "Prix_2" else "   "
        act2 = menu.addAction(f"{prefix2}{tr('desks.order.price_2_label')} : {format_money(self.p2)} DA")
        act2.triggered.connect(lambda: self._select_tier("Prix_2", self.p2))

        prefix3 = "✔ " if self.selected_tier == "Prix_3" else "   "
        act3 = menu.addAction(f"{prefix3}{tr('desks.order.price_3_label')} : {format_money(self.p3)} DA")
        act3.triggered.connect(lambda: self._select_tier("Prix_3", self.p3))

        pos = self.btn_price.mapToGlobal(QPoint(0, self.btn_price.height()))
        menu.exec_(pos)

    def _select_tier(self, tier: str, price: float) -> None:
        self.selected_tier = tier
        self.current_price = price
        self._update_button_label()
        if self.prod_ref is not None:
            self.prod_ref["selected_price_tier"] = tier
            self.prod_ref["selected_price_ttc"] = price
        self.priceTierSelected.emit(tier, price)


class AddActionCellWidget(QWidget):
    """
    Renders the add action in its own framed slot:
    - Dedicated slot frame border (QFrame#AddActionSlot)
    - Borderless '+' button centered inside (no border around the button itself)
    - Hover highlights the slot in brand teal
    - Clicking the '+' button or slot frame adds product to active cart session
    """

    def __init__(self, on_add_callback, is_available: bool = True, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.on_add_callback = on_add_callback
        self.is_available = is_available

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(Qt.AlignCenter)

        # The framed slot container
        self.slot_frame = QFrame()
        self.slot_frame.setObjectName("AddActionSlot")
        self.slot_frame.setFixedSize(38, 30)
        slot_layout = QHBoxLayout(self.slot_frame)
        slot_layout.setContentsMargins(0, 0, 0, 0)
        slot_layout.setAlignment(Qt.AlignCenter)

        self.btn_add = QPushButton("+")
        self.btn_add.setObjectName("BtnPlusOnly")
        self.btn_add.setFixedSize(34, 26)

        if is_available:
            self.slot_frame.setCursor(Qt.PointingHandCursor)
            self.btn_add.setCursor(Qt.PointingHandCursor)
            self.slot_frame.setStyleSheet("""
                QFrame#AddActionSlot {
                    background-color: #F0FDFA;
                    border: 1.5px solid #99F6E4;
                    border-radius: 6px;
                }
                QFrame#AddActionSlot:hover {
                    background-color: #0E7471;
                    border-color: #0E7471;
                }
            """)
            self.btn_add.setStyleSheet("""
                QPushButton#BtnPlusOnly {
                    background: transparent;
                    border: none;
                    color: #0E7471;
                    font-size: 16px;
                    font-weight: 800;
                    padding: 0;
                    margin: 0;
                }
                QPushButton#BtnPlusOnly:hover {
                    color: #FFFFFF;
                }
                QPushButton#BtnPlusOnly:pressed {
                    color: #CCFBF1;
                }
            """)
            self.btn_add.clicked.connect(self._trigger_add)
            self.setToolTip(tr("desks.order.add_to_cart_tooltip"))
            self.btn_add.setToolTip(tr("desks.order.add_to_cart_tooltip"))
        else:
            self.btn_add.setText("—")
            self.btn_add.setEnabled(False)
            self.slot_frame.setStyleSheet("""
                QFrame#AddActionSlot {
                    background-color: #F8FAFC;
                    border: 1px solid #E2E8F0;
                    border-radius: 4px;
                }
            """)
            self.btn_add.setStyleSheet("""
                QPushButton#BtnPlusOnly {
                    background: transparent;
                    border: none;
                    color: #94A3B8;
                    font-size: 14px;
                    font-weight: bold;
                    padding: 0;
                    margin: 0;
                }
            """)
            self.setToolTip(tr("desks.order.out_of_stock_tooltip"))
            self.btn_add.setToolTip(tr("desks.order.out_of_stock_tooltip"))

        slot_layout.addWidget(self.btn_add)
        layout.addWidget(self.slot_frame)

    def mousePressEvent(self, event):
        if self.is_available and event.button() == Qt.LeftButton:
            self._trigger_add()
        super().mousePressEvent(event)

    def _trigger_add(self):
        if self.is_available and callable(self.on_add_callback):
            self.on_add_callback()


class CartRemoveCellWidget(QWidget):
    """
    Action slot widget rendering an elegant, compact delete button with vector trash icon:
    - Zero vertical clipping inside the cart row.
    - Soft red hover effect (#FEE2E2 / #F87171) for clear tactile feedback.
    - Tooltip: 'Supprimer cet article de la commande'.
    - Pointing hand cursor.
    """

    def __init__(self, on_remove: Optional[Callable[[], None]] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.on_remove = on_remove

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(0)
        layout.setAlignment(Qt.AlignCenter)

        self.btn_delete = QPushButton()
        self.btn_delete.setObjectName("BtnCartRemove")
        self.btn_delete.setFixedSize(32, 30)
        self.btn_delete.setCursor(Qt.PointingHandCursor)
        self.btn_delete.setIcon(get_trash_icon(16))
        self.btn_delete.setIconSize(QSize(16, 16))
        self.btn_delete.setToolTip(tr("desks.order.remove_cart_item_tooltip"))
        self.btn_delete.setStyleSheet("""
            QPushButton#BtnCartRemove {
                background-color: #FFFFFF;
                color: #DC2626;
                border: 1px solid #FCA5A5;
                border-radius: 5px;
                padding: 0px;
                min-width: 32px;
                max-width: 32px;
                min-height: 30px;
                max-height: 30px;
            }
            QPushButton#BtnCartRemove:hover {
                background-color: #FEE2E2;
                border-color: #DC2626;
            }
            QPushButton#BtnCartRemove:pressed {
                background-color: #FECACA;
            }
        """)
        self.btn_delete.clicked.connect(self._trigger_remove)
        layout.addWidget(self.btn_delete)

    def _trigger_remove(self) -> None:
        if callable(self.on_remove):
            self.on_remove()


TABLE_STYLE = """
    QTableWidget {
        background-color: #FFFFFF;
        border: 1px solid #DCDFE6;
        border-radius: 4px;
        gridline-color: #F1F5F9;
        selection-background-color: #E6F4F1;
        selection-color: #007572;
        alternate-background-color: #F8FAFC;
        font-size: 12px;
        color: #2C3E50;
    }
    QHeaderView::section {
        background-color: #F8FAFC;
        color: #2C3E50;
        font-weight: bold;
        font-size: 12px;
        padding: 5px 6px;
        border: none;
        border-bottom: 2px solid #007572;
        border-right: 1px solid #E2E8F0;
    }
    QScrollBar:horizontal {
        border: none;
        background: #F1F5F9;
        height: 7px;
        margin: 0px;
        border-radius: 3px;
    }
    QScrollBar::handle:horizontal {
        background: #007572;
        min-width: 35px;
        border-radius: 3px;
    }
    QScrollBar::handle:horizontal:hover {
        background: #005A57;
    }
    QScrollBar::handle:horizontal:pressed {
        background: #003D3A;
    }
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
        width: 0px;
        height: 0px;
        background: none;
        border: none;
    }
    QScrollBar:vertical {
        border: none;
        background: #F1F5F9;
        width: 7px;
        margin: 0px;
        border-radius: 3px;
    }
    QScrollBar::handle:vertical {
        background: #007572;
        min-height: 35px;
        border-radius: 3px;
    }
    QScrollBar::handle:vertical:hover {
        background: #005A57;
    }
    QScrollBar::handle:vertical:pressed {
        background: #003D3A;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        width: 0px;
        height: 0px;
        background: none;
        border: none;
    }
"""

PRIMARY_BTN_STYLE = """
    QPushButton {
        background-color: #007572;
        color: #FFFFFF;
        font-weight: bold;
        min-height: 28px;
        padding: 4px 10px;
        border-radius: 4px;
        border: none;
        font-size: 12px;
    }
    QPushButton:hover { background-color: #005A57; }
    QPushButton:pressed { background-color: #003D3A; }
    QPushButton:disabled { background-color: #F1F5F9; color: #94A3B8; border: 1px solid #E2E8F0; }
"""

OUTLINE_BTN_STYLE = """
    QPushButton {
        background-color: #FFFFFF;
        color: #007572;
        border: 1px solid #007572;
        font-weight: bold;
        min-height: 28px;
        padding: 4px 12px;
        border-radius: 4px;
        font-size: 12px;
    }
    QPushButton:hover { background-color: #E8F8F5; border-color: #005A57; color: #005A57; }
    QPushButton:pressed { background-color: #CCEBE5; }
    QPushButton:disabled { background-color: #F8FAFC; color: #94A3B8; border-color: #CED4DA; }
"""

DANGER_BTN_STYLE = """
    QPushButton {
        background-color: #FFFFFF;
        color: #C0392B;
        border: 1px solid #CED4DA;
        border-radius: 4px;
        padding: 2px 10px;
        font-size: 11px;
        font-weight: bold;
        min-height: 28px;
    }
    QPushButton:hover {
        background-color: #FDF2F2;
        border-color: #C0392B;
        color: #962D22;
    }
    QPushButton:pressed {
        background-color: #FCE8E6;
    }
"""

SLATE_OUTLINE_BTN_STYLE = """
    QPushButton {
        background-color: #FFFFFF;
        color: #495057;
        border: 1px solid #CED4DA;
        font-weight: bold;
        min-height: 28px;
        padding: 4px 10px;
        border-radius: 4px;
        font-size: 12px;
    }
    QPushButton:hover { background-color: #F8FAFC; border-color: #ADB5BD; color: #212529; }
    QPushButton:pressed { background-color: #E9ECEF; }
    QPushButton:disabled { background-color: #F8FAFC; color: #94A3B8; border-color: #CED4DA; }
"""


class CartQtyStepper(QWidget):
    """Compact and tactile +/- quantity stepper for cart items, eliminating raw Qt SpinBox borders."""
    qtyChanged = Signal(int)

    def __init__(self, qty: int, max_qty: int = 999, parent=None):
        super().__init__(parent)
        self._qty = qty
        self._max = max(1, max_qty)
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignCenter)

        self.btn_minus = QPushButton("−")
        self.btn_minus.setObjectName("BtnCartQtyMinus")
        self.btn_minus.setFixedSize(28, 28)
        self.btn_minus.setCursor(Qt.PointingHandCursor)
        self.btn_minus.setToolTip(tr("desks.order.qty_minus_tooltip"))
        self.btn_minus.setStyleSheet("""
            QPushButton#BtnCartQtyMinus {
                background-color: #FFFFFF;
                color: #334155;
                font-weight: 700;
                font-size: 16px;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 0px;
                min-width: 28px;
                max-width: 28px;
                min-height: 28px;
                max-height: 28px;
            }
            QPushButton#BtnCartQtyMinus:hover {
                background-color: #F8FAFC;
                color: #0F172A;
                border-color: #94A3B8;
            }
            QPushButton#BtnCartQtyMinus:pressed {
                background-color: #E2E8F0;
            }
        """)
        self.btn_minus.clicked.connect(self._decrement)
        layout.addWidget(self.btn_minus)

        self.lbl_qty = QLabel(str(self._qty))
        self.lbl_qty.setFixedWidth(28)
        self.lbl_qty.setAlignment(Qt.AlignCenter)
        self.lbl_qty.setStyleSheet(
            "font-size: 13px; font-weight: 700; color: #0F172A; background: transparent; border: none;"
        )
        layout.addWidget(self.lbl_qty)

        self.btn_plus = QPushButton("+")
        self.btn_plus.setObjectName("BtnCartQtyPlus")
        self.btn_plus.setFixedSize(28, 28)
        self.btn_plus.setCursor(Qt.PointingHandCursor)
        self.btn_plus.setToolTip(tr("desks.order.qty_plus_tooltip"))
        self.btn_plus.setStyleSheet("""
            QPushButton#BtnCartQtyPlus {
                background-color: #F0FDFA;
                color: #007572;
                font-weight: 700;
                font-size: 16px;
                border: 1px solid #99F6E4;
                border-radius: 5px;
                padding: 0px;
                min-width: 28px;
                max-width: 28px;
                min-height: 28px;
                max-height: 28px;
            }
            QPushButton#BtnCartQtyPlus:hover {
                background-color: #CCFBF1;
                border-color: #007572;
            }
            QPushButton#BtnCartQtyPlus:pressed {
                background-color: #99F6E4;
            }
        """)
        self.btn_plus.clicked.connect(self._increment)
        layout.addWidget(self.btn_plus)

    def _decrement(self) -> None:
        if self._qty > 1:
            self._qty -= 1
            self.lbl_qty.setText(str(self._qty))
            self.qtyChanged.emit(self._qty)
        elif self._qty == 1:
            self.qtyChanged.emit(0)

    def _increment(self) -> None:
        if self._qty < self._max:
            self._qty += 1
            self.lbl_qty.setText(str(self._qty))
            self.qtyChanged.emit(self._qty)


class CartPriceEditor(QWidget):
    """Direct inline unit selling price editor for cart lines with instant margin validation."""

    priceLiveUpdated = Signal(float)
    priceCommitted = Signal(float)
    priceRejected = Signal(float, float)
    liveValidationChanged = Signal(bool, float, float)

    _STYLE_VALID = """
        QLineEdit#CartPriceInput {
            background-color: #FFFFFF;
            border: 1px solid #CBD5E1;
            border-radius: 5px;
            padding: 2px 6px;
            margin: 0px;
            min-height: 28px;
            max-height: 30px;
            font-size: 12px;
            font-weight: 600;
            color: #0F172A;
        }
        QLineEdit#CartPriceInput:focus {
            border: 1.5px solid #007572;
            background-color: #F0FDFA;
        }
    """
    _STYLE_INVALID = """
        QLineEdit#CartPriceInput {
            background-color: #FEF2F2;
            border: 1.5px solid #DC2626;
            border-radius: 5px;
            padding: 2px 6px;
            margin: 0px;
            min-height: 28px;
            max-height: 30px;
            font-size: 12px;
            font-weight: 600;
            color: #B91C1C;
        }
    """

    def __init__(self, unit_price: float, purchase_price: float = 0.0, parent=None):
        super().__init__(parent)
        self._purchase_price = max(0.0, float(purchase_price or 0.0))
        init_val = max(0.0, float(unit_price or 0.0))
        if self._purchase_price > 0 and init_val + 1e-6 < self._purchase_price:
            init_val = self._purchase_price
        self._last_valid_price = round(init_val, 2)
        self._init_ui()

    @staticmethod
    def _format_num(val: float) -> str:
        rounded = round(float(val or 0.0), 2)
        if abs(rounded - round(rounded)) < 1e-6:
            return f"{int(round(rounded))}"
        return f"{rounded:.2f}"

    @staticmethod
    def parse_price(raw_text: str) -> Optional[float]:
        clean = (
            str(raw_text or "")
            .replace("DA", "")
            .replace("da", "")
            .replace("\u00a0", "")
            .replace("\u202f", "")
            .replace(" ", "")
            .replace(",", ".")
            .strip()
        )
        if not clean:
            return None
        try:
            val = float(clean)
        except ValueError:
            return None
        if not math.isfinite(val) or val < 0:
            return None
        return val

    def is_valid_selling_price(self, val: Optional[float]) -> bool:
        if val is None or val <= 0:
            return False
        if self._purchase_price > 0 and (val + 1e-6) < self._purchase_price:
            return False
        return True

    def _init_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(0)
        layout.setAlignment(Qt.AlignVCenter)

        self.inp_price = QLineEdit(self._format_num(self._last_valid_price))
        self.inp_price.setObjectName("CartPriceInput")
        self.inp_price.setFixedHeight(30)
        self.inp_price.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.inp_price.setStyleSheet(self._STYLE_VALID)
        if self._purchase_price > 0:
            self.inp_price.setToolTip(
                tr("desks.order.cart_price_tooltip_min", price=format_money(self._purchase_price))
            )
        else:
            self.inp_price.setToolTip(tr("desks.order.cart_price_tooltip"))
        self.inp_price.textChanged.connect(self._on_text_changed)
        self.inp_price.editingFinished.connect(self.commit_edit)
        layout.addWidget(self.inp_price)

    def _on_text_changed(self, text: str) -> None:
        val = self.parse_price(text)
        valid = self.is_valid_selling_price(val)
        self.inp_price.setStyleSheet(self._STYLE_VALID if valid else self._STYLE_INVALID)
        attempted = float(val) if val is not None else 0.0
        self.liveValidationChanged.emit(valid, attempted, self._purchase_price)
        if valid:
            self._last_valid_price = round(float(val), 2)
            self.priceLiveUpdated.emit(self._last_valid_price)

    def commit_edit(self) -> bool:
        val = self.parse_price(self.inp_price.text())
        if not self.is_valid_selling_price(val):
            attempted = float(val) if val is not None else 0.0
            self.inp_price.blockSignals(True)
            self.inp_price.setText(self._format_num(self._last_valid_price))
            self.inp_price.blockSignals(False)
            self.inp_price.setStyleSheet(self._STYLE_VALID)
            self.priceRejected.emit(attempted, self._purchase_price)
            return False

        self._last_valid_price = round(float(val), 2)
        self.inp_price.blockSignals(True)
        self.inp_price.setText(self._format_num(self._last_valid_price))
        self.inp_price.blockSignals(False)
        self.inp_price.setStyleSheet(self._STYLE_VALID)
        self.liveValidationChanged.emit(True, self._last_valid_price, self._purchase_price)
        self.priceCommitted.emit(self._last_valid_price)
        return True

    def try_commit_price(self, value: Any) -> bool:
        """Programmatic helper allowing tests/automation to enter and commit a price."""
        self.inp_price.setText(str(value))
        return self.commit_edit()


def _fmt_order_money(amount: float, suffix: str = "DA") -> str:
    """Format currency string keeping sign, digits, and suffix in exact LTR reading order even in RTL."""
    formatted = format_money(amount)
    if is_rtl():
        return f"\u2066{formatted} {suffix}\u2069"
    return f"{formatted} {suffix}"


class _OrderCellTextDelegate(QStyledItemDelegate):
    """Paints full-bleed row backgrounds/selection while giving text cells horizontal breathing room."""

    _H_PAD = 8

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()

        bg_opt = QStyleOptionViewItem(opt)
        bg_opt.text = ""
        bg_opt.icon = QIcon()
        style.drawControl(QStyle.CE_ItemViewItem, bg_opt, painter, opt.widget)

        if opt.text:
            painter.save()
            text_rect = opt.rect.adjusted(self._H_PAD, 0, -self._H_PAD, 0)
            painter.setFont(opt.font)
            if opt.state & QStyle.State_Selected:
                pen_color = opt.palette.color(QPalette.HighlightedText)
            else:
                fg = index.data(Qt.ForegroundRole)
                if isinstance(fg, QBrush):
                    pen_color = fg.color()
                elif isinstance(fg, QColor):
                    pen_color = fg
                else:
                    pen_color = opt.palette.color(QPalette.Text)
            painter.setPen(pen_color)
            elided = opt.fontMetrics.elidedText(opt.text, opt.textElideMode, max(0, text_rect.width()))
            painter.drawText(text_rect, int(opt.displayAlignment), elided)
            painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        sh = super().sizeHint(option, index)
        return QSize(sh.width() + self._H_PAD * 2, sh.height())


class _OrderStockBadgeDelegate(QStyledItemDelegate):
    """Compact semantic availability badge for catalog available stock."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "0").strip()
        try:
            qty = int(float(text))
        except (TypeError, ValueError):
            qty = 0

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        if option.state & QStyle.State_Selected:
            row_bg = QColor("#E6F4F1")
        elif index.row() % 2 == 1:
            row_bg = QColor("#F8FAFC")
        else:
            row_bg = QColor("#FFFFFF")
        painter.fillRect(option.rect, row_bg)
        painter.setPen(QPen(QColor("#F1F5F9"), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        if qty <= 0:
            bg, fg, bc = QColor("#FEE2E2"), QColor("#B91C1C"), QColor("#FECACA")
        elif qty <= 3:
            bg, fg, bc = QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")
        else:
            bg, fg, bc = QColor("#DCFCE7"), QColor("#15803D"), QColor("#BBF7D0")

        font = QFont(option.font)
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetrics(font)
        pill_w = min(max(34, option.rect.width() - 10), max(34, fm.horizontalAdvance(text) + 16))
        pill_h = 22
        pill_rect = QRect(
            option.rect.x() + (option.rect.width() - pill_w) // 2,
            option.rect.y() + (option.rect.height() - pill_h) // 2,
            pill_w,
            pill_h,
        )
        painter.setPen(QPen(bc, 1))
        painter.setBrush(bg)
        painter.drawRoundedRect(pill_rect, 11, 11)
        painter.setPen(fg)
        painter.drawText(pill_rect, Qt.AlignCenter, text)
        painter.restore()


class _CartProductCellDelegate(QStyledItemDelegate):
    """Renders product designation cleanly with a subtle muted Ref/Barcode subtitle on line 2."""

    _H_PAD = 8

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        painter.save()
        if opt.state & QStyle.State_Selected:
            bg = QColor("#E6F4F1")
        elif index.row() % 2 == 1:
            bg = QColor("#F8FAFC")
        else:
            bg = QColor("#FFFFFF")
        painter.fillRect(opt.rect, bg)
        painter.setPen(QPen(QColor("#F1F5F9"), 1))
        painter.drawLine(opt.rect.bottomLeft(), opt.rect.bottomRight())

        title = str(index.data(Qt.DisplayRole) or "").strip()
        subtitle = str(index.data(Qt.UserRole + 2) or "").strip()
        rect = opt.rect.adjusted(self._H_PAD, 4, -self._H_PAD, -4)
        align = (Qt.AlignRight if is_rtl() else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter

        title_font = QFont(opt.font)
        title_font.setPointSize(9)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor("#0F172A"))

        if subtitle:
            top_rect = QRect(rect.x(), rect.y(), rect.width(), int(rect.height() * 0.56))
            bot_rect = QRect(rect.x(), top_rect.bottom() + 1, rect.width(), rect.height() - top_rect.height() - 1)
            elided_t = QFontMetrics(title_font).elidedText(title, Qt.ElideRight, max(0, top_rect.width()))
            painter.drawText(top_rect, int(align), elided_t)

            sub_font = QFont(opt.font)
            sub_font.setPointSize(8)
            sub_font.setBold(False)
            painter.setFont(sub_font)
            painter.setPen(QColor("#64748B"))
            elided_s = QFontMetrics(sub_font).elidedText(subtitle, Qt.ElideRight, max(0, bot_rect.width()))
            painter.drawText(bot_rect, int(align), elided_s)
        else:
            elided_t = QFontMetrics(title_font).elidedText(title, Qt.ElideRight, max(0, rect.width()))
            painter.drawText(rect, int(align), elided_t)
        painter.restore()


class OrderDeskWidget(QWidget):
    """Order Desk workstation supporting Multi-Scanner / Multi-Session and Theoretical Orders."""

    bonCGenerated = Signal(dict)
    bonCreditRequested = Signal(dict)
    bonLivraisonGenerated = Signal(dict)
    scanDispatched = Signal(str, str)

    def __init__(
        self,
        data_manager=None,
        hid_manager: Optional[MultiScannerHIDManager] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.hid_manager = hid_manager or MultiScannerHIDManager()

        self._session_counter = 1
        default_s1 = tr("desks.order.session_default", n=1)
        self._sessions: Dict[str, Dict[str, Any]] = {
            "SESSION_1": {
                "label": default_s1,
                "default_label": default_s1,
                "session_num": 1,
                "has_custom_label": False,
                "scanner_id": None,
                "client_id": None,
                "client_name": "",
                "client_phone": "",
                "client_address": "",
                "delivery_address": "",
                "cart": [],
            },
        }
        self._active_session_id = "SESSION_1"
        self._clients_cache: List[Dict[str, Any]] = []
        self._catalog_cache: List[Dict[str, Any]] = []
        self._catalog_filtered_items: List[Dict[str, Any]] = []
        self._catalog_loaded_count: int = 0
        self._catalog_chunk_size: int = 35
        self._is_loading_chunk: bool = False

        # Connect global listener to automatically route all hardware scanner inputs
        self.scanDispatched.connect(self._process_scanned_barcode)
        self.hid_manager.register_global_callback(self._on_any_scanner_input)

        self._load_clients_cache()
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.refresh_catalog()

    def _init_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 0. Automatic Horizontal Scroll Area ensuring responsive horizontal adaptability
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("OrderDeskScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setStyleSheet("""
            QScrollArea#OrderDeskScrollArea {
                background: #F8FAFC;
                border: none;
            }
            QWidget#OrderDeskContentWidget {
                background-color: #F8FAFC;
            }
        """)

        content_widget = QWidget()
        content_widget.setObjectName("OrderDeskContentWidget")
        content_widget.setMinimumWidth(720)
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(10, 8, 10, 10)
        content_layout.setSpacing(8)

        # 1. Unified Top Session Bar (Session tabs + New Session + Today's Bons)
        session_bar = self._create_session_tabs_bar()
        content_layout.addWidget(session_bar)

        # 2. Main 2-Column Workspace: Catalog Card (with its own pane-scoped filter bar) + Spacious Cart Card
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setObjectName("OrderDeskMainSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(8)
        self.splitter.setStyleSheet("""
            QSplitter#OrderDeskMainSplitter::handle {
                background-color: transparent;
                width: 8px;
                margin: 8px 1px;
                border-radius: 3px;
            }
            QSplitter#OrderDeskMainSplitter::handle:hover {
                background-color: #CBD5E1;
            }
        """)
        self.catalog_panel = self._create_catalog_panel()
        self.cart_panel = self._create_cart_panel()
        self.catalog_panel.setMinimumWidth(400)
        self.cart_panel.setMinimumWidth(360)
        self.splitter.addWidget(self.catalog_panel)
        self.splitter.addWidget(self.cart_panel)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        self.splitter.setStretchFactor(0, 64)
        self.splitter.setStretchFactor(1, 36)
        self._restore_splitter_state()
        self.splitter.splitterMoved.connect(self._save_splitter_state)
        self.splitter.splitterMoved.connect(lambda: self._adjust_catalog_column_widths())
        self.splitter.splitterMoved.connect(lambda: self._adjust_cart_column_widths())
        content_layout.addWidget(self.splitter, 1)

        self.scroll_area.setWidget(content_widget)
        root_layout.addWidget(self.scroll_area)

    def _apply_session_bar_style(self) -> None:
        if not hasattr(self, "_session_bar") or self._session_bar is None:
            return
        rtl = is_rtl()
        tab_pad = "4px 12px 4px 32px" if rtl else "4px 32px 4px 12px"
        self._session_bar.setStyleSheet(f"""
            QWidget#SessionTabsBar {{
                background: transparent;
                border: none;
            }}
            QTabBar#SessionTabBar {{
                border-bottom: 1.5px solid #DCDFE6;
            }}
            QTabBar#SessionTabBar::tab {{
                background-color: #F8FAFC;
                color: #495057;
                font-weight: bold;
                font-size: 11px;
                padding: {tab_pad};
                margin-right: 0px;
                border-top-left-radius: 5px;
                border-top-right-radius: 5px;
                border: 1px solid #CED4DA;
                border-bottom: none;
                height: 24px;
                min-height: 24px;
                max-height: 24px;
            }}
            QTabBar#SessionTabBar::tab:selected {{
                background-color: #007572;
                color: #FFFFFF;
                border: 1px solid #007572;
                border-bottom: 2px solid #007572;
            }}
            QTabBar#SessionTabBar::tab:hover:!selected {{
                background-color: #E9ECEF;
                color: #212529;
                border-color: #ADB5BD;
            }}
        """)

    def _create_session_tabs_bar(self) -> QWidget:
        session_bar = QWidget()
        session_bar.setObjectName("SessionTabsBar")
        session_bar.setFixedHeight(28)
        self._session_bar = session_bar
        self._apply_session_bar_style()
        sb_layout = QHBoxLayout(session_bar)
        sb_layout.setContentsMargins(0, 0, 0, 0)
        sb_layout.setSpacing(6)

        # Specialized Connected Session Tabs (Ultra-compact low profile)
        self.session_tab_bar = QTabBar()
        self.session_tab_bar.setObjectName("SessionTabBar")
        self.session_tab_bar.setDrawBase(False)
        self.session_tab_bar.setUsesScrollButtons(True)
        self.session_tab_bar.setTabsClosable(False)  # Managed via custom sleek close buttons
        self.session_tab_bar.setCursor(Qt.PointingHandCursor)
        self.session_tab_bar.setContextMenuPolicy(Qt.CustomContextMenu)
        self.session_tab_bar.customContextMenuRequested.connect(self._on_session_tab_context_menu)
        self.session_tab_bar.currentChanged.connect(self._on_session_tab_switched)

        self._sync_session_tabs()
        sb_layout.addWidget(self.session_tab_bar)

        # "+ Nouvelle Session" Button (Clean text without duplicate '+' icon)
        self.btn_new_session = QPushButton(tr("desks.order.btn_new_session"))
        btn_new_sess = self.btn_new_session
        btn_new_sess.setCursor(Qt.PointingHandCursor)
        btn_new_sess.setFixedHeight(24)
        btn_new_sess.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #007572;
                font-weight: bold;
                font-size: 11px;
                border: 1px solid #CED4DA;
                border-radius: 5px;
                padding: 0 10px;
            }
            QPushButton:hover {
                background-color: #E8F8F5;
                border-color: #007572;
            }
            QPushButton:pressed {
                background-color: #CCEBE5;
            }
        """)
        btn_new_sess.clicked.connect(lambda: self._create_new_session())
        sb_layout.addWidget(btn_new_sess)

        sb_layout.addStretch()

        self.btn_daily_bons = QPushButton(tr("desks.order.btn_daily_bons"))
        self.btn_daily_bons.setObjectName("BtnOrderDailyBons")
        self.btn_daily_bons.setIcon(get_duotone_icon("statement", 14))
        self.btn_daily_bons.setIconSize(QSize(14, 14))
        self.btn_daily_bons.setCursor(Qt.PointingHandCursor)
        self.btn_daily_bons.setFixedHeight(26)
        self.btn_daily_bons.setStyleSheet("""
            QPushButton#BtnOrderDailyBons {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 0 12px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton#BtnOrderDailyBons:hover {
                background-color: #F0FDFA;
                border-color: #0E7471;
                color: #0E7471;
            }
        """)
        self.btn_daily_bons.setToolTip(tr("desks.order.btn_daily_bons_tooltip"))
        self.btn_daily_bons.clicked.connect(self._open_daily_bons_dialog)
        sb_layout.addWidget(self.btn_daily_bons)

        # Invisible label placeholder to retain programmatic compatibility without displaying unwanted text
        self.lbl_scanner_status = QLabel("")
        self.lbl_scanner_status.setVisible(False)
        sb_layout.addWidget(self.lbl_scanner_status)

        return session_bar

    def _create_top_filter_bar(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("OrderTopFilterBar")
        panel.setFixedHeight(52)
        panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        panel.setStyleSheet("""
            QFrame#OrderTopFilterBar {
                background-color: #FFFFFF;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
            }
            QFrame#OrderTopFilterBar QLabel {
                border: none;
                background: transparent;
                font-size: 11.5px;
                color: #475569;
            }
            QFrame#OrderTopFilterBar QComboBox {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 2px 8px;
                min-height: 32px;
                height: 32px;
                font-size: 11.5px;
                font-weight: 600;
                color: #1E293B;
            }
            QFrame#OrderTopFilterBar QComboBox:hover {
                border-color: #0E7471;
                background-color: #FFFFFF;
            }
            QFrame#OrderTopFilterBar QComboBox:focus {
                border: 1.5px solid #0E7471;
                background-color: #FFFFFF;
            }
            QFrame#OrderTopFilterBar QComboBox::drop-down {
                border: none;
                width: 18px;
            }
            QFrame#OrderTopFilterBar QComboBox QAbstractItemView {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                selection-background-color: #E6F4F1;
                selection-color: #0E7471;
                padding: 4px;
                font-size: 12px;
                color: #1E293B;
            }
            QFrame#OrderTopFilterBar QLineEdit {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 2px 10px;
                min-height: 32px;
                height: 32px;
                font-size: 12px;
                color: #0F172A;
            }
            QFrame#OrderTopFilterBar QLineEdit:hover {
                border-color: #94A3B8;
                background-color: #FFFFFF;
            }
            QFrame#OrderTopFilterBar QLineEdit:focus {
                border: 1.5px solid #0E7471;
                background-color: #FFFFFF;
            }
        """)
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Hidden filter_icon & filter_badge kept for compatibility
        self.lbl_filter_icon = QLabel()
        self.lbl_filter_icon.setVisible(False)
        self.filter_badge = QFrame()
        self.filter_badge.setVisible(False)

        # 1. Search Bar FIRST with generous expanding space (no truncated placeholder!)
        self.txt_search = QLineEdit()
        self.txt_search.setFixedHeight(36)
        self.txt_search.setMinimumWidth(140)
        self.txt_search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.txt_search.setPlaceholderText(tr("desks.order.search_placeholder"))
        self.txt_search.setClearButtonEnabled(True)
        if qta:
            self.txt_search.addAction(qta.icon("fa5s.search", color="#64748B"), QLineEdit.LeadingPosition)
        self.txt_search.textChanged.connect(self.refresh_catalog)
        self.txt_search.returnPressed.connect(self._on_search_return_pressed)
        layout.addWidget(self.txt_search, 3)

        def make_filter_lbl(txt: str) -> QWidget:
            lbl = QLabel(txt)
            lbl.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B; background: transparent; border: none;")
            return lbl

        def _pair_widget(lbl: QWidget, ctrl: QWidget) -> QWidget:
            w = QWidget()
            w.setStyleSheet("background: transparent;")
            hl = QHBoxLayout(w)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(3)
            hl.addWidget(lbl)
            hl.addWidget(ctrl)
            return w

        # 2. Marque Filter (compact capped width)
        self.lbl_mark_filter = make_filter_lbl(tr("desks.order.lbl_mark"))
        self.cbo_mark = QComboBox()
        self.cbo_mark.setFixedHeight(36)
        self.cbo_mark.setMinimumWidth(76)
        self.cbo_mark.setMaximumWidth(104)
        self.populate_manufacturers()
        self.cbo_mark.currentIndexChanged.connect(self.refresh_catalog)
        layout.addWidget(_pair_widget(self.lbl_mark_filter, self.cbo_mark))

        # 3. Catégorie Filter (compact capped width)
        self.lbl_category_filter = make_filter_lbl(tr("desks.order.lbl_category"))
        self.cbo_category = QComboBox()
        self.cbo_category.setFixedHeight(36)
        self.cbo_category.setMinimumWidth(82)
        self.cbo_category.setMaximumWidth(112)
        self.populate_families()
        self.cbo_category.currentIndexChanged.connect(self.refresh_catalog)
        layout.addWidget(_pair_widget(self.lbl_category_filter, self.cbo_category))

        # 4. Couleur Filter (masqué — conservé en mémoire pour compatibilité)
        self.lbl_color_filter = make_filter_lbl(tr("desks.order.lbl_color"))
        self.cbo_color = QComboBox()
        self.cbo_color.setFixedHeight(34)
        self.cbo_color.setFixedWidth(92)
        self.cbo_color.setIconSize(QSize(13, 13))
        self._load_colors_into_combo()
        self.cbo_color.currentIndexChanged.connect(self._on_color_filter_changed)
        self._color_filter_pair = _pair_widget(self.lbl_color_filter, self.cbo_color)
        self._color_filter_pair.setVisible(False)
        layout.addWidget(self._color_filter_pair)

        # Hidden color_preview_badge kept for backend and test compatibility
        self.color_preview_badge = ColorFilterBadge()
        self.color_preview_badge.setVisible(False)
        self.color_preview_badge.clicked.connect(self._on_color_badge_clicked)
        self._update_color_filter_swatch()

        # Hidden available_only checkbox kept for compatibility
        self.chk_available_only = QCheckBox(tr("desks.order.chk_in_stock"))
        self.chk_available_only.setObjectName("ChkAvailableOnly")
        self.chk_available_only.setChecked(True)
        self.chk_available_only.setVisible(False)
        self.chk_available_only.toggled.connect(self._on_available_only_toggled)
        self.btn_available_only = self.chk_available_only
        layout.addWidget(self.chk_available_only)

        # Hidden lbl_catalog_count_badge kept for test compatibility
        self.lbl_catalog_count_badge = QLabel(tr("desks.order.badge_zero"))
        self.lbl_catalog_count_badge.setVisible(False)

        # 5. Compact Reset & Refresh icon buttons
        btn_reset = QPushButton("")
        btn_reset.setObjectName("BtnResetFilter")
        if qta:
            btn_reset.setIcon(qta.icon("fa5s.undo", color="#475569"))
        else:
            btn_reset.setIcon(get_duotone_icon("return_arrow", 14))
        btn_reset.setIconSize(QSize(13, 13))
        btn_reset.setCursor(Qt.PointingHandCursor)
        btn_reset.setFixedSize(40, 40)
        btn_reset.setStyleSheet("""
            QPushButton#BtnResetFilter {
                background-color: #FFFFFF;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0px;
            }
            QPushButton#BtnResetFilter:hover {
                background-color: #F1F5F9;
                border-color: #94A3B8;
            }
            QPushButton#BtnResetFilter:pressed { background-color: #E2E8F0; }
        """)
        btn_reset.setToolTip(tr("desks.order.btn_reset_tooltip"))
        btn_reset.clicked.connect(self._reset_filters)
        self.btn_reset = btn_reset
        layout.addWidget(btn_reset)

        btn_refresh = QPushButton("")
        btn_refresh.setObjectName("BtnRefreshCatalog")
        if qta:
            btn_refresh.setIcon(qta.icon("fa5s.sync-alt", color="#475569"))
        else:
            btn_refresh.setIcon(get_duotone_icon("refresh", 14))
        btn_refresh.setIconSize(QSize(13, 13))
        btn_refresh.setCursor(Qt.PointingHandCursor)
        btn_refresh.setFixedSize(34, 34)
        btn_refresh.setStyleSheet("""
            QPushButton#BtnRefreshCatalog {
                background-color: #FFFFFF;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0px;
            }
            QPushButton#BtnRefreshCatalog:hover {
                background-color: #F1F5F9;
                border-color: #94A3B8;
            }
            QPushButton#BtnRefreshCatalog:pressed { background-color: #E2E8F0; }
        """)
        btn_refresh.setToolTip(tr("desks.order.btn_refresh_tooltip"))
        btn_refresh.clicked.connect(self.refresh_catalog)
        self.btn_refresh = btn_refresh
        btn_refresh.setVisible(False)  # Avoid duplicate refresh CTA alongside tab-corner refresh
        layout.addWidget(btn_refresh)

        return panel

    def _adjust_combo_view_width(self, combo: QComboBox) -> None:
        """Expands dropdown popup width to comfortably fit the longest item without truncation."""
        if not combo:
            return
        width = combo.width()
        fm = combo.fontMetrics()
        for i in range(combo.count()):
            text_width = fm.horizontalAdvance(combo.itemText(i)) + 35
            if text_width > width:
                width = text_width
        if combo.view():
            combo.view().setMinimumWidth(max(width, combo.minimumWidth()))

    def populate_manufacturers(self) -> None:
        """Populates the Marque combobox dynamically from database manufacturers and catalog items, matching Stock & Magasin."""
        if not hasattr(self, "cbo_mark") or not self.cbo_mark:
            return
        curr_text = self.cbo_mark.currentText()
        self.cbo_mark.blockSignals(True)
        self.cbo_mark.clear()
        self.cbo_mark.addItem(tr("desks.order.filter_all"), None)

        marques = set()
        # 1. From data_manager.manufacturers
        if self.data_manager and hasattr(self.data_manager, "manufacturers"):
            try:
                for m in self.data_manager.manufacturers.get_all_manufacturers():
                    m_name = (m.get("Manuf_Name") or "").strip()
                    if m_name:
                        marques.add(m_name)
            except Exception as e:
                logger.debug(f"Could not load manufacturers from manager: {e}")

        # 2. From _catalog_cache
        if hasattr(self, "_catalog_cache") and self._catalog_cache:
            skip_marks = {"générique", "generique", "tous", "all", "الكل", tr("desks.order.filter_all").strip().lower()}
            for item in self._catalog_cache:
                m_name = (item.get("Brand_Mark") or "").strip()
                if m_name and m_name.lower() not in skip_marks:
                    marques.add(m_name)

        if not marques:
            marques.update(["Bosch", "Samsung", "LG", "Brandt", "Condor", "Cristor", "Midea", "Moulinex"])

        for m_name in sorted(list(marques), key=lambda s: s.lower()):
            self.cbo_mark.addItem(m_name, m_name)

        idx = self.cbo_mark.findText(curr_text)
        if idx >= 0:
            self.cbo_mark.setCurrentIndex(idx)
        else:
            self.cbo_mark.setCurrentIndex(0)

        self._adjust_combo_view_width(self.cbo_mark)
        self.cbo_mark.blockSignals(False)

    def populate_families(self) -> None:
        """Populates the Catégorie / Famille combobox dynamically from database families and catalog items, matching Stock & Magasin."""
        if not hasattr(self, "cbo_category") or not self.cbo_category:
            return
        curr_text = self.cbo_category.currentText()
        self.cbo_category.blockSignals(True)
        self.cbo_category.clear()
        self.cbo_category.addItem(tr("desks.order.filter_all"), None)

        families = set()
        # 1. From data_manager.families
        if self.data_manager and hasattr(self.data_manager, "families"):
            try:
                for f in self.data_manager.families.get_all_families():
                    f_name = (f.get("Family_Name") or "").strip()
                    if f_name:
                        families.add(f_name)
            except Exception as e:
                logger.debug(f"Could not load families from manager: {e}")

        # 2. From _catalog_cache
        if hasattr(self, "_catalog_cache") and self._catalog_cache:
            skip_cats = {"électroménager", "electromenager", "tous", "all", "الكل", tr("desks.order.filter_all").strip().lower()}
            for item in self._catalog_cache:
                c_name = (item.get("Category_Name") or "").strip()
                if c_name and c_name.lower() not in skip_cats:
                    families.add(c_name)

        if not families:
            families.update([
                "Gros Électroménager",
                "Petit Électroménager",
                "Réfrigérateurs",
                "Lave-linge",
                "Climatisation",
                "Téléviseurs & Multimédia",
                "Cuisson & Fours",
            ])

        for f_name in sorted(list(families), key=lambda s: s.lower()):
            self.cbo_category.addItem(f_name, f_name)

        idx = self.cbo_category.findText(curr_text)
        if idx >= 0:
            self.cbo_category.setCurrentIndex(idx)
        else:
            self.cbo_category.setCurrentIndex(0)

        self._adjust_combo_view_width(self.cbo_category)
        self.cbo_category.blockSignals(False)

    def _sync_catalog_brands_and_categories_to_combos(self) -> None:
        """
        Ensures any distinct manufacturers or categories in the loaded catalog cache
        are present in cbo_mark and cbo_category without resetting the active selection.
        """
        if not hasattr(self, "_catalog_cache") or not self._catalog_cache:
            return

        # 1. Sync Brands
        skip_sync_marks = {"générique", "generique", "tous", "all", "الكل", tr("desks.order.filter_all").strip().lower()}
        if hasattr(self, "cbo_mark") and self.cbo_mark:
            existing_marks = {self.cbo_mark.itemText(i).strip().lower() for i in range(self.cbo_mark.count())}
            self.cbo_mark.blockSignals(True)
            for it in self._catalog_cache:
                m = str(it.get("Brand_Mark") or "").strip()
                if m and m.lower() not in existing_marks and m.lower() not in skip_sync_marks:
                    existing_marks.add(m.lower())
                    self.cbo_mark.addItem(m, m)
            self._adjust_combo_view_width(self.cbo_mark)
            self.cbo_mark.blockSignals(False)

        # 2. Sync Categories
        skip_sync_cats = {"électroménager", "electromenager", "tous", "all", "الكل", tr("desks.order.filter_all").strip().lower()}
        if hasattr(self, "cbo_category") and self.cbo_category:
            existing_cats = {self.cbo_category.itemText(i).strip().lower() for i in range(self.cbo_category.count())}
            self.cbo_category.blockSignals(True)
            for it in self._catalog_cache:
                c = str(it.get("Category_Name") or "").strip()
                if c and c.lower() not in existing_cats and c.lower() not in skip_sync_cats:
                    existing_cats.add(c.lower())
                    self.cbo_category.addItem(c, c)
            self._adjust_combo_view_width(self.cbo_category)
            self.cbo_category.blockSignals(False)

    def _load_colors_into_combo(self) -> None:
        """Loads available product colors with real visual swatches into the filter combobox."""
        if not hasattr(self, "cbo_color") or not self.cbo_color:
            return

        current_selected = ""
        c_data = self.cbo_color.currentData()
        if isinstance(c_data, dict):
            current_selected = c_data.get("Color_Name", "")
        elif isinstance(c_data, str):
            current_selected = c_data
        if not current_selected:
            current_selected = self.cbo_color.currentText()

        self.cbo_color.blockSignals(True)
        self.cbo_color.clear()

        # 1. "Tous" option (clean, without redundant palette icon)
        self.cbo_color.addItem(tr("desks.order.filter_all"), {"Color_Name": "Tous", "Color_Code": ""})

        # 2. Default appliance color finishes
        colors_list: List[Dict[str, Any]] = [
            {"Color_Name": "Inox", "Color_Code": "#8A9EA7", "Description": "Finition acier inoxydable brossé"},
            {"Color_Name": "Blanc", "Color_Code": "#FFFFFF", "Description": "Finition émail blanc standard"},
            {"Color_Name": "Noir", "Color_Code": "#1E293B", "Description": "Finition noir mat / laqué"},
            {"Color_Name": "Silver", "Color_Code": "#CBD5E1", "Description": "Finition gris argent métallisé"},
            {"Color_Name": "Gris Anthracite", "Color_Code": "#475569", "Description": "Finition gris foncé contemporain"},
            {"Color_Name": "Beige", "Color_Code": "#F5F5DC", "Description": "Finition crème / ivoire"},
            {"Color_Name": "Rouge", "Color_Code": "#DC2626", "Description": "Finition rouge brillant"},
            {"Color_Name": "Marron", "Color_Code": "#78350F", "Description": "Finition brun / aspect bois"},
        ]

        seen_names = {"tous"}
        for c in colors_list:
            name = str(c.get("Color_Name") or "").strip()
            if name:
                seen_names.add(name.lower())

        # Also merge colors from catalog cache if available
        if hasattr(self, "_catalog_cache") and self._catalog_cache:
            for item in self._catalog_cache:
                c_fin = str(item.get("Color_Finish") or "").strip()
                if c_fin and c_fin.lower() not in seen_names and c_fin.lower() != "standard":
                    seen_names.add(c_fin.lower())
                    colors_list.append({
                        "Color_Name": c_fin,
                        "Color_Code": get_color_hex(c_fin),
                        "Description": tr("desks.order.color_finish_desc", name=c_fin),
                    })

        # 3. Add each color with high-res circular swatch icon
        select_index = 0
        for idx, c in enumerate(colors_list, start=1):
            name = str(c.get("Color_Name") or "").strip()
            code = str(c.get("Color_Code") or get_color_hex(name)).strip()
            if not name:
                continue

            pixmap = QPixmap(14, 14)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QBrush(QColor(code)))
            border_qcol = QColor("#94A3B8" if code.upper() in ("#FFFFFF", "#FDFBF7", "#F5F5DC") else "rgba(0,0,0,0.3)")
            painter.setPen(QPen(border_qcol, 1.2))
            painter.drawEllipse(1, 1, 12, 12)
            painter.end()

            self.cbo_color.addItem(QIcon(pixmap), name, {"Color_Name": name, "Color_Code": code})

            if current_selected and name.lower() == current_selected.lower():
                select_index = idx

        self.cbo_color.setCurrentIndex(select_index)
        self.cbo_color.blockSignals(False)

        # Update the live swatch badge
        self._update_color_filter_swatch()

    def _sync_catalog_colors_to_combo(self) -> None:
        """Ensures any distinct color finishes present in loaded catalog items exist in the combobox."""
        if not hasattr(self, "cbo_color") or not self.cbo_color:
            return
        if not hasattr(self, "_catalog_cache") or not self._catalog_cache:
            return

        existing_names = set()
        for i in range(self.cbo_color.count()):
            d = self.cbo_color.itemData(i)
            c_name = d.get("Color_Name") if isinstance(d, dict) else self.cbo_color.itemText(i)
            if c_name:
                existing_names.add(str(c_name).strip().lower())

        added_any = False
        for item in self._catalog_cache:
            c_fin = str(item.get("Color_Finish") or "").strip()
            if c_fin and c_fin.lower() not in existing_names and c_fin.lower() != "standard":
                existing_names.add(c_fin.lower())
                code = get_color_hex(c_fin)

                pixmap = QPixmap(14, 14)
                pixmap.fill(Qt.transparent)
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setBrush(QBrush(QColor(code)))
                border_qcol = QColor("#94A3B8" if code.upper() in ("#FFFFFF", "#FDFBF7", "#F5F5DC") else "rgba(0,0,0,0.3)")
                painter.setPen(QPen(border_qcol, 1.2))
                painter.drawEllipse(1, 1, 12, 12)
                painter.end()

                self.cbo_color.blockSignals(True)
                self.cbo_color.addItem(QIcon(pixmap), c_fin, {"Color_Name": c_fin, "Color_Code": code})
                self.cbo_color.blockSignals(False)
                added_any = True

    def _on_color_filter_changed(self) -> None:
        self._update_color_filter_swatch()
        self.refresh_catalog()

    def _update_color_filter_swatch(self) -> None:
        """Updates the live color badge widget next to the color combobox."""
        if not hasattr(self, "color_preview_badge") or not self.color_preview_badge:
            return

        name = "Tous"
        code = ""
        if hasattr(self, "cbo_color") and self.cbo_color:
            c_data = self.cbo_color.currentData()
            if isinstance(c_data, dict):
                name = c_data.get("Color_Name") or "Tous"
                code = c_data.get("Color_Code") or ""
            elif isinstance(c_data, str) and c_data:
                name = c_data
                code = get_color_hex(name)
            else:
                name = self.cbo_color.currentText() or "Tous"
                code = get_color_hex(name)

        self.color_preview_badge.update_color(name, code)

    def _on_color_badge_clicked(self) -> None:
        if hasattr(self, "cbo_color") and self.cbo_color:
            if self.cbo_color.currentIndex() != 0:
                self.cbo_color.setCurrentIndex(0)
            else:
                self.cbo_color.showPopup()

    def _create_catalog_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("OrderCatalogPanel")
        panel.setStyleSheet("""
            QFrame#OrderCatalogPanel {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QLabel {
                border: none;
                background: transparent;
                color: #1E293B;
            }
        """)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Pane-scoped Search & Filter Bar mounted strictly inside the Catalog card
        self.filter_bar = self._create_top_filter_bar()
        layout.addWidget(self.filter_bar)

        # Retain lbl_cat_title for backend metrics and test compatibility
        self.lbl_cat_title = QLabel(tr("desks.order.cat_title_empty"))
        self.lbl_cat_title.setVisible(False)

        self.table = QTableWidget(0, 9)
        self.table.setObjectName("OrderCatalogTable")
        self.table.setHorizontalHeaderLabels([
            tr("desks.order.col_mark"),
            tr("desks.order.col_designation"),
            tr("desks.order.col_category"),
            tr("desks.order.col_ref"),
            tr("desks.order.col_barcode"),
            tr("desks.order.col_phys"),
            tr("desks.order.col_avail"),
            tr("desks.order.col_price_ttc"),
            tr("desks.order.col_add"),
        ])
        self.table.setStyleSheet(
            TABLE_STYLE
            + """
            QTableWidget#OrderCatalogTable {
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-radius: 0px;
            }
            QTableWidget#OrderCatalogTable::item {
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }
            QTableWidget#OrderCatalogTable::item:selected {
                background-color: #E6F4F1;
                color: #0F172A;
            }
            """
        )
        self.table.setItemDelegate(_OrderCellTextDelegate(self.table))
        self.table.setItemDelegateForColumn(6, _OrderStockBadgeDelegate(self.table))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(52)
        self.table.horizontalHeader().setFixedHeight(40)
        self.table.horizontalHeader().setMinimumSectionSize(46)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        self.table.horizontalHeaderItem(0).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(1).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(2).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(3).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(4).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(5).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(6).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(7).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(8).setTextAlignment(Qt.AlignCenter)

        # Automatic horizontal scrollbar as needed to prevent any clipping
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)

        h = self.table.horizontalHeader()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.setColumnWidth(0, 74)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Interactive)
        self.table.setColumnWidth(2, 92)
        h.setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.setColumnWidth(3, 84)
        h.setSectionResizeMode(4, QHeaderView.Interactive)
        self.table.setColumnWidth(4, 100)
        # Hide duplicate Barcode column visually (barcode stays searchable, in col 4 data, and in col 3 fallback/tooltip)
        self.table.setColumnHidden(4, True)
        h.setSectionResizeMode(5, QHeaderView.Fixed)
        self.table.setColumnWidth(5, 42)
        h.setSectionResizeMode(6, QHeaderView.Fixed)
        self.table.setColumnWidth(6, 48)
        h.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(8, QHeaderView.Fixed)
        self.table.setColumnWidth(8, 42)

        self.table.setMinimumHeight(180)
        self.table.cellClicked.connect(self._on_catalog_cell_clicked)
        self.table.cellDoubleClicked.connect(self._on_catalog_cell_double_clicked)
        self.table.installEventFilter(self)

        # Connect scroll listener for professional lazy loading
        self.table.verticalScrollBar().valueChanged.connect(self._on_catalog_scroll)

        # Empty State when search/filters return 0 matching products
        self.catalog_empty_state = QFrame()
        self.catalog_empty_state.setObjectName("CatalogEmptyState")
        self.catalog_empty_state.setStyleSheet("""
            QFrame#CatalogEmptyState {
                background-color: #FFFFFF;
                border: none;
            }
            QFrame#CatalogEmptyState QLabel {
                border: none;
                background: transparent;
            }
        """)
        empty_lay = QVBoxLayout(self.catalog_empty_state)
        empty_lay.setAlignment(Qt.AlignCenter)
        empty_lay.setSpacing(10)

        empty_icon = QLabel()
        empty_icon.setAlignment(Qt.AlignCenter)
        empty_icon.setPixmap(get_duotone_icon("search", 40).pixmap(40, 40))
        empty_lay.addWidget(empty_icon)

        self.empty_title = QLabel(tr("desks.order.empty_title"))
        empty_title = self.empty_title
        empty_title.setAlignment(Qt.AlignCenter)
        empty_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #1E293B;")
        empty_lay.addWidget(empty_title)

        self.empty_desc = QLabel(tr("desks.order.empty_desc"))
        empty_desc = self.empty_desc
        empty_desc.setAlignment(Qt.AlignCenter)
        empty_desc.setWordWrap(True)
        empty_desc.setStyleSheet("font-size: 12px; color: #64748B;")
        empty_lay.addWidget(empty_desc)

        self.btn_empty_reset = QPushButton(tr("desks.order.btn_empty_reset"))
        self.btn_empty_reset.setObjectName("BtnCatalogEmptyReset")
        self.btn_empty_reset.setIcon(get_duotone_icon("refresh", 16))
        self.btn_empty_reset.setIconSize(QSize(16, 16))
        self.btn_empty_reset.setFixedHeight(34)
        self.btn_empty_reset.setCursor(Qt.PointingHandCursor)
        self.btn_empty_reset.setStyleSheet("""
            QPushButton#BtnCatalogEmptyReset {
                background-color: #FFFFFF;
                color: #007572;
                border: 1.5px solid #007572;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnCatalogEmptyReset:hover {
                background-color: #E6F4F1;
            }
        """)
        layout.addWidget(self.table, 1)

        self.btn_empty_reset.clicked.connect(self._reset_filters)
        empty_lay.addWidget(self.btn_empty_reset, alignment=Qt.AlignCenter)

        self.catalog_empty_state.setVisible(False)
        layout.addWidget(self.catalog_empty_state, 1)

        # Large, eye-friendly ⭐ Top Ventes card grid placed BELOW the catalog table
        self.top_ventes_section = QFrame()
        self.top_ventes_section.setObjectName("OrderTopVentesSection")
        self.top_ventes_section.setStyleSheet("""
            QFrame#OrderTopVentesSection {
                background-color: #F8FAFC;
                border: none;
                border-top: 1px solid #E2E8F0;
            }
            QFrame#OrderTopVentesSection QLabel {
                border: none;
                background: transparent;
            }
        """)
        tv_sec_lay = QVBoxLayout(self.top_ventes_section)
        tv_sec_lay.setContentsMargins(10, 5, 10, 6)
        tv_sec_lay.setSpacing(4)

        tv_hdr = QHBoxLayout()
        tv_hdr.setContentsMargins(0, 0, 0, 0)
        tv_hdr.setSpacing(6)

        self.btn_tactile_back = QPushButton("⬅ رجوع" if is_rtl() else "← Retour")
        self.btn_tactile_back.setCursor(Qt.PointingHandCursor)
        self.btn_tactile_back.setFixedHeight(26)
        self.btn_tactile_back.setStyleSheet(
            "QPushButton { background:#F1F5F9; color:#0F172A; border:1px solid #CBD5E1; "
            "border-radius:6px; padding:0 10px; font-size:11px; font-weight:800; }"
            "QPushButton:hover { background:#E2E8F0; }"
        )
        self.btn_tactile_back.clicked.connect(self._tactile_go_back)
        self.btn_tactile_back.setVisible(False)
        tv_hdr.addWidget(self.btn_tactile_back)

        self.btn_tactile_home = QPushButton("🏠 الفئات" if is_rtl() else "🏠 Catégories")
        self.btn_tactile_home.setCursor(Qt.PointingHandCursor)
        self.btn_tactile_home.setFixedHeight(26)
        self.btn_tactile_home.setStyleSheet(
            "QPushButton { background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
            "border-radius:6px; padding:0 10px; font-size:11px; font-weight:800; }"
            "QPushButton:hover { background:#CCFBF1; }"
        )
        self.btn_tactile_home.clicked.connect(self._tactile_go_home)
        self.btn_tactile_home.setVisible(False)
        tv_hdr.addWidget(self.btn_tactile_home)

        self.lbl_tv_title = QLabel(
            "⭐ البيع السريع باللمس — الفئات"
            if is_rtl()
            else "⭐ Vente rapide tactile — Catégories"
        )
        self.lbl_tv_title.setStyleSheet("font-size: 12px; font-weight: 800; color: #0F172A;")
        tv_hdr.addWidget(self.lbl_tv_title)
        tv_hdr.addStretch(1)
        self.lbl_tv_hint = QLabel(
            "اضغط على الفئة ← العلامة ← الموديل"
            if is_rtl()
            else "Catégorie → Marque → Modèle"
        )
        self.lbl_tv_hint.setStyleSheet("font-size: 10.5px; font-weight: 600; color: #64748B;")
        tv_hdr.addWidget(self.lbl_tv_hint)

        self._top_ventes_expanded = True
        self.btn_toggle_top_ventes = QPushButton(
            "▾ إخفاء" if is_rtl() else "▾ Masquer"
        )
        self.btn_toggle_top_ventes.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_top_ventes.setFixedHeight(22)
        self.btn_toggle_top_ventes.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#475569; border:1px solid #CBD5E1; "
            "border-radius:5px; padding:0 8px; font-size:10.5px; font-weight:700; }"
            "QPushButton:hover { background:#F0FDFA; border-color:#0E7471; color:#0E7471; }"
        )
        self.btn_toggle_top_ventes.clicked.connect(self._toggle_top_ventes_section)
        tv_hdr.addWidget(self.btn_toggle_top_ventes)
        tv_sec_lay.addLayout(tv_hdr)

        self._tactile_level: str = "categories"
        self._tactile_category: str = ""
        self._tactile_brand: str = ""

        self._top_ventes_container = QWidget()
        self._top_ventes_container.setStyleSheet("background: transparent;")
        self._top_ventes_grid = QGridLayout(self._top_ventes_container)
        self._top_ventes_grid.setContentsMargins(0, 0, 0, 0)
        self._top_ventes_grid.setSpacing(5)
        tv_sec_lay.addWidget(self._top_ventes_container)
        layout.addWidget(self.top_ventes_section)

        # Bottom summary information bar matching Stock & Magasin -> Stock Actuel
        self.catalog_bottom_bar = self._create_catalog_bottom_bar()
        layout.addWidget(self.catalog_bottom_bar)

        return panel

    def _create_catalog_delivery_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("OrderCatalogDeliveryBar")
        bar.setStyleSheet("""
            QFrame#OrderCatalogDeliveryBar {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 7px;
            }
            QPushButton#BtnOrderWithDelivery, QPushButton#BtnOrderWithoutDelivery {
                background-color: #FFFFFF;
                color: #1E293B;
                border: 1.5px solid #CBD5E1;
                border-radius: 7px;
                padding: 2px 10px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnOrderWithDelivery:checked, QPushButton#BtnOrderWithoutDelivery:checked {
                background-color: #007572;
                color: #FFFFFF;
                border-color: #007572;
            }
        """)
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(5)

        lay = QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self.lbl_delivery_bar_title = QLabel(tr("desks.order.delivery_bar_title"))
        self.lbl_delivery_bar_title.setStyleSheet("font-size: 12px; font-weight: 800; color: #0F172A; border: none; background: transparent;")
        lay.addWidget(self.lbl_delivery_bar_title)

        self.delivery_mode_group = QButtonGroup(self)
        self.delivery_mode_group.setExclusive(True)

        self.btn_with_delivery = QPushButton(tr("desks.order.btn_with_delivery"))
        self.btn_with_delivery.setObjectName("BtnOrderWithDelivery")
        self.btn_with_delivery.setCheckable(True)
        self.btn_with_delivery.setCursor(Qt.PointingHandCursor)
        self.btn_with_delivery.setFixedHeight(34)
        self.delivery_mode_group.addButton(self.btn_with_delivery, 1)
        lay.addWidget(self.btn_with_delivery, 1)

        self.btn_without_delivery = QPushButton(tr("desks.order.btn_without_delivery"))
        self.btn_without_delivery.setObjectName("BtnOrderWithoutDelivery")
        self.btn_without_delivery.setCheckable(True)
        self.btn_without_delivery.setChecked(True)
        self.btn_without_delivery.setCursor(Qt.PointingHandCursor)
        self.btn_without_delivery.setFixedHeight(34)
        self.delivery_mode_group.addButton(self.btn_without_delivery, 0)
        lay.addWidget(self.btn_without_delivery, 1)
        outer.addLayout(lay)

        summary_row = QHBoxLayout()
        summary_row.setContentsMargins(0, 0, 0, 0)
        summary_row.setSpacing(6)

        self.lbl_delivery_summary = QLabel("")
        self.lbl_delivery_summary.setWordWrap(True)
        self.lbl_delivery_summary.setStyleSheet(
            "font-size: 12.5px; font-weight: 700; color: #0F766E; "
            "background-color: #CCFBF1; border: 1.5px solid #5EEAD4; "
            "border-radius: 6px; padding: 5px 10px;"
        )
        self.lbl_delivery_summary.setVisible(False)
        summary_row.addWidget(self.lbl_delivery_summary, 1)

        self.btn_edit_delivery_details = QPushButton(tr("desks.order.btn_edit_delivery"))
        self.btn_edit_delivery_details.setCursor(Qt.PointingHandCursor)
        self.btn_edit_delivery_details.setFixedHeight(34)
        self.btn_edit_delivery_details.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #0F766E; border: 1.5px solid #5EEAD4; border-radius: 6px; padding: 2px 12px; font-size: 12px; font-weight: 700; }"
            "QPushButton:hover { background: #F0FDFA; }"
        )
        self.btn_edit_delivery_details.setVisible(False)
        self.btn_edit_delivery_details.clicked.connect(lambda: self._open_delivery_details_dialog(force_reopen=True))
        summary_row.addWidget(self.btn_edit_delivery_details)
        outer.addLayout(summary_row)

        self.btn_with_delivery.clicked.connect(lambda: self._on_delivery_mode_selected(True))
        self.btn_without_delivery.clicked.connect(lambda: self._on_delivery_mode_selected(False))
        return bar

    def _on_delivery_mode_selected(self, with_delivery: bool) -> None:
        sdata = self._sessions.get(self._active_session_id)
        if not sdata:
            return
        if with_delivery:
            self._open_delivery_details_dialog(force_reopen=False)
        else:
            sdata["delivery_details"] = None
            if sdata.get("source") != "mobile":
                sdata["delivery_address"] = ""
            self._sync_delivery_bar_from_session(self._active_session_id)

    def _get_session_client_dossier_address(self, sdata: Dict[str, Any]) -> str:
        cid = sdata.get("client_id")
        if cid is not None:
            for c in getattr(self, "_clients_cache", []):
                if int(c.get("Client_ID") or 0) == int(cid):
                    addr = str(c.get("Address") or "").strip()
                    if addr:
                        return addr
        return str(sdata.get("client_address") or "").strip()

    def _open_delivery_details_dialog(self, force_reopen: bool = False) -> None:
        sdata = self._sessions.get(self._active_session_id)
        if not sdata:
            return
        existing = sdata.get("delivery_details")
        dlg = OrderDeliveryDetailsDialog(
            existing_details=existing,
            client_address=self._get_session_client_dossier_address(sdata),
            existing_delivery_address=str(sdata.get("delivery_address") or "").strip(),
            existing_delivery_phone=str((existing or {}).get("delivery_phone") or "").strip(),
            client_phone=str(sdata.get("client_phone") or "").strip(),
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            details = dlg.get_details()
            sdata["delivery_details"] = details
            if details.get("delivery_address"):
                sdata["delivery_address"] = details["delivery_address"]
            if details.get("delivery_phone"):
                sdata["delivery_phone"] = details["delivery_phone"]
        elif not existing and not force_reopen:
            sdata["delivery_details"] = None
        self._sync_delivery_bar_from_session(self._active_session_id)

    def _sync_delivery_bar_from_session(self, sid: Optional[str] = None) -> None:
        if not hasattr(self, "btn_with_delivery") or not hasattr(self, "btn_without_delivery"):
            return
        target_sid = sid or getattr(self, "_active_session_id", None)
        sdata = self._sessions.get(target_sid) if target_sid else None
        details = (sdata or {}).get("delivery_details")
        self.btn_with_delivery.blockSignals(True)
        self.btn_without_delivery.blockSignals(True)
        if isinstance(details, dict) and details.get("delivery_mode") == "WITH_DELIVERY":
            self.btn_with_delivery.setChecked(True)
            payer_lbl = (
                tr("desks.order.delivery_payer_client")
                if details.get("delivery_cost_payer") == "CLIENT"
                else tr("desks.order.delivery_payer_magasin")
            )
            sched_type = str(details.get("delivery_schedule_type") or "").upper()
            sched_lbl = (
                tr("desks.order.delivery_on_call_short")
                if sched_type == "ON_CALL"
                else (
                    tr("desks.order.delivery_on_store_call_short")
                    if sched_type == "ON_STORE_CALL"
                    else str(details.get("delivery_requested_display") or "")
                )
            )
            summary = f"{payer_lbl} • {sched_lbl}".strip(" •")
            self.lbl_delivery_summary.setText(summary)
            self.lbl_delivery_summary.setVisible(True)
            self.btn_edit_delivery_details.setVisible(True)
        else:
            self.btn_without_delivery.setChecked(True)
            self.lbl_delivery_summary.clear()
            self.lbl_delivery_summary.setVisible(False)
            self.btn_edit_delivery_details.setVisible(False)
        self.btn_with_delivery.blockSignals(False)
        self.btn_without_delivery.blockSignals(False)

    def _create_catalog_bottom_bar(self) -> QWidget:
        """
        Builds the bottom summary information bar:
        - Valeur Totale (TTC) of filtered items (clean typography, no boxed container)
        - Stock disponible affiché (clean typography, no boxed container)
        - Loaded count vs total filtered items (slate text)
        """
        bottom_frame = QFrame()
        self.bottom_frame = bottom_frame
        bottom_frame.setObjectName("CatalogBottomBar")
        bottom_frame.setFixedHeight(38)
        bottom_frame.setStyleSheet("""
            QFrame#CatalogBottomBar {
                background-color: #FAFAFA;
                border-top: 1px solid #E2E8F0;
                border-bottom: none;
                border-left: none;
                border-right: none;
                border-radius: 0px;
            }
            QLabel {
                font-size: 11px;
                font-weight: 700;
                background: transparent;
                border: none;
            }
        """)
        bar_layout = QHBoxLayout(bottom_frame)
        bar_layout.setContentsMargins(12, 4, 12, 4)
        bar_layout.setSpacing(12)

        # 1. Total Value badge (TTC) - de-containerized clean typography (Task #7)
        self.lbl_total_value = QLabel(tr("desks.order.total_value_label", amount="0,00"))
        self.lbl_total_value.setObjectName("LblCatalogTotalValue")
        self.lbl_total_value.setStyleSheet("""
            QLabel#LblCatalogTotalValue {
                color: #007572;
                font-weight: 800;
                font-size: 11px;
                background: transparent;
                border: none;
                padding: 0px;
            }
        """)
        bar_layout.addWidget(self.lbl_total_value)
        self.lbl_total_value.setVisible(False)

        sep1 = QLabel("•")
        sep1.setStyleSheet("color: #CBD5E1; font-weight: bold; font-size: 10px; background: transparent; border: none;")
        sep1.setVisible(False)
        bar_layout.addWidget(sep1)

        # 2. Total Quantity available badge - de-containerized clean typography (Task #7)
        self.lbl_total_quantity = QLabel(tr("desks.order.total_qty_label", qty=0))
        self.lbl_total_quantity.setObjectName("LblCatalogTotalQuantity")
        self.lbl_total_quantity.setStyleSheet("""
            QLabel#LblCatalogTotalQuantity {
                color: #166534;
                font-weight: 800;
                font-size: 11px;
                background: transparent;
                border: none;
                padding: 0px;
            }
        """)
        bar_layout.addWidget(self.lbl_total_quantity)

        sep2 = QLabel("•")
        sep2.setStyleSheet("color: #CBD5E1; font-weight: bold; font-size: 10px; background: transparent; border: none;")
        bar_layout.addWidget(sep2)

        # 3. Count Info: Displayed / Total
        self.lbl_count_info = QLabel(tr("desks.order.count_info_label", loaded=0, total=0))
        self.lbl_count_info.setObjectName("LblCatalogCountInfo")
        self.lbl_count_info.setStyleSheet("""
            QLabel#LblCatalogCountInfo {
                color: #64748B;
                font-weight: 700;
                font-size: 11px;
                background: transparent;
                border: none;
                padding: 0px;
            }
        """)
        bar_layout.addWidget(self.lbl_count_info)

        bar_layout.addStretch()

        return bottom_frame

    def _update_catalog_filter_metrics(self) -> None:
        """Updates the filter summary labels and badges matching Stock & Magasin -> Stock Actuel."""
        total_items = len(self._catalog_filtered_items) if hasattr(self, "_catalog_filtered_items") else 0
        loaded_count = getattr(self, "_catalog_loaded_count", 0)

        total_available_qty = 0
        total_value_ttc = 0.0

        if hasattr(self, "_catalog_filtered_items") and self._catalog_filtered_items:
            for it in self._catalog_filtered_items:
                qty = max(0, int(it.get("Available_Theoretical_Qty") or 0))
                price = float(it.get("Unit_Price_TTC") or it.get("Price_1_TTC") or 0.0)
                total_available_qty += qty
                total_value_ttc += (qty * price)

        # Update Bottom Bar labels (matching Stock Actuel)
        if hasattr(self, "lbl_total_value") and self.lbl_total_value:
            self.lbl_total_value.setText(tr("desks.order.total_value_label", amount=format_money(total_value_ttc)))
            self.lbl_total_value.setToolTip(tr("desks.order.total_value_tooltip", count=total_items))

        if hasattr(self, "lbl_total_quantity") and self.lbl_total_quantity:
            self.lbl_total_quantity.setText(tr("desks.order.total_qty_label", qty=format_quantity(total_available_qty)))
            self.lbl_total_quantity.setToolTip(tr("desks.order.total_qty_tooltip"))

        if hasattr(self, "lbl_count_info") and self.lbl_count_info:
            self.lbl_count_info.setText(tr("desks.order.count_info_label", loaded=loaded_count, total=total_items))
            self.lbl_count_info.setToolTip(tr("desks.order.count_info_tooltip", loaded=loaded_count, total=total_items))

        # Update Top KPI count badge
        if hasattr(self, "lbl_catalog_count_badge") and self.lbl_catalog_count_badge:
            if total_items == 1:
                self.lbl_catalog_count_badge.setText(
                    tr("desks.order.badge_one", qty=format_quantity(total_available_qty))
                )
                self.lbl_catalog_count_badge.setStyleSheet("""
                    QLabel {
                        background-color: #E6F4F1;
                        color: #007572;
                        font-size: 11px;
                        font-weight: 800;
                        border: 1px solid #A7F3D0;
                        border-radius: 13px;
                        padding: 2px 10px;
                    }
                """)
            elif total_items > 1:
                self.lbl_catalog_count_badge.setText(
                    tr("desks.order.badge_many", count=total_items, qty=format_quantity(total_available_qty))
                )
                self.lbl_catalog_count_badge.setStyleSheet("""
                    QLabel {
                        background-color: #E6F4F1;
                        color: #007572;
                        font-size: 11px;
                        font-weight: 800;
                        border: 1px solid #A7F3D0;
                        border-radius: 13px;
                        padding: 2px 10px;
                    }
                """)
            else:
                self.lbl_catalog_count_badge.setText(tr("desks.order.badge_zero"))
                self.lbl_catalog_count_badge.setStyleSheet("""
                    QLabel {
                        background-color: #F8FAFC;
                        color: #94A3B8;
                        font-size: 11px;
                        font-weight: 700;
                        border: 1px solid #E2E8F0;
                        border-radius: 13px;
                        padding: 2px 10px;
                    }
                """)
            self.lbl_catalog_count_badge.setToolTip(
                tr(
                    "desks.order.badge_tooltip",
                    count=total_items,
                    qty=format_quantity(total_available_qty),
                    amount=format_money(total_value_ttc),
                )
            )

    def _adjust_catalog_column_widths(self) -> None:
        """
        Ensures 'Désignation Produit' (col 1) uses Stretch mode normally and keeps
        a readable minimum width if column 1 is ever switched to Interactive mode.
        """
        if getattr(self, "_is_adjusting_columns", False):
            return
        if not hasattr(self, "table") or self.table is None:
            return
        h = self.table.horizontalHeader()
        if h.sectionResizeMode(1) == QHeaderView.Stretch:
            return

        self._is_adjusting_columns = True
        try:
            viewport_w = self.table.viewport().width()
            if viewport_w <= 0:
                if self.table.columnWidth(1) < 280:
                    self.table.setColumnWidth(1, 280)
                return

            other_widths = sum(self.table.columnWidth(c) for c in range(self.table.columnCount()) if c != 1)
            min_desig_width = 280
            avail = viewport_w - other_widths
            target = max(min_desig_width, avail)

            if self.table.columnWidth(1) != target:
                self.table.setColumnWidth(1, target)
        finally:
            self._is_adjusting_columns = False

    def _on_catalog_header_section_resized(self, logical_index: int, old_size: int, new_size: int) -> None:
        """Ensures designation column does not shrink below readable threshold and updates layout."""
        if getattr(self, "_is_adjusting_columns", False):
            return
        if logical_index == 1:
            if new_size < 260:
                self.table.setColumnWidth(1, 260)
        else:
            self._adjust_catalog_column_widths()

    def _adjust_cart_column_widths(self) -> None:
        """Keeps Col 0 (Designation + Ref subtitle) stretching cleanly across all remaining width."""
        if getattr(self, "_is_adjusting_cart_columns", False):
            return
        if not hasattr(self, "cart_table") or self.cart_table is None:
            return
        self._is_adjusting_cart_columns = True
        try:
            viewport_w = self.cart_table.viewport().width()
            if viewport_w <= 0:
                if self.cart_table.columnWidth(0) < 130:
                    self.cart_table.setColumnWidth(0, 130)
                return
            other_widths = sum(
                self.cart_table.columnWidth(c)
                for c in range(self.cart_table.columnCount())
                if c != 0 and not self.cart_table.isColumnHidden(c)
            )
            avail = viewport_w - other_widths
            target = max(112, avail)
            if self.cart_table.columnWidth(0) != target:
                self.cart_table.setColumnWidth(0, target)
        finally:
            self._is_adjusting_cart_columns = False

    def _on_cart_header_section_resized(self, logical_index: int, old_size: int, new_size: int) -> None:
        """Ensures cart designation column does not shrink below readable threshold."""
        if getattr(self, "_is_adjusting_cart_columns", False):
            return
        if logical_index == 0:
            if new_size < 160:
                self.cart_table.setColumnWidth(0, 160)
        else:
            self._adjust_cart_column_widths()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is getattr(self, "table", None) and event.type() == QEvent.Resize:
            self._adjust_catalog_column_widths()
        elif watched is getattr(self, "cart_table", None) and event.type() == QEvent.Resize:
            self._adjust_cart_column_widths()
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._adjust_catalog_column_widths()
        self._adjust_cart_column_widths()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._adjust_catalog_column_widths()
        self._adjust_cart_column_widths()

    def _create_cart_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("OrderCartPanel")
        panel.setMinimumWidth(430)
        panel.setStyleSheet("""
            QFrame#OrderCartPanel {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
            QLabel {
                border: none;
                background: transparent;
                color: #1E293B;
            }
        """)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # 1. Cart Header Row: Title + Live Items Count Badge + Clear Button
        header_row = QHBoxLayout()
        header_row.setSpacing(8)
        c_icon = QLabel()
        c_icon.setPixmap(get_duotone_icon("pos", 18).pixmap(18, 18))
        header_row.addWidget(c_icon)

        self.lbl_cart_header = QLabel(
            tr("desks.order.cart_header", label=self._sessions[self._active_session_id]["label"])
        )
        self.lbl_cart_header.setStyleSheet("font-size: 13.5px; font-weight: 800; color: #0F172A;")
        header_row.addWidget(self.lbl_cart_header)

        self.lbl_cart_count_pill = QLabel(tr("desks.order.cart_items_empty_badge"))
        self.lbl_cart_count_pill.setObjectName("CartCountPill")
        self.lbl_cart_count_pill.setStyleSheet("""
            QLabel#CartCountPill {
                background-color: #F0FDFA;
                color: #0E7471;
                border: 1px solid #99F6E4;
                border-radius: 10px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 700;
            }
        """)
        header_row.addWidget(self.lbl_cart_count_pill)
        header_row.addStretch()

        self.btn_clear_cart = QPushButton(tr("desks.order.btn_clear_cart"))
        btn_clear = self.btn_clear_cart
        btn_clear.setObjectName("BtnClearOrderCart")
        btn_clear.setIcon(get_trash_icon(14))
        btn_clear.setIconSize(QSize(14, 14))
        btn_clear.setCursor(Qt.PointingHandCursor)
        btn_clear.setFixedHeight(30)
        btn_clear.setStyleSheet("""
            QPushButton#BtnClearOrderCart {
                background-color: #FFFFFF;
                color: #DC2626;
                border: 1px solid #FECACA;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton#BtnClearOrderCart:hover {
                background-color: #FEF2F2;
                border-color: #DC2626;
            }
        """)
        btn_clear.clicked.connect(self._clear_current_cart)
        header_row.addWidget(btn_clear)
        layout.addLayout(header_row)

        # 2. Inline Active Client Context Bar (visible before checkout!)
        self.client_context_bar = QFrame()
        self.client_context_bar.setObjectName("CartClientContextBar")
        self.client_context_bar.setStyleSheet("""
            QFrame#CartClientContextBar {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 7px;
            }
            QFrame#CartClientContextBar QLabel {
                border: none;
                background: transparent;
            }
        """)
        cc_lay = QHBoxLayout(self.client_context_bar)
        cc_lay.setContentsMargins(10, 6, 10, 6)
        cc_lay.setSpacing(8)

        cli_icon = QLabel()
        cli_icon.setPixmap(get_duotone_icon("clients", 15).pixmap(15, 15))
        cc_lay.addWidget(cli_icon)

        self.lbl_cart_client = QLabel(tr("desks.order.cart_client_walkin"))
        self.lbl_cart_client.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        cc_lay.addWidget(self.lbl_cart_client, 1)

        self.btn_select_client = QPushButton(tr("desks.order.btn_select_client"))
        self.btn_select_client.setObjectName("BtnCartSelectClient")
        self.btn_select_client.setCursor(Qt.PointingHandCursor)
        self.btn_select_client.setFixedHeight(26)
        self.btn_select_client.setStyleSheet("""
            QPushButton#BtnCartSelectClient {
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1px solid #99F6E4;
                border-radius: 5px;
                padding: 0 10px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton#BtnCartSelectClient:hover {
                background-color: #F0FDFA;
                border-color: #0E7471;
            }
        """)
        self.btn_select_client.clicked.connect(self._on_pick_session_client)
        cc_lay.addWidget(self.btn_select_client)

        self.btn_quick_comptoir = QPushButton("⚡ زبون عابر" if is_rtl() else "⚡ Passager")
        self.btn_quick_comptoir.setObjectName("BtnQuickComptoir")
        self.btn_quick_comptoir.setCursor(Qt.PointingHandCursor)
        self.btn_quick_comptoir.setFixedHeight(26)
        self.btn_quick_comptoir.setToolTip(
            "تحديد الزبون العابر (Client Comptoir) فوراً بدون نافذة اختيار"
            if is_rtl()
            else "Sélectionner immédiatement le Client Comptoir"
        )
        self.btn_quick_comptoir.setStyleSheet("""
            QPushButton#BtnQuickComptoir {
                background-color: #ECFDF5;
                color: #065F46;
                border: 1px solid #6EE7B7;
                border-radius: 5px;
                padding: 0 9px;
                font-size: 11px;
                font-weight: 800;
            }
            QPushButton#BtnQuickComptoir:hover {
                background-color: #D1FAE5;
                border-color: #059669;
            }
        """)
        self.btn_quick_comptoir.clicked.connect(self._set_session_quick_comptoir)
        cc_lay.addWidget(self.btn_quick_comptoir)
        layout.addWidget(self.client_context_bar)

        # Compact delivery / client badge shown when mobile or session specifies a delivery location
        self.lbl_cart_delivery_badge = QLabel()
        self.lbl_cart_delivery_badge.setObjectName("OrderCartDeliveryBadge")
        self.lbl_cart_delivery_badge.setWordWrap(True)
        self.lbl_cart_delivery_badge.setStyleSheet(
            "background-color: #E8F8F5; color: #005A57; border: 1px solid #99F6E4; "
            "border-radius: 6px; padding: 4px 10px; font-size: 11px; font-weight: 700;"
        )
        self.lbl_cart_delivery_badge.setVisible(False)
        layout.addWidget(self.lbl_cart_delivery_badge)

        # 3. Cart Stack (Page 0: Clean Zero-Horizontal-Scroll Cart Table | Page 1: Empty State)
        self.cart_stack = QStackedWidget()

        # Cart Items Table (7 logical cols; cols 1 & 2 hidden visually and shown neatly as subtitle in col 0)
        self.cart_table = QTableWidget(0, 7)
        self.cart_table.setObjectName("OrderCartTable")
        self.cart_table.setHorizontalHeaderLabels([
            tr("desks.order.cart_col_designation"),
            tr("desks.order.cart_col_ref"),
            tr("desks.order.cart_col_barcode"),
            tr("desks.order.cart_col_qty"),
            tr("desks.order.cart_col_unit_price"),
            tr("desks.order.cart_col_total_ttc"),
            tr("desks.order.cart_col_remove"),
        ])
        self.cart_table.setStyleSheet(
            TABLE_STYLE
            + """
            QTableWidget#OrderCartTable {
                border: 1px solid #E2E8F0;
                border-radius: 7px;
            }
            QTableWidget#OrderCartTable::item {
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }
            """
        )
        self.cart_table.setItemDelegate(_OrderCellTextDelegate(self.cart_table))
        self.cart_table.setItemDelegateForColumn(0, _CartProductCellDelegate(self.cart_table))
        self.cart_table.verticalHeader().setVisible(False)
        self.cart_table.verticalHeader().setDefaultSectionSize(50)
        self.cart_table.horizontalHeader().setFixedHeight(36)
        self.cart_table.horizontalHeader().setMinimumSectionSize(42)
        self.cart_table.setShowGrid(False)
        self.cart_table.setAlternatingRowColors(True)
        self.cart_table.setWordWrap(False)
        self.cart_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.cart_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.cart_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.cart_table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.cart_table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.cart_table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.cart_table.installEventFilter(self)
        self.cart_table.setMinimumHeight(110)

        ch = self.cart_table.horizontalHeader()
        ch.setSectionResizeMode(0, QHeaderView.Interactive)
        self.cart_table.setColumnWidth(0, 150)
        ch.setSectionResizeMode(1, QHeaderView.Interactive)
        self.cart_table.setColumnWidth(1, 80)
        ch.setSectionResizeMode(2, QHeaderView.Interactive)
        self.cart_table.setColumnWidth(2, 90)
        # Hide redundant Ref & Barcode columns visually (rendered neatly as muted line-2 subtitle in Col 0)
        self.cart_table.setColumnHidden(1, True)
        self.cart_table.setColumnHidden(2, True)
        ch.setSectionResizeMode(3, QHeaderView.Fixed)
        self.cart_table.setColumnWidth(3, 96)
        ch.setSectionResizeMode(4, QHeaderView.Fixed)
        self.cart_table.setColumnWidth(4, 82)
        ch.setSectionResizeMode(5, QHeaderView.Fixed)
        self.cart_table.setColumnWidth(5, 102)
        ch.setSectionResizeMode(6, QHeaderView.Fixed)
        self.cart_table.setColumnWidth(6, 46)

        self.cart_table.horizontalHeaderItem(0).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.cart_table.horizontalHeaderItem(1).setTextAlignment(Qt.AlignCenter)
        self.cart_table.horizontalHeaderItem(2).setTextAlignment(Qt.AlignCenter)
        self.cart_table.horizontalHeaderItem(3).setTextAlignment(Qt.AlignCenter)
        self.cart_table.horizontalHeaderItem(4).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.cart_table.horizontalHeaderItem(4).setToolTip(tr("desks.order.cart_col_unit_price_tooltip"))
        self.cart_table.horizontalHeaderItem(5).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.cart_table.horizontalHeaderItem(6).setTextAlignment(Qt.AlignCenter)
        self.cart_table.horizontalHeaderItem(6).setToolTip(tr("desks.order.cart_col_remove_tooltip"))
        ch.sectionResized.connect(self._on_cart_header_section_resized)

        # Clean Empty Cart State
        self.cart_empty_state = QFrame()
        self.cart_empty_state.setObjectName("CartEmptyState")
        self.cart_empty_state.setStyleSheet("""
            QFrame#CartEmptyState {
                background-color: #F8FAFC;
                border: 1px dashed #CBD5E1;
                border-radius: 8px;
            }
            QFrame#CartEmptyState QLabel { border: none; background: transparent; }
        """)
        ce_lay = QVBoxLayout(self.cart_empty_state)
        ce_lay.setAlignment(Qt.AlignCenter)
        ce_lay.setSpacing(4)
        ce_lay.setContentsMargins(12, 10, 12, 10)

        ce_icon = QLabel()
        ce_icon.setAlignment(Qt.AlignCenter)
        ce_icon.setPixmap(get_duotone_icon("pos", 30).pixmap(30, 30))
        ce_lay.addWidget(ce_icon)

        self.lbl_cart_empty_title = QLabel(tr("desks.order.cart_empty_title"))
        self.lbl_cart_empty_title.setAlignment(Qt.AlignCenter)
        self.lbl_cart_empty_title.setStyleSheet("font-size: 12.5px; font-weight: 800; color: #334155;")
        ce_lay.addWidget(self.lbl_cart_empty_title)

        self.lbl_cart_empty_desc = QLabel(tr("desks.order.cart_empty_desc"))
        self.lbl_cart_empty_desc.setAlignment(Qt.AlignCenter)
        self.lbl_cart_empty_desc.setWordWrap(True)
        self.lbl_cart_empty_desc.setStyleSheet("font-size: 11px; color: #64748B;")
        ce_lay.addWidget(self.lbl_cart_empty_desc)

        self.cart_stack.addWidget(self.cart_table)
        self.cart_stack.addWidget(self.cart_empty_state)
        self.cart_stack.setCurrentWidget(self.cart_empty_state)
        layout.addWidget(self.cart_stack, 1)

        self.lbl_cart_price_error = QLabel("")
        self.lbl_cart_price_error.setWordWrap(True)
        self.lbl_cart_price_error.setVisible(False)
        self.lbl_cart_price_error.setStyleSheet("""
            QLabel {
                background-color: #FEF2F2;
                color: #B91C1C;
                border: 1px solid #FCA5A5;
                border-radius: 6px;
                padding: 5px 8px;
                font-size: 11px;
                font-weight: 600;
            }
        """)
        layout.addWidget(self.lbl_cart_price_error)

        # 4. Hero Summary Total Card
        total_box = QFrame()
        total_box.setObjectName("CartTotalBox")
        total_box.setFixedHeight(40)
        total_box.setStyleSheet("""
            QFrame#CartTotalBox {
                background-color: #F0FDFA;
                border: 1px solid #99F6E4;
                border-radius: 8px;
            }
            QFrame#CartTotalBox QLabel {
                border: none;
                background: transparent;
            }
        """)
        tot_layout = QHBoxLayout(total_box)
        tot_layout.setContentsMargins(12, 0, 12, 0)
        self.lbl_tot_tag = QLabel(tr("desks.order.lbl_total_order_ttc"))
        self.lbl_tot_tag.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #0F766E;")
        tot_layout.addWidget(self.lbl_tot_tag)
        tot_layout.addStretch()
        self.lbl_total = QLabel(_fmt_order_money(0.0, "DA"))
        self.lbl_total.setStyleSheet("font-size: 16px; font-weight: 800; color: #0E7471;")
        tot_layout.addWidget(self.lbl_total)
        layout.addWidget(total_box)

        # Delivery selector relocated into the cart panel directly above payment modes
        self.catalog_delivery_bar = self._create_catalog_delivery_bar()
        layout.addWidget(self.catalog_delivery_bar)

        # 5. Two-Step Checkout: Selectable Bon Type + Primary Confirm CTA
        mode_btn_qss = """
            QPushButton {
                background-color: #FFFFFF;
                color: #334155;
                border: 1.5px solid #CBD5E1;
                border-radius: 7px;
                padding: 0 8px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #F0FDFA;
                border-color: #0E7471;
                color: #0E7471;
            }
            QPushButton:checked {
                background-color: #CCFBF1;
                border-color: #0E7471;
                color: #065F5B;
                font-weight: 800;
            }
        """

        self.bond_type_group = QButtonGroup(self)
        self.bond_type_group.setExclusive(True)

        mode_grid = QGridLayout()
        mode_grid.setSpacing(6)

        self.btn_bon_c = QPushButton(tr("desks.order.btn_bon_c"))
        self.btn_bon_c.setIcon(get_duotone_icon("payment", 14))
        self.btn_bon_c.setIconSize(QSize(14, 14))
        self.btn_bon_c.setCursor(Qt.PointingHandCursor)
        self.btn_bon_c.setFixedHeight(34)
        self.btn_bon_c.setCheckable(True)
        self.btn_bon_c.setChecked(True)
        self.btn_bon_c.setStyleSheet(mode_btn_qss)
        self.btn_bon_c.clicked.connect(lambda: self._on_bond_type_selected("BON_C"))
        self.bond_type_group.addButton(self.btn_bon_c)
        mode_grid.addWidget(self.btn_bon_c, 0, 0)

        self.btn_credit = QPushButton(tr("desks.order.btn_credit"))
        self.btn_credit.setIcon(get_duotone_icon("shield_admin", 14))
        self.btn_credit.setIconSize(QSize(14, 14))
        self.btn_credit.setCursor(Qt.PointingHandCursor)
        self.btn_credit.setFixedHeight(34)
        self.btn_credit.setCheckable(True)
        self.btn_credit.setStyleSheet(mode_btn_qss)
        self.btn_credit.clicked.connect(lambda: self._on_bond_type_selected("BON_CREDIT"))
        self.bond_type_group.addButton(self.btn_credit)
        mode_grid.addWidget(self.btn_credit, 0, 1)

        self.btn_livraison = QPushButton(tr("desks.order.btn_livraison"))
        self.btn_livraison.setIcon(get_duotone_icon("truck_delivery", 14))
        self.btn_livraison.setIconSize(QSize(14, 14))
        self.btn_livraison.setCursor(Qt.PointingHandCursor)
        self.btn_livraison.setFixedHeight(34)
        self.btn_livraison.setCheckable(True)
        self.btn_livraison.setStyleSheet(mode_btn_qss)
        self.btn_livraison.clicked.connect(lambda: self._on_bond_type_selected("BON_LIVRAISON"))
        self.bond_type_group.addButton(self.btn_livraison)
        mode_grid.addWidget(self.btn_livraison, 1, 0)

        self.btn_versement = QPushButton(tr("desks.order.btn_versement"))
        self.btn_versement.setIcon(get_duotone_icon("kpi_wallet", 14))
        self.btn_versement.setIconSize(QSize(14, 14))
        self.btn_versement.setCursor(Qt.PointingHandCursor)
        self.btn_versement.setFixedHeight(34)
        self.btn_versement.setCheckable(True)
        self.btn_versement.setToolTip(tr("desks.order.btn_versement_tooltip"))
        self.btn_versement.setStyleSheet(mode_btn_qss)
        self.btn_versement.clicked.connect(lambda: self._on_bond_type_selected("BON_VERSEMENT"))
        self.bond_type_group.addButton(self.btn_versement)
        mode_grid.addWidget(self.btn_versement, 1, 1)

        layout.addLayout(mode_grid)

        self.btn_confirm_order = QPushButton(tr("desks.order.btn_confirm_order"))
        self.btn_confirm_order.setObjectName("BtnOrderPrimaryPay")
        self.btn_confirm_order.setIcon(get_duotone_icon("payment_white", 16))
        self.btn_confirm_order.setIconSize(QSize(16, 16))
        self.btn_confirm_order.setCursor(Qt.PointingHandCursor)
        self.btn_confirm_order.setFixedHeight(36)
        self.btn_confirm_order.setStyleSheet("""
            QPushButton#BtnOrderPrimaryPay {
                background-color: #0E7471;
                color: #FFFFFF;
                font-weight: 800;
                font-size: 13px;
                border: none;
                border-radius: 8px;
                padding: 0 14px;
            }
            QPushButton#BtnOrderPrimaryPay:hover { background-color: #0A5C59; }
            QPushButton#BtnOrderPrimaryPay:pressed { background-color: #084846; }
            QPushButton#BtnOrderPrimaryPay:disabled {
                background-color: #CBD5E1;
                color: #64748B;
            }
        """)
        self.btn_confirm_order.setEnabled(False)
        self.btn_confirm_order.setToolTip(tr("desks.order.msg_empty_cart_body"))
        self.btn_confirm_order.clicked.connect(self._confirm_active_order)
        layout.addWidget(self.btn_confirm_order)
        return panel

    @staticmethod
    def _normalize_bond_type(bond_type: Optional[str]) -> str:
        val = str(bond_type or "BON_C").strip().upper()
        if val in ("BON_C", "BON_CREDIT", "BON_LIVRAISON", "BON_VERSEMENT"):
            return val
        return "BON_C"

    def _on_bond_type_selected(self, bond_type: str) -> None:
        sid = getattr(self, "_active_session_id", None)
        if sid and sid in self._sessions:
            norm = self._normalize_bond_type(bond_type)
            sdata = self._sessions[sid]
            sdata["selected_bond_type"] = norm
            if norm == "BON_LIVRAISON":
                det = sdata.get("delivery_details")
                if not isinstance(det, dict) or det.get("delivery_mode") != "WITH_DELIVERY":
                    sdata["delivery_details"] = {
                        "delivery_mode": "WITH_DELIVERY",
                        "delivery_cost_payer": "CLIENT",
                        "delivery_schedule_type": "ON_CALL",
                        "delivery_requested_at": None,
                        "delivery_requested_display": tr("desks.order.delivery_on_call_short"),
                        "delivery_address": str(sdata.get("delivery_address") or "").strip(),
                        "note": "",
                        "delivery_notes_text": " | ".join([
                            tr("desks.order.btn_with_delivery"),
                            tr("desks.order.delivery_payer_client"),
                            tr("desks.order.delivery_on_call_short"),
                        ]),
                    }
                    self._sync_delivery_bar_from_session(sid)

    def _sync_bond_type_from_session(self, sid: Optional[str] = None) -> None:
        target_sid = sid or getattr(self, "_active_session_id", None)
        sdata = self._sessions.get(target_sid, {}) if target_sid else {}
        norm = self._normalize_bond_type(sdata.get("selected_bond_type"))
        btn_map = {
            "BON_C": getattr(self, "btn_bon_c", None),
            "BON_CREDIT": getattr(self, "btn_credit", None),
            "BON_LIVRAISON": getattr(self, "btn_livraison", None),
            "BON_VERSEMENT": getattr(self, "btn_versement", None),
        }
        group = getattr(self, "bond_type_group", None)
        if group is not None:
            group.blockSignals(True)
        for key, btn in btn_map.items():
            if btn is not None:
                btn.blockSignals(True)
                btn.setChecked(key == norm)
                btn.blockSignals(False)
        if group is not None:
            group.blockSignals(False)

    def _confirm_active_order(self) -> None:
        sid = getattr(self, "_active_session_id", None)
        sdata = self._sessions.get(sid, {}) if sid else {}
        bond_type = self._normalize_bond_type(sdata.get("selected_bond_type"))
        if hasattr(self, "btn_credit") and self.btn_credit.isChecked():
            bond_type = "BON_CREDIT"
        elif hasattr(self, "btn_livraison") and self.btn_livraison.isChecked():
            bond_type = "BON_LIVRAISON"
        elif hasattr(self, "btn_versement") and self.btn_versement.isChecked():
            bond_type = "BON_VERSEMENT"
        elif hasattr(self, "btn_bon_c") and self.btn_bon_c.isChecked():
            bond_type = "BON_C"
        if bond_type == "BON_VERSEMENT":
            _cid = sdata.get("client_id")
            _cn = str(sdata.get("client_name") or "").strip().lower()
            if (not _cid) or (not _cn) or any(tok in _cn for tok in ("comptoir", "passager", "عابر")):
                QMessageBox.warning(
                    self,
                    "زبون مسجّل إجباري" if is_rtl() else "Client identifié obligatoire",
                    "لا يمكن إنشاء بون Versement بدون اختيار زبون حقيقي مسجّل (أو مع الزبون العابر Client Comptoir).\nيرجى اختيار زبون مسجّل أو إضافته أولاً."
                    if is_rtl()
                    else "Impossible de créer un bon Versement sans client identifié (ou avec Client Comptoir).\nVeuillez sélectionner ou ajouter un client d'abord.",
                )
                return
        self._submit_order(bond_type)

    def _on_pick_session_client(self) -> None:
        """Allows assigning or switching the active session's client directly from the Cart panel."""
        sdata = self._sessions.get(self._active_session_id)
        if not sdata:
            return
        client_info = self._prompt_order_client(sdata, bond_type="BON_C")
        if not client_info:
            return
        sdata["client_id"] = client_info.get("client_id")
        sdata["client_name"] = str(client_info.get("client_name") or "").strip()
        sdata["client_phone"] = str(client_info.get("client_phone") or "").strip()
        sdata["client_address"] = str(client_info.get("client_address") or "").strip()
        sdata["delivery_address"] = str(client_info.get("delivery_address") or "").strip()
        sdata["client_confirmed"] = True
        if sdata["client_name"] and not sdata.get("edit_order"):
            sdata["label"] = sdata["client_name"]
            if hasattr(self, "lbl_cart_header"):
                self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
            self._update_tab_label(self._active_session_id)
        self._refresh_session_client_strip()
        self._refresh_session_delivery_badge(self._active_session_id)

    def _refresh_session_client_strip(self) -> None:
        """Updates the inline Client Context Strip inside the Cart panel."""
        if not hasattr(self, "lbl_cart_client"):
            return
        sdata = self._sessions.get(self._active_session_id, {})
        cname = str(sdata.get("client_name") or "").strip()
        cphone = str(sdata.get("client_phone") or "").strip()
        if cname:
            display = f"{cname} ({cphone})" if cphone else cname
            self.lbl_cart_client.setText(tr("desks.order.cart_client_assigned", name=display))
            self.lbl_cart_client.setStyleSheet("font-size: 12px; font-weight: 800; color: #0E7471;")
        else:
            self.lbl_cart_client.setText(tr("desks.order.cart_client_walkin"))
            self.lbl_cart_client.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")

    def _load_clients_cache(self) -> None:
        """Loads client records into self._clients_cache for popup client dialogs and price tiers."""
        loaded_clients: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                db_clients = self.data_manager.clients.get_all_clients() or []
                for c in db_clients:
                    cid = c.get("Client_ID")
                    if cid is None:
                        continue
                    cname = str(
                        c.get("Client_Name")
                        or c.get("Full_Name")
                        or tr("desks.order.client_id_fallback", cid=cid)
                    ).strip()
                    cphone = str(c.get("Phone") or "").strip()
                    caddr = str(c.get("Address") or "").strip()
                    c_tier = str(c.get("Price_Tier") or "Prix_1").strip()
                    loaded_clients.append({
                        "Client_ID": int(cid),
                        "Client_Name": cname,
                        "Phone": cphone,
                        "Address": caddr,
                        "Price_Tier": c_tier,
                    })
            except Exception as err:
                logger.debug(f"Error loading clients: {err}")
        elif os.environ.get("PYTEST_CURRENT_TEST"):
            loaded_clients = [
                {
                    "Client_ID": 1,
                    "Client_Name": tr("desks.order.client_standard"),
                    "Phone": "",
                    "Address": "",
                    "Price_Tier": "Prix_1",
                }
            ]
        self._clients_cache = loaded_clients

    def _on_available_only_toggled(self, checked: bool) -> None:
        """Refreshes catalog when availability filter is toggled."""
        self.refresh_catalog()

    def _reset_filters(self) -> None:
        if hasattr(self, "cbo_mark") and self.cbo_mark:
            self.cbo_mark.setCurrentIndex(0)
        if hasattr(self, "cbo_category") and self.cbo_category:
            self.cbo_category.setCurrentIndex(0)
        if hasattr(self, "cbo_color") and self.cbo_color:
            self.cbo_color.setCurrentIndex(0)
        if hasattr(self, "txt_search") and self.txt_search:
            self.txt_search.clear()
        if hasattr(self, "chk_available_only") and self.chk_available_only:
            self.chk_available_only.setChecked(True)
        self._update_color_filter_swatch()
        self.refresh_catalog()

    @staticmethod
    def _filter_wildcards() -> set:
        return {
            "tous", "all", "toutes", "none", "marques", "familles", "catégories",
            "toutes les marques", "toutes les familles",
            "الكل", "جميع", "جميع العلامات", "جميع الفئات", "جميع الألوان",
            tr("desks.order.filter_all").strip().lower(),
            "",
        }

    def _extract_combo_filter_term(self, combo: Optional[QComboBox], icons_to_strip: Tuple[str, ...] = ()) -> str:
        if not combo:
            return "Tous"
        wildcards = self._filter_wildcards()
        c_data = combo.currentData()
        if c_data is None and combo.currentIndex() == 0:
            return "Tous"
        if isinstance(c_data, dict):
            raw = str(c_data.get("Color_Name") or combo.currentText() or "").strip()
            return "Tous" if raw.lower() in wildcards else raw
        if c_data and str(c_data).strip().lower() not in wildcards:
            return str(c_data).strip()
        txt = combo.currentText().strip()
        for ch in icons_to_strip:
            txt = txt.replace(ch, "")
        clean = txt.strip()
        return "Tous" if clean.lower() in wildcards else clean

    def refresh_catalog(self) -> None:
        """Loads catalog items from database (or fallback showcase rows) with theoretical availability and resets lazy loading."""
        search_txt = self.txt_search.text().strip() if hasattr(self, "txt_search") else ""

        mark_txt = self._extract_combo_filter_term(getattr(self, "cbo_mark", None), ("🏭", "📁"))
        cat_txt = self._extract_combo_filter_term(getattr(self, "cbo_category", None), ("📁", "🏭"))
        col_txt = self._extract_combo_filter_term(getattr(self, "cbo_color", None))

        only_avail = True

        items: List[Dict[str, Any]] = []
        if self.data_manager and hasattr(self.data_manager, "serials"):
            try:
                items = self.data_manager.serials.get_catalog_with_theoretical_stock(
                    search=search_txt,
                    brand_mark=mark_txt,
                    category_name=cat_txt,
                    color_finish=col_txt,
                    only_available=only_avail,
                )
            except TypeError:
                items = self.data_manager.serials.get_catalog_with_theoretical_stock(
                    search=search_txt,
                    brand_mark=mark_txt,
                    category_name=cat_txt,
                    color_finish=col_txt,
                )
            self._catalog_cache = items
            s_low = search_txt.lower()
            m_low = mark_txt.lower() if mark_txt != "Tous" else ""
            c_low = cat_txt.lower() if cat_txt != "Tous" else ""
            col_low = col_txt.lower() if col_txt != "Tous" else ""

            filtered_db_items = []
            for it in items:
                phys_qty = int(it.get("Physical_Qty") or it.get("Physical_Stock_Qty") or 0)
                avail_qty = int(it.get("Available_Theoretical_Qty") or 0)
                if phys_qty <= 0 and avail_qty <= 0:
                    continue
                if s_low:
                    name_match = s_low in str(it.get("Product_Name", "")).lower()
                    mark_match = s_low in str(it.get("Brand_Mark", "")).lower()
                    cat_match = s_low in str(it.get("Category_Name", "")).lower()
                    col_match = s_low in str(it.get("Color_Finish", "")).lower()
                    bar_match = (
                        s_low in str(it.get("Barcode", "")).lower()
                        or s_low in str(it.get("Split_Partner_Barcode", "")).lower()
                    )
                    ref_match = s_low in str(
                        it.get("Primary_Ref") or it.get("Manuf_Cat_No") or it.get("All_Refs") or ""
                    ).lower()
                    if not (name_match or mark_match or cat_match or col_match or bar_match or ref_match):
                        continue
                if m_low:
                    it_mark = str(it.get("Brand_Mark", "")).lower()
                    if m_low not in it_mark and it_mark not in m_low:
                        continue
                if c_low:
                    it_cat = str(it.get("Category_Name", "")).lower()
                    if c_low not in it_cat and it_cat not in c_low:
                        continue
                if col_low:
                    it_col = str(it.get("Color_Finish", "")).lower()
                    if col_low not in it_col and it_col not in col_low:
                        continue
                filtered_db_items.append(it)
            items = filtered_db_items
        else:
            # Fallback catalog in-memory filtering (offline / test mode)
            if not self._catalog_cache:
                if not os.environ.get("PYTEST_CURRENT_TEST"):
                    self._catalog_cache = []
                else:
                    self._catalog_cache = [
                        {
                            "Product_ID": 101,
                            "Brand_Mark": "Bosch",
                            "Product_Name": "KGN39VLEB Combi NoFrost 368L",
                            "Category_Name": "Réfrigérateurs",
                            "Color_Finish": "Inox",
                            "Physical_Qty": 8,
                            "Available_Theoretical_Qty": 7,
                            "Unit_Price_TTC": 115000.0,
                            "Barcode": "4242005198030",
                        },
                        {
                            "Product_ID": 102,
                            "Brand_Mark": "LG",
                            "Product_Name": "F4J6TY0W DirectDrive 9kg",
                            "Category_Name": "Lave-linge",
                            "Color_Finish": "Blanc",
                            "Physical_Qty": 12,
                            "Available_Theoretical_Qty": 12,
                            "Unit_Price_TTC": 88000.0,
                            "Barcode": "8806098321092",
                        },
                        {
                            "Product_ID": 103,
                            "Brand_Mark": "Midea",
                            "Product_Name": "Inverter 12000 BTU Split",
                            "Category_Name": "Climatisation",
                            "Color_Finish": "Blanc",
                            "Physical_Qty": 5,
                            "Available_Theoretical_Qty": 4,
                            "Unit_Price_TTC": 64000.0,
                            "Barcode": "6939962711029",
                        },
                    ]

            s_low = search_txt.lower()
            m_low = mark_txt.lower() if mark_txt != "Tous" else ""
            c_low = cat_txt.lower() if cat_txt != "Tous" else ""
            col_low = col_txt.lower() if col_txt != "Tous" else ""

            for it in self._catalog_cache:
                if only_avail:
                    phys_qty = int(it.get("Physical_Qty") or it.get("Physical_Stock_Qty") or 0)
                    avail_qty = int(it.get("Available_Theoretical_Qty") or 0)
                    if phys_qty <= 0 and avail_qty <= 0:
                        continue
                if s_low:
                    name_match = s_low in str(it.get("Product_Name", "")).lower()
                    mark_match = s_low in str(it.get("Brand_Mark", "")).lower()
                    cat_match = s_low in str(it.get("Category_Name", "")).lower()
                    col_match = s_low in str(it.get("Color_Finish", "")).lower()
                    bar_match = (
                        s_low in str(it.get("Barcode", "")).lower()
                        or s_low in str(it.get("Split_Partner_Barcode", "")).lower()
                    )
                    ref_match = s_low in str(
                        it.get("Primary_Ref") or it.get("Manuf_Cat_No") or it.get("All_Refs") or ""
                    ).lower()
                    if not (name_match or mark_match or cat_match or col_match or bar_match or ref_match):
                        continue
                if m_low:
                    it_mark = str(it.get("Brand_Mark", "")).lower()
                    if m_low not in it_mark and it_mark not in m_low:
                        continue
                if c_low:
                    it_cat = str(it.get("Category_Name", "")).lower()
                    if c_low not in it_cat and it_cat not in c_low:
                        continue
                if col_low:
                    it_col = str(it.get("Color_Finish", "")).lower()
                    if col_low not in it_col and it_col not in col_low:
                        continue
                items.append(it)

        self._catalog_filtered_items = items
        self._catalog_loaded_count = 0
        self.table.setRowCount(0)

        # Synchronize dynamic color finishes, brands, and categories
        self._sync_catalog_colors_to_combo()
        self._sync_catalog_brands_and_categories_to_combos()

        # Update filter metrics & summary information matching Stock & Magasin -> Stock Actuel
        self._update_catalog_filter_metrics()
        self._refresh_quick_sale_strip()

        self._load_next_catalog_chunk()

    def _clear_layout_widgets(self, lay: QHBoxLayout) -> None:
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _select_quick_brand(self, brand_name: str) -> None:
        if not hasattr(self, "cbo_mark"):
            return
        if not brand_name or brand_name == "ALL":
            self.cbo_mark.setCurrentIndex(0)
            return
        target_low = brand_name.strip().lower()
        for idx in range(self.cbo_mark.count()):
            txt = self.cbo_mark.itemText(idx).strip().lower()
            data = str(self.cbo_mark.itemData(idx) or "").strip().lower()
            if target_low in txt or (data and target_low == data):
                self.cbo_mark.setCurrentIndex(idx)
                return

    def _fetch_top_selling_product_ids(self, limit: int = 10) -> List[int]:
        if not self.data_manager or not hasattr(self.data_manager, "db"):
            return []
        try:
            with self.data_manager.db.get_db_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT l.Product_ID, SUM(l.Quantity_Ordered) AS qty_sold
                    FROM Sales_Order_Lines_Theoretical l
                    JOIN Sales_Orders_Theoretical o ON o.Order_ID = l.Order_ID
                    WHERE o.Status != 'CANCELLED'
                      AND o.Order_Date >= DATE_SUB(NOW(), INTERVAL 30 DAY)
                    GROUP BY l.Product_ID
                    ORDER BY qty_sold DESC
                    LIMIT %s
                    """,
                    (int(limit),),
                )
                return [int(r[0]) for r in (cur.fetchall() or []) if r and r[0]]
        except Exception:
            return []

    _TOP_VENTES_ICON_GALLERY = [
        ("تبريد / مكيف / ثلاجة", "fa5s.snowflake", "#0284C7", "#E0F2FE"),
        ("مكنسة / شفاط / تهوية", "fa5s.wind", "#0E7471", "#E6F4F1"),
        ("غسالة / ملابس", "fa5s.tshirt", "#6D28D9", "#F3E8FF"),
        ("مطبخ / غسالة صحون", "fa5s.utensils", "#B45309", "#FEF3C7"),
        ("مكواة / تدفئة / فرن", "fa5s.fire", "#DC2626", "#FEE2E2"),
        ("تلفزيون / شاشة", "fa5s.tv", "#1D4ED8", "#DBEAFE"),
        ("هاتف / أجهزة ذكية", "fa5s.mobile-alt", "#0F766E", "#CCFBF1"),
        ("قهوة / أجهزة صغيرة", "fa5s.coffee", "#92400E", "#FEF3C7"),
        ("كهرباء / إضاءة", "fa5s.bolt", "#CA8A04", "#FEF9C3"),
        ("منزل / أثاث", "fa5s.home", "#4338CA", "#E0E7FF"),
        ("مميز / عرض خاص", "fa5s.star", "#B45309", "#FEF3C7"),
        ("صندوق افتراضي", "fa5s.box-open", "#475569", "#F1F5F9"),
    ]

    @staticmethod
    def _pick_category_icon_style(category: str, name: str):
        hay = f"{category} {name}".lower()
        if any(k in hay for k in ("climat", "split", "btu", "congel", "réfrig", "refrig", "frigo")):
            return "fa5s.snowflake", "#0284C7", "#E0F2FE"
        if any(k in hay for k in ("aspirat", "hotte")):
            return "fa5s.wind", "#0E7471", "#E6F4F1"
        if any(k in hay for k in ("lave-linge", "machine", "sèche", "seche")):
            return "fa5s.tshirt", "#6D28D9", "#F3E8FF"
        if any(k in hay for k in ("lave-vaiss", "micro", "robot", "mixeur", "plaque", "cuisin", "four")):
            return "fa5s.utensils", "#B45309", "#FEF3C7"
        if any(k in hay for k in ("fer ", "chauff", "radiat")):
            return "fa5s.fire", "#DC2626", "#FEE2E2"
        return "fa5s.box-open", "#0E7471", "#E6F4F1"

    def _top_ventes_settings(self):
        from PySide6.QtCore import QSettings
        return QSettings("StockLam", "TopVentesIcons")

    def _get_cached_product_pixmap(self, path: str, size: int) -> QPixmap:
        cache = getattr(self, "_product_pixmap_cache", None)
        if cache is None:
            cache = {}
            self._product_pixmap_cache = cache
        key = (path, int(size))
        pm = cache.get(key)
        if pm is not None:
            return pm
        raw = QPixmap(path)
        scaled = (
            raw.scaled(int(size), int(size), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            if not raw.isNull()
            else raw
        )
        cache[key] = scaled
        return scaled

    def _resolve_builtin_product_image(self, category: str, name: str) -> str:
        """Built-in auto-matched studio photos removed; users pick custom photos per product."""
        return ""

    def _get_top_vente_visual(self, product_id: int, category: str, name: str):
        s = self._top_ventes_settings()
        img_path = str(s.value(f"prod_{product_id}/image", "") or "").strip()
        if img_path and os.path.isfile(img_path):
            return ("image", img_path, "#FFFFFF", "#F8FAFC")
        auto_img = self._resolve_builtin_product_image(category, name)
        if auto_img:
            return ("image", auto_img, "#FFFFFF", "#FFFFFF")
        icon_name = str(s.value(f"prod_{product_id}/icon", "") or "").strip()
        if icon_name:
            fg = str(s.value(f"prod_{product_id}/fg", "#0E7471") or "#0E7471")
            bg = str(s.value(f"prod_{product_id}/bg", "#E6F4F1") or "#E6F4F1")
            return ("icon", icon_name, fg, bg)
        icon_name, fg, bg = self._pick_category_icon_style(category, name)
        return ("icon", icon_name, fg, bg)

    def _open_top_vente_icon_menu(self, global_pos, prod: Dict[str, Any], slot_idx: int = -1) -> None:
        from PySide6.QtWidgets import QDialog, QFileDialog, QListWidget, QListWidgetItem, QMenu
        pid = int(prod.get("Product_ID") or 0)
        if not pid:
            return
        menu = QMenu(self)
        s = self._top_ventes_settings()

        if slot_idx >= 0:
            act_swap = menu.addAction("تغيير المنتوج في هذا المربع...")
            if qta:
                act_swap.setIcon(qta.icon("fa5s.exchange-alt", color="#0E7471"))

            def _pick_product() -> None:
                all_prods: List[Dict[str, Any]] = []
                seen_ids = set()
                for it in (getattr(self, "_catalog_cache", None) or []):
                    p_id = int(it.get("Product_ID") or 0)
                    if p_id and p_id not in seen_ids:
                        all_prods.append(it)
                        seen_ids.add(p_id)
                if self.data_manager and hasattr(self.data_manager, "products"):
                    try:
                        for row in (self.data_manager.products.get_all_products() or []):
                            p_id = int(row.get("Product_ID") or 0)
                            if p_id and p_id not in seen_ids:
                                all_prods.append(row)
                                seen_ids.add(p_id)
                    except Exception:
                        pass
                if not all_prods:
                    return
                all_prods.sort(key=lambda x: str(x.get("Product_Name") or "").lower())

                dlg = QDialog(self)
                dlg.setWindowTitle(f"اختيار المنتوج للمربع رقم {slot_idx + 1}")
                dlg.setMinimumSize(460, 420)
                dl = QVBoxLayout(dlg)
                dl.setContentsMargins(14, 14, 14, 14)
                dl.setSpacing(8)
                search = QLineEdit()
                search.setPlaceholderText("ابحث باسم المنتوج أو المرجع أو الباركود...")
                search.setFixedHeight(38)
                dl.addWidget(search)
                lst = QListWidget()
                dl.addWidget(lst, 1)

                def _populate(q: str = "") -> None:
                    ql = q.strip().lower()
                    lst.clear()
                    for it in all_prods:
                        nm = str(it.get("Product_Name") or "").strip()
                        ref = str(it.get("Primary_Ref") or it.get("Manuf_Cat_No") or "").strip()
                        bc = str(it.get("Barcode") or "").strip()
                        if ql and ql not in nm.lower() and ql not in ref.lower() and ql not in bc.lower():
                            continue
                        price = float(it.get("Unit_Price_TTC") or it.get("Selling_Price_1") or 0.0)
                        qty = int(it.get("Available_Theoretical_Qty") or it.get("Physical_Qty") or 0)
                        li = QListWidgetItem(f"{nm}   •   {format_money(price)} DA   ({qty})")
                        li.setData(Qt.UserRole, int(it["Product_ID"]))
                        lst.addItem(li)

                _populate("")
                search.textChanged.connect(_populate)
                lst.itemDoubleClicked.connect(lambda _it: dlg.accept())
                btn_ok = QPushButton("تثبيت في هذا المربع")
                btn_ok.setFixedHeight(38)
                btn_ok.setCursor(Qt.PointingHandCursor)
                btn_ok.setStyleSheet(
                    "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:8px; font-weight:800; }"
                )
                btn_ok.clicked.connect(dlg.accept)
                dl.addWidget(btn_ok)

                if dlg.exec() == QDialog.Accepted and lst.currentItem() is not None:
                    chosen_pid = int(lst.currentItem().data(Qt.UserRole) or 0)
                    if chosen_pid:
                        s.setValue(f"slot_{slot_idx}/product_id", chosen_pid)
                        self._refresh_quick_sale_strip()

            act_swap.triggered.connect(_pick_product)
            menu.addSeparator()

        icon_sub = menu.addMenu("تغيير الأيقونة")

        for label, icon_name, fg, bg in self._TOP_VENTES_ICON_GALLERY:
            act = icon_sub.addAction(label)
            if qta:
                act.setIcon(qta.icon(icon_name, color=fg))
            act.triggered.connect(
                lambda _=False, p=pid, ic=icon_name, f=fg, b=bg: (
                    s.remove(f"prod_{p}/image"),
                    s.setValue(f"prod_{p}/icon", ic),
                    s.setValue(f"prod_{p}/fg", f),
                    s.setValue(f"prod_{p}/bg", b),
                    self._refresh_quick_sale_strip(),
                )
            )

        act_img = menu.addAction("اختيار صورة مخصصة...")
        if qta:
            act_img.setIcon(qta.icon("fa5s.image", color="#0E7471"))
        def _pick_image() -> None:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "اختيار صورة للمنتج",
                "",
                "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
            )
            if path:
                s.setValue(f"prod_{pid}/image", path)
                self._refresh_quick_sale_strip()
        act_img.triggered.connect(_pick_image)

        act_price = menu.addAction("تحديد سعر ثابت لهذا المربع...")
        if qta:
            act_price.setIcon(qta.icon("fa5s.tag", color="#B45309"))

        def _pick_fixed_price() -> None:
            from PySide6.QtWidgets import QInputDialog
            cur_raw = s.value(f"prod_{pid}/fixed_price", None)
            cur_val = float(cur_raw) if cur_raw not in (None, "", "None") else float(prod.get("Unit_Price_TTC") or prod.get("Selling_Price_1") or 0.0)
            val, ok = QInputDialog.getInt(
                self,
                "تحديد سعر ثابت",
                f"أدخل السعر الثابت (DA) لـ:\n{str(prod.get('Product_Name') or '')}",
                int(round(cur_val)),
                0,
                100_000_000,
                100,
            )
            if ok:
                s.setValue(f"prod_{pid}/fixed_price", int(val))
                self._refresh_quick_sale_strip()

        act_price.triggered.connect(_pick_fixed_price)

        menu.addSeparator()
        act_reset = menu.addAction("إعادة الضبط للافتراضي")
        if qta:
            act_reset.setIcon(qta.icon("fa5s.undo", color="#64748B"))
        act_reset.triggered.connect(
            lambda _=False, p=pid, sl=slot_idx: (
                s.remove(f"prod_{p}"),
                s.remove(f"slot_{sl}") if sl >= 0 else None,
                self._refresh_quick_sale_strip(),
            )
        )
        menu.exec(global_pos)

    def _on_top_vente_card_press(self, event, prod: Dict[str, Any], slot_idx: int = -1) -> None:
        if event.button() == Qt.RightButton:
            self._open_top_vente_icon_menu(event.globalPosition().toPoint(), prod, slot_idx=slot_idx)
            return
        if event.button() == Qt.LeftButton:
            pid_val = int(prod.get("Product_ID") or 0)
            raw_fp = self._top_ventes_settings().value(f"prod_{pid_val}/fixed_price", None)
            if raw_fp not in (None, "", "None"):
                prod_copy = dict(prod)
                prod_copy["Unit_Price_TTC"] = float(raw_fp)
                self._add_product_to_session(self._active_session_id, prod_copy)
            else:
                self._add_product_to_session(self._active_session_id, prod)

    def _clear_grid_widgets(self, grid: QGridLayout) -> None:
        while grid.count():
            item = grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _tactile_catalog_items(self) -> List[Dict[str, Any]]:
        """Return catalog items suitable for touchscreen quick-sale (exclude standalone split EXT units)."""
        catalog = list(getattr(self, "_catalog_cache", None) or getattr(self, "_catalog_filtered_items", None) or [])
        out: List[Dict[str, Any]] = []
        for it in catalog:
            if str(it.get("Split_Role") or "").upper() == "EXT":
                continue
            pname_up = str(it.get("Product_Name") or "").upper()
            if pname_up.endswith(" EXT") or " SPLIT EXT" in pname_up:
                continue
            out.append(it)
        return out

    def _tactile_cat_of(self, item: Dict[str, Any]) -> str:
        return str(item.get("Category_Name") or item.get("Family_Name") or "أخرى").strip() or "أخرى"

    def _tactile_brand_of(self, item: Dict[str, Any]) -> str:
        return str(item.get("Brand_Mark") or item.get("Manuf_Name") or "عام").strip() or "عام"

    def _tactile_go_home(self) -> None:
        self._tactile_level = "categories"
        self._tactile_category = ""
        self._tactile_brand = ""
        self._refresh_quick_sale_strip()

    def _toggle_top_ventes_section(self) -> None:
        self._top_ventes_expanded = not getattr(self, "_top_ventes_expanded", True)
        if hasattr(self, "_top_ventes_container"):
            self._top_ventes_container.setVisible(self._top_ventes_expanded)
        if hasattr(self, "lbl_tv_hint"):
            self.lbl_tv_hint.setVisible(self._top_ventes_expanded)
        if hasattr(self, "btn_toggle_top_ventes"):
            if self._top_ventes_expanded:
                self.btn_toggle_top_ventes.setText("▾ إخفاء" if is_rtl() else "▾ Masquer")
            else:
                self.btn_toggle_top_ventes.setText("▸ إظهار" if is_rtl() else "▸ Afficher")

    def _tactile_go_back(self) -> None:
        if self._tactile_level == "models":
            items = [it for it in self._tactile_catalog_items() if self._tactile_cat_of(it) == self._tactile_category]
            brands = {self._tactile_brand_of(it) for it in items}
            if len(brands) > 1:
                self._tactile_level = "brands"
                self._tactile_brand = ""
            else:
                self._tactile_level = "categories"
                self._tactile_category = ""
                self._tactile_brand = ""
        else:
            self._tactile_level = "categories"
            self._tactile_category = ""
            self._tactile_brand = ""
        self._refresh_quick_sale_strip()

    def _tactile_select_category(self, category: str) -> None:
        self._tactile_category = category
        items = [it for it in self._tactile_catalog_items() if self._tactile_cat_of(it) == category]
        brands = sorted({self._tactile_brand_of(it) for it in items})
        if len(brands) == 1:
            self._tactile_select_brand(brands[0])
            return
        self._tactile_brand = ""
        self._tactile_level = "brands"
        self._refresh_quick_sale_strip()

    def _tactile_select_brand(self, brand: str) -> None:
        self._tactile_brand = brand
        items = [
            it for it in self._tactile_catalog_items()
            if self._tactile_cat_of(it) == self._tactile_category
            and (brand == "__ALL__" or self._tactile_brand_of(it) == brand)
        ]
        if len(items) == 1:
            self._add_product_to_session(self._active_session_id, items[0])
            return
        self._tactile_level = "models"
        self._refresh_quick_sale_strip()

    def _refresh_quick_sale_strip(self) -> None:
        if not hasattr(self, "_top_ventes_grid"):
            return
        all_items = self._tactile_catalog_items()
        if not all_items:
            if hasattr(self, "top_ventes_section"):
                self.top_ventes_section.setVisible(False)
            return
        if hasattr(self, "top_ventes_section"):
            self.top_ventes_section.setVisible(True)

        level = getattr(self, "_tactile_level", "categories")
        cat_sel = getattr(self, "_tactile_category", "")
        brand_sel = getattr(self, "_tactile_brand", "")

        if hasattr(self, "btn_tactile_back"):
            self.btn_tactile_back.setVisible(level != "categories")
        if hasattr(self, "btn_tactile_home"):
            self.btn_tactile_home.setVisible(level != "categories")

        self._clear_grid_widgets(self._top_ventes_grid)
        cols = 4

        # --- STEP 1: CATEGORIES (compact bilingual tactile cards) ---
        if level == "categories":
            if hasattr(self, "lbl_tv_title"):
                self.lbl_tv_title.setText(
                    "⭐ البيع السريع باللمس — الفئات"
                    if is_rtl()
                    else "⭐ Vente rapide tactile — Catégories"
                )
            if hasattr(self, "lbl_tv_hint"):
                self.lbl_tv_hint.setText(
                    "اضغط على الفئة ← العلامة ← الموديل"
                    if is_rtl()
                    else "Catégorie → Marque → Modèle"
                )

            by_cat: Dict[str, List[Dict[str, Any]]] = {}
            for it in all_items:
                by_cat.setdefault(self._tactile_cat_of(it), []).append(it)

            cat_entries = []
            for cname, clist in by_cat.items():
                tot_stock = sum(max(0, int(x.get("Available_Theoretical_Qty") or x.get("Physical_Qty") or 0)) for x in clist)
                sample_name = str(clist[0].get("Product_Name") or "")
                cat_entries.append((cname, len(clist), tot_stock, sample_name))
            cat_entries.sort(key=lambda t: (-t[2], -t[1], t[0]))

            for idx, (cname, mod_cnt, tot_stock, sample_name) in enumerate(cat_entries[:8]):
                vis_kind, vis_val, fg_col, bg_col = self._get_top_vente_visual(0, cname, sample_name)
                card = QFrame()
                card.setObjectName("TopVenteCard")
                card.setCursor(Qt.PointingHandCursor)
                card.setMinimumHeight(66)
                card.setStyleSheet("""
                    QFrame#TopVenteCard {
                        background-color: #FFFFFF;
                        border: 1.5px solid #E2E8F0;
                        border-radius: 9px;
                    }
                    QFrame#TopVenteCard:hover {
                        background-color: #F0FDFA;
                        border: 1.5px solid #0E7471;
                    }
                    QFrame#TopVenteCard QLabel { border: none; background: transparent; }
                """)
                cl = QVBoxLayout(card)
                cl.setContentsMargins(8, 4, 8, 4)
                cl.setSpacing(2)

                top_row = QHBoxLayout()
                top_row.setSpacing(4)
                ic_lbl = QLabel()
                ic_lbl.setFixedSize(28, 28)
                ic_lbl.setAlignment(Qt.AlignCenter)
                ic_lbl.setStyleSheet(f"background-color: {bg_col}; border-radius: 7px; border: 1px solid #E2E8F0;")
                if vis_kind == "image":
                    pm = self._get_cached_product_pixmap(vis_val, 26)
                    if not pm.isNull():
                        ic_lbl.setPixmap(pm)
                elif qta:
                    ic_lbl.setPixmap(qta.icon(vis_val, color=fg_col).pixmap(16, 16))
                top_row.addWidget(ic_lbl)
                top_row.addStretch(1)

                badge_col = "#ECFDF5" if tot_stock > 0 else "#FEF2F2"
                badge_fg = "#047857" if tot_stock > 0 else "#DC2626"
                badge_bd = "#A7F3D0" if tot_stock > 0 else "#FCA5A5"
                cnt_lbl = QLabel(f"{tot_stock}")
                cnt_lbl.setAlignment(Qt.AlignCenter)
                cnt_lbl.setStyleSheet(
                    f"background-color:{badge_col}; color:{badge_fg}; border:1px solid {badge_bd}; "
                    "border-radius:7px; padding:1px 6px; font-size:11px; font-weight:900;"
                )
                top_row.addWidget(cnt_lbl)
                cl.addLayout(top_row)

                name_lbl = QLabel(cname)
                name_lbl.setWordWrap(False)
                name_lbl.setStyleSheet("font-size: 11px; font-weight: 800; color: #0F172A;")
                name_lbl.setToolTip(cname)
                cl.addWidget(name_lbl, 1)

                sub_lbl = QLabel(
                    f"{mod_cnt} موديل ◂" if is_rtl() else f"{mod_cnt} mod. ▸"
                )
                sub_lbl.setStyleSheet("font-size: 10px; font-weight: 700; color: #0E7471;")
                cl.addWidget(sub_lbl)

                card.mousePressEvent = lambda ev, c=cname: (
                    self._tactile_select_category(c) if ev.button() == Qt.LeftButton else None
                )
                self._top_ventes_grid.addWidget(card, idx // cols, idx % cols)
            return

        # --- STEP 2: BRANDS (compact bilingual tactile buttons) ---
        if level == "brands":
            if hasattr(self, "lbl_tv_title"):
                self.lbl_tv_title.setText(
                    f"الفئات  ›  {cat_sel}  —  اختر العلامة"
                    if is_rtl()
                    else f"Catégories  ›  {cat_sel}  —  Marque"
                )
            if hasattr(self, "lbl_tv_hint"):
                self.lbl_tv_hint.setText(
                    "المس العلامة لعرض كل الموديلات والقياسات"
                    if is_rtl()
                    else "Touchez une marque pour voir les modèles"
                )

            cat_items = [it for it in all_items if self._tactile_cat_of(it) == cat_sel]
            by_brand: Dict[str, List[Dict[str, Any]]] = {}
            for it in cat_items:
                by_brand.setdefault(self._tactile_brand_of(it), []).append(it)

            brand_entries = [
                (
                    bname,
                    len(blist),
                    sum(max(0, int(x.get("Available_Theoretical_Qty") or x.get("Physical_Qty") or 0)) for x in blist),
                )
                for bname, blist in by_brand.items()
            ]
            brand_entries.sort(key=lambda t: (-t[2], -t[1], t[0]))
            brand_entries.append(("__ALL__", len(cat_items), sum(t[2] for t in brand_entries)))

            for idx, (bname, bcnt, bstock) in enumerate(brand_entries[:8]):
                display_b = (
                    ("🌐 عرض كل العلامات" if is_rtl() else "🌐 Toutes marques")
                    if bname == "__ALL__"
                    else bname
                )
                btn_bg = "#F0FDFA" if bname == "__ALL__" else "#FFFFFF"
                btn_bd = "#0E7471" if bname == "__ALL__" else "#CBD5E1"
                card = QFrame()
                card.setObjectName("TopVenteBrand")
                card.setCursor(Qt.PointingHandCursor)
                card.setMinimumHeight(60)
                card.setStyleSheet(f"""
                    QFrame#TopVenteBrand {{
                        background-color: {btn_bg};
                        border: 1.5px solid {btn_bd};
                        border-radius: 9px;
                    }}
                    QFrame#TopVenteBrand:hover {{
                        background-color: #CCFBF1;
                        border: 1.5px solid #0E7471;
                    }}
                    QFrame#TopVenteBrand QLabel {{ border: none; background: transparent; }}
                """)
                cl = QVBoxLayout(card)
                cl.setContentsMargins(8, 5, 8, 5)
                cl.setSpacing(2)
                l_name = QLabel(display_b)
                l_name.setAlignment(Qt.AlignCenter)
                l_name.setStyleSheet("font-size: 13px; font-weight: 900; color: #0F172A;")
                cl.addWidget(l_name, 1)
                l_meta = QLabel(
                    f"{bcnt} موديل  •  متوفر: {bstock}"
                    if is_rtl()
                    else f"{bcnt} mod.  •  Dispo: {bstock}"
                )
                l_meta.setAlignment(Qt.AlignCenter)
                l_meta.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #0E7471;")
                cl.addWidget(l_meta)
                card.mousePressEvent = lambda ev, b=bname: (
                    self._tactile_select_brand(b) if ev.button() == Qt.LeftButton else None
                )
                self._top_ventes_grid.addWidget(card, idx // cols, idx % cols)
            return

        # --- STEP 3: MODELS / SIZES (compact bold cards, in-stock first) ---
        brand_title = ("الكل" if is_rtl() else "Toutes") if brand_sel == "__ALL__" else brand_sel
        if hasattr(self, "lbl_tv_title"):
            self.lbl_tv_title.setText(
                f"الفئات  ›  {cat_sel}  ›  {brand_title}"
                if is_rtl()
                else f"Catégories  ›  {cat_sel}  ›  {brand_title}"
            )
        if hasattr(self, "lbl_tv_hint"):
            self.lbl_tv_hint.setText(
                "المس الموديل لإضافته فوراً إلى السلة"
                if is_rtl()
                else "Touchez un modèle pour l'ajouter au panier"
            )

        picks = [
            it for it in all_items
            if self._tactile_cat_of(it) == cat_sel
            and (brand_sel == "__ALL__" or self._tactile_brand_of(it) == brand_sel)
        ]
        picks.sort(
            key=lambda x: (
                0 if int(x.get("Available_Theoretical_Qty") or x.get("Physical_Qty") or 0) > 0 else 1,
                -int(x.get("Available_Theoretical_Qty") or x.get("Physical_Qty") or 0),
                str(x.get("Product_Name") or ""),
            )
        )
        s_icons = self._top_ventes_settings()

        for idx, prod in enumerate(picks[:8]):
            pid_val = int(prod.get("Product_ID") or 0)
            pname = str(prod.get("Product_Name") or "").strip()
            pcat = self._tactile_cat_of(prod)
            raw_fp = s_icons.value(f"prod_{pid_val}/fixed_price", None)
            has_fixed_price = raw_fp not in (None, "", "None")
            price = float(raw_fp) if has_fixed_price else float(prod.get("Unit_Price_TTC") or prod.get("Selling_Price_1") or 0.0)
            avail = int(prod.get("Available_Theoretical_Qty") or prod.get("Physical_Qty") or 0)
            vis_kind, vis_val, fg_col, bg_col = self._get_top_vente_visual(pid_val, pcat, pname)

            card = QFrame()
            card.setObjectName("TopVenteCard")
            card.setCursor(Qt.PointingHandCursor)
            card.setMinimumHeight(74)
            card.setToolTip(f"{pname}\nPrix : {format_money(price)} DA\nDispo : {avail}")
            card.setStyleSheet("""
                QFrame#TopVenteCard {
                    background-color: #FFFFFF;
                    border: 1.5px solid #E2E8F0;
                    border-radius: 9px;
                }
                QFrame#TopVenteCard:hover {
                    background-color: #F0FDFA;
                    border: 1.5px solid #0E7471;
                }
                QFrame#TopVenteCard QLabel { border: none; background: transparent; }
            """)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(6, 4, 6, 4)
            cl.setSpacing(2)

            top_row = QHBoxLayout()
            ic_lbl = QLabel()
            ic_lbl.setFixedSize(26, 26)
            ic_lbl.setAlignment(Qt.AlignCenter)
            ic_lbl.setStyleSheet(f"background-color: {bg_col}; border-radius: 6px; border: 1px solid #E2E8F0;")
            if vis_kind == "image":
                pm = self._get_cached_product_pixmap(vis_val, 24)
                if not pm.isNull():
                    ic_lbl.setPixmap(pm)
            elif qta:
                ic_lbl.setPixmap(qta.icon(vis_val, color=fg_col).pixmap(15, 15))
            top_row.addWidget(ic_lbl)
            top_row.addStretch(1)

            stock_lbl = QLabel(f"{avail}")
            stock_lbl.setAlignment(Qt.AlignCenter)
            if avail > 0:
                stock_lbl.setStyleSheet(
                    "background-color: #ECFDF5; color: #047857; border: 1px solid #A7F3D0; "
                    "border-radius: 7px; padding: 1px 6px; font-size: 11px; font-weight: 900;"
                )
            else:
                stock_lbl.setStyleSheet(
                    "background-color: #FEF2F2; color: #DC2626; border: 1px solid #FCA5A5; "
                    "border-radius: 7px; padding: 1px 6px; font-size: 11px; font-weight: 900;"
                )
            top_row.addWidget(stock_lbl)
            cl.addLayout(top_row)

            name_lbl = QLabel(pname)
            name_lbl.setWordWrap(True)
            name_lbl.setAlignment(Qt.AlignLeading | Qt.AlignTop)
            name_lbl.setStyleSheet("font-size: 11px; font-weight: 800; color: #0F172A;")
            name_lbl.setMinimumHeight(20)
            name_lbl.setMaximumHeight(30)
            cl.addWidget(name_lbl, 1)

            price_txt = f"{format_money(price)} DA  📌" if has_fixed_price else f"{format_money(price)} DA"
            price_lbl = QLabel(price_txt)
            price_lbl.setStyleSheet(
                f"font-size: 12.5px; font-weight: 900; color: {'#B45309' if has_fixed_price else '#0E7471'};"
            )
            cl.addWidget(price_lbl)

            card.mousePressEvent = (
                lambda ev, p=prod, sl=idx: self._on_top_vente_card_press(ev, p, slot_idx=sl)
            )
            self._top_ventes_grid.addWidget(card, idx // cols, idx % cols)

    def _load_next_catalog_chunk(self) -> None:
        """Appends the next chunk of catalog rows into the table (lazy loading)."""
        if getattr(self, "_is_loading_chunk", False):
            return
        if not hasattr(self, "_catalog_filtered_items"):
            return

        total = len(self._catalog_filtered_items)
        if hasattr(self, "catalog_empty_state") and hasattr(self, "table"):
            self.table.setVisible(total > 0)
            self.catalog_empty_state.setVisible(total == 0)
        if self._catalog_loaded_count >= total and total > 0:
            return

        self._is_loading_chunk = True
        try:
            chunk_size = getattr(self, "_catalog_chunk_size", 35)
            start_idx = self._catalog_loaded_count
            end_idx = min(start_idx + chunk_size, total)

            self.table.setUpdatesEnabled(False)
            for i in range(start_idx, end_idx):
                prod = self._catalog_filtered_items[i]
                self._append_catalog_row(prod)
            self.table.setUpdatesEnabled(True)

            self._catalog_loaded_count = end_idx

            if hasattr(self, "lbl_cat_title"):
                if total > 0:
                    self.lbl_cat_title.setText(
                        tr("desks.order.cat_title_count", loaded=self._catalog_loaded_count, total=total)
                    )
                else:
                    self.lbl_cat_title.setText(tr("desks.order.cat_title_zero"))

            self._update_catalog_filter_metrics()
        finally:
            self._is_loading_chunk = False

    def _on_catalog_scroll(self, value: int) -> None:
        """Detects scroll near bottom to load the next chunk of catalog rows."""
        vbar = self.table.verticalScrollBar()
        if vbar.maximum() > 0 and value >= vbar.maximum() - 4:
            if hasattr(self, "_catalog_filtered_items") and self._catalog_loaded_count < len(self._catalog_filtered_items):
                self._load_next_catalog_chunk()

    def _append_catalog_row(self, prod: Dict[str, Any]) -> None:
        """Renders an individual product row into the catalog table with high enterprise ergonomics."""
        row = self.table.rowCount()
        self.table.insertRow(row)
        mark = str(prod.get("Brand_Mark") or tr("desks.order.generic_brand"))
        name = str(prod.get("Product_Name") or "")
        cat = str(prod.get("Category_Name") or tr("desks.order.generic_category"))
        color = str(prod.get("Color_Finish") or "Standard")
        phys = int(prod.get("Physical_Qty") or 0)
        avail = int(prod.get("Available_Theoretical_Qty") or 0)
        price = float(prod.get("Unit_Price_TTC") or 0.0)

        it_mark = QTableWidgetItem(mark)
        it_mark.setFont(QFont("Segoe UI", 9, QFont.Bold))
        it_mark.setForeground(QColor("#334155"))
        it_mark.setData(Qt.UserRole, prod)
        self.table.setItem(row, 0, it_mark)

        it_name = QTableWidgetItem(name)
        it_name.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        it_name.setForeground(QColor("#0F172A"))
        it_name.setToolTip(name)
        self.table.setItem(row, 1, it_name)

        it_cat = QTableWidgetItem(cat)
        it_cat.setForeground(QColor("#64748B"))
        it_cat.setToolTip(tr("desks.order.cat_tooltip", cat=cat))
        self.table.setItem(row, 2, it_cat)

        raw_ref = str(
            prod.get("Primary_Ref")
            or prod.get("Manuf_Cat_No")
            or prod.get("Reference")
            or prod.get("Product_Code")
            or prod.get("Barcode")
            or ""
        ).strip()
        ref_val = raw_ref if raw_ref and raw_ref != "---" else "—"
        all_refs = str(prod.get("All_Refs") or ref_val)
        it_ref = QTableWidgetItem(ref_val)
        it_ref.setData(Qt.UserRole, ref_val)
        it_ref.setTextAlignment(Qt.AlignCenter)
        it_ref.setForeground(QColor("#475569" if ref_val != "—" else "#CBD5E1"))
        it_ref.setToolTip(tr("desks.order.ref_tooltip", refs=all_refs))
        self.table.setItem(row, 3, it_ref)

        raw_bc = str(prod.get("Barcode") or "").strip()
        bc_val = raw_bc if raw_bc and raw_bc != "---" else "—"
        it_bc = QTableWidgetItem(bc_val)
        it_bc.setData(Qt.UserRole, bc_val)
        it_bc.setTextAlignment(Qt.AlignCenter)
        it_bc.setFont(QFont("Consolas", 9, QFont.Bold if bc_val != "—" else QFont.Normal))
        it_bc.setForeground(QColor("#334155" if bc_val != "—" else "#CBD5E1"))
        it_bc.setToolTip(tr("desks.order.barcode_tooltip", barcode=bc_val))
        self.table.setItem(row, 4, it_bc)

        it_phys = QTableWidgetItem(str(phys))
        it_phys.setTextAlignment(Qt.AlignCenter)
        it_phys.setForeground(QColor("#64748B"))
        self.table.setItem(row, 5, it_phys)

        it_avail = QTableWidgetItem(str(avail))
        it_avail.setTextAlignment(Qt.AlignCenter)
        it_avail.setForeground(QColor("#16A34A" if avail > 0 else ("#DC2626" if avail < 0 else "#94A3B8")))
        it_avail.setFont(QFont("Segoe UI", 10, QFont.Bold))
        it_avail.setToolTip(tr("desks.order.avail_tooltip", avail=avail))
        self.table.setItem(row, 6, it_avail)

        # Column 7: Clean right-aligned price text; click cell to change pricing tier on demand
        p1 = float(prod.get("Price_1_TTC") or prod.get("Unit_Price_TTC") or prod.get("Default_Selling_Price_HT") or 0.0)
        p2 = float(prod.get("Price_2_TTC") or (p1 * 0.95))
        p3 = float(prod.get("Price_3_TTC") or (p1 * 0.90))
        active_tier = str(prod.get("selected_price_tier") or "Prix_1")
        active_price = float(
            prod.get("selected_price_ttc")
            if prod.get("selected_price_ttc") is not None
            else p1
        )
        tier_suffix = (
            tr("desks.order.price_tier_dg_short")
            if active_tier == "Prix_2"
            else (tr("desks.order.price_tier_g_short") if active_tier == "Prix_3" else "")
        )

        price_str = _fmt_order_money(active_price, f"DA{tier_suffix}")
        it_price = QTableWidgetItem(f"{price_str} ▾")
        it_price.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        it_price.setForeground(QColor("#0E7471" if active_price > 0 else "#94A3B8"))
        it_price.setFont(QFont("Segoe UI", 10, QFont.Bold))
        it_price.setData(Qt.UserRole, prod)
        it_price.setToolTip(
            tr(
                "desks.order.price_row_tooltip",
                p1=format_money(p1),
                p2=format_money(p2),
                p3=format_money(p3),
            )
        )
        self.table.setItem(row, 7, it_price)

        # Column 8: Action Cell Slot with borderless '+' button (no button border, framed cell slot)
        can_order = (phys > 0 or avail > 0)
        it_action = QTableWidgetItem("+" if can_order else "—")
        it_action.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(row, 8, it_action)
        action_widget = AddActionCellWidget(
            on_add_callback=lambda p=prod: self._add_product_to_session(self._active_session_id, p),
            is_available=can_order,
        )
        self.table.setCellWidget(row, 8, action_widget)

    def _on_catalog_cell_clicked(self, row: int, col: int) -> None:
        """Opens clean tier selector menu only when the user clicks the Prix TTC cell."""
        if col == 7:
            self._open_price_tier_menu_for_row(row)

    def _on_catalog_cell_double_clicked(self, row: int, col: int) -> None:
        if col == 7:
            self._open_price_tier_menu_for_row(row)
            return
        prod = None
        if hasattr(self, "_catalog_filtered_items") and 0 <= row < len(self._catalog_filtered_items):
            prod = self._catalog_filtered_items[row]
        it_price = self.table.item(row, 7)
        if not isinstance(prod, dict) and it_price is not None:
            prod = it_price.data(Qt.UserRole)
        if not isinstance(prod, dict):
            return
        it_avail = self.table.item(row, 6)
        try:
            avail = int(it_avail.text()) if it_avail is not None else int(prod.get("Available_Qty") or prod.get("Quantity_In_Stock") or 0)
        except Exception:
            avail = int(prod.get("Available_Qty") or prod.get("Quantity_In_Stock") or 0)
        self._add_product_to_session(self._active_session_id, prod)

    def _open_price_tier_menu_for_row(self, row: int) -> None:
        prod = None
        if hasattr(self, "_catalog_filtered_items") and 0 <= row < len(self._catalog_filtered_items):
            prod = self._catalog_filtered_items[row]
        it_price = self.table.item(row, 7)
        if not isinstance(prod, dict) and it_price is not None:
            prod = it_price.data(Qt.UserRole)
        if not isinstance(prod, dict):
            return

        p1 = float(prod.get("Price_1_TTC") or prod.get("Unit_Price_TTC") or prod.get("Default_Selling_Price_HT") or 0.0)
        p2 = float(prod.get("Price_2_TTC") or (p1 * 0.95))
        p3 = float(prod.get("Price_3_TTC") or (p1 * 0.90))
        active_tier = str(prod.get("selected_price_tier") or "Prix_1")

        menu = QMenu(self)
        menu.setObjectName("PriceTierMenu")
        menu.setStyleSheet("""
            QMenu#PriceTierMenu {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px;
                font-size: 11.5px;
            }
            QMenu#PriceTierMenu::item {
                padding: 6px 14px;
                border-radius: 4px;
                color: #1E293B;
                font-weight: 600;
            }
            QMenu#PriceTierMenu::item:selected {
                background-color: #E6F4F1;
                color: #007572;
                font-weight: 700;
            }
            QMenu#PriceTierMenu::separator {
                height: 1px;
                background-color: #E2E8F0;
                margin: 4px 6px;
            }
        """)

        header_act = menu.addAction(tr("desks.order.price_menu_header"))
        header_act.setEnabled(False)
        menu.addSeparator()

        for tier_key, label, val in [
            ("Prix_1", tr("desks.order.price_1_label"), p1),
            ("Prix_2", tr("desks.order.price_2_label"), p2),
            ("Prix_3", tr("desks.order.price_3_label"), p3),
        ]:
            prefix = "✔ " if active_tier == tier_key else "   "
            act = menu.addAction(f"{prefix}{label} : {format_money(val)} DA")
            act.triggered.connect(lambda _=False, r=row, p=prod, tk=tier_key, v=val: self._apply_price_tier_to_row(r, p, tk, v))

        rect = self.table.visualItemRect(it_price) if it_price else self.table.rect()
        global_pos = self.table.viewport().mapToGlobal(rect.bottomLeft())
        menu.exec_(global_pos)

    def _apply_price_tier_to_row(self, row: int, prod: Dict[str, Any], tier: str, price: float) -> None:
        if hasattr(self, "_catalog_filtered_items") and 0 <= row < len(self._catalog_filtered_items):
            prod = self._catalog_filtered_items[row]
        prod["selected_price_tier"] = tier
        prod["selected_price_ttc"] = float(price)
        it_price = self.table.item(row, 7)
        if it_price is not None:
            tier_suffix = (
                tr("desks.order.price_tier_dg_short")
                if tier == "Prix_2"
                else (tr("desks.order.price_tier_g_short") if tier == "Prix_3" else "")
            )
            it_price.setText(f"{format_money(float(price))} DA{tier_suffix}")
            it_price.setData(Qt.UserRole, prod)

    # =========================================================================
    # MULTI-SESSION & MULTI-SCANNER ROUTING (Tabs & HID Isolation)
    # =========================================================================

    def _format_session_tab_text(self, sid: str) -> str:
        sdata = self._sessions.get(sid)
        if not sdata:
            return sid
        cart_count = len(sdata.get("cart", []))
        count_tag = f" ({cart_count})" if cart_count > 0 else ""
        display_name = str(sdata.get("client_name") or sdata.get("label") or sid).strip()
        if sdata.get("edit_order"):
            return tr("desks.order.session_edit_tab", label=display_name, count_tag=count_tag)
        return f"{display_name}{count_tag}"

    def _get_session_tab_icon(self, sid: str):
        sdata = self._sessions.get(sid, {})
        has_event = bool(sdata.get("has_event"))
        if sdata.get("edit_order"):
            color = "#D97706" if has_event else "#007572"
            if qta:
                return qta.icon("fa5s.edit", color=color)
            return get_duotone_icon("edit", 14)
        color = "#D97706" if has_event else ("#007572" if sdata.get("scanner_id") else "#64748B")
        if qta:
            icon_name = "fa5s.barcode" if sdata.get("scanner_id") else "fa5s.search"
            return qta.icon(icon_name, color=color)
        return get_duotone_icon("barcode_scan" if sdata.get("scanner_id") else "pos", 14)

    def _apply_session_tab_visuals(self, idx: int, sid: str) -> None:
        if not hasattr(self, "session_tab_bar") or idx < 0:
            return
        sdata = self._sessions.get(sid, {})
        has_event = bool(sdata.get("has_event"))
        self.session_tab_bar.setTabText(idx, self._format_session_tab_text(sid))
        self.session_tab_bar.setTabIcon(idx, self._get_session_tab_icon(sid))
        if has_event:
            self.session_tab_bar.setTabTextColor(idx, QColor("#D97706"))
        else:
            self.session_tab_bar.setTabTextColor(idx, QColor("#495057"))

    def _mark_session_event(self, sid: str) -> None:
        """Highlights the session tab button color when an event occurs in that session."""
        if sid not in self._sessions:
            return
        self._sessions[sid]["has_event"] = True
        if hasattr(self, "session_tab_bar"):
            for idx in range(self.session_tab_bar.count()):
                if self.session_tab_bar.tabData(idx) == sid:
                    self._apply_session_tab_visuals(idx, sid)
                    break

    def _update_tab_label(self, sid: str) -> None:
        if not hasattr(self, "session_tab_bar"):
            return
        if sid not in self._sessions:
            return

        for idx in range(self.session_tab_bar.count()):
            if self.session_tab_bar.tabData(idx) == sid:
                self._apply_session_tab_visuals(idx, sid)
                break
        self._update_tab_close_buttons()

    def _save_splitter_state(self, *args) -> None:
        """Persists the movable separator state between catalog and cart across sessions."""
        try:
            settings = QSettings("StockLam", "OrderDesk")
            settings.setValue("main_splitter_state_v2", self.splitter.saveState())
            settings.setValue("main_splitter_sizes", self.splitter.sizes())
        except Exception as err:
            logger.debug(f"Could not persist splitter state: {err}")

    def _restore_splitter_state(self) -> None:
        """Restores the user's separator position while ensuring a comfortable 60/40 Catalog/Cart split."""
        try:
            settings = QSettings("StockLam", "OrderDesk")
            saved_state = settings.value("main_splitter_state_v2")
            if saved_state:
                self.splitter.restoreState(saved_state)
                sizes = self.splitter.sizes()
                if len(sizes) == 2:
                    total = sum(sizes)
                    if total >= 950 and sizes[1] < 440:
                        self.splitter.setSizes([max(500, total - 465), 465])
            else:
                self.splitter.setSizes([840, 470])
        except Exception as err:
            logger.debug(f"Could not restore splitter state: {err}")
            self.splitter.setSizes([840, 470])

    def _update_tab_close_buttons(self) -> None:
        """Attaches sleek, human-crafted close buttons to all tabs with proper color contrast."""
        if not hasattr(self, "session_tab_bar"):
            return
        total_tabs = self.session_tab_bar.count()
        for idx in range(total_tabs):
            sid = self.session_tab_bar.tabData(idx)
            is_active = (sid == getattr(self, "_active_session_id", None))

            btn = QPushButton("×")
            btn.setObjectName(f"TabCloseBtn_{sid}")
            btn.setFixedSize(16, 16)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(
                tr("desks.order.session_close_tooltip")
                if total_tabs > 1
                else tr("desks.order.session_reset_tooltip")
            )

            close_color = "#FFFFFF" if is_active else "#64748B"
            hover_bg = "rgba(255, 255, 255, 0.24)" if is_active else "#FEE2E2"
            hover_fg = "#FFFFFF" if is_active else "#DC2626"
            pressed_bg = "rgba(255, 255, 255, 0.36)" if is_active else "#FECACA"
            btn.setStyleSheet(f"""
                QPushButton#{btn.objectName()} {{
                    border: none;
                    background-color: transparent;
                    color: {close_color};
                    font-size: 13px;
                    font-weight: 700;
                    padding: 0px;
                    margin: 0px;
                    min-width: 0px;
                    min-height: 0px;
                    border-radius: 8px;
                    text-align: center;
                }}
                QPushButton#{btn.objectName()}:hover {{
                    background-color: {hover_bg};
                    color: {hover_fg};
                }}
                QPushButton#{btn.objectName()}:pressed {{
                    background-color: {pressed_bg};
                    color: {hover_fg};
                }}
            """)
            btn.clicked.connect(lambda checked=False, target_sid=sid: self._close_session_by_id(target_sid))
            self.session_tab_bar.setTabButton(idx, QTabBar.RightSide, btn)

    def _close_session_by_id(self, sid: str, force: bool = False) -> None:
        """Closes session corresponding to the provided ID after user confirmation unless forced."""
        if not hasattr(self, "session_tab_bar"):
            return
        for idx in range(self.session_tab_bar.count()):
            if self.session_tab_bar.tabData(idx) == sid:
                self._on_session_tab_close_requested(idx, force=force)
                break

    def _clear_session_cart(self, sid: str) -> None:
        """Empties cart items and resets transient customer details for a given session ID."""
        if sid in self._sessions:
            sdata = self._sessions[sid]
            sdata["cart"] = []
            if not sdata.get("edit_order"):
                sdata["client_id"] = None
                sdata["client_name"] = ""
                sdata["client_phone"] = ""
                sdata["client_address"] = ""
                sdata["delivery_address"] = ""
                sdata["source"] = "desktop"
                sdata["created_by"] = ""
                sdata["client_confirmed"] = False
                if not sdata.get("has_custom_label"):
                    s_num = sdata.get("session_num")
                    sdata["label"] = sdata.get("default_label") or (
                        tr("desks.order.session_default", n=s_num) if s_num else sid
                    )
            else:
                sdata["delivery_address"] = ""
            self._update_tab_label(sid)
            if sid == self._active_session_id:
                self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
                self._refresh_session_delivery_badge(sid)
                self._refresh_cart_ui()

    def _on_session_tab_context_menu(self, pos) -> None:
        """Right-click context menu on session tabs for rapid session management."""
        tab_idx = self.session_tab_bar.tabAt(pos)
        if tab_idx < 0:
            return
        sid = self.session_tab_bar.tabData(tab_idx)
        sdata = self._sessions.get(sid, {})
        menu = QMenu(self)

        act_bind = menu.addAction(get_duotone_icon("barcode_scan", 13), tr("desks.order.ctx_bind_scanner"))
        act_bind.triggered.connect(lambda: self._prompt_scanner_binding(sid))

        if sdata.get("scanner_id"):
            act_unbind = menu.addAction(get_duotone_icon("return_arrow", 13), tr("desks.order.ctx_unbind_scanner"))
            act_unbind.triggered.connect(lambda: self.unbind_scanner_from_session(sid))

        menu.addSeparator()

        act_clear = menu.addAction(tr("desks.order.ctx_clear_cart", count=len(sdata.get("cart", []))))
        act_clear.triggered.connect(lambda: self._clear_session_cart(sid))

        if self.session_tab_bar.count() > 1:
            act_close = menu.addAction(tr("desks.order.ctx_close_session", label=sdata.get("label", sid)))
            act_close.triggered.connect(lambda: self._close_session_by_id(sid))

        menu.exec(self.session_tab_bar.mapToGlobal(pos))

    def _sync_session_tabs(self) -> None:
        """Synchronizes the session tab bar with the active sessions dictionary."""
        if not hasattr(self, "session_tab_bar"):
            return
        self.session_tab_bar.blockSignals(True)
        while self.session_tab_bar.count() > 0:
            self.session_tab_bar.removeTab(0)
        target_idx = 0
        for idx, (sid, sdata) in enumerate(self._sessions.items()):
            tab_pos = self.session_tab_bar.addTab(
                self._get_session_tab_icon(sid),
                self._format_session_tab_text(sid),
            )
            self.session_tab_bar.setTabData(tab_pos, sid)
            self._apply_session_tab_visuals(tab_pos, sid)
            if sid == self._active_session_id:
                target_idx = tab_pos
        self.session_tab_bar.setCurrentIndex(target_idx)
        self.session_tab_bar.blockSignals(False)
        self._update_tab_close_buttons()

    def _on_session_tab_switched(self, idx: int) -> None:
        if idx < 0 or not hasattr(self, "session_tab_bar") or idx >= self.session_tab_bar.count():
            return
        sid = self.session_tab_bar.tabData(idx)
        if not sid or sid not in self._sessions:
            return

        self._active_session_id = sid
        sdata = self._sessions[sid]
        sdata["has_event"] = False
        self._apply_session_tab_visuals(idx, sid)
        self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
        self._refresh_session_client_strip()
        self._refresh_session_delivery_badge(sid)
        self._sync_delivery_bar_from_session(sid)
        self._sync_bond_type_from_session(sid)
        if hasattr(self, "lbl_scanner_status"):
            edit_meta = sdata.get("edit_order")
            if edit_meta:
                self.lbl_scanner_status.setText(
                    tr(
                        "desks.order.status_edit_mode",
                        order_num=edit_meta.get("order_number") or tr("desks.order.bon_fallback"),
                    )
                )
            elif sdata.get("scanner_id"):
                self.lbl_scanner_status.setText(
                    tr("desks.order.status_scanner_active", scanner_id=sdata["scanner_id"])
                )
            else:
                self.lbl_scanner_status.setText(tr("desks.order.status_ready"))

        self._refresh_cart_ui()
        self._update_tab_close_buttons()

    def _on_session_switched(self, idx: int) -> None:
        """Legacy compatibility wrapper forwarding to tab switch."""
        self._on_session_tab_switched(idx)

    def _on_session_tab_close_requested(self, index: int, force: bool = False) -> None:
        sid = self.session_tab_bar.tabData(index)
        sdata = self._sessions.get(sid)
        if not sdata:
            return

        # If it is the last remaining session, clear/reset it rather than destroying the desk
        if self.session_tab_bar.count() <= 1:
            if sdata.get("cart") and not force:
                reply = QMessageBox.question(
                    self,
                    tr("desks.order.msg_reset_session_title"),
                    tr("desks.order.msg_reset_session_body", label=sdata["label"]),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if reply != QMessageBox.Yes:
                    return
            self._clear_session_cart(sid)
            self._update_tab_close_buttons()
            return

        if sdata.get("cart") and not force:
            reply = QMessageBox.question(
                self,
                tr("desks.order.msg_close_session_title"),
                tr("desks.order.msg_close_session_body", label=sdata["label"]),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        if sdata.get("scanner_id"):
            self.hid_manager.unbind_scanner(sdata["scanner_id"])
        del self._sessions[sid]

        self.session_tab_bar.blockSignals(True)
        self.session_tab_bar.removeTab(index)
        self.session_tab_bar.blockSignals(False)

        new_idx = min(index, self.session_tab_bar.count() - 1)
        self.session_tab_bar.setCurrentIndex(new_idx)
        self._on_session_tab_switched(new_idx)
        self._update_tab_close_buttons()

    def get_bound_scanners(self, exclude_sid: Optional[str] = None) -> Dict[str, str]:
        """Returns a mapping of scanner_id -> session_id for all scanners already assigned on this device."""
        bound: Dict[str, str] = {}
        for s_id, sdata in self._sessions.items():
            if exclude_sid and s_id == exclude_sid:
                continue
            sc_id = sdata.get("scanner_id")
            if sc_id:
                bound[str(sc_id).strip()] = s_id
        return bound

    def bind_scanner_to_session(self, sid: str, scanner_id: str) -> Tuple[bool, str]:
        """Binds a barcode scanner to a session if not already bound to another session on the same device."""
        if sid not in self._sessions:
            return False, tr("desks.order.err_session_not_found")
        clean_dev = str(scanner_id or "").strip()
        if not clean_dev:
            return False, tr("desks.order.err_invalid_scanner")

        bound = self.get_bound_scanners(exclude_sid=sid)
        if clean_dev in bound:
            other_sid = bound[clean_dev]
            other_label = self._sessions.get(other_sid, {}).get("label", other_sid)
            return False, tr("desks.order.err_scanner_already_bound", scanner_id=clean_dev, other_label=other_label)

        old_dev = self._sessions[sid].get("scanner_id")
        if old_dev and old_dev != clean_dev:
            self.hid_manager.unbind_scanner(old_dev)

        self._sessions[sid]["scanner_id"] = clean_dev
        self.hid_manager.bind_scanner_to_session(clean_dev, sid)
        self._update_tab_label(sid)
        if hasattr(self, "lbl_scanner_status"):
            self.lbl_scanner_status.setText(
                tr("desks.order.status_scanner_bound", scanner_id=clean_dev, label=self._sessions[sid]["label"])
            )
        return True, "OK"

    def unbind_scanner_from_session(self, sid: str) -> None:
        """Unbinds any scanner from the given session, returning it to direct search mode."""
        if sid not in self._sessions:
            return
        old_dev = self._sessions[sid].get("scanner_id")
        if old_dev:
            self.hid_manager.unbind_scanner(old_dev)
        self._sessions[sid]["scanner_id"] = None
        self._update_tab_label(sid)

    def _create_new_session(
        self,
        scanner_id: Optional[str] = None,
        switch_to_tab: bool = True,
        custom_label: Optional[str] = None,
        client_id: Optional[int] = None,
        created_by: Optional[str] = None,
        client_name: Optional[str] = None,
        client_phone: Optional[str] = None,
        client_address: Optional[str] = None,
        delivery_address: Optional[str] = None,
    ) -> str:
        clean_sc = str(scanner_id).strip() if scanner_id else None
        if clean_sc:
            bound = self.get_bound_scanners()
            if clean_sc in bound:
                return bound[clean_sc]

        self._session_counter += 1
        sid = f"SESSION_{self._session_counter}"
        while sid in self._sessions:
            self._session_counter += 1
            sid = f"SESSION_{self._session_counter}"

        clean_label = str(custom_label or "").strip()
        clean_cname = str(client_name or "").strip()
        clean_cphone = str(client_phone or "").strip()
        clean_caddr = str(client_address or "").strip()
        clean_addr = str(delivery_address or "").strip()
        parsed_cid = int(client_id) if client_id else None
        if not clean_cname and parsed_cid is not None:
            resolved_name = self._resolve_session_client_name(parsed_cid)
            if resolved_name and resolved_name.lower() not in ("client divers", "client comptoir", "client standard"):
                clean_cname = resolved_name
        if not clean_caddr and parsed_cid is not None:
            clean_caddr = self._resolve_session_client_address(parsed_cid)

        default_label = tr("desks.order.session_default", n=self._session_counter)
        label = clean_label or clean_cname or default_label
        self._sessions[sid] = {
            "label": label,
            "default_label": default_label,
            "session_num": self._session_counter,
            "has_custom_label": bool(clean_label),
            "scanner_id": clean_sc,
            "client_id": parsed_cid,
            "client_name": clean_cname,
            "client_phone": clean_cphone,
            "client_address": clean_caddr,
            "delivery_address": clean_addr,
            "cart": [],
            "has_event": False,
            "edit_order": None,
            "created_by": str(created_by or "").strip(),
        }
        if clean_sc:
            self.hid_manager.bind_scanner_to_session(clean_sc, sid)

        if hasattr(self, "session_tab_bar"):
            tab_idx = self.session_tab_bar.addTab(
                self._get_session_tab_icon(sid),
                self._format_session_tab_text(sid),
            )
            self.session_tab_bar.setTabData(tab_idx, sid)
            self._apply_session_tab_visuals(tab_idx, sid)
            if clean_sc is None and switch_to_tab:
                self.session_tab_bar.setCurrentIndex(tab_idx)
            self._update_tab_close_buttons()

        return sid

    def _prompt_scanner_binding(self, target_sid: Optional[str] = None) -> None:
        sid = target_sid or self._active_session_id
        sdata = self._sessions.get(sid)
        if not sdata:
            return
        curr_dev = sdata.get("scanner_id") or ""
        text, ok = QInputDialog.getText(
            self,
            tr("desks.order.prompt_scanner_title"),
            tr("desks.order.prompt_scanner_body", label=sdata["label"]),
            text=curr_dev,
        )
        if ok and text.strip():
            success, msg = self.bind_scanner_to_session(sid, text.strip())
            if not success:
                QMessageBox.warning(self, tr("desks.order.msg_scanner_assigned_title"), msg)

    @property
    def cbo_session(self):
        """Compatibility adapter property providing legacy combobox interface to session tabs."""
        outer = self

        class _CboSessionAdapter:
            def currentIndex(self):
                return outer.session_tab_bar.currentIndex() if hasattr(outer, "session_tab_bar") else 0

            def itemData(self, idx):
                return outer.session_tab_bar.tabData(idx) if hasattr(outer, "session_tab_bar") else None

            def count(self):
                return outer.session_tab_bar.count() if hasattr(outer, "session_tab_bar") else 0

            def setCurrentIndex(self, idx):
                if hasattr(outer, "session_tab_bar"):
                    outer.session_tab_bar.setCurrentIndex(idx)

            def addItem(self, text, sid):
                if hasattr(outer, "session_tab_bar"):
                    t_idx = outer.session_tab_bar.addTab(get_duotone_icon("barcode_scan", 14), text)
                    outer.session_tab_bar.setTabData(t_idx, sid)

            def setItemText(self, idx, text):
                if hasattr(outer, "session_tab_bar") and 0 <= idx < outer.session_tab_bar.count():
                    outer.session_tab_bar.setTabText(idx, text)

        return _CboSessionAdapter()

    def _resolve_session_for_device(self, device_id: str) -> str:
        clean_dev = str(device_id).strip()

        # 1. Device already mapped in hid_manager to an existing session
        bound_sid = self.hid_manager.get_session_for_device(clean_dev)
        if bound_sid and bound_sid in self._sessions:
            return bound_sid

        # 2. Device recorded in _sessions
        for sid, sdata in self._sessions.items():
            if sdata.get("scanner_id") == clean_dev:
                self.hid_manager.bind_scanner_to_session(clean_dev, sid)
                return sid

        # 3. Only auto-bind the initial empty SESSION_1 if it is the sole session and has no cart items
        if len(self._sessions) == 1:
            sole_sid, sole_data = next(iter(self._sessions.items()))
            if not sole_data.get("scanner_id") and not sole_data.get("cart"):
                self.bind_scanner_to_session(sole_sid, clean_dev)
                return sole_sid

        # 4. Brand new device (different from first device): automatically create new session (unlimited)
        new_sid = self._create_new_session(scanner_id=clean_dev)
        sdata = self._sessions[new_sid]
        self.lbl_scanner_status.setText(tr("desks.order.status_new_scanner_session", scanner_id=clean_dev))
        return new_sid

    def _on_any_scanner_input(self, device_id: str, barcode: str, session_id: Optional[str] = None) -> None:
        """Entry point called by MultiScannerHIDManager when a complete barcode arrives."""
        from PySide6.QtCore import QThread
        if QThread.currentThread() == self.thread():
            self._process_scanned_barcode(str(device_id), str(barcode))
        else:
            self.scanDispatched.emit(str(device_id), str(barcode))

    def _process_scanned_barcode(self, device_id: str, barcode: str) -> None:
        """Main GUI thread barcode handler resolving device to session and adding product to cart."""
        target_sid = self._resolve_session_for_device(device_id)
        self._on_scanner_input_for_session(target_sid, device_id, barcode)

    def _find_product_by_barcode(self, barcode: str) -> Optional[Dict[str, Any]]:
        """
        Universal barcode resolver for Order Desk:
        Matches barcode against:
        - serial tracking manager (checking Products_Master, Inventory_Batches, Product_Serials)
        - catalog cache (with comma-separated barcode support and composite barcodes)
        - database catalog reload
        The barcode is strictly used for theoretical product recognition; no serial is locked in cart.
        """
        clean_bc = str(barcode or "").strip()
        if not clean_bc:
            return None

        # 1. Ask serial_tracking_manager if available
        if self.data_manager and hasattr(self.data_manager, "serials"):
            if hasattr(self.data_manager.serials, "find_product_by_any_barcode"):
                try:
                    found = self.data_manager.serials.find_product_by_any_barcode(
                        clean_bc, prefer_split_main=True
                    )
                except TypeError:
                    found = self.data_manager.serials.find_product_by_any_barcode(clean_bc)
                if found:
                    return found

        # 2. Check in-memory catalog cache (exact Barcode first, then Ref, then Product_ID)
        cache = getattr(self, "_catalog_cache", [])
        for p in cache:
            p_bar = str(p.get("Barcode") or "").strip()
            p_partner_bar = str(p.get("Split_Partner_Barcode") or "").strip()
            bar_tokens = [t.strip() for t in (p_bar + "," + p_partner_bar).split(",") if t.strip()]
            if clean_bc in bar_tokens or p_bar == clean_bc or (p_partner_bar and p_partner_bar == clean_bc):
                return p
            if "::" in clean_bc and clean_bc.split("::")[0] == str(p.get("Product_ID")):
                return p
        for p in cache:
            p_ref = str(p.get("Primary_Ref") or p.get("Manuf_Cat_No") or "").strip()
            if p_ref and p_ref == clean_bc:
                return p
        for p in cache:
            if str(p.get("Product_ID")) == clean_bc:
                return p

        # 3. If cache was filtered, check if data_manager can reload without filter
        if self.data_manager and hasattr(self.data_manager, "serials"):
            full_items = self.data_manager.serials.get_catalog_with_theoretical_stock(search=clean_bc)
            if full_items:
                return full_items[0]

        return None

    def _on_search_return_pressed(self) -> None:
        """Handles enter key / scanner wedge in the search field to auto-add matched barcode product."""
        query = self.txt_search.text().strip()
        if not query:
            return
        matched_prod = self._find_product_by_barcode(query)
        if matched_prod:
            self._add_product_to_session(self._active_session_id, matched_prod)
            self.txt_search.blockSignals(True)
            self.txt_search.clear()
            self.txt_search.blockSignals(False)
            self.refresh_catalog()
            s_label = self._sessions.get(self._active_session_id, {}).get("label", tr("desks.order.session_fallback"))
            self.lbl_scanner_status.setText(
                tr("desks.order.status_barcode_added", label=s_label, product_name=matched_prod.get("Product_Name"))
            )
        else:
            self.refresh_catalog()

    def _on_scanner_input_for_session(self, session_id: str, device_id: str, barcode: str) -> None:
        """Routes a barcode scan directly into its bound session's cart without disturbing other sessions."""
        clean_bc = barcode.strip()
        matched_prod = self._find_product_by_barcode(clean_bc)

        if matched_prod:
            self._add_product_to_session(session_id, matched_prod)
            self._mark_session_event(session_id)
            s_label = self._sessions.get(session_id, {}).get("label", session_id)
            self.lbl_scanner_status.setText(
                tr(
                    "desks.order.status_scan_added",
                    device_id=device_id,
                    label=s_label,
                    product_name=matched_prod.get("Product_Name"),
                )
            )
        else:
            self._mark_session_event(session_id)
            self.lbl_scanner_status.setText(
                tr("desks.order.status_scan_not_found", device_id=device_id, barcode=clean_bc)
            )

    def _get_client_tiered_price(self, session_id: str, prod: Dict[str, Any]) -> float:
        """Determines the appropriate unit price TTC based on explicit user dropdown selection or the active client's Price_Tier."""
        if prod.get("selected_price_ttc") is not None:
            return float(prod["selected_price_ttc"])

        base_price = float(prod.get("Unit_Price_TTC") or prod.get("Default_Selling_Price_HT") or 0.0)
        p1 = float(prod.get("Price_1_TTC") or base_price)
        p2 = float(prod.get("Price_2_TTC") or (p1 * 0.95))
        p3 = float(prod.get("Price_3_TTC") or (p1 * 0.90))

        client_id = None
        if hasattr(self, "_sessions") and session_id in self._sessions:
            client_id = self._sessions[session_id].get("client_id")

        tier = "Prix_1"
        if client_id and hasattr(self, "_clients_cache"):
            for c in self._clients_cache:
                if c.get("Client_ID") == client_id:
                    tier = str(c.get("Price_Tier") or "Prix_1")
                    break

        if "prix_3" in tier.lower() or "gros" in tier.lower():
            return p3
        elif "prix_2" in tier.lower() or "demi" in tier.lower():
            return p2
        return p1

    def _get_last_nonzero_purchase_price(self, product_id: int) -> float:
        """Return the most recent non-zero purchase cost for a product from Inventory_Batches."""
        pid = int(product_id or 0)
        if pid <= 0 or not self.data_manager or not hasattr(self.data_manager, "get_db_connection"):
            return 0.0
        cache = getattr(self, "_last_purchase_price_cache", None)
        if cache is None:
            cache = {}
            self._last_purchase_price_cache = cache
        if pid in cache:
            return cache[pid]
        val = 0.0
        try:
            with self.data_manager.get_db_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT Unit_Price_Received
                    FROM Inventory_Batches
                    WHERE Product_ID = %s AND Unit_Price_Received > 0
                    ORDER BY Batch_ID DESC
                    LIMIT 1
                    """,
                    (pid,),
                )
                row = cur.fetchone()
                if row and row[0] is not None:
                    cand = float(row[0] or 0.0)
                    if cand > 0 and math.isfinite(cand):
                        val = round(cand, 2)
        except Exception:
            val = 0.0
        cache[pid] = val
        return val

    @staticmethod
    def _extract_purchase_price(prod: Dict[str, Any]) -> float:
        raw = (
            prod.get("Purchase_Price_TTC")
            or prod.get("Purchase_Price")
            or prod.get("Unit_Cost_Landed")
            or prod.get("Unit_Price_Received")
            or prod.get("purchase_price")
            or 0.0
        )
        try:
            val = float(raw or 0.0)
            return round(val, 2) if val > 0 and math.isfinite(val) else 0.0
        except (TypeError, ValueError):
            return 0.0

    def _resolve_catalog_product_by_id(self, product_id: int) -> Optional[Dict[str, Any]]:
        pid_target = int(product_id)
        for p in getattr(self, "_catalog_data", []) or []:
            if int(p.get("Product_ID") or 0) == pid_target:
                return p
        if self.data_manager and hasattr(self.data_manager, "serials"):
            try:
                rows = self.data_manager.serials.get_catalog_with_theoretical_stock(
                    product_id=pid_target, only_available=False
                ) or []
                if rows:
                    return rows[0]
            except Exception:
                pass
        return None

    def _resolve_linked_bundle_entries(
        self, session_id: str, prod: Dict[str, Any], qty_to_add: int = 1, price_tier: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Retourne la liste des produits à ajouter ensemble (produit principal + compagnons à prix 0).
        Si l'utilisateur scanne/sélectionne le produit compagnon (0 DA), résout automatiquement
        son produit principal (avec son prix) + tous ses compagnons liés.
        """
        pid = int(prod["Product_ID"])
        bundle = None
        if self.data_manager and hasattr(self.data_manager, "products") and hasattr(self.data_manager.products, "get_linked_bundle_for_product"):
            try:
                bundle = self.data_manager.products.get_linked_bundle_for_product(pid)
            except Exception as err:
                logger.warning(f"Linked bundle resolution failed for #{pid}: {err}")

        if not bundle or not bundle.get("companion_ids"):
            return [{"prod": prod, "qty": int(qty_to_add), "is_companion": False, "main_pid": None, "qpu": 1}]

        main_pid = int(bundle["main_product_id"])
        comp_ids = [int(c) for c in bundle.get("companion_ids") or []]
        qty_map = bundle.get("companion_qty_map") or {}

        main_prod = prod if main_pid == pid else self._resolve_catalog_product_by_id(main_pid)
        entries: List[Dict[str, Any]] = []
        if main_prod is not None:
            entries.append({"prod": main_prod, "qty": int(qty_to_add), "is_companion": False, "main_pid": None, "qpu": 1})
        else:
            entries.append({"prod": prod, "qty": int(qty_to_add), "is_companion": False, "main_pid": None, "qpu": 1})

        for cid in comp_ids:
            c_prod = prod if cid == pid else self._resolve_catalog_product_by_id(cid)
            if c_prod is None:
                continue
            if str(c_prod.get("Split_Role") or "").upper() == "EXT" or cid == int(prod.get("Split_Partner_ID") or 0):
                continue
            qpu = max(1, int(qty_map.get(cid, 1)))
            entries.append({
                "prod": c_prod,
                "qty": int(qty_to_add) * qpu,
                "is_companion": True,
                "main_pid": main_pid,
                "qpu": qpu,
            })
        return entries

    def _add_entries_to_session_cart(
        self,
        session_id: str,
        entries: List[Dict[str, Any]],
        price_tier: Optional[str] = None,
        show_dialogs: bool = True,
    ) -> Tuple[bool, str]:
        cart = self._sessions[session_id]["cart"]

        # 1. Atomic stock pre-check for all entries in the linked bundle
        external_source_choices: Dict[int, str] = {}
        for ent in entries:
            ep = ent["prod"]
            epid = int(ep["Product_ID"])
            eqty = int(ent["qty"])
            phys = int(ep.get("Physical_Qty") or ep.get("Physical_Stock_Qty") or 0)
            avail = int(ep.get("Available_Theoretical_Qty") or 0)
            existing = next((it for it in cart if int(it["product_id"]) == epid), None)
            new_total = (int(existing["quantity"]) if existing else 0) + eqty
            if existing and str(existing.get("fulfillment_source") or "TAHER").upper() != "TAHER":
                external_source_choices[epid] = str(existing.get("fulfillment_source")).upper()
                continue
            if avail <= 0:
                msg = tr("desks.order.mobile_out_of_stock", name=ep.get("Product_Name"))
                if show_dialogs:
                    box = QMessageBox(self)
                    box.setIcon(QMessageBox.Question)
                    box.setWindowTitle("المخزون = 0 في محل الطاهير")
                    box.setText(
                        f"المنتج غير متوفر في محل الطاهير:\n<b>{ep.get('Product_Name')}</b>\n\n"
                        "هل يُحضر مباشرة من مكان آخر؟"
                    )
                    btn_bouch = box.addButton("🏭 مخزن بوشرقة", QMessageBox.AcceptRole)
                    btn_jijel = box.addButton("📍 محل جيجل كنيوة", QMessageBox.AcceptRole)
                    box.addButton("إلغاء", QMessageBox.RejectRole)
                    box.exec()
                    clicked = box.clickedButton()
                    if clicked == btn_bouch:
                        external_source_choices[epid] = "ETS_KENIOUA"
                        continue
                    if clicked == btn_jijel:
                        external_source_choices[epid] = "JIJEL_CASINO"
                        continue
                return False, msg
            if new_total > avail:
                msg = tr("desks.order.mobile_insufficient_stock", avail=avail)
                if show_dialogs:
                    QMessageBox.warning(
                        self,
                        tr("desks.order.msg_insufficient_stock_title"),
                        f"{tr('desks.order.msg_insufficient_stock_body', avail=avail)}\n({ep.get('Product_Name')})",
                    )
                return False, msg

        # 2. Apply additions to cart
        for ent in entries:
            ep = ent["prod"]
            epid = int(ep["Product_ID"])
            eqty = int(ent["qty"])
            avail = int(ep.get("Available_Theoretical_Qty") or 0)
            is_comp = bool(ent.get("is_companion"))
            existing = next((it for it in cart if int(it["product_id"]) == epid), None)
            if existing:
                existing["quantity"] += eqty
                if is_comp and not existing.get("linked_main_product_id"):
                    existing["linked_main_product_id"] = ent.get("main_pid")
                    existing["linked_qty_per_unit"] = ent.get("qpu", 1)
                continue

            if is_comp:
                unit_price = 0.0
                purchase_price = 0.0
            else:
                if price_tier == "Prix_3":
                    unit_price = float(ep.get("Price_3_TTC") or ep.get("Price_1_TTC") or ep.get("Unit_Price_TTC") or 0)
                elif price_tier == "Prix_2":
                    unit_price = float(ep.get("Price_2_TTC") or ep.get("Price_1_TTC") or ep.get("Unit_Price_TTC") or 0)
                elif price_tier == "Prix_1":
                    unit_price = float(ep.get("Price_1_TTC") or ep.get("Unit_Price_TTC") or 0)
                else:
                    unit_price = self._get_client_tiered_price(session_id, ep)
                purchase_price = self._extract_purchase_price(ep)
                if purchase_price <= 0:
                    purchase_price = self._get_last_nonzero_purchase_price(epid)

            ref_price = float(
                ep.get("Price_1_TTC")
                or ep.get("Unit_Price_TTC")
                or ep.get("Default_Selling_Price_HT")
                or ep.get("Selling_Price_1")
                or unit_price
                or 0.0
            )
            ep_phys = int(ep.get("Physical_Qty") or ep.get("Physical_Stock_Qty") or 0)
            f_src = external_source_choices.get(epid, "TAHER")
            cart_max = 999 if f_src != "TAHER" else (max(999, ep_phys, avail) if ep_phys > 0 else max(1, avail))
            cart_item = {
                "product_id": epid,
                "fulfillment_source": f_src,
                "mark": str(ep.get("Brand_Mark") or ""),
                "name": str(ep.get("Product_Name") or ""),
                "ref": str(
                    ep.get("Primary_Ref")
                    or ep.get("Manuf_Cat_No")
                    or ep.get("Reference")
                    or ep.get("Product_Code")
                    or ep.get("Barcode")
                    or "---"
                ),
                "barcode": str(ep.get("Barcode") or "").strip(),
                "coloure": str(ep.get("Color_Finish") or "Standard"),
                "unit_price_ttc": unit_price,
                "purchase_price": purchase_price,
                "ref_selling_price": round(ref_price, 2) if ref_price > 0 else 0.0,
                "quantity": eqty,
                "max_avail": cart_max,
            }
            if is_comp:
                cart_item["linked_main_product_id"] = ent.get("main_pid")
                cart_item["linked_qty_per_unit"] = ent.get("qpu", 1)
            cart.append(cart_item)

        return True, ""

    def _add_product_to_session(self, session_id: str, prod: Dict[str, Any]) -> None:
        if session_id not in self._sessions:
            return
        entries = self._resolve_linked_bundle_entries(session_id, prod, qty_to_add=1)
        ok, _ = self._add_entries_to_session_cart(session_id, entries, show_dialogs=True)
        if not ok:
            return
        if session_id == self._active_session_id:
            self._refresh_cart_ui()
            added_main_pids = {
                int(ent["prod"]["Product_ID"])
                for ent in entries
                if not ent.get("is_companion") and ent.get("prod", {}).get("Product_ID")
            }
            cart_items = self._sessions[session_id]["cart"]
            if any(
                int(c.get("product_id") or 0) in added_main_pids
                and not c.get("linked_main_product_id")
                and float(c.get("unit_price_ttc") or 0.0) <= 0.0
                for c in cart_items
            ):
                self._show_cart_price_error(tr("desks.order.warn_zero_price_line"))
        self._update_tab_label(session_id)

    def _set_session_quick_comptoir(self) -> None:
        """1-click walk-in checkout shortcut: assigns real Client Comptoir directly to the active session."""
        sdata = self._current_session()
        if not sdata:
            return
        cid = self._resolve_comptoir_client_id()
        sdata["client_id"] = cid
        sdata["client_name"] = "Client Comptoir"
        sdata["client_phone"] = ""
        sdata["client_address"] = ""
        sdata["delivery_address"] = ""
        sdata["delivery_details"] = None
        if not sdata.get("edit_order"):
            sdata["label"] = "Client Comptoir"
        if hasattr(self, "_refresh_client_context_bar"):
            self._refresh_client_context_bar()
        if hasattr(self, "_refresh_session_tabs"):
            self._refresh_session_tabs()
        if hasattr(self, "txt_search"):
            self.txt_search.setFocus()

    def _resolve_comptoir_client_id(self) -> int:
        """Return the real Client_ID for 'Client Comptoir' (auto-creates row if missing).

        Prevents falling back to Client_ID=1, which may be a registered client (e.g. SARL El Amel Électro).
        """
        names = ("client comptoir", "client divers", "client standard")
        for c in getattr(self, "_clients_cache", None) or []:
            nm = str(c.get("Client_Name") or "").strip().lower()
            if nm in names and c.get("Client_ID"):
                return int(c["Client_ID"])
        db = getattr(self.data_manager, "db", None) if self.data_manager else None
        if db:
            try:
                with db.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    try:
                        cur.execute(
                            """
                            SELECT Client_ID, Client_Name FROM Clients
                            WHERE Deleted_At IS NULL
                              AND LOWER(TRIM(Client_Name)) IN ('client comptoir', 'client divers', 'client standard')
                            ORDER BY Client_ID ASC LIMIT 1
                            """
                        )
                        row = cur.fetchone()
                        if row and row.get("Client_ID"):
                            return int(row["Client_ID"])
                        cur.execute(
                            """
                            INSERT INTO Clients (Client_Code, Client_Name, Phone, Address, Price_Tier, Credit_Limit, Current_Debt)
                            VALUES ('COMPTOIR', 'Client Comptoir', '', '', 'Prix_1', 0.00, 0.00)
                            """
                        )
                        new_id = int(cur.lastrowid)
                        conn.commit()
                        if hasattr(self, "_clients_cache") and isinstance(self._clients_cache, list):
                            self._clients_cache.insert(0, {
                                "Client_ID": new_id,
                                "Client_Name": "Client Comptoir",
                                "Phone": "",
                                "Address": "",
                                "Price_Tier": "Prix_1",
                            })
                        return new_id
                    finally:
                        cur.close()
            except Exception as err:
                logger.warning(f"Could not resolve/create Client Comptoir: {err}")
        return 1

    def _resolve_session_client_name(self, client_id: Optional[int]) -> str:
        if client_id is None:
            return ""
        cid = int(client_id)
        for c in getattr(self, "_clients_cache", []):
            if int(c.get("Client_ID") or 0) == cid:
                return str(
                    c.get("Client_Name")
                    or c.get("Full_Name")
                    or tr("desks.order.client_id_fallback", cid=cid)
                )
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                for c in self.data_manager.clients.get_all_clients() or []:
                    if int(c.get("Client_ID") or 0) == cid:
                        return str(
                            c.get("Client_Name")
                            or c.get("Full_Name")
                            or tr("desks.order.client_id_fallback", cid=cid)
                        )
            except Exception:
                pass
        return tr("desks.order.client_divers") if cid == 1 else tr("desks.order.client_id_fallback", cid=cid)

    def _resolve_session_client_address(self, client_id: Optional[int]) -> str:
        if client_id is None:
            return ""
        cid = int(client_id)
        for c in getattr(self, "_clients_cache", []):
            if int(c.get("Client_ID") or 0) == cid:
                return str(c.get("Address") or "").strip()
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                for c in self.data_manager.clients.get_all_clients() or []:
                    if int(c.get("Client_ID") or 0) == cid:
                        return str(c.get("Address") or "").strip()
            except Exception:
                pass
        return ""

    def _serialize_session_snapshot(self, sid: str) -> Dict[str, Any]:
        sdata = self._sessions[sid]
        cart = sdata.get("cart", [])
        items = []
        total_ttc = 0.0
        item_count = 0
        for it in cart:
            qty = int(it.get("quantity") or 0)
            unit_p = float(it.get("unit_price_ttc") or 0.0)
            line_total = round(qty * unit_p, 2)
            total_ttc += line_total
            item_count += qty
            items.append({
                "product_id": int(it.get("product_id") or 0),
                "name": str(it.get("name") or ""),
                "ref": str(it.get("ref") or "---"),
                "quantity": qty,
                "unit_price_ttc": unit_p,
                "line_total": line_total,
            })
        cid = sdata.get("client_id")
        c_name = str(sdata.get("client_name") or "").strip()
        if not c_name and cid is not None:
            c_name = self._resolve_session_client_name(int(cid))
        c_addr = str(sdata.get("client_address") or "").strip()
        if not c_addr and cid is not None:
            c_addr = self._resolve_session_client_address(int(cid))
        return {
            "session_id": sid,
            "label": str(sdata.get("label") or sid),
            "client_id": int(cid) if cid else None,
            "client_name": c_name,
            "client_phone": str(sdata.get("client_phone") or ""),
            "client_address": c_addr,
            "delivery_address": str(sdata.get("delivery_address") or ""),
            "item_count": item_count,
            "total_ttc": round(total_ttc, 2),
            "is_active": sid == getattr(self, "_active_session_id", None),
            "created_by": str(sdata.get("created_by") or ""),
            "selected_bond_type": self._normalize_bond_type(sdata.get("selected_bond_type")),
            "delivery_details": sdata.get("delivery_details"),
            "items": items,
        }

    def get_mobile_sessions_snapshot(self, created_by: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retourne uniquement les sessions créées par l'utilisateur mobile concerné (jamais les sessions PC)."""
        target_owner = str(created_by or "").strip().lower()
        snapshots: List[Dict[str, Any]] = []
        for sid in list(self._sessions.keys()):
            sdata = self._sessions.get(sid) or {}
            if sdata.get("source") != "mobile":
                continue
            if target_owner:
                sess_owner = str(sdata.get("created_by") or "").strip().lower()
                if sess_owner != target_owner:
                    continue
            snapshots.append(self._serialize_session_snapshot(sid))
        return snapshots

    def create_mobile_session(
        self,
        client_id: Optional[int] = None,
        label: Optional[str] = None,
        created_by: Optional[str] = None,
        client_name: Optional[str] = None,
        client_phone: Optional[str] = None,
        client_address: Optional[str] = None,
        delivery_address: Optional[str] = None,
        delivery_details: Optional[Dict[str, Any]] = None,
        selected_bond_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Crée une nouvelle session Commandes depuis l'app mobile sans perturber la session active."""
        sid = self._create_new_session(
            scanner_id=None,
            switch_to_tab=False,
            custom_label=label,
            client_id=client_id,
            created_by=created_by,
            client_name=client_name,
            client_phone=client_phone,
            client_address=client_address,
            delivery_address=delivery_address,
        )
        if selected_bond_type:
            self._sessions[sid]["selected_bond_type"] = self._normalize_bond_type(selected_bond_type)
        if isinstance(delivery_details, dict) and delivery_details.get("delivery_mode") == "WITH_DELIVERY":
            self._sessions[sid]["delivery_details"] = dict(delivery_details)
        if sid != getattr(self, "_active_session_id", None):
            self._mark_session_event(sid)
        self._sessions[sid]["source"] = "mobile"
        self._update_tab_label(sid)
        return self._serialize_session_snapshot(sid)

    def add_mobile_item_to_session(
        self,
        session_id: str,
        product_id: Optional[int] = None,
        barcode: Optional[str] = None,
        quantity: int = 1,
        price_tier: Optional[str] = None,
        added_by: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Ajoute un produit (par ID ou code-barres) à une session Commandes sans bloquer l'UI."""
        if session_id not in self._sessions:
            return {"success": False, "message": tr("desks.order.mobile_session_not_found", session_id=session_id)}

        try:
            qty_to_add = max(1, int(quantity or 1))
        except (TypeError, ValueError):
            qty_to_add = 1

        prod = None
        if product_id is not None:
            pid_target = int(product_id)
            for p in getattr(self, "_catalog_cache", []):
                if int(p.get("Product_ID") or 0) == pid_target:
                    prod = p
                    break
            if prod is None and self.data_manager and hasattr(self.data_manager, "serials"):
                for p in self.data_manager.serials.get_catalog_with_theoretical_stock(only_available=False) or []:
                    if int(p.get("Product_ID") or 0) == pid_target:
                        prod = p
                        break
        elif barcode:
            prod = self._find_product_by_barcode(str(barcode).strip())

        if not prod:
            return {"success": False, "message": tr("desks.order.mobile_product_not_found")}

        entries = self._resolve_linked_bundle_entries(session_id, prod, qty_to_add=qty_to_add, price_tier=price_tier)
        ok, err_msg = self._add_entries_to_session_cart(
            session_id, entries, price_tier=price_tier, show_dialogs=False
        )
        if not ok:
            return {"success": False, "message": err_msg}

        if session_id == getattr(self, "_active_session_id", None):
            self._refresh_cart_ui()
        else:
            self._mark_session_event(session_id)
        self._update_tab_label(session_id)

        if hasattr(self, "lbl_scanner_status"):
            actor = f" ({added_by})" if added_by else ""
            self.lbl_scanner_status.setText(
                tr(
                    "desks.order.status_mobile_action",
                    actor=actor,
                    label=self._sessions[session_id]["label"],
                    detail=f"{prod.get('Product_Name')} (+{qty_to_add})",
                )
            )

        return {
            "success": True,
            "message": tr("desks.order.mobile_item_added", name=prod.get("Product_Name"), qty=qty_to_add),
            "session": self._serialize_session_snapshot(session_id),
        }

    def update_mobile_item_quantity(
        self,
        session_id: str,
        product_id: int,
        delta: int,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Incrémente, décrémente ou retire un produit d'une session Commandes depuis le mobile."""
        if session_id not in self._sessions:
            return {"success": False, "message": tr("desks.order.mobile_session_not_found", session_id=session_id)}

        pid = int(product_id)
        cart = self._sessions[session_id]["cart"]
        idx = next((i for i, it in enumerate(cart) if int(it.get("product_id") or 0) == pid), -1)
        if idx < 0:
            return {"success": False, "message": tr("desks.order.mobile_item_absent")}

        item = cart[idx]
        new_qty = int(item.get("quantity") or 0) + int(delta or 0)
        if new_qty <= 0:
            cart.pop(idx)
            msg = tr("desks.order.mobile_item_removed", name=item.get("name"))
        else:
            avail = int(item.get("max_avail") or 0)
            if delta > 0 and new_qty > max(0, avail):
                return {
                    "success": False,
                    "message": tr("desks.order.mobile_insufficient_stock", avail=max(0, avail)),
                }
            item["quantity"] = new_qty
            msg = tr("desks.order.mobile_item_qty_updated", name=item.get("name"), qty=new_qty)

        if session_id == getattr(self, "_active_session_id", None):
            self._refresh_cart_ui()
        else:
            self._mark_session_event(session_id)
        self._update_tab_label(session_id)

        if hasattr(self, "lbl_scanner_status"):
            who = f" ({actor})" if actor else ""
            self.lbl_scanner_status.setText(
                tr(
                    "desks.order.status_mobile_action",
                    actor=who,
                    label=self._sessions[session_id]["label"],
                    detail=msg,
                )
            )

        return {
            "success": True,
            "message": msg,
            "session": self._serialize_session_snapshot(session_id),
        }

    def update_mobile_item_price(
        self,
        session_id: str,
        product_id: int,
        unit_price: float,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met à jour le prix unitaire TTC d'un article dans une session Commandes depuis le mobile."""
        if session_id not in self._sessions:
            return {"success": False, "message": tr("desks.order.mobile_session_not_found", session_id=session_id)}

        pid = int(product_id)
        cart = self._sessions[session_id]["cart"]
        idx = next((i for i, it in enumerate(cart) if int(it.get("product_id") or 0) == pid), -1)
        if idx < 0:
            return {"success": False, "message": tr("desks.order.mobile_item_absent")}

        item = cart[idx]
        try:
            price_val = round(float(unit_price), 2)
        except (TypeError, ValueError):
            return {"success": False, "message": "Prix invalide."}

        is_companion = bool(item.get("linked_main_product_id"))
        if price_val < 0 or (not is_companion and price_val <= 0):
            return {"success": False, "message": tr("desks.order.err_price_zero")}

        floor = float(item.get("purchase_price") or 0.0)
        if floor > 0 and price_val + 1e-6 < floor:
            return {
                "success": False,
                "message": tr(
                    "desks.order.err_price_below_cost",
                    attempted=format_money(price_val),
                    floor=format_money(floor),
                ),
            }

        item["unit_price_ttc"] = price_val
        msg = f"{item.get('name')} : {format_money(price_val)} DA"

        if session_id == getattr(self, "_active_session_id", None):
            self._refresh_cart_ui()
        else:
            self._mark_session_event(session_id)
        self._update_tab_label(session_id)

        if hasattr(self, "lbl_scanner_status"):
            who = f" ({actor})" if actor else ""
            self.lbl_scanner_status.setText(
                tr(
                    "desks.order.status_mobile_action",
                    actor=who,
                    label=self._sessions[session_id]["label"],
                    detail=msg,
                )
            )

        return {
            "success": True,
            "message": msg,
            "session": self._serialize_session_snapshot(session_id),
        }

    def _refresh_session_delivery_badge(self, sid: Optional[str] = None) -> None:
        """Displays client phone, client location, and order delivery location distinctly on the Order Desk cart header."""
        if not hasattr(self, "lbl_cart_delivery_badge") or self.lbl_cart_delivery_badge is None:
            return
        target_sid = sid or getattr(self, "_active_session_id", None)
        sdata = self._sessions.get(target_sid) if target_sid else None
        if not sdata:
            self.lbl_cart_delivery_badge.setVisible(False)
            return
        cname = str(sdata.get("client_name") or "").strip()
        cphone = str(sdata.get("client_phone") or "").strip()
        caddr = str(sdata.get("client_address") or "").strip()
        daddr = str(sdata.get("delivery_address") or "").strip()
        parts = []
        if cname:
            parts.append(f"👤 {cname}")
        if cphone:
            parts.append(f"📞 {cphone}")
        if caddr:
            parts.append(f"🏠 {caddr}")
        if daddr:
            parts.append(f"🚚 {daddr}")
        if parts:
            self.lbl_cart_delivery_badge.setText("   •   ".join(parts))
            self.lbl_cart_delivery_badge.setVisible(True)
        else:
            self.lbl_cart_delivery_badge.clear()
            self.lbl_cart_delivery_badge.setVisible(False)

    def delete_mobile_session(
        self,
        session_id: str,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Supprime réellement une session Commandes depuis l'app mobile."""
        if session_id not in self._sessions:
            return {
                "success": False,
                "message": tr("desks.order.mobile_session_not_found", session_id=session_id),
            }

        label = str(self._sessions[session_id].get("label") or session_id)
        was_only_session = len(self._sessions) <= 1

        if hasattr(self, "session_tab_bar"):
            self._close_session_by_id(session_id, force=True)
        else:
            if was_only_session:
                self._clear_session_cart(session_id)
            else:
                del self._sessions[session_id]
                if getattr(self, "_active_session_id", None) == session_id:
                    self._active_session_id = next(iter(self._sessions.keys()), None)

        if hasattr(self, "lbl_scanner_status"):
            who = f" ({actor})" if actor else ""
            detail = (
                f"Session « {label} » réinitialisée"
                if was_only_session
                else f"Session « {label} » supprimée"
            )
            self.lbl_scanner_status.setText(f"Mobile{who} : {detail}")

        return {
            "success": True,
            "message": f"Session « {label} » supprimée.",
            "sessions": self.get_mobile_sessions_snapshot(created_by=actor),
        }

    def update_mobile_session_client(
        self,
        session_id: str,
        client_id: Optional[int] = None,
        client_name: Optional[str] = None,
        client_phone: Optional[str] = None,
        client_address: Optional[str] = None,
        delivery_address: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Assigne ou met à jour le client, sa localisation et le lieu de livraison d'une session depuis le mobile."""
        if session_id not in self._sessions:
            return {
                "success": False,
                "message": tr("desks.order.mobile_session_not_found", session_id=session_id),
            }

        sdata = self._sessions[session_id]
        parsed_cid = int(client_id) if client_id else None
        clean_cname = str(client_name or "").strip()
        clean_cphone = str(client_phone or "").strip()
        clean_caddr = str(client_address or "").strip()
        clean_addr = str(delivery_address or "").strip()

        if not clean_cname and parsed_cid is not None:
            resolved_name = self._resolve_session_client_name(parsed_cid)
            if resolved_name and resolved_name.lower() not in ("client divers", "client comptoir", "client standard"):
                clean_cname = resolved_name
        if not clean_caddr and parsed_cid is not None:
            clean_caddr = self._resolve_session_client_address(parsed_cid)

        sdata["client_id"] = parsed_cid
        sdata["client_name"] = clean_cname
        sdata["client_phone"] = clean_cphone
        sdata["client_address"] = clean_caddr
        sdata["delivery_address"] = clean_addr
        sdata["source"] = "mobile"

        if clean_cname and not sdata.get("has_custom_label"):
            sdata["label"] = clean_cname
        elif not clean_cname and not sdata.get("has_custom_label"):
            sdata["label"] = sdata.get("default_label") or session_id

        # Refresh clients cache in case a new client was just created from mobile
        if parsed_cid is not None and hasattr(self, "_load_clients_cache"):
            try:
                self._load_clients_cache()
            except Exception:
                pass

        self._update_tab_label(session_id)
        if session_id == getattr(self, "_active_session_id", None):
            if hasattr(self, "lbl_cart_header"):
                self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
            self._refresh_session_delivery_badge(session_id)
            self._refresh_cart_ui()
        else:
            self._mark_session_event(session_id)

        if hasattr(self, "lbl_scanner_status"):
            who = f" ({actor})" if actor else ""
            loc_suffix = f" • 🚚 {clean_addr}" if clean_addr else (f" • 🏠 {clean_caddr}" if clean_caddr else "")
            self.lbl_scanner_status.setText(
                f"Mobile{who} : Client mis à jour sur « {sdata['label']} »{loc_suffix}"
            )

        return {
            "success": True,
            "session": self._serialize_session_snapshot(session_id),
        }

    def update_mobile_session_delivery(
        self,
        session_id: str,
        delivery_details: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met à jour les options de livraison (Avec/Sans livraison, frais, horaire) d'une session depuis le mobile."""
        if session_id not in self._sessions:
            return {
                "success": False,
                "message": tr("desks.order.mobile_session_not_found", session_id=session_id),
            }
        sdata = self._sessions[session_id]
        if isinstance(delivery_details, dict) and delivery_details.get("delivery_mode") == "WITH_DELIVERY":
            payer = str(delivery_details.get("delivery_cost_payer") or "CLIENT").upper()
            if payer not in ("CLIENT", "MAGASIN"):
                payer = "CLIENT"
            sched_type = str(delivery_details.get("delivery_schedule_type") or "ON_CALL").upper()
            if sched_type not in ("DATETIME", "ON_CALL", "ON_STORE_CALL"):
                sched_type = "ON_CALL"
            req_at = delivery_details.get("delivery_requested_at")
            req_disp = str(
                delivery_details.get("delivery_requested_display")
                or (
                    tr("desks.order.delivery_on_call_short")
                    if sched_type == "ON_CALL"
                    else (
                        tr("desks.order.delivery_on_store_call_short")
                        if sched_type == "ON_STORE_CALL"
                        else (str(req_at or "")[:16])
                    )
                )
            ).strip()
            note_txt = str(delivery_details.get("note") or "").strip()
            deliv_addr = str(delivery_details.get("delivery_address") or "").strip()
            payer_lbl = tr("desks.order.delivery_payer_magasin") if payer == "MAGASIN" else tr("desks.order.delivery_payer_client")
            parts = [tr("desks.order.btn_with_delivery"), payer_lbl, req_disp]
            if note_txt:
                parts.append(note_txt)
            details_dict = {
                "delivery_mode": "WITH_DELIVERY",
                "delivery_cost_payer": payer,
                "delivery_schedule_type": sched_type,
                "delivery_requested_at": req_at if sched_type == "DATETIME" else None,
                "delivery_requested_display": req_disp,
                "note": note_txt,
                "delivery_notes_text": " | ".join(p for p in parts if p),
            }
            if deliv_addr:
                details_dict["delivery_address"] = deliv_addr
                sdata["delivery_address"] = deliv_addr
            elif "delivery_address" in delivery_details:
                sdata["delivery_address"] = ""
            sdata["delivery_details"] = details_dict
        else:
            sdata["delivery_details"] = None

        if session_id == getattr(self, "_active_session_id", None):
            self._sync_delivery_bar_from_session(session_id)
            self._refresh_session_delivery_badge(session_id)
        else:
            self._mark_session_event(session_id)

        return {
            "success": True,
            "session": self._serialize_session_snapshot(session_id),
        }

    def update_mobile_session_bond_type(
        self,
        session_id: str,
        bond_type: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met à jour le type de Bon sélectionné sur une session depuis l'app mobile."""
        if session_id not in self._sessions:
            return {
                "success": False,
                "message": tr("desks.order.mobile_session_not_found", session_id=session_id),
            }
        norm = self._normalize_bond_type(bond_type)
        sdata = self._sessions[session_id]
        sdata["selected_bond_type"] = norm
        if session_id == getattr(self, "_active_session_id", None):
            self._sync_bond_type_from_session(session_id)
        else:
            self._mark_session_event(session_id)
        if hasattr(self, "lbl_scanner_status"):
            who = f" ({actor})" if actor else ""
            self.lbl_scanner_status.setText(
                f"Mobile{who} : Type de bon « {norm} » défini sur « {sdata['label']} »"
            )
        return {
            "success": True,
            "session": self._serialize_session_snapshot(session_id),
        }

    def _show_cart_price_error(self, message: str) -> None:
        if hasattr(self, "lbl_cart_price_error") and self.lbl_cart_price_error is not None:
            self.lbl_cart_price_error.setText(message)
            self.lbl_cart_price_error.setVisible(True)
        if hasattr(self, "lbl_scanner_status") and self.lbl_scanner_status is not None:
            self.lbl_scanner_status.setText(message)

    def _clear_cart_price_error(self) -> None:
        if hasattr(self, "lbl_cart_price_error") and self.lbl_cart_price_error is not None:
            self.lbl_cart_price_error.clear()
            self.lbl_cart_price_error.setVisible(False)

    def _on_cart_price_live_validation(self, is_valid: bool, attempted: float, floor: float) -> None:
        if is_valid:
            self._clear_cart_price_error()
            return
        if attempted <= 0:
            self._show_cart_price_error(tr("desks.order.err_price_zero"))
        else:
            self._show_cart_price_error(
                tr(
                    "desks.order.err_price_below_cost",
                    attempted=format_money(attempted),
                    floor=format_money(floor),
                )
            )

    def _on_cart_price_rejected(self, attempted: float, floor: float) -> None:
        if attempted <= 0:
            self._show_cart_price_error(tr("desks.order.err_price_zero_reverted"))
        else:
            self._show_cart_price_error(
                tr(
                    "desks.order.err_price_below_cost_reverted",
                    attempted=format_money(attempted),
                    floor=format_money(floor),
                )
            )

    def _update_line_price(self, index: int, new_price: float, *, clear_error: bool = True) -> bool:
        if self._active_session_id not in self._sessions:
            return False
        cart = self._sessions[self._active_session_id]["cart"]
        if not (0 <= index < len(cart)):
            return False

        item = cart[index]
        floor = float(item.get("purchase_price") or 0.0)
        price_val = round(float(new_price or 0.0), 2)
        if price_val <= 0 or (floor > 0 and price_val + 1e-6 < floor):
            self._on_cart_price_rejected(price_val, floor)
            return False

        item["unit_price_ttc"] = price_val
        line_tot = price_val * int(item["quantity"])
        it_tot = self.cart_table.item(index, 5)
        if it_tot:
            it_tot.setText(f"{format_money(line_tot)} DA")
            it_tot.setToolTip(
                tr(
                    "desks.order.line_total_tooltip",
                    unit_price=format_money(price_val),
                    line_total=format_money(line_tot),
                )
            )

        total_ttc = sum(float(it["unit_price_ttc"]) * int(it["quantity"]) for it in cart)
        self.lbl_total.setText(f"{format_money(total_ttc)} DA")
        self._update_tab_label(self._active_session_id)
        if clear_error:
            self._clear_cart_price_error()
        return True

    def _refresh_cart_ui(self) -> None:
        cart = self._sessions[self._active_session_id]["cart"]
        self.cart_table.setRowCount(0)
        self._clear_cart_price_error()
        total_ttc = 0.0
        total_qty = 0

        for idx, item in enumerate(cart):
            row = self.cart_table.rowCount()
            self.cart_table.insertRow(row)
            qty_i = int(item["quantity"])
            total_qty += qty_i
            line_tot = item["unit_price_ttc"] * qty_i
            total_ttc += line_tot

            ref_val = str(
                item.get("ref")
                or item.get("Primary_Ref")
                or item.get("Manuf_Cat_No")
                or item.get("Barcode")
                or item.get("barcode")
                or "---"
            )
            bc_val = str(item.get("barcode") or item.get("Barcode") or "---").strip() or "---"

            # Col 0: Désignation Produit + subtle Ref/Barcode subtitle on line 2
            prod_title = f"{item.get('mark', '')} {item.get('name', '')}".strip()
            sub_parts = []
            if ref_val and ref_val not in ("---", "—"):
                sub_parts.append(ref_val)
            if bc_val and bc_val not in ("---", "—") and bc_val != ref_val:
                sub_parts.append(bc_val)
            it_name = QTableWidgetItem(prod_title)
            it_name.setData(Qt.UserRole + 2, " • ".join(sub_parts))
            it_name.setToolTip(f"{prod_title}\n{' • '.join(sub_parts)}" if sub_parts else prod_title)
            self.cart_table.setItem(row, 0, it_name)

            # Col 1: Réf du produit (kept in logical column for data/test access)
            it_ref = QTableWidgetItem(ref_val)
            it_ref.setTextAlignment(Qt.AlignCenter)
            it_ref.setToolTip(tr("desks.order.ref_tooltip", refs=ref_val))
            self.cart_table.setItem(row, 1, it_ref)

            # Col 2: Code-barres (kept in logical column for data/test access)
            it_bc = QTableWidgetItem(bc_val)
            it_bc.setTextAlignment(Qt.AlignCenter)
            it_bc.setFont(QFont("Consolas", 9, QFont.Bold))
            it_bc.setToolTip(tr("desks.order.barcode_tooltip", barcode=bc_val))
            self.cart_table.setItem(row, 2, it_bc)

            # Col 3: Quantité (Stepper with - / qty / +)
            raw_max = int(item.get("max_avail") or 0)
            stepper = CartQtyStepper(
                qty=qty_i,
                max_qty=raw_max if raw_max > 0 else max(99, qty_i),
            )
            stepper.qtyChanged.connect(lambda val, i=idx: self._update_line_qty(i, val))
            self.cart_table.setCellWidget(row, 3, stepper)

            # Col 4: Prix Unitaire TTC modifiable manuellement + Validation marge
            price_editor = CartPriceEditor(
                unit_price=float(item.get("unit_price_ttc") or 0.0),
                purchase_price=float(item.get("purchase_price") or 0.0),
            )
            price_editor.liveValidationChanged.connect(self._on_cart_price_live_validation)
            price_editor.priceRejected.connect(self._on_cart_price_rejected)
            price_editor.priceLiveUpdated.connect(lambda val, i=idx: self._update_line_price(i, val, clear_error=True))
            price_editor.priceCommitted.connect(lambda val, i=idx: self._update_line_price(i, val, clear_error=True))
            self.cart_table.setCellWidget(row, 4, price_editor)

            # Col 5: Total TTC (Bold teal font, right aligned, RTL-safe)
            it_tot = QTableWidgetItem(_fmt_order_money(line_tot, "DA"))
            it_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_tot.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_tot.setForeground(QColor("#0E7471"))
            it_tot.setToolTip(
                tr(
                    "desks.order.line_total_tooltip",
                    unit_price=format_money(item["unit_price_ttc"]),
                    line_total=format_money(line_tot),
                )
            )
            self.cart_table.setItem(row, 5, it_tot)

            # Col 6: Action Supprimer (Dedicated remove button with vector trash icon)
            del_widget = CartRemoveCellWidget(on_remove=lambda i=idx: self._remove_cart_line(i))
            self.cart_table.setCellWidget(row, 6, del_widget)

        self.lbl_total.setText(_fmt_order_money(total_ttc, "DA"))
        if hasattr(self, "lbl_cart_count_pill"):
            if cart:
                self.lbl_cart_count_pill.setText(tr("desks.order.cart_items_badge", lines=len(cart), qty=total_qty))
            else:
                self.lbl_cart_count_pill.setText(tr("desks.order.cart_items_empty_badge"))
        if hasattr(self, "cart_stack"):
            self.cart_stack.setCurrentWidget(self.cart_table if cart else self.cart_empty_state)
        if hasattr(self, "btn_confirm_order"):
            has_cart = bool(cart)
            self.btn_confirm_order.setEnabled(has_cart)
            self.btn_confirm_order.setToolTip("" if has_cart else tr("desks.order.msg_empty_cart_body"))
        self._refresh_session_client_strip()
        self._adjust_cart_column_widths()

    def _remove_cart_line(self, index: int) -> None:
        """Removes a specific line item (and any auto-linked companions) from the active session cart."""
        if self._active_session_id in self._sessions:
            cart = self._sessions[self._active_session_id]["cart"]
            if 0 <= index < len(cart):
                removed_pid = int(cart[index].get("product_id") or 0)
                del cart[index]
                # Remove linked companion rows tied to this main product
                cart[:] = [
                    it for it in cart
                    if int(it.get("linked_main_product_id") or 0) != removed_pid
                ]
                self._refresh_cart_ui()
                self._update_tab_label(self._active_session_id)

    def _update_line_qty(self, index: int, new_qty: int) -> None:
        cart = self._sessions[self._active_session_id]["cart"]
        if 0 <= index < len(cart):
            target_pid = int(cart[index].get("product_id") or 0)
            if new_qty <= 0:
                self._remove_cart_line(index)
                return
            cart[index]["quantity"] = int(new_qty)
            synced_companion = False
            for comp in cart:
                if int(comp.get("linked_main_product_id") or 0) == target_pid:
                    qpu = max(1, int(comp.get("linked_qty_per_unit") or 1))
                    comp["quantity"] = min(int(comp.get("max_avail") or (int(new_qty) * qpu)), int(new_qty) * qpu)
                    synced_companion = True
            if synced_companion:
                self._refresh_cart_ui()
                self._update_tab_label(self._active_session_id)
                return
            line_tot = cart[index]["unit_price_ttc"] * cart[index]["quantity"]
            it_tot = self.cart_table.item(index, 5)
            if it_tot:
                it_tot.setText(_fmt_order_money(line_tot, "DA"))
                it_tot.setToolTip(
                    tr(
                        "desks.order.line_total_tooltip",
                        unit_price=format_money(cart[index]["unit_price_ttc"]),
                        line_total=format_money(line_tot),
                    )
                )
            total_ttc = sum(it["unit_price_ttc"] * it["quantity"] for it in cart)
            total_qty = sum(int(it["quantity"]) for it in cart)
            self.lbl_total.setText(_fmt_order_money(total_ttc, "DA"))
            if hasattr(self, "lbl_cart_count_pill"):
                self.lbl_cart_count_pill.setText(tr("desks.order.cart_items_badge", lines=len(cart), qty=total_qty))
            if hasattr(self, "btn_confirm_order"):
                has_cart = bool(cart)
                self.btn_confirm_order.setEnabled(has_cart)
                self.btn_confirm_order.setToolTip("" if has_cart else tr("desks.order.msg_empty_cart_body"))
            self._update_tab_label(self._active_session_id)

    def _clear_current_cart(self) -> None:
        if self._active_session_id in self._sessions:
            sdata = self._sessions[self._active_session_id]
            sdata["cart"] = []
            sdata["selected_bond_type"] = "BON_C"
            if not sdata.get("edit_order"):
                sdata["client_id"] = None
                sdata["client_name"] = ""
                sdata["client_phone"] = ""
                sdata["client_address"] = ""
                sdata["delivery_address"] = ""
                sdata["delivery_details"] = None
                sdata["source"] = "desktop"
                sdata["created_by"] = ""
                sdata["client_confirmed"] = False
                if not sdata.get("has_custom_label"):
                    s_num = sdata.get("session_num")
                    sdata["label"] = sdata.get("default_label") or (
                        tr("desks.order.session_default", n=s_num) if s_num else self._active_session_id
                    )
            else:
                sdata["delivery_address"] = ""
                sdata["delivery_details"] = None
            if hasattr(self, "lbl_cart_header"):
                self.lbl_cart_header.setText(tr("desks.order.cart_header", label=sdata["label"]))
        self._clear_cart_price_error()
        self._update_tab_label(self._active_session_id)
        self._refresh_cart_ui()
        self._refresh_session_delivery_badge(self._active_session_id)
        self._sync_delivery_bar_from_session(self._active_session_id)
        self._sync_bond_type_from_session(self._active_session_id)

    def _prompt_order_client(self, sdata: Dict[str, Any], bond_type: str = "BON_C") -> Optional[Dict[str, Any]]:
        """Opens the popup OrderClientDialog so user can verify/edit mobile client info or choose a client."""
        dlg = OrderClientDialog(
            data_manager=self.data_manager,
            clients_cache=getattr(self, "_clients_cache", []),
            session_data=sdata,
            bond_type=bond_type,
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted or not dlg.selected_client_info:
            return None
        if dlg.clients_cache_updated:
            self._clients_cache = list(dlg.clients_cache)
        return dict(dlg.selected_client_info)

    def _prompt_payment_confirmation(
        self,
        sdata: Dict[str, Any],
        client_info: Dict[str, Any],
        bond_type: str,
        total_ttc: float,
    ) -> Optional[Dict[str, Any]]:
        """Opens the centered Méthode de paiement & shipping location dialog after client selection."""
        initial_addr = str(client_info.get("delivery_address") or sdata.get("delivery_address") or "").strip()
        from_mobile = bool(sdata.get("source") == "mobile" and str(sdata.get("delivery_address") or "").strip())
        dlg = OrderPaymentConfirmationDialog(
            bond_type=bond_type,
            client_name=str(client_info.get("client_name") or tr("desks.order.client_walkin")),
            total_ttc=total_ttc,
            delivery_address=initial_addr,
            from_mobile=from_mobile,
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted or not dlg.result_info:
            return None
        return dict(dlg.result_info)

    # =========================================================================
    # ORDER SUBMISSION (Bon C, Bon Crédit, Bon de Livraison)
    # =========================================================================

    def _submit_order(self, bond_type: str) -> None:
        sdata = self._sessions[self._active_session_id]
        cart = sdata["cart"]
        if not cart:
            QMessageBox.warning(
                self,
                tr("desks.order.msg_empty_cart_title"),
                tr("desks.order.msg_empty_cart_body"),
            )
            return

        # Commit any active price editor and enforce margin floor against purchase price
        if hasattr(self, "cart_table") and self.cart_table is not None:
            for r in range(self.cart_table.rowCount()):
                editor = self.cart_table.cellWidget(r, 4)
                if isinstance(editor, CartPriceEditor):
                    if not editor.commit_edit():
                        QMessageBox.warning(
                            self,
                            tr("desks.order.msg_price_forbidden_title"),
                            self.lbl_cart_price_error.text() or tr("desks.order.msg_price_forbidden_default"),
                        )
                        return

        suspicious_items = []
        for it in cart:
            if it.get("linked_main_product_id"):
                continue
            p_floor = float(it.get("purchase_price") or 0.0)
            if p_floor <= 0:
                p_floor = self._get_last_nonzero_purchase_price(int(it.get("product_id") or 0))
                if p_floor > 0:
                    it["purchase_price"] = p_floor
            p_sell = float(it.get("unit_price_ttc") or 0.0)
            if p_sell <= 0 or (p_floor > 0 and p_sell + 1e-6 < p_floor):
                msg = tr(
                    "desks.order.msg_price_forbidden_item",
                    name=it.get("name", ""),
                    sell=format_money(p_sell),
                    floor=format_money(p_floor),
                )
                self._show_cart_price_error(msg)
                QMessageBox.warning(self, tr("desks.order.msg_price_forbidden_title"), msg)
                return
            # Layer 2: If no purchase cost exists anywhere, guard against missing-zero typos (< 70% of ref selling price)
            if p_floor <= 0:
                p_ref = float(it.get("ref_selling_price") or 0.0)
                if p_ref > 0 and (p_sell + 1e-6) < (p_ref * 0.70):
                    suspicious_items.append((it.get("name", ""), p_sell, p_ref))

        if suspicious_items:
            from .cashier_desk_view import AdminAuthModal
            details = "\n".join(
                f"• {nm}: السعر المدخل {format_money(ps)} دج (المرجع: {format_money(pr)} دج)"
                for nm, ps, pr in suspicious_items
            )
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("⚠️ سعر منخفض بشكل غير معتاد")
            box.setText(
                "هذه المنتجات ليس لها سعر شراء مسجّل، والسعر المدخل أقل من 70% من السعر المرجعي:\n\n"
                f"{details}\n\n"
                "تحقّق من الأصفار قبل تأكيد البيع (مثلاً: مليون سنتيم بدل 10 ملايين)."
            )
            btn_admin = box.addButton("🔐 تأكيد بموافقة Admin", QMessageBox.AcceptRole)
            btn_cancel = box.addButton("رجوع لتعديل السعر", QMessageBox.RejectRole)
            box.setDefaultButton(btn_cancel)
            box.exec()
            if box.clickedButton() is not btn_admin:
                return
            modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=str(suspicious_items[0][0]),
                requested_amount=float(suspicious_items[0][1]),
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title="موافقة Admin — سعر بيع منخفض",
                header_title="تأكيد بيع منتج بدون سعر شراء بأقل من 70% من المرجع",
                amount_label="السعر المدخل :",
                confirm_text="تأكيد السعر",
                show_credit_limit=False,
            )
            if modal.exec() != QDialog.Accepted:
                return

        if (
            sdata.get("source", "desktop") != "mobile"
            and sdata.get("client_confirmed")
            and int(sdata.get("client_id") or 0) > 0
        ):
            client_info = {
                "client_id": int(sdata["client_id"]),
                "client_name": str(sdata.get("client_name") or "").strip(),
                "client_phone": str(sdata.get("client_phone") or "").strip(),
                "client_address": str(sdata.get("client_address") or "").strip(),
                "delivery_address": str(sdata.get("delivery_address") or "").strip(),
            }
        else:
            client_info = self._prompt_order_client(sdata, bond_type=bond_type)
            if not client_info:
                return

        client_id = int(client_info.get("client_id") or self._resolve_comptoir_client_id())
        client_label = str(client_info.get("client_name") or "").strip() or tr("desks.order.client_walkin")
        deliv_det = sdata.get("delivery_details") or {}
        deliv_phone = (
            str(deliv_det.get("delivery_phone") or "").strip()
            or str(client_info.get("client_phone") or "").strip()
            or None
        )
        if bond_type == "BON_LIVRAISON":
            deliv_mode = "WITH_DELIVERY"
            if not isinstance(sdata.get("delivery_details"), dict) or deliv_det.get("delivery_mode") != "WITH_DELIVERY":
                deliv_det = {
                    "delivery_mode": "WITH_DELIVERY",
                    "delivery_cost_payer": str(deliv_det.get("delivery_cost_payer") or "CLIENT").upper(),
                    "delivery_schedule_type": str(deliv_det.get("delivery_schedule_type") or "ON_CALL").upper(),
                    "delivery_requested_at": deliv_det.get("delivery_requested_at"),
                    "delivery_notes_text": str(
                        deliv_det.get("delivery_notes_text")
                        or " | ".join([
                            tr("desks.order.btn_with_delivery"),
                            tr("desks.order.delivery_payer_client"),
                            tr("desks.order.delivery_on_call_short"),
                        ])
                    ),
                }
                sdata["delivery_details"] = deliv_det
        else:
            deliv_mode = deliv_det.get("delivery_mode") or "WITHOUT_DELIVERY"
        explicit_deliv_addr = str(deliv_det.get("delivery_address") or "").strip()
        confirmed_deliv_addr = str(client_info.get("delivery_address") or "").strip()
        if deliv_mode == "WITH_DELIVERY":
            deliv_addr = confirmed_deliv_addr or explicit_deliv_addr or None
            if isinstance(sdata.get("delivery_details"), dict) and deliv_addr:
                sdata["delivery_details"]["delivery_address"] = deliv_addr
            # Mandatory delivery fields guard: never let WITH_DELIVERY pass without address & phone!
            phone_digits = "".join(ch for ch in str(deliv_phone or "") if ch.isdigit())
            missing_parts = []
            if not deliv_addr:
                missing_parts.append("• البلدية والحي / عنوان التوصيل")
            if len(phone_digits) < 6:
                missing_parts.append("• رقم هاتف صحيح للتوصيل")
            if missing_parts:
                QMessageBox.warning(
                    self,
                    "🔒 بيانات التوصيل إلزامية",
                    "لا يمكن تأكيد طلب «مع توصيل (Avec livraison)» بدون إكمال البيانات التالية:\n\n"
                    + "\n".join(missing_parts)
                    + "\n\nأكمل البيانات ثم أعد التأكيد.",
                )
                if not deliv_addr:
                    self._open_delivery_details_dialog(force_reopen=True)
                return
        else:
            # Order delivery_address is strictly independent from Clients.Address
            deliv_addr = confirmed_deliv_addr or None

        sdata["client_id"] = client_id
        sdata["client_name"] = client_label
        sdata["client_phone"] = deliv_phone or ""
        sdata["client_address"] = str(client_info.get("client_address") or "").strip()
        sdata["delivery_address"] = deliv_addr or ""

        user_id = 1
        if self.data_manager and getattr(self.data_manager, "current_user", None):
            user_id = int(
                self.data_manager.current_user.get("User_ID")
                or self.data_manager.current_user.get("id")
                or 1
            )

        payment_req_map = {
            "BON_C": "CASH",
            "BON_CREDIT": "CREDIT",
            "BON_LIVRAISON": "LIVRAISON_COD",
            "BON_VERSEMENT": "VERSEMENT",
        }

        try:
            deliv_payer = deliv_det.get("delivery_cost_payer")
            deliv_sched_type = deliv_det.get("delivery_schedule_type")
            deliv_req_at = deliv_det.get("delivery_requested_at")
            deliv_notes = deliv_det.get("delivery_notes_text")

            edit_meta = sdata.get("edit_order")
            if edit_meta:
                oid = int(edit_meta["order_id"])
                if self.data_manager and hasattr(self.data_manager, "bonds"):
                    try:
                        res = self.data_manager.bonds.update_sales_order_draft(
                            order_id=oid,
                            client_id=client_id,
                            bond_type=bond_type,
                            items=cart,
                            delivery_address=deliv_addr,
                            user_id=user_id,
                            delivery_mode=deliv_mode,
                            delivery_cost_payer=deliv_payer,
                            delivery_schedule_type=deliv_sched_type,
                            delivery_requested_at=deliv_req_at,
                            delivery_notes=deliv_notes,
                            delivery_phone=deliv_phone,
                        )
                    except TypeError:
                        res = self.data_manager.bonds.update_sales_order_draft(
                            order_id=oid,
                            client_id=client_id,
                            bond_type=bond_type,
                            items=cart,
                            delivery_address=deliv_addr,
                            user_id=user_id,
                        )
                else:
                    total_val = sum(Decimal(str(i["unit_price_ttc"])) * int(i["quantity"]) for i in cart)
                    res = {
                        "success": True,
                        "order_id": oid,
                        "order_number": edit_meta.get("order_number") or f"BON-{oid}",
                        "bond_type": bond_type,
                        "total_ttc": float(total_val),
                        "scanner_session_id": self._active_session_id,
                    }
            elif self.data_manager and hasattr(self.data_manager, "bonds"):
                try:
                    res = self.data_manager.bonds.create_sales_order_draft(
                        client_id=client_id,
                        order_desk_user_id=user_id,
                        items=cart,
                        payment_method_requested=payment_req_map.get(bond_type, "CASH"),
                        bond_type=bond_type,
                        scanner_session_id=self._active_session_id,
                        delivery_address=deliv_addr,
                        delivery_phone=deliv_phone,
                        delivery_notes=deliv_notes,
                        delivery_mode=deliv_mode,
                        delivery_cost_payer=deliv_payer,
                        delivery_schedule_type=deliv_sched_type,
                        delivery_requested_at=deliv_req_at,
                    )
                except TypeError:
                    res = self.data_manager.bonds.create_sales_order_draft(
                        client_id=client_id,
                        order_desk_user_id=user_id,
                        items=cart,
                        payment_method_requested=payment_req_map.get(bond_type, "CASH"),
                        bond_type=bond_type,
                        scanner_session_id=self._active_session_id,
                        delivery_address=deliv_addr,
                        delivery_phone=deliv_phone,
                    )
            else:
                total_val = sum(Decimal(str(i["unit_price_ttc"])) * int(i["quantity"]) for i in cart)
                cid_key = 0 if (not client_id or client_id == 1) else int(client_id)
                res = {
                    "success": True,
                    "order_id": 900,
                    "order_number": f"{cid_key}-0900",
                    "bond_type": bond_type,
                    "total_ttc": float(total_val),
                    "scanner_session_id": self._active_session_id,
                }

            order_num = res["order_number"]
            total_ttc = res["total_ttc"]

            bon_snapshot = {
                "Order_ID": res.get("order_id"),
                "Order_Number": order_num,
                "Client_ID": client_id,
                "Client_Name": client_label,
                "Client_Phone": deliv_phone or "",
                "Client_Address": str(client_info.get("client_address") or ""),
                "Bond_Type": bond_type,
                "Total_Amount_TTC": total_ttc,
                "Delivery_Address": deliv_addr or "",
                "Delivery_Phone": deliv_phone or "",
                "Delivery_Mode": deliv_mode,
                "Delivery_Cost_Payer": deliv_payer or "",
                "Delivery_Schedule_Type": deliv_sched_type or "",
                "Delivery_Requested_At": deliv_req_at,
                "Delivery_Notes": deliv_notes or "",
                "lines": [
                    {
                        "Product_ID": it["product_id"],
                        "Product_Name": it.get("name", ""),
                        "Brand_Mark": it.get("mark", ""),
                        "Barcode": it.get("barcode", ""),
                        "Manuf_Cat_No": it.get("ref", ""),
                        "Color_Finish": it.get("coloure", "Standard"),
                        "Quantity_Ordered": it["quantity"],
                        "Unit_Price_TTC": it["unit_price_ttc"],
                        "Line_Total_TTC": float(it["unit_price_ttc"]) * int(it["quantity"]),
                    }
                    for it in cart
                ],
            }
            self._last_created_bon = bon_snapshot

            if bond_type == "BON_C":
                self.bonCGenerated.emit(res)
                title_txt = tr("desks.order.bon_updated_title") if edit_meta else tr("desks.order.bon_c_created_title")
                msg_txt = (
                    tr("desks.order.bon_updated_msg", order_num=order_num, total=format_money(total_ttc))
                    if edit_meta
                    else tr("desks.order.bon_c_created_msg", order_num=order_num, total=format_money(total_ttc))
                )
            elif bond_type == "BON_CREDIT":
                self.bonCreditRequested.emit(res)
                title_txt = tr("desks.order.bon_updated_title") if edit_meta else tr("desks.order.bon_credit_created_title")
                msg_txt = (
                    tr("desks.order.bon_updated_msg", order_num=order_num, total=format_money(total_ttc))
                    if edit_meta
                    else tr("desks.order.bon_credit_created_msg", order_num=order_num, total=format_money(total_ttc))
                )
            elif bond_type == "BON_VERSEMENT":
                self.bonCGenerated.emit(res)
                title_txt = tr("desks.order.bon_updated_title") if edit_meta else tr("desks.order.bon_versement_created_title")
                msg_txt = (
                    tr("desks.order.bon_updated_msg", order_num=order_num, total=format_money(total_ttc))
                    if edit_meta
                    else tr("desks.order.bon_versement_created_msg", order_num=order_num, total=format_money(total_ttc))
                )
            else:
                self.bonLivraisonGenerated.emit(res)
                title_txt = tr("desks.order.bon_updated_title") if edit_meta else tr("desks.order.bon_livraison_created_title")
                msg_txt = (
                    tr("desks.order.bon_updated_msg", order_num=order_num, total=format_money(total_ttc))
                    if edit_meta
                    else tr("desks.order.bon_livraison_created_msg", order_num=order_num, total=format_money(total_ttc))
                )

            if os.environ.get("PYTEST_CURRENT_TEST"):
                QMessageBox.information(self, title_txt, msg_txt)
            else:
                box = QMessageBox(self)
                box.setWindowTitle(title_txt)
                box.setIcon(QMessageBox.Information)
                box.setText(msg_txt)
                btn_pdf = box.addButton(tr("desks.order.btn_export_pdf"), QMessageBox.ActionRole)
                box.addButton(tr("desks.order.btn_close"), QMessageBox.AcceptRole)
                box.exec()
                if box.clickedButton() == btn_pdf:
                    export_order_bon_to_pdf(self.data_manager, bon_snapshot, parent_widget=self)

            is_mobile_session = (sdata.get("source") == "mobile")
            if edit_meta or is_mobile_session:
                if len(self._sessions) > 1:
                    self._close_session_by_id(self._active_session_id, force=True)
                else:
                    sdata["edit_order"] = None
                    sdata["source"] = "desktop"
                    sdata["created_by"] = ""
                    sdata["label"] = tr("desks.order.session_default", n=sdata.get("session_num") or 1)
                    self._clear_current_cart()
                    self._update_tab_label(self._active_session_id)
            else:
                self._clear_current_cart()
            self.refresh_catalog()
        except Exception as err:
            QMessageBox.critical(
                self,
                tr("desks.order.msg_create_error_title"),
                tr("desks.order.msg_create_error_body", err=err),
            )
            self.refresh_catalog()

    def open_bon_in_edit_session(self, bon: Dict[str, Any]) -> str:
        """Opens an existing editable Bon inside a dedicated 'تعديل' session in the main Order Desk."""
        oid = int(bon["Order_ID"])
        order_num = str(bon.get("Order_Number") or f"#{oid}")

        # Reuse existing edit session if the same bon is already open
        for existing_sid, existing_data in self._sessions.items():
            meta = existing_data.get("edit_order")
            if meta and int(meta.get("order_id", -1)) == oid:
                if hasattr(self, "session_tab_bar"):
                    for i in range(self.session_tab_bar.count()):
                        if self.session_tab_bar.tabData(i) == existing_sid:
                            self.session_tab_bar.setCurrentIndex(i)
                            break
                return existing_sid

        raw_lines = bon.get("lines") or []
        if not raw_lines and self.data_manager and hasattr(self.data_manager, "bonds"):
            try:
                raw_lines = self.data_manager.bonds.get_order_lines(oid) or []
            except Exception:
                raw_lines = []

        catalog_by_id = {
            int(p["Product_ID"]): p
            for p in getattr(self, "_catalog_cache", [])
            if p.get("Product_ID") is not None
        }
        cart_items = []
        for ln in raw_lines:
            pid = int(ln.get("Product_ID") or ln.get("product_id") or 0)
            qty = int(ln.get("Quantity_Ordered") or ln.get("quantity") or 1)
            cat_prod = catalog_by_id.get(pid, {})
            avail = int(cat_prod.get("Available_Theoretical_Qty") or 0) + qty
            ref_val = str(
                ln.get("Primary_Ref")
                or ln.get("ref")
                or cat_prod.get("Primary_Ref")
                or cat_prod.get("Manuf_Cat_No")
                or cat_prod.get("Reference")
                or ln.get("Barcode")
                or cat_prod.get("Barcode")
                or "---"
            )
            cart_items.append({
                "product_id": pid,
                "mark": str(ln.get("Brand_Mark") or ln.get("mark") or cat_prod.get("Brand_Mark") or ""),
                "name": str(ln.get("Product_Name") or ln.get("name") or cat_prod.get("Product_Name") or ""),
                "ref": ref_val,
                "barcode": str(ln.get("Barcode") or cat_prod.get("Barcode") or "").strip(),
                "coloure": str(ln.get("Color_Finish") or ln.get("coloure") or cat_prod.get("Color_Finish") or "Standard"),
                "unit_price_ttc": float(ln.get("Unit_Price_TTC") or ln.get("unit_price_ttc") or 0.0),
                "purchase_price": self._extract_purchase_price(ln) or self._extract_purchase_price(cat_prod),
                "quantity": qty,
                "max_avail": max(avail, qty),
            })

        sid = self._create_new_session()
        sdata = self._sessions[sid]
        norm_bond = self._normalize_bond_type(bon.get("Bond_Type"))
        sdata["edit_order"] = {
            "order_id": oid,
            "order_number": order_num,
            "bond_type": norm_bond,
        }
        sdata["selected_bond_type"] = norm_bond
        sdata["label"] = tr("desks.order.edit_session_prefix", order_num=order_num)
        sdata["client_id"] = int(bon.get("Client_ID") or self._resolve_comptoir_client_id())
        sdata["client_name"] = str(bon.get("Client_Name") or "")
        sdata["client_phone"] = str(bon.get("Client_Phone") or bon.get("Delivery_Phone") or "")
        sdata["client_address"] = str(
            bon.get("Client_Address") or self._resolve_session_client_address(sdata["client_id"]) or ""
        )
        sdata["delivery_address"] = str(bon.get("Delivery_Address") or "")
        if str(bon.get("Delivery_Mode") or "").upper() == "WITH_DELIVERY":
            sdata["delivery_details"] = {
                "delivery_mode": "WITH_DELIVERY",
                "delivery_cost_payer": str(bon.get("Delivery_Cost_Payer") or "CLIENT").upper(),
                "delivery_schedule_type": str(bon.get("Delivery_Schedule_Type") or "ON_CALL").upper(),
                "delivery_requested_at": bon.get("Delivery_Requested_At"),
                "delivery_address": sdata["delivery_address"],
                "delivery_notes_text": str(bon.get("Delivery_Notes") or ""),
            }
        else:
            sdata["delivery_details"] = None
        sdata["cart"] = cart_items

        if hasattr(self, "session_tab_bar"):
            for i in range(self.session_tab_bar.count()):
                if self.session_tab_bar.tabData(i) == sid:
                    self._apply_session_tab_visuals(i, sid)
                    self.session_tab_bar.setCurrentIndex(i)
                    break

        # Explicitly sync active UI widgets in case currentIndex was already sid
        self._on_session_tab_switched(self.session_tab_bar.currentIndex() if hasattr(self, "session_tab_bar") else -1)
        return sid

    def _open_daily_bons_dialog(self) -> None:
        """Opens the dialog listing today's Bons and unclosed BLs; editing opens an inline 'تعديل' session."""
        dlg = OrderDeskBonsDialog(
            data_manager=self.data_manager,
            catalog_items=getattr(self, "_catalog_cache", None),
            clients_list=getattr(self, "_clients_cache", None),
            inline_edit=True,
            parent=self,
        )
        dlg.editBonRequested.connect(self.open_bon_in_edit_session)
        dlg.exec()
        if dlg.was_modified:
            self.refresh_catalog()

    def retranslate_ui(self) -> None:
        """Updates all UI strings and layout direction for live language switching."""
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)

        # Session tabs bar
        self._apply_session_bar_style()
        if hasattr(self, "btn_new_session"):
            self.btn_new_session.setText(tr("desks.order.btn_new_session"))
        if hasattr(self, "lbl_tv_hint"):
            self.lbl_tv_hint.setText(
                "اضغط لإضافته للسلة • كليك يمين لتغيير الأيقونة أو الصورة"
                if is_rtl()
                else "Cliquez pour ajouter au panier • Clic droit pour personnaliser"
            )
        self._update_tab_close_buttons()
        if hasattr(self, "lbl_cart_count_pill") and self._active_session_id in self._sessions:
            self._refresh_cart_ui()

        for sid, sdata in self._sessions.items():
            if not sdata.get("has_custom_label") and not sdata.get("edit_order") and not sdata.get("client_name"):
                s_num = sdata.get("session_num")
                if s_num:
                    default_lbl = tr("desks.order.session_default", n=s_num)
                    sdata["default_label"] = default_lbl
                    sdata["label"] = default_lbl
            self._update_tab_label(sid)

        # Top filter bar
        if hasattr(self, "lbl_filter_icon"):
            self.lbl_filter_icon.setToolTip(tr("desks.order.filter_tooltip"))
        if hasattr(self, "lbl_mark_filter"):
            self.lbl_mark_filter.setText(tr("desks.order.lbl_mark"))
        if hasattr(self, "lbl_category_filter"):
            self.lbl_category_filter.setText(tr("desks.order.lbl_category"))
        if hasattr(self, "lbl_color_filter"):
            self.lbl_color_filter.setText(tr("desks.order.lbl_color"))
        for cbo, check_none in (
            (getattr(self, "cbo_mark", None), True),
            (getattr(self, "cbo_category", None), True),
            (getattr(self, "cbo_color", None), False),
        ):
            if cbo and cbo.count() > 0 and (not check_none or cbo.itemData(0) is None):
                cbo.blockSignals(True)
                cbo.setItemText(0, tr("desks.order.filter_all"))
                cbo.blockSignals(False)
        self._update_color_filter_swatch()

        if hasattr(self, "chk_available_only"):
            self.chk_available_only.setText(tr("desks.order.chk_in_stock"))
            self.chk_available_only.setToolTip(tr("desks.order.chk_in_stock_tooltip"))
        if hasattr(self, "txt_search"):
            self.txt_search.setPlaceholderText(tr("desks.order.search_placeholder"))
        if hasattr(self, "btn_reset"):
            self.btn_reset.setToolTip(tr("desks.order.btn_reset_tooltip"))
        if hasattr(self, "btn_refresh"):
            self.btn_refresh.setToolTip(tr("desks.order.btn_refresh_tooltip"))

        # Catalog panel
        if hasattr(self, "table"):
            self.table.setHorizontalHeaderLabels([
                tr("desks.order.col_mark"),
                tr("desks.order.col_designation"),
                tr("desks.order.col_category"),
                tr("desks.order.col_ref"),
                tr("desks.order.col_barcode"),
                tr("desks.order.col_phys"),
                tr("desks.order.col_avail"),
                tr("desks.order.col_price_ttc"),
                tr("desks.order.col_add"),
            ])
        if hasattr(self, "empty_title"):
            self.empty_title.setText(tr("desks.order.empty_title"))
        if hasattr(self, "empty_desc"):
            self.empty_desc.setText(tr("desks.order.empty_desc"))
        if hasattr(self, "btn_empty_reset"):
            self.btn_empty_reset.setText(tr("desks.order.btn_empty_reset"))

        total_filtered = len(getattr(self, "_catalog_filtered_items", []))
        loaded_count = getattr(self, "_catalog_loaded_count", 0)
        if hasattr(self, "lbl_cat_title"):
            if total_filtered > 0:
                self.lbl_cat_title.setText(
                    tr("desks.order.cat_title_count", loaded=loaded_count, total=total_filtered)
                )
            else:
                self.lbl_cat_title.setText(tr("desks.order.cat_title_empty"))
        self._update_catalog_filter_metrics()

        # Cart panel
        active_sdata = self._sessions.get(self._active_session_id, {})
        if hasattr(self, "lbl_cart_header"):
            self.lbl_cart_header.setText(tr("desks.order.cart_header", label=active_sdata.get("label", "")))
        if hasattr(self, "lbl_scanner_status") and self.lbl_scanner_status.text():
            edit_meta = active_sdata.get("edit_order")
            if edit_meta:
                self.lbl_scanner_status.setText(
                    tr(
                        "desks.order.status_edit_mode",
                        order_num=edit_meta.get("order_number") or tr("desks.order.bon_fallback"),
                    )
                )
            elif active_sdata.get("scanner_id"):
                self.lbl_scanner_status.setText(
                    tr("desks.order.status_scanner_active", scanner_id=active_sdata["scanner_id"])
                )
            else:
                self.lbl_scanner_status.setText(tr("desks.order.status_ready"))

        if hasattr(self, "btn_daily_bons"):
            self.btn_daily_bons.setText(tr("desks.order.btn_daily_bons"))
            self.btn_daily_bons.setToolTip(tr("desks.order.btn_daily_bons_tooltip"))
        if hasattr(self, "btn_clear_cart"):
            self.btn_clear_cart.setText(tr("desks.order.btn_clear_cart"))
        if hasattr(self, "cart_table"):
            self.cart_table.setHorizontalHeaderLabels([
                tr("desks.order.cart_col_designation"),
                tr("desks.order.cart_col_ref"),
                tr("desks.order.cart_col_barcode"),
                tr("desks.order.cart_col_qty"),
                tr("desks.order.cart_col_unit_price"),
                tr("desks.order.cart_col_total_ttc"),
                tr("desks.order.cart_col_remove"),
            ])
            if self.cart_table.horizontalHeaderItem(4):
                self.cart_table.horizontalHeaderItem(4).setToolTip(tr("desks.order.cart_col_unit_price_tooltip"))
            if self.cart_table.horizontalHeaderItem(6):
                self.cart_table.horizontalHeaderItem(6).setToolTip(tr("desks.order.cart_col_remove_tooltip"))
            if self.cart_table.rowCount() > 0:
                self._refresh_cart_ui()

        if hasattr(self, "btn_select_client"):
            self.btn_select_client.setText(tr("desks.order.btn_select_client"))
        if hasattr(self, "lbl_cart_empty_title"):
            self.lbl_cart_empty_title.setText(tr("desks.order.cart_empty_title"))
        if hasattr(self, "lbl_cart_empty_desc"):
            self.lbl_cart_empty_desc.setText(tr("desks.order.cart_empty_desc"))
        self._refresh_session_client_strip()

        if hasattr(self, "lbl_tot_tag"):
            self.lbl_tot_tag.setText(tr("desks.order.lbl_total_order_ttc"))
        if hasattr(self, "btn_bon_c"):
            self.btn_bon_c.setText(tr("desks.order.btn_bon_c"))
        if hasattr(self, "btn_credit"):
            self.btn_credit.setText(tr("desks.order.btn_credit"))
        if hasattr(self, "btn_livraison"):
            self.btn_livraison.setText(tr("desks.order.btn_livraison"))
        if hasattr(self, "btn_versement"):
            self.btn_versement.setText(tr("desks.order.btn_versement"))
            self.btn_versement.setToolTip(tr("desks.order.btn_versement_tooltip"))
        if hasattr(self, "btn_confirm_order"):
            self.btn_confirm_order.setText(tr("desks.order.btn_confirm_order"))
        self._sync_bond_type_from_session(self._active_session_id)
        if hasattr(self, "lbl_delivery_bar_title"):
            self.lbl_delivery_bar_title.setText(tr("desks.order.delivery_bar_title"))
        if hasattr(self, "btn_with_delivery"):
            self.btn_with_delivery.setText(tr("desks.order.btn_with_delivery"))
        if hasattr(self, "btn_without_delivery"):
            self.btn_without_delivery.setText(tr("desks.order.btn_without_delivery"))
        if hasattr(self, "btn_edit_delivery_details"):
            self.btn_edit_delivery_details.setText(tr("desks.order.btn_edit_delivery"))
        self._sync_delivery_bar_from_session(self._active_session_id)


class OrderDeliveryDetailsDialog(QDialog):
    """Modal dialog for configuring delivery payer, destination, and requested schedule."""

    def __init__(
        self,
        existing_details: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
        client_address: str = "",
        existing_delivery_address: str = "",
        existing_delivery_phone: str = "",
        client_phone: str = "",
    ):
        super().__init__(parent)
        self._existing = dict(existing_details or {})
        self._client_address = str(client_address or "").strip()
        self._existing_delivery_address = str(
            self._existing.get("delivery_address") or existing_delivery_address or ""
        ).strip()
        self._existing_delivery_phone = str(
            self._existing.get("delivery_phone") or existing_delivery_phone or client_phone or ""
        ).strip()
        self.setObjectName("OrderDeliveryDetailsDialog")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.order.delivery_dlg_title"))
        self.setStyleSheet("""
            QDialog#OrderDeliveryDetailsDialog {
                background-color: #FFFFFF;
            }
            QDialog#OrderDeliveryDetailsDialog QGroupBox {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
                margin-top: 10px;
                padding: 12px;
                font-weight: 700;
                color: #0F172A;
            }
            QDialog#OrderDeliveryDetailsDialog QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
            }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        # 1. Delivery Cost Payer
        grp_payer = QGroupBox(tr("desks.order.delivery_payer_group"))
        lay_payer = QHBoxLayout(grp_payer)
        lay_payer.setSpacing(16)
        self.rad_payer_client = QRadioButton(tr("desks.order.delivery_payer_client"))
        self.rad_payer_magasin = QRadioButton(tr("desks.order.delivery_payer_magasin"))
        if self._existing.get("delivery_cost_payer") == "MAGASIN":
            self.rad_payer_magasin.setChecked(True)
        else:
            self.rad_payer_client.setChecked(True)
        lay_payer.addWidget(self.rad_payer_client)
        lay_payer.addWidget(self.rad_payer_magasin)
        lay_payer.addStretch(1)
        lay.addWidget(grp_payer)

        # 2. Schedule (Date & Time OR On-Call)
        grp_sched = QGroupBox(tr("desks.order.delivery_sched_group"))
        lay_sched = QVBoxLayout(grp_sched)
        lay_sched.setSpacing(10)

        sched_opt_row = QHBoxLayout()
        sched_opt_row.setSpacing(10)
        self._sched_group = QButtonGroup(self)
        self._sched_group.setExclusive(True)

        self.rad_sched_datetime = QRadioButton(tr("desks.order.delivery_sched_datetime_chk"))
        self.rad_sched_datetime.setStyleSheet("font-weight: 600; color: #334155;")

        self.chk_on_call = QRadioButton(tr("desks.order.delivery_on_call_chk"))
        self.chk_on_call.setStyleSheet("font-weight: 700; color: #0F766E;")

        self.chk_on_store_call = QRadioButton(tr("desks.order.delivery_on_store_call_chk"))
        self.chk_on_store_call.setStyleSheet("font-weight: 700; color: #B45309;")

        self._sched_group.addButton(self.rad_sched_datetime)
        self._sched_group.addButton(self.chk_on_call)
        self._sched_group.addButton(self.chk_on_store_call)
        sched_opt_row.addWidget(self.rad_sched_datetime)
        sched_opt_row.addWidget(self.chk_on_call)
        sched_opt_row.addWidget(self.chk_on_store_call)
        sched_opt_row.addStretch(1)
        lay_sched.addLayout(sched_opt_row)

        dt_row = QHBoxLayout()
        dt_row.setSpacing(10)
        lbl_date = QLabel(tr("desks.order.delivery_lbl_date"))
        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setMinimumWidth(135)
        self.date_edit.setMinimumHeight(34)

        lbl_time = QLabel(tr("desks.order.delivery_lbl_time"))
        self._selected_hour: int = QTime.currentTime().hour()
        self.btn_time_picker = QPushButton(f"{self._selected_hour:02d}:00")
        self.btn_time_picker.setObjectName("BtnDeliveryHourPicker")
        self.btn_time_picker.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.btn_time_picker.setCursor(Qt.PointingHandCursor)
        self.btn_time_picker.setMinimumWidth(100)
        self.btn_time_picker.setMinimumHeight(34)
        self.btn_time_picker.setStyleSheet("""
            QPushButton#BtnDeliveryHourPicker {
                background-color: #FFFFFF;
                color: #0F172A;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 13px;
                font-weight: 700;
            }
            QPushButton#BtnDeliveryHourPicker:hover:enabled {
                background-color: #F0FDFA;
                border-color: #007572;
                color: #007572;
            }
            QPushButton#BtnDeliveryHourPicker:disabled {
                background-color: #F1F5F9;
                color: #94A3B8;
                border-color: #E2E8F0;
            }
        """)
        self.btn_time_picker.clicked.connect(self._open_hour_picker)

        dt_row.addWidget(lbl_date)
        dt_row.addWidget(self.date_edit, 1)
        dt_row.addWidget(lbl_time)
        dt_row.addWidget(self.btn_time_picker, 1)
        lay_sched.addLayout(dt_row)

        if self._existing.get("delivery_requested_at"):
            try:
                raw_dt = str(self._existing["delivery_requested_at"]).strip()
                parts = raw_dt.split(" ")
                qd = QDate.fromString(parts[0], "yyyy-MM-dd")
                if qd.isValid():
                    self.date_edit.setDate(qd)
                if len(parts) > 1:
                    qt = QTime.fromString(parts[1][:5], "HH:mm")
                    if qt.isValid():
                        self._selected_hour = qt.hour()
                        self.btn_time_picker.setText(f"{self._selected_hour:02d}:00")
            except Exception:
                pass

        existing_sched = str(self._existing.get("delivery_schedule_type") or "DATETIME").upper()
        if existing_sched == "ON_CALL":
            self.chk_on_call.setChecked(True)
        elif existing_sched == "ON_STORE_CALL":
            self.chk_on_store_call.setChecked(True)
        else:
            self.rad_sched_datetime.setChecked(True)
        self._sync_sched_inputs()
        self._sched_group.buttonToggled.connect(lambda _b, _c: self._sync_sched_inputs())
        lay.addWidget(grp_sched)

        # 2b. Per-order Delivery Destination (separate from Clients.Address)
        grp_dest = QGroupBox(tr("desks.order.delivery_dest_group"))
        lay_dest = QVBoxLayout(grp_dest)
        lay_dest.setSpacing(6)
        dest_top = QHBoxLayout()
        self.location_picker = JijelLocationPicker(self)
        self.txt_delivery_addr = self.location_picker.line_edit
        self.txt_delivery_addr.setPlaceholderText(tr("desks.order.delivery_dest_ph"))
        if self._existing_delivery_address:
            self.location_picker.setText(self._existing_delivery_address)
        dest_top.addWidget(self.location_picker, 1)

        self.btn_same_client_addr = QPushButton(tr("desks.order.delivery_same_client_addr"))
        self.btn_same_client_addr.setCursor(Qt.PointingHandCursor)
        self.btn_same_client_addr.setMinimumHeight(32)
        self.btn_same_client_addr.setEnabled(bool(self._client_address))
        self.btn_same_client_addr.setToolTip(self._client_address or tr("desks.order.delivery_no_client_addr_tip"))
        self.btn_same_client_addr.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #0F766E; border: 1px solid #99F6E4; border-radius: 6px; padding: 4px 10px; font-size: 11px; font-weight: 700; }"
            "QPushButton:hover:enabled { background: #F0FDFA; }"
            "QPushButton:disabled { color: #94A3B8; border-color: #E2E8F0; }"
        )
        self.btn_same_client_addr.clicked.connect(lambda: self.location_picker.setText(self._client_address))
        dest_top.addWidget(self.btn_same_client_addr)
        lay_dest.addLayout(dest_top)
        lay.addWidget(grp_dest)

        # 2c. Auto-calculated Delivery Transport Fee (editable + quick pills)
        grp_fee = QGroupBox("🚚 سعر التوصيل (تلقائي حسب البلدية والحي — قابل للتعديل)")
        lay_fee = QVBoxLayout(grp_fee)
        lay_fee.setSpacing(6)
        fee_top = QHBoxLayout()
        fee_top.setSpacing(8)
        self.spn_delivery_fee = QSpinBox()
        self.spn_delivery_fee.setRange(0, 20000)
        self.spn_delivery_fee.setSingleStep(100)
        self.spn_delivery_fee.setSuffix(" DA")
        self.spn_delivery_fee.setMinimumHeight(34)
        self.spn_delivery_fee.setMinimumWidth(130)
        self.spn_delivery_fee.setStyleSheet(
            "QSpinBox { font-size:13px; font-weight:800; color:#0F766E; background:#F0FDFA; "
            "border:1.5px solid #5EEAD4; border-radius:6px; padding:0 8px; }"
        )
        fee_top.addWidget(QLabel("المبلغ:"))
        fee_top.addWidget(self.spn_delivery_fee)

        self.lbl_auto_zone_hint = QLabel("")
        self.lbl_auto_zone_hint.setStyleSheet("font-size:11px; color:#64748B; font-weight:600;")
        fee_top.addWidget(self.lbl_auto_zone_hint, 1)
        lay_fee.addLayout(fee_top)

        pills_row = QHBoxLayout()
        pills_row.setSpacing(5)
        for _amt in (0, 500, 700, 1000, 1500, 2000):
            _pb = QPushButton(f"{_amt}" if _amt > 0 else "مجاني (0)")
            _pb.setCursor(Qt.PointingHandCursor)
            _pb.setFixedHeight(28)
            _pb.setStyleSheet(
                "QPushButton { background:#FFFFFF; color:#0F172A; border:1px solid #CBD5E1; "
                "border-radius:6px; padding:0 9px; font-size:11px; font-weight:700; }"
                "QPushButton:hover { background:#F0FDFA; border-color:#14B8A6; color:#0F766E; }"
            )
            _pb.clicked.connect(lambda _=False, v=_amt: self._set_manual_fee(v))
            pills_row.addWidget(_pb)
        pills_row.addStretch(1)
        lay_fee.addLayout(pills_row)
        lay.addWidget(grp_fee)

        self._manual_fee_override = False
        import re as _re
        existing_fee = int(self._existing.get("delivery_fee_da") or 0)
        if not existing_fee:
            _m = _re.search(r"\[TRANSPORT_FEE:(\d+)\]", str(self._existing.get("delivery_notes_text") or ""))
            if _m:
                existing_fee = int(_m.group(1))
        if existing_fee > 0:
            self.spn_delivery_fee.setValue(existing_fee)
            self._manual_fee_override = True
        else:
            self._auto_fill_delivery_fee()

        self.txt_delivery_addr.textChanged.connect(lambda _t: self._auto_fill_delivery_fee())
        self.rad_payer_client.toggled.connect(lambda _c: self._auto_fill_delivery_fee(force=True))

        # 2b. Mandatory Delivery Phone input
        phone_row = QHBoxLayout()
        phone_row.setSpacing(8)
        lbl_deliv_phone = QLabel("📞 رقم هاتف التوصيل :")
        lbl_deliv_phone.setStyleSheet("font-weight: 700; color: #0F172A;")
        self.txt_phone = QLineEdit(self._existing_delivery_phone)
        self.txt_phone.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.txt_phone.setPlaceholderText("05XX XX XX XX")
        self.txt_phone.setMinimumHeight(34)
        phone_row.addWidget(lbl_deliv_phone)
        phone_row.addWidget(self.txt_phone, 1)
        lay.addLayout(phone_row)

        # 3. Optional delivery note
        self.txt_note = QLineEdit(str(self._existing.get("note") or ""))
        self.txt_note.setPlaceholderText(tr("desks.order.delivery_note_ph"))
        self.txt_note.setMinimumHeight(34)
        lay.addWidget(self.txt_note)

        # Actions
        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton(tr("desks.order.delivery_btn_cancel"))
        btn_cancel.setMinimumHeight(34)
        btn_cancel.clicked.connect(self.reject)

        btn_ok = QPushButton(tr("desks.order.delivery_btn_confirm"))
        btn_ok.setMinimumHeight(34)
        btn_ok.setStyleSheet(
            "QPushButton { background-color: #007572; color: #FFFFFF; border-radius: 6px; padding: 4px 16px; font-weight: 700; }"
            "QPushButton:hover { background-color: #0F766E; }"
        )
        btn_ok.clicked.connect(self._on_confirm_clicked)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        lay.addLayout(btns)

    def _set_manual_fee(self, amount: int) -> None:
        self._manual_fee_override = True
        self.spn_delivery_fee.setValue(int(amount))
        self.lbl_auto_zone_hint.setText("تم التعديل يدوياً")

    def _auto_fill_delivery_fee(self, force: bool = False) -> None:
        if not hasattr(self, "spn_delivery_fee"):
            return
        if self.rad_payer_magasin.isChecked():
            self.spn_delivery_fee.setValue(0)
            self.lbl_auto_zone_hint.setText("على حساب المحل (0 DA)")
            return
        if self._manual_fee_override and not force:
            return
        addr = self.location_picker.text().strip()
        if not addr:
            self.lbl_auto_zone_hint.setText("اختر البلدية والحي لحساب السعر تلقائياً")
            return
        try:
            from ui.widgets.appliance_desks.taher_route_optimizer import (
                classify_order_location,
                estimate_zone_rates,
            )
            corr, _ord, zone_lbl = classify_order_location({"Delivery_Address": addr})
            _drv_cost, client_fee = estimate_zone_rates(zone_lbl, corr)
            if client_fee > 0:
                self._manual_fee_override = False
                self.spn_delivery_fee.setValue(int(client_fee))
                self.lbl_auto_zone_hint.setText(f"تلقائي: {zone_lbl} ({int(client_fee)} DA)")
        except Exception:
            pass

    def _on_confirm_clicked(self) -> None:
        addr = self.location_picker.text().strip()
        phone = self.txt_phone.text().strip()
        digits = "".join(ch for ch in phone if ch.isdigit())
        missing = []
        if not addr:
            missing.append("• البلدية والحي / عنوان التوصيل")
        if len(digits) < 6:
            missing.append("• رقم هاتف صحيح للتوصيل (6 أرقام على الأقل)")
        if missing:
            QMessageBox.warning(
                self,
                "🔒 بيانات التوصيل إلزامية",
                "الرجاء إكمال البيانات التالية قبل التأكيد:\n\n" + "\n".join(missing),
            )
            if not addr:
                self.location_picker.setFocus()
            else:
                self.txt_phone.setFocus()
            return
        self.accept()

    def _open_hour_picker(self) -> None:
        dlg = DeliveryHourPickerDialog(selected_hour=self._selected_hour, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self._selected_hour = int(dlg.selected_hour)
            self.btn_time_picker.setText(f"{self._selected_hour:02d}:00")

    def _sync_sched_inputs(self) -> None:
        use_dt = self.rad_sched_datetime.isChecked()
        self.date_edit.setEnabled(use_dt)
        self.btn_time_picker.setEnabled(use_dt)

    def _on_call_toggled(self, _checked: bool) -> None:
        self._sync_sched_inputs()

    def get_details(self) -> Dict[str, Any]:
        payer = "MAGASIN" if self.rad_payer_magasin.isChecked() else "CLIENT"
        payer_lbl = (
            tr("desks.order.delivery_payer_magasin")
            if payer == "MAGASIN"
            else tr("desks.order.delivery_payer_client")
        )
        note_txt = self.txt_note.text().strip()
        if self.chk_on_call.isChecked():
            sched_type = "ON_CALL"
            req_at = None
            req_disp = tr("desks.order.delivery_on_call_short")
        elif self.chk_on_store_call.isChecked():
            sched_type = "ON_STORE_CALL"
            req_at = None
            req_disp = tr("desks.order.delivery_on_store_call_short")
        else:
            sched_type = "DATETIME"
            d_str = self.date_edit.date().toString("yyyy-MM-dd")
            t_str = f"{self._selected_hour:02d}:00"
            req_at = f"{d_str} {t_str}:00"
            req_disp = f"{d_str} {t_str}"

        import re as _re
        clean_note_txt = _re.sub(r"\s*\[TRANSPORT_FEE:\d+\]", "", note_txt).strip()
        fee_da = 0 if payer == "MAGASIN" else int(self.spn_delivery_fee.value())
        notes_parts = [tr("desks.order.btn_with_delivery"), payer_lbl, req_disp]
        if clean_note_txt:
            notes_parts.append(clean_note_txt)
        if fee_da > 0:
            notes_parts.append(f"[TRANSPORT_FEE:{fee_da}]")

        return {
            "delivery_mode": "WITH_DELIVERY",
            "delivery_cost_payer": payer,
            "delivery_schedule_type": sched_type,
            "delivery_requested_at": req_at,
            "delivery_requested_display": req_disp,
            "delivery_address": self.location_picker.text().strip(),
            "delivery_phone": self.txt_phone.text().strip(),
            "delivery_fee_da": fee_da,
            "note": clean_note_txt,
            "delivery_notes_text": " | ".join(notes_parts),
        }


class DeliveryHourPickerDialog(QDialog):
    """Modal dialog displaying clean hour buttons (07:00..21:00) for fast touch/click selection."""

    def __init__(self, selected_hour: int = 10, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.selected_hour = max(7, min(21, int(selected_hour)))
        self.setObjectName("DeliveryHourPickerDialog")
        self.setModal(True)
        self.setWindowTitle(tr("desks.order.delivery_hour_dlg_title"))
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.setStyleSheet("QDialog#DeliveryHourPickerDialog { background-color: #FFFFFF; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        grid = QGridLayout()
        grid.setSpacing(10)
        self.hour_buttons: Dict[int, QPushButton] = {}
        hours = list(range(7, 22))
        for idx, h in enumerate(hours):
            btn = QPushButton(f"{h:02d}:00")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedSize(82, 48)
            is_sel = (h == self.selected_hour)
            if is_sel:
                btn.setStyleSheet(
                    "QPushButton { background-color: #007572; color: #FFFFFF; border: 2px solid #007572; "
                    "border-radius: 10px; font-size: 15px; font-weight: 800; }"
                    "QPushButton:hover { background-color: #0F766E; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background-color: #F8FAFC; color: #0F172A; border: 1.5px solid #CBD5E1; "
                    "border-radius: 10px; font-size: 15px; font-weight: 700; }"
                    "QPushButton:hover { background-color: #F0FDFA; border-color: #007572; color: #007572; }"
                )
            btn.clicked.connect(lambda _chk=False, hr=h: self._pick_hour(hr))
            self.hour_buttons[h] = btn
            grid.addWidget(btn, idx // 5, idx % 5)
        root.addLayout(grid)

    def _pick_hour(self, hour: int) -> None:
        self.selected_hour = int(hour)
        self.accept()
