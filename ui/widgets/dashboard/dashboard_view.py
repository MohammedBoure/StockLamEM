# ui/widgets/dashboard/dashboard_view.py

import logging
import gc
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, 
                               QPushButton, QDateEdit, QLabel, QFrame, QTabWidget, QApplication)
from PySide6.QtCore import QDate, QSize, Qt
from PySide6.QtGui import QColor

from i18n import get_translator, is_rtl, tr
from ui.icons import get_duotone_icon

try:
    import matplotlib.pyplot as plt
except ImportError:
    plt = None

from .overview_tab import OverviewTab 
from .alerts_section import AlertsSection, is_stock_alert
from .consumption_reports import ConsumptionReportSection
from .statistics_tabs import StockValuationTab, WasteAnalysisTab
from .family_reception_tab import FamilyReceptionTab
from .monthly_profit_tab import MonthlyProfitTab

class DashboardTab(QWidget):
    def __init__(self, data_manager):
        super().__init__()
        self.data_manager = data_manager
        self._last_alerts_count = None
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

        # التحديث الأولي
        from PySide6.QtCore import QTimer
        QTimer.singleShot(100, self.refresh_all)

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # --- Toolbar ---
        toolbar = QFrame()
        toolbar.setObjectName("DashboardToolbar")
        from ui.theme_tokens import (
            PRIMARY_CTA_QSS, BORDER_HAIRLINE, BORDER_CONTROL, CARD_BG, TEXT_PRIMARY, FLAT_SUBTABS_QSS,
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
            d.setMinimumWidth(134)
            d.setMinimumHeight(34)
            d.setStyleSheet(
                f"QDateEdit {{ background: #FFFFFF; padding: 4px 26px 4px 8px; border: 1px solid {BORDER_CONTROL}; border-radius: 6px; min-height: 22px; }}"
                "QDateEdit::drop-down { subcontrol-origin: border; subcontrol-position: center right; width: 24px; border: none; background: transparent; }"
            )

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(get_duotone_icon("refresh_white", 15))
        self.btn_refresh.setIconSize(QSize(15, 15))
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.setMinimumHeight(34)
        self.btn_refresh.setStyleSheet(PRIMARY_CTA_QSS)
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
        self.page_family_reception = FamilyReceptionTab(self.data_manager)
        self.page_valuation = StockValuationTab()
        self.page_consumption = ConsumptionReportSection(self.data_manager.stats if hasattr(self.data_manager, 'stats') else None)
        self.page_waste = WasteAnalysisTab()
        self.page_alerts = AlertsSection()

        content_layout.addWidget(self.tabs)
        main_layout.addWidget(content_container)

    def retranslate_tab_titles(self):
        tab_keys = (
            (getattr(self, "page_overview", None), "tabs_main.dashboard.overview"),
            (getattr(self, "page_monthly_profit", None), "tabs_main.dashboard.monthly_profit"),
            (getattr(self, "page_family_reception", None), "tabs_main.dashboard.family_reception"),
            (getattr(self, "page_consumption", None), "tabs_main.dashboard.consumption"),
            (getattr(self, "page_valuation", None), "tabs_main.dashboard.valuation"),
            (getattr(self, "page_waste", None), "tabs_main.dashboard.waste"),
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
        d_pad = "4px 8px 4px 26px" if rtl else "4px 26px 4px 8px"
        d_pos = "center left" if rtl else "center right"
        for d in (self.date_from, self.date_to):
            d.setStyleSheet(
                f"QDateEdit {{ background: #FFFFFF; padding: {d_pad}; border: 1px solid #CBD5E1; border-radius: 6px; min-height: 22px; }}"
                f"QDateEdit::drop-down {{ subcontrol-origin: border; subcontrol-position: {d_pos}; width: 24px; border: none; background: transparent; }}"
            )

        self.lbl_from.setText(tr("dashboard.toolbar.from_label"))
        self.lbl_to.setText(tr("dashboard.toolbar.to_label"))
        if self.btn_refresh.isEnabled():
            self.btn_refresh.setText(tr("dashboard.toolbar.refresh"))
            self.btn_refresh.setToolTip("")
        else:
            self.btn_refresh.setText(tr("dashboard.toolbar.loading"))
            self.btn_refresh.setToolTip(tr("dashboard.toolbar.refreshing_tooltip"))

        self.retranslate_tab_titles()

    def refresh_all(self):
        if not self.btn_refresh.isEnabled(): return
        self.btn_refresh.setEnabled(False)
        self.btn_refresh.setToolTip(tr("dashboard.toolbar.refreshing_tooltip"))
        self.btn_refresh.setText(tr("dashboard.toolbar.loading"))
        QApplication.processEvents()

        if plt: plt.close('all')
        gc.collect()

        d1_str = self.date_from.date().toString("yyyy-MM-dd")
        d2_str = self.date_to.date().toString("yyyy-MM-dd")

        try:
            # --- جلب البيانات ---
            stats_summary = self.data_manager.stats.get_kpi_summary()
            consumption_data = self.data_manager.stats.get_detailed_consumption_report(d1_str, d2_str)
            total_qty = sum(float(i.get('total_qty_consumed', 0)) for i in consumption_data)
            total_val = sum(float(i.get('total_cost_ttc', 0)) for i in consumption_data)
            
            # 1. تحديث الصفحة المجمعة (KPIs + Charts)
            # نصل إلى الأقسام الداخلية عبر page_overview
            self.page_overview.kpi_section.update_data(stats_summary, total_qty, total_val)
            
            # [تعديل] جلب بيانات المصاريف (Consommation) والمداخيل (Réception)
            cons_trend = self.data_manager.stats.get_consumption_trend(d1_str, d2_str)
            rec_trend = self.data_manager.stats.get_reception_trend(d1_str, d2_str)
            
            # [تعديل] تمرير البيانات (المصاريف + المداخيل) للمبيان
            self.page_overview.charts_section.update_charts(
                cons_trend, rec_trend, 
                stats_manager=self.data_manager.stats if hasattr(self.data_manager, 'stats') else None,
                global_start_date=self.date_from.date(),
                global_end_date=self.date_to.date()
            )
            
            # 2. التبويبات الأخرى
            if hasattr(self, "page_monthly_profit"):
                self.page_monthly_profit.set_period_dates(self.date_from.date(), self.date_to.date(), refresh_now=True)
            self.page_valuation.refresh(self.data_manager.stats)
            self.page_consumption.update_params(self.date_from.date(), self.date_to.date())
            self.page_consumption.refresh_report()
            self.page_waste.refresh(self.data_manager.stats, d1_str, d2_str)
            
            alerts = self.data_manager.stats.get_active_alerts()
            alerts = [alert for alert in alerts if is_stock_alert(alert)]
            self.page_alerts.update_alerts(alerts)

            self._last_alerts_count = len(alerts)
            idx_alerts = self.tabs.indexOf(self.page_alerts)
            if idx_alerts != -1:
                crit_count = sum(1 for a in alerts if a.get('Criticality') == 'High')
                self.tabs.setTabText(idx_alerts, tr("tabs_main.dashboard.alerts_count", count=len(alerts)))
                if crit_count > 0:
                    self.tabs.tabBar().setTabTextColor(idx_alerts, QColor("#c0392b"))
                else:
                    self.tabs.tabBar().setTabTextColor(idx_alerts, QColor("#27ae60"))
        except Exception as e:
            logging.error(f"Dashboard Refresh Error: {e}", exc_info=True)
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, tr("common.error"), tr("dashboard.messages.refresh_error", error=str(e)))
        
        finally:
            self.btn_refresh.setEnabled(True)
            self.btn_refresh.setToolTip("")
            self.btn_refresh.setText(tr("dashboard.toolbar.refresh"))
            gc.collect()