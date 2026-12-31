# -*- coding: utf-8 -*-
"""
Monthly & Period Profit Tab (Bénéfices Mensuels & par Période) for Tableau de Bord.
Displays real-time net profit per month (Jan..Dec) or per custom date range (Du..Au),
computed dynamically using:
  Bénéfice Net = Prix de Vente (CA) - Prix Moyen d'Achat (PMP) - Décharges.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

import shiboken6
from PySide6.QtCore import QDate, QSize, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, run_async, set_loading
from ui.formatting import format_money_ltr
from ui.icons import get_duotone_icon

# Lazy-loaded matplotlib & Arabic shaping modules (loaded on first chart render so
# Dashboard startup pays 0 ms for the hidden MonthlyProfitTab).
_MPL_LOADED = False
FigureCanvas = None
Figure = None
HAS_MPL = False

_ARABIC_SHAPING_LOADED = False
arabic_reshaper = None
_bidi_get_display = None
HAS_ARABIC_SHAPING = False


def _load_mpl() -> bool:
    global _MPL_LOADED, FigureCanvas, Figure, HAS_MPL
    if not _MPL_LOADED:
        _MPL_LOADED = True
        try:
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as _FC
            from matplotlib.figure import Figure as _Fig
            FigureCanvas = _FC
            Figure = _Fig
            HAS_MPL = True
        except Exception:
            FigureCanvas = None
            Figure = None
            HAS_MPL = False
    return HAS_MPL


def _shape_mpl_text(text: str) -> str:
    """Shape & reorder Arabic text for matplotlib labels while leaving Latin text untouched."""
    global _ARABIC_SHAPING_LOADED, arabic_reshaper, _bidi_get_display, HAS_ARABIC_SHAPING
    if not text:
        return text
    has_arabic = any("\u0600" <= ch <= "\u06FF" for ch in text)
    if has_arabic:
        if not _ARABIC_SHAPING_LOADED:
            _ARABIC_SHAPING_LOADED = True
            try:
                import arabic_reshaper as _ar
                from bidi.algorithm import get_display as _bidi
                arabic_reshaper = _ar
                _bidi_get_display = _bidi
                HAS_ARABIC_SHAPING = True
            except Exception:
                arabic_reshaper = None
                _bidi_get_display = None
                HAS_ARABIC_SHAPING = False
        if HAS_ARABIC_SHAPING:
            try:
                return _bidi_get_display(arabic_reshaper.reshape(text))
            except Exception:
                return text
    return text


class MonthlyProfitTab(QWidget):
    """Dashboard tab showing net sales profit (CA - PMP - Décharges) by month or period."""

    def __init__(self, data_manager: Any, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self._current_year = datetime.now().year
        self._mode = "year"  # "year" | "period"
        self._rows: List[Dict[str, Any]] = []
        self._dirty = True
        self._loaded_once = False
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self._on_scheduled_refresh)
        self._init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def mark_dirty(self) -> None:
        self._dirty = True

    def refresh_if_dirty(self) -> None:
        if self._dirty or not self._loaded_once:
            self._schedule_refresh()

    def _schedule_refresh(self) -> None:
        if not self._refresh_timer.isActive():
            self._refresh_timer.start(0)

    def _on_scheduled_refresh(self) -> None:
        if not shiboken6.isValid(self):
            return
        if self._dirty or not self._loaded_once:
            self.refresh(sync_years=True)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Recompute asynchronously only on first show or when marked dirty
        if self._dirty or not self._loaded_once:
            self._schedule_refresh()

    def _apply_tab_style(self) -> None:
        rtl = is_rtl()
        arrow_pad = "5px 10px 5px 28px" if rtl else "5px 28px 5px 10px"
        arrow_pos = "center left" if rtl else "center right"
        self.setStyleSheet(
            f"""
            QWidget#MonthlyProfitTabRoot {{ background-color: #F8FAFC; }}
            QFrame#ProfitCard {{
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }}
            QFrame#ProfitCard QLabel {{ border: none; background: transparent; }}
            QPushButton#ProfitModeBtn {{
                background-color: #F1F5F9;
                color: #475569;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#ProfitModeBtn:hover:!checked {{
                background-color: #E2E8F0;
                color: #0F172A;
            }}
            QPushButton#ProfitModeBtn:checked {{
                background-color: #0E7471;
                color: #FFFFFF;
                border-color: #0E7471;
            }}
            QWidget#MonthlyProfitTabRoot QComboBox {{
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: {arrow_pad};
                min-height: 22px;
                font-size: 12.5px;
                font-weight: 700;
                color: #0F172A;
            }}
            QWidget#MonthlyProfitTabRoot QDateEdit {{
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 5px 28px 5px 10px;
                min-height: 20px;
                font-size: 12.5px;
                font-weight: 700;
                color: #0F172A;
            }}
            QWidget#MonthlyProfitTabRoot QComboBox::drop-down {{
                subcontrol-origin: border;
                subcontrol-position: {arrow_pos};
                width: 26px;
                border: none;
                background: transparent;
            }}
            QWidget#MonthlyProfitTabRoot QDateEdit::drop-down {{
                subcontrol-origin: border;
                subcontrol-position: center right;
                width: 26px;
                border: none;
                background: transparent;
            }}
            QWidget#MonthlyProfitTabRoot QComboBox:focus,
            QWidget#MonthlyProfitTabRoot QDateEdit:focus {{
                border: 1.5px solid #0E7471;
            }}
            """
        )

    def _init_ui(self) -> None:
        self.setObjectName("MonthlyProfitTabRoot")
        self._apply_tab_style()

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        # 1. Top Bar (Title + Mode Toggle + Year/Period Controls + Refresh)
        top_bar = QFrame()
        top_bar.setObjectName("ProfitCard")
        tb_lay = QHBoxLayout(top_bar)
        tb_lay.setContentsMargins(14, 10, 14, 10)
        tb_lay.setSpacing(10)

        hdr_icon = QLabel()
        hdr_icon.setFixedSize(36, 36)
        hdr_icon.setAlignment(Qt.AlignCenter)
        hdr_icon.setPixmap(get_duotone_icon("profit_chart", 24).pixmap(24, 24))
        hdr_icon.setStyleSheet("background-color: #E6F4F1; border-radius: 8px;")
        tb_lay.addWidget(hdr_icon)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_title = QLabel()
        self.lbl_title.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #0F172A;")
        self.lbl_sub = QLabel()
        self.lbl_sub.setWordWrap(True)
        self.lbl_sub.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.lbl_sub.setStyleSheet("font-size: 12px; color: #64748B;")
        title_col.addWidget(self.lbl_title)
        title_col.addWidget(self.lbl_sub)
        tb_lay.addLayout(title_col, 1)

        # Mode switch buttons
        self.btn_mode_year = QPushButton()
        self.btn_mode_year.setObjectName("ProfitModeBtn")
        self.btn_mode_year.setCheckable(True)
        self.btn_mode_year.setChecked(True)
        self.btn_mode_year.setMinimumHeight(36)
        self.btn_mode_year.setCursor(Qt.PointingHandCursor)
        self.btn_mode_year.clicked.connect(lambda: self._set_mode("year"))

        self.btn_mode_period = QPushButton()
        self.btn_mode_period.setObjectName("ProfitModeBtn")
        self.btn_mode_period.setCheckable(True)
        self.btn_mode_period.setChecked(False)
        self.btn_mode_period.setMinimumHeight(36)
        self.btn_mode_period.setCursor(Qt.PointingHandCursor)
        self.btn_mode_period.clicked.connect(lambda: self._set_mode("period"))

        tb_lay.addWidget(self.btn_mode_year)
        tb_lay.addWidget(self.btn_mode_period)

        # Year controls container
        self.year_controls = QWidget()
        yc_lay = QHBoxLayout(self.year_controls)
        yc_lay.setContentsMargins(6, 0, 0, 0)
        yc_lay.setSpacing(6)
        yr_ic = QLabel()
        yr_ic.setPixmap(get_duotone_icon("calendar", 16).pixmap(16, 16))
        yc_lay.addWidget(yr_ic)
        self.lbl_yr = QLabel()
        self.lbl_yr.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #334155;")
        yc_lay.addWidget(self.lbl_yr)
        self.cbo_year = QComboBox()
        self.cbo_year.setMinimumHeight(36)
        self.cbo_year.setMinimumWidth(104)
        self.cbo_year.addItem(str(self._current_year), self._current_year)
        self.cbo_year.currentIndexChanged.connect(self._on_year_changed)
        yc_lay.addWidget(self.cbo_year)
        tb_lay.addWidget(self.year_controls)

        # Period controls container
        self.period_controls = QWidget()
        pc_lay = QHBoxLayout(self.period_controls)
        pc_lay.setContentsMargins(6, 0, 0, 0)
        pc_lay.setSpacing(6)
        self.lbl_du = QLabel()
        self.lbl_du.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #334155;")
        self.date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.date_to = QDateEdit(QDate.currentDate())
        for d_edit in (self.date_from, self.date_to):
            d_edit.setCalendarPopup(True)
            d_edit.setMinimumHeight(38)
            d_edit.setMinimumWidth(138)
            d_edit.setDisplayFormat("yyyy-MM-dd")
            d_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            d_edit.dateChanged.connect(self._on_period_changed)
        self.lbl_au = QLabel()
        self.lbl_au.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #334155;")
        pc_lay.addWidget(self.lbl_du)
        pc_lay.addWidget(self.date_from)
        pc_lay.addWidget(self.lbl_au)
        pc_lay.addWidget(self.date_to)
        self.period_controls.setVisible(False)
        tb_lay.addWidget(self.period_controls)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 15))
        self.btn_refresh.setIconSize(QSize(15, 15))
        self.btn_refresh.setMinimumHeight(36)
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setStyleSheet(
            "QPushButton { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:6px; "
            "color:#334155; font-size:12px; font-weight:700; padding:4px 14px; }"
            "QPushButton:hover { background:#F1F5F9; border-color:#94A3B8; }"
        )
        self.btn_refresh.clicked.connect(self.refresh)
        tb_lay.addWidget(self.btn_refresh)

        root.addWidget(top_bar)

        # Scrollable content area for KPIs, Chart, and Table on smaller screens
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(12)

        # 2. KPI Strip (5 cards including Décharges)
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)

        self.lbl_kpi_profit_title, self.lbl_kpi_profit, card_profit = self._make_kpi_card(
            "", "0,00 DA", "#0E7471", "profit_chart"
        )
        self.lbl_kpi_rev_title, self.lbl_kpi_rev, card_rev = self._make_kpi_card(
            "", "0,00 DA", "#0F172A", "kpi_wallet"
        )
        self.lbl_kpi_cost_title, self.lbl_kpi_cost, card_cost = self._make_kpi_card(
            "", "0,00 DA", "#B45309", "valuation"
        )
        self.lbl_kpi_dech_title, self.lbl_kpi_dech, card_dech = self._make_kpi_card(
            "", "0,00 DA", "#DC2626", "waste_bin"
        )
        self.lbl_kpi_best_title, self.lbl_kpi_best, card_best = self._make_kpi_card(
            "", "—", "#15803D", "trophy_best"
        )
        self.lbl_kpi_best.setStyleSheet("font-size: 13.5px; font-weight: 800; color: #15803D;")

        for c in (card_profit, card_rev, card_cost, card_dech, card_best):
            kpi_row.addWidget(c, 1)
        body_lay.addLayout(kpi_row)

        # 3. Chart Card (matplotlib Figure/Canvas created lazily on first draw on main thread)
        self._canvas = None
        self._figure = None
        self._chart_card = QFrame()
        self._chart_card.setObjectName("ProfitCard")
        self._chart_card.setMinimumHeight(180)
        self._chart_card.setMaximumHeight(210)
        self._chart_layout = QVBoxLayout(self._chart_card)
        self._chart_layout.setContentsMargins(10, 6, 10, 4)
        body_lay.addWidget(self._chart_card)

        # 4. Breakdown Table (8 columns including Décharges)
        table_card = QFrame()
        table_card.setObjectName("ProfitCard")
        tc_lay = QVBoxLayout(table_card)
        tc_lay.setContentsMargins(10, 10, 10, 10)

        self.table = QTableWidget(0, 8)
        self.table.setMinimumHeight(320)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.horizontalHeader().setFixedHeight(38)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(
            """
            QTableWidget {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 6px;
                gridline-color: #F1F5F9;
                font-size: 12.5px;
                color: #0F172A;
            }
            QHeaderView::section {
                background-color: #F8FAFC;
                color: #334155;
                font-weight: 700;
                font-size: 12px;
                border: none;
                border-bottom: 2px solid #0E7471;
                padding: 6px 8px;
            }
            """
        )
        hdr = self.table.horizontalHeader()
        hdr.setMinimumSectionSize(84)
        for col in (0, 3, 4, 5, 6):
            hdr.setSectionResizeMode(col, QHeaderView.Stretch)
        for col in (1, 2, 7):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeToContents)

        tc_lay.addWidget(self.table, 1)
        body_lay.addWidget(table_card, 1)

        scroll.setWidget(body)
        root.addWidget(scroll, 1)

    def retranslate_ui(self) -> None:
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)
        for d_edit in (self.date_from, self.date_to):
            d_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            d_edit.setDisplayFormat("yyyy-MM-dd")
            if d_edit.lineEdit() is not None:
                d_edit.lineEdit().setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._apply_tab_style()

        self.lbl_title.setText(tr("dashboard.profit.title"))
        self.lbl_sub.setText(tr("dashboard.profit.subtitle"))
        self.btn_mode_year.setText(tr("dashboard.profit.mode_year"))
        self.btn_mode_period.setText(tr("dashboard.profit.mode_period"))
        self.lbl_yr.setText(tr("dashboard.profit.year_label"))
        self.lbl_du.setText(tr("dashboard.profit.from_label"))
        self.lbl_au.setText(tr("dashboard.profit.to_label"))
        self.btn_refresh.setText(tr("dashboard.profit.refresh"))

        self.lbl_kpi_rev_title.setText(tr("dashboard.profit.kpi_revenue"))
        self.lbl_kpi_cost_title.setText(tr("dashboard.profit.kpi_cost"))
        self.lbl_kpi_dech_title.setText(tr("dashboard.profit.kpi_decharges"))

        is_year = self._mode == "year"
        self.lbl_kpi_profit_title.setText(
            tr("dashboard.profit.kpi_profit_year") if is_year else tr("dashboard.profit.kpi_profit_period")
        )
        self.lbl_kpi_best_title.setText(
            tr("dashboard.profit.kpi_best_month") if is_year else tr("dashboard.profit.kpi_best_day")
        )

        self.table.setHorizontalHeaderLabels([
            tr("dashboard.profit.col_month") if is_year else tr("dashboard.profit.col_date"),
            tr("dashboard.profit.col_sales_count"),
            tr("dashboard.profit.col_units"),
            tr("dashboard.profit.col_revenue"),
            tr("dashboard.profit.col_pmp"),
            tr("dashboard.profit.col_decharges"),
            tr("dashboard.profit.col_net_profit"),
            tr("dashboard.profit.col_margin"),
        ])

        if self._rows:
            if is_year:
                self._render_year_kpis_and_table()
                self._render_year_chart()
            else:
                d1 = self.date_from.date()
                d2 = self.date_to.date()
                if d1 > d2:
                    d1, d2 = d2, d1
                self._render_period_kpis_and_table(d1, d2)
                self._render_period_chart(d1, d2)

    def _make_kpi_card(self, label: str, value: str, color_hex: str, icon_name: str = ""):
        card = QFrame()
        card.setObjectName("ProfitCard")
        card.setMinimumHeight(80)
        outer = QHBoxLayout(card)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(8)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        lbl_k = QLabel(label)
        lbl_k.setStyleSheet("font-size: 10px; font-weight: 700; color: #64748B;")
        lbl_v = QLabel(value)
        lbl_v.setWordWrap(True)
        lbl_v.setStyleSheet(f"font-size: 15.5px; font-weight: 800; color: {color_hex};")
        text_col.addWidget(lbl_k)
        text_col.addWidget(lbl_v)
        outer.addLayout(text_col, 1)

        if icon_name:
            ic_lbl = QLabel()
            ic_lbl.setFixedSize(34, 34)
            ic_lbl.setAlignment(Qt.AlignCenter)
            ic_lbl.setPixmap(get_duotone_icon(icon_name, 18).pixmap(18, 18))
            ic_lbl.setStyleSheet(f"background-color: {color_hex}15; border-radius: 17px;")
            outer.addWidget(ic_lbl)

        return lbl_k, lbl_v, card

    def _set_mode(self, mode: str) -> None:
        self._mode = mode if mode in ("year", "period") else "year"
        is_year = self._mode == "year"
        self.btn_mode_year.setChecked(is_year)
        self.btn_mode_period.setChecked(not is_year)
        self.year_controls.setVisible(is_year)
        self.period_controls.setVisible(not is_year)
        self.refresh(sync_years=is_year)

    def set_period_dates(self, d_from: QDate, d_to: QDate, refresh_now: bool = False) -> None:
        """Syncs the period date range with DashboardTab's global date pickers."""
        if d_from and d_from.isValid() and d_to and d_to.isValid():
            self.date_from.blockSignals(True)
            self.date_to.blockSignals(True)
            self.date_from.setDate(d_from)
            self.date_to.setDate(d_to)
            self.date_from.blockSignals(False)
            self.date_to.blockSignals(False)
        self._dirty = True
        if refresh_now:
            self.refresh()

    def _apply_years_combo(self, years: List[int], selected_year: int) -> int:
        clean_years = [int(y) for y in (years or [datetime.now().year])]
        self.cbo_year.blockSignals(True)
        self.cbo_year.clear()
        for y in clean_years:
            self.cbo_year.addItem(str(y), y)
        idx = self.cbo_year.findData(int(selected_year))
        if idx >= 0:
            self.cbo_year.setCurrentIndex(idx)
        effective_yr = int(self.cbo_year.currentData() or selected_year)
        self.cbo_year.blockSignals(False)
        return effective_yr

    def _sync_years_combo(self) -> None:
        stats = getattr(self.data_manager, "stats", None)
        selected = int(self.cbo_year.currentData() or self._current_year)

        def _fetch():
            years = [datetime.now().year]
            if stats and hasattr(stats, "get_available_profit_years"):
                try:
                    years = stats.get_available_profit_years() or years
                except Exception:
                    pass
            return [int(y) for y in years]

        def _on_success(years):
            self._apply_years_combo(years, selected)

        run_async(
            self,
            "monthly_profit_years",
            _fetch,
            _on_success,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _on_year_changed(self) -> None:
        yr = self.cbo_year.currentData()
        if yr is not None:
            self._current_year = int(yr)
            if self._mode == "year":
                self.refresh(sync_years=False)

    def _on_period_changed(self) -> None:
        if self._mode == "period":
            self.refresh(sync_years=False)

    def refresh(self, sync_years: bool = True) -> None:
        if not shiboken6.isValid(self):
            return
        if self._refresh_timer.isActive():
            self._refresh_timer.stop()

        stats = getattr(self.data_manager, "stats", None)
        mode = self._mode

        if mode == "period":
            d1 = self.date_from.date()
            d2 = self.date_to.date()
            if d1 > d2:
                d1, d2 = d2, d1
            d1_str = d1.toString("yyyy-MM-dd")
            d2_str = d2.toString("yyyy-MM-dd")

            def _fetch_period():
                rows: List[Dict[str, Any]] = []
                if stats and hasattr(stats, "get_period_profit_report"):
                    try:
                        rows = stats.get_period_profit_report(d1_str, d2_str) or []
                    except Exception:
                        rows = []
                return rows

            def _on_period_success(rows):
                self._rows = list(rows or [])
                self._dirty = False
                self._loaded_once = True
                self._render_period_kpis_and_table(d1, d2)
                self._render_period_chart(d1, d2)

            run_async(
                self,
                "monthly_profit_refresh",
                _fetch_period,
                _on_period_success,
                on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
            )
            return

        selected_year = int(self.cbo_year.currentData() or self._current_year)
        should_sync_years = bool(sync_years)

        def _fetch_year():
            years_list = None
            yr = selected_year
            if should_sync_years:
                years_list = [datetime.now().year]
                if stats and hasattr(stats, "get_available_profit_years"):
                    try:
                        years_list = stats.get_available_profit_years() or years_list
                    except Exception:
                        pass
                years_list = [int(y) for y in years_list]
                if yr not in years_list and years_list:
                    yr = years_list[0]

            rows: List[Dict[str, Any]] = []
            if stats and hasattr(stats, "get_monthly_profit_report"):
                try:
                    rows = stats.get_monthly_profit_report(yr) or []
                except Exception:
                    rows = []
            if not rows:
                rows = [
                    {
                        "month": m,
                        "revenue": 0.0,
                        "avg_cost": 0.0,
                        "decharges": 0.0,
                        "gross_profit": 0.0,
                        "profit": 0.0,
                        "units_sold": 0.0,
                        "sales_count": 0,
                    }
                    for m in range(1, 13)
                ]
            return {"years": years_list, "year": yr, "rows": rows}

        def _on_year_success(payload):
            years_list = payload.get("years")
            yr = int(payload.get("year") or selected_year)
            if years_list is not None:
                yr = self._apply_years_combo(years_list, yr)
            self._current_year = yr
            self._rows = list(payload.get("rows") or [])
            self._dirty = False
            self._loaded_once = True
            self._render_year_kpis_and_table()
            self._render_year_chart()

        run_async(
            self,
            "monthly_profit_refresh",
            _fetch_year,
            _on_year_success,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _update_kpi_totals(self, profit_label: str, best_label: str, best_text: str) -> None:
        tot_rev = sum(float(r.get("revenue") or 0.0) for r in self._rows)
        tot_cost = sum(float(r.get("avg_cost") or 0.0) for r in self._rows)
        tot_dech = sum(float(r.get("decharges") or 0.0) for r in self._rows)
        tot_profit = sum(float(r.get("profit") or 0.0) for r in self._rows)

        self.lbl_kpi_profit_title.setText(profit_label)
        self.lbl_kpi_profit.setText(format_money_ltr(tot_profit, "DA"))
        self.lbl_kpi_profit.setStyleSheet(
            f"font-size: 15.5px; font-weight: 800; color: {'#0E7471' if tot_profit >= 0 else '#DC2626'};"
        )
        self.lbl_kpi_rev.setText(format_money_ltr(tot_rev, "DA"))
        self.lbl_kpi_cost.setText(format_money_ltr(tot_cost, "DA"))
        self.lbl_kpi_dech.setText(format_money_ltr(tot_dech, "DA"))
        self.lbl_kpi_best_title.setText(best_label)
        self.lbl_kpi_best.setText(best_text)

    def _fit_table_height(self) -> None:
        """Fit table height cleanly inside outer QScrollArea for compact reports (avoids nested scrollbars)."""
        r_cnt = self.table.rowCount()
        hdr_h = max(38, self.table.horizontalHeader().height())
        row_h = max(36, self.table.verticalHeader().defaultSectionSize())
        needed = hdr_h + r_cnt * row_h + 6
        if r_cnt <= 14:
            self.table.setMinimumHeight(needed)
            self.table.setMaximumHeight(needed)
        else:
            self.table.setMinimumHeight(360)
            self.table.setMaximumHeight(520)

    def _populate_table_row(self, row_idx: int, label: str, r: Dict[str, Any], highlight_label: bool = False) -> None:
        bold = QFont("Segoe UI", 10, QFont.Bold)
        rev = float(r.get("revenue") or 0.0)
        cost = float(r.get("avg_cost") or 0.0)
        dech = float(r.get("decharges") or 0.0)
        prof = float(r.get("profit") or 0.0)
        units = float(r.get("units_sold") or 0.0)
        s_cnt = int(r.get("sales_count") or 0)
        margin = (prof / rev * 100.0) if rev > 0 else 0.0

        it_lbl = QTableWidgetItem(label)
        it_lbl.setFont(bold if highlight_label else QFont("Segoe UI", 10))
        self.table.setItem(row_idx, 0, it_lbl)

        it_cnt = QTableWidgetItem(str(s_cnt))
        it_cnt.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(row_idx, 1, it_cnt)

        it_u = QTableWidgetItem(f"{units:g}")
        it_u.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(row_idx, 2, it_u)

        it_rev = QTableWidgetItem(format_money_ltr(rev, "DA"))
        it_rev.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setItem(row_idx, 3, it_rev)

        it_cost = QTableWidgetItem(format_money_ltr(cost, "DA"))
        it_cost.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setItem(row_idx, 4, it_cost)

        it_dech = QTableWidgetItem(format_money_ltr(dech, "DA"))
        it_dech.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        it_dech.setForeground(QColor("#DC2626" if dech > 0 else "#64748B"))
        self.table.setItem(row_idx, 5, it_dech)

        it_prof = QTableWidgetItem(format_money_ltr(prof, "DA"))
        it_prof.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        it_prof.setFont(bold)
        it_prof.setForeground(QColor("#15803D" if prof > 0 else ("#DC2626" if prof < 0 else "#64748B")))
        self.table.setItem(row_idx, 6, it_prof)

        it_mg = QTableWidgetItem(f"\u2066{margin:.1f} %\u2069")
        it_mg.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        it_mg.setForeground(QColor("#15803D" if margin > 0 else ("#DC2626" if margin < 0 else "#64748B")))
        self.table.setItem(row_idx, 7, it_mg)

    def _append_total_row(self, total_label: str) -> None:
        bold = QFont("Segoe UI", 10, QFont.Bold)
        tot_rev = sum(float(r.get("revenue") or 0.0) for r in self._rows)
        tot_cost = sum(float(r.get("avg_cost") or 0.0) for r in self._rows)
        tot_dech = sum(float(r.get("decharges") or 0.0) for r in self._rows)
        tot_profit = sum(float(r.get("profit") or 0.0) for r in self._rows)
        tot_units = sum(float(r.get("units_sold") or 0.0) for r in self._rows)
        tot_sales = sum(int(r.get("sales_count") or 0) for r in self._rows)
        tot_margin = (tot_profit / tot_rev * 100.0) if tot_rev > 0 else 0.0

        t_row = self.table.rowCount()
        self.table.insertRow(t_row)
        totals_cells = [
            (total_label, Qt.AlignLeft | Qt.AlignVCenter),
            (str(tot_sales), Qt.AlignCenter),
            (f"{tot_units:g}", Qt.AlignCenter),
            (format_money_ltr(tot_rev, "DA"), Qt.AlignRight | Qt.AlignVCenter),
            (format_money_ltr(tot_cost, "DA"), Qt.AlignRight | Qt.AlignVCenter),
            (format_money_ltr(tot_dech, "DA"), Qt.AlignRight | Qt.AlignVCenter),
            (format_money_ltr(tot_profit, "DA"), Qt.AlignRight | Qt.AlignVCenter),
            (f"\u2066{tot_margin:.1f} %\u2069", Qt.AlignRight | Qt.AlignVCenter),
        ]
        for col, (txt, align) in enumerate(totals_cells):
            it = QTableWidgetItem(txt)
            it.setTextAlignment(align)
            it.setFont(bold)
            it.setBackground(QBrush(QColor("#F0FDFA")))
            if col == 5:
                it.setForeground(QColor("#DC2626" if tot_dech > 0 else "#64748B"))
            elif col == 6:
                it.setForeground(QColor("#0E7471" if tot_profit >= 0 else "#DC2626"))
            elif col == 7:
                it.setForeground(QColor("#0E7471" if tot_margin >= 0 else "#DC2626"))
            self.table.setItem(t_row, col, it)
        self._fit_table_height()

    def _render_year_kpis_and_table(self) -> None:
        best_row = max(self._rows, key=lambda r: float(r.get("profit") or 0.0), default=None)
        if best_row and float(best_row.get("profit") or 0.0) > 0:
            m_idx = int(best_row["month"])
            best_m = tr(f"dashboard.months_full.m{m_idx}") if 1 <= m_idx <= 12 else tr("dashboard.profit.month_n", num=m_idx)
            best_text = f"{best_m}\n{format_money_ltr(best_row['profit'], 'DA')}"
        else:
            best_text = "—"

        self._update_kpi_totals(
            tr("dashboard.profit.kpi_profit_year"),
            tr("dashboard.profit.kpi_best_month"),
            best_text,
        )
        self.table.horizontalHeaderItem(0).setText(tr("dashboard.profit.col_month"))
        self.table.setRowCount(0)

        now_month = datetime.now().month if self._current_year == datetime.now().year else -1
        for idx, r in enumerate(self._rows):
            self.table.insertRow(idx)
            m_num = int(r.get("month") or (idx + 1))
            m_name = tr(f"dashboard.months_full.m{m_num}") if 1 <= m_num <= 12 else tr("dashboard.profit.month_n", num=m_num)
            if m_num == now_month:
                m_name = f"{m_name} ({tr('dashboard.profit.in_progress')})"
            self._populate_table_row(idx, m_name, r, highlight_label=(m_num == now_month))

        self._append_total_row(tr("dashboard.profit.total_year", year=self._current_year))

    def _render_period_kpis_and_table(self, d1: QDate, d2: QDate) -> None:
        best_row = max(self._rows, key=lambda r: float(r.get("profit") or 0.0), default=None)
        if best_row and float(best_row.get("profit") or 0.0) > 0:
            best_text = f"{best_row['date']}\n{format_money_ltr(best_row['profit'], 'DA')}"
        else:
            best_text = "—"

        self._update_kpi_totals(
            tr("dashboard.profit.kpi_profit_period"),
            tr("dashboard.profit.kpi_best_day"),
            best_text,
        )
        self.table.horizontalHeaderItem(0).setText(tr("dashboard.profit.col_date"))
        self.table.setRowCount(0)

        for idx, r in enumerate(self._rows):
            self.table.insertRow(idx)
            d_str = str(r.get("date") or "")
            qd = QDate.fromString(d_str, "yyyy-MM-dd")
            lbl = qd.toString("dd/MM/yyyy") if qd.isValid() else d_str
            self._populate_table_row(idx, lbl, r)

        p_lbl = tr("dashboard.profit.total_period", start=d1.toString('dd/MM/yyyy'), end=d2.toString('dd/MM/yyyy'))
        self._append_total_row(p_lbl)

    def _ensure_mpl_canvas(self) -> bool:
        """Lazily initialize the Matplotlib FigureCanvas on the main GUI thread."""
        if self._figure is not None and self._canvas is not None:
            return True
        if not _load_mpl():
            if hasattr(self, "_chart_card") and self._chart_card is not None:
                self._chart_card.setVisible(False)
            return False
        self._figure = Figure(figsize=(8, 2.0), dpi=96)
        self._figure.patch.set_facecolor("#FFFFFF")
        self._canvas = FigureCanvas(self._figure)
        self._canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._chart_layout.addWidget(self._canvas)
        return True

    def _draw_profit_bars(self, labels: List[str], profits: List[float], title: str = "") -> None:
        if not self._ensure_mpl_canvas():
            return
        self._figure.clear()
        ax = self._figure.add_subplot(111)
        mpl_font = ["Segoe UI", "Tahoma", "Arial", "DejaVu Sans"]
        if not labels:
            ax.text(
                0.5,
                0.5,
                _shape_mpl_text(tr("dashboard.profit.chart_empty")),
                ha="center",
                va="center",
                color="#64748B",
                fontsize=10,
                fontfamily=mpl_font,
            )
            ax.set_axis_off()
            self._canvas.draw()
            return

        bar_colors = ["#0E7471" if p >= 0 else "#DC2626" for p in profits]
        x_idx = list(range(len(labels)))
        bars = ax.bar(x_idx, profits, color=bar_colors, width=0.58, edgecolor="none")
        ax.axhline(0, color="#CBD5E1", linewidth=0.8)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#E2E8F0")
        ax.spines["bottom"].set_color("#CBD5E1")
        ax.tick_params(axis="both", labelsize=8.5, colors="#475569")

        max_v = max([p for p in profits if p > 0] or [0.0])
        min_v = min([p for p in profits if p < 0] or [0.0])
        span = max(abs(max_v - min_v), 1.0)
        pad_top = max(max_v * 0.24, span * 0.16)
        pad_bot = max(abs(min_v) * 0.24, span * 0.16)
        if max_v == 0 and min_v == 0:
            ax.set_ylim(-1, 1)
        else:
            ax.set_ylim(min_v - pad_bot if min_v < 0 else -pad_top * 0.12, max_v + pad_top if max_v > 0 else pad_bot * 0.12)

        if len(labels) > 15:
            step = max(1, len(labels) // 10)
            tick_pos = x_idx[::step]
            if x_idx[-1] not in tick_pos:
                tick_pos.append(x_idx[-1])
            ax.set_xticks(tick_pos)
            ax.set_xticklabels([labels[i] for i in tick_pos], rotation=25, ha="right", fontfamily=mpl_font)
        else:
            ax.set_xticks(x_idx)
            ax.set_xticklabels(labels, fontfamily=mpl_font)

        ax.grid(axis="y", linestyle="--", alpha=0.35, color="#94A3B8")
        ax.set_axisbelow(True)

        if len(labels) <= 15:
            y_offset = max(span * 0.03, 1.0)
            for bar, val in zip(bars, profits):
                if abs(val) > 0:
                    y_pos = val + y_offset if val >= 0 else val - y_offset
                    ax.text(
                        bar.get_x() + bar.get_width() / 2.0,
                        y_pos,
                        f"{val:,.0f}".replace(",", " "),
                        ha="center",
                        va="bottom" if val >= 0 else "top",
                        fontsize=7.5,
                        color="#334155",
                        fontweight="bold",
                    )

        self._figure.tight_layout(pad=0.6)
        self._canvas.draw()

    def _render_year_chart(self) -> None:
        profits = [float(r.get("profit") or 0.0) for r in self._rows]
        short_months = [_shape_mpl_text(tr(f"dashboard.months_short.m{i}")) for i in range(1, 13)]
        self._draw_profit_bars(
            short_months,
            profits,
            _shape_mpl_text(tr("dashboard.profit.chart_year_title", year=self._current_year)),
        )

    def _render_period_chart(self, d1: QDate, d2: QDate) -> None:
        labels = []
        profits = []
        for r in self._rows:
            qd = QDate.fromString(str(r.get("date") or ""), "yyyy-MM-dd")
            labels.append(qd.toString("dd/MM") if qd.isValid() else str(r.get("date") or ""))
            profits.append(float(r.get("profit") or 0.0))
        self._draw_profit_bars(
            labels,
            profits,
            _shape_mpl_text(
                tr(
                    "dashboard.profit.chart_period_title",
                    start=d1.toString("yyyy-MM-dd"),
                    end=d2.toString("yyyy-MM-dd"),
                )
            ),
        )
