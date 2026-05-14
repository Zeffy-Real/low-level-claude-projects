"""
Auto Chart Generator — Data-Type-Aware Visualization

Algorithm:
  1. Analyze result columns (numeric vs categorical vs temporal)
  2. Infer best chart type based on data shape
  3. Generate ChartSpec for frontend rendering
  4. Optionally render matplotlib/plotly figures as base64
"""

from typing import Any, Optional

from loguru import logger
import pandas as pd

from .models import ChartSpec, ChartType


def _infer_column_types(columns: list[str], rows: list[dict[str, Any]]) -> dict[str, str]:
    """Classify columns as numeric, categorical, or temporal."""
    if not rows:
        return {}

    df = pd.DataFrame(rows)
    types = {}

    for col in columns:
        if col not in df.columns:
            continue

        series = df[col]

        if pd.api.types.is_datetime64_any_dtype(series):
            types[col] = "temporal"
        elif pd.api.types.is_numeric_dtype(series):
            types[col] = "numeric"
        else:
            types[col] = "categorical"

    return types


def _infer_chart_type(
    col_types: dict[str, str],
    num_numeric: int,
    num_categorical: int,
    num_temporal: int,
    row_count: int,
) -> ChartType:
    """Select optimal chart type based on data shape."""
    if row_count == 0:
        return ChartType.TABLE

    if row_count == 1:
        return ChartType.TABLE

    # Single numeric column — histogram
    if num_numeric == 1 and num_categorical == 0 and num_temporal == 0:
        return ChartType.HISTOGRAM

    # One categorical + one numeric — bar chart
    if num_categorical >= 1 and num_numeric >= 1:
        if row_count <= 10:
            return ChartType.PIE if num_numeric <= 3 else ChartType.BAR
        return ChartType.BAR

    # Temporal + numeric — line chart
    if num_temporal >= 1 and num_numeric >= 1:
        return ChartType.LINE

    # Two numeric columns — scatter
    if num_numeric >= 2:
        return ChartType.SCATTER

    # All categorical — bar chart
    if num_categorical > 0:
        return ChartType.BAR

    return ChartType.TABLE


def _select_axes(
    chart_type: ChartType,
    columns: list[str],
    col_types: dict[str, str],
    rows: list[dict[str, Any]],
) -> tuple[Optional[str], Optional[str]]:
    """Select x and y columns for the chart."""
    if not rows:
        return None, None

    df = pd.DataFrame(rows)
    numeric_cols = [c for c in columns if col_types.get(c) == "numeric"]
    categorical_cols = [c for c in columns if col_types.get(c) == "categorical"]
    temporal_cols = [c for c in columns if col_types.get(c) == "temporal"]

    if chart_type == ChartType.PIE:
        return (categorical_cols[0] if categorical_cols else columns[0],
                numeric_cols[0] if numeric_cols else columns[-1])

    elif chart_type == ChartType.LINE:
        return (temporal_cols[0] if temporal_cols else columns[0],
                numeric_cols[0] if numeric_cols else columns[-1])

    elif chart_type == ChartType.SCATTER:
        if len(numeric_cols) >= 2:
            return numeric_cols[0], numeric_cols[1]
        return columns[0], columns[-1]

    elif chart_type == ChartType.HISTOGRAM:
        return (numeric_cols[0] if numeric_cols else columns[0]), None

    else:  # BAR or default
        x_col = categorical_cols[0] if categorical_cols else columns[0]
        y_col = numeric_cols[0] if numeric_cols else (columns[-1] if len(columns) > 1 else None)
        if y_col == x_col and len(columns) > 1:
            y_col = columns[1]
        return x_col, y_col


def generate_chart_spec(
    question: str,
    columns: list[str],
    rows: list[dict[str, Any]],
) -> Optional[ChartSpec]:
    """Generate an auto-inferred chart specification from query results."""
    if not rows or not columns:
        return None

    try:
        col_types = _infer_column_types(columns, rows)
        num_numeric = sum(1 for v in col_types.values() if v == "numeric")
        num_categorical = sum(1 for v in col_types.values() if v == "categorical")
        num_temporal = sum(1 for v in col_types.values() if v == "temporal")

        chart_type = _infer_chart_type(
            col_types, num_numeric, num_categorical, num_temporal, len(rows)
        )
        x_col, y_col = _select_axes(chart_type, columns, col_types, rows)

        # Build labels/values for pie charts
        labels = None
        values = None
        if chart_type == ChartType.PIE and x_col and y_col:
            df = pd.DataFrame(rows)
            labels = df[x_col].astype(str).tolist()
            values = pd.to_numeric(df[y_col], errors="coerce").fillna(0).tolist()

        spec = ChartSpec(
            chart_type=chart_type,
            title=question[:80],
            x_column=x_col,
            y_column=y_col,
            labels=labels,
            values=values,
            raw_data=rows[:100],
        )
        logger.info(f"Generated {chart_type.value} chart: x={x_col}, y={y_col}")
        return spec

    except Exception as e:
        logger.warning(f"Chart generation failed: {e}")
        return None
