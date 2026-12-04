"""Mission information components for the briefing screen and HQ."""

from __future__ import annotations

from html import escape
from typing import Any, Dict, List, Optional

import config
from components.assets import background, icon, img
from components.ui import chip, difficulty_pips, format_timestamp, status_chip


def mission_banner_html(case: Dict[str, Any], active: bool = False) -> str:
    cover = background(case.get("cover_asset"))
    style = f' style="--cover:url(\'{cover}\')"' if cover else ""
    return f"""
    <section class="x-mission-banner"{style}>
      <div class="x-mission-banner__shade"></div>
      <div class="x-mission-banner__content">
        <p class="x-eyebrow">Mission Briefing // Case {escape(case.get("case_number", "???"))} // {escape(case.get("codename", ""))}</p>
        <h1 class="x-mission-banner__title">{escape(case.get("title", "Untitled Case"))}</h1>
        <div class="x-chip-row">{status_chip(case.get("status", ""), active)}{chip(case.get("classification", ""), "blue")}
          {chip("Eyes only", "red")}</div>
      </div>
      <div class="x-mission-banner__stamp">CONFIDENTIAL</div>
    </section>
    """


def _fact(label: str, value_html: str, icon_name: str) -> str:
    return (f'<div class="x-fact">{img(icon(icon_name), "x-fact__icon")}'
            f'<span class="x-fact__label">{escape(label)}</span><span class="x-fact__value">{value_html}</span></div>')


def incident_panel_html(case: Dict[str, Any], evidence_count: int, people_count: int) -> str:
    briefing = case.get("briefing", {})
    facts = [
        _fact("Incident", f'<span class="x-mono">{escape(format_timestamp(briefing.get("incident_time")))}</span>', "calendar"),
        _fact("Location", escape(briefing.get("location", "—")), "location"),
        _fact("Classification", escape(case.get("classification", "—")), "alert"),
        _fact("Difficulty", difficulty_pips(case.get("difficulty", "")), "stat_accuracy"),
        _fact("Est. Duration", f'~{escape(str(case.get("estimated_minutes", "?")))} minutes', "stat_time"),
        _fact("Evidence on file", f"{evidence_count} items · {people_count} persons", "stat_evidence"),
    ]
    return f'<div class="x-panel"><div class="x-facts">{"".join(facts)}</div></div>'


def situation_html(case: Dict[str, Any]) -> str:
    return f'<div class="x-panel x-situation"><p class="x-typewriter">{escape(case.get("synopsis", ""))}</p></div>'


def objectives_html(objectives: List[str], completed: Optional[List[int]] = None) -> str:
    """Briefing objectives; `completed` holds 0-based indices finished in the investigation."""
    done = set(completed or [])
    rows = "".join(
        f'<li class="x-objective{" is-done" if i - 1 in done else ""}"><span class="x-objective__index">{i:02d}</span>'
        f'<span class="x-objective__text">{escape(text)}</span>'
        f'<span class="x-objective__state">{"Complete" if i - 1 in done else "Pending"}</span></li>'
        for i, text in enumerate(objectives, start=1))
    return f'<ol class="x-objectives">{rows}</ol>'


def evidence_manifest_html(evidence: List[Dict[str, Any]]) -> str:
    """Evidence list: items unlocked at start are named; the rest are redacted."""
    rows = []
    for ev in evidence:
        if ev.get("unlocked_by_default"):
            rows.append(f'<li class="x-manifest__item">{img(icon("stat_evidence"), "x-manifest__icon")}'
                        f'<span class="x-manifest__title">{escape(ev.get("title", ""))}</span>'
                        f'<span class="x-manifest__type">{escape(ev.get("type", "").replace("_", " "))}</span></li>')
        else:
            rows.append(f'<li class="x-manifest__item is-redacted">{img(icon("lock"), "x-manifest__icon")}'
                        f'<span class="x-manifest__title"><span class="x-redacted">████████████</span> Unlocks during investigation</span>'
                        f'<span class="x-manifest__type">sealed</span></li>')
    return f'<ul class="x-manifest">{"".join(rows)}</ul>'


def discoveries_html(discoveries: List[Dict[str, Any]], limit: int = 5) -> str:
    rows = []
    for clue in discoveries[:limit]:
        critical = clue.get("is_critical")
        rows.append(
            f'<li class="x-discovery{" is-critical" if critical else ""}">{img(icon("clue"), "x-discovery__icon")}'
            f'<div><p class="x-discovery__text">{escape(clue.get("text", ""))}</p>'
            f'<p class="x-discovery__source">{escape(clue.get("evidence_title", ""))}'
            f'{" · CRITICAL" if critical else ""}</p></div></li>')
    return f'<ul class="x-discoveries">{"".join(rows)}</ul>'


def investigator_html(player: Dict[str, Any]) -> str:
    from components.stats import rank_info  # local import avoids a cycle at package import
    _, rank_title, *_ = rank_info(player.get("rank_id", ""))
    rows = [("Lead Investigator", f'Det. {player.get("display_name", "Unknown")}'),
            ("Callsign", player.get("callsign", "—")), ("Badge", player.get("badge_number", "—")),
            ("Rank", rank_title), ("Unit", player.get("unit", "—"))]
    body = "".join(f"<dt>{escape(k)}</dt><dd>{escape(str(v))}</dd>" for k, v in rows)
    return f'<div class="x-panel"><dl class="x-meta">{body}</dl></div>'


def division_status_html(cases: List[Dict[str, Any]]) -> str:
    counts = {s: 0 for s in config.CASE_STATUSES}
    for case in cases:
        counts[case.get("status", "locked")] = counts.get(case.get("status", "locked"), 0) + 1
    cells = [("Open", counts["available"] + counts["in_progress"], "cyan"),
             ("Classified", counts["locked"], "amber"), ("Closed", counts["solved"], "blue")]
    return '<div class="x-division">' + "".join(
        f'<div class="x-division__cell x-division__cell--{v}"><span class="x-division__value">{n}</span>'
        f'<span class="x-division__label">{escape(k)}</span></div>' for k, n, v in cells) + "</div>"
