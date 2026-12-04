"""
Statistics, rank and XP display components.

Display only: values come straight from the player profile. No XP is
calculated or awarded in Phase 2.
"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, List, Optional, Tuple

import config
from components.assets import icon, img, portrait


def rank_info(rank_id: str) -> Tuple[int, str, int, Optional[Tuple[str, str, int]]]:
    """(index, title, threshold, next_rank) for a rank_id (lookup, not calculation)."""
    for index, rank in enumerate(config.RANKS):
        if rank[0] == rank_id:
            nxt = config.RANKS[index + 1] if index + 1 < len(config.RANKS) else None
            return index, rank[1], rank[2], nxt
    return 0, config.RANKS[0][1], config.RANKS[0][2], config.RANKS[1] if len(config.RANKS) > 1 else None


def rank_insignia_html(rank_index: int) -> str:
    bars = "".join(f'<i class="x-insignia__bar{" is-on" if i <= rank_index else ""}"></i>'
                   for i in range(len(config.RANKS)))
    return f'<span class="x-insignia" title="Rank {rank_index + 1} of {len(config.RANKS)}">{bars}</span>'


def xp_bar_html(xp: int, rank_id: str) -> str:
    index, title, floor, nxt = rank_info(rank_id)
    if nxt is None:
        pct, caption = 100, f"{xp:,} XP · Max rank"
    else:
        span = max(nxt[2] - floor, 1)
        pct = max(0, min(100, round((xp - floor) * 100 / span)))
        caption = f"{xp:,} / {nxt[2]:,} XP · Next: {nxt[1]}"
    return f"""
    <div class="x-xp">
      <div class="x-xp__head"><span class="x-xp__rank">{escape(title)}</span>{rank_insignia_html(index)}</div>
      <div class="x-xp__track"><span class="x-xp__fill" style="width:{pct}%"></span></div>
      <div class="x-xp__caption">{escape(caption)}</div>
    </div>
    """


def stat_tile_html(label: str, value: Any, icon_name: str, accent: str = "cyan", hint: str = "") -> str:
    hint_html = f'<span class="x-stat__hint">{escape(hint)}</span>' if hint else ""
    return (f'<div class="x-stat x-stat--{escape(accent)}">{img(icon(icon_name), "x-stat__icon")}'
            f'<span class="x-stat__value">{escape(str(value))}</span>'
            f'<span class="x-stat__label">{escape(label)}</span>{hint_html}</div>')


def stats_grid_html(stats: Dict[str, Any], columns: int = 2) -> str:
    tiles = [
        stat_tile_html("Cases Closed", stats.get("cases_solved", 0), "stat_cases", "cyan"),
        stat_tile_html("Evidence Examined", stats.get("evidence_examined", 0), "stat_evidence", "blue"),
        stat_tile_html("Accuracy", f'{stats.get("accuracy_pct", 0)}%', "stat_accuracy", "amber"),
        stat_tile_html("Duty Streak", f'{stats.get("streak_days", 0)}d', "stat_streak", "red"),
    ]
    if columns >= 3:
        tiles.insert(1, stat_tile_html("Cases Opened", stats.get("cases_attempted", 0), "nav_cases", "cyan"))
        tiles.append(stat_tile_html("Hours on Duty", stats.get("hours_on_duty", 0), "stat_time", "blue"))
    return f'<div class="x-stat-grid x-stat-grid--{columns}">{"".join(tiles)}</div>'


def player_badge_html(player: Dict[str, Any], *, large: bool = False) -> str:
    """Detective identity block: portrait, name, callsign, rank, XP."""
    pic = img(portrait(player.get("portrait_asset")), "x-player__portrait", "")
    size = " x-player--large" if large else ""
    return f"""
    <div class="x-player{size}">
      <div class="x-player__frame">{pic}<span class="x-player__online"></span></div>
      <div class="x-player__info">
        <p class="x-player__callsign">{escape(player.get("callsign", ""))} · {escape(player.get("badge_number", ""))}</p>
        <p class="x-player__name">Det. {escape(player.get("display_name", "Unknown"))}</p>
        {xp_bar_html(int(player.get("xp", 0)), player.get("rank_id", ""))}
      </div>
    </div>
    """


def rank_ladder_html(rank_id: str) -> str:
    current, *_ = rank_info(rank_id)
    rows = []
    for i, (rid, title, threshold) in enumerate(config.RANKS):
        state = "is-current" if i == current else ("is-done" if i < current else "is-locked")
        rows.append(f'<li class="x-ladder__step {state}"><span class="x-ladder__dot"></span>'
                    f'<span class="x-ladder__title">{escape(title)}</span>'
                    f'<span class="x-ladder__xp">{threshold:,} XP</span></li>')
    return f'<ol class="x-ladder">{"".join(rows)}</ol>'


def achievements_html(achievements: List[Dict[str, Any]]) -> str:
    cards = []
    for ach in achievements:
        unlocked = bool(ach.get("unlocked"))
        stamp = f'Unlocked {escape(str(ach.get("unlocked_at") or ""))}' if unlocked else "Locked"
        cards.append(
            f'<div class="x-achievement{" is-unlocked" if unlocked else " is-locked"}">'
            f'<div class="x-achievement__badge">{img(icon(ach.get("icon", "ach_badge")), "x-achievement__icon")}</div>'
            f'<p class="x-achievement__title">{escape(ach.get("title", ""))}</p>'
            f'<p class="x-achievement__desc">{escape(ach.get("description", ""))}</p>'
            f'<p class="x-achievement__stamp">{stamp}</p></div>')
    return f'<div class="x-achievement-grid">{"".join(cards)}</div>'
