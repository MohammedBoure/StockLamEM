# -*- coding: utf-8 -*-
"""Custom Qt item delegates for CaisseRecentBonsHub tables."""

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from i18n import is_rtl
from ._constants import BON_TYPE_THEME

class _RecentTextDelegate(QStyledItemDelegate):
    """Draws full-bleed row backgrounds/selection while padding text cells horizontally."""

    _H_PAD = 10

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
        return QSize(sh.width() + self._H_PAD * 2, max(sh.height(), 40))


class _RecentBadgeDelegate(QStyledItemDelegate):
    """Content-fitted type & status badge delegate preserving row selection and hairline dividers."""

    _QUIET_DOT = {
        "COMPLETED": (QColor("#16A34A"), QColor("#15803D")),
    }

    _STATUS_PILLS = {
        "CONFIRMED_PENDING_PAYMENT": (QColor("#FEF3C7"), QColor("#92400E"), QColor("#F59E0B")),
        "DISPATCHED_PENDING_COD": (QColor("#EDE9FE"), QColor("#5B21B6"), QColor("#8B5CF6")),
        "PARTIALLY_DISPATCHED": (QColor("#FFEDD5"), QColor("#9A3412"), QColor("#F97316")),
        "PAID_PENDING_DISPATCH": (QColor("#DCFCE7"), QColor("#065F46"), QColor("#10B981")),
        "APPROVED_CREDIT_PENDING_DISPATCH": (QColor("#FEF3C7"), QColor("#92400E"), QColor("#F59E0B")),
        "APPROVED_LIVRAISON_PENDING_DISPATCH": (QColor("#DBEAFE"), QColor("#1E3A8A"), QColor("#3B82F6")),
        "VERSEMENT_PC": (QColor("#DCFCE7"), QColor("#15803D"), QColor("#10B981")),
        "PAY_PAID": (QColor("#ECFDF5"), QColor("#047857"), QColor("#10B981")),
        "PAY_SURPLUS": (QColor("#EFF6FF"), QColor("#1D4ED8"), QColor("#3B82F6")),
        "PAY_PARTIAL": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "PAY_UNPAID": (QColor("#FEF2F2"), QColor("#B91C1C"), QColor("#EF4444")),
        "STOCK_DELIVERED": (QColor("#ECFDF5"), QColor("#065F46"), QColor("#10B981")),
        "STOCK_IN_DELIVERY": (QColor("#EFF6FF"), QColor("#1D4ED8"), QColor("#3B82F6")),
        "STOCK_DISPATCHED": (QColor("#F0FDFA"), QColor("#0F766E"), QColor("#14B8A6")),
        "STOCK_URGENT": (QColor("#FEF2F2"), QColor("#B91C1C"), QColor("#EF4444")),
        "STOCK_READY_CALLED": (QColor("#ECFDF5"), QColor("#065F46"), QColor("#10B981")),
        "STOCK_WAIT_CALL": (QColor("#FFFBEB"), QColor("#B45309"), QColor("#F59E0B")),
        "STOCK_PARTIAL": (QColor("#FFF7ED"), QColor("#C2410C"), QColor("#F97316")),
        "STOCK_PENDING": (QColor("#EFF6FF"), QColor("#1E40AF"), QColor("#3B82F6")),
        "STOCK_RETURN_PARTIAL": (QColor("#FEF3C7"), QColor("#92400E"), QColor("#D97706")),
        "STOCK_RETURN_TOTAL": (QColor("#FEE2E2"), QColor("#991B1B"), QColor("#DC2626")),
    }

    def _font(self, option: QStyleOptionViewItem) -> QFont:
        f = QFont(option.font)
        f.setPointSize(10)
        f.setBold(True)
        return f

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        txt = str(index.data(Qt.DisplayRole) or "").strip()
        fm = QFontMetrics(self._font(option))
        return QSize(max(fm.horizontalAdvance(txt) + 38, 108), 46)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        code = str(index.data(Qt.UserRole + 1) or "").strip().upper()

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

            if code in self._QUIET_DOT:
                dot_c, txt_c = self._QUIET_DOT[code]
                dot_d, gap = 7, 6
                txt_w = fm.horizontalAdvance(text)
                content_w = dot_d + gap + txt_w
                sx = option.rect.x() + max(6, (option.rect.width() - content_w) // 2)
                cy = option.rect.center().y()
                if is_rtl():
                    painter.setPen(txt_c)
                    painter.drawText(QRect(sx, option.rect.y(), txt_w + 2, option.rect.height()), Qt.AlignCenter, text)
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(dot_c)
                    painter.drawEllipse(sx + txt_w + gap, cy - dot_d // 2, dot_d, dot_d)
                else:
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(dot_c)
                    painter.drawEllipse(sx, cy - dot_d // 2, dot_d, dot_d)
                    painter.setPen(txt_c)
                    painter.drawText(QRect(sx + dot_d + gap, option.rect.y(), txt_w + 4, option.rect.height()), Qt.AlignLeft | Qt.AlignVCenter, text)
            else:
                if code in BON_TYPE_THEME:
                    t = BON_TYPE_THEME[code]
                    bg, fg, bc = QColor(t["pill_bg"]), QColor(t["pill_fg"]), QColor(t["pill_bc"])
                else:
                    bg, fg, bc = self._STATUS_PILLS.get(
                        code,
                        (QColor("#F1F5F9"), QColor("#475569"), QColor("#CBD5E1")),
                    )
                pill_w = min(max(44, option.rect.width() - 12), fm.horizontalAdvance(text) + 20)
                pill_h = 24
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
                painter.drawText(pill_rect, Qt.AlignCenter, fm.elidedText(text, Qt.ElideRight, max(0, pill_w - 10)))

        painter.restore()
