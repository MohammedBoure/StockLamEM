# -*- coding: utf-8 -*-
"""Morning open, evening close, and session history dialogs for the daily Caisse cycle."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, QLocale, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QDateEdit, QDialog, QDoubleSpinBox,
    QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from i18n import is_rtl, tr
from ._constants import _fmt_money_rtl, logger
from ._delegates import _RecentTextDelegate

class _OpenCaisseDialog(QDialog):
    """Morning Caisse Opening Dialog (0 DA or initial change float / Fond de caisse)."""

    def __init__(self, suggested_amount: float = 0.0, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._suggested = max(0.0, round(float(suggested_amount or 0.0), 2))
        self.setObjectName("OpenCaisseDialog")
        self.setModal(True)
        self.setMinimumWidth(440)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.recent_bons.daily_caisse.open_dialog_title"))
        self.setStyleSheet("""
            QDialog#OpenCaisseDialog { background-color: #FFFFFF; color: #0F172A; }
            QDialog#OpenCaisseDialog QLabel { color: #1E293B; }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        lbl_title = QLabel(tr("desks.caisse.recent_bons.daily_caisse.open_dialog_title"))
        lbl_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #0F766E;")
        lay.addWidget(lbl_title)

        lbl_sub = QLabel(tr("desks.caisse.recent_bons.daily_caisse.open_dialog_sub"))
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("font-size: 12px; color: #475569;")
        lay.addWidget(lbl_sub)

        # Quick mode buttons: 0 DA vs With Float
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)

        self.btn_mode_zero = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.open_mode_zero"))
        self.btn_mode_zero.setObjectName("BtnOpenModeZero")
        self.btn_mode_zero.setCheckable(True)
        self.btn_mode_zero.setCursor(Qt.PointingHandCursor)
        self.btn_mode_zero.setFixedHeight(38)

        self.btn_mode_float = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.open_mode_float"))
        self.btn_mode_float.setObjectName("BtnOpenModeFloat")
        self.btn_mode_float.setCheckable(True)
        self.btn_mode_float.setCursor(Qt.PointingHandCursor)
        self.btn_mode_float.setFixedHeight(38)

        pill_css = """
            QPushButton {
                background-color: #F8FAFC;
                color: #334155;
                border: 1.5px solid #CBD5E1;
                border-radius: 8px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:checked {
                background-color: #F0FDFA;
                color: #0F766E;
                border-color: #0F766E;
            }
        """
        self.btn_mode_zero.setStyleSheet(pill_css)
        self.btn_mode_float.setStyleSheet(pill_css)
        self._mode_group.addButton(self.btn_mode_zero, 0)
        self._mode_group.addButton(self.btn_mode_float, 1)
        mode_row.addWidget(self.btn_mode_zero, 1)
        mode_row.addWidget(self.btn_mode_float, 1)
        lay.addLayout(mode_row)

        form = QFormLayout()
        form.setSpacing(10)

        self.spn_opening = QDoubleSpinBox()
        self.spn_opening.setObjectName("SpnOpenCaisseAmount")
        self.spn_opening.setRange(0.0, 999999999.0)
        self.spn_opening.setDecimals(2)
        self.spn_opening.setSingleStep(500.0)
        self.spn_opening.setSuffix(" DA")
        self.spn_opening.setFixedHeight(38)
        self.spn_opening.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spn_opening.setStyleSheet("""
            QDoubleSpinBox#SpnOpenCaisseAmount {
                background-color: #F8FAFC;
                border: 1.5px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 14px;
                font-weight: 800;
                color: #0F172A;
            }
            QDoubleSpinBox#SpnOpenCaisseAmount:focus {
                background-color: #FFFFFF;
                border-color: #0F766E;
            }
        """)
        form.addRow(tr("desks.caisse.recent_bons.daily_caisse.open_amount_label"), self.spn_opening)

        self.txt_notes = QLineEdit()
        self.txt_notes.setObjectName("TxtOpenCaisseNotes")
        self.txt_notes.setFixedHeight(36)
        self.txt_notes.setPlaceholderText(tr("desks.caisse.recent_bons.daily_caisse.open_notes_placeholder"))
        self.txt_notes.setStyleSheet("""
            QLineEdit#TxtOpenCaisseNotes {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 12px;
            }
            QLineEdit#TxtOpenCaisseNotes:focus { background-color: #FFFFFF; border-color: #0F766E; }
        """)
        form.addRow(tr("desks.caisse.recent_bons.daily_caisse.open_notes_label"), self.txt_notes)
        lay.addLayout(form)

        if self._suggested > 0.01:
            lbl_hint = QLabel(
                tr(
                    "desks.caisse.recent_bons.daily_caisse.open_suggested_hint",
                    amount=_fmt_money_rtl(self._suggested, "DA"),
                )
            )
            lbl_hint.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #047857;")
            lay.addWidget(lbl_hint)
            self.btn_mode_float.setChecked(True)
            self.spn_opening.setValue(self._suggested)
        else:
            self.btn_mode_zero.setChecked(True)
            self.spn_opening.setValue(0.0)

        self.btn_mode_zero.clicked.connect(self._on_mode_zero)
        self.btn_mode_float.clicked.connect(self._on_mode_float)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        btn_cancel = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.btn_cancel"))
        btn_cancel.setFixedHeight(36)
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #F1F5F9; }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        self.btn_confirm = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.btn_confirm_open"))
        self.btn_confirm.setObjectName("BtnConfirmOpenCaisse")
        self.btn_confirm.setFixedHeight(36)
        self.btn_confirm.setDefault(True)
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet("""
            QPushButton#BtnConfirmOpenCaisse {
                background-color: #0F766E;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 18px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnConfirmOpenCaisse:hover { background-color: #0D5F59; }
        """)
        self.btn_confirm.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_confirm)
        lay.addLayout(btn_row)

    def _on_mode_zero(self) -> None:
        self.spn_opening.setValue(0.0)

    def _on_mode_float(self) -> None:
        if self.spn_opening.value() <= 0.0 and self._suggested > 0.01:
            self.spn_opening.setValue(self._suggested)
        self.spn_opening.setFocus()
        self.spn_opening.selectAll()

    def get_values(self) -> Dict[str, Any]:
        return {
            "opening_amount": round(float(self.spn_opening.value()), 2),
            "notes": self.txt_notes.text().strip(),
        }


