# -*- coding: utf-8 -*-
"""Bon type constants and table badge delegates for BonPaymentsWorkspaceWidget."""

from typing import Dict

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyledItemDelegate, QStyle


BON_TYPE_CODES: Dict[str, str] = {
    "BON_C": "PC",
    "BON_LIVRAISON": "PL",
    "BON_VERSEMENT": "V",
    "BON_CREDIT": "CR",
}

BON_TYPE_ORDER_ALL = ("BON_C", "BON_LIVRAISON", "BON_VERSEMENT", "BON_CREDIT")

BON_TYPE_PILL_COLORS: Dict[str, tuple] = {
    "BON_C": ("#DCFCE7", "#15803D", "#86EFAC", "#0F766E"),
    "BON_LIVRAISON": ("#E0F2FE", "#0369A1", "#BAE6FD", "#0284C7"),
    "BON_VERSEMENT": ("#EEF2FF", "#4338CA", "#C7D2FE", "#4F46E5"),
    "BON_CREDIT": ("#FEF3C7", "#B45309", "#FDE68A", "#B45309"),
}


class BonNumberBadgeDelegate(QStyledItemDelegate):
    """Draws crisp, perfectly centered N° Bon pills colored by the bon's payment status."""

    _STATUS_COLORS = {
        "PAID": (QColor("#ECFDF5"), QColor("#047857"), QColor("#10B981")),
        "PARTIAL": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "UNPAID": (QColor("#FEF2F2"), QColor("#B91C1C"), QColor("#EF4444")),
        "SURPLUS": (QColor("#EFF6FF"), QColor("#1D4ED8"), QColor("#3B82F6")),
    }

    def _font(self, option) -> QFont:
        f = QFont("Consolas")
        f.setStyleHint(QFont.Monospace)
        f.setPointSize(10)
        f.setBold(True)
        return f

    def sizeHint(self, option, index) -> QSize:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        fm = QFontMetrics(self._font(option))
        return QSize(max(108, fm.horizontalAdvance(text) + 32), 44)

    def paint(self, painter: QPainter, option, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        state = str(index.data(Qt.UserRole + 2) or "").strip().upper()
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

        if text:
            font = self._font(option)
            painter.setFont(font)
            fm = QFontMetrics(font)
            fill_c, text_c, border_c = self._STATUS_COLORS.get(
                state, (QColor("#F1F5F9"), QColor("#0F172A"), QColor("#CBD5E1"))
            )
            pill_w = min(option.rect.width() - 8, max(72, fm.horizontalAdvance(text) + 22))
            pill_h = 26
            pill_rect = QRect(
                option.rect.x() + (option.rect.width() - pill_w) // 2,
                option.rect.y() + (option.rect.height() - pill_h) // 2,
                pill_w,
                pill_h,
            )
            painter.setPen(QPen(border_c, 1.2))
            painter.setBrush(fill_c)
            painter.drawRoundedRect(pill_rect, 7, 7)
            painter.setPen(text_c)
            painter.drawText(pill_rect, Qt.AlignCenter, text)
        painter.restore()


class BonTypeBadgeDelegate(QStyledItemDelegate):
    """Draws compact colored PC / PL / V / CR type pills."""

    def paint(self, painter: QPainter, option, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        btype = str(index.data(Qt.UserRole) or "").strip().upper()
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
            font.setPointSize(10)
            font.setBold(True)
            painter.setFont(font)
            fm = QFontMetrics(font)
            fill_hex, fg_hex, bc_hex, _ = BON_TYPE_PILL_COLORS.get(
                btype, ("#F1F5F9", "#475569", "#CBD5E1", "#475569")
            )
            pill_w = min(option.rect.width() - 8, max(44, fm.horizontalAdvance(text) + 22))
            pill_h = 26
            pill_rect = QRect(
                option.rect.x() + (option.rect.width() - pill_w) // 2,
                option.rect.y() + (option.rect.height() - pill_h) // 2,
                pill_w,
                pill_h,
            )
            painter.setPen(QPen(QColor(bc_hex), 1.2))
            painter.setBrush(QColor(fill_hex))
            painter.drawRoundedRect(pill_rect, 13, 13)
            painter.setPen(QColor(fg_hex))
            painter.drawText(pill_rect, Qt.AlignCenter, text)
        painter.restore()


class BonStockDeliveryDelegate(QStyledItemDelegate):
    """Draws modern colored Stock / Livraison pill badges (+ optional transporter name)."""

    _STYLES = {
        "DISPATCHED": (QColor("#ECFDF5"), QColor("#047857"), QColor("#10B981")),
        "PARTIAL": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "PENDING": (QColor("#EFF6FF"), QColor("#0369A1"), QColor("#38BDF8")),
    }

    def _pill_font(self, option) -> QFont:
        f = QFont(option.font)
        f.setPointSize(9)
        f.setBold(True)
        return f

    def _driver_font(self, option) -> QFont:
        f = QFont(option.font)
        f.setPointSize(9)
        f.setBold(True)
        return f

    def sizeHint(self, option, index) -> QSize:
        sk_lbl = str(index.data(Qt.UserRole + 1) or index.data(Qt.DisplayRole) or "").strip()
        t_name = str(index.data(Qt.UserRole + 2) or "").strip()
        fm_pill = QFontMetrics(self._pill_font(option))
        fm_drv = QFontMetrics(self._driver_font(option))
        pill_w = max(108, fm_pill.horizontalAdvance(sk_lbl) + 34) if sk_lbl else 108
        drv_w = (fm_drv.horizontalAdvance(t_name) + 28) if t_name else 0
        return QSize(max(138, max(pill_w, drv_w) + 18), 50)

    def paint(self, painter: QPainter, option, index) -> None:
        sk = str(index.data(Qt.UserRole) or "").strip().upper()
        sk_lbl = str(index.data(Qt.UserRole + 1) or index.data(Qt.DisplayRole) or "").strip()
        t_name = str(index.data(Qt.UserRole + 2) or "").strip()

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

        if sk_lbl:
            font = self._pill_font(option)
            painter.setFont(font)
            fm = QFontMetrics(font)
            fill_c, text_c, border_c = self._STYLES.get(
                sk, (QColor("#F1F5F9"), QColor("#475569"), QColor("#CBD5E1"))
            )
            dot_d = 6
            dot_gap = 6
            pill_w = min(
                option.rect.width() - 16,
                max(108, fm.horizontalAdvance(sk_lbl) + dot_d + dot_gap + 22),
            )
            pill_h = 22 if t_name else 24
            pill_x = option.rect.x() + (option.rect.width() - pill_w) // 2
            if t_name:
                pill_y = option.rect.y() + max(4, (option.rect.height() - (pill_h + 18)) // 2)
            else:
                pill_y = option.rect.y() + (option.rect.height() - pill_h) // 2
            pill_rect = QRect(pill_x, pill_y, pill_w, pill_h)

            painter.setPen(QPen(border_c, 1.2))
            painter.setBrush(fill_c)
            painter.drawRoundedRect(pill_rect, pill_h // 2, pill_h // 2)

            content_w = dot_d + dot_gap + fm.horizontalAdvance(sk_lbl)
            dot_x = pill_rect.x() + max(8, (pill_rect.width() - content_w) // 2)
            dot_y = pill_rect.center().y() - dot_d // 2
            painter.setPen(Qt.NoPen)
            painter.setBrush(border_c)
            painter.drawEllipse(dot_x, dot_y, dot_d, dot_d)

            painter.setPen(text_c)
            lbl_rect = QRect(
                dot_x + dot_d + dot_gap,
                pill_rect.y(),
                max(20, pill_rect.right() - (dot_x + dot_d + dot_gap) - 6),
                pill_rect.height(),
            )
            painter.drawText(lbl_rect, Qt.AlignLeft | Qt.AlignVCenter, sk_lbl)

            if t_name:
                t_font = self._driver_font(option)
                painter.setFont(t_font)
                t_fm = QFontMetrics(t_font)
                avail_w = max(40, option.rect.width() - 16)
                elided_name = t_fm.elidedText(t_name, Qt.ElideRight, avail_w)
                painter.setPen(QColor("#334155"))
                t_rect = QRect(
                    option.rect.x() + 8,
                    pill_rect.bottom() + 2,
                    avail_w,
                    max(16, option.rect.bottom() - pill_rect.bottom() - 4),
                )
                painter.drawText(t_rect, Qt.AlignCenter, elided_name)
        painter.restore()


class BonStatusBadgeDelegate(QStyledItemDelegate):
    """Content-fitted status indicator preserving row selection and hairline dividers."""

    _PILL_STYLES = {
        "PAID": (QColor("#ECFDF5"), QColor("#047857"), QColor("#10B981")),
        "PARTIAL": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "UNPAID": (QColor("#FEF2F2"), QColor("#B91C1C"), QColor("#EF4444")),
        "SURPLUS": (QColor("#EFF6FF"), QColor("#1D4ED8"), QColor("#3B82F6")),
        "CANCELLED": (QColor("#F1F5F9"), QColor("#475569"), QColor("#CBD5E1")),
        "Soldé": (QColor("#ECFDF5"), QColor("#047857"), QColor("#10B981")),
        "Partiel": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "Non payé": (QColor("#FEF2F2"), QColor("#B91C1C"), QColor("#EF4444")),
    }

    def sizeHint(self, option, index) -> QSize:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        font = QFont(option.font)
        font.setPointSize(10)
        font.setBold(True)
        fm = QFontMetrics(font)
        return QSize(max(96, fm.horizontalAdvance(text) + 32), 44)

    def paint(self, painter: QPainter, option, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        state = str(index.data(Qt.UserRole) or "").strip().upper()
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        if option.state & QStyle.State_Selected:
            bg = QColor("#E6F4F1")
        elif index.row() % 2 == 1:
            bg = QColor("#F8FAFC")
        else:
            bg = QColor("#FFFFFF")
        painter.fillRect(option.rect, bg)

        # Preserve row bottom hairline divider
        painter.setPen(QPen(QColor("#F1F5F9"), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        if text:
            font = QFont(option.font)
            font.setPointSize(10)
            font.setBold(True)
            painter.setFont(font)
            fm = QFontMetrics(font)

            fill_col, text_col, border_col = self._PILL_STYLES.get(
                state,
                self._PILL_STYLES.get(text, (QColor("#F1F5F9"), QColor("#475569"), QColor("#CBD5E1"))),
            )
            pill_w = min(option.rect.width() - 8, max(72, fm.horizontalAdvance(text) + 24))
            pill_h = 26
            pill_x = option.rect.x() + (option.rect.width() - pill_w) // 2
            pill_y = option.rect.y() + (option.rect.height() - pill_h) // 2
            pill_rect = QRect(pill_x, pill_y, pill_w, pill_h)

            painter.setPen(QPen(border_col, 1.2))
            painter.setBrush(fill_col)
            painter.drawRoundedRect(pill_rect, 13, 13)

            painter.setPen(text_col)
            painter.drawText(pill_rect, Qt.AlignCenter, text)

        painter.restore()
