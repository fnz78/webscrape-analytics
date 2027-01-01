"""Plotly chart builders for the webscrape-analytics Streamlit dashboard.

Responsibility:
    Construct clean, minimal Plotly figures strictly from real processed
    datasets and analytical report dictionaries. Returns None when a chart
    cannot be built from empty or missing input.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

_PRIMARY_COLOR = "#2563EB"
_ACCENT_COLOR = "#0F766E"
_SECONDARY_COLOR = "#64748B"


def _apply_clean_layout(
    fig: go.Figure,
    *,
    title: str,
    x_title: str = "",
    y_title: str = "",
) -> None:
    """Apply consistent, minimal typography and spacing across charts."""
    fig.update_layout(
        title=dict(text=title, x=0.0, xanchor="left", font=dict(size=16)),
        xaxis_title=x_title,
        yaxis_title=y_title,
        margin=dict(l=24, r=24, t=52, b=36),
        template="plotly_white",
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
    )


def build_price_distribution_chart(df: pd.DataFrame) -> go.Figure | None:
    """Build a histogram of book prices (GBP)."""
    if df.empty or "price_gbp" not in df.columns:
        return None
    prices = pd.to_numeric(df["price_gbp"], errors="coerce").dropna()
    if prices.empty:
        return None

    fig = px.histogram(
        x=prices,
        nbins=min(20, max(5, int(len(prices) ** 0.5) + 2)),
        color_discrete_sequence=[_PRIMARY_COLOR],
        labels={"x": "Price (GBP)", "y": "Books"},
    )
    fig.update_traces(hovertemplate="Price: £%{x:.2f}<br>Books: %{y}<extra></extra>")
    _apply_clean_layout(fig, title="Price Distribution (GBP)", x_title="Price (£)", y_title="Books")
    return fig


def build_rating_distribution_chart(df: pd.DataFrame) -> go.Figure | None:
    """Build a bar chart showing book counts by star rating (1–5)."""
    if df.empty or "rating" not in df.columns:
        return None
    ratings = pd.to_numeric(df["rating"], errors="coerce").dropna()
    ratings = ratings[ratings.between(1, 5)].astype(int)
    if ratings.empty:
        return None

    counts = ratings.value_counts().reindex([1, 2, 3, 4, 5], fill_value=0).reset_index()
    counts.columns = ["rating", "count"]
    counts["label"] = counts["rating"].map(lambda r: f"{r} ★")

    fig = px.bar(
        counts,
        x="label",
        y="count",
        text="count",
        color_discrete_sequence=[_ACCENT_COLOR],
    )
    fig.update_traces(textposition="outside", hovertemplate="%{x}: %{y} books<extra></extra>")
    _apply_clean_layout(fig, title="Rating Distribution", x_title="Star Rating", y_title="Books")
    return fig


def build_category_distribution_chart(df: pd.DataFrame, *, top_n: int = 15) -> go.Figure | None:
    """Build a horizontal bar chart of book counts per category (top `top_n`)."""
    if df.empty or "category" not in df.columns:
        return None
    categories = df["category"].dropna().astype(str).str.strip()
    categories = categories[categories != ""]
    if categories.empty:
        return None

    counts = categories.value_counts().head(top_n).sort_values(ascending=True).reset_index()
    counts.columns = ["category", "count"]

    fig = px.bar(
        counts,
        x="count",
        y="category",
        orientation="h",
        text="count",
        color_discrete_sequence=[_PRIMARY_COLOR],
    )
    fig.update_traces(textposition="outside", hovertemplate="%{y}: %{x} books<extra></extra>")
    _apply_clean_layout(
        fig,
        title=f"Top {len(counts)} Categories by Book Count",
        x_title="Books",
        y_title="",
    )
    return fig


def build_availability_chart(df: pd.DataFrame) -> go.Figure | None:
    """Build a donut chart of book availability status distribution."""
    if df.empty or "availability" not in df.columns:
        return None
    statuses = df["availability"].fillna("unknown").astype(str).str.strip()
    statuses = statuses.replace("", "unknown")
    if statuses.empty:
        return None

    counts = statuses.value_counts().reset_index()
    counts.columns = ["availability", "count"]

    fig = px.pie(
        counts,
        names="availability",
        values="count",
        hole=0.45,
        color_discrete_sequence=[_ACCENT_COLOR, _PRIMARY_COLOR, _SECONDARY_COLOR],
    )
    fig.update_traces(textinfo="label+percent", hovertemplate="%{label}: %{value}<extra></extra>")
    _apply_clean_layout(fig, title="Availability Distribution")
    return fig


def build_price_by_category_chart(
    report: dict[str, Any],
    *,
    top_n: int = 15,
) -> go.Figure | None:
    """Build a grouped bar chart comparing min, average, and max prices by category."""
    rows = report.get("price_by_category") or []
    if not rows:
        return None

    cat_df = pd.DataFrame(rows).head(top_n)
    melted = cat_df.melt(
        id_vars=["category"],
        value_vars=["min_price", "average_price", "max_price"],
        var_name="metric",
        value_name="price_gbp",
    )
    metric_labels = {
        "min_price": "Min Price",
        "average_price": "Average Price",
        "max_price": "Max Price",
    }
    melted["metric"] = melted["metric"].map(metric_labels)

    fig = px.bar(
        melted,
        x="category",
        y="price_gbp",
        color="metric",
        barmode="group",
        color_discrete_sequence=[_SECONDARY_COLOR, _PRIMARY_COLOR, _ACCENT_COLOR],
    )
    fig.update_traces(hovertemplate="%{x} (%{fullData.name}): £%{y:.2f}<extra></extra>")
    _apply_clean_layout(
        fig,
        title="Price Comparison Across Categories (GBP)",
        x_title="Category",
        y_title="Price (£)",
    )
    fig.update_layout(legend_title_text="Metric")
    return fig
