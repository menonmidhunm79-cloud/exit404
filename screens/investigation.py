"""
Investigation Console — plays a case's scenario through the scenario engine.

All game logic lives in engines/scenario_engine.py; this screen renders the
current scene and routes button clicks to investigation_session.choose().
Each choice button carries the state's step number, so a repeated or stale
click is rejected by the engine instead of being processed twice.

Phase 3.1 layout: cinematic stage + decision cards | mission status +
evidence collected, then tabs for the Evidence Network, the Investigation
Map and the Case Log. Maps are read-only views of the engine state.
"""

from __future__ import annotations

from html import escape

from typing import TYPE_CHECKING, Any, Dict, List, Optional

import streamlit as st

from components import render_footer
from components.character_card import character_card_html
from components.interactions import contact_card_html, contradictions_html, statements_html
from components.graph_view import evidence_network_html, graph_stats_html, route_map_graph_html
from components.investigation import (
    console_header_html,
    decision_card_html,
    ending_html,
    ending_transition_html,
    endings_gallery_html,
    evidence_detail_html,
    evidence_panel_html,
    feedback_html,
    flash_html,
    history_html,
    mission_status_html,
    objectives_checklist_html,
    path_html,
    stage_html,
)
from components.evaluation import breakdown_html, explanation_html, findings_html, objectives_html, reasoning_html, report_header_html
from components.library import render_case_book_button, render_learning_links
from components.progression import render_save_controls
from components.reveal import explanation_sealed, render_culprit_reveal, sealed_explanation_html
from components.navigation import goto, open_briefing, render_top_nav
from components.ui import empty_state, html, section_heading
from engines import evaluation_session, library_session
from engines import interaction_session as isess
from engines import investigation_session as inv
from engines import navigation as nav
from engines.evidence_network import build_evidence_network, evidence_details, short_evidence_id
from engines.route_graph import build_route_graph

if TYPE_CHECKING:
    from screens import ScreenContext


# --- callbacks (receive the already-loaded GameData as an argument) ---------------
def _choose(data, case_id: str, choice_id: str, step: int) -> None:
    inv.choose(st.session_state, data, case_id, choice_id, expected_step=step)


def _restart(data, case_id: str) -> None:
    inv.restart(st.session_state, data, case_id)


def _interview(case_id: str, character_id: str) -> None:
    isess.open_interview(st.session_state, case_id, character_id)


