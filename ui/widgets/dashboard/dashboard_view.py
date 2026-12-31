# ui/widgets/dashboard/dashboard_view.py

import logging
import shiboken6
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QDateEdit, QLabel,
    QFrame, QTabWidget, QMessageBox,
)
from PySide6.QtCore import QDate, QSize, Qt, QTimer
from PySide6.QtGui import QColor

from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, cancel_async, run_async, set_loading
from ui.icons import get_duotone_icon

from .overview_tab import OverviewTab
from .alerts_section import AlertsSection, is_stock_alert
from .monthly_profit_tab import MonthlyProfitTab


class DashboardTab(QWidget):
    def __init__(self, data_manager):
        super().__init__()
        self.data_manager = data_manager
        self._last_alerts_count = None
        self._overview_dirty = True
        self._alerts_dirty = True
        self._is_refreshing = False
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

        # التحديث الأولي بدون تجميد الواجهة
        self._init_timer = QTimer(self)
        self._init_timer.setSingleShot(True)
        self._init_timer.timeout.connect(self.refresh_all)
        self._init_timer.start(0)

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # --- Toolbar ---
        toolbar = QFrame()
        toolbar.setObjectName("DashboardToolbar")
        from ui.theme_tokens import (
            SLATE_OUTLINE_QSS, BORDER_HAIRLINE, BORDER_CONTROL, CARD_BG,
        )
        toolbar.setStyleSheet(
            f"QFrame#DashboardToolbar {{ background-color: {CARD_BG}; border-bottom: 1px solid {BORDER_HAIRLINE}; }}"
            "QFrame#DashboardToolbar QLabel { border: none; background: transparent; }"
        )
        toolbar.setMinimumHeight(48)
        tool_layout = QHBoxLayout(toolbar)
        tool_layout.setContentsMargins(15, 4, 15, 4)

        self.date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.date_to = QDateEdit(QDate.currentDate())
        for d in [self.date_from, self.date_to]:
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
            d.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            d.setMinimumWidth(138)
            d.setMinimumHeight(34)
            d.setStyleSheet(
                f"QDateEdit {{ background: #FFFFFF; padding: 4px 26px 4px 8px; border: 1px solid {BORDER_CONTROL}; border-radius: 6px; min-height: 22px; }}"
                "QDateEdit::drop-down { subcontrol-origin: border; subcontrol-position: center right; width: 24px; border: none; background: transparent; }"
            )

        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("BtnDashboardRefresh")
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 15))
        self.btn_refresh.setIconSize(QSize(15, 15))
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.setMinimumHeight(34)
        self.btn_refresh.setStyleSheet(
            SLATE_OUTLINE_QSS.replace("QPushButton", "QPushButton#BtnDashboardRefresh")
        )
        self.btn_refresh.clicked.connect(self.refresh_all)

        tool_layout.addStretch()
        cal_icon = QLabel()
        cal_icon.setPixmap(get_duotone_icon("calendar", 16).pixmap(16, 16))
        self.lbl_from = QLabel()
        self.lbl_to = QLabel()
        tool_layout.addWidget(cal_icon)
        tool_layout.addWidget(self.lbl_from)
        tool_layout.addWidget(self.date_from)
        tool_layout.addWidget(self.lbl_to)
        tool_layout.addWidget(self.date_to)
        tool_layout.addSpacing(10)
        tool_layout.addWidget(self.btn_refresh)
        main_layout.addWidget(toolbar)

        # --- Content ---
        content_container = QWidget()
        content_layout = QVBoxLayout(content_container)
        content_layout.setContentsMargins(15, 15, 15, 15)
        content_layout.setSpacing(10)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setStyleSheet("""
            QTabWidget::pane { border: none; border-top: 1px solid #E2E8F0; background: #FFFFFF; }
            QTabBar::tab {
                background: transparent; color: #64748B; border: none;
                border-bottom: 2px solid transparent;
                padding: 10px 18px; font-weight: 600; margin-right: 4px;
            }
            QTabBar::tab:selected {
                background: transparent; color: #007572; border-bottom: 2px solid #007572; font-weight: 700;
            }
            QTabBar::tab:hover:!selected { background: #F8FAFC; color: #1E293B; }
        """)

        # 1. الصفحة المجمعة (Overview: KPIs + Charts)
        self.page_overview = OverviewTab(stats_manager=self.data_manager.stats if hasattr(self.data_manager, 'stats') else None)

        # باقي الصفحات
        self.page_monthly_profit = MonthlyProfitTab(self.data_manager)
        self.page_alerts = AlertsSection()

        self.tabs.currentChanged.connect(self._on_tab_changed)

        content_layout.addWidget(self.tabs)
        main_layout.addWidget(content_container)

        self._loading_bar = attach_loading_bar(self)

    def retranslate_tab_titles(self):
        tab_keys = (
            (getattr(self, "page_overview", None), "tabs_main.dashboard.overview"),
            (getattr(self, "page_monthly_profit", None), "tabs_main.dashboard.monthly_profit"),
        )
        for widget, key in tab_keys:
            if widget is not None:
                idx = self.tabs.indexOf(widget)
                if idx != -1:
                    self.tabs.setTabText(idx, tr(key))

        if hasattr(self, "page_alerts") and self.page_alerts is not None:
            idx_alerts = self.tabs.indexOf(self.page_alerts)
            if idx_alerts != -1:
                if self._last_alerts_count is not None:
                    self.tabs.setTabText(idx_alerts, tr("tabs_main.dashboard.alerts_count", count=self._last_alerts_count))
                else:
                    self.tabs.setTabText(idx_alerts, tr("tabs_main.dashboard.alerts"))

    def retranslate_ui(self):
        rtl = is_rtl()
        direction = Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)
        for d in (self.date_from, self.date_to):
            d.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            d.setDisplayFormat("yyyy-MM-dd")
            d.setStyleSheet(
                "QDateEdit { background: #FFFFFF; padding: 4px 26px 4px 8px; border: 1px solid #CBD5E1; border-radius: 6px; min-height: 22px; }"
                "QDateEdit::drop-down { subcontrol-origin: border; subcontrol-position: center right; width: 24px; border: none; background: transparent; }"
            )

        self.lbl_from.setText(tr("dashboard.toolbar.from_label"))
        self.lbl_to.setText(tr("dashboard.toolbar.to_label"))
        if not self._is_refreshing:
            self.btn_refresh.setText(tr("dashboard.toolbar.refresh"))
            self.btn_refresh.setToolTip("")
        else:
            self.btn_refresh.setText(tr("dashboard.toolbar.loading"))
            self.btn_refresh.setToolTip(tr("dashboard.toolbar.refreshing_tooltip"))

        self.retranslate_tab_titles()

    def _set_refreshing_state(self, active: bool) -> None:
        self._is_refreshing = bool(active)
        set_loading(getattr(self, "_loading_bar", None), active)
        if active:
            self.btn_refresh.setToolTip(tr("dashboard.toolbar.refreshing_tooltip"))
            self.btn_refresh.setText(tr("dashboard.toolbar.loading"))
        else:
            self.btn_refresh.setToolTip("")
            self.btn_refresh.setText(tr("dashboard.toolbar.refresh"))

    def _on_tab_changed(self, idx: int) -> None:
        if not shiboken6.isValid(self) or not self.isVisible():
            return
        widget = self.tabs.widget(idx)
        if widget is self.page_overview and self._overview_dirty:
            self._refresh_overview_async()
        elif widget is self.page_alerts and self._alerts_dirty:
            self._refresh_alerts_async()
        elif widget is self.page_monthly_profit:
            if hasattr(self.page_monthly_profit, "refresh_if_dirty"):
                self.page_monthly_profit.refresh_if_dirty()

    def refresh_all(self):
        if not shiboken6.isValid(self):
            return
        if hasattr(self, "_init_timer") and self._init_timer.isActive():
            self._init_timer.stop()

        d_from = self.date_from.date()
        d_to = self.date_to.date()

        # Sync period dates on MonthlyProfitTab without blocking or eagerly querying while hidden
        if hasattr(self, "page_monthly_profit"):
            self.page_monthly_profit.set_period_dates(d_from, d_to, refresh_now=False)

        # Mark all tabs dirty; only fetch the currently active tab asynchronously
        self._overview_dirty = True
        self._alerts_dirty = True
        if hasattr(self, "page_monthly_profit") and hasattr(self.page_monthly_profit, "mark_dirty"):
            self.page_monthly_profit.mark_dirty()

        current_widget = self.tabs.currentWidget() if self.tabs.count() > 0 else None
        if current_widget is self.page_monthly_profit:
            cancel_async(self, "dashboard_overview")
            cancel_async(self, "dashboard_alerts")
            self._set_refreshing_state(False)
            self.page_monthly_profit.refresh(sync_years=True)
        elif current_widget is self.page_alerts:
            cancel_async(self, "dashboard_overview")
            self._refresh_alerts_async()
        else:
            cancel_async(self, "dashboard_alerts")
            self._refresh_overview_async()

    def _refresh_overview_async(self) -> None:
        if not shiboken6.isValid(self):
            return
        stats = getattr(self.data_manager, "stats", None)
        if stats is None:
            self._overview_dirty = False
            self._set_refreshing_state(False)
            return

        # Read all Qt widget values on the main thread before spawning worker
        d_from = self.date_from.date()
        d_to = self.date_to.date()
        d1_str = d_from.toString("yyyy-MM-dd")
        d2_str = d_to.toString("yyyy-MM-dd")

        charts = self.page_overview.charts_section
        charts.set_global_dates(d_from, d_to)
        chart_start, chart_end = charts._get_active_date_range()
        chart_s_str = chart_start.strftime("%Y-%m-%d")
        chart_e_str = chart_end.strftime("%Y-%m-%d")

        def _fetch():
            stats_summary = stats.get_kpi_summary()
            consumption_data = stats.get_detailed_consumption_report(d1_str, d2_str) or []
            total_qty = sum(float(i.get("total_qty_consumed", 0)) for i in consumption_data)
            total_val = sum(float(i.get("total_cost_ttc", 0)) for i in consumption_data)
            cons_trend = stats.get_consumption_trend(chart_s_str, chart_e_str) or []
            rec_trend = stats.get_reception_trend(chart_s_str, chart_e_str) or []
            return {
                "stats_summary": stats_summary,
                "total_qty": total_qty,
                "total_val": total_val,
                "cons_trend": cons_trend,
                "rec_trend": rec_trend,
            }

        def _on_success(payload):
            self._overview_dirty = False
            self.page_overview.kpi_section.update_data(
                payload["stats_summary"],
                payload["total_qty"],
                payload["total_val"],
            )
            self.page_overview.charts_section.apply_fetched_trends(
                payload["cons_trend"],
                payload["rec_trend"],
                stats_manager=stats,
                global_start_date=d_from,
                global_end_date=d_to,
            )

        def _on_error(e):
            logging.error(f"Dashboard Refresh Error: {e}", exc_info=True)
            if self.isVisible():
                QMessageBox.warning(
                    self,
                    tr("common.error"),
                    tr("dashboard.messages.refresh_error", error=str(e)),
                )

        run_async(
            self,
            "dashboard_overview",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=self._set_refreshing_state,
        )

    def _refresh_alerts_async(self) -> None:
        if not shiboken6.isValid(self):
            return
        stats = getattr(self.data_manager, "stats", None)
        if stats is None:
            self._alerts_dirty = False
            self._set_refreshing_state(False)
            return

        def _fetch():
            raw_alerts = stats.get_active_alerts() or []
            return [alert for alert in raw_alerts if is_stock_alert(alert)]

        def _on_success(alerts):
            self._alerts_dirty = False
            self.page_alerts.update_alerts(alerts)
            self._last_alerts_count = len(alerts)
            idx_alerts = self.tabs.indexOf(self.page_alerts)
            if idx_alerts != -1:
                crit_count = sum(1 for a in alerts if a.get("Criticality") == "High")
                self.tabs.setTabText(idx_alerts, tr("tabs_main.dashboard.alerts_count", count=len(alerts)))
                if crit_count > 0:
                    self.tabs.tabBar().setTabTextColor(idx_alerts, QColor("#c0392b"))
                else:
                    self.tabs.tabBar().setTabTextColor(idx_alerts, QColor("#27ae60"))

        def _on_error(e):
            logging.error(f"Dashboard Alerts Refresh Error: {e}", exc_info=True)
            if self.isVisible():
                QMessageBox.warning(
                    self,
                    tr("common.error"),
                    tr("dashboard.messages.refresh_error", error=str(e)),
                )

        run_async(
            self,
            "dashboard_alerts",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=self._set_refreshing_state,
        )