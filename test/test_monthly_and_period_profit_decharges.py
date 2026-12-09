# -*- coding: utf-8 -*-
"""
Unit tests for Décharges deduction in Monthly & Period Profit reports
(StatisticsManager + MonthlyProfitTab).
"""

from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from database.statistics_manager import StatisticsManager


def _get_app():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_mock_db(sales_rows, decharge_rows):
    cursor = MagicMock()
    cursor.fetchall.side_effect = [sales_rows, decharge_rows]
    conn = MagicMock()
    conn.cursor.return_value = cursor

    @contextmanager
    def _get_db_connection():
        yield conn

    db = MagicMock()
    db.get_db_connection.side_effect = _get_db_connection
    return db, cursor


def test_monthly_profit_report_deducts_active_decharges():
    sales_rows = [
        {"month": 3, "revenue": 10000.0, "avg_cost": 6000.0, "gross_profit": 4000.0, "units_sold": 5.0, "sales_count": 2},
    ]
    decharge_rows = [
        {"m_num": 3, "decharges": 1500.0},
        {"m_num": 4, "decharges": 500.0},
    ]
    db, cursor = _make_mock_db(sales_rows, decharge_rows)
    stats = StatisticsManager(db)

    result = stats.get_monthly_profit_report(2026)

    assert len(result) == 12
    march = result[2]
    assert march["month"] == 3
    assert march["revenue"] == 10000.0
    assert march["avg_cost"] == 6000.0
    assert march["decharges"] == 1500.0
    assert march["profit"] == 2500.0  # 10000 - 6000 - 1500

    april = result[3]
    assert april["month"] == 4
    assert april["decharges"] == 500.0
    assert april["profit"] == -500.0

    # Ensure query filters only ACTIVE décharges
    decharge_sql = cursor.execute.call_args_list[1][0][0]
    assert "Status = 'ACTIVE'" in decharge_sql


def test_period_profit_report_deducts_decharges_per_day():
    sales_rows = [
        {"d_str": "2026-11-10", "revenue": 8000.0, "avg_cost": 5000.0, "gross_profit": 3000.0, "units_sold": 2.0, "sales_count": 1},
    ]
    decharge_rows = [
        {"d_str": "2026-11-10", "decharges": 1200.0},
        {"d_str": "2026-11-11", "decharges": 400.0},
    ]
    db, _ = _make_mock_db(sales_rows, decharge_rows)
    stats = StatisticsManager(db)

    result = stats.get_period_profit_report("2026-11-01", "2026-11-30")

    assert len(result) == 2
    assert result[0]["date"] == "2026-11-10"
    assert result[0]["decharges"] == 1200.0
    assert result[0]["profit"] == 1800.0  # 8000 - 5000 - 1200
    assert result[1]["date"] == "2026-11-11"
    assert result[1]["decharges"] == 400.0
    assert result[1]["profit"] == -400.0


def test_monthly_profit_tab_displays_decharges_in_year_and_period_modes():
    QtCore = pytest.importorskip("PySide6.QtCore")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from ui.widgets.dashboard.monthly_profit_tab import MonthlyProfitTab

    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])

    stats = MagicMock()
    stats.get_available_profit_years.return_value = [2026]
    stats.get_monthly_profit_report.return_value = [
        {
            "month": m,
            "revenue": 10000.0 if m == 1 else 0.0,
            "avg_cost": 6000.0 if m == 1 else 0.0,
            "decharges": 1000.0 if m == 1 else 0.0,
            "gross_profit": 4000.0 if m == 1 else 0.0,
            "profit": 3000.0 if m == 1 else 0.0,
            "units_sold": 2.0 if m == 1 else 0.0,
            "sales_count": 1 if m == 1 else 0,
        }
        for m in range(1, 13)
    ]
    stats.get_period_profit_report.return_value = [
        {
            "date": "2026-11-10",
            "revenue": 5000.0,
            "avg_cost": 3000.0,
            "decharges": 500.0,
            "gross_profit": 2000.0,
            "profit": 1500.0,
            "units_sold": 1.0,
            "sales_count": 1,
        }
    ]

    dm = MagicMock()
    dm.stats = stats

    tab = MonthlyProfitTab(dm)
    tab.refresh()

    assert tab.table.columnCount() == 8
    assert tab.table.horizontalHeaderItem(5).text() == "Décharges"
    assert "3 000" in tab.lbl_kpi_profit.text() or "3,000" in tab.lbl_kpi_profit.text()
    assert "1 000" in tab.lbl_kpi_dech.text() or "1,000" in tab.lbl_kpi_dech.text()

    # Switch to Period mode
    tab.set_period_dates(QtCore.QDate(2026, 11, 1), QtCore.QDate(2026, 11, 30))
    tab.btn_mode_period.click()

    assert tab.table.horizontalHeaderItem(0).text() == "Date"
    assert tab.table.rowCount() == 2  # 1 day + total row
    assert "1 500" in tab.lbl_kpi_profit.text() or "1,500" in tab.lbl_kpi_profit.text()
    assert "500" in tab.lbl_kpi_dech.text()


