# -*- coding: utf-8 -*-
"""Interactive Bon Type and Daily Caisse indicator KPI cards."""

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ui.icons import get_duotone_icon
from ._constants import BON_TYPE_THEME, _fmt_money_rtl

class _BonTypeCard(QFrame):
    """Dedicated clickable visual card representing one Bon Type with live count, total & status."""

    selected = Signal(str)

    def __init__(self, bond_type: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.bond_type = bond_type
        self.theme = BON_TYPE_THEME[bond_type]
        self._active = False
        self.setObjectName(f"CaisseTypeCard_{bond_type}")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(8)

        self.icon_lbl = QLabel()
        self.icon_lbl.setPixmap(get_duotone_icon(self.theme["icon"], 18).pixmap(18, 18))
        top.addWidget(self.icon_lbl)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {self.theme['accent']};")
        top.addWidget(self.lbl_title, 1)

        self.lbl_count = QLabel("0")
        self.lbl_count.setObjectName("type_card_count")
        self.lbl_count.setStyleSheet(f"""
            QLabel#type_card_count {{
                background-color: {self.theme['pill_bg']};
                color: {self.theme['pill_fg']};
                border: 1px solid {self.theme['pill_bc']};
                border-radius: 10px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 800;
            }}
        """)
        top.addWidget(self.lbl_count)
        lay.addLayout(top)

        self.lbl_total = QLabel(_fmt_money_rtl(0.0, "DA"))
        self.lbl_total.setStyleSheet("font-size: 17px; font-weight: 800; color: #0F172A;")
        lay.addWidget(self.lbl_total)

        self.lbl_sub = QLabel("")
        self.lbl_sub.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748B;")
        lay.addWidget(self.lbl_sub)

        self.set_active(False)

    def set_active(self, active: bool) -> None:
        self._active = bool(active)
        obj = self.objectName()
        if self._active:
            self.setStyleSheet(f"""
                QFrame#{obj} {{
                    background-color: {self.theme['bg']};
                    border: 2px solid {self.theme['accent']};
                    border-radius: 10px;
                }}
                QFrame#{obj} QLabel {{ border: none; background: transparent; }}
            """)
        else:
            self.setStyleSheet(f"""
                QFrame#{obj} {{
                    background-color: #FFFFFF;
                    border: 1px solid #E2E8F0;
                    border-radius: 10px;
                }}
                QFrame#{obj}:hover {{
                    background-color: {self.theme['bg']};
                    border: 1.5px solid {self.theme['border']};
                }}
                QFrame#{obj} QLabel {{ border: none; background: transparent; }}
            """)

    def apply_alignment(self, rtl: bool) -> None:
        align = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter
        self.lbl_title.setAlignment(align)
        self.lbl_total.setAlignment(align)
        self.lbl_sub.setAlignment(align)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.selected.emit(self.bond_type)
        super().mousePressEvent(event)


class _CaisseIndicatorCard(QFrame):
    """Summary KPI card for Décharges or La Caisse inside the top card strip."""

    clicked = Signal()

    def __init__(
        self,
        obj_name: str,
        accent: str,
        bg: str,
        border: str,
        pill_bg: str,
        pill_fg: str,
        pill_bc: str,
        icon_name: str,
        clickable: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._accent = accent
        self._bg = bg
        self._border = border
        self._clickable = clickable
        self.setObjectName(obj_name)
        if clickable:
            self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(8)

        self.icon_lbl = QLabel()
        self.icon_lbl.setPixmap(get_duotone_icon(icon_name, 18).pixmap(18, 18))
        top.addWidget(self.icon_lbl)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet(f"font-size: 12px; font-weight: 800; color: {accent};")
        top.addWidget(self.lbl_title, 1)

        self.lbl_badge = QLabel("")
        self.lbl_badge.setObjectName(f"{obj_name}_badge")
        self.set_badge_style(pill_bg, pill_fg, pill_bc)
        top.addWidget(self.lbl_badge)
        lay.addLayout(top)

        self.lbl_total = QLabel(_fmt_money_rtl(0.0, "DA"))
        self.lbl_total.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {accent};")
        lay.addWidget(self.lbl_total)

        self.lbl_sub = QLabel("")
        self.lbl_sub.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748B;")
        lay.addWidget(self.lbl_sub)

        hover_css = (
            f"QFrame#{obj_name}:hover {{ border: 1.5px solid {accent}; }}"
            if clickable
            else ""
        )
        self.setStyleSheet(f"""
            QFrame#{obj_name} {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            {hover_css}
            QFrame#{obj_name} QLabel {{ border: none; background: transparent; }}
        """)

    def set_badge_style(self, pill_bg: str, pill_fg: str, pill_bc: str) -> None:
        bname = self.lbl_badge.objectName()
        self.lbl_badge.setStyleSheet(f"""
            QLabel#{bname} {{
                background-color: {pill_bg};
                color: {pill_fg};
                border: 1px solid {pill_bc};
                border-radius: 10px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 800;
            }}
        """)

    def apply_alignment(self, rtl: bool) -> None:
        align = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter
        self.lbl_title.setAlignment(align)
        self.lbl_total.setAlignment(align)
        self.lbl_sub.setAlignment(align)

    def mousePressEvent(self, event) -> None:
        if self._clickable and event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)
