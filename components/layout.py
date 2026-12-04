"""
Layout components for the EXIT 404 shell.

HTML is rendered through st.markdown(unsafe_allow_html=True). Markdown treats
indented lines as code blocks, so every snippet goes through _html(), which
strips indentation and blank lines. All data-driven text is escaped.
"""

from __future__ import annotations

import base64
from datetime import datetime
from html import escape
from typing import Any, Dict, Iterable, List

import streamlit as st

import config


def _html(markup: str) -> None:
    flat = "".join(line.strip() for line in markup.splitlines() if line.strip())
    st.markdown(flat, unsafe_allow_html=True)


def _icon_data_uri(filename: str) -> str:
    """Embed a local SVG as a data URI (no remote assets, no static server needed)."""
    path = config.ICONS_DIR / filename
    if not path.is_file():
        return ""
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def _chips(items: Iterable[str], variant: str = "") -> str:
    return "".join(f'<span class="x-chip {variant}">{escape(str(i))}</span>' for i in items)


# ---------------------------------------------------------------------------
def render_status_bar() -> None:
    now = datetime.now().strftime("%d %b %Y // %H:%M")
    _html(f"""
    <div class="x-statusbar fade-in">
      <span class="x-statusbar__left"><span class="x-dot pulse"></span>SECURE TERMINAL // NODE-404</span>
      <span class="x-statusbar__right">{escape(now)} &nbsp;|&nbsp; v{escape(config.APP_VERSION)}</span>
    </div>
    """)


def render_hero() -> None:
    icon = _icon_data_uri("exit404_mark.svg")
    icon_tag = f'<img class="x-hero__mark" src="{icon}" alt="" />' if icon else ""
    _html(f"""
    <section class="x-hero scanlines">
      <div class="x-hero__inner fade-in-up">
        {icon_tag}
        <p class="x-eyebrow">Cyber Crime Cell // Case Access Terminal</p>
        <h1 class="x-hero__title glitch" data-text="{escape(config.APP_NAME)}">{escape(config.APP_NAME)}</h1>
        <p class="x-hero__subtitle">{escape(config.APP_SUBTITLE)}</p>
        <p class="x-hero__tagline typing-caret">{escape(config.APP_TAGLINE)}</p>
      </div>
    </section>
    """)


def render_briefing(case: Dict[str, Any], issuer: Dict[str, Any] | None) -> None:
    briefing = case.get("briefing", {})
    objectives: List[str] = briefing.get("objectives", [])
    objective_items = "".join(f"<li>{escape(o)}</li>" for o in objectives)
    issuer_line = (
        f'{escape(issuer.get("name", ""))} — {escape(issuer.get("title", ""))}' if issuer else "Unknown sender"
    )
    _html(f"""
    <article class="x-card x-card--transmission fade-in-up">
      <header class="x-card__header">
        <span class="x-label x-label--alert"><span class="x-dot x-dot--red pulse"></span>Incoming Transmission</span>
        <span class="x-mono x-muted">{escape(case.get("codename", ""))}</span>
      </header>
      <h2 class="x-card__title">{escape(case.get("title", "Untitled Case"))}</h2>
      <div class="x-chip-row">
        {_chips([case.get("difficulty", "").upper()], "x-chip--amber")}
        {_chips([case.get("classification", "")], "x-chip--blue")}
        {_chips([f'~{case.get("estimated_minutes", "?")} min'])}
      </div>
      <p class="x-card__body">{escape(case.get("synopsis", ""))}</p>
      <div class="x-grid-2">
        <div>
          <h3 class="x-section-title">Objectives</h3>
          <ol class="x-list">{objective_items}</ol>
        </div>
        <div>
          <h3 class="x-section-title">Briefing</h3>
          <dl class="x-meta">
            <dt>From</dt><dd>{issuer_line}</dd>
            <dt>Location</dt><dd>{escape(briefing.get("location", "—"))}</dd>
            <dt>Incident</dt><dd class="x-mono">{escape(briefing.get("incident_time", "—"))}</dd>
          </dl>
        </div>
      </div>
      <footer class="x-card__footer x-muted">Investigation modules unlock in the next phase.</footer>
    </article>
    """)


def render_diagnostics(rows: List[Dict[str, str]]) -> None:
    """rows: [{'label':..., 'value':..., 'state': 'ok'|'warn'|'fail'}]"""
    items = "".join(
        f'<div class="x-diag__row"><span class="x-diag__label">{escape(r["label"])}</span>'
        f'<span class="x-diag__value x-state--{escape(r.get("state", "ok"))}">{escape(r["value"])}</span></div>'
        for r in rows
    )
    _html(f'<div class="x-diag x-card">{items}</div>')


def render_footer() -> None:
    _html(f"""
    <footer class="x-footer">
      {escape(config.APP_NAME)} V{escape(config.APP_VERSION)} &nbsp;·&nbsp; {escape(config.APP_PHASE)}
      &nbsp;·&nbsp; All characters and organisations are fictional.
    </footer>
    """)