def test_monthly_profit_tab_rtl_bidi_titleless_chart_and_unclipped_controls():
    """Verify chart has no redundant title, RTL BiDi isolates keep DA/% unsplit, and controls never clip."""
    import os
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QComboBox, QDateEdit, QDoubleSpinBox, QLineEdit, QPushButton, QWidget
    from i18n import get_language, set_language
    from ui.widgets.dashboard.monthly_profit_tab import MonthlyProfitTab

    app = QApplication.instance()
    if app is None:
        app = QApplication([])

    stats = MagicMock()
    stats.get_available_profit_years.return_value = [2026]
    stats.get_monthly_profit_report.return_value = [
        {
            "month": m,
            "revenue": 136761.42 if m == 7 else (15980.0 if m == 9 else 0.0),
            "avg_cost": 220265.04 if m == 7 else (3925.85 if m == 9 else 0.0),
            "decharges": 0.0,
            "gross_profit": -83503.62 if m == 7 else (12054.15 if m == 9 else 0.0),
            "profit": -83503.62 if m == 7 else (12054.15 if m == 9 else 0.0),
            "units_sold": 10.0 if m == 7 else (2.0 if m == 9 else 0.0),
            "sales_count": 10 if m == 7 else (2 if m == 9 else 0),
        }
        for m in range(1, 13)
    ]
    dm = MagicMock()
    dm.stats = stats

    prev_qss = app.styleSheet()
    prev_lang = get_language()
    prev_dir = app.layoutDirection()
    try:
        qss_path = os.path.join(os.path.dirname(__file__), "..", "ui", "styles.qss")
        with open(qss_path, "r", encoding="utf-8") as fh:
            app.setStyleSheet(fh.read())
        set_language("ar")
        app.setLayoutDirection(Qt.RightToLeft)

        tab = MonthlyProfitTab(dm)
        tab.setProperty("rtl", True)
        tab.resize(1100, 720)
        tab.show()
        tab.refresh()
        app.processEvents()

        # Chart should not waste vertical space with a redundant title
        if tab._figure is not None and tab._figure.axes:
            assert tab._figure.axes[0].get_title() == ""

        # RTL numbers and percentages must be LTR-isolated so grouped thousands/signs never split
        assert "\u2066136 761,42 DA\u2069" in tab.table.item(6, 3).text()
        assert "\u2066-83 503,62 DA\u2069" in tab.table.item(6, 6).text()
        assert "\u2066-61.1 %\u2069" in tab.table.item(6, 7).text()
        assert "\u206612 054,15 DA\u2069" in tab.lbl_kpi_best.text()

        # All 12 months + total row fit cleanly without nested double scroll
        assert tab.table.rowCount() == 13
        assert tab.table.height() >= 500

        # Zero vertically clipped interactive controls in both Year and Period modes
        for switch_mode in ("year", "period"):
            tab._set_mode(switch_mode)
            app.processEvents()
            for ch in tab.findChildren(QWidget):
                if (
                    isinstance(ch, (QComboBox, QLineEdit, QDateEdit, QDoubleSpinBox, QPushButton))
                    and ch.objectName() != "qt_spinbox_lineedit"
                    and not ch.isHidden()
                ):
                    sh = ch.sizeHint().height()
                    assert ch.height() >= sh, f"Clipped {type(ch).__name__} in {switch_mode}: h={ch.height()} < sh={sh}"
                    assert ch.maximumHeight() >= sh
        tab.deleteLater()
    finally:
        app.setStyleSheet(prev_qss)
        set_language(prev_lang)
        app.setLayoutDirection(prev_dir)
