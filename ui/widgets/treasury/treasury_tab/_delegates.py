# -*- coding: utf-8 -*-
"""Pill badge delegate for Treasury direction column."""

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate



class TreasuryDirectionDelegate(QStyledItemDelegate):
    """Pill badge delegate for Entrée / Sortie / Transfert direction column."""

    _STYLES = {
        "IN": (QColor("#DCFCE7"), QColor("#15803D")),
        "OUT": (QColor("#FEE2E2"), QColor("#B91C1C")),
        "TRANSFER": (QColor("#DBEAFE"), QColor("#1D4ED8")),
        "Entrée": (QColor("#DCFCE7"), QColor("#15803D")),
        "Sortie": (QColor("#FEE2E2"), QColor("#B91C1C")),
        "Transfert": (QColor("#DBEAFE"), QColor("#1D4ED8")),
    }

    def paint(self, painter: QPainter, option, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        dir_code = str(index.data(Qt.UserRole) or "").strip().upper()
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        if option.state & QStyle.State_Selected:
            bg = QColor("#E6F4F1")
        elif index.row() % 2 == 1:
            bg = QColor("#F8FAFC")
        else:
            bg = QColor("#FFFFFF")
        painter.fillRect(option.rect, bg)

        painter.setPen(QPen(QColor("#F1F5F9"), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        if text:
            font = QFont(option.font)
            font.setPointSize(9)
            font.setBold(True)
            painter.setFont(font)
            fm = QFontMetrics(font)

            if dir_code in ("TRANSFER", "IN", "OUT"):
                key = dir_code
            else:
                key = "Transfert" if "Transfert" in text else ("Entrée" if "Entrée" in text else "Sortie")
            fill_col, text_col = self._STYLES.get(key, (QColor("#F1F5F9"), QColor("#475569")))
            pill_w = min(option.rect.width() - 10, fm.horizontalAdvance(text) + 18)
            pill_h = 22
            pill_x = option.rect.x() + (option.rect.width() - pill_w) // 2
            pill_y = option.rect.y() + (option.rect.height() - pill_h) // 2
            pill_rect = QRect(pill_x, pill_y, pill_w, pill_h)

            painter.setPen(Qt.NoPen)
            painter.setBrush(fill_col)
            painter.drawRoundedRect(pill_rect, 11, 11)

            painter.setPen(text_col)
            painter.drawText(pill_rect, Qt.AlignCenter, text)

        painter.restore()
