"""
Investigation console components (HTML builders).

They only *read* engine data — scenes, dialogue, route map, endings — and
never change investigation state. Buttons live in screens/investigation.py.
"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, List, Optional

from components.assets import icon, img, portrait
from components.ui import chip
from engines.investigation_state import InvestigationState
from engines.scenario_engine import DialogueLine, Ending, Scene, ScenarioEngine

KIND_LABEL = {"shared": "Shared lead", "optional": "Optional", "hidden": "Hidden lead", "standard": ""}
OUTCOME_LABEL = {"success": "Case Solved", "partial": "Partial Result", "failure": "Case Failed"}
OUTCOME_VARIANT = {"success": "cyan", "partial": "amber", "failure": "red"}


def console_header_html(case: Dict[str, Any], engine: ScenarioEngine, state: InvestigationState) -> str:
    prog = engine.progress(state)
    pct = round(prog["scenes_visited"] * 100 / max(prog["scenes_total"], 1))
    return f"""
    <section class="x-console-head">
      <div class="x-console-head__id">
        <p class="x-eyebrow">Investigation Console // Case {escape(case.get("case_number", "???"))} // {escape(case.get("codename", ""))}</p>
        <h1 class="x-console-head__title">{escape(case.get("title", ""))}</h1>
      </div>
      <div class="x-console-head__stats">
        <div><span class="x-console-head__value">{state.step}</span><span class="x-console-head__label">Decisions</span></div>
        <div><span class="x-console-head__value">{prog["objectives_done"]}/{prog["objectives_total"]}</span><span class="x-console-head__label">Objectives</span></div>
        <div><span class="x-console-head__value">{prog["evidence"]}</span><span class="x-console-head__label">Evidence</span></div>
      </div>
      <div class="x-console-head__bar"><span style="width:{pct}%"></span></div>
    </section>
    """


def _speaker(characters: Dict[str, Dict[str, Any]], speaker_id: Optional[str]) -> Dict[str, Any]:
    return characters.get(speaker_id or "", {})


def scene_html(scene: Scene, lines: List[DialogueLine], characters: Dict[str, Dict[str, Any]],
               route_label: str, revisit: bool) -> str:
    kind = KIND_LABEL.get(scene.kind, "")
    tags = chip(route_label, "blue") + (chip(kind, "amber" if scene.kind != "hidden" else "red") if kind else "")
    if revisit:
        tags += chip("Revisited", "muted")
    location = f'<p class="x-scene__location">{img(icon("location"), "x-scene__loc-icon")}{escape(scene.location)}</p>' if scene.location else ""
    bubbles = []
    for line in lines:
        who = _speaker(characters, line.speaker_id)
        accent = who.get("accent_color", "#18C8D9")
        face = img(portrait(who.get("portrait_asset")), "x-line__portrait") if who else ""
        name = escape(who.get("name", "Unknown")) if who else "—"
        bubbles.append(
            f'<div class="x-line" style="--accent:{escape(accent)}"><div class="x-line__face">{face}</div>'
            f'<div class="x-line__bubble"><span class="x-line__name">{name}</span>'
            f'<p class="x-line__text">{escape(line.text)}</p></div></div>')
    return f"""
    <article class="x-scene x-scene--{escape(scene.kind)}">
      <header class="x-scene__head"><div class="x-chip-row">{tags}</div>{location}</header>
      <h2 class="x-scene__title">{escape(scene.title)}</h2>
      <p class="x-scene__narration">{escape(scene.narration)}</p>
      <div class="x-dialogue">{"".join(bubbles)}</div>
    </article>
    """


def choice_caption_html(description: str, reason: str = "", locked: bool = False) -> str:
    lock = f'<span class="x-choice__lock">{img(icon("lock"), "x-choice__lock-icon")}{escape(reason)}</span>' if locked else ""
    desc = f'<span class="x-choice__desc">{escape(description)}</span>' if description else ""
    return f'<div class="x-choice__caption">{desc}{lock}</div>'


def flash_html(flash: Optional[Dict[str, Any]], data_evidence: Dict[str, Dict[str, Any]],
               engine: ScenarioEngine) -> str:
    if not flash:
        return ""
    if flash.get("kind") == "error":
        return f'<div class="x-notice x-notice--amber">Decision not processed — {escape(flash.get("message", ""))}</div>'
    if flash.get("kind") == "info":
        return f'<div class="x-notice x-notice--blue">{escape(flash.get("message", ""))}</div>'
    items = []
    for ev in flash.get("evidence", []):
        items.append(f'<li class="x-alert x-alert--evidence">{img(icon("stat_evidence"), "x-alert__icon")}'
                     f'New evidence logged: <b>{escape(data_evidence.get(ev, {}).get("title", ev))}</b></li>')
    objectives = {o.objective_id: o.text for o in engine.scenario.objectives}
    for ob in flash.get("objectives", []):
        items.append(f'<li class="x-alert x-alert--objective">{img(icon("ach_shield"), "x-alert__icon")}'
                     f'Objective complete: <b>{escape(objectives.get(ob, ob))}</b></li>')
    for sc in flash.get("scenes", []):
        scene = engine.scenario.scenes.get(sc)
        label = "Hidden lead discovered" if scene and scene.is_hidden else "New lead unlocked"
        items.append(f'<li class="x-alert x-alert--lead">{img(icon("clue"), "x-alert__icon")}'
                     f'{label}: <b>{escape(scene.title if scene else sc)}</b></li>')
    return f'<ul class="x-alerts">{"".join(items)}</ul>' if items else ""


def objectives_checklist_html(engine: ScenarioEngine, state: InvestigationState,
                              fallback: Optional[List[str]] = None) -> str:
    rows = []
    objectives = engine.scenario.objectives
    if objectives:
        for o in objectives:
            done = o.objective_id in state.completed_objectives
            rows.append((o.text, done))
    else:
        rows = [(text, False) for text in (fallback or [])]
    items = "".join(f'<li class="x-check{" is-done" if done else ""}"><span class="x-check__box"></span>'
                    f'<span class="x-check__text">{escape(text)}</span></li>' for text, done in rows)
    return f'<ul class="x-checklist">{items}</ul>'


def route_map_html(engine: ScenarioEngine, state: InvestigationState) -> str:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for row in engine.route_map(state):
        groups.setdefault(row["route"], []).append(row)
    order = list(engine.scenario.routes) or list(groups)
    blocks = []
    for route in order + [r for r in groups if r not in order]:
        rows = groups.get(route)
        if not rows:
            continue
        label = engine.scenario.routes.get(route, route.title())
        nodes = "".join(
            f'<li class="x-node is-{r["status"]}" title="{escape(r["status"])}"><span class="x-node__dot"></span>'
            f'<span class="x-node__title">{escape(r["title"])}</span>'
            f'{"<span class=x-node__tag>optional</span>" if r["kind"] == "optional" else ""}</li>'
            for r in rows)
        blocks.append(f'<div class="x-route"><p class="x-route__label">{escape(label)}</p><ul class="x-route__nodes">{nodes}</ul></div>')
    legend = ('<div class="x-route-legend"><span class="is-current">Current</span><span class="is-visited">Visited</span>'
              '<span class="is-available">Open</span><span class="is-locked">Locked</span><span class="is-hidden">Undiscovered</span></div>')
    return f'<div class="x-routes">{"".join(blocks)}</div>{legend}'


def evidence_log_html(evidence_ids: List[str], evidence: Dict[str, Dict[str, Any]]) -> str:
    if not evidence_ids:
        return '<p class="x-muted x-small">No evidence logged yet.</p>'
    rows = "".join(
        f'<li class="x-manifest__item">{img(icon("stat_evidence"), "x-manifest__icon")}'
        f'<span class="x-manifest__title">{escape(evidence.get(e, {}).get("title", e))}</span>'
        f'<span class="x-manifest__type">{escape(evidence.get(e, {}).get("type", "").replace("_", " "))}</span></li>'
        for e in evidence_ids)
    return f'<ul class="x-manifest">{rows}</ul>'


def history_html(engine: ScenarioEngine, state: InvestigationState, evidence: Dict[str, Dict[str, Any]],
                 limit: int = 10) -> str:
    objectives = {o.objective_id: o.text for o in engine.scenario.objectives}
    rows = []
    for event in reversed(state.history):
        kind = event.get("type")
        if kind == "choice":
            text, cls = f'Decision — {event.get("label", "")}', "choice"
        elif kind == "enter":
            text, cls = f'{"Entered" if event.get("first_visit") else "Returned to"} — {event.get("title", "")}', "enter"
        elif kind == "evidence":
            text, cls = f'Evidence — {evidence.get(event.get("evidence_id"), {}).get("title", event.get("evidence_id"))}', "evidence"
        elif kind == "objective":
            text, cls = f'Objective — {objectives.get(event.get("objective_id"), event.get("objective_id"))}', "objective"
        elif kind == "unlock":
            text, cls = f'Lead unlocked — {event.get("title", "")}', "unlock"
        elif kind == "ending":
            text, cls = f'Case closed — {event.get("title", "")}', "ending"
        elif kind == "external":
            source = str(event.get("source", ""))
            if source.startswith("examination:"):
                text = f'Examination — {evidence.get(source.split(":", 1)[1], {}).get("title", source)}'
            else:
                text = "Interview — new information logged"
            cls = "unlock"
        else:
            continue
        rows.append(f'<li class="x-log__row x-log__row--{cls}"><span class="x-log__step">{int(event.get("step", 0)):02d}</span>'
                    f'<span class="x-log__text">{escape(text)}</span></li>')
        if len(rows) >= limit:
            break
    return f'<ol class="x-log">{"".join(rows)}</ol>'


def ending_html(ending: Ending, engine: ScenarioEngine, state: InvestigationState) -> str:
    prog = engine.progress(state)
    variant = OUTCOME_VARIANT.get(ending.outcome, "amber")
    stats = [("Decisions", state.step), ("Scenes", f'{prog["scenes_visited"]}/{prog["scenes_total"]}'),
             ("Objectives", f'{prog["objectives_done"]}/{prog["objectives_total"]}'), ("Evidence", prog["evidence"]),
             ("Hidden leads", f'{prog["hidden_found"]}/{prog["hidden_total"]}')]
    stat_html = "".join(f'<div><span class="x-ending__value">{escape(str(v))}</span><span class="x-ending__label">{escape(k)}</span></div>'
                        for k, v in stats)
    return f"""
    <section class="x-ending x-ending--{escape(ending.outcome)}">
      <p class="x-eyebrow">Case File Closed // Outcome</p>
      <div class="x-chip-row">{chip(OUTCOME_LABEL.get(ending.outcome, ending.outcome), variant)}</div>
      <h1 class="x-ending__title">{escape(ending.title)}</h1>
      <p class="x-ending__summary">{escape(ending.summary)}</p>
      <p class="x-ending__epilogue">{escape(ending.epilogue)}</p>
      <div class="x-ending__stats">{stat_html}</div>
    </section>
    """


def path_html(engine: ScenarioEngine, state: InvestigationState) -> str:
    steps = []
    for scene_id in state.path():
        scene = engine.scenario.scenes[scene_id]
        steps.append(f'<li class="x-path__step x-path__step--{escape(scene.kind)}">{escape(scene.title)}</li>')
    return f'<ol class="x-path">{"".join(steps)}</ol>'


def endings_gallery_html(engine: ScenarioEngine, seen: List[str], current: Optional[str]) -> str:
    cards = []
    for ending in engine.all_endings():
        found = ending.ending_id in seen
        is_current = ending.ending_id == current
        title = escape(ending.title) if found else "Undiscovered ending"
        outcome = OUTCOME_LABEL.get(ending.outcome, "") if found else "???"
        cards.append(f'<div class="x-ending-card{" is-found" if found else ""}{" is-current" if is_current else ""} '
                     f'x-ending-card--{escape(ending.outcome) if found else "unknown"}">'
                     f'<span class="x-ending-card__outcome">{escape(outcome)}</span>'
                     f'<span class="x-ending-card__title">{title}</span></div>')
    return f'<div class="x-ending-grid">{"".join(cards)}</div>'


# =====================================================================================
# Phase 3.1 — cinematic console components
# =====================================================================================
TONE_TAG = {"careful": ("Careful", "cyan"), "risky": ("Risky", "red"), "aggressive": ("Aggressive", "red"),
            "optional": ("Optional", "amber")}


def new_speakers(engine: ScenarioEngine, state: InvestigationState, lines: List[DialogueLine]) -> List[str]:
    """Speakers heard for the first time in this scene (for character introductions)."""
    path = state.path()
    if not path or state.visit_counts.get(state.current_scene, 0) > 1:
        return []
    heard = set()
    for scene_id in path[:-1]:
        scene = engine.scenario.scenes.get(scene_id)
        if scene:
            heard.update(line.speaker_id for line in scene.dialogue if line.speaker_id)
    ordered = []
    for line in lines:
        if line.speaker_id and line.speaker_id not in heard and line.speaker_id not in ordered:
            ordered.append(line.speaker_id)
    return ordered


def speaker_intro_html(char: Dict[str, Any]) -> str:
    role = char.get("role", "")
    return (f'<div class="x-speaker-intro" style="--accent:{escape(char.get("accent_color", "#18C8D9"))}">'
            f'<div class="x-speaker-intro__face">{img(portrait(char.get("portrait_asset")))}</div>'
            f'<div class="x-speaker-intro__info"><span class="x-speaker-intro__kicker">New contact</span>'
            f'<span class="x-speaker-intro__name">{escape(char.get("name", ""))}</span>'
            f'<span class="x-speaker-intro__role">{escape(char.get("title", ""))} · {escape(role.title())}</span>'
            f'<p class="x-speaker-intro__bio">{escape(char.get("bio", ""))}</p></div></div>')


def stage_html(engine: ScenarioEngine, state: InvestigationState, scene: Scene, lines: List[DialogueLine],
               characters: Dict[str, Dict[str, Any]], route_label: str) -> str:
    revisit = state.visit_counts.get(scene.scene_id, 0) > 1
    kind = KIND_LABEL.get(scene.kind, "")
    tags = chip(route_label, "blue") + (chip(kind, "amber" if scene.kind != "hidden" else "red") if kind else "")
    if revisit:
        tags += chip("Revisited", "muted")
    intros = "".join(speaker_intro_html(characters[s]) for s in new_speakers(engine, state, lines) if s in characters)
    bubbles = []
    for i, line in enumerate(lines):
        who = characters.get(line.speaker_id or "", {})
        accent = who.get("accent_color", "#18C8D9")
        face = img(portrait(who.get("portrait_asset")), "x-line__portrait") if who else ""
        name = escape(who.get("name", "Unknown")) if who else "—"
        bubbles.append(
            f'<div class="x-line" style="--accent:{escape(accent)};--li:{i}"><div class="x-line__face">{face}</div>'
            f'<div class="x-line__bubble"><span class="x-line__name">{name}</span>'
            f'<p class="x-line__text">{escape(line.text)}</p></div></div>')
    location = (f'<span class="x-stage__loc">{img(icon("location"), "x-scene__loc-icon")}'
                f'<span class="x-timestamp">{escape(scene.location)}</span></span>') if scene.location else ""
    return f"""
    <article class="x-stage x-scene x-scene--{escape(scene.kind)}">
      <div class="x-stage__bar"><span class="x-stage__step">SCENE {len(state.path()):02d}</span>
        <div class="x-chip-row">{tags}</div>{location}</div>
      <h2 class="x-scene__title">{escape(scene.title)}</h2>
      <p class="x-scene__narration">{escape(scene.narration)}</p>
      {intros}
      <div class="x-dialogue">{"".join(bubbles)}</div>
    </article>
    """


def decision_card_html(index: int, choice, available: bool, reason: str) -> str:
    """Card body rendered under a decision button (the button carries the label)."""
    if not available:
        tag, variant = ("Locked", "muted")
    elif choice.is_terminal:
        tag, variant = ("Final call", "red")
    else:
        tag, variant = TONE_TAG.get(choice.tone, ("Lead", "blue"))
    lock = (f'<span class="x-choice__lock">{img(icon("lock"), "x-choice__lock-icon")}{escape(reason)}</span>'
            if not available and reason else "")
    desc = f'<span class="x-decision__desc">{escape(choice.description)}</span>' if choice.description else ""
    return (f'<div class="x-decision">'
            f'<div class="x-decision__top"><span class="x-decision__num">{index:02d}</span>'
            f'<span class="x-decision__tag x-decision__tag--{variant}">{escape(tag)}</span></div>'
            f'{desc}{lock}</div>')


def feedback_html(flash: Optional[Dict[str, Any]], evidence: Dict[str, Dict[str, Any]], engine: ScenarioEngine) -> str:
    """'Decision logged' banner with the consequences of the last move."""
    if not flash or flash.get("kind") != "result":
        return flash_html(flash, evidence, engine)
    chips_html = []
    for ev in flash.get("evidence", []):
        chips_html.append(f'<span class="x-feedback__item x-feedback__item--evidence">{img(icon("stat_evidence"))}'
                          f'Evidence: {escape(evidence.get(ev, {}).get("title", ev))}</span>')
    objectives = {o.objective_id: o.text for o in engine.scenario.objectives}
    for ob in flash.get("objectives", []):
        chips_html.append(f'<span class="x-feedback__item x-feedback__item--objective">{img(icon("ach_shield"))}'
                          f'Objective complete: {escape(objectives.get(ob, ob))}</span>')
    for sc in flash.get("scenes", []):
        scene = engine.scenario.scenes.get(sc)
        label = "Hidden lead discovered" if scene and scene.is_hidden else "New lead unlocked"
        chips_html.append(f'<span class="x-feedback__item x-feedback__item--lead">{img(icon("clue"))}'
                          f'{label}: {escape(scene.title if scene else sc)}</span>')
    items = "".join(chips_html) or '<span class="x-feedback__item x-feedback__item--none">No new evidence from this move.</span>'
    return (f'<div class="x-feedback"><div class="x-feedback__head"><span class="x-feedback__kicker">Decision logged</span>'
            f'<span class="x-feedback__label">{escape(flash.get("label", ""))}</span></div>'
            f'<div class="x-feedback__items">{items}</div></div>')


def mission_status_html(engine: ScenarioEngine, state: InvestigationState, total_evidence: int,
                        fallback: Optional[List[str]] = None) -> str:
    prog = engine.progress(state)
    total = prog["objectives_total"] or 1
    pct = round(prog["objectives_done"] * 100 / total) if prog["objectives_total"] else 0
    cells = [("Decisions", state.step), ("Scenes", f'{prog["scenes_visited"]}/{prog["scenes_total"]}'),
             ("Evidence", f'{prog["evidence"]}/{total_evidence}'), ("Hidden leads", f'{prog["hidden_found"]}/{prog["hidden_total"]}')]
    grid = "".join(f'<div class="x-mission__cell"><span class="x-mission__value">{escape(str(v))}</span>'
                   f'<span class="x-mission__label">{escape(k)}</span></div>' for k, v in cells)
    return (f'<div class="x-mission"><div class="x-mission__top">'
            f'<div class="x-ring" style="--p:{pct}"><span class="x-ring__value">{prog["objectives_done"]}/{prog["objectives_total"]}</span>'
            f'<span class="x-ring__label">Objectives</span></div><div class="x-mission__grid">{grid}</div></div>'
            f'{objectives_checklist_html(engine, state, fallback)}</div>')


def evidence_panel_html(evidence_ids: List[str], evidence: Dict[str, Dict[str, Any]], new_ids: List[str], sealed: int) -> str:
    from engines.evidence_network import short_evidence_id
    cards = []
    for ev_id in reversed(evidence_ids):
        ev = evidence.get(ev_id, {})
        is_new = ev_id in new_ids
        cards.append(f'<li class="x-evcard{" is-new" if is_new else ""}">'
                     f'<span class="x-evcard__id">{escape(short_evidence_id(ev_id))}</span>'
                     f'<span class="x-evcard__title">{escape(ev.get("title", ev_id))}</span>'
                     f'<span class="x-evcard__type">{escape(ev.get("type", "").replace("_", " "))}</span>'
                     f'{"<span class=x-evcard__new>New</span>" if is_new else ""}</li>')
    sealed_html = "".join('<li class="x-evcard is-sealed"><span class="x-evcard__id">EV-???</span>'
                          '<span class="x-evcard__title">Sealed — not yet discovered</span></li>' for _ in range(sealed))
    return f'<ul class="x-evcards">{"".join(cards)}{sealed_html}</ul>'


def evidence_detail_html(detail: Dict[str, Any]) -> str:
    clues = "".join(
        f'<li class="x-evdetail__clue{" is-critical" if c.get("is_critical") else ""}">{img(icon("clue"))}'
        f'<p class="x-evdetail__clue-text">{escape(c.get("text", ""))}{" <b>· critical</b>" if c.get("is_critical") else ""}</p></li>'
        for c in detail.get("clues", []))
    persons = ", ".join(escape(p.get("name", "")) for p in detail.get("persons", [])) or "—"
    related = ", ".join(escape(r["title"]) for r in detail.get("related", [])) or "—"
    meta = [("Source", escape(detail.get("source", ""))), ("Collected", escape(detail.get("collected_at") or "—")),
            ("Uncovered in", escape(detail.get("uncovered_in") or "—")), ("Linked persons", persons),
            ("Shares persons with", related), ("Integrity", f'<span class="x-evdetail__hash">{escape(detail.get("integrity_hash", ""))}</span>')]
    meta_html = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in meta)
    tags = chip(detail.get("type", "").replace("_", " "), "blue") + (chip("Optional lead", "amber") if detail.get("optional") else "")
    return (f'<div class="x-evdetail"><div class="x-evdetail__top"><span class="x-evdetail__id">{escape(detail["short_id"])} // '
            f'{escape(detail["evidence_id"])}</span><div class="x-chip-row">{tags}</div></div>'
            f'<h3 class="x-evdetail__title">{escape(detail.get("title", ""))}</h3>'
            f'<p class="x-evdetail__summary">{escape(detail.get("summary", ""))}</p>'
            f'<ul class="x-evdetail__clues">{clues}</ul><dl class="x-evdetail__meta">{meta_html}</dl></div>')


def ending_transition_html() -> str:
    """Letterbox bars + 'case closed' stamp played once when the ending screen appears."""
    return ('<div class="x-letterbox" aria-hidden="true"><span class="x-letterbox__bar x-letterbox__bar--top"></span>'
            '<span class="x-letterbox__label">Case file closed</span>'
            '<span class="x-letterbox__bar x-letterbox__bar--bottom"></span></div>')
