import logging
from PySide6.QtWidgets import (QFrame, QVBoxLayout, QTableWidget, QTableWidgetItem, 
                               QHeaderView, QHBoxLayout, QLabel, QLineEdit,
                               QComboBox, QDialog, QTextEdit, QDialogButtonBox)
from PySide6.QtGui import QColor, QFont, QBrush, QIcon, QCursor
from PySide6.QtCore import Qt

from i18n import get_translator, is_rtl, tr

def is_stock_alert(alert_data):
    """Return True when an alert represents a low-stock condition."""
    return (
        isinstance(alert_data, dict)
        and "stock" in str(alert_data.get("Type", "")).lower()
    )

# =====================================================================
# 1. نافذة التفاصيل المنبثقة (Dialog)
# =====================================================================
class AlertDetailDialog(QDialog):
    def __init__(self, alert_data, math_explanation, parent=None):
        super().__init__(parent)
        self.alert_data = alert_data or {}
        self.math_explanation = math_explanation
        self.setObjectName("AlertDetailDialog")
        self.setMinimumSize(500, 400)
        from ui.theme_tokens import CARD_BG, SUBTLE_BG, BORDER_HAIRLINE, TEXT_PRIMARY, TEXT_BODY, PRIMARY_CTA_QSS
        self.setStyleSheet(f"""
            QDialog#AlertDetailDialog {{ background-color: {CARD_BG}; }}
            QDialog#AlertDetailDialog QLabel {{ font-size: 13px; color: {TEXT_PRIMARY}; border: none; background: transparent; }}
            QDialog#AlertDetailDialog QTextEdit {{
                background-color: {SUBTLE_BG};
                border: 1px solid {BORDER_HAIRLINE};
                border-radius: 8px;
                padding: 10px;
                font-family: Consolas, 'Courier New', monospace;
                font-size: 12.5px;
                color: {TEXT_BODY};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(15)

        # --- معلومات المنتج الأساسية ---
        info_layout = QVBoxLayout()
        self.lbl_title = QLabel()
        self.lbl_title.setFont(QFont("Segoe UI", 12))
        info_layout.addWidget(self.lbl_title)
        
        self.lbl_meta = QLabel()
        info_layout.addWidget(self.lbl_meta)
        
        self.type_lbl = QLabel()
        crit_color = "#c0392b" if self.alert_data.get('Criticality') == 'High' else "#d35400"
        self.type_lbl.setStyleSheet(f"color: {crit_color}; font-size: 14px;")
        info_layout.addWidget(self.type_lbl)
        
        layout.addLayout(info_layout)

        # --- قسم الشرح الرياضي ---
        self.lbl_math_hdr = QLabel()
        layout.addWidget(self.lbl_math_hdr)
        
        txt_details = QTextEdit()
        txt_details.setReadOnly(True)
        txt_details.setPlainText(math_explanation)
        layout.addWidget(txt_details)

        # --- زر الإغلاق ---
        btn_box = QDialogButtonBox(QDialogButtonBox.Close)
        btn_box.rejected.connect(self.reject)
        self.close_btn = btn_box.button(QDialogButtonBox.Close)
        self.close_btn.setMinimumHeight(34)
        self.close_btn.setStyleSheet(PRIMARY_CTA_QSS)
        self.close_btn.setCursor(QCursor(Qt.PointingHandCursor))
        layout.addWidget(btn_box)

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)

        prod_name = self.alert_data.get('Product') or tr("dashboard.common.unknown")
        self.setWindowTitle(tr("dashboard.alerts.detail_title", product=prod_name))
        self.lbl_title.setText(f"<b>{tr('dashboard.alerts.product_label')}</b> {self.alert_data.get('Product')}")
        self.lbl_meta.setText(
            f"<b>{tr('dashboard.alerts.family_label')}</b> {self.alert_data.get('Family')} | "
            f"<b>{tr('dashboard.alerts.brand_label')}</b> {self.alert_data.get('Brand')}"
        )
        self.type_lbl.setText(f"<b>{tr('dashboard.alerts.type_label')}</b> {self.alert_data.get('Type')}")
        self.lbl_math_hdr.setText(f"<b>{tr('dashboard.alerts.math_header')}</b>")
        self.close_btn.setText(tr("common.close"))


# =====================================================================
# 2. الواجهة الرئيسية للتنبيهات
# =====================================================================
class AlertsSection(QFrame):
    def __init__(self, data_manager=None):
        super().__init__()
        self.all_data = [] 
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        self.setObjectName("AlertsSection")
        from ui.theme_tokens import CARD_BG, BORDER_HAIRLINE, INPUT_QSS, COMBO_QSS, CLEAN_TABLE_QSS
        self.setStyleSheet(f"""
            QFrame#AlertsSection {{ background: {CARD_BG}; border-radius: 10px; border: 1px solid {BORDER_HAIRLINE}; }}
            QFrame#AlertsSection QLabel {{ border: none; background: transparent; }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        # --- Filtres de recherche ---

        filters_layout = QHBoxLayout()
        self.search_box = QLineEdit()
        self.search_box.setFixedWidth(210)
        self.search_box.setMinimumHeight(34)
        self.search_box.setStyleSheet(INPUT_QSS)
        self.search_box.textChanged.connect(self.refresh_table_view)
        
        self.combo_fam = QComboBox()
        self.combo_fam.addItem(tr("dashboard.alerts.all_families"), None)
        self.combo_fam.setFixedWidth(180)
        self.combo_fam.setMinimumHeight(34)
        self.combo_fam.setStyleSheet(COMBO_QSS)
        self.combo_fam.currentIndexChanged.connect(self.refresh_table_view)
        
        self.combo_brand = QComboBox()
        self.combo_brand.addItem(tr("dashboard.alerts.all_brands"), None)
        self.combo_brand.setFixedWidth(180)
        self.combo_brand.setMinimumHeight(34)
        self.combo_brand.setStyleSheet(COMBO_QSS)
        self.combo_brand.currentIndexChanged.connect(self.refresh_table_view)

        self.lbl_fam = QLabel()
        self.lbl_brand = QLabel()
        filters_layout.addWidget(self.search_box)
        filters_layout.addWidget(self.lbl_fam)
        filters_layout.addWidget(self.combo_fam)
        filters_layout.addWidget(self.lbl_brand)
        filters_layout.addWidget(self.combo_brand)
        filters_layout.addStretch()
        layout.addLayout(filters_layout)

        # --- الجدول ---
        self.table = QTableWidget()
        self.table.setColumnCount(4) 
        self.table.setAlternatingRowColors(False) 
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        
        # ربط حدث الضغط المزدوج
        self.table.cellDoubleClicked.connect(self.on_row_double_clicked)
        
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)       
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents) 
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents) 
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents) 
        
        layout.addWidget(self.table)

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)

        self.search_box.setPlaceholderText(tr("dashboard.alerts.search_placeholder"))
        self.lbl_fam.setText(tr("dashboard.alerts.filter_family"))
        self.lbl_brand.setText(tr("dashboard.alerts.filter_brand"))

        if self.combo_fam.count() > 0:
            self.combo_fam.setItemText(0, tr("dashboard.alerts.all_families"))
        if self.combo_brand.count() > 0:
            self.combo_brand.setItemText(0, tr("dashboard.alerts.all_brands"))

        self.table.setHorizontalHeaderLabels([
            tr("dashboard.alerts.col_product"),
            tr("dashboard.alerts.col_family"),
            tr("dashboard.alerts.col_brand"),
            tr("dashboard.alerts.col_qty"),
        ])

        if self.all_data:
            self.refresh_table_view()

    # =====================================================================
    # مولد الشرح الرياضي للتلميحات (ToolTips) والنافذة (Dialog)
    # =====================================================================
    def generate_math_explanation(self, alert_data):
        details = alert_data.get('Details', '')
        total_qty = alert_data.get('TotalQty', 0)
        return tr("dashboard.alerts.math_explanation", details=details, total_qty=total_qty)

    # =====================================================================
    # وظائف التحكم والجدول
    # =====================================================================
    def update_filters_lists(self):
        current_fam = self.combo_fam.currentData()
        current_brand = self.combo_brand.currentData()
        
        self.combo_fam.blockSignals(True)
        self.combo_brand.blockSignals(True)
        
        self.combo_fam.clear()
        self.combo_brand.clear()
        
        self.combo_fam.addItem(tr("dashboard.alerts.all_families"), None)
        self.combo_brand.addItem(tr("dashboard.alerts.all_brands"), None)
        
        fams = sorted(list(set(a.get('Family') for a in self.all_data if a.get('Family'))))
        brands = set()
        for a in self.all_data:
            b_list = a.get('Brand', '').split(',')
            for b in b_list:
                b = b.strip()
                if b: brands.add(b)
        brands = sorted(list(brands))
        
        for f in fams:
            self.combo_fam.addItem(f, f)
        for b in brands:
            self.combo_brand.addItem(b, b)
        
        if current_fam is not None:
            idx_f = self.combo_fam.findData(current_fam)
            if idx_f >= 0:
                self.combo_fam.setCurrentIndex(idx_f)
        if current_brand is not None:
            idx_b = self.combo_brand.findData(current_brand)
            if idx_b >= 0:
                self.combo_brand.setCurrentIndex(idx_b)
        
        self.combo_fam.blockSignals(False)
        self.combo_brand.blockSignals(False)

    def update_alerts(self, alerts_data):
        """يتم استدعاؤها من المكون الأب عند جلب البيانات الجديدة"""
        self.all_data = [
            alert for alert in (alerts_data or [])
            if is_stock_alert(alert)
        ]
        self.update_filters_lists()
        self.refresh_table_view()

    def refresh_table_view(self):
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        
        txt = self.search_box.text().strip().lower()
        fam = self.combo_fam.currentData()
        brand = self.combo_brand.currentData()
        
        filtered = []
        for a in self.all_data:
            if txt and txt not in a['Product'].lower(): continue
            if fam is not None and a.get('Family') != fam: continue
            
            # Since brand can be a comma separated list now (grouped by product)
            b_list = [x.strip() for x in a.get('Brand', '').split(',')]
            if brand is not None and brand not in b_list: continue
            
            filtered.append(a)
        
        filtered.sort(key=lambda x: x.get('RawValue', 9999))

        for row, a in enumerate(filtered):
            self.table.insertRow(row)
            
            total_qty = a.get('TotalQty', 0)
            
            p_item = QTableWidgetItem(a['Product'])
            p_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
            p_item.setData(Qt.UserRole, a)
            
            fam_item = QTableWidgetItem(a.get('Family', '-'))
            marq_item = QTableWidgetItem(a.get('Brand', '-'))
            
            # Qty Column
            v_item = QTableWidgetItem()
            v_item.setData(Qt.EditRole, float(total_qty))
            v_item.setTextAlignment(Qt.AlignCenter)
            v_item.setFont(QFont("Segoe UI", 10, QFont.Bold))
            
            math_explanation = self.generate_math_explanation(a)
            
            text_color = QColor("#c2185b")
            bg_color = QColor("#fce4ec")

            for item in [p_item, fam_item, marq_item, v_item]:
                item.setForeground(QBrush(text_color))
                item.setBackground(QBrush(bg_color))
                item.setToolTip(f"<b>{a['Product']}</b>\n\n{math_explanation}")

            self.table.setItem(row, 0, p_item)
            self.table.setItem(row, 1, fam_item)
            self.table.setItem(row, 2, marq_item)
            self.table.setItem(row, 3, v_item)

        self.table.setSortingEnabled(True)

    # =====================================================================
    # حدث الضغط المزدوج لفتح النافذة
    # =====================================================================
    def on_row_double_clicked(self, row, column):
        product_item = self.table.item(row, 0)
        if product_item:
            alert_data = product_item.data(Qt.UserRole)
            if alert_data:
                explanation = self.generate_math_explanation(alert_data)
                dialog = AlertDetailDialog(alert_data, explanation, self)
                dialog.exec()