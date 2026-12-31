# -*- coding: utf-8 -*-
"""Reusable cell and badge widgets for the Order Desk catalog and cart tables."""

import math
from typing import Any, Callable, Dict, Optional

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QWidget

from i18n import tr
from ui.formatting import format_money
from ui.icons import get_trash_icon

from ._constants import get_color_hex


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
        self.btn_delete.setFixedSize(30, 28)
        self.btn_delete.setCursor(Qt.PointingHandCursor)
        self.btn_delete.setIcon(get_trash_icon(15))
        self.btn_delete.setIconSize(QSize(15, 15))
        self.btn_delete.setToolTip(tr("desks.order.remove_cart_item_tooltip"))
        self.btn_delete.setStyleSheet("""
            QPushButton#BtnCartRemove {
                background-color: #FFFFFF;
                color: #DC2626;
                border: 1px solid #FCA5A5;
                border-radius: 5px;
                padding: 0px;
                min-width: 30px;
                max-width: 30px;
                min-height: 28px;
                max-height: 28px;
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
        layout.setSpacing(2)
        layout.setAlignment(Qt.AlignCenter)

        self.btn_minus = QPushButton("−")
        self.btn_minus.setObjectName("BtnCartQtyMinus")
        self.btn_minus.setFixedSize(26, 26)
        self.btn_minus.setCursor(Qt.PointingHandCursor)
        self.btn_minus.setToolTip(tr("desks.order.qty_minus_tooltip"))
        self.btn_minus.setStyleSheet("""
            QPushButton#BtnCartQtyMinus {
                background-color: #FFFFFF;
                color: #334155;
                font-weight: 700;
                font-size: 15px;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 0px;
                min-width: 26px;
                max-width: 26px;
                min-height: 26px;
                max-height: 26px;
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
        self.lbl_qty.setFixedWidth(20)
        self.lbl_qty.setAlignment(Qt.AlignCenter)
        self.lbl_qty.setStyleSheet(
            "font-size: 12px; font-weight: 700; color: #0F172A; background: transparent; border: none;"
        )
        layout.addWidget(self.lbl_qty)

        self.btn_plus = QPushButton("+")
        self.btn_plus.setObjectName("BtnCartQtyPlus")
        self.btn_plus.setFixedSize(26, 26)
        self.btn_plus.setCursor(Qt.PointingHandCursor)
        self.btn_plus.setToolTip(tr("desks.order.qty_plus_tooltip"))
        self.btn_plus.setStyleSheet("""
            QPushButton#BtnCartQtyPlus {
                background-color: #F0FDFA;
                color: #007572;
                font-weight: 700;
                font-size: 15px;
                border: 1px solid #99F6E4;
                border-radius: 5px;
                padding: 0px;
                min-width: 26px;
                max-width: 26px;
                min-height: 26px;
                max-height: 26px;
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
            padding: 2px 4px;
            margin: 0px;
            min-height: 28px;
            max-height: 30px;
            font-size: 11.5px;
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
            padding: 2px 4px;
            margin: 0px;
            min-height: 28px;
            max-height: 30px;
            font-size: 11.5px;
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
