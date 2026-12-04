"""Player Profile — detective identity, rank, statistics, achievements, case history.

Phase 8: every number comes from the persistent progress database (engines.progression_engine).
"""

from __future__ import annotations

from html import escape
from typing import TYPE_CHECKING

import streamlit as st

import config
from components import render_footer
from components.navigation import render_top_nav
from components.achievements import achievement_grid_html
from components.progression import history_html, lifetime_stats_html, player_view, rank_card_html
from components.stats import achievements_html, player_badge_html, rank_ladder_html, stats_grid_html
from engines import progression_session as psess
from components.ui import chip, format_date, html, notice, screen_header, section_heading, status_chip
from engines import investigation_session as inv
from engines import navigation as nav

if TYPE_CHECKING:
    from screens import ScreenContext


def _identity_html(player: dict) -> str:
    rows = [("Callsign", player.get("callsign", "—")), ("Badge", player.get("badge_number", "—")),
            ("Unit", player.get("unit", "—")), ("Joined", format_date(player.get("joined"))),
            ("Player ID", player.get("player_id", "—"))]
    body = "".join(f"<dt>{escape(k)}</dt><dd>{escape(str(v))}</dd>" for k, v in rows)
    return f'<div class="x-card x-card--flat">{player_badge_html(player, large=True)}<dl class="x-meta x-meta--spaced">{body}</dl></div>'


def _case_record_html(ctx: "ScreenContext", records=None) -> str:
    active_id = ctx.state.get(nav.STATE_ACTIVE_CASE)
    records = records or {}
    rows = []
    for case in ctx.data.cases_in_order():
        record = records.get(case["case_id"])
        investigation = inv.get_state(ctx.state, case["case_id"])
        if investigation and investigation.is_complete:
            engine = inv.engine_for_case(ctx.data, case["case_id"])
            ending = engine.ending_for(investigation) if engine else None
            badge = chip(f"Closed · {ending.title if ending else ''}", "blue")
        elif investigation:
            badge = chip("Investigating", "amber")
        elif record is not None and record.best_grade:
            badge = chip(f"Best grade {record.best_grade} · {record.attempts} attempt{'s' if record.attempts != 1 else ''}",
                         "cyan" if record.successful else "amber")
        elif record is not None and record.attempts:
            badge = chip("Saved · in progress", "amber")
        else:
            badge = status_chip(case.get("status", ""), case["case_id"] == active_id)
        rows.append(f'<li class="x-record__row"><span class="x-record__num">{escape(case.get("case_number", ""))}</span>'
                    f'<span class="x-record__title">{escape(case.get("title", ""))}</span>{badge}</li>')
    return f'<ul class="x-record">{"".join(rows)}</ul>'


def render(ctx: "ScreenContext") -> None:
    store = psess.store_for(ctx.data)
    player = player_view(ctx.data.player, store)
    render_top_nav("profile")
    html(screen_header("Personnel File // Cyber Crime Cell", "Player Profile",
                       f"Det. {player.get('display_name', 'Unknown')} — {player.get('unit', '')}"))
    if store is None:
        # Offline fallback: the Phase 2 preview record (nothing is persisted this session).
        html(notice("Progress database unavailable — showing the stored profile; XP and achievements are not tracked.", "amber"))
        left, right = st.columns([5, 7], gap="large")
        with left:
            html(section_heading("Detective Identity", "Credentials", "nav_profile"))
            html(_identity_html(player))
            html(section_heading("Case Record", f"{len(ctx.data.cases)} files", "nav_cases"))
            html(_case_record_html(ctx))
        with right:
            html(section_heading("Rank Progression", f"{len(config.RANKS)} ranks", "ach_badge"))
            html(f'<div class="x-card x-card--flat">{rank_ladder_html(player.get("rank_id", ""))}</div>')
            html(section_heading("Statistics", "Service record", "stat_accuracy"))
            html(stats_grid_html(player.get("stats", {}), columns=3))
        achievements = player.get("achievements", [])
        html(section_heading("Achievements", f"{sum(1 for a in achievements if a.get('unlocked'))}/{len(achievements)} unlocked", "ach_badge"))
        html(achievements_html(achievements))
        render_footer()
        return

    progress = store.rank_progress()
    stats = store.stats()
    records = store.case_records(ctx.data.cases)
    left, right = st.columns([5, 7], gap="large")
    with left:
        html(section_heading("Detective Identity", "Credentials", "nav_profile"))
        html(_identity_html(player))
        html(section_heading("Case Record", f"{len(ctx.data.cases)} files", "nav_cases"))
        html(_case_record_html(ctx, records))
    with right:
        html(section_heading("Detective Rank", f"Rank {progress.rank.index} of {len(store.ranks.ranks)}", "ach_badge"))
        html(f'<div class="x-card x-card--flat">{rank_card_html(progress, len(store.ranks.ranks))}</div>')
        html(section_heading("Service Record", "Lifetime statistics", "stat_accuracy"))
        html(lifetime_stats_html(stats, columns=4))

    left, right = st.columns([5, 7], gap="large")
    with left:
        html(section_heading("Rank Progression", f"{len(config.RANKS)} ranks", "ach_badge"))
        html(f'<div class="x-card x-card--flat">{rank_ladder_html(progress.rank.rank_id)}</div>')
    with right:
        history = store.history(int(store.rules.get("recent_history", 8)))
        html(section_heading("Case History", f"{stats['investigations_closed']} closed · {stats['cases_started']} cases opened", "nav_cases"))
        html(history_html(history, ctx.data.cases))

    entries = store.achievement_status()
    unlocked = sum(1 for e in entries if e["unlocked_at"])
    html(section_heading("Achievements", f"{unlocked}/{len(entries)} unlocked", "ach_badge"))
    html(achievement_grid_html(entries))
    render_footer()
