"""
Culprit Reveal Cinematic UI (Phase 9; universal since Phase 9.2).

Shown on the ending screen, under the Phase 7 report header, after ANY completed ending
(engines.reveal_session.available_run) — the reveal is a storytelling and educational
feature, not a reward. The flow is entirely player-driven:

    [ REVEAL THE CULPRIT ]  →  centred cinematic panel (native player, no autoplay,
                               no fullscreen)  →  [ DECLASSIFY IDENTITY ]  →
                               identity card + the truth (what happened, the evidence,
                               how it compares with your investigation)  →
                               [ RETURN TO EVALUATION REPORT ]

The culprit's name and the case explanation are only rendered at the declassified stage,
and only from the authored case data (culprit_identity, case_truth) — after a wrong
accusation it is still the real culprit, never the person accused. The evaluation is read
for display and never changed. Only the selected case's video is handed to st.video, and
only while the panel is open.
"""

from __future__ import annotations

from html import escape
from typing import Optional

import streamlit as st

from components.assets import icon, img, portrait
from components.ui import html
from engines import evaluation_session
from engines import reveal_session
from engines.reveal_engine import CaseTruth, CulpritIdentity, case_truth, culprit_identity


# --- callbacks ----------------------------------------------------------------------
def _open(data, case_id: str, run_id: str) -> None:
    reveal_session.open_reveal(st.session_state, data, case_id, run_id)


def _declassify(data, case_id: str, run_id: str) -> None:
    reveal_session.declassify(st.session_state, data, case_id, run_id)


def _replay(data, case_id: str, run_id: str) -> None:
    reveal_session.replay(st.session_state, data, case_id, run_id)


def _close(case_id: str) -> None:
    reveal_session.close(st.session_state, case_id)


# --- markup -------------------------------------------------------------------------
PROMPTS = {
    "success": ("Case successfully resolved", "The truth has been uncovered",
                "A reconstruction of what really happened is on file. Open it when you are ready."),
    "partial": ("Case closed · partially resolved", "See what really happened",
                "Your result is final. The reconstruction shows the full truth behind the case."),
    "failure": ("Case closed · unresolved", "Discover the truth",
                "Your result is final. The reconstruction shows who really did it, and how."),
}


def prompt_html(case_number: str, case_title: str, outcome: Optional[str] = "success") -> str:
    """The pre-reveal panel. Names nobody; the wording follows the player's actual outcome."""
    key = outcome if outcome in PROMPTS else "failure"
    status, title, hint = PROMPTS[key]
    return (
        f'<section class="x-reveal-prompt x-reveal-prompt--{key}" aria-label="{escape(status)}">'
        '<span class="x-reveal-prompt__scan" aria-hidden="true"></span>'
        f'<span class="x-reveal-kicker">Case {escape(case_number)} · {escape(case_title)}</span>'
        f'<p class="x-reveal-prompt__status">{escape(status)}</p>'
        f'<h2 class="x-reveal-prompt__title">{escape(title)}</h2>'
        f'<p class="x-reveal-prompt__hint">{escape(hint)}</p></section>'
    )


def theater_head_html(case_number: str, case_title: str, codename: str) -> str:
    code = f" · {escape(codename)}" if codename else ""
    return (
        '<div class="x-reveal-theater__head">'
        f'<span class="x-reveal-kicker">Case reconstruction · Case {escape(case_number)}{code}</span>'
        f'<p class="x-reveal-theater__title">{escape(case_title)}</p></div>'
    )


def footage_missing_html() -> str:
    return (
        '<div class="x-reveal-slate" role="status">'
        f'{img(icon("alert"), "x-reveal-slate__icon", "")}'
        '<p class="x-reveal-slate__title">Reconstruction footage unavailable</p>'
        '<p class="x-reveal-slate__text">The cinematic for this case is not installed on this machine. '
        'Your result, score and XP are unaffected, and the identity can still be declassified below.</p></div>'
    )


def watch_hint_html() -> str:
    return ('<p class="x-reveal-hint">Use the player controls to play, pause or scrub. '
            'When the reconstruction ends, declassify the identity.</p>')


def identity_html(ident: CulpritIdentity) -> str:
    pic = img(portrait(ident.portrait_asset), "x-reveal-id__portrait", "")
    frame = pic or f'{img(icon("nav_profile"), "x-reveal-id__glyph", "")}'
    accomplice = (f'<p class="x-reveal-id__accomplice"><span>Accomplice</span> {escape(ident.accomplice_name)}</p>'
                  if ident.accomplice_name else "")
    return (
        f'<article class="x-reveal-id" style="--accent:{escape(ident.accent)}" aria-label="Culprit identity">'
        f'<div class="x-reveal-id__frame">{frame}</div>'
        '<div class="x-reveal-id__body">'
        '<span class="x-reveal-kicker x-reveal-kicker--red">Identity declassified · culprit</span>'
        f'<p class="x-reveal-id__name">{escape(ident.name)}</p>'
        f'<p class="x-reveal-id__title">{escape(ident.title)}</p>'
        f'{accomplice}'
        f'<p class="x-reveal-id__case">Case {escape(ident.case_number)} · {escape(ident.case_title)}'
        f'{" · " + escape(ident.codename) if ident.codename else ""}</p>'
        '</div><span class="x-reveal-id__stamp" aria-hidden="true">Closed</span></article>'
    )


