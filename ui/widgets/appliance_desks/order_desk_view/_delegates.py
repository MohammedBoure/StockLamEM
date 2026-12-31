# -*- coding: utf-8 -*-
"""Custom Qt item delegates for Order Desk catalog and cart tables."""

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem, QStyledItemDelegate

from i18n import is_rtl


class _OrderCellTextDelegate(QStyledItemDelegate):
    """Paints full-bleed row backgrounds/selection while giving text cells horizontal breathing room."""

    _H_PAD = 5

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
