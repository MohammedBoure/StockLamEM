# -*- coding: utf-8 -*-
"""Interactive comparative stock flow chart widget (`ChartsSection`)."""

from datetime import date, timedelta
from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel, QPushButton, QComboBox, QDateEdit,
    QButtonGroup, QSizePolicy,
)
from PySide6.QtCharts import QChart, QChartView, QLegend
from PySide6.QtCore import Qt, QDate, QMargins, Signal
from PySide6.QtGui import QPainter, QFont
from i18n import get_translator, is_rtl, tr

from ._aggregation import ChartsAggregationMixin
from ._hover_card import ChartHoverCard
from ._rendering import ChartsRenderingMixin

class ChartsSection(ChartsAggregationMixin, ChartsRenderingMixin, QWidget):
    """
    Section Graphique Dashboard Professionnelle :
    - Style Colonnes de Stock (Entrées en Vert 🟩, Sorties en Rouge 🟥).
    - Carte d'information flottante persistante qui reste visible tant que la souris est sur la colonne.
    - Affichage explicite du périmètre temporel / historique analysé.
    - Filtres historiques locaux dédiés au graphique (7j, 30j, 3m, 6m, 1an, Personnalisé).
    - Granularité temporelle paramétrable (Jour / Semaine / Mois).
    - Métriques KPI récapitulatives (Total Entrées, Total Sorties, Solde Net).
    - Modes d'affichage extensibles (Colonnes Groupées, Empilées, Solde Net).
    """

    filter_changed = Signal(dict)

    COLOR_IN = "#27ae60"         # Vert émeraude pour les Entrées / Achats

    COLOR_IN_BORDER = "#1e824c"

    COLOR_IN_LIGHT = "#e8f8f0"

    COLOR_OUT = "#e74c3c"        # Rouge pour les Sorties / Consommation

    COLOR_OUT_BORDER = "#c0392b"

    COLOR_OUT_LIGHT = "#fdeeed"

    COLOR_PRIMARY = "#007572"    # Couleur principale StockLam

    COLOR_PRIMARY_HOVER = "#005a58"

    COLOR_BG_CARD = "#ffffff"

    COLOR_BORDER = "#eef2f5"

    COLOR_TEXT_MUTED = "#7f8c8d"

    COLOR_TEXT_MAIN = "#2c3e50"

    GRANULARITY_DAY = "DAY"

    GRANULARITY_WEEK = "WEEK"

    GRANULARITY_MONTH = "MONTH"

    VIEW_GROUPED = "GROUPED"

    VIEW_STACKED = "STACKED"

    VIEW_NET_FLOW = "NET_FLOW"

    def __init__(self, stats_manager=None, parent=None):
        super().__init__(parent)
        self.stats_manager = stats_manager

        # Données brutes en cache
        self._raw_consumption: List[Dict[str, Any]] = []
        self._raw_reception: List[Dict[str, Any]] = []
        self._aggregated_data: List[Dict[str, Any]] = []

        # Dates globales synchronisées
        self._global_start_date: date = date.today() - timedelta(days=365)
        self._global_end_date: date = date.today()

        # Paramètres d'affichage locaux (Par défaut : 12 Mois en mode Mensuel)
        self._granularity = self.GRANULARITY_MONTH
        self._view_mode = self.VIEW_GROUPED
        self._hovered_index: Optional[int] = None
        self._pinned_index: Optional[int] = None

        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def set_stats_manager(self, stats_manager):
        """Affecte le gestionnaire de statistiques pour les requêtes dynamiques"""
        self.stats_manager = stats_manager

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(8)

        # Conteneur principal sous forme de carte moderne
        self.card_frame = QFrame()
        self.card_frame.setStyleSheet(f"""
            QFrame#ChartCard {{
                background-color: {self.COLOR_BG_CARD};
                border-radius: 12px;
                border: 1px solid {self.COLOR_BORDER};
            }}
        """)
        self.card_frame.setObjectName("ChartCard")

        card_layout = QVBoxLayout(self.card_frame)
        card_layout.setContentsMargins(14, 10, 14, 8)
        card_layout.setSpacing(6)

        # 1.1 Barre d'outils supérieure (Filtres & Badges KPI combinés sur la même ligne)
        header_widget = self._create_header_toolbar()
        header_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card_layout.addWidget(header_widget, 0)

        # 1.2 Graphique QtCharts
        self.chart = QChart()
        self.chart.setTitle("")
        self.chart.setAnimationOptions(QChart.AnimationOption.SeriesAnimations)
        self.chart.setBackgroundVisible(False)
        self.chart.setMargins(QMargins(10, 6, 10, 4))

        # Légende
        legend = self.chart.legend()
        legend.setVisible(True)
        legend.setAlignment(Qt.AlignmentFlag.AlignBottom)
        legend.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        legend.setMarkerShape(QLegend.MarkerShape.MarkerShapeRectangle)

        self.chart_view = QChartView(self.chart)
        self.chart_view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.chart_view.setMouseTracking(True)
        self.chart_view.setStyleSheet("background: transparent; border: none;")
        self.chart_view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        # 1.5 Carte d'information flottante persistante (enfant direct de chart_view)
        self.hover_card = ChartHoverCard(parent=self.chart_view)

        # Message d'état vide
        self.empty_state_label = QLabel()
        self.empty_state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_state_label.setStyleSheet(f"""
            color: {self.COLOR_TEXT_MUTED};
            font-size: 13px;
            font-weight: 600;
            padding: 40px;
        """)
        self.empty_state_label.setVisible(False)

        card_layout.addWidget(self.chart_view, 1)
        card_layout.addWidget(self.empty_state_label, 1)

        main_layout.addWidget(self.card_frame)

    def _create_header_toolbar(self) -> QWidget:
        toolbar = QWidget()
        toolbar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(toolbar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # --- 1. Sélecteur de Granularité (Jour / Semaine / Mois) ---
        granularity_container = QFrame()
        granularity_container.setObjectName("GranularityContainer")
        granularity_container.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        granularity_container.setFixedHeight(36)
        granularity_container.setStyleSheet("""
            QFrame#GranularityContainer {
                background-color: #f1f5f9;
                border: 1px solid #e2e8f0;
                border-radius: 6px;
                padding: 1px;
            }
        """)
        g_layout = QHBoxLayout(granularity_container)
        g_layout.setContentsMargins(2, 2, 2, 2)
        g_layout.setSpacing(2)

        self.btn_group_granularity = QButtonGroup(self)
        self.btn_group_granularity.setExclusive(True)

        self.btn_day = self._create_toggle_btn(tr("dashboard.charts.granularity_day"), self.GRANULARITY_DAY)
        self.btn_week = self._create_toggle_btn(tr("dashboard.charts.granularity_week"), self.GRANULARITY_WEEK)
        self.btn_month = self._create_toggle_btn(tr("dashboard.charts.granularity_month"), self.GRANULARITY_MONTH, checked=True)

        for btn in [self.btn_day, self.btn_week, self.btn_month]:
            self.btn_group_granularity.addButton(btn)
            g_layout.addWidget(btn)

        self.btn_group_granularity.buttonClicked.connect(self._on_granularity_clicked)
        layout.addWidget(granularity_container)

        # --- 2. Sélecteur de Mode d'Affichage / Type de Graphique ---
        self.combo_view_mode = QComboBox()
        self.combo_view_mode.setFixedHeight(28)
        self.combo_view_mode.setStyleSheet(f"""
            QComboBox {{
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 600;
                color: {self.COLOR_TEXT_MAIN};
                min-width: 115px;
            }}
            QComboBox:hover {{ border-color: {self.COLOR_PRIMARY}; }}
            QComboBox::drop-down {{ border: none; width: 18px; }}
            QComboBox QAbstractItemView {{
                background-color: white;
                selection-background-color: #e2e8f0;
                selection-color: {self.COLOR_PRIMARY};
                border: 1px solid #cbd5e1;
                padding: 4px;
            }}
        """)
        self.combo_view_mode.addItem(tr("dashboard.charts.view_grouped"), self.VIEW_GROUPED)
        self.combo_view_mode.addItem(tr("dashboard.charts.view_stacked"), self.VIEW_STACKED)
        self.combo_view_mode.addItem(tr("dashboard.charts.view_net_flow"), self.VIEW_NET_FLOW)
        self.combo_view_mode.currentIndexChanged.connect(self._on_view_mode_changed)
        layout.addWidget(self.combo_view_mode)

        # --- 3. Sélecteur de Période Historique Locale ---
        self.combo_preset = QComboBox()
        self.combo_preset.setFixedHeight(28)
        self.combo_preset.setStyleSheet(f"""
            QComboBox {{
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 600;
                color: {self.COLOR_TEXT_MAIN};
                min-width: 135px;
            }}
            QComboBox:hover {{ border-color: {self.COLOR_PRIMARY}; }}
            QComboBox::drop-down {{ border: none; width: 18px; }}
            QComboBox QAbstractItemView {{
                background-color: white;
                selection-background-color: #e2e8f0;
                selection-color: {self.COLOR_PRIMARY};
                border: 1px solid #cbd5e1;
                padding: 4px;
            }}
        """)
        self.combo_preset.addItem(tr("dashboard.charts.preset_sync"), "SYNC")
        self.combo_preset.addItem(tr("dashboard.charts.preset_7d"), "7D")
        self.combo_preset.addItem(tr("dashboard.charts.preset_14d"), "14D")
        self.combo_preset.addItem(tr("dashboard.charts.preset_30d"), "30D")
        self.combo_preset.addItem(tr("dashboard.charts.preset_this_month"), "THIS_MONTH")
        self.combo_preset.addItem(tr("dashboard.charts.preset_3m"), "3M")
        self.combo_preset.addItem(tr("dashboard.charts.preset_6m"), "6M")
        self.combo_preset.addItem(tr("dashboard.charts.preset_ytd"), "YTD")
        self.combo_preset.addItem(tr("dashboard.charts.preset_12m"), "12M")
        self.combo_preset.addItem(tr("dashboard.charts.preset_custom"), "CUSTOM")
        
        # Par défaut : 12 Mois (Dernière Année)
        idx_12m = self.combo_preset.findData("12M")
        if idx_12m != -1:
            self.combo_preset.setCurrentIndex(idx_12m)
            
        self.combo_preset.currentIndexChanged.connect(self._on_preset_changed)
        layout.addWidget(self.combo_preset)

        # --- 4. Sélecteurs de date personnalisée ---
        self.custom_dates_container = QWidget()
        custom_layout = QHBoxLayout(self.custom_dates_container)
        custom_layout.setContentsMargins(0, 0, 0, 0)
        custom_layout.setSpacing(3)

        self.lbl_from = QLabel()
        self.lbl_from.setStyleSheet("font-size: 10px; font-weight: 600; color: #64748b;")
        self.date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_from.setFixedHeight(28)
        self.date_from.setFixedWidth(128)
        self.date_from.setStyleSheet(self._date_edit_style())

        self.lbl_to = QLabel()
        self.lbl_to.setStyleSheet("font-size: 10px; font-weight: 600; color: #64748b;")
        self.date_to = QDateEdit(QDate.currentDate())
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_to.setFixedHeight(28)
        self.date_to.setFixedWidth(128)
        self.date_to.setStyleSheet(self._date_edit_style())

        self.btn_apply_dates = QPushButton()
        self.btn_apply_dates.setFixedHeight(28)
        self.btn_apply_dates.setFixedWidth(32)
        self.btn_apply_dates.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_dates.setStyleSheet(f"""
            QPushButton {{
                background-color: {self.COLOR_PRIMARY};
                color: white;
                font-weight: bold;
                border-radius: 4px;
                border: none;
            }}
            QPushButton:hover {{ background-color: {self.COLOR_PRIMARY_HOVER}; }}
        """)
        self.btn_apply_dates.clicked.connect(self._on_custom_dates_applied)

        custom_layout.addWidget(self.lbl_from)
        custom_layout.addWidget(self.date_from)
        custom_layout.addWidget(self.lbl_to)
        custom_layout.addWidget(self.date_to)
        custom_layout.addWidget(self.btn_apply_dates)
        
        self.custom_dates_container.setVisible(False)
        layout.addWidget(self.custom_dates_container)

        layout.addStretch()

        # --- 5. Badges KPI Compacts (sur la droite) ---
        self.badge_in = self._create_compact_metric_pill(
            title=tr("dashboard.charts.badge_in"), 
            value="0,00 DA", 
            icon="", 
            bg_color=self.COLOR_IN_LIGHT, 
            text_color=self.COLOR_IN_BORDER,
            border_color="#a7f3d0"
        )
        self.badge_out = self._create_compact_metric_pill(
            title=tr("dashboard.charts.badge_out"), 
            value="0,00 DA", 
            icon="", 
            bg_color=self.COLOR_OUT_LIGHT, 
            text_color=self.COLOR_OUT_BORDER,
            border_color="#fecaca"
        )
        self.badge_net = self._create_compact_metric_pill(
            title=tr("dashboard.charts.badge_net"), 
            value="0,00 DA", 
            icon="", 
            bg_color="#f8fafc", 
            text_color=self.COLOR_TEXT_MAIN,
            border_color="#e2e8f0"
        )

        layout.addWidget(self.badge_in)
        layout.addWidget(self.badge_out)
        layout.addWidget(self.badge_net)

        return toolbar

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)

        self.hover_card.retranslate_ui()
        self.empty_state_label.setText(tr("dashboard.charts.empty_state"))
        self.btn_day.setText(tr("dashboard.charts.granularity_day"))
        self.btn_week.setText(tr("dashboard.charts.granularity_week"))
        self.btn_month.setText(tr("dashboard.charts.granularity_month"))

        self.combo_view_mode.blockSignals(True)
        for idx, key in enumerate((
            "dashboard.charts.view_grouped",
            "dashboard.charts.view_stacked",
            "dashboard.charts.view_net_flow",
        )):
            if idx < self.combo_view_mode.count():
                self.combo_view_mode.setItemText(idx, tr(key))
        self.combo_view_mode.blockSignals(False)

        self.combo_preset.blockSignals(True)
        for idx, key in enumerate((
            "dashboard.charts.preset_sync",
            "dashboard.charts.preset_7d",
            "dashboard.charts.preset_14d",
            "dashboard.charts.preset_30d",
            "dashboard.charts.preset_this_month",
            "dashboard.charts.preset_3m",
            "dashboard.charts.preset_6m",
            "dashboard.charts.preset_ytd",
            "dashboard.charts.preset_12m",
            "dashboard.charts.preset_custom",
        )):
            if idx < self.combo_preset.count():
                self.combo_preset.setItemText(idx, tr(key))
        self.combo_preset.blockSignals(False)

        self.lbl_from.setText(tr("dashboard.toolbar.from_label"))
        self.lbl_to.setText(tr("dashboard.toolbar.to_label"))
        self.btn_apply_dates.setText(tr("dashboard.charts.apply_ok"))

        for badge, key in (
            (self.badge_in, "dashboard.charts.badge_in"),
            (self.badge_out, "dashboard.charts.badge_out"),
            (self.badge_net, "dashboard.charts.badge_net"),
        ):
            lbl_t = badge.findChild(QLabel, "title_label")
            if lbl_t is not None:
                lbl_t.setText(tr(key))

        if self._raw_consumption or self._raw_reception or self._aggregated_data:
            self.render_chart()

    def _create_toggle_btn(self, text: str, mode: str, checked: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setProperty("granularity_mode", mode)
        btn.setFixedHeight(28)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(f"""
            QPushButton {{
                border: none;
                border-radius: 5px;
                padding: 3px 10px;
                font-size: 11px;
                font-weight: 600;
                color: #475569;
                background-color: transparent;
            }}
            QPushButton:hover {{
                background-color: #e2e8f0;
                color: {self.COLOR_PRIMARY};
            }}
            QPushButton:checked {{
                background-color: #ffffff;
                color: {self.COLOR_PRIMARY};
                font-weight: 700;
                border: 1px solid #cbd5e1;
            }}
        """)
        return btn

    def _date_edit_style(self) -> str:
        return f"""
            QDateEdit {{
                background-color: white;
                border: 1px solid #cbd5e1;
                border-radius: 5px;
                padding: 3px 6px;
                font-size: 11px;
                color: {self.COLOR_TEXT_MAIN};
            }}
            QDateEdit:hover {{ border-color: {self.COLOR_PRIMARY}; }}
        """

    def _create_compact_metric_pill(self, title: str, value: str, icon: str, 
                                    bg_color: str, text_color: str, border_color: str) -> QFrame:
        pill = QFrame()
        pill.setObjectName("ChartMetricPill")
        pill.setFixedHeight(28)
        pill.setStyleSheet(f"""
            QFrame#ChartMetricPill {{
                background-color: {bg_color};
                border: none;
                border-left: 3px solid {border_color};
                border-radius: 4px;
            }}
        """)
        p_layout = QHBoxLayout(pill)
        p_layout.setContentsMargins(8, 2, 8, 2)
        p_layout.setSpacing(5)

        if icon:
            lbl_icon = QLabel(icon)
            lbl_icon.setStyleSheet("font-size: 12px; border: none; background: transparent;")

        lbl_title = QLabel(title)
        lbl_title.setObjectName("title_label")
        lbl_title.setStyleSheet("font-size: 10px; font-weight: 700; color: #64748b; border: none; background: transparent;")

        lbl_val = QLabel(value)
        lbl_val.setStyleSheet(f"font-size: 11px; font-weight: 800; color: {text_color}; border: none; background: transparent;")
        lbl_val.setObjectName("val_label")

        if icon:
            p_layout.addWidget(lbl_icon)
        p_layout.addWidget(lbl_title)
        p_layout.addWidget(lbl_val)

        return pill

    def _on_granularity_clicked(self, button: QPushButton):
        """Changement de granularité (Jour / Semaine / Mois)"""
        mode = button.property("granularity_mode")
        if mode and mode != self._granularity:
            self._granularity = mode
            self.render_chart()

    def _on_preset_changed(self, index: int):
        """Changement du filtre de période prédéfini"""
        preset = self.combo_preset.currentData()
        self.custom_dates_container.setVisible(preset == "CUSTOM")

        # Ajustement intelligent de la granularité recommandée
        if preset in ["7D", "14D", "30D", "THIS_MONTH"]:
            self._set_granularity_silent(self.GRANULARITY_DAY)
        elif preset in ["3M", "6M"]:
            self._set_granularity_silent(self.GRANULARITY_WEEK)
        elif preset in ["YTD", "12M"]:
            self._set_granularity_silent(self.GRANULARITY_MONTH)

        self._fetch_and_render_data()

    def _set_granularity_silent(self, mode: str):
        self._granularity = mode
        if mode == self.GRANULARITY_DAY:
            self.btn_day.setChecked(True)
        elif mode == self.GRANULARITY_WEEK:
            self.btn_week.setChecked(True)
        elif mode == self.GRANULARITY_MONTH:
            self.btn_month.setChecked(True)

    def _on_custom_dates_applied(self):
        """Application de dates personnalisées"""
        self._fetch_and_render_data()

    def _on_view_mode_changed(self, index: int):
        """Changement de mode de visualisation (Groupé / Empilé / Solde Net)"""
        mode = self.combo_view_mode.currentData()
        if mode and mode != self._view_mode:
            self._view_mode = mode
            self.render_chart()
