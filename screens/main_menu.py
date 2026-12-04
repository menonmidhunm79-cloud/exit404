"""Main Menu — the game's title screen (extends the Phase 1 welcome shell)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

import config
from components import render_diagnostics, render_footer, render_hero, render_status_bar
from components.case_card import case_label, render_case_card
from components.navigation import goto, open_briefing
from components.stats import player_badge_html
from components.ui import html, section_heading
from components.intro import menu_fade_html
from engines import intro
from engines import investigation_session as inv
from engines import navigation as nav

if TYPE_CHECKING:
    from screens import ScreenContext


def _continue() -> None:
    """Resume an in-progress investigation if there is one, otherwise open HQ."""
    active = st.session_state.get(nav.STATE_ACTIVE_CASE)
    investigation = inv.get_state(st.session_state, active) if active else None
    if investigation and not investigation.is_complete:
        nav.go_to(st.session_state, "investigation", active)
    else:
        nav.continue_investigation(st.session_state)


def _first_open_case_id(ctx: "ScreenContext") -> str:
    for case in ctx.data.cases_in_order():
        if case.get("status") in ("available", "in_progress"):
            return case["case_id"]
    return config.DEFAULT_CASE_ID


def _replay_intro() -> None:
    intro.replay(st.session_state)


def build_diagnostics(ctx: "ScreenContext") -> list[dict]:
    css, report, data = ctx.css_result, ctx.report, ctx.data
    loaded_families = sorted({f.rsplit(" ", 1)[0] for f in css.fonts_loaded})
    missing_bundled = [f for f in css.fonts_missing if f.rsplit(" ", 1)[0] in config.BUNDLED_FONT_FAMILIES]
    missing_preferred = sorted({f.rsplit(" ", 1)[0] for f in css.fonts_missing} & set(config.PREFERRED_FONT_FAMILIES))
    font_state = "fail" if missing_bundled else "ok"
    font_value = f"{len(css.fonts_loaded)} faces embedded ({', '.join(loaded_families)})"
    if missing_preferred:
        font_value += f" · preferred not installed: {', '.join(missing_preferred)} (fallbacks active)"
    return [
        {"label": "Configuration", "value": f"{config.APP_NAME} v{config.APP_VERSION} · {config.APP_PHASE}", "state": "ok"},
        {"label": "Stylesheets",
         "value": f"{len(css.loaded)}/{len(config.CSS_FILES)} loaded"
                  + (f" — missing: {', '.join(css.missing)}" if css.missing else ""),
         "state": "ok" if css.ok else "fail"},
        {"label": "Fonts", "value": font_value, "state": font_state},
        {"label": "Data files", "value": f"{data.files_loaded} JSON files parsed", "state": "ok" if data.files_loaded else "fail"},
        {"label": "Case data", "value": report.summary_line(), "state": "ok" if report.ok else "fail"},
    ]


def render(ctx: "ScreenContext") -> None:
    data, state = ctx.data, ctx.state
    if intro.consume_just_finished(state):
        html(menu_fade_html())
    render_status_bar()
    with st.container(key="menu_hero"):
        render_hero()

    left, right = st.columns([5, 7], gap="large")
    with left:
        html(section_heading("Terminal Menu", "Select operation"))
        active_id = state.get(nav.STATE_ACTIVE_CASE)
        active_case = data.get_case(active_id) if active_id else None
        with st.container(key="main_menu"):
            st.button("New Investigation", key="menu_new", type="primary", icon=":material/play_arrow:",
                      on_click=open_briefing, args=(_first_open_case_id(ctx),))
            st.button(f"Continue — {active_case['title']}" if active_case else "Continue",
                      key="menu_continue", icon=":material/history:", disabled=not nav.can_continue(state),
                      help=None if active_case else "Accept a case to enable Continue.", on_click=_continue)
            st.button("Case Library", key="menu_library", icon=":material/folder_open:", on_click=goto, args=("library",))
            st.button("Detective's Library", key="menu_handbook", icon=":material/menu_book:", on_click=goto, args=("handbook",))
            st.button("Player Profile", key="menu_profile", icon=":material/badge:", on_click=goto, args=("profile",))
            st.button("Headquarters", key="menu_hq", icon=":material/hub:", on_click=goto, args=("hq",))
            st.button("Replay Intro", key="menu_intro", icon=":material/movie:", on_click=_replay_intro)

    with right:
        html(section_heading("Detective on Duty", "Session profile"))
        html(f'<div class="x-card x-card--flat">{player_badge_html(data.player)}</div>')
        featured = data.get_case(active_id) if active_id else data.get_case(_first_open_case_id(ctx))
        if featured:
            label = "Active Investigation" if active_id else "Priority Case"
            html(section_heading(label, case_label(featured)))
            render_case_card(featured, active=bool(active_id), compact=True, on_open=open_briefing, key_prefix="menu")

    if config.FEATURES.get("show_system_diagnostics"):
        with st.expander("System diagnostics", expanded=not ctx.report.ok):
            render_diagnostics(build_diagnostics(ctx))
            for message in ctx.report.errors:
                st.error(message)
            for message in ctx.report.warnings:
                st.warning(message)

    render_footer()