# --- render ----------------------------------------------------------------------
def render(ctx: "ScreenContext") -> None:
    data, state = ctx.data, ctx.state
    render_top_nav("investigation")
    case_id = state.get(nav.STATE_SELECTED_CASE) or state.get(nav.STATE_ACTIVE_CASE)
    case = data.get_case(case_id) if case_id else None

    if not case or case.get("status") == "locked":
        html(empty_state("No investigation available", "Open a case briefing and choose Enter Investigation.", "nav_cases"))
        st.button("Open Case Library", key="inv_to_library", type="primary", on_click=goto, args=("library",))
        render_footer()
        return

    engine = inv.engine_for_case(data, case_id)
    investigation = inv.start_or_resume(state, data, case_id)
    if engine is None or investigation is None:
        html(empty_state("Scenario unavailable", "This case has no playable scenario file.", "alert"))
        render_footer()
        return

    html(console_header_html(case, engine, investigation))
    flash = inv.pop_flash(state)
    new_evidence = list(flash.get("evidence", [])) if flash and flash.get("kind") == "result" else []

    if investigation.is_complete:
        _render_ending(ctx, case, engine, investigation, flash, new_evidence)
        return

    scene = engine.current_scene(investigation)
    route_label = engine.scenario.routes.get(scene.route, scene.route.title())
    case_evidence = data.evidence_for_case(case_id)

    main, side = st.columns([8, 4], gap="large")
    with main:
        html(feedback_html(flash, data.evidence, engine))
        with st.container(key=f"stage_{investigation.step}"):
            html(stage_html(engine, investigation, scene, engine.dialogue(investigation, scene), data.characters, route_label))
        html(section_heading("Your Move", f"Decision {investigation.step + 1:02d}", "stat_accuracy"))
        views = [v for v in engine.choice_views(investigation) if v.visible]
        if not views:
            html(empty_state("No moves left here", "This scene has no open leads. Restart the investigation from Case Controls.", "alert"))
        with st.container(key="inv_choices"):
            columns = st.columns(2, gap="medium")
            for index, view in enumerate(views, start=1):
                choice = view.choice
                tone = "final" if choice.is_terminal else (choice.tone or "std")
                state_tag = "open" if view.available else "locked"
                with columns[(index - 1) % 2]:
                    with st.container(key=f"choice_{tone}_{state_tag}_{choice.choice_id}"):
                        st.button(choice.label, key=f"inv_choice_{investigation.step}_{choice.choice_id}",
                                  type="primary" if choice.is_terminal else "secondary",
                                  icon=":material/lock:" if not view.available else ":material/arrow_forward:",
                                  disabled=not view.available, help=view.reason or None,
                                  on_click=_choose, args=(data, case_id, choice.choice_id, investigation.step))
                        html(decision_card_html(index, choice, view.available, view.reason))
    with side:
        html(section_heading("Mission Status", "Live", "stat_accuracy"))
        html(mission_status_html(engine, investigation, len(case_evidence), case.get("briefing", {}).get("objectives", [])))
        sealed = len(case_evidence) - len([e for e in investigation.unlocked_evidence if e in {x["evidence_id"] for x in case_evidence}])
        html(section_heading("Evidence Collected", f"{len(investigation.unlocked_evidence)}/{len(case_evidence)}", "stat_evidence"))
        html(evidence_panel_html(investigation.unlocked_evidence, data.evidence, new_evidence, sealed))
        st.button("Open Evidence Vault", key="inv_vault", icon=":material/inventory_2:", on_click=goto, args=("vault",))
        st.button("Open Analysis Lab", key="inv_lab", icon=":material/query_stats:", on_click=goto, args=("lab",))
        render_save_controls(data, st.session_state, case_id, key="inv_file")   # Phase 8: save / restore
        # Phase 6: the Case Book chapter for this scene (or the case book itself)
        if not render_learning_links(data, [("scenes", f"{case_id}:{scene.scene_id}")], key="inv_scene", from_screen="investigation",
                                     case_id=case_id, title="Case reference", limit=2):
            render_case_book_button(data, case_id, key="inv_casebook", from_screen="investigation")
        _render_contacts(data, state, case["case_id"], investigation)
        with st.expander("Case controls"):
            st.button("Review briefing", key="inv_briefing", icon=":material/description:",
                      on_click=open_briefing, args=(case["case_id"],))
            st.button("Restart investigation", key="inv_restart", icon=":material/restart_alt:",
                      on_click=_restart, args=(data, case["case_id"]),
                      help="Start this case again from the first scene. Current progress is discarded.")

    _render_tabs(ctx, case, engine, investigation, new_evidence)
    render_footer()


def _render_tabs(ctx, case, engine, investigation, new_evidence: List[str], ending_title: Optional[str] = None) -> None:
    data, state = ctx.data, ctx.state
    tab_net, tab_map, tab_notes, tab_log = st.tabs(["Evidence Network", "Investigation Map", "Case Notes", "Case Log"])
    with tab_net:
        _render_evidence_network(data, state, case, engine, investigation, new_evidence)
    with tab_map:
        graph = build_route_graph(engine, investigation, ending_title=ending_title)
        m = graph.meta
        html(graph_stats_html([("Completed", m["completed"], "blue"), ("Available now", m["available"], "amber"),
                               ("Locked", m["locked"], "muted"), ("Unexplored", m["unexplored"], "muted"),
                               ("Undiscovered", m["hidden"], "red")]))
        html(route_map_graph_html(graph))
    with tab_notes:
        _render_case_notes(data, state, case["case_id"])
    with tab_log:
        html(history_html(engine, investigation, data.evidence, limit=40))


