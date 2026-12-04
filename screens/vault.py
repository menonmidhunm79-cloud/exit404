"""
Evidence Vault — browse, search, filter and examine discovered evidence.

Only evidence unlocked in the active investigation is listed; undiscovered
items appear as anonymous sealed slots. Examination buttons carry the
interaction sequence number and route to interaction_session.examine().
"""

from __future__ import annotations

from html import escape
from typing import TYPE_CHECKING

import streamlit as st

from components import render_footer
from components.interactions import (
    evidence_header_html,
    evidence_view_html,
    finding_html,
    interaction_feedback_html,
    sealed_rows_html,
    vault_row_html,
    vault_stats_html,
)
from components.navigation import enter_investigation, goto, render_top_nav
from components.library import render_learning_links
from components.ui import empty_state, html, screen_header, section_heading
from engines import interaction_session as isess
from engines import investigation_session as inv
from engines import navigation as nav
from engines.evidence_vault import STATUS_LABELS, filter_entries

if TYPE_CHECKING:
    from screens import ScreenContext

ALL = "All"
SORTS = {"discovery": "Discovery order", "importance": "Importance", "id": "Evidence ID"}


def _select(key: str, evidence_id: str) -> None:
    st.session_state[key] = evidence_id


def _examine(data, case_id: str, evidence_id: str, finding_id: str, seq: int) -> None:
    isess.examine(st.session_state, data, case_id, evidence_id, finding_id, expected_seq=seq)


