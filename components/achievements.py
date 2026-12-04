"""Achievement collection components (Phase 8)."""

from __future__ import annotations

from html import escape
from typing import Any, Iterable, List, Mapping

from components.assets import icon
from components.ui import img


def _when(ts) -> str:
    from components.progression import when
    return when(ts)


def achievement_card_html(entry: Mapping[str, Any]) -> str:
    a = entry["achievement"]
    unlocked = bool(entry.get("unlocked_at"))
    have, need = entry.get("progress", 0), entry.get("target", 1)
    pct = round(have * 100 / need) if need else 100
    reward = f'<span class="x-ach__xp">+{a.xp} XP</span>' if a.xp else ""
    if unlocked:
        status = f'<p class="x-achievement__stamp">Unlocked {_when(entry["unlocked_at"])}</p>'
    else:
        status = (f'<div class="x-ach__progress"><span style="width:{pct}%"></span></div>'
                  f'<p class="x-achievement__stamp">Locked · {int(have):,} / {int(need):,}</p>')
    return (f'<div class="x-achievement x-ach{" is-unlocked" if unlocked else " is-locked"}" title="{escape(a.description)}">'
            f'<div class="x-achievement__badge">{img(icon(a.icon), "x-achievement__icon")}</div>'
            f'<p class="x-achievement__title">{escape(a.name)}</p>'
            f'<p class="x-achievement__desc">{escape(a.description)}</p>{reward}{status}</div>')


def achievement_grid_html(entries: Iterable[Mapping[str, Any]]) -> str:
    ordered = sorted(entries, key=lambda e: (not e.get("unlocked_at"), -(e.get("progress", 0) / max(e.get("target", 1), 1))))
    return f'<div class="x-achievement-grid x-ach-grid">{"".join(achievement_card_html(e) for e in ordered)}</div>'


def recent_achievements_html(entries: List[Mapping[str, Any]]) -> str:
    if not entries:
        return '<p class="x-muted x-small">No achievements yet — close your first case.</p>'
    rows = "".join(f'<li>{img(icon(e["achievement"].icon), "x-ach-recent__icon")}<span><b>{escape(e["achievement"].name)}</b>'
                   f'<small>{escape(e["achievement"].description)}</small></span><time>{_when(e["unlocked_at"])}</time></li>'
                   for e in entries)
    return f'<ul class="x-ach-recent">{rows}</ul>'
