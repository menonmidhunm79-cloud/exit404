"""
Progression components (Phase 8): rank card, lifetime statistics, case history,
case progress strips, notifications and the save / resume controls.

HTML builders are pure functions of values read from the progress store.
`render_save_controls` and `render_notices` are the only Streamlit calls.
"""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any, Dict, Iterable, List, Mapping, Optional

import streamlit as st

from components.assets import icon
from components.stats import rank_insignia_html, stat_tile_html
from components.ui import chip, html, img
from engines import progression_session as psess
from engines import save_manager

GRADE_TONE = {"S": "cyan", "A": "cyan", "B": "blue", "C": "amber", "D": "amber", "F": "red"}
OUTCOME_LABEL = {"solved_strong": "Solved", "solved_consequences": "Solved · losses", "solved_weak": "Solved · weak file",
                 "wrong_accusation": "Wrong suspect", "cold_case": "Cold case", "preliminary": "Report filed"}


def when(ts: Optional[str]) -> str:
    """ISO timestamp -> '03 Dec 2026, 17:05' (UTC is shown as stored; no personal data)."""
    if not ts:
        return "—"
    try:
        return datetime.fromisoformat(ts).strftime("%d %b %Y, %H:%M")
    except ValueError:
        return str(ts)[:16]


def player_view(player: Mapping[str, Any], store) -> Dict[str, Any]:
    """The profile JSON with real XP and rank from the database (falls back to the file when offline)."""
    view = dict(player)
    if store is not None:
        row = store.player()
        view["xp"], view["rank_id"] = int(row.get("total_xp", 0)), row.get("rank_id", view.get("rank_id"))
    return view


def rank_card_html(progress, rank_count: int) -> str:
    r, nxt = progress.rank, progress.next_rank
    target = (f'<b>{progress.to_next:,} XP</b> to <b>{escape(nxt.title)}</b>' if nxt
              else "<b>Top rank reached</b> — every case still adds to your record")
    return f"""
    <div class="x-prog-rank">
      <div class="x-prog-rank__seal"><span class="x-prog-rank__num">{r.index}</span><span class="x-prog-rank__of">/ {rank_count}</span></div>
      <div class="x-prog-rank__body">
        <span class="x-prog-rank__kicker">Detective rank</span>
        <span class="x-prog-rank__title">{escape(r.title)}</span>
        {rank_insignia_html(r.index - 1)}
        <div class="x-prog-rank__xp"><span class="x-prog-rank__total">{progress.xp:,} XP</span>
          <span class="x-prog-rank__span">{(f"{progress.into_rank:,} / {progress.span:,} this rank") if nxt else ""}</span></div>
        <div class="x-prog-bar" role="progressbar" aria-valuenow="{progress.percent}" aria-valuemin="0" aria-valuemax="100">
          <span style="width:{progress.percent}%"></span></div>
        <p class="x-prog-rank__next">{target}</p>
      </div>
    </div>"""


def lifetime_stats_html(stats: Mapping[str, Any], columns: int = 3) -> str:
    acc = stats.get("accuracy_pct")
    tiles = [
        stat_tile_html("Cases Completed", stats.get("cases_completed", 0), "stat_cases", "cyan", f"{stats.get('cases_started', 0)} started"),
        stat_tile_html("Successful", stats.get("successful_investigations", 0), "ach_badge", "cyan", "investigations"),
        stat_tile_html("Failed", stats.get("failed_investigations", 0), "alert", "red", "investigations"),
        stat_tile_html("Evidence Discovered", stats.get("evidence_discovered", 0), "stat_evidence", "blue"),
        stat_tile_html("Evidence Examined", stats.get("evidence_examined", 0), "clue", "blue", f"{stats.get('findings_revealed', 0)} findings"),
        stat_tile_html("Lab Challenges", stats.get("challenges_solved", 0), "stat_accuracy", "amber", "solved"),
        stat_tile_html("Achievements", f"{stats.get('achievements_unlocked', 0)}/{stats.get('achievements_total', 0)}", "ach_badge", "amber"),
        stat_tile_html("Accuracy", f"{acc}%" if acc is not None else "—", "stat_accuracy", "cyan", "conclusions correct"),
    ]
    return f'<div class="x-stat-grid x-prog-stats x-prog-stats--{columns}">{"".join(tiles)}</div>'


