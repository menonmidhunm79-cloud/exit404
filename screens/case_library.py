"""Case Library — browse all case files."""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

from components import render_footer
from components.progression import case_progress_html, render_resume_button
from engines import progression_session as psess
from engines import save_manager
from components.case_card import render_case_card
from components.navigation import open_briefing, render_top_nav
from components.ui import html, screen_header
from engines import navigation as nav

if TYPE_CHECKING:
    from screens import ScreenContext


def render(ctx: "ScreenContext") -> None:
    render_top_nav("library")
    cases = ctx.data.cases_in_order()
    open_count = sum(1 for c in cases if c.get("status") != "locked")
    html(screen_header("Evidence Archive // Restricted Access", "Case Library",
                       f"{len(cases)} case files on record · {open_count} open to your clearance."))
    active_id = ctx.state.get(nav.STATE_ACTIVE_CASE)
    store = psess.store_for(ctx.data)
    records = store.case_records(ctx.data.cases) if store else {}
    saves = save_manager.list_saves(store) if store else {}
    for start in range(0, len(cases), 2):
        cols = st.columns(2, gap="large")
        for col, case in zip(cols, cases[start:start + 2]):
            with col:
                render_case_card(case, active=(case["case_id"] == active_id), on_open=open_briefing, key_prefix="lib")
                if store is not None:   # Phase 8: completion status, best grade, attempts, saved game
                    with st.container(key=f"libprog_{case['case_id']}"):
                        html(case_progress_html(records.get(case["case_id"]), saves.get(case["case_id"])))
                        if case.get("status") != "locked":
                            render_resume_button(ctx.data, ctx.state, case["case_id"], key=f"lib_resume_{case['case_id']}")
    render_footer()
