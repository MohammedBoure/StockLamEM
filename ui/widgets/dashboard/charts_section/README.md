# Charts Section Package (`ui/widgets/dashboard/charts_section/`)

Modularized comparative stock flow chart section preserving the `ui.widgets.dashboard.charts_section` API.

## Files and Purpose

- **`__init__.py`**: Public facade exporting `ChartHoverCard` and `ChartsSection`.
- **`_hover_card.py`**: Floating tooltip overlay card (`ChartHoverCard`).
- **`_aggregation.py`**: `ChartsAggregationMixin` (date range parsing, period bucketing, KPI summary aggregation, async trend loading via `ui.async_loader`, and `apply_fetched_trends` for shared pre-fetched data without duplicate queries).
- **`_rendering.py`**: `ChartsRenderingMixin` (grouped/net flow QtCharts rendering, Y-axis scaling, hover/click callbacks).
- **`_widget.py`**: `ChartsSection` toolbar, preset/granularity controls, view mode toggle, and RTL/LTR retranslation.
