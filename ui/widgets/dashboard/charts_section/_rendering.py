# -*- coding: utf-8 -*-
"""Chart rendering and bar hover/click handlers mixin for ChartsSection."""

import logging
from typing import List, Dict, Any
from PySide6.QtCharts import (
    QBarSeries, QStackedBarSeries, QBarSet, QBarCategoryAxis, QCategoryAxis,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QCursor, QBrush
from i18n import tr
from ui.formatting import format_money

class ChartsRenderingMixin:
    """Bar/stacked/net-flow QtCharts rendering and bar interaction handlers."""

    def render_chart(self):
        """Reconstruit et dessine le graphique à barres selon les réglages actuels"""
        try:
            # 1. Cacher la carte flottante avant redessin
            self.hover_card.hide()
            self._hovered_index = None

            # 2. Nettoyage des anciennes séries et axes
            self.chart.removeAllSeries()
            for axis in self.chart.axes():
                self.chart.removeAxis(axis)

            start_date, end_date = self._get_active_date_range()
            buckets, total_in, total_out, max_val = self._aggregate_data(
                self._raw_consumption, self._raw_reception, 
                start_date, end_date, self._granularity
            )
            self._aggregated_data = buckets

            # 3. Mise à jour des badges résumés
            self._update_summary_metrics(total_in, total_out, len(buckets))

            # 4. Vérification de l'état vide
            has_data = any(b['in'] > 0 or b['out'] > 0 for b in buckets)
            if not buckets or not has_data:
                self.chart_view.setVisible(False)
                self.empty_state_label.setVisible(True)
                return

            self.chart_view.setVisible(True)
            self.empty_state_label.setVisible(False)

            # 5. Construction des séries de colonnes
            categories = [b['label'] for b in buckets]

            if self._view_mode == self.VIEW_NET_FLOW:
                self._render_net_flow_chart(buckets, categories, max_val)
            else:
                self._render_in_out_bars(buckets, categories, max_val)

        except Exception as e:
            logging.error(f"Erreur lors du rendu du graphique de stock: {e}", exc_info=True)

    def _render_in_out_bars(self, buckets: List[Dict[str, Any]], categories: List[str], max_val: float):
        """Construit les colonnes d'entrées (Vert) et sorties (Rouge) groupées ou empilées"""
        # Colonnes Entrées (Vert)
        set_in = QBarSet(tr("dashboard.charts.series_in"))
        set_in.setColor(QColor(self.COLOR_IN))
        set_in.setBorderColor(QColor(self.COLOR_IN_BORDER))
        set_in.setBrush(QBrush(QColor(self.COLOR_IN)))

        # Colonnes Sorties (Rouge)
        set_out = QBarSet(tr("dashboard.charts.series_out"))
        set_out.setColor(QColor(self.COLOR_OUT))
        set_out.setBorderColor(QColor(self.COLOR_OUT_BORDER))
        set_out.setBrush(QBrush(QColor(self.COLOR_OUT)))

        for b in buckets:
            set_in.append(b['in'])
            set_out.append(b['out'])

        if self._view_mode == self.VIEW_STACKED:
            series = QStackedBarSeries()
        else:
            series = QBarSeries()

        series.append(set_in)
        series.append(set_out)
        series.setBarWidth(0.7 if self._view_mode == self.VIEW_STACKED else 0.75)

        # Connexion du signal Hover
        series.hovered.connect(self._on_bar_hovered)
        series.clicked.connect(self._on_bar_clicked)

        self.chart.addSeries(series)

        # --- Axe X (Catégories) ---
        axis_x = QBarCategoryAxis()
        axis_x.append(categories)
        axis_x.setLabelsFont(QFont("Segoe UI", 9))
        axis_x.setGridLineColor(QColor("#f1f5f9"))
        
        if len(categories) > 14 and self._granularity == self.GRANULARITY_DAY:
            axis_x.setLabelsAngle(-45)
        else:
            axis_x.setLabelsAngle(0)

        self.chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        series.attachAxis(axis_x)

        # --- Axe Y (Valeurs en DA) ---
        axis_y = QCategoryAxis()
        self._setup_y_axis(axis_y, max_val, tr("dashboard.charts.y_amount"))
        self.chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
        series.attachAxis(axis_y)

    @staticmethod
    def _format_compact_y_tick(val: float) -> str:
        """Format Y-axis tick values compactly (0, 500K, 1M, 2.5M) so QtCharts never elides them."""
        if abs(val) < 0.005:
            return "0"
        sign = "-" if val < 0 else ""
        av = abs(val)
        if av >= 1_000_000:
            scaled = av / 1_000_000.0
            txt = f"{scaled:.2f}".rstrip("0").rstrip(".")
            return f"{sign}{txt}M"
        if av >= 1_000:
            scaled = av / 1_000.0
            txt = f"{scaled:.2f}".rstrip("0").rstrip(".")
            return f"{sign}{txt}K"
        return f"{sign}{int(round(av))}"

    def _setup_y_axis(self, axis_y: QCategoryAxis, max_val: float, title: str = "Montant (DA)"):
        """Configure l'axe Y avec des graduations compactes (0, 500K, 1M, 2.5M) sans troncature."""
        axis_y.setLabelsFont(QFont("Segoe UI", 8.5))
        axis_y.setGridLineColor(QColor("#f1f5f9"))
        axis_y.setTitleText(title)
        axis_y.setTitleFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        axis_y.setLabelsPosition(QCategoryAxis.AxisLabelsPosition.AxisLabelsPositionOnValue)

        y_max = max(max_val * 1.15, 1000.0)
        raw_step = y_max / 5.0
        magnitude = 10 ** max(0, len(str(int(raw_step))) - 1)
        factor = raw_step / magnitude
        if factor < 1.5:
            step = 1 * magnitude
        elif factor < 3.5:
            step = 2 * magnitude
        elif factor < 7.5:
            step = 5 * magnitude
        else:
            step = 10 * magnitude

        actual_max = step * 5
        while actual_max < y_max:
            actual_max += step

        axis_y.setRange(0, actual_max)
        axis_y.append(self._format_compact_y_tick(0), 0)
        curr = step
        while curr <= actual_max:
            axis_y.append(self._format_compact_y_tick(curr), curr)
            curr += step

    def _render_net_flow_chart(self, buckets: List[Dict[str, Any]], categories: List[str], max_val: float):
        """Construit le graphique de solde net (Vert si positif, Rouge si négatif)"""
        set_pos = QBarSet(tr("dashboard.charts.series_net_pos"))
        set_pos.setColor(QColor(self.COLOR_IN))
        set_pos.setBorderColor(QColor(self.COLOR_IN_BORDER))
        set_pos.setBrush(QBrush(QColor(self.COLOR_IN)))

        set_neg = QBarSet(tr("dashboard.charts.series_net_neg"))
        set_neg.setColor(QColor(self.COLOR_OUT))
        set_neg.setBorderColor(QColor(self.COLOR_OUT_BORDER))
        set_neg.setBrush(QBrush(QColor(self.COLOR_OUT)))

        for b in buckets:
            net = b['in'] - b['out']
            if net >= 0:
                set_pos.append(net)
                set_neg.append(0.0)
            else:
                set_pos.append(0.0)
                set_neg.append(abs(net))

        series = QBarSeries()
        series.append(set_pos)
        series.append(set_neg)
        series.hovered.connect(self._on_bar_hovered)
        series.clicked.connect(self._on_bar_clicked)

        self.chart.addSeries(series)

        axis_x = QBarCategoryAxis()
        axis_x.append(categories)
        axis_x.setLabelsFont(QFont("Segoe UI", 9))
        self.chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        series.attachAxis(axis_x)

        axis_y = QCategoryAxis()
        self._setup_y_axis(axis_y, max_val, tr("dashboard.charts.y_net"))
        self.chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
        series.attachAxis(axis_y)

    def _on_bar_hovered(self, status: bool, index: int, barset: QBarSet = None):
        """Affiche ou masque la carte d'information persistante sans timeout abrupt"""
        if status and 0 <= index < len(self._aggregated_data):
            self._hovered_index = index
            item = self._aggregated_data[index]
            
            # Positionner la carte par rapport aux coordonnées relatives de chart_view
            global_pos = QCursor.pos()
            local_pos = self.chart_view.mapFromGlobal(global_pos)
            self.hover_card.update_and_show(item, local_pos, self.chart_view.rect())
        else:
            self._hovered_index = None
            # Masquer seulement si aucune sélection n'est verrouillée
            if self._pinned_index is None:
                self.hover_card.hide()

    def _on_bar_clicked(self, index: int, barset: QBarSet = None):
        """Permet de verrouiller/déverrouiller l'affichage d'une colonne au clic"""
        if 0 <= index < len(self._aggregated_data):
            if self._pinned_index == index:
                self._pinned_index = None
                self.hover_card.hide()
            else:
                self._pinned_index = index
                item = self._aggregated_data[index]
                global_pos = QCursor.pos()
                local_pos = self.chart_view.mapFromGlobal(global_pos)
                self.hover_card.update_and_show(item, local_pos, self.chart_view.rect())
