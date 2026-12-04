"""
Interview Room — talk to a case character through the dialogue engine.

The screen only renders engine output and routes clicks to
interaction_session.talk(). Each question button carries the interaction
sequence number, so a repeated or stale click is rejected, not re-processed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

from components import render_footer
from components.interactions import (
    contact_card_html,
    contradictions_html,
    interaction_feedback_html,
    interview_header_html,
    relationships_html,
    statements_html,
    topic_caption_html,
    transcript_html,
)
from components.navigation import goto, render_top_nav
from components.ui import empty_state, html, notice, section_heading
from engines import interaction_session as isess
from engines import investigation_session as inv
from engines import navigation as nav

if TYPE_CHECKING:
    from screens import ScreenContext


def _talk(data, case_id: str, character_id: str, topic_id: str, seq: int) -> None:
    isess.talk(st.session_state, data, case_id, character_id, topic_id, expected_seq=seq)


def _switch(case_id: str, character_id: str) -> None:
    isess.open_interview(st.session_state, case_id, character_id)


def render(ctx: "ScreenContext") -> None:
    data, state = ctx.data, ctx.state
    render_top_nav("interview")
    case_id = state.get(nav.STATE_SELECTED_CASE) or state.get(nav.STATE_ACTIVE_CASE)
    case = data.get_case(case_id) if case_id else None
    investigation = inv.get_state(state, case_id) if case else None
    sysm = isess.systems(data, case_id) if case else None
    char_id = state.get(isess.STATE_CHARACTER)
    if not case or investigation is None or sysm is None:
        html(empty_state("No active investigation", "Enter an investigation before interviewing anyone.", "nav_profile"))
        st.button("Open Case Library", key="iv_to_library", type="primary", on_click=goto, args=("library",))
        render_footer()
        return
    dialogue = sysm[0]
    ist = isess.get_state(state, case_id)
    if char_id not in dialogue.interactions.characters:
        html(empty_state("Choose someone to interview", "Pick a contact from the investigation console.", "nav_profile"))
        st.button("Back to investigation", key="iv_back_empty", type="primary", on_click=goto, args=("investigation",))
        render_footer()
        return

    flash = isess.pop_flash(state)
    profile = dialogue.profile(investigation, ist, char_id)
    names = {cid: c.get("name", cid) for cid, c in data.characters.items()}

    with st.container(key="iv_nav"):
        contacts = [c for c in dialogue.contacts(investigation, ist) if c["available"]]
        cols = st.columns([2] + [1] * max(len(contacts), 1))
        with cols[0]:
            st.button("Back to investigation", key="iv_back", icon=":material/arrow_back:", on_click=goto, args=("investigation",))
        for col, c in zip(cols[1:], contacts):
            with col:
                st.button(c["name"].split()[0] if c["name"] else c["character_id"], key=f"iv_switch_{c['character_id']}",
                          type="primary" if c["character_id"] == char_id else "secondary", icon=":material/forum:",
                          on_click=_switch, args=(case_id, c["character_id"]))

    if not profile["available"]:
        html(contact_card_html(profile))
        html(notice(profile["unavailable_hint"] or "This person can't be interviewed yet.", "amber"))
        render_footer()
        return

    html(interview_header_html(profile, dialogue.greeting(investigation, ist, char_id), f"Case {case.get('case_number')} · {case.get('title')}"))
    entries = ist.transcript_for(char_id)
    latest = entries[-1]["seq"] if entries and flash and flash.get("character_id") == char_id else None

    left, right = st.columns([7, 5], gap="large")
    with left:
        html(interaction_feedback_html(flash, data, {c["contradiction_id"]: c for c in ist.contradictions},
                                       {s["statement_id"]: s for s in ist.statements},
                                       {k: v.title for k, v in dialogue.scenario_engine.scenario.scenes.items()}))
        html(section_heading("Transcript", f"{len(entries)} exchange{'s' if len(entries) != 1 else ''}", "nav_library"))
        with st.container(key=f"iv_transcript_{ist.seq}"):
            html(transcript_html(entries, profile, latest))
    with right:
        html(section_heading("Lines of Questioning", "Choose carefully", "stat_accuracy"))
        if profile["closed"]:
            html(notice(dialogue.interactions.characters[char_id].closed_line or "The conversation is over.", "amber"))
        views = [v for v in dialogue.topic_views(investigation, ist, char_id) if v.visible]
        with st.container(key="iv_topics"):
            for view in views:
                topic = view.topic
                tag = "open" if view.available else "locked"
                with st.container(key=f"topic_{topic.kind}_{tag}_{topic.topic_id}"):
                    st.button(topic.prompt, key=f"talk_{ist.seq}_{topic.topic_id}",
                              type="primary" if topic.kind == "confront" and view.available else "secondary",
                              icon=":material/lock:" if not view.available else ":material/chat:",
                              disabled=not view.available, help=view.reason or None,
                              on_click=_talk, args=(data, case_id, char_id, topic.topic_id, ist.seq))
                    html(topic_caption_html(topic.kind, view.available, view.reason))
        hidden = dialogue.hidden_topic_count(investigation, ist, char_id)
        if hidden and not profile["closed"]:
            html(f'<p class="x-muted x-small">{hidden} more line{"s" if hidden != 1 else ""} of questioning may open as the '
                 f'investigation develops.</p>')
        if not views and not profile["closed"]:
            html('<p class="x-muted x-small">Nothing left to ask right now.</p>')
        html(section_heading("Statements", f"{len(profile['statements'])} recorded", "stat_cases"))
        html(statements_html(profile["statements"], names))
        html(section_heading("Contradictions", f"{len(profile['contradictions'])} found", "alert"))
        html(contradictions_html(profile["contradictions"], names, data.evidence))
        html(section_heading("Known Relationships", "Network", "ach_network"))
        html(relationships_html(profile["relationships"], names))
    render_footer()
