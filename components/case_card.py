"""Case card component used by the Case Library, Main Menu and HQ."""

from __future__ import annotations

from html import escape
from typing import Any, Callable, Dict, Optional

import streamlit as st

from components.assets import background, img
from components.ui import chip, difficulty_pips, html, status_chip


def case_label(case: Dict[str, Any]) -> str:
    """'Case 001 — The Midnight Breach'"""
    return f"Case {case.get('case_number', '???')} — {case.get('title', 'Untitled')}"


def case_card_html(case: Dict[str, Any], active: bool = False, compact: bool = False) -> str:
    locked = case.get("status") == "locked"
    cover = img(background(case.get("cover_asset")), "x-case-card__cover", "")
    lock = '<span class="x-case-card__lock">Classified</span>' if locked else ""
    synopsis = "" if compact else f'<p class="x-case-card__synopsis">{escape(case.get("synopsis", ""))}</p>'
    classes = "x-case-card" + (" is-locked" if locked else "") + (" is-active" if active else "") + (" is-compact" if compact else "")
    return f"""
    <article class="{classes}">
      <div class="x-case-card__media">{cover}{lock}
        <span class="x-case-card__number">CASE {escape(case.get("case_number", "???"))}</span>
      </div>
      <div class="x-case-card__body">
        <div class="x-case-card__row">{status_chip(case.get("status", ""), active)}{difficulty_pips(case.get("difficulty", ""))}</div>
        <h3 class="x-case-card__title">{escape(case.get("title", "Untitled"))}</h3>
        <p class="x-case-card__codename">{escape(case.get("codename", ""))}</p>
        {synopsis}
        <div class="x-case-card__meta">
          {chip(case.get("classification", ""), "blue")}
          {chip(f'~{case.get("estimated_minutes", "?")} min')}
        </div>
      </div>
    </article>
    """


def render_case_card(case: Dict[str, Any], *, active: bool = False, compact: bool = False,
                     on_open: Optional[Callable[..., None]] = None, key_prefix: str = "case") -> None:
    """Card + action button inside a keyed container (CSS hooks: .st-key-casecard_*)."""
    case_id = case.get("case_id", "unknown")
    locked = case.get("status") == "locked"
    with st.container(key=f"casecard_{key_prefix}_{case_id}"):
        html(case_card_html(case, active=active, compact=compact))
        if locked:
            st.button("Clearance Required", key=f"{key_prefix}_open_{case_id}", disabled=True,
                      icon=":material/lock:", help="Close earlier cases to unlock this file.")
        else:
            st.button("Resume Briefing" if active else "Open Briefing", key=f"{key_prefix}_open_{case_id}",
                      type="primary" if active else "secondary", icon=":material/description:",
                      on_click=on_open, args=(case_id,) if on_open else None)
