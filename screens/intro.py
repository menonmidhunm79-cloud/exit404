"""Intro — cinematic opening before the Main Menu (plays once per browser session)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st
import streamlit.components.v1 as components

from components.intro import intro_html, keyboard_bridge_html
from components.ui import html
from engines import intro

if TYPE_CHECKING:
    from screens import ScreenContext


def _finish() -> None:
    intro.finish(st.session_state, st.query_params)


def render(ctx: "ScreenContext") -> None:
    html(intro_html(replay=bool(ctx.state.get(intro.STATE_REPLAY))))
    with st.container(key="intro_controls"):
        st.button("Skip Intro", key="intro_skip", icon=":material/skip_next:", on_click=_finish,
                  help="Go straight to the Main Menu")
    with st.container(key="intro_prompt"):
        st.button("Press Enter to Begin", key="intro_begin", type="primary",
                  icon=":material/keyboard_return:", on_click=_finish)
    # Zero-height bridge: lets the Enter key press the Begin button.
    with st.container(key="intro_bridge"):
        components.html(keyboard_bridge_html(), height=0)