def history_html(rows: Iterable[Mapping[str, Any]], cases: Mapping[str, Mapping[str, Any]]) -> str:
    items = []
    for r in rows:
        case = cases.get(r["case_id"], {})
        if r["status"] == "completed":
            grade = r.get("grade") or "—"
            state = chip(OUTCOME_LABEL.get(r.get("outcome_class") or "", "Closed"), "cyan" if r.get("successful") else "red")
            result = (f'<span class="x-prog-grade x-prog-grade--{GRADE_TONE.get(grade, "blue")}">{escape(grade)}</span>'
                      f'<span class="x-prog-hist__score">{int(r.get("final_score") or 0):,} / {int(r.get("max_score") or 0):,}</span>')
            detail = escape(r.get("ending_title") or "")
        elif r["status"] == "abandoned":
            state, result, detail = chip("Replaced", "muted"), '<span class="x-prog-hist__score">—</span>', "Unfinished run, replayed later"
        else:
            state, result, detail = chip("In progress", "amber"), '<span class="x-prog-hist__score">—</span>', "Investigation open"
        items.append(f'<li class="x-prog-hist__row"><span class="x-prog-hist__num">{escape(case.get("case_number", "?"))}</span>'
                     f'<span class="x-prog-hist__main"><b>{escape(case.get("title", r["case_id"]))}</b><small>{detail}</small></span>'
                     f'{state}<span class="x-prog-hist__result">{result}</span>'
                     f'<span class="x-prog-hist__time">{when(r.get("completed_at") or r.get("updated_at"))}</span></li>')
    if not items:
        return '<p class="x-muted x-small">No investigations on record yet. Accept a case to start your history.</p>'
    return '<ul class="x-prog-hist">' + "".join(items) + "</ul>"


def activity_html(entries: Iterable[Mapping[str, Any]]) -> str:
    rows = "".join(f'<li><span class="x-prog-act__xp">+{int(e["amount"])}</span><span>{escape(e["description"])}</span></li>'
                   for e in entries)
    return f'<ul class="x-prog-act">{rows}</ul>' if rows else '<p class="x-muted x-small">No XP earned yet.</p>'


def case_progress_html(record, save=None, in_session: bool = False) -> str:
    """Strip under a Case Library card: status, best grade, attempts, saved game."""
    if record is None or (not record.attempts and save is None):
        return '<div class="x-prog-case"><span class="x-prog-case__state">Not started</span></div>'
    state = {"solved": ("Solved", "cyan"), "completed": ("Completed", "cyan"), "closed": ("Closed · unsuccessful", "amber"),
             "in_progress": ("In progress", "amber"),
             "new": ("Not started", "muted")}[record.status]
    best = (f'<span class="x-prog-case__best">Best <span class="x-prog-grade x-prog-grade--{GRADE_TONE.get(record.best_grade, "blue")}">'
            f'{escape(record.best_grade)}</span> {int(record.best_score or 0):,} / {int(record.max_score or 0):,}</span>'
            if record.best_grade else "")
    saved = (f'<span class="x-prog-case__save">{img(icon("stat_time"))}Saved {when(save.saved_at)}</span>' if save else "")
    return (f'<div class="x-prog-case">{chip(state[0], state[1])}{best}'
            f'<span class="x-prog-case__attempts">{record.attempts} attempt{"s" if record.attempts != 1 else ""}</span>{saved}</div>')