def render(ctx: "ScreenContext") -> None:
    data, state = ctx.data, ctx.state
    render_top_nav("vault")
    case_id = state.get(nav.STATE_ACTIVE_CASE) or state.get(nav.STATE_SELECTED_CASE)
    case = data.get_case(case_id) if case_id else None
    investigation = inv.get_state(state, case_id) if case else None
    sysm = isess.systems(data, case_id) if case else None
    html(screen_header("Forensic Archive // Chain of Custody", "Evidence Vault",
                       f"Case {case.get('case_number')} — {case.get('title')}" if case else "No active case"))
    if not case or sysm is None:
        html(empty_state("No active case", "Accept a case from the library to open its evidence vault.", "nav_cases"))
        st.button("Open Case Library", key="vault_to_library", type="primary", on_click=goto, args=("library",))
        render_footer()
        return
    if investigation is None:
        html(empty_state("Vault sealed", "Start the investigation to begin collecting evidence.", "lock"))
        st.button("Enter Investigation", key="vault_enter", type="primary", icon=":material/travel_explore:",
                  on_click=enter_investigation, args=(data, case_id))
        render_footer()
        return

    examiner = sysm[1]
    ist = isess.get_state(state, case_id)
    entries = examiner.entries(investigation, ist)
    sealed = examiner.sealed_count(investigation)
    flash = isess.pop_flash(state)
    html(interaction_feedback_html(flash, data, {c["contradiction_id"]: c for c in ist.contradictions},
                                   {s["statement_id"]: s for s in ist.statements},
                                   {k: v.title for k, v in sysm[0].scenario_engine.scenario.scenes.items()}))
    if flash and flash.get("finding_id"):
        render_learning_links(data, [("findings", flash["finding_id"]), ("evidence", flash.get("evidence_id") or "")],
                              key="vault_flash", from_screen="vault", case_id=case_id,
                              title="Related handbook chapter", limit=2)
    html(vault_stats_html(entries, sealed, len(ist.contradictions)))

    suffix = f"{case_id}_{investigation.started_at}"
    with st.container(key="vault_controls"):
        c1, c2, c3 = st.columns([5, 3, 2])
        with c1:
            query = st.text_input("Search evidence", key=f"vault_q_{suffix}", placeholder="ID, title, source, person, finding…")
        with c2:
            status_options = [ALL] + list(STATUS_LABELS)
            status = st.selectbox("Examination status", status_options, key=f"vault_status_{suffix}",
                                  format_func=lambda s: STATUS_LABELS.get(s, s))
        with c3:
            sort = st.selectbox("Sort by", list(SORTS), key=f"vault_sort_{suffix}", format_func=lambda s: SORTS[s])
        categories = [ALL] + sorted({e["category"] for e in entries})
        picker = getattr(st, "pills", None)
        if picker is not None:
            category = picker("Category", categories, selection_mode="single", default=ALL, key=f"vault_cat_{suffix}")
        else:
            category = st.radio("Category", categories, horizontal=True, key=f"vault_cat_{suffix}")
    shown = filter_entries(entries, query or "", None if category in (None, ALL) else category,
                           None if status == ALL else status, sort or "discovery")

    select_key = f"vault_sel_{suffix}"
    selected = state.get(select_key)
    discovered_ids = [e["evidence_id"] for e in entries]
    if selected not in discovered_ids:
        selected = discovered_ids[0] if discovered_ids else None

    left, right = st.columns([5, 7], gap="large")
    with left:
        html(section_heading("Evidence Locker", f"{len(shown)} of {len(entries)} shown", "stat_evidence"))
        if not shown:
            html(empty_state("No matching evidence", "Try a different search or filter.", "stat_evidence"))
        for e in shown:
            with st.container(key=f"vrow_{e['evidence_id']}"):
                html(vault_row_html(e, e["evidence_id"] == selected))
                st.button("Inspect", key=f"vault_open_{e['evidence_id']}", icon=":material/search:",
                          type="primary" if e["evidence_id"] == selected else "secondary",
                          on_click=_select, args=(select_key, e["evidence_id"]))
        if sealed:
            html(section_heading("Sealed", f"{sealed} undiscovered", "lock"))
            html(sealed_rows_html(sealed))
    with right:
        if not selected:
            html(empty_state("Nothing to inspect yet", "Evidence appears here as you discover it.", "stat_evidence"))
        else:
            entry = next(e for e in entries if e["evidence_id"] == selected)
            html(evidence_header_html(entry, data.evidence.get(selected, {})))
            html(section_heading("Evidence View", entry["category"], "stat_evidence"))
            with st.container(key=f"vault_view_{ist.seq}"):
                html(evidence_view_html(examiner.view(investigation, ist, selected)))
            views = examiner.finding_views(investigation, ist, selected)
            done = [v for v in views if v.revealed]
            html(section_heading("Examination", f"{len(done)}/{len(views)} findings", "stat_accuracy"))
            if done:
                order = ist.findings.get(selected, [])
                done.sort(key=lambda v: order.index(v.finding.finding_id))
                html('<ul class="x-findings">' + "".join(finding_html(v.finding.text, v.finding.significance, v.finding.action)
                                                         for v in done) + "</ul>")
            pending = [v for v in views if not v.revealed]
            with st.container(key="vault_exam"):
                for v in pending:
                    tag = "open" if v.available else "locked"
                    with st.container(key=f"exam_{tag}_{v.finding.finding_id}"):
                        st.button(f"Examine: {v.finding.action}", key=f"exam_{ist.seq}_{v.finding.finding_id}",
                                  icon=":material/lock:" if not v.available else ":material/biotech:",
                                  disabled=not v.available, help=v.reason or None,
                                  on_click=_examine, args=(data, case_id, selected, v.finding.finding_id, ist.seq))
                        if not v.available:
                            html(f'<p class="x-exam-hint">{escape(v.reason)}</p>')
            if not views:
                html('<p class="x-muted x-small">No inspection points for this item yet.</p>')
            elif not pending:
                html('<p class="x-muted x-small">Fully examined. Nothing more to extract here.</p>')
            # Phase 6: evidence-linked learning (evidence + every finding revealed so far)
            render_learning_links(data, [("evidence", selected)] + [("findings", f) for f in ist.findings.get(selected, [])],
                                  key=f"vault_ev_{selected}", from_screen="vault", case_id=case_id, limit=4)
    render_footer()
