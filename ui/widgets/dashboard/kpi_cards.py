# ui/widgets/dashboard/kpi_cards.py

from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QLabel, QFrame
from PySide6.QtCore import Qt

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money, format_quantity
from ui.icons import get_duotone_icon

class KPICard(QFrame):
    # أضفنا معامل جديد sub_value (اختياري) ودعم الأيقونات المتجهة الاحترافية icon_name
    def __init__(self, title, value, icon_char="", color="#007572", sub_value=None, icon_name=None):
        super().__init__()
        self.setObjectName("DashboardKpiCard")
        self.setMinimumHeight(112)
        self.setStyleSheet(f"""
            QFrame#DashboardKpiCard {{
                background-color: white; 
                border-radius: 6px; 
                border: 1px solid #E2E8F0;
                border-left: 3px solid {color};
            }}
            QFrame#DashboardKpiCard:hover {{ 
                border-color: {color}; 
                background-color: #F8FAFC;
            }}
            QFrame#DashboardKpiCard QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 15, 20, 15)
        
        text_side = QVBoxLayout()
        text_side.setSpacing(2) # تقليل المسافة بين العناصر العمودية
        
        lbl_title = QLabel(title.upper())
        lbl_title.setStyleSheet("color: #7f8c8d; font-size: 11px; font-weight: 700; letter-spacing: 1px; border:none;")
        
        # القيمة الرئيسية (الكمية)
        self.lbl_value = QLabel(value)
        self.lbl_value.setStyleSheet(f"color: {color}; font-size: 24px; font-weight: 900; border:none;")
        
        text_side.addWidget(lbl_title)
        text_side.addWidget(self.lbl_value)
        
        # --- الإضافة الجديدة: النص السفلي (القيمة المالية) ---
        if sub_value:
            self.lbl_sub = QLabel(sub_value)
            # تنسيق النص السفلي: أصغر حجماً، ولون أفتح قليلاً
            self.lbl_sub.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 600; opacity: 0.8; border:none;")
            text_side.addWidget(self.lbl_sub)
        
        text_side.addStretch()
        
        if icon_name:
            icon_circle = QLabel()
            icon_circle.setFixedSize(48, 48)
            icon_circle.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_circle.setPixmap(get_duotone_icon(icon_name, 26).pixmap(26, 26))
            icon_circle.setStyleSheet(f"""
                background-color: {color}15;
                border-radius: 24px;
                border: none;
            """)
            layout.addLayout(text_side, 1)
            layout.addWidget(icon_circle)
        elif icon_char:
            icon_circle = QLabel(icon_char)
            icon_circle.setFixedSize(48, 48)
            icon_circle.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_circle.setStyleSheet(f"""
                background-color: {color}15; 
                border-radius: 24px; 
                font-size: 22px; 
                color: {color}; 
                border:none;
            """)
            layout.addLayout(text_side, 1)
            layout.addWidget(icon_circle)
        else:
            layout.addLayout(text_side, 1)

class KPICardsSection(QWidget):
    def __init__(self):
        super().__init__()
        self._last_stats = None
        self._last_consumed_qty = 0
        self._last_consumed_value = 0
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(15)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)
        if self._last_stats is not None:
            self.update_data(self._last_stats, self._last_consumed_qty, self._last_consumed_value)

    def update_data(self, stats, total_consumed_qty=0, total_consumed_value=0):
        self._last_stats = dict(stats or {})
        self._last_consumed_qty = total_consumed_qty
        self._last_consumed_value = total_consumed_value

        # تنظيف البطاقات القديمة
        while self.layout.count():
            child = self.layout.takeAt(0)
            if child.widget(): child.widget().deleteLater()
        
        # --- 1. VALEUR STOCK ---
        val_stock = self._last_stats.get('total_stock_value', 0)
        stock_str = format_money(val_stock, "DA")
        
        # --- 2. CONSOMMATION ---
        val_consumed_money = self._last_stats.get('total_consumed_value', total_consumed_value)
        cons_str = format_money(val_consumed_money, "DA")
        
        # --- 3. SORTIES STOCK ---
        val_consumed_qty = self._last_stats.get('total_consumed_units', total_consumed_qty)
        qty_str = format_quantity(val_consumed_qty)
        
        # --- 4. PERTES & DÉCHETS ---
        waste_qty = self._last_stats.get('total_waste_units', 0.0)
        waste_val = self._last_stats.get('total_waste_value', 0)
        
        # الكمية (الرقم الكبير)
        waste_qty_str = format_quantity(waste_qty)
        # القيمة (الرقم الصغير بالأسفل)
        waste_val_str = format_money(waste_val, "DA")
        
        # --- إنشاء البطاقات بأيقونات متجهة احترافية ---
        self.layout.addWidget(KPICard(tr("dashboard.kpi.stock_value"), stock_str, "", "#27ae60", icon_name="valuation"))
        self.layout.addWidget(KPICard(tr("dashboard.kpi.consumption"), cons_str, "", "#2980b9", icon_name="consumption"))
        self.layout.addWidget(KPICard(tr("dashboard.kpi.stock_out"), qty_str, "", "#16a085", icon_name="truck_delivery"))
        
        self.layout.addWidget(KPICard(
            title=tr("dashboard.kpi.waste"), 
            value=waste_qty_str,
            icon_char="", 
            color="#c0392b",
            sub_value=waste_val_str,
            icon_name="waste_bin",
        ))
