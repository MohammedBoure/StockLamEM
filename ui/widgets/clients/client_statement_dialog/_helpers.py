# -*- coding: utf-8 -*-
"""Statement label formatting and table cell delegate helpers."""

from typing import Any
from PySide6.QtWidgets import QApplication, QStyledItemDelegate, QStyleOptionViewItem, QStyle
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QBrush, QIcon, QPalette
from ui.widgets.settings.pdf.pdf_document_service import doc_tr


def _format_statement_op_label(raw_type: Any, doc_lang: str) -> str:
    """Normalize and localize statement operation labels (PC, CR, PL, Versement) into doc_lang."""
    txt = str(raw_type or "").strip()
    is_ar = doc_lang == "ar"
    low = txt.lower()
    if "bon comptant" in low or "paiement complet" in low:
        return doc_tr("pdf_docs.bon_c", doc_lang)
    if "bon crédit" in low or "paiement à crédit" in low:
        return doc_tr("pdf_docs.bon_credit", doc_lang)
    if "bon de livraison" in low or "paiement à la livraison" in low:
        return doc_tr("pdf_docs.bon_livraison", doc_lang)
    if "versement" in low:
        return doc_tr("pdf_docs.bon_versement", doc_lang)
    if is_ar:
        if "règlement caisse" in low or "paiement caisse" in low:
            return doc_tr("clients.statement.op_cash_collection", doc_lang)
        if low.startswith("règlement"):
            return txt.replace("Règlement", doc_tr("clients.statement.op_settlement", doc_lang), 1)
    return txt


class _StatementCellDelegate(QStyledItemDelegate):
    """Paints full-bleed row backgrounds/selection while giving text cells crisp
    horizontal padding so QTableWidget::item can keep padding: 0px without clipping
    embedded cellWidgets (status badges & action buttons)."""

    _H_PAD = 10

    def paint(self, painter, option, index):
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

    def sizeHint(self, option, index):
        sh = super().sizeHint(option, index)
        return QSize(sh.width() + self._H_PAD * 2, sh.height())