def notices_html(notices: List[Mapping[str, Any]]) -> str:
    if not notices:
        return ""
    cards = []
    for i, n in enumerate(notices[:5]):
        kind = escape(str(n.get("kind", "xp")))
        ico = {"rank": "ach_badge", "achievement": n.get("icon", "ach_badge"), "xp": "stat_accuracy", "offline": "alert"}.get(n.get("kind"), "clue")
        reward = f'<span class="x-prog-toast__xp">+{int(n["xp"])} XP</span>' if n.get("xp") else ""
        cards.append(f'<div class="x-prog-toast x-prog-toast--{kind}" style="--i:{i}" role="status">{img(icon(ico), "x-prog-toast__icon")}'
                     f'<div><b>{escape(str(n.get("title", "")))}</b><span>{escape(str(n.get("text", "")))}</span></div>{reward}</div>')
    return f'<div class="x-prog-toasts" aria-live="polite">{"".join(cards)}</div>'


def render_notices(session) -> None:
    notices = psess.pop_notices(session)
    if notices:
        html(notices_html(notices))
    # Phase 9 fix: a save/resume message raised from HQ, the Case Library or a briefing (e.g. a damaged
    # save that could not be resumed) used to be shown only by the console's save panel, so it was never
    # seen. Off the console it is now shown here; on the console the save panel keeps showing it.
    from engines import navigation as nav
    if nav.current_screen(session) != "investigation" and session.get(psess.KEY_FLASH):
        html(save_flash_html(psess.pop_flash(session)))


# ---------------------------------------------------------------------------- save / resume
def _save(data, case_id: str) -> None:
    psess.save_case(st.session_state, data, case_id)


def _resume(data, case_id: str) -> None:
    psess.resume_case(st.session_state, data, case_id)


def save_flash_html(flash: Optional[Mapping[str, Any]], case_id: Optional[str] = None) -> str:
    if not flash or (case_id and flash.get("case_id") not in (None, case_id)):
        return ""
    tone = {"saved": "x-prog-flash--ok", "resumed": "x-prog-flash--ok"}.get(flash.get("kind"), "x-prog-flash--err")
    return f'<div class="x-prog-flash {tone}" role="status">{escape(str(flash.get("message", "")))}</div>'


def render_save_controls(data, session, case_id: str, *, key: str) -> None:
    """Investigation sidebar: Save investigation + restore the saved copy (if it differs from what is on screen)."""
    store = psess.store_for(data)
    with st.container(key=f"progsave_{key}"):
        html('<span class="x-prog-save__kicker">Case file</span>')
        if store is None:
            html('<p class="x-muted x-small">Saving is unavailable — progress database offline.</p>')
            return
        flash = psess.pop_flash(session)
        html(save_flash_html(flash, case_id))
        st.button("Save Investigation", key=f"{key}_save", icon=":material/save:", on_click=_save, args=(data, case_id))
        saved = save_manager.list_saves(store).get(case_id)
        current = (session.get("investigations") or {}).get(case_id)
        if saved:
            same = current is not None and saved.run_id == current.started_at and saved.step == current.step
            html(f'<p class="x-prog-save__meta">Last saved {when(saved.saved_at)} · {escape(saved.scene_title)}'
                 f'{" · up to date" if same else ""}</p>')
            if not same:
                st.button("Restore Saved Investigation", key=f"{key}_restore", icon=":material/history:",
                          help="Replaces the progress on screen with the saved copy.", on_click=_resume, args=(data, case_id))


def render_resume_button(data, session, case_id: str, *, key: str, label: str = "Resume Saved Investigation") -> bool:
    """Shown where a case can be opened (briefing, library, HQ) when a save exists and nothing is loaded yet."""
    store = psess.store_for(data)
    if store is None or (session.get("investigations") or {}).get(case_id) is not None:
        return False
    saved = save_manager.list_saves(store).get(case_id)
    if not saved:
        return False
    st.button(label, key=key, type="primary", icon=":material/history:", on_click=_resume, args=(data, case_id),
              help=f"Saved {when(saved.saved_at)} · {saved.scene_title}")
    return True
