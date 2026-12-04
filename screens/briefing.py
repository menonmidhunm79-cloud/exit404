"""Mission Briefing — incident, objectives and people for one case."""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

from components import render_footer
from components.progression import render_resume_button
from components.character_card import character_card_html
from components.mission import (
    evidence_manifest_html,
    incident_panel_html,
    investigator_html,
    mission_banner_html,
    objectives_html,
    situation_html,
)
from components.navigation import accept_case, enter_investigation, goto, render_top_nav
from components.ui import empty_state, html, notice, section_heading
from engines import investigation_session as inv
from engines import navigation as nav

if TYPE_CHECKING:
    from screens import ScreenContext


def render(ctx: "ScreenContext") -> None:
    data, state = ctx.data, ctx.state
    render_top_nav("briefing")
    case_id = state.get(nav.STATE_SELECTED_CASE)
    case = data.get_case(case_id) if case_id else None

    if not case:
        html(empty_state("No case selected", "Choose a case file from the library to read its briefing.", "nav_cases"))
        st.button("Open Case Library", key="brief_to_library", type="primary", on_click=goto, args=("library",))
        render_footer()
        return
    if case.get("status") == "locked":
        html(empty_state("Clearance required", f"Case {case.get('case_number')} is classified. Close earlier cases to unlock it.", "lock"))
        st.button("Back to Case Library", key="brief_locked_back", type="primary", on_click=goto, args=("library",))
        render_footer()
        return

    active = state.get(nav.STATE_ACTIVE_CASE) == case["case_id"]
    evidence = data.evidence_for_case(case["case_id"])
    people = data.characters_for_case(case["case_id"])
    briefing = case.get("briefing", {})
    issuer = data.characters.get(briefing.get("issued_by", ""))

    html(mission_banner_html(case, active=active))

    left, right = st.columns([7, 5], gap="large")
    with left:
        html(section_heading("Situation", "Incident summary", "alert"))
        html(situation_html(case))
        html(section_heading("Objectives", f"{len(briefing.get('objectives', []))} directives", "stat_accuracy"))
        investigation = inv.get_state(state, case["case_id"])
        html(objectives_html(briefing.get("objectives", []), inv.completed_briefing_indices(data, investigation)))
        html(section_heading("Evidence Manifest", f"{len(evidence)} items logged", "stat_evidence"))
        html(evidence_manifest_html(evidence))
    with right:
        html(section_heading("Incident Report", "Case facts", "calendar"))
        html(incident_panel_html(case, len(evidence), len(people)))
        html(section_heading("Investigator", "Assignment", "nav_profile"))
        html(investigator_html(data.player))
        if issuer:
            html(section_heading("Briefing Officer", "Issued by"))
            html(character_card_html(issuer, compact=True, label="Briefing Officer"))

    others = [p for p in people if not issuer or p.get("character_id") != issuer.get("character_id")]
    if others:
        html(section_heading("Persons Involved", f"{len(others)} dossiers", "nav_profile"))
        cols = st.columns(min(len(others), 3), gap="medium")
        for i, person in enumerate(others):
            with cols[i % len(cols)]:
                html(character_card_html(person))

    playable = inv.engine_for_case(data, case["case_id"]) is not None
    if investigation and investigation.is_complete:
        html(notice("This investigation is closed. Re-enter to review the outcome or replay it.", "blue"))
    with st.container(key="brief_actions"):
        a, b, c = st.columns([3, 3, 3])
        with a:
            label = ("Review Outcome" if investigation.is_complete else "Resume Investigation") if investigation else "Enter Investigation"
            if render_resume_button(data, state, case["case_id"], key="brief_resume"):   # Phase 8: saved game first
                label = "Start New Investigation"
            st.button(label, key="brief_enter", type="primary", icon=":material/travel_explore:",
                      disabled=not playable, help=None if playable else "No playable scenario for this case.",
                      on_click=enter_investigation, args=(data, case["case_id"]))
        with b:
            if active:
                st.button("Return to HQ", key="brief_hq", icon=":material/hub:", on_click=goto, args=("hq",))
            else:
                st.button("Accept Case", key="brief_accept", icon=":material/task_alt:",
                          on_click=accept_case, args=(case["case_id"],))
        with c:
            st.button("Back to Case Library", key="brief_back", icon=":material/arrow_back:", on_click=goto, args=("library",))
    render_footer()
