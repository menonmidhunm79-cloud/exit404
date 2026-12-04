"""
Save manager — save and resume investigations (Phase 8).

One save slot per player and case (saving Case 002 never touches Case 001).
A save is a versioned, checksummed JSON payload of everything a playthrough
needs:

    investigation   InvestigationState.to_dict()  — scene, visited scenes, decisions,
                    flags, counters, objectives, evidence, status, ending
    interactions    InteractionState.to_dict()   — conversations, dialogue choices,
                    trust, statements, examined evidence, findings, contradictions,
                    Analysis Lab progress (solved challenges and attempts)
    evaluation      the frozen Phase 7 evaluation of a closed case (or None)
    endings_seen    endings discovered for the case

Loading validates the checksum, the version, the case, and the investigation
against the scenario (scene, ending, evidence, choices) before anything is
restored. A corrupted or incompatible save is refused with a readable reason
and the current session is left untouched.

Resuming restores state only. XP is keyed by action, so resumed progress that
was already rewarded is never paid again.

No Streamlit import.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, MutableMapping, Optional

from engines import evaluation_session as es
from engines import interaction_session as isess
from engines import investigation_session as inv_session
from engines.data_loader import GameData
from engines.database import PersistenceError, now_iso
from engines.interaction_state import InteractionState
from engines.investigation_state import InvestigationState
from engines.scoring_engine import EvaluationResult

SAVE_VERSION = 1


class SaveError(ValueError):
    """The save is missing, corrupted or incompatible with this version of the case."""


@dataclass(frozen=True)
class SaveSummary:
    case_id: str
    run_id: str
    status: str            # in_progress | completed
    scene_title: str
    step: int
    saved_at: str


def _canonical(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def checksum(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def build_payload(session: Mapping[str, Any], data: GameData, case_id: str) -> Dict[str, Any]:
    investigation = inv_session.get_state(session, case_id)   # type: ignore[arg-type]
    if investigation is None:
        raise SaveError("There is no investigation to save for this case.")
    ist = (session.get("interactions") or {}).get(case_id)
    stored = es.stored(session, case_id)                          # type: ignore[arg-type]
    return {
        "version": SAVE_VERSION,
        "case_id": case_id,
        "investigation": investigation.to_dict(),
        "interactions": ist.to_dict() if isinstance(ist, InteractionState) else InteractionState(case_id=case_id).to_dict(),
        "evaluation": stored.to_dict() if stored else None,
        "endings_seen": list(inv_session.endings_seen(session, case_id)),  # type: ignore[arg-type]
    }


def validate_payload(payload: Any, data: GameData, case_id: str) -> Dict[str, Any]:
    """Return a cleaned payload or raise SaveError. Never mutates anything."""
    if not isinstance(payload, Mapping):
        raise SaveError("Save data is unreadable.")
    if payload.get("version") != SAVE_VERSION:
        raise SaveError(f"Save format {payload.get('version')!r} is not supported by this version of the game.")
    if payload.get("case_id") != case_id or case_id not in data.cases:
        raise SaveError("Save belongs to a different case.")
    engine = inv_session.engine_for_case(data, case_id)
    if engine is None:
        raise SaveError("This case has no investigation scenario.")
    try:
        investigation = InvestigationState.from_dict(payload["investigation"])
        interactions = InteractionState.from_dict(payload.get("interactions") or {"case_id": case_id})
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise SaveError(f"Save data is incomplete ({type(exc).__name__}).") from exc
    scenario = engine.scenario
    if investigation.case_id != case_id or interactions.case_id != case_id:
        raise SaveError("Save data mixes different cases.")
    if investigation.scenario_id != scenario.scenario_id:
        raise SaveError("Save was made for a different version of this case.")
    if investigation.current_scene not in scenario.scenes:
        raise SaveError("Save points to a scene that no longer exists.")
    unknown = [s for s in investigation.visited if s not in scenario.scenes]
    if unknown:
        raise SaveError("Save references scenes that no longer exist.")
    known_choices = {c.choice_id for sc in scenario.scenes.values() for c in sc.choices} | {"__conclude__"}
    if any(d.get("choice_id") not in known_choices for d in investigation.decisions if isinstance(d, dict)):
        raise SaveError("Save references decisions that no longer exist in this case.")
    case_evidence = {e for e, v in data.evidence.items() if v.get("_case_id") == case_id}
    if any(e not in case_evidence for e in investigation.unlocked_evidence):
        raise SaveError("Save references evidence that is not part of this case.")
    if investigation.is_complete and (not investigation.ending_id or engine.ending_for(investigation) is None):
        raise SaveError("Save marks the case closed without a valid ending.")
    evaluation = payload.get("evaluation")
    if evaluation is not None:
        try:
            result = EvaluationResult.from_dict(evaluation)
        except (KeyError, TypeError, ValueError):
            evaluation = None                                   # recomputed from the closed state on resume
        else:
            if result.run_id != investigation.started_at or result.ending_id != investigation.ending_id:
                evaluation = None
    return {"investigation": investigation, "interactions": interactions, "evaluation": evaluation,
            "endings_seen": [e for e in payload.get("endings_seen", []) if isinstance(e, str)]}


def summary_for(investigation: InvestigationState, data: GameData) -> Dict[str, Any]:
    engine = inv_session.engine_for_case(data, investigation.case_id)
    scene = engine.scenario.scenes.get(investigation.current_scene) if engine else None
    if investigation.is_complete and engine and engine.ending_for(investigation):
        title = f"Closed — {engine.ending_for(investigation).title}"
    else:
        title = scene.title if scene else investigation.current_scene
    return {"status": "completed" if investigation.is_complete else "in_progress", "scene_title": title, "step": investigation.step}


# ---------------------------------------------------------------------------- store-backed API
def save(store, session: Mapping[str, Any], data: GameData, case_id: str) -> SaveSummary:
    """Write (or replace) this case's save slot. Raises SaveError / PersistenceError."""
    payload = build_payload(session, data, case_id)
    investigation = InvestigationState.from_dict(payload["investigation"])
    meta = summary_for(investigation, data)
    ts = now_iso()
    with store.db.transaction() as conn:
        conn.execute(
            "INSERT INTO saves (player_id, case_id, run_id, version, status, scene_title, step, payload, checksum, saved_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (player_id, case_id) DO UPDATE SET run_id = excluded.run_id, "
            "version = excluded.version, status = excluded.status, scene_title = excluded.scene_title, step = excluded.step, "
            "payload = excluded.payload, checksum = excluded.checksum, saved_at = excluded.saved_at",
            (store.player_id, case_id, investigation.started_at, SAVE_VERSION, meta["status"], meta["scene_title"], meta["step"],
             _canonical(payload), checksum(payload), ts))
        conn.execute("UPDATE players SET last_active_case = ? WHERE player_id = ?", (case_id, store.player_id))
    return SaveSummary(case_id, investigation.started_at, meta["status"], meta["scene_title"], meta["step"], ts)


