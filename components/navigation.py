"""
In-game navigation bar and button callbacks.

Buttons use on_click callbacks, so session state is updated before the
rerun that follows the click — no explicit st.rerun() needed.
"""

from __future__ import annotations

from html import escape
from typing import Optional

import streamlit as st

import config
from components.assets import icon, img
from components.ui import html
from engines import navigation as nav

NAV_ICONS = {
    "menu": ":material/home:",
    "hq": ":material/hub:",
    "library": ":material/folder_open:",
    "handbook": ":material/menu_book:",
    "profile": ":material/badge:",
    "briefing": ":material/description:",
    "investigation": ":material/travel_explore:",
    "vault": ":material/inventory_2:",
    "interview": ":material/forum:",
    "lab": ":material/query_stats:",
}
NAV_SHORT = {"hq": "HQ", "library": "Cases", "vault": "Vault", "lab": "Lab", "handbook": "Library", "profile": "Profile", "menu": "Menu"}


# --- callbacks (also used by screens) ---------------------------------------
def goto(screen: str, case_id: Optional[str] = None) -> None:
    nav.go_to(st.session_state, screen, case_id)


def open_briefing(case_id: str) -> None:
    nav.go_to(st.session_state, "briefing", case_id)


def accept_case(case_id: str) -> None:
    nav.accept_case(st.session_state, case_id)


def go_back() -> None:
    nav.go_back(st.session_state)


def enter_investigation(data, case_id: str) -> None:
    """Activate the case, start (or resume) its investigation and open the console."""
    from engines import investigation_session as inv
    nav.enter_investigation(st.session_state, case_id)
    inv.start_or_resume(st.session_state, data, case_id)


# --- components --------------------------------------------------------------
def nav_button(screen: str, label: Optional[str] = None, *, key: str, primary: bool = False,
               disabled: bool = False, help_text: Optional[str] = None, case_id: Optional[str] = None,
               icon_name: Optional[str] = None) -> bool:
    return st.button(
        label or config.SCREENS[screen], key=key, type="primary" if primary else "secondary",
        icon=icon_name or NAV_ICONS.get(screen), disabled=disabled, help=help_text,
        on_click=goto, args=(screen, case_id),
    )


def render_top_nav(current: str) -> None:
    """Brand + section tabs + menu button, shown on every in-game screen."""
    with st.container(key="topnav"):
        cols = st.columns([2.2] + [1] * len(config.NAV_SCREENS) + [0.9], vertical_alignment="center")
        with cols[0]:
            html(f'<div class="x-brand">{img(icon("nav_hq"), "x-brand__icon")}'
                 f'<span class="x-brand__name">{escape(config.APP_NAME)}</span>'
                 f'<span class="x-brand__screen">// {escape(config.SCREENS.get(current, ""))}</span></div>')
        for col, screen in zip(cols[1:-1], config.NAV_SCREENS):
            with col:
                nav_button(screen, NAV_SHORT[screen], key=f"topnav_{screen}", primary=(screen == current))
        with cols[-1]:
            nav_button("menu", NAV_SHORT["menu"], key="topnav_menu")
