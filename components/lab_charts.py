"""
Streamlit glue for Analysis Lab charts: Plotly when installed, SVG fallback otherwise.
The figure builders live in engines/chart_render.py.
"""

from __future__ import annotations

from typing import Any, Dict

from engines.chart_render import COLORS, plotly_available, to_plotly, to_svg_html  # noqa: F401  (re-exported)


# ============================================================================ Streamlit
def stretch_kwargs() -> Dict[str, Any]:
    """Full-width keyword for st.dataframe / st.plotly_chart on old and new Streamlit."""
    import streamlit as st

    try:
        major, minor = (int(p) for p in str(st.__version__).split(".")[:2])
    except (ValueError, AttributeError):
        major, minor = 1, 42
    return {"width": "stretch"} if (major, minor) >= (1, 46) else {"use_container_width": True}


def render(spec: Dict[str, Any], key: str) -> None:
    import streamlit as st

    if plotly_available():
        fig = to_plotly(spec)
        cfg = {"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"], "toImageButtonOptions": {"format": "png"}}
        try:
            st.plotly_chart(fig, key=key, config=cfg, theme=None, **stretch_kwargs())
        except Exception:  # noqa: BLE001 - versions differ in which width keyword they accept
            st.plotly_chart(fig, key=key, config=cfg, theme=None, use_container_width=True)
    else:
        from components.ui import html
        html(to_svg_html(spec))