def list_saves(store) -> Dict[str, SaveSummary]:
    rows = store.db.query("SELECT case_id, run_id, status, scene_title, step, saved_at FROM saves WHERE player_id = ? "
                          "ORDER BY saved_at DESC", (store.player_id,))
    return {r["case_id"]: SaveSummary(r["case_id"], r["run_id"], r["status"], r["scene_title"], int(r["step"]), r["saved_at"])
            for r in rows}


def load(store, data: GameData, case_id: str) -> Dict[str, Any]:
    row = store.db.one("SELECT payload, checksum FROM saves WHERE player_id = ? AND case_id = ?", (store.player_id, case_id))
    if row is None:
        raise SaveError("No saved investigation for this case.")
    try:
        payload = json.loads(row["payload"])
    except (TypeError, ValueError) as exc:
        raise SaveError("Save data is corrupted.") from exc
    if checksum(payload) != row["checksum"]:
        raise SaveError("Save data failed its integrity check.")
    return validate_payload(payload, data, case_id)


def restore(session: MutableMapping[str, Any], data: GameData, case_id: str, loaded: Mapping[str, Any]) -> None:
    """Put a validated save into the session (replaces this case's in-memory progress only)."""
    session.setdefault(inv_session.KEY_INVESTIGATIONS, {})[case_id] = loaded["investigation"]
    session.setdefault("interactions", {})[case_id] = loaded["interactions"]
    evaluations = session.get(es.KEY)
    if not isinstance(evaluations, dict):
        evaluations = session[es.KEY] = {}
    if loaded.get("evaluation"):
        evaluations[case_id] = dict(loaded["evaluation"])
    else:
        evaluations.pop(case_id, None)
    seen = session.setdefault(inv_session.KEY_ENDINGS_SEEN, {})
    seen[case_id] = list(dict.fromkeys(list(seen.get(case_id, [])) + list(loaded.get("endings_seen", []))))


def delete(store, case_id: str) -> None:
    with store.db.transaction() as conn:
        conn.execute("DELETE FROM saves WHERE player_id = ? AND case_id = ?", (store.player_id, case_id))