def _render_contacts(data, state, case_id: str, investigation) -> None:
    """Phase 4: people the detective can interview, with live trust and status."""
    sysm = isess.systems(data, case_id)
    if sysm is None or not sysm[0].interactions.characters:
        return
    ist = isess.get_state(state, case_id)
    contacts = sysm[0].contacts(investigation, ist)
    reachable = sum(1 for c in contacts if c["available"])
    html(section_heading("Contacts", f"{reachable}/{len(contacts)} reachable", "nav_profile"))
    for c in contacts:
        with st.container(key=f"contact_{'open' if c['available'] else 'locked'}_{c['character_id']}"):
            html(contact_card_html(c))
            if c["available"]:
                st.button("Interview" if not c["closed"] else "Review interview", key=f"contact_btn_{c['character_id']}",
                          icon=":material/forum:", on_click=_interview, args=(case_id, c["character_id"]))


def _render_case_notes(data, state, case_id: str) -> None:
    """Phase 4: statements, contradictions and examination findings for the case."""
    sysm = isess.systems(data, case_id)
    if sysm is None:
        return
    ist = isess.get_state(state, case_id)
    names = {cid: c.get("name", cid) for cid, c in data.characters.items()}
    html(graph_stats_html([("Statements", len(ist.statements), "blue"), ("Contradictions", len(ist.contradictions), "red"),
                           ("Findings", len(ist.finding_ids()), "amber"), ("Interviews", len(ist.transcript), "cyan")]))
    left, right = st.columns(2, gap="large")
    with left:
        html(section_heading("Contradictions", "Statements vs evidence", "alert"))
        html(contradictions_html(ist.contradictions, names, data.evidence))
    with right:
        html(section_heading("Recorded Statements", "Interviews", "stat_cases"))
        html(statements_html(ist.statements, names, show_who=True))


def _render_evidence_network(data, state, case, engine, investigation, new_evidence: List[str]) -> None:
    case_id = case["case_id"]
    discovered = [e for e in investigation.unlocked_evidence if e in data.evidence]
    people: List[str] = []
    for ev_id in discovered:
        for char_id in data.evidence[ev_id].get("linked_characters", []):
            if char_id in data.characters and char_id not in people:
                people.append(char_id)
    options = [f"evidence:{e}" for e in discovered] + [f"person:{p}" for p in people]
    labels: Dict[str, str] = {f"evidence:{e}": f"{short_evidence_id(e)} · {data.evidence[e].get('title', e)}" for e in discovered}
    labels.update({f"person:{p}": data.characters[p].get("name", p) for p in people})

    select_key = f"evnet_{case_id}_{investigation.started_at}"
    selected = state.get(select_key)
    if selected not in options:
        selected = None
    overlay = isess.network_overlay(state, data, case_id)
    graph = build_evidence_network(data, engine, investigation, new_evidence=new_evidence, selected=selected, overlay=overlay)
    m = graph.meta
    html(graph_stats_html([("Discovered", f'{m["discovered"]}/{m["total"]}', "cyan"), ("Sealed", m["sealed"], "muted"),
                           ("Events", m["events"], "blue"), ("Persons linked", m["persons"], "red"),
                           ("Contradictions", m.get("contradictions", 0), "amber")]))
    html(evidence_network_html(graph))
    if not options:
        return
    picker = getattr(st, "pills", None)
    kwargs: Dict[str, Any] = dict(options=options, format_func=lambda o: labels.get(o, o), key=select_key)
    if picker is not None:
        selected = picker("Inspect a node", selection_mode="single", **kwargs)
    else:  # older Streamlit: radio fallback
        selected = st.radio("Inspect a node", horizontal=True, index=None, **kwargs)
    if selected and selected.startswith("evidence:"):
        detail = evidence_details(data, engine, investigation, selected.split(":", 1)[1])
        if detail:
            html(evidence_detail_html(detail))
    elif selected and selected.startswith("person:"):
        html(character_card_html(data.characters[selected.split(":", 1)[1]]))
    else:
        html('<p class="x-muted x-small">Select an evidence item or person to inspect its details and connections.</p>')


