"""
Small UI primitives shared by all components: chips, difficulty pips,
section headings, panels, empty states and date formatting.
All functions return HTML strings; render with html().
"""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Iterable, Optional

import streamlit as st

import config
from components.assets import compact, icon, img

ROLE_VARIANT = {"suspect": "red", "ally": "cyan", "witness": "blue", "victim": "amber", "informant": "amber"}
STATUS_VARIANT = {"locked": "muted", "available": "cyan", "in_progress": "amber", "solved": "blue", "cold": "muted"}


def html(markup: str) -> None:
    """Render an HTML string (flattened) via st.markdown."""
    st.markdown(compact(markup), unsafe_allow_html=True)


def chip(text: str, variant: str = "") -> str:
    cls = f"x-chip x-chip--{variant}" if variant else "x-chip"
    return f'<span class="{cls}">{escape(str(text))}</span>'


def chips(items: Iterable[str], variant: str = "") -> str:
    return "".join(chip(i, variant) for i in items)


def status_chip(status: str, active: bool = False) -> str:
    if active:
        return chip("Active Investigation", "amber")
    return chip(config.STATUS_LABELS.get(status, status.title()), STATUS_VARIANT.get(status, ""))


def difficulty_pips(difficulty: str) -> str:
    label, level = config.DIFFICULTY_LABELS.get(difficulty, (difficulty.title(), 1))
    pips = "".join(f'<i class="x-pip{" is-on" if i < level else ""}"></i>' for i in range(4))
    return (f'<span class="x-difficulty x-difficulty--{escape(difficulty)}" title="Difficulty: {escape(label)}">'
            f'<span class="x-pips">{pips}</span><span class="x-difficulty__label">{escape(label)}</span></span>')


def section_heading(title: str, kicker: str = "", icon_name: Optional[str] = None) -> str:
    ico = img(icon(icon_name), "x-heading__icon") if icon_name else ""
    kick = f'<span class="x-heading__kicker">{escape(kicker)}</span>' if kicker else ""
    return f'<div class="x-heading">{ico}<span class="x-heading__title">{escape(title)}</span>{kick}</div>'


def screen_header(eyebrow: str, title: str, subtitle: str = "") -> str:
    sub = f'<p class="x-screen-header__subtitle">{escape(subtitle)}</p>' if subtitle else ""
    return (f'<header class="x-screen-header"><p class="x-eyebrow">{escape(eyebrow)}</p>'
            f'<h1 class="x-screen-header__title">{escape(title)}</h1>{sub}</header>')


def empty_state(title: str, body: str, icon_name: str = "clue") -> str:
    return (f'<div class="x-empty">{img(icon(icon_name), "x-empty__icon")}'
            f'<p class="x-empty__title">{escape(title)}</p><p class="x-empty__body">{escape(body)}</p></div>')


def notice(text: str, variant: str = "amber") -> str:
    return f'<div class="x-notice x-notice--{variant}">{escape(text)}</div>'


def format_timestamp(value: Optional[str]) -> str:
    """'2026-11-14T02:14:00+05:30' -> '14 Nov 2026 · 02:14 IST'."""
    if not value:
        return "—"
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return value
    zone = ""
    if moment.utcoffset() is not None:
        minutes = int(moment.utcoffset().total_seconds() // 60)
        zone = " IST" if minutes == 330 else f" UTC{minutes // 60:+03d}:{abs(minutes) % 60:02d}"
    return moment.strftime("%d %b %Y · %H:%M") + zone


def format_date(value: Optional[str]) -> str:
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(value).strftime("%d %b %Y")
    except ValueError:
        return value
