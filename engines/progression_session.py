"""
Progression session — connects Streamlit session state to the progress database.

    sync(session, data)       called once at the start of every app run, *after*
                              button callbacks have changed the game state. Pays
                              any new XP, updates rank and achievements, records
                              attempts and queues notifications. It is skipped
                              when nothing changed since the last run, so
                              navigating between screens never touches XP.
    save_case / resume_case   save-and-resume callbacks (never raise; flash instead)
    apply_case_unlocks        "close earlier cases to unlock this file"

If the database cannot be used (read-only disk, damaged file) the game keeps
working without persistence and shows a single notice; nothing is deleted.

No Streamlit import.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, MutableMapping, Optional

from engines import evaluation_session as es
from engines import interaction_session as isess
from engines import investigation_session as inv_session
from engines import navigation as nav
from engines import save_manager
from engines.data_loader import GameData
from engines.database import Database, PersistenceError, default_path
from engines.progression_engine import ProgressStore, SyncResult

KEY_FINGERPRINT = "progress_fingerprint"
KEY_NOTICES = "progress_notices"
KEY_FLASH = "progress_flash"
KEY_OFFLINE = "progress_offline"
_STORES: Dict[str, ProgressStore] = {}


def store_for(data: GameData, path: Optional[Path] = None) -> Optional[ProgressStore]:
    """The (cached) progress store for the database path; None when persistence is unavailable."""
    target = str(Path(path) if path else default_path())
    if target not in _STORES:
        try:
            _STORES[target] = ProgressStore(Database(target), player=data.player)
        except (PersistenceError, OSError, KeyError, ValueError):
            return None
    return _STORES[target]


def reset_cache() -> None:
    """Close cached stores (tests switch databases)."""
    for store in _STORES.values():
        store.db.close()
    _STORES.clear()


def _fingerprint(session: MutableMapping[str, Any]) -> str:
    parts = []
    for case_id, state in sorted((session.get(inv_session.KEY_INVESTIGATIONS) or {}).items()):
        ist = (session.get("interactions") or {}).get(case_id)
        evaluation = (session.get(es.KEY) or {}).get(case_id) if isinstance(session.get(es.KEY), dict) else None
        parts.append(f"{case_id}:{state.started_at}:{state.step}:{getattr(ist, 'seq', 0)}:{bool(evaluation)}")
    return "|".join(parts) + f"#{session.get(nav.STATE_ACTIVE_CASE)}"


def collect(session: MutableMapping[str, Any], data: GameData) -> List[tuple]:
    out = []
    for case_id, state in (session.get(inv_session.KEY_INVESTIGATIONS) or {}).items():
        ctx = es.context_for(data, case_id)
        if ctx is None:
            continue
        evaluation = es.report_for(session, data, case_id) if state.is_complete else None
        out.append((ctx, state, isess.get_state(session, case_id), evaluation))
    return out


def sync(session: MutableMapping[str, Any], data: GameData, store: Optional[ProgressStore] = None,
         force: bool = False) -> Optional[SyncResult]:
    store = store or store_for(data)
    if store is None:
        if not session.get(KEY_OFFLINE):
            session[KEY_OFFLINE] = True
            session.setdefault(KEY_NOTICES, []).append({"kind": "offline", "title": "Progress not saved",
                "text": "The progress database is unavailable, so XP and saves will not persist this session."})
        return None
    fingerprint = _fingerprint(session)
    if not force and session.get(KEY_FINGERPRINT) == fingerprint:
        return SyncResult()
    try:
        result = store.record(collect(session, data), session.get(nav.STATE_ACTIVE_CASE))
    except PersistenceError:
        session.setdefault(KEY_NOTICES, []).append({"kind": "offline", "title": "Progress not saved",
                                                    "text": "Could not write to the progress database; your game continues."})
        return None
    session[KEY_FINGERPRINT] = fingerprint
    autosave_closed(session, data, store)
    notices = session.setdefault(KEY_NOTICES, [])
    for rank in result.promotions:
        notices.append({"kind": "rank", "title": f"Promoted: {rank.title}", "text": f"Rank {rank.index} of {len(store.ranks.ranks)} reached."})
    for a in result.achievements:
        if a.achievement_id == "ach_badge_issued":
            continue
        notices.append({"kind": "achievement", "title": f"Achievement unlocked: {a.name}", "text": a.description,
                        "icon": a.icon, "xp": a.xp})
    earned = sum(amount for _, amount in result.entries if amount > 0)
    if earned:
        notices.append({"kind": "xp", "title": f"+{earned} XP", "text": "; ".join(d for d, a in result.entries[:3] if a > 0)
                        + ("…" if len([1 for _, a in result.entries if a > 0]) > 3 else "")})
    return result


def pop_notices(session: MutableMapping[str, Any]) -> List[Dict[str, Any]]:
    return session.pop(KEY_NOTICES, []) or []


def apply_case_unlocks(data: GameData, store: Optional[ProgressStore]) -> List[str]:
    """Open cases whose unlock rule is met. The original status is kept so it can be restored."""
    unlocked = set(store.unlocked_cases()) if store else set()
    for case_id, case in data.cases.items():
        base = case.setdefault("_base_status", case.get("status"))
        case["status"] = "available" if (base == "locked" and case_id in unlocked) else base
    return sorted(unlocked)


# ---------------------------------------------------------------------------- save / resume (callbacks)
def save_case(session: MutableMapping[str, Any], data: GameData, case_id: str) -> bool:
    store = store_for(data)
    if store is None:
        session[KEY_FLASH] = {"kind": "error", "message": "Saving is unavailable: the progress database cannot be opened."}
        return False
    try:
        summary = save_manager.save(store, session, data, case_id)
    except (save_manager.SaveError, PersistenceError) as exc:
        session[KEY_FLASH] = {"kind": "error", "message": str(exc)}
        return False
    session[KEY_FLASH] = {"kind": "saved", "case_id": case_id, "message": f"Investigation saved — {summary.scene_title}."}
    return True


def resume_case(session: MutableMapping[str, Any], data: GameData, case_id: str, open_screen: bool = True) -> bool:
    store = store_for(data)
    if store is None:
        session[KEY_FLASH] = {"kind": "error", "message": "Saved investigations are unavailable right now."}
        return False
    try:
        loaded = save_manager.load(store, data, case_id)
    except (save_manager.SaveError, PersistenceError) as exc:
        session[KEY_FLASH] = {"kind": "error", "case_id": case_id, "message": f"Could not resume: {exc}"}
        return False
    save_manager.restore(session, data, case_id, loaded)
    session[nav.STATE_ACTIVE_CASE] = case_id
    if open_screen:
        nav.go_to(session, "investigation", case_id)
    session[KEY_FLASH] = {"kind": "resumed", "case_id": case_id, "message": "Saved investigation restored."}
    return True


def autosave_closed(session: MutableMapping[str, Any], data: GameData, store: Optional[ProgressStore] = None) -> None:
    """Closed cases are saved automatically, so a completed investigation stays completed after a restart."""
    store = store or store_for(data)
    if store is None:
        return
    saves = save_manager.list_saves(store)
    for case_id, state in (session.get(inv_session.KEY_INVESTIGATIONS) or {}).items():
        if not state.is_complete:
            continue
        current = saves.get(case_id)
        if current and current.run_id == state.started_at and current.status == "completed":
            continue
        try:
            save_manager.save(store, session, data, case_id)
        except (save_manager.SaveError, PersistenceError):
            pass


def pop_flash(session: MutableMapping[str, Any]) -> Optional[Dict[str, Any]]:
    return session.pop(KEY_FLASH, None)
