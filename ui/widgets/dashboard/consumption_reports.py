import logging
from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem, 
    QHeaderView, QHBoxLayout, QComboBox, QLineEdit
)
from PySide6.QtCore import Qt, QDate, QTimer
from PySide6.QtGui import QColor, QFont

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money, format_quantity


class ConsumptionReportSection(QFrame):
    def __init__(self, stats_manager):
        super().__init__()
        self.stats_manager = stats_manager
        self.d_from = QDate.currentDate().addDays(-30)
        self.d_to = QDate.currentDate()

        # مؤقت للبحث لتجنب كثرة الاستعلامات عند الكتابة السريعة
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(300)
        self.search_timer.timeout.connect(self.refresh_report)

        self.setStyleSheet("background: white; border: none;")
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        from ui.theme_tokens import (
            CARD_BG, TEXT_PRIMARY, INPUT_QSS, COMBO_QSS, CLEAN_TABLE_QSS,
        )
        # --- 1. شريط العنوان ونوع التقرير ---
        top_bar = QHBoxLayout()
        self.header_lbl = QLabel()
        self.header_lbl.setStyleSheet(f"font-weight: 700; font-size: 15px; color: {TEXT_PRIMARY};")

        self.filter_type = QComboBox()
        self.filter_type.addItem(tr("dashboard.consumption.type_consumed"), "consumed")
        self.filter_type.addItem(tr("dashboard.consumption.type_waste"), "waste")
        self.filter_type.setFixedWidth(220)
        self.filter_type.setMinimumHeight(32)
        self.filter_type.setStyleSheet(COMBO_QSS)
        self.filter_type.currentIndexChanged.connect(self.refresh_report)

        top_bar.addWidget(self.header_lbl)
        top_bar.addStretch()
        top_bar.addWidget(self.filter_type)
        layout.addLayout(top_bar)

        # --- 2. شريط الفلاتر التفصيلية (العائلة، الماركة، والبحث باسم المنتج) ---
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(8)

        self.combo_family = QComboBox()
        self.combo_family.setMinimumWidth(160)
        self.combo_family.setMinimumHeight(32)
        self.combo_family.setStyleSheet(COMBO_QSS)
        self.combo_family.currentIndexChanged.connect(self.refresh_report)

        self.combo_manuf = QComboBox()
        self.combo_manuf.setMinimumWidth(160)
        self.combo_manuf.setMinimumHeight(32)
        self.combo_manuf.setStyleSheet(COMBO_QSS)
        self.combo_manuf.currentIndexChanged.connect(self.refresh_report)

        self.search_input = QLineEdit()
        self.search_input.setMinimumHeight(32)
        self.search_input.setStyleSheet(INPUT_QSS)
        self.search_input.textChanged.connect(self.on_search_text_changed)

        self.lbl_family = QLabel()
        self.lbl_manuf = QLabel()
        filter_bar.addWidget(self.lbl_family)
        filter_bar.addWidget(self.combo_family)
        filter_bar.addWidget(self.lbl_manuf)
        filter_bar.addWidget(self.combo_manuf)
        filter_bar.addWidget(self.search_input, stretch=1)

        layout.addLayout(filter_bar)

        # --- 3. جدول البيانات ---
        self.table = QTableWidget()
        self.table.setColumnCount(5)

        self.table.setSortingEnabled(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents if False else QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        layout.addWidget(self.table)

        # تحميل خيارات العائلات والمصنعين
        self.load_filter_options()

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)

        self.header_lbl.setText(tr("dashboard.consumption.title"))
        self.filter_type.blockSignals(True)
        if self.filter_type.count() >= 2:
            self.filter_type.setItemText(0, tr("dashboard.consumption.type_consumed"))
            self.filter_type.setItemText(1, tr("dashboard.consumption.type_waste"))
        self.filter_type.blockSignals(False)

        self.lbl_family.setText(tr("dashboard.consumption.family_label"))
        self.lbl_manuf.setText(tr("dashboard.consumption.brand_label"))
        self.search_input.setPlaceholderText(tr("dashboard.consumption.search_placeholder"))

        if self.combo_family.count() > 0:
            self.combo_family.setItemText(0, tr("dashboard.consumption.all_families"))
        if self.combo_manuf.count() > 0:
            self.combo_manuf.setItemText(0, tr("dashboard.consumption.all_brands"))

        self.table.setHorizontalHeaderLabels([
            tr("dashboard.consumption.col_designation"),
            tr("dashboard.consumption.col_family"),
            tr("dashboard.consumption.col_brand"),
            tr("dashboard.consumption.col_qty"),
            tr("dashboard.consumption.col_cost"),
        ])

    def load_filter_options(self):
        # 1. تحميل العائلات
        self.combo_family.blockSignals(True)
        self.combo_family.clear()
        self.combo_family.addItem(tr("dashboard.consumption.all_families"), None)
        try:
            families = self.stats_manager.get_all_families()
            for f in families:
                self.combo_family.addItem(f['Family_Name'], f['Family_ID'])
        except Exception as e:
            logging.error(f"Error loading families options in consumption report: {e}")
        self.combo_family.blockSignals(False)

        # 2. تحميل الماركات (المصنعين)
        self.combo_manuf.blockSignals(True)
        self.combo_manuf.clear()
        self.combo_manuf.addItem(tr("dashboard.consumption.all_brands"), None)
        try:
            manufacturers = self.stats_manager.get_all_manufacturers()
            for m in manufacturers:
                self.combo_manuf.addItem(m['Manuf_Name'], m['Manuf_ID'])
        except Exception as e:
            logging.error(f"Error loading manufacturers options in consumption report: {e}")
        self.combo_manuf.blockSignals(False)

    def on_search_text_changed(self):
        self.search_timer.start()

    def update_params(self, d1, d2):
        self.d_from = d1
        self.d_to = d2
        self.refresh_report()

    def refresh_report(self):
        self.table.setSortingEnabled(False)
        report_type = "consumed" if self.filter_type.currentIndex() == 0 else "waste"

        family_id = self.combo_family.currentData()
        manuf_id = self.combo_manuf.currentData()
        txt = self.search_input.text().strip()
        search_text = txt if txt else None

        data = self.stats_manager.get_detailed_consumption_report(
            self.d_from.toString("yyyy-MM-dd"),
            self.d_to.toString("yyyy-MM-dd"),
            report_type=report_type,
            family_id=family_id,
            manuf_id=manuf_id,
            search_text=search_text
        )

        self.table.setRowCount(0)

        for row, r in enumerate(data):
            self.table.insertRow(row)

            # 0. Désignation
            self.table.setItem(row, 0, QTableWidgetItem(str(r.get('Product_Name', '-'))))

            # 1. Famille
            self.table.setItem(row, 1, QTableWidgetItem(str(r.get('Family_Name', '-'))))

            # 2. Marque
            self.table.setItem(row, 2, QTableWidgetItem(str(r.get('Manuf_Name', '-'))))

            # 3. Qté (Unité Stock)
            unit = str(r.get('Stock_Unit') or tr("dashboard.consumption.default_unit"))
            qty_str = format_quantity(r.get('total_qty_stock', 0), unit)
            qty_item = QTableWidgetItem(qty_str)
            qty_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 3, qty_item)

            # 4. Coût Total (TTC)
            cost_val = r.get('total_cost_ttc', 0)
            val_item = QTableWidgetItem(format_money(cost_val, "DA"))
            val_item.setTextAlignment(Qt.AlignCenter)
            val_item.setForeground(QColor("#007572"))
            val_item.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            self.table.setItem(row, 4, val_item)

        self.table.setSortingEnabled(True)