def _open_recommendation(data, chapter_id: str) -> None:
    library_session.open_library(st.session_state, data, chapter_id=chapter_id, from_screen="investigation")


def _render_ending(ctx: "ScreenContext", case, engine, investigation, flash, new_evidence) -> None:
    data, state = ctx.data, ctx.state
    ending = engine.ending_for(investigation)
    if flash and flash.get("kind") == "result" and flash.get("ending"):
        html(ending_transition_html())   # plays once, right after the final decision
    # Phase 7: the evaluation is computed once when the case closes and reused on every rerender.
    report = evaluation_session.report_for(state, data, case["case_id"])
    if report:
        with st.container(key="eval_head"):
            html(report_header_html(report))
    # Phase 9.2: REVEAL THE CULPRIT — after every completed ending, whatever the outcome (never while active).
    render_culprit_reveal(data, case["case_id"])
    left, right = st.columns([7, 5], gap="large")
    with left:
        html(flash_html(flash if flash and flash.get("kind") != "result" else None, data.evidence, engine))
        if ending:
            html(ending_html(ending, engine, investigation))
        if report:
            html(reasoning_html(report))
            # Phase 9.2: the explanation names the real culprit, so it is declassified inside the reveal
            # (available after every ending). Without the reveal it is shown here, as in Phase 7.
            html(sealed_explanation_html() if explanation_sealed(data, case["case_id"]) else explanation_html(report))
    with right:
        seen = inv.endings_seen(state, case["case_id"])
        total = len(engine.all_endings())
        html(section_heading("Endings Discovered", f"{len(seen)}/{total}", "ach_badge"))
        html(endings_gallery_html(engine, seen, investigation.ending_id))
        html(section_heading("Objectives", "Final status", "stat_accuracy"))
        if report and not engine.scenario.objectives:
            html(objectives_html(report))
        else:
            html(objectives_checklist_html(engine, investigation, case.get("briefing", {}).get("objectives", [])))
    if report:
        html(section_heading("Performance Breakdown", "how your score was calculated", "stat_accuracy"))
        with st.container(key="eval_breakdown"):
            html(breakdown_html(report))
        html(section_heading("Evidence Review", "discoveries · missed · mistakes", "stat_evidence"))
        html(findings_html(report))
        if report.recommendations:
            html(section_heading("Recommended Reading", "Detective's Library · does not change your score", "nav_library"))
            with st.container(key="eval_reading"):
                cols = st.columns(min(len(report.recommendations), 4))
                for i, rec in enumerate(report.recommendations):
                    with cols[i % len(cols)]:
                        kind = "OPEN CASE REFERENCE" if rec.get("kind") == "case" else "LEARN THE CONCEPT"
                        html(f'<span class="x-lib-links__kicker x-lib-links__kicker--{escape(rec.get("kind", "concept"))}">{kind}</span>'
                             f'<p class="x-eval-rec__why">{escape(rec["reason"])}</p>')
                        st.button(rec["title"], key=f"eval_rec_{rec['chapter_id']}", icon=":material/menu_book:",
                                  on_click=_open_recommendation, args=(data, rec["chapter_id"]))
    html(section_heading("Your Path", f"{len(investigation.path())} scenes", "ach_network"))
    html(path_html(engine, investigation))
    with st.container(key="inv_end_actions"):
        a, b, c = st.columns(3)
        with a:
            st.button("Replay Investigation", key="inv_replay", type="primary", icon=":material/restart_alt:",
                      on_click=_restart, args=(data, case["case_id"]))
        with b:
            st.button("Return to HQ", key="inv_end_hq", icon=":material/hub:", on_click=goto, args=("hq",))
        with c:
            st.button("Case Library", key="inv_end_library", icon=":material/folder_open:", on_click=goto, args=("library",))
    _render_tabs(ctx, case, engine, investigation, new_evidence, ending_title=ending.title if ending else None)
    render_footer()

