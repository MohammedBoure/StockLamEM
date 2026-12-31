# -*- coding: utf-8 -*-
"""Date bucketing and flow aggregation mixin for ChartsSection."""

import logging
from datetime import date, datetime, timedelta
from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import QLabel
from i18n import tr
from ui.async_loader import attach_loading_bar, cancel_async, run_async, set_loading
from ui.formatting import format_money, format_money_ltr

class ChartsAggregationMixin:
    """Date range calculation, period bucketing, and flow metric aggregation."""

    def _parse_date(self, date_val: Any) -> Optional[date]:
        """Conversion unifiée et robuste de formats de dates"""
        if isinstance(date_val, datetime):
            return date_val.date()
        if isinstance(date_val, date):
            return date_val
        if isinstance(date_val, str):
            try:
                date_clean = date_val.strip()
                if "T" in date_clean:
                    return datetime.fromisoformat(date_clean).date()
                if " " in date_clean:
                    return datetime.strptime(date_clean.split(" ")[0], "%Y-%m-%d").date()
                return datetime.strptime(date_clean, "%Y-%m-%d").date()
            except Exception:
                pass
        return None

    def _get_active_date_range(self) -> tuple[date, date]:
        """Retourne la plage de dates active selon le filtre sélectionné"""
        preset = self.combo_preset.currentData()
        today = date.today()

        if preset == "SYNC":
            return self._global_start_date, self._global_end_date
        elif preset == "7D":
            return today - timedelta(days=6), today
        elif preset == "14D":
            return today - timedelta(days=13), today
        elif preset == "30D":
            return today - timedelta(days=29), today
        elif preset == "THIS_MONTH":
            start_month = date(today.year, today.month, 1)
            return start_month, today
        elif preset == "3M":
            start_date = today - timedelta(days=90)
            return start_date, today
        elif preset == "6M":
            start_date = today - timedelta(days=180)
            return start_date, today
        elif preset == "YTD":
            start_year = date(today.year, 1, 1)
            return start_year, today
        elif preset == "12M":
            start_year = today - timedelta(days=365)
            return start_year, today
        elif preset == "CUSTOM":
            d_from = self.date_from.date().toPython()
            d_to = self.date_to.date().toPython()
            if d_from > d_to:
                d_from, d_to = d_to, d_from
            return d_from, d_to

        return self._global_start_date, self._global_end_date

    def _generate_period_buckets(self, start_date: date, end_date: date, granularity: str) -> List[Dict[str, Any]]:
        """Génère la liste ordonnée des périodes (Jours, Semaines, Mois)"""
        month_short = [''] + [tr(f"dashboard.months_short.m{i}") for i in range(1, 13)]
        month_full = [''] + [tr(f"dashboard.months_full.m{i}") for i in range(1, 13)]

        periods: List[Dict[str, Any]] = []

        if granularity == self.GRANULARITY_DAY:
            curr = start_date
            while curr <= end_date:
                key = curr.strftime("%Y-%m-%d")
                label = curr.strftime("%d/%m")
                detail = f"{curr.day:02d} {month_full[curr.month]} {curr.year}"
                periods.append({
                    'key': key,
                    'label': label,
                    'detail': detail,
                    'start': curr,
                    'end': curr,
                    'in': 0.0,
                    'out': 0.0,
                    'count_in': 0,
                    'count_out': 0
                })
                curr += timedelta(days=1)

        elif granularity == self.GRANULARITY_WEEK:
            curr_monday = start_date - timedelta(days=start_date.weekday())
            end_sunday = end_date + timedelta(days=(6 - end_date.weekday()))
            seen_weeks = set()
            curr = curr_monday
            while curr <= end_sunday:
                iso_year, iso_week, _ = curr.isocalendar()
                week_key = f"{iso_year}-W{iso_week:02d}"
                if week_key not in seen_weeks:
                    seen_weeks.add(week_key)
                    w_start = curr
                    w_end = curr + timedelta(days=6)
                    s_str = w_start.strftime("%d/%m")
                    e_str = w_end.strftime("%d/%m/%Y")
                    label = tr("dashboard.charts.week_short", week=f"{iso_week:02d}")
                    detail = tr("dashboard.charts.week_detail", week=iso_week, start=s_str, end=e_str)
                    periods.append({
                        'key': week_key,
                        'label': label,
                        'detail': detail,
                        'start': w_start,
                        'end': w_end,
                        'in': 0.0,
                        'out': 0.0,
                        'count_in': 0,
                        'count_out': 0
                    })
                curr += timedelta(days=7)

        elif granularity == self.GRANULARITY_MONTH:
            y, m = start_date.year, start_date.month
            ey, em = end_date.year, end_date.month
            while (y < ey) or (y == ey and m <= em):
                month_key = f"{y}-{m:02d}"
                label = f"{month_short[m]} {str(y)[2:]}"
                detail = f"{month_full[m]} {y}"
                periods.append({
                    'key': month_key,
                    'label': label,
                    'detail': detail,
                    'year': y,
                    'month': m,
                    'in': 0.0,
                    'out': 0.0,
                    'count_in': 0,
                    'count_out': 0
                })
                m += 1
                if m > 12:
                    m = 1
                    y += 1

        return periods

    def _aggregate_data(self, consumption_data: List[Dict[str, Any]], 
                        reception_data: List[Dict[str, Any]], 
                        start_date: date, end_date: date, 
                        granularity: str) -> tuple[List[Dict[str, Any]], float, float, float]:
        """Agrège les transactions d'entrées et de sorties par période"""
        buckets = self._generate_period_buckets(start_date, end_date, granularity)
        lookup = {b['key']: b for b in buckets}

        # 1. Agrégation des Réceptions (Entrées / Achats)
        for item in reception_data:
            d = self._parse_date(item.get('date'))
            if not d or d < start_date or d > end_date:
                continue
            val = float(item.get('daily_value', 0) or item.get('daily_cost', 0) or item.get('Invoice_Total_TTC', 0) or 0.0)
            count = int(item.get('transaction_count', 1) or 1)

            if granularity == self.GRANULARITY_DAY:
                key = d.strftime("%Y-%m-%d")
            elif granularity == self.GRANULARITY_WEEK:
                iy, iw, _ = d.isocalendar()
                key = f"{iy}-W{iw:02d}"
            else:
                key = f"{d.year}-{d.month:02d}"

            if key in lookup:
                lookup[key]['in'] += val
                lookup[key]['count_in'] += count

        # 2. Agrégation des Consommations (Sorties / Consommation)
        for item in consumption_data:
            d = self._parse_date(item.get('date'))
            if not d or d < start_date or d > end_date:
                continue
            val = float(item.get('daily_value', 0) or item.get('daily_cost', 0) or 0.0)
            count = int(item.get('transaction_count', 1) or 1)

            if granularity == self.GRANULARITY_DAY:
                key = d.strftime("%Y-%m-%d")
            elif granularity == self.GRANULARITY_WEEK:
                iy, iw, _ = d.isocalendar()
                key = f"{iy}-W{iw:02d}"
            else:
                key = f"{d.year}-{d.month:02d}"

            if key in lookup:
                lookup[key]['out'] += val
                lookup[key]['count_out'] += count

        total_in = sum(b['in'] for b in buckets)
        total_out = sum(b['out'] for b in buckets)
        
        # Trouver la valeur maximale pour l'échelle de l'axe Y
        if self._view_mode == self.VIEW_STACKED:
            max_val = max([b['in'] + b['out'] for b in buckets] + [0.0])
        elif self._view_mode == self.VIEW_NET_FLOW:
            max_val = max([abs(b['in'] - b['out']) for b in buckets] + [0.0])
        else:
            max_val = max([max(b['in'], b['out']) for b in buckets] + [0.0])

        return buckets, total_in, total_out, max_val

    def set_global_dates(self, global_start_date=None, global_end_date=None):
        """Synchronise la plage de dates globale sans déclencher de requête DB."""
        if global_start_date:
            parsed_start = self._parse_date(global_start_date)
            if parsed_start:
                self._global_start_date = parsed_start

        if global_end_date:
            parsed_end = self._parse_date(global_end_date)
            if parsed_end:
                self._global_end_date = parsed_end

    def apply_fetched_trends(
        self,
        consumption_data: List[Dict[str, Any]],
        reception_data: List[Dict[str, Any]],
        stats_manager=None,
        global_start_date=None,
        global_end_date=None,
    ):
        """Applique directement des séries déjà chargées en arrière-plan (zéro requête DB)."""
        if stats_manager:
            self.stats_manager = stats_manager
        self.set_global_dates(global_start_date, global_end_date)
        cancel_async(self, "charts_trends")
        self._raw_consumption = list(consumption_data or [])
        self._raw_reception = list(reception_data or [])
        self.render_chart()

    def _fetch_and_render_data(self):
        """Charge les données requises de manière asynchrone depuis stats_manager ou réagrège localement."""
        start_d, end_d = self._get_active_date_range()
        s_str = start_d.strftime("%Y-%m-%d")
        e_str = end_d.strftime("%Y-%m-%d")

        preset = self.combo_preset.currentData()
        stats = self.stats_manager
        if stats and preset != "SYNC":
            bar = attach_loading_bar(self.card_frame)

            def _fetch():
                cons_data = stats.get_consumption_trend(s_str, e_str) or []
                rec_data = stats.get_reception_trend(s_str, e_str) or []
                return cons_data, rec_data

            def _on_success(result):
                cons_data, rec_data = result
                self._raw_consumption = cons_data
                self._raw_reception = rec_data
                self.render_chart()

            def _on_error(exc):
                logging.error(f"Erreur chargement données historiques du graphique: {exc}")
                self.render_chart()

            run_async(
                self,
                "charts_trends",
                _fetch,
                _on_success,
                on_error=_on_error,
                on_loading=lambda active: set_loading(bar, active),
            )
            return

        self.render_chart()

    def update_charts(self, consumption_data: List[Dict[str, Any]], 
                      reception_data: List[Dict[str, Any]], 
                      stats_manager=None,
                      global_start_date=None, 
                      global_end_date=None):
        """
        Point d'entrée principal appelé par OverviewTab / DashboardTab.
        Maintient une compatibilité 100% avec les appels existants.
        """
        if stats_manager:
            self.stats_manager = stats_manager

        self.set_global_dates(global_start_date, global_end_date)

        preset = self.combo_preset.currentData()
        if preset == "SYNC" or not self.stats_manager:
            self.apply_fetched_trends(consumption_data, reception_data)
        else:
            self._fetch_and_render_data()

    def _update_summary_metrics(self, total_in: float, total_out: float, period_count: int):
        """Met à jour les valeurs dans les badges du haut"""
        net_val = total_in - total_out

        lbl_in = self.badge_in.findChild(QLabel, "val_label")
        if lbl_in:
            lbl_in.setText(format_money(total_in, 'DA'))

        lbl_out = self.badge_out.findChild(QLabel, "val_label")
        if lbl_out:
            lbl_out.setText(format_money(total_out, 'DA'))

        lbl_net = self.badge_net.findChild(QLabel, "val_label")
        if lbl_net:
            prefix = "+" if net_val > 0 else ""
            lbl_net.setText(format_money_ltr(net_val, 'DA', prefix=prefix))
            if net_val > 0:
                lbl_net.setStyleSheet(f"font-size: 11px; font-weight: 800; color: {self.COLOR_IN_BORDER}; border: none; background: transparent;")
            elif net_val < 0:
                lbl_net.setStyleSheet(f"font-size: 11px; font-weight: 800; color: {self.COLOR_OUT_BORDER}; border: none; background: transparent;")
            else:
                lbl_net.setStyleSheet(f"font-size: 11px; font-weight: 800; color: {self.COLOR_TEXT_MAIN}; border: none; background: transparent;")