def _outcome_note(report) -> str:
    cat = report.category("outcome") if report is not None else None
    item = cat.items[0] if cat and cat.items else None
    return item.detail if item else ""


def truth_html(truth: Optional[CaseTruth], ident: Optional[CulpritIdentity], report=None) -> str:
    """What really happened, the evidence that established it, and how this investigation compares."""
    parts = ['<section class="x-reveal-truth" aria-label="The truth">']
    if truth and truth.explanation:
        parts.append('<div class="x-reveal-truth__block"><span class="x-reveal-kicker">What really happened</span>'
                     f'<p>{escape(truth.explanation)}</p></div>')
    if truth and truth.key_evidence:
        items = "".join(f"<li>{escape(t)}</li>" for t in truth.key_evidence)
        parts.append('<div class="x-reveal-truth__block"><span class="x-reveal-kicker">Evidence that established it</span>'
                     f'<ul class="x-reveal-truth__evidence">{items}</ul></div>')
    if report is not None:
        culprit = ident.name if ident else "the culprit"
        if report.accusation_correct is True:
            accusation = f"You named {report.accused_name} — the right person."
        elif report.accusation_correct is False:
            accusation = f"You named {report.accused_name}. The evidence established {culprit} instead."
        else:
            accusation = "No one was named before the case closed."
        note = _outcome_note(report)
        parts.append(
            '<div class="x-reveal-truth__block x-reveal-truth__yours"><span class="x-reveal-kicker">Your investigation</span>'
            f'<p><b>{escape(report.ending_title)}</b><span class="x-reveal-truth__sep" aria-hidden="true">·</span>'
            f'{escape(report.outcome_label)}</p>'
            f'<p>{escape(accusation)}</p>'
            + (f'<p>{escape(note)}</p>' if note else "")
            + f'<p class="x-reveal-truth__final">Final grade {escape(report.grade)} · {report.final_score}/{report.max_score}. '
              'Watching the reveal does not change your result.</p></div>')
    parts.append("</section>")
    return "".join(parts)


def sealed_explanation_html() -> str:
    """Stands in for the report's case explanation while the reveal holds it (no names)."""
    return ('<div class="x-eval-explain x-eval-explain--sealed"><span class="x-eval-label">Final case explanation · sealed</span>'
            '<p>The full explanation is declassified with the culprit. Open <b>Reveal the Culprit</b> above, '
            'then choose <b>Declassify Identity</b>.</p></div>')


def explanation_sealed(data, case_id: str) -> bool:
    """True when the reveal holds the case explanation, so the report must not show it first."""
    return reveal_session.available_run(st.session_state, data, case_id) is not None


# --- render -------------------------------------------------------------------------
def render_culprit_reveal(data, case_id: str) -> bool:
    """Render the reveal prompt or the open cinematic. Returns True when anything was shown."""
    state = st.session_state
    run_id = reveal_session.available_run(state, data, case_id)
    if run_id is None:                       # active investigation, or the reveal is switched off
        return False
    report = evaluation_session.report_for(state, data, case_id)      # display only; never modified
    if report is not None and report.run_id != run_id:
        report = None
    ident = culprit_identity(data, case_id)
    case = data.cases.get(case_id) or {}
    number, title, codename = str(case.get("case_number", "")), str(case.get("title", "")), str(case.get("codename", ""))
    stage, nonce = reveal_session.stage(state, data, case_id)

    if stage is None:
        with st.container(key="reveal_prompt"):
            html(prompt_html(number, title, report.ending_outcome if report is not None else None))
            st.button("REVEAL THE CULPRIT", key="reveal_open", type="primary", icon=":material/movie:",
                      on_click=_open, args=(data, case_id, run_id))
        return True

    cat = reveal_session.catalog()
    asset = cat.video(case_id) if cat else None
    with st.container(key="reveal_theater"):
        html(theater_head_html(number, title, codename))
        # A new key per Replay re-mounts the player, so it starts again from 0:00.
        with st.container(key=f"reveal_player_{nonce}"):
            if asset is not None and asset.playable:
                st.video(str(asset.path), format="video/mp4", autoplay=False)   # served only while open
            else:
                html(footage_missing_html())
        if stage == "playing":
            if asset is not None and asset.playable:
                html(watch_hint_html())
            with st.container(key="reveal_controls"):
                a, b = st.columns(2)
                with a:
                    st.button("DECLASSIFY IDENTITY", key="reveal_declassify", type="primary", icon=":material/lock_open:",
                              on_click=_declassify, args=(data, case_id, run_id), disabled=ident is None)
                with b:
                    st.button("Close cinematic", key="reveal_close", icon=":material/close:", on_click=_close, args=(case_id,))
        else:
            if ident is not None:
                html(identity_html(ident))
            html(truth_html(case_truth(data, case_id), ident, report))
            with st.container(key="reveal_controls"):
                a, b = st.columns(2)
                with a:
                    st.button("Return to Evaluation Report", key="reveal_return", type="primary",
                              icon=":material/assignment_return:", on_click=_close, args=(case_id,))
                with b:
                    st.button("Replay cinematic", key="reveal_replay", icon=":material/replay:",
                              on_click=_replay, args=(data, case_id, run_id),
                              disabled=asset is None or not asset.playable)
    return True
