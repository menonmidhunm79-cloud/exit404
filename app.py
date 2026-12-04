"""
EXIT 404 V2.0 — Digital Detective Simulator
Streamlit entry point.

Phase 1: page config, global CSS, data loading + validation, diagnostics.
Phase 2: session-state screen router for the visual game interface.
Phase 3: investigation console. Phase 3.1: cinematic intro (once per session).
Phase 8: persistent progression — every run syncs XP, ranks, achievements and
case history to SQLite (only when the game state changed).

Run with:  streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

import config

# st.set_page_config must be the first Streamlit call on the page.
st.set_page_config(
    page_title=f"{config.APP_NAME} — {config.APP_SUBTITLE}",
    page_icon=config.PAGE_ICON,
    layout=config.LAYOUT,
    initial_sidebar_state=config.INITIAL_SIDEBAR_STATE,
)

from components import load_global_styles  # noqa: E402  (imports after page config by design)
from engines import GameData, ValidationReport, intro, load_game_data, navigation, validate_game_data  # noqa: E402
from engines import progression_session  # noqa: E402
from screens import SCREEN_RENDERERS, ScreenContext  # noqa: E402


@st.cache_data(show_spinner=False)
def get_game_data() -> tuple[GameData, ValidationReport]:
    data = load_game_data()
    return data, validate_game_data(data)


def main() -> None:
    config.ensure_directories()
    data, report = get_game_data()
    intro.init_session(st.session_state, st.query_params)  # first run of a session may start on the intro
    navigation.init_state(st.session_state, active_case_id=data.player.get("active_case_id"))
    css_result = load_global_styles()
    # Phase 8: unlock cases earned by closing earlier ones, then record any new progress (idempotent).
    store = progression_session.store_for(data)
    progression_session.apply_case_unlocks(data, store)
    progression_session.sync(st.session_state, data, store)

    screen = navigation.current_screen(st.session_state)
    ctx = ScreenContext(data=data, report=report, css_result=css_result, state=st.session_state)
    # A fresh container key per navigation replays the screen entry animation.
    transition = st.session_state.get(navigation.STATE_TRANSITION, 0)
    with st.container(key=f"screen_{screen}_{transition}"):
        if screen != "intro":
            from components.progression import render_notices
            render_notices(st.session_state)       # rank-ups, achievements, XP gained (shown once)
        SCREEN_RENDERERS[screen](ctx)


main()
