# -*- coding: utf-8 -*-
"""Formatting helpers and custom item delegates for ClientActivityWorkspace."""

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from i18n import is_rtl
from ui.formatting import format_money


def _fmt_money_rtl_safe(amount: float, currency: str) -> str:
    """Format currency string keeping sign attached to digits in RTL while preserving Arabic order."""
    formatted = format_money(amount)
    if is_rtl():
        return f"\u200f\u2066{formatted}\u2069 {currency}"
    return f"{formatted} {currency}"


def _fmt_qty(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


class _ActivityTextDelegate(QStyledItemDelegate):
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
                fg_data = index.data(Qt.ForegroundRole)
                if isinstance(fg_data, QBrush):
                    pen_color = fg_data.color()
                elif isinstance(fg_data, QColor):
                    pen_color = fg_data
                else:
                    pen_color = opt.palette.color(QPalette.Text)
            painter.setPen(pen_color)
            elided = opt.fontMetrics.elidedText(opt.text, opt.textElideMode, max(0, text_rect.width()))
            painter.drawText(text_rect, int(opt.displayAlignment), elided)
            painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        sh = super().sizeHint(option, index)
        return QSize(sh.width() + self._H_PAD * 2, max(sh.height(), 36))


class _ActivityBadgeDelegate(QStyledItemDelegate):
    """Content-fitted status & type indicator delegate preserving selection and dividers.

    Healthy/completed states render calmly with a 7px semantic dot + crisp text;
    active, partial, warning, cancelled, and type tags render as soft tinted pills.
    """

    _QUIET_DOT_STATES = {
        "PAID": (QColor("#16A34A"), QColor("#15803D")),
        "COMPLETED": (QColor("#16A34A"), QColor("#15803D")),
    }

    _PILL_STYLES = {
        # Payment statuses
        "PARTIAL": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "UNPAID": (QColor("#FEE2E2"), QColor("#B91C1C"), QColor("#FECACA")),
        "CANCELLED": (QColor("#F1F5F9"), QColor("#64748B"), QColor("#CBD5E1")),
        "WALLET_CREDIT": (QColor("#CCFBF1"), QColor("#0F766E"), QColor("#99F6E4")),
        "REFUND": (QColor("#F3E8FF"), QColor("#7E22CE"), QColor("#E9D5FF")),
        # Workflow statuses (active / current)
        "CONFIRMED_PENDING_PAYMENT": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "PAID_PENDING_DISPATCH": (QColor("#E0F2FE"), QColor("#0369A1"), QColor("#BAE6FD")),
        "APPROVED_CREDIT_PENDING_DISPATCH": (QColor("#E0F2FE"), QColor("#0369A1"), QColor("#BAE6FD")),
        "APPROVED_LIVRAISON_PENDING_DISPATCH": (QColor("#E0F2FE"), QColor("#0369A1"), QColor("#BAE6FD")),
        "PARTIALLY_DISPATCHED": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "DISPATCHED_PENDING_COD": (QColor("#FFEDD5"), QColor("#C2410C"), QColor("#FED7AA")),
        "PARTIAL_PAYMENT": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "COMPLETED_OPEN": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        # Bon types
        "BON_C": (QColor("#DCFCE7"), QColor("#15803D"), QColor("#BBF7D0")),
        "BON_CREDIT": (QColor("#FEF3C7"), QColor("#B45309"), QColor("#FDE68A")),
        "BON_LIVRAISON": (QColor("#CCFBF1"), QColor("#0F766E"), QColor("#99F6E4")),
        "BON_VERSEMENT": (QColor("#E0F2FE"), QColor("#0369A1"), QColor("#BAE6FD")),
        "INVOICE_WHOLESALE": (QColor("#EDE9FE"), QColor("#6D28D9"), QColor("#DDD6FE")),
        "INVOICE_POS": (QColor("#F1F5F9"), QColor("#334155"), QColor("#CBD5E1")),
    }

    def _badge_font(self, option: QStyleOptionViewItem) -> QFont:
        font = QFont(option.font)
        font.setPointSize(9)
        font.setBold(True)
        return font

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        fm = QFontMetrics(self._badge_font(option))
        width = fm.horizontalAdvance(text) + 34
        return QSize(max(width, 84), 40)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        text = str(index.data(Qt.DisplayRole) or "").strip()
        code = str(index.data(Qt.UserRole + 1) or "").strip().upper()

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        if option.state & QStyle.State_Selected:
            bg = QColor("#E6F4F1")
        elif index.row() % 2 == 1:
            bg = QColor("#F8FAFC")
        else:
            bg = QColor("#FFFFFF")
        painter.fillRect(option.rect, bg)

        # Preserve row hairline divider
        painter.setPen(QPen(QColor("#F1F5F9"), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        if text:
            font = self._badge_font(option)
            painter.setFont(font)
            fm = QFontMetrics(font)

            if code in self._QUIET_DOT_STATES:
                dot_col, txt_col = self._QUIET_DOT_STATES[code]
                dot_d = 7
                gap = 6
                txt_w = fm.horizontalAdvance(text)
                content_w = dot_d + gap + txt_w
                start_x = option.rect.x() + max(6, (option.rect.width() - content_w) // 2)
                cy = option.rect.center().y()

                if is_rtl():
                    # Text on left, dot on right in RTL reading flow
                    text_rect = QRect(start_x, option.rect.y(), txt_w + 2, option.rect.height())
                    painter.setPen(txt_col)
                    painter.drawText(text_rect, Qt.AlignCenter, text)
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(dot_col)
                    painter.drawEllipse(start_x + txt_w + gap, cy - dot_d // 2, dot_d, dot_d)
                else:
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(dot_col)
                    painter.drawEllipse(start_x, cy - dot_d // 2, dot_d, dot_d)
                    painter.setPen(txt_col)
                    text_rect = QRect(start_x + dot_d + gap, option.rect.y(), txt_w + 4, option.rect.height())
                    painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, text)
            else:
                fill_col, txt_col, border_col = self._PILL_STYLES.get(
                    code,
                    (QColor("#F1F5F9"), QColor("#475569"), QColor("#CBD5E1")),
                )
                pill_w = min(max(44, option.rect.width() - 12), fm.horizontalAdvance(text) + 20)
                pill_h = 24
                pill_x = option.rect.x() + (option.rect.width() - pill_w) // 2
                pill_y = option.rect.y() + (option.rect.height() - pill_h) // 2
                pill_rect = QRect(pill_x, pill_y, pill_w, pill_h)

                painter.setPen(QPen(border_col, 1))
                painter.setBrush(fill_col)
                painter.drawRoundedRect(pill_rect, 11, 11)

                painter.setPen(txt_col)
                elided = fm.elidedText(text, Qt.ElideRight, max(0, pill_w - 10))
                painter.drawText(pill_rect, Qt.AlignCenter, elided)

        painter.restore()
