"""Cybercrime Headquarters — the player's hub between investigations."""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

from components import render_footer
from components.mission import discoveries_html, division_status_html, mission_banner_html, objectives_html
from components.navigation import enter_investigation, goto, open_briefing, render_top_nav
from components.achievements import recent_achievements_html
from components.progression import activity_html, history_html, player_view, rank_card_html, render_resume_button
from components.stats import player_badge_html, stats_grid_html
from engines import progression_session as psess
from engines import save_manager
from components.ui import empty_state, html, notice, screen_header, section_heading
from engines import investigation_session as inv
from engines import navigation as nav

if TYPE_CHECKING:
    from screens import ScreenContext


def render(ctx: "ScreenContext") -> None:
    data, state = ctx.data, ctx.state
    store = psess.store_for(data)
    player = player_view(data.player, store)
    render_top_nav("hq")
    first_name = player.get("display_name", "Detective").split()[-1]
    html(screen_header("Cyber Crime Cell // Operations Floor", "Cybercrime Headquarters",
                       f"Welcome back, Detective {first_name}. The night shift is quiet. For now."))

    # Row 1 — player overview + rank progress (Phase 8: live values from the progress database)
    left, right = st.columns([5, 7], gap="large")
    with left:
        html(section_heading("Player Overview", "Identity & rank", "nav_profile"))
        html(f'<div class="x-card x-card--flat">{player_badge_html(player)}</div>')
    with right:
        if store is not None:
            progress = store.rank_progress()
            html(section_heading("Rank Progress", f"{progress.xp:,} XP", "ach_badge"))
            html(f'<div class="x-card x-card--flat">{rank_card_html(progress, len(store.ranks.ranks))}</div>')
        else:
            html(section_heading("Service Record", "Offline — not tracked", "stat_cases"))
            html(stats_grid_html(player.get("stats", {}), columns=2))

    if store is not None:
        # Row 1b — saved investigations, recent achievements, recent activity
        saves = {c: s for c, s in save_manager.list_saves(store).items()
                 if c in data.cases and (state.get("investigations") or {}).get(c) is None}
        if saves:
            html(section_heading("Saved Investigations", f"{len(saves)} ready to resume", "stat_time"))
            with st.container(key="hq_saves"):
                cols = st.columns(min(len(saves), 3))
                for i, (case_id, saved) in enumerate(saves.items()):
                    with cols[i % len(cols)]:
                        case_info = data.cases[case_id]
                        html(f'<p class="x-prog-save__meta"><b>Case {case_info.get("case_number")} — {case_info.get("title")}</b>'
                             f'<br>{saved.scene_title}</p>')
                        render_resume_button(data, state, case_id, key=f"hq_resume_{case_id}",
                                             label="Review Saved Case" if saved.status == "completed" else "Resume Investigation")
        left, right = st.columns([5, 7], gap="large")
        with left:
            html(section_heading("Recent Achievements", "Commendations", "ach_badge"))
            html(recent_achievements_html(store.recent_achievements(3)))
        with right:
            html(section_heading("Recent Activity", "Case history & XP", "stat_time"))
            html(history_html(store.history(3, include_abandoned=False), data.cases))
            html(activity_html(store.recent_xp(4)))

    # Row 2 — active investigation + recent discoveries
    active_id = state.get(nav.STATE_ACTIVE_CASE)
    case = data.get_case(active_id) if active_id else None
    investigation = inv.get_state(state, active_id) if active_id else None
    left, right = st.columns([7, 5], gap="large")
    with left:
        html(section_heading("Active Investigation", case.get("codename", "") if case else "None assigned", "nav_cases"))
        with st.container(key="hq_active"):
            if case:
                html(mission_banner_html(case, active=True))
                html(objectives_html(case.get("briefing", {}).get("objectives", []),
                                     inv.completed_briefing_indices(data, investigation)))
                if investigation:
                    engine = inv.engine_for_case(data, active_id)
                    if investigation.is_complete and engine:
                        ending = engine.ending_for(investigation)
                        html(notice(f"Case closed — {ending.title if ending else investigation.ending_id}.", "blue"))
                    elif engine:
                        html(notice(f"In progress — current lead: {engine.current_scene(investigation).title} "
                                    f"· {investigation.step} decisions made.", "amber"))
                a, b = st.columns(2)
                with a:
                    st.button("Review Briefing", key="hq_briefing", icon=":material/description:",
                              on_click=open_briefing, args=(case["case_id"],))
                with b:
                    label = ("Review Outcome" if investigation.is_complete else "Resume Investigation") if investigation else "Enter Investigation"
                    playable = inv.engine_for_case(data, active_id) is not None
                    st.button(label, key="hq_enter", type="primary", icon=":material/travel_explore:",
                              disabled=not playable, on_click=enter_investigation, args=(data, case["case_id"]))
            else:
                html(empty_state("No active investigation",
                                 "Pick a case file from the library and accept the briefing to begin.", "nav_cases"))
                st.button("Browse Case Library", key="hq_to_library", type="primary",
                          icon=":material/folder_open:", on_click=goto, args=("library",))
    with right:
        html(section_heading("Recent Discoveries", "Field intel", "clue"))
        if investigation:
            discoveries = data.discoveries_for_evidence(investigation.unlocked_evidence)
        else:
            discoveries = data.discoveries_for_case(active_id) if active_id else []
        if discoveries:
            html(discoveries_html(discoveries))
        else:
            html(empty_state("Nothing on the wire yet", "Discoveries from your active case will appear here.", "clue"))
        html(section_heading("Division Status", "Case board"))
        html(division_status_html(data.cases_in_order()))

    # Row 3 — quick navigation
    html(section_heading("Quick Access", "Navigate"))
    with st.container(key="hq_quick"):
        cols = st.columns(3)
        targets = [("library", "Case Library", ":material/folder_open:"),
                   ("handbook", "Detective's Library", ":material/menu_book:"),
                   ("profile", "Player Profile", ":material/badge:")]
        for col, (screen, label, ico) in zip(cols, targets):
            with col:
                st.button(label, key=f"hq_quick_{screen}", icon=ico, on_click=goto, args=(screen,))
    render_footer()