class _CloseCaisseDialog(QDialog):
    """Evening Caisse Closing & Hand Transfer (Transfert à main / Solde laissé en caisse) Dialog."""

    def __init__(self, status: Dict[str, Any], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._status = dict(status or {})
        self._available = round(float(self._status.get("current_balance") or 0.0), 2)
        self._manual_left_override = False
        self.setObjectName("CloseCaisseDialog")
        self.setModal(True)
        self.setMinimumWidth(480)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.recent_bons.daily_caisse.close_dialog_title"))
        self.setStyleSheet("""
            QDialog#CloseCaisseDialog { background-color: #FFFFFF; color: #0F172A; }
            QDialog#CloseCaisseDialog QLabel { color: #1E293B; }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        lbl_title = QLabel(tr("desks.caisse.recent_bons.daily_caisse.close_dialog_title"))
        lbl_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #B45309;")
        lay.addWidget(lbl_title)

        lbl_sub = QLabel(tr("desks.caisse.recent_bons.daily_caisse.close_dialog_sub"))
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("font-size: 12px; color: #475569;")
        lay.addWidget(lbl_sub)

        # Daily Breakdown Card
        recap_card = QFrame()
        recap_card.setObjectName("CloseCaisseBreakdownCard")
        recap_card.setStyleSheet("""
            QFrame#CloseCaisseBreakdownCard {
                background-color: #F8FAFC;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#CloseCaisseBreakdownCard QLabel { border: none; background: transparent; }
        """)
        r_lay = QVBoxLayout(recap_card)
        r_lay.setContentsMargins(14, 10, 14, 10)
        r_lay.setSpacing(6)

        opening_amt = float(self._status.get("opening_amount") or 0.0)
        cash_sales = float(self._status.get("cash_sales_in") or 0.0)
        versements = float(self._status.get("versements_in") or 0.0)
        decharges = float(self._status.get("decharges_out") or 0.0)

        for lbl_key, val, color, bold in (
            ("desks.caisse.recent_bons.daily_caisse.close_row_opening", opening_amt, "#334155", False),
            ("desks.caisse.recent_bons.daily_caisse.close_row_cash_sales", cash_sales, "#15803D", False),
            ("desks.caisse.recent_bons.daily_caisse.close_row_versements", versements, "#4338CA", False),
            ("desks.caisse.recent_bons.daily_caisse.close_row_decharges", decharges, "#B91C1C", False),
            ("desks.caisse.recent_bons.daily_caisse.close_row_available", self._available, "#047857", True),
        ):
            row = QHBoxLayout()
            l_name = QLabel(tr(lbl_key))
            l_val = QLabel(_fmt_money_rtl(val, "DA"))
            weight = "800" if bold else "600"
            size = "13.5px" if bold else "12px"
            l_name.setStyleSheet(f"font-size: {size}; font-weight: {weight}; color: {color};")
            l_val.setStyleSheet(f"font-size: {size}; font-weight: {weight}; color: {color};")
            row.addWidget(l_name)
            row.addStretch(1)
            row.addWidget(l_val)
            r_lay.addLayout(row)
        lay.addWidget(recap_card)

        # Closing inputs
        form = QFormLayout()
        form.setSpacing(10)

        ht_wrap = QHBoxLayout()
        ht_wrap.setSpacing(6)
        self.spn_hand_transfer = QDoubleSpinBox()
        self.spn_hand_transfer.setObjectName("SpnCloseHandTransfer")
        self.spn_hand_transfer.setRange(0.0, 999999999.0)
        self.spn_hand_transfer.setDecimals(2)
        self.spn_hand_transfer.setSingleStep(1000.0)
        self.spn_hand_transfer.setSuffix(" DA")
        self.spn_hand_transfer.setFixedHeight(38)
        self.spn_hand_transfer.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spn_hand_transfer.setStyleSheet("""
            QDoubleSpinBox#SpnCloseHandTransfer {
                background-color: #FFFBEB;
                border: 1.5px solid #F59E0B;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 14px;
                font-weight: 800;
                color: #0F172A;
            }
            QDoubleSpinBox#SpnCloseHandTransfer:focus { background-color: #FFFFFF; border-color: #B45309; }
        """)
        ht_wrap.addWidget(self.spn_hand_transfer, 1)

        self.btn_withdraw_all = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.close_btn_withdraw_all"))
        self.btn_withdraw_all.setObjectName("BtnCloseWithdrawAll")
        self.btn_withdraw_all.setCursor(Qt.PointingHandCursor)
        self.btn_withdraw_all.setFixedHeight(38)
        self.btn_withdraw_all.setStyleSheet("""
            QPushButton#BtnCloseWithdrawAll {
                background-color: #F8FAFC;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 11.5px;
                font-weight: 700;
            }
            QPushButton#BtnCloseWithdrawAll:hover { background-color: #FEF3C7; border-color: #D97706; color: #B45309; }
        """)
        self.btn_withdraw_all.clicked.connect(self._on_withdraw_all)
        ht_wrap.addWidget(self.btn_withdraw_all)
        form.addRow(tr("desks.caisse.recent_bons.daily_caisse.close_hand_transfer_label"), ht_wrap)

        self.spn_left_in_caisse = QDoubleSpinBox()
        self.spn_left_in_caisse.setObjectName("SpnCloseLeftInCaisse")
        self.spn_left_in_caisse.setRange(0.0, 999999999.0)
        self.spn_left_in_caisse.setDecimals(2)
        self.spn_left_in_caisse.setSingleStep(500.0)
        self.spn_left_in_caisse.setSuffix(" DA")
        self.spn_left_in_caisse.setFixedHeight(38)
        self.spn_left_in_caisse.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.spn_left_in_caisse.setValue(max(0.0, self._available))
        self.spn_left_in_caisse.setStyleSheet("""
            QDoubleSpinBox#SpnCloseLeftInCaisse {
                background-color: #ECFDF5;
                border: 1.5px solid #10B981;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 14px;
                font-weight: 800;
                color: #065F46;
            }
            QDoubleSpinBox#SpnCloseLeftInCaisse:focus { background-color: #FFFFFF; border-color: #047857; }
        """)
        form.addRow(tr("desks.caisse.recent_bons.daily_caisse.close_left_label"), self.spn_left_in_caisse)

        self.txt_notes = QLineEdit()
        self.txt_notes.setObjectName("TxtCloseCaisseNotes")
        self.txt_notes.setFixedHeight(36)
        self.txt_notes.setPlaceholderText(tr("desks.caisse.recent_bons.daily_caisse.close_notes_placeholder"))
        self.txt_notes.setStyleSheet("""
            QLineEdit#TxtCloseCaisseNotes {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 12px;
            }
            QLineEdit#TxtCloseCaisseNotes:focus { background-color: #FFFFFF; border-color: #0F766E; }
        """)
        form.addRow(tr("desks.caisse.recent_bons.daily_caisse.close_notes_label"), self.txt_notes)
        lay.addLayout(form)

        self.lbl_diff_warning = QLabel("")
        self.lbl_diff_warning.setWordWrap(True)
        self.lbl_diff_warning.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #B45309;")
        self.lbl_diff_warning.setVisible(False)
        lay.addWidget(self.lbl_diff_warning)

        self.spn_hand_transfer.valueChanged.connect(self._on_hand_transfer_changed)
        self.spn_left_in_caisse.valueChanged.connect(self._on_left_changed)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        btn_cancel = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.btn_cancel"))
        btn_cancel.setFixedHeight(36)
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 16px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:hover { background-color: #F1F5F9; }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        self.btn_confirm = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.btn_confirm_close"))
        self.btn_confirm.setObjectName("BtnConfirmCloseCaisse")
        self.btn_confirm.setFixedHeight(36)
        self.btn_confirm.setDefault(True)
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet("""
            QPushButton#BtnConfirmCloseCaisse {
                background-color: #B45309;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 18px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton#BtnConfirmCloseCaisse:hover { background-color: #92400E; }
        """)
        self.btn_confirm.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_confirm)
        lay.addLayout(btn_row)

    def _on_withdraw_all(self) -> None:
        self._manual_left_override = False
        self.spn_hand_transfer.setValue(max(0.0, self._available))

    def _on_hand_transfer_changed(self, val: float) -> None:
        if not self._manual_left_override:
            self.spn_left_in_caisse.blockSignals(True)
            self.spn_left_in_caisse.setValue(round(self._available - float(val), 2))
            self.spn_left_in_caisse.blockSignals(False)
        self._update_diff_warning()

    def _on_left_changed(self, _val: float) -> None:
        self._manual_left_override = True
        self._update_diff_warning()

    def _update_diff_warning(self) -> None:
        ht = float(self.spn_hand_transfer.value())
        left = float(self.spn_left_in_caisse.value())
        diff = round((ht + left) - self._available, 2)
        if abs(diff) > 0.01:
            sign = "+" if diff > 0 else ""
            self.lbl_diff_warning.setText(
                tr(
                    "desks.caisse.recent_bons.daily_caisse.close_diff_warning",
                    diff=f"{sign}{_fmt_money_rtl(diff, 'DA')}",
                )
            )
            self.lbl_diff_warning.setVisible(True)
        else:
            self.lbl_diff_warning.setVisible(False)

    def get_values(self) -> Dict[str, Any]:
        return {
            "hand_transfer_amount": round(float(self.spn_hand_transfer.value()), 2),
            "left_in_caisse": round(float(self.spn_left_in_caisse.value()), 2),
            "notes": self.txt_notes.text().strip(),
        }


class _CashSessionsHistoryDialog(QDialog):
    """Modal history browser for POS_Cash_Sessions (ouverture, disponible, transfert à main, laissé en caisse)."""

    def __init__(self, data_manager: Any = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.setObjectName("CashSessionsHistoryDialog")
        self.setModal(True)
        self.resize(1040, 540)
        self.setMinimumSize(760, 420)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.recent_bons.daily_caisse.history_dialog_title"))
        self.setStyleSheet("""
            QDialog#CashSessionsHistoryDialog { background-color: #F8FAFC; color: #0F172A; }
            QDialog#CashSessionsHistoryDialog QLabel { color: #1E293B; }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        # Header & date filter bar
        top = QHBoxLayout()
        top.setSpacing(8)

        lbl_title = QLabel(tr("desks.caisse.recent_bons.daily_caisse.history_dialog_title"))
        lbl_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #0F172A;")
        top.addWidget(lbl_title)
        top.addStretch(1)

        _ltr_locale = QLocale(QLocale.English, QLocale.UnitedStates)
        lbl_from = QLabel(tr("desks.caisse.recent_bons.daily_caisse.history_from"))
        lbl_from.setStyleSheet("font-size: 12px; font-weight: 700; color: #475569;")
        self.date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.date_from.setCalendarPopup(True)
        self.date_from.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_from.setLocale(_ltr_locale)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setFixedHeight(34)
        self.date_from.setFixedWidth(125)

        lbl_to = QLabel(tr("desks.caisse.recent_bons.daily_caisse.history_to"))
        lbl_to.setStyleSheet("font-size: 12px; font-weight: 700; color: #475569;")
        self.date_to = QDateEdit(QDate.currentDate())
        self.date_to.setCalendarPopup(True)
        self.date_to.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_to.setLocale(_ltr_locale)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setFixedHeight(34)
        self.date_to.setFixedWidth(125)

        self.btn_refresh = QPushButton(tr("desks.caisse.recent_bons.daily_caisse.history_btn_refresh"))
        self.btn_refresh.setObjectName("BtnHistoryRefresh")
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setStyleSheet("""
            QPushButton#BtnHistoryRefresh {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#BtnHistoryRefresh:hover {
                background-color: #F1F5F9;
                border-color: #0F766E;
                color: #0F766E;
            }
        """)
        self.btn_refresh.clicked.connect(self.load_sessions)

        top.addWidget(lbl_from)
        top.addWidget(self.date_from)
        top.addWidget(lbl_to)
        top.addWidget(self.date_to)
        top.addWidget(self.btn_refresh)
        lay.addLayout(top)

        self.table = QTableWidget(0, 10)
        self.table.setObjectName("CashSessionsHistoryTable")
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.horizontalHeader().setFixedHeight(36)
        self.table.setShowGrid(False)
        self.table.setItemDelegate(_RecentTextDelegate(self.table))
        self.table.setHorizontalHeaderLabels([
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.session_no"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.opened_at"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.closed_at"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.status"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.opening"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.expected"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.hand_transfer"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.left_in_caisse"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.diff"),
            tr("desks.caisse.recent_bons.daily_caisse.history_headers.notes"),
        ])
        self.table.setStyleSheet("""
            QTableWidget#CashSessionsHistoryTable {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
                font-size: 12px;
                color: #1E293B;
                alternate-background-color: #F8FAFC;
                selection-background-color: #E6F4F1;
                selection-color: #0F172A;
            }
            QTableWidget#CashSessionsHistoryTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #334155;
                font-weight: 700;
                font-size: 11.5px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #E2E8F0;
                padding: 6px 8px;
            }
        """)
        hh = self.table.horizontalHeader()
        for col in range(9):
            hh.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(9, QHeaderView.Stretch)

        lay.addWidget(self.table, 1)

        self.lbl_empty = QLabel(tr("desks.caisse.recent_bons.daily_caisse.history_empty"))
        self.lbl_empty.setAlignment(Qt.AlignCenter)
        self.lbl_empty.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #64748B; padding: 12px;")
        self.lbl_empty.setVisible(False)
        lay.addWidget(self.lbl_empty)

        self.load_sessions()

    def load_sessions(self) -> None:
        rows: List[Dict[str, Any]] = []
        if (
            self.data_manager is not None
            and hasattr(self.data_manager, "cash_sessions")
            and hasattr(self.data_manager.cash_sessions, "get_cash_sessions_report")
        ):
            try:
                d_from = self.date_from.date().toString("yyyy-MM-dd")
                d_to = self.date_to.date().toString("yyyy-MM-dd")
                res = self.data_manager.cash_sessions.get_cash_sessions_report(
                    start_date=d_from, end_date=d_to
                )
                if isinstance(res, list):
                    rows = res
            except Exception as err:
                logger.error(f"Error loading cash sessions history: {err}")

        self.table.setRowCount(0)
        self.lbl_empty.setVisible(not bool(rows))
        self.table.setVisible(bool(rows))
        if not rows:
            return

        live_status: Dict[str, Any] = {}
        if (
            self.data_manager is not None
            and hasattr(self.data_manager, "cash_sessions")
            and hasattr(self.data_manager.cash_sessions, "get_daily_caisse_status")
        ):
            try:
                ls = self.data_manager.cash_sessions.get_daily_caisse_status()
                if isinstance(ls, dict):
                    live_status = ls
            except Exception:
                live_status = {}

        for r_idx, s in enumerate(rows):
            self.table.insertRow(r_idx)
            raw_st = str(s.get("Status") or "Open").upper()
            st_lbl = (
                tr("desks.caisse.recent_bons.card_la_caisse_status_open")
                if raw_st == "OPEN"
                else tr("desks.caisse.recent_bons.card_la_caisse_status_closed")
            )
            opening = float(s.get("Opening_Amount") or 0.0)
            expected = float(s.get("Expected_Cash") or 0.0)
            if raw_st == "OPEN":
                # Open sessions store net cash delta in Expected_Cash; display full drawer balance
                # matching the Daily Caisse panel (Opening + Net Delta).
                if live_status.get("session_id") and int(live_status["session_id"]) == int(s.get("Cash_Session_ID") or 0):
                    expected = float(live_status.get("current_balance") or (opening + expected))
                else:
                    expected = round(opening + expected, 2)
            ht = float(s.get("Hand_Transfer_Amount") or 0.0)
            left_val = s.get("Closing_Left_In_Caisse")
            left_str = _fmt_money_rtl(float(left_val), "DA") if left_val is not None else "—"
            diff_val = s.get("Cash_Difference")
            diff_str = _fmt_money_rtl(float(diff_val), "DA") if diff_val is not None else "—"

            vals = [
                str(s.get("Session_No") or ""),
                str(s.get("Opened_At") or "")[:16],
                str(s.get("Closed_At") or "—")[:16],
                st_lbl,
                _fmt_money_rtl(opening, "DA"),
                _fmt_money_rtl(expected, "DA"),
                _fmt_money_rtl(ht, "DA"),
                left_str,
                diff_str,
                str(s.get("Notes") or ""),
            ]
            for c_idx, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if c_idx in (4, 5, 6, 7, 8):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                elif c_idx in (0, 1, 2, 3):
                    it.setTextAlignment(Qt.AlignCenter)
                if c_idx == 3:
                    it.setForeground(QColor("#15803D" if raw_st == "OPEN" else "#334155"))
                    it.setFont(QFont("Segoe UI", 9, QFont.Bold))
                elif c_idx == 8 and diff_val is not None and abs(float(diff_val)) > 0.01:
                    it.setForeground(QColor("#DC2626"))
                    it.setFont(QFont("Segoe UI", 9, QFont.Bold))
                self.table.setItem(r_idx, c_idx, it)
