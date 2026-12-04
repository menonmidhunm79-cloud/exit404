"""
Chart renderers for the Analysis Lab (no Streamlit import, so they are testable).

Specs from engines/chart_specs.py become Plotly figures when Plotly is
installed (interactive: hover, zoom, legend toggling), or a static SVG of
the same data otherwise. Both read only the spec — they cannot invent numbers.
"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, List, Optional

COLORS = {"cyan": "#13ADBD", "amber": "#CC9131", "blue": "#2389FF", "red": "#F05252",
          "violet": "#A07AE8", "green": "#4FB566", "grey": "#7D889C", "white": "#C9D3E3"}
INK = "#E8EEF7"
MUTED = "#8E9AB0"
GRID = "rgba(232,238,247,0.07)"
FONT_UI = "Jura, Rajdhani, 'Segoe UI', sans-serif"
FONT_MONO = "'IBM Plex Mono', Consolas, monospace"


def plotly_available() -> bool:
    try:
        import plotly.graph_objects  # noqa: F401
        return True
    except ImportError:
        return False


def color(name: Optional[str]) -> str:
    return COLORS.get(name or "", COLORS["cyan"])


# ============================================================================ Plotly
def to_plotly(spec: Dict[str, Any]):
    """Build a plotly Figure from a chart spec (requires plotly)."""
    import plotly.graph_objects as go

    kind = spec.get("type")
    fig = go.Figure()
    if kind == "heatmap":
        fig.add_trace(go.Heatmap(z=spec["z"], x=spec["x"], y=spec["y"], zmin=-1, zmax=1,
                                 colorscale=[[0, COLORS["amber"]], [0.5, "#26304A"], [1, COLORS["cyan"]]],
                                 hovertemplate="%{y} × %{x}<br>r = %{z:.3f}<extra></extra>",
                                 texttemplate="%{z:.2f}", xgap=2, ygap=2))
    for s in spec.get("series", []):
        c = color(s.get("color"))
        if kind in ("bar", "stacked_bar"):
            fig.add_trace(go.Bar(x=s["x"], y=s["y"], name=s["name"], marker=dict(color=c, line=dict(width=0)),
                                 hovertemplate="%{x}<br>%{y:,}<extra>" + escape(s["name"]) + "</extra>"))
        elif kind == "hbar":
            fig.add_trace(go.Bar(x=s["x"], y=s["y"], name=s["name"], orientation="h", marker=dict(color=c),
                                 hovertemplate="%{y}<br>%{x:,}<extra>" + escape(s["name"]) + "</extra>"))
        elif kind in ("scatter", "timeline"):
            fig.add_trace(go.Scatter(x=s["x"], y=s["y"], name=s["name"], mode="markers", text=s.get("text"),
                                     marker=dict(color=c, size=9 if kind == "timeline" else 8,
                                                 symbol="line-ns-open" if kind == "timeline" else "circle",
                                                 line=dict(width=2 if kind == "timeline" else 1, color=c if kind == "timeline" else "#151E32")),
                                     hovertemplate=("%{x}<br>%{text}" if s.get("text") else "%{x}<br>%{y:,}") + "<extra>" + escape(s["name"]) + "</extra>"))
    fig.update_layout(
        title=dict(text=spec.get("title", ""), font=dict(family=FONT_UI, size=15, color=INK), x=0, xanchor="left"),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT_UI, color=MUTED, size=12),
        margin=dict(l=10, r=10, t=48, b=10), height=spec.get("height", 360 if kind != "timeline" else 300),
        barmode="stack" if kind == "stacked_bar" or spec.get("stacked") else "group", bargap=0.18,
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=1, xanchor="right", font=dict(color=INK)),
        showlegend=len(spec.get("series", [])) > 1,
        hoverlabel=dict(bgcolor="#151E32", bordercolor="#2389FF", font=dict(family=FONT_MONO, color=INK, size=12)),
    )
    axis = dict(gridcolor=GRID, zeroline=False, linecolor="rgba(232,238,247,.15)", tickfont=dict(family=FONT_MONO, size=11))
    fig.update_xaxes(title_text=spec.get("x_title", ""), **axis)
    fig.update_yaxes(title_text=spec.get("y_title", ""), **axis)
    if kind == "hbar":
        fig.update_yaxes(automargin=True)
    return fig


# ============================================================================ SVG fallback
def _num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _legend(series: List[Dict[str, Any]]) -> str:
    if len(series) < 2:
        return ""
    return '<div class="x-chart__legend">' + "".join(
        f'<span><i style="background:{color(s.get("color"))}"></i>{escape(str(s["name"]))}</span>' for s in series) + "</div>"


def _frame(spec: Dict[str, Any], svg: str) -> str:
    return (f'<figure class="x-chart"><figcaption class="x-chart__title">{escape(spec.get("title", ""))}</figcaption>'
            f'{_legend(spec.get("series", []))}{svg}</figure>')


def _hbar_svg(spec: Dict[str, Any]) -> str:
    series = spec.get("series", [])
    labels = list(series[0]["y"]) if series else []
    totals = [sum(_num(s["x"][i]) for s in series) for i in range(len(labels))]
    vmax = max(totals or [1]) or 1
    row, left, width = 26, 150, 600
    height = row * len(labels) + 10
    parts = [f'<svg viewBox="0 0 {left + width + 70} {height}" role="img" aria-label="{escape(spec.get("title", ""))}">']
    for i, label in enumerate(reversed(labels)):
        idx = len(labels) - 1 - i
        y = 5 + i * row
        parts.append(f'<text x="{left - 8}" y="{y + 15}" class="x-chart__tick" text-anchor="end">{escape(str(label))[:22]}</text>')
        x = left
        for s in series:
            w = _num(s["x"][idx]) / vmax * width
            if w > 0:
                parts.append(f'<rect x="{x:.1f}" y="{y + 3}" width="{max(w - 2, 1):.1f}" height="{row - 8}" rx="3" fill="{color(s.get("color"))}">'
                             f'<title>{escape(str(label))} · {escape(str(s["name"]))}: {_num(s["x"][idx]):,.0f}</title></rect>')
            x += w
        parts.append(f'<text x="{x + 6:.1f}" y="{y + 15}" class="x-chart__value">{totals[idx]:,.0f}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _bar_svg(spec: Dict[str, Any]) -> str:
    series = spec.get("series", [])
    labels = list(series[0]["x"]) if series else []
    totals = [sum(_num(s["y"][i]) for s in series) for i in range(len(labels))]
    vmax = max(totals or [1]) or 1
    W, H, base, left = 1000, 240, 210, 46
    step = (W - left) / max(len(labels), 1)
    parts = [f'<svg viewBox="0 0 {W} {H + 24}" role="img" aria-label="{escape(spec.get("title", ""))}">',
             f'<line x1="{left}" y1="{base}" x2="{W}" y2="{base}" class="x-chart__axis"/>',
             f'<text x="{left - 6}" y="{base - 180 + 4}" class="x-chart__tick" text-anchor="end">{vmax:,.0f}</text>']
    every = max(1, len(labels) // 12)
    for i, label in enumerate(labels):
        x = left + i * step
        y = base
        for s in series:
            h = _num(s["y"][i]) / vmax * 180
            if h > 0:
                parts.append(f'<rect x="{x + 1:.1f}" y="{y - h:.1f}" width="{max(step - 3, 1):.1f}" height="{max(h - 1, .5):.1f}" rx="2" '
                             f'fill="{color(s.get("color"))}"><title>{escape(str(label))} · {escape(str(s["name"]))}: {_num(s["y"][i]):,.0f}</title></rect>')
            y -= h
        if i % every == 0:
            parts.append(f'<text x="{x + step / 2:.1f}" y="{base + 16}" class="x-chart__tick" text-anchor="middle">{escape(str(label))[:12]}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _points_svg(spec: Dict[str, Any]) -> str:
    import pandas as pd  # local: only needed for the fallback

    series = spec.get("series", [])
    times = [pd.Timestamp(t) for s in series for t in s["x"] if t]
    if not times:
        return '<p class="x-muted x-small">No events in range.</p>'
    t0, t1 = min(times), max(times)
    span = max((t1 - t0).total_seconds(), 1)
    timeline = spec.get("type") == "timeline"
    lanes = [s["name"] for s in series]
    ys = [_num(v) for s in series for v in s["y"]] if not timeline else [0]
    ymin, ymax = (min(ys), max(ys)) if not timeline else (0, 1)
    W, H, left = 1000, 60 + 46 * len(lanes) if timeline else 280, 110 if timeline else 90
    parts = [f'<svg viewBox="0 0 {W} {H + 22}" role="img" aria-label="{escape(spec.get("title", ""))}">']
    if not timeline:  # y-axis extent labels
        parts.append(f'<text x="{left - 10}" y="34" class="x-chart__tick" text-anchor="end">{ymax:,.0f}</text>'
                     f'<text x="{left - 10}" y="{H - 16}" class="x-chart__tick" text-anchor="end">{ymin:,.0f}</text>'
                     f'<line x1="{left - 4}" y1="30" x2="{left - 4}" y2="{H - 20}" class="x-chart__axis"/>')
    for i, s in enumerate(series):
        c = color(s.get("color"))
        if timeline:
            y = 30 + i * 46
            parts.append(f'<line x1="{left}" y1="{y}" x2="{W - 10}" y2="{y}" class="x-chart__axis"/>'
                         f'<text x="{left - 10}" y="{y + 4}" class="x-chart__tick" text-anchor="end">{escape(str(s["name"]))}</text>')
        for j, t in enumerate(s["x"]):
            x = left + (pd.Timestamp(t) - t0).total_seconds() / span * (W - left - 20)
            if timeline:
                y_pt = 30 + i * 46
                label = (s.get("text") or [""] * len(s["x"]))[j]
                parts.append(f'<line x1="{x:.1f}" y1="{y_pt - 10}" x2="{x:.1f}" y2="{y_pt + 10}" stroke="{c}" stroke-width="2">'
                             f'<title>{escape(str(t))} — {escape(str(label))}</title></line>')
            else:
                yv = _num(s["y"][j])
                y_pt = H - 20 - (yv - ymin) / ((ymax - ymin) or 1) * (H - 50)
                parts.append(f'<circle cx="{x:.1f}" cy="{y_pt:.1f}" r="4" fill="{c}" stroke="#151E32" stroke-width="1.5">'
                             f'<title>{escape(str(t))}: {yv:,.0f}</title></circle>')
    parts.append(f'<text x="{left}" y="{H + 16}" class="x-chart__tick">{t0:%d %b %H:%M}</text>'
                 f'<text x="{W - 10}" y="{H + 16}" class="x-chart__tick" text-anchor="end">{t1:%d %b %H:%M}</text></svg>')
    return "".join(parts)


def _heatmap_svg(spec: Dict[str, Any]) -> str:
    xs, ys, z = spec.get("x", []), spec.get("y", []), spec.get("z", [])
    cell, left, top = 78, 150, 28
    parts = [f'<svg viewBox="0 0 {left + cell * len(xs) + 10} {top + cell * len(ys) // 2 + 10}" role="img">']
    for j, name in enumerate(xs):
        parts.append(f'<text x="{left + j * cell + cell / 2}" y="{top - 8}" class="x-chart__tick" text-anchor="middle">{escape(str(name))[:14]}</text>')
    for i, name in enumerate(ys):
        y = top + i * cell // 2
        parts.append(f'<text x="{left - 8}" y="{y + 24}" class="x-chart__tick" text-anchor="end">{escape(str(name))[:20]}</text>')
        for j, v in enumerate(z[i]):
            v = _num(v)
            tone = COLORS["cyan"] if v >= 0 else COLORS["amber"]
            parts.append(f'<rect x="{left + j * cell}" y="{y}" width="{cell - 2}" height="{cell // 2 - 2}" rx="3" fill="{tone}" '
                         f'fill-opacity="{0.08 + abs(v) * 0.8:.2f}"><title>r = {v:.3f}</title></rect>'
                         f'<text x="{left + j * cell + cell / 2}" y="{y + 24}" class="x-chart__value" text-anchor="middle">{v:.2f}</text>')
    parts.append("</svg>")
    return "".join(parts)


def to_svg_html(spec: Dict[str, Any]) -> str:
    kind = spec.get("type")
    if kind == "heatmap":
        return _frame(spec, _heatmap_svg(spec))
    if not spec.get("series"):
        return _frame(spec, '<p class="x-muted x-small">No data for this chart.</p>')
    body = {"hbar": _hbar_svg, "bar": _bar_svg, "stacked_bar": _bar_svg}.get(kind, _points_svg)(spec)
    return _frame(spec, body)
