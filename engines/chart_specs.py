"""
Chart specifications — plain, JSON-serialisable descriptions of charts
built from analysis results.

The UI turns a spec into a Plotly figure (components/lab_charts.py), or
into a lightweight SVG when Plotly is not installed. Keeping specs as data
makes every chart testable without a browser and guarantees that what is
drawn is exactly what the analysis computed.

Spec shape:
    {"type": "bar" | "stacked_bar" | "hbar" | "line" | "scatter" | "heatmap" | "timeline",
     "title": str, "x_title": str, "y_title": str,
     "series": [{"name", "x": [...], "y": [...], "text": [...], "color": "cyan"}],
     "z": [[...]], "x": [...], "y": [...]          # heatmap only
    }
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

# Fixed categorical order, validated for colour-vision deficiency on the dark panel (#151E32).
PALETTE = ["cyan", "amber", "blue", "red", "violet", "green"]


def _py(value: Any) -> Any:
    """numpy / pandas scalars -> plain Python (timestamps -> ISO strings)."""
    if isinstance(value, (pd.Timestamp, np.datetime64)):
        return pd.Timestamp(value).strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, np.generic):
        return value.item()
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    return value


def _list(values) -> List[Any]:
    return [_py(v) for v in list(values)]


def missing_chart(missing: pd.DataFrame) -> Dict[str, Any]:
    return {"type": "hbar", "title": "Missing values per column", "x_title": "Missing cells", "y_title": "",
            "series": [{"name": "Missing", "x": _list(missing["missing"]), "y": _list(missing["column"]), "color": "amber"}]}


def frequency_chart(freq: pd.DataFrame, title: str, color: str = "cyan", top: int = 12) -> Dict[str, Any]:
    data = freq.head(top).iloc[::-1]
    return {"type": "hbar", "title": title, "x_title": "Records", "y_title": "",
            "series": [{"name": "Records", "x": _list(data["count"]), "y": _list(data["value"]), "color": color}]}


def histogram_chart(values: pd.Series, title: str, bins: int = 20, x_title: str = "") -> Dict[str, Any]:
    """Bins are computed with NumPy here, so Plotly and the SVG fallback show identical bars."""
    data = pd.to_numeric(values, errors="coerce").dropna().to_numpy(dtype=float)
    if data.size == 0:
        return {"type": "bar", "title": title, "series": []}
    counts, edges = np.histogram(data, bins=bins)
    labels = [f"{edges[i]:,.0f}–{edges[i + 1]:,.0f}" for i in range(len(counts))]
    return {"type": "bar", "title": title, "x_title": x_title, "y_title": "Count",
            "series": [{"name": "Count", "x": labels, "y": _list(counts), "color": "blue"}]}


def fold_columns(table: pd.DataFrame, keep: int = len(PALETTE) - 1) -> pd.DataFrame:
    """Keep the largest series; fold the rest into 'Other' (hues are never cycled)."""
    if table.shape[1] <= keep + 1:
        return table
    order = table.sum().sort_values(ascending=False, kind="mergesort").index
    out = table[list(order[:keep])].copy()
    out["Other"] = table[list(order[keep:])].sum(axis=1)
    return out


# Values with an established meaning keep it in every chart (failed is always red).
SEMANTIC = {"failed": "red", "error": "red", "crit": "red", "denied": "red", "flagged": "red",
            "success": "cyan", "ok": "cyan", "normal": "blue", "info": "blue", "Other": "grey"}


def _color(i: int, name: str) -> str:
    return SEMANTIC.get(name, SEMANTIC.get(name.lower(), PALETTE[min(i, len(PALETTE) - 1)]))


def _assign(names: List[str]) -> List[str]:
    """Semantic colours first; remaining series take palette hues in fixed order, skipping ones already used."""
    used = {SEMANTIC.get(n, SEMANTIC.get(n.lower())) for n in names} - {None}
    free = iter([c for c in PALETTE if c not in used] + ["grey"] * len(names))
    return [SEMANTIC.get(n, SEMANTIC.get(n.lower())) or next(free) for n in names]


def stacked_hourly_chart(table: pd.DataFrame, title: str) -> Dict[str, Any]:
    table = fold_columns(table)
    x = [f"{h:02d}:00" for h in table.index]
    if list(table.columns) == ["count"]:
        series = [{"name": "Events", "x": x, "y": _list(table["count"]), "color": "cyan"}]
    else:
        colors = _assign([str(c) for c in table.columns])
        series = [{"name": str(col), "x": x, "y": _list(table[col]), "color": colors[i]}
                  for i, col in enumerate(table.columns)]
    return {"type": "stacked_bar", "title": title, "x_title": "Hour of day", "y_title": "Events", "series": series}


def window_chart(table: pd.DataFrame, title: str) -> Dict[str, Any]:
    table = fold_columns(table)
    x = [pd.Timestamp(t).strftime("%H:%M") for t in table.index]
    colors = _assign([str(c) for c in table.columns])
    series = [{"name": str(col), "x": x, "y": _list(table[col]), "color": colors[i]}
              for i, col in enumerate(table.columns)]
    return {"type": "stacked_bar", "title": title, "x_title": "Time", "y_title": "Events", "series": series}


def ip_chart(ip_table: pd.DataFrame, top: int = 10) -> Dict[str, Any]:
    data = ip_table.head(top).iloc[::-1]
    ok = (data["events"] - data["failed"]).clip(lower=0)
    return {"type": "hbar", "title": "Activity by source IP (top by failures)", "x_title": "Events", "y_title": "",
            "stacked": True,
            "series": [{"name": "Failed", "x": _list(data["failed"]), "y": _list(data["ip"]), "color": "red"},
                       {"name": "Other", "x": _list(ok), "y": _list(data["ip"]), "color": "blue"}]}


def scatter_time_chart(frame: pd.DataFrame, time_col: str, y_col: str, group_col: Optional[str], title: str,
                       y_title: str = "", text_col: Optional[str] = None, limit: int = 2000) -> Dict[str, Any]:
    data = frame.head(limit)
    groups = [("All", data)] if not group_col else list(data.groupby(group_col, sort=True))
    series = []
    for i, (name, part) in enumerate(groups[:len(PALETTE)]):
        series.append({"name": str(name), "x": _list(part[time_col]), "y": _list(part[y_col]),
                       "text": _list(part[text_col].astype(str)) if text_col else None,
                       "color": {"flagged": "red", "normal": "blue"}.get(str(name), _color(i, str(name)))})
    return {"type": "scatter", "title": title, "x_title": "Time", "y_title": y_title or y_col, "series": series}


def heatmap_chart(matrix: pd.DataFrame, title: str) -> Dict[str, Any]:
    return {"type": "heatmap", "title": title, "x": _list(matrix.columns), "y": _list(matrix.index),
            "z": [[_py(v) for v in row] for row in matrix.to_numpy()]}


def timeline_chart(timeline: pd.DataFrame, title: str = "Event timeline") -> Dict[str, Any]:
    series = []
    for i, (lane, part) in enumerate(timeline.groupby("lane", sort=False)):
        series.append({"name": str(lane), "x": _list(part["time"]), "y": [str(lane)] * len(part),
                       "text": _list(part["event"]), "color": _color(i, str(lane))})
    return {"type": "timeline", "title": title, "x_title": "Time", "y_title": "", "series": series}
