"""
Investigation session — keeps InvestigationState objects in a session
mapping (st.session_state in the app, a dict in tests).

Layout inside the mapping:
    investigations      {case_id: InvestigationState}
    endings_seen        {case_id: [ending_id, ...]}     (this browser session)
    investigation_flash {"kind": "result" | "error", ...} for the next render

No Streamlit import: the UI calls these functions from button callbacks.
"""

from __future__ import annotations

from typing import Any, Dict, List, MutableMapping, Optional

from engines.data_loader import GameData
from engines.investigation_state import InvestigationState
from engines.scenario_engine import Scenario, ScenarioEngine, ScenarioError, TransitionResult

KEY_INVESTIGATIONS = "investigations"
KEY_ENDINGS_SEEN = "endings_seen"
KEY_FLASH = "investigation_flash"

_ENGINE_CACHE: Dict[str, ScenarioEngine] = {}


def engine_for_case(data: GameData, case_id: str) -> Optional[ScenarioEngine]:
    """Engine for a case's scenario, or None if the case has no valid scenario."""
    case = data.get_case(case_id)
    scenario_id = (case or {}).get("scenario_id")
    raw = data.scenarios.get(scenario_id or "")
    if not raw:
        return None
    cache_key = f"{scenario_id}:{id(raw)}"
    if cache_key not in _ENGINE_CACHE:
        try:
            _ENGINE_CACHE[cache_key] = ScenarioEngine(Scenario.from_dict(raw))
        except ScenarioError:
            return None
    return _ENGINE_CACHE[cache_key]


def _store(session: MutableMapping[str, Any]) -> Dict[str, InvestigationState]:
    if KEY_INVESTIGATIONS not in session:
        session[KEY_INVESTIGATIONS] = {}
    return session[KEY_INVESTIGATIONS]


def get_state(session: MutableMapping[str, Any], case_id: str) -> Optional[InvestigationState]:
    return _store(session).get(case_id)


def start_or_resume(session: MutableMapping[str, Any], data: GameData, case_id: str) -> Optional[InvestigationState]:
    """Return the existing investigation for the case, or start one."""
    existing = get_state(session, case_id)
    if existing is not None:
        return existing
    engine = engine_for_case(data, case_id)
    if engine is None:
        return None
    state = engine.start()
    _store(session)[case_id] = state
    return state


def restart(session: MutableMapping[str, Any], data: GameData, case_id: str) -> Optional[InvestigationState]:
    engine = engine_for_case(data, case_id)
    if engine is None:
        return None
    state = engine.start()
    _store(session)[case_id] = state
    session.get("interactions", {}).pop(case_id, None)   # Phase 4: conversations & examinations restart too
    session.get("evaluations", {}).pop(case_id, None)    # Phase 7: a replay gets a fresh evaluation
    session[KEY_FLASH] = {"kind": "info", "message": "Investigation restarted from the first scene."}
    return state


def choose(session: MutableMapping[str, Any], data: GameData, case_id: str, choice_id: str,
           expected_step: Optional[int]) -> Optional[TransitionResult]:
    """
    Apply a decision for the UI. Never raises: rejected decisions are stored
    as an error flash and leave the state untouched.
    """
    engine = engine_for_case(data, case_id)
    state = get_state(session, case_id)
    if engine is None or state is None:
        session[KEY_FLASH] = {"kind": "error", "message": "No active investigation for this case."}
        return None
    try:
        result = engine.make_choice(state, choice_id, expected_step=expected_step)
    except ScenarioError as exc:
        session[KEY_FLASH] = {"kind": "error", "message": str(exc), "error_type": type(exc).__name__}
        return None
    session[KEY_FLASH] = {
        "kind": "result", "choice_id": result.choice_id,
        "label": state.decisions[-1]["label"] if state.decisions else "",
        "evidence": result.new_evidence, "objectives": result.new_objectives,
        "scenes": result.new_unlocked_scenes, "ending": result.ending.ending_id if result.ending else None,
    }
    if result.ending:
        seen = session.setdefault(KEY_ENDINGS_SEEN, {})
        if result.ending.ending_id not in seen.setdefault(case_id, []):
            seen[case_id].append(result.ending.ending_id)
        # Phase 7: evaluate once, at the moment the case closes (stored; rerenders reuse it)
        from engines import evaluation_session  # local import: evaluation_session imports this module
        evaluation_session.finalize(session, data, case_id)
    return result


def pop_flash(session: MutableMapping[str, Any]) -> Optional[Dict[str, Any]]:
    return session.pop(KEY_FLASH, None)


def endings_seen(session: MutableMapping[str, Any], case_id: str) -> List[str]:
    return list(session.get(KEY_ENDINGS_SEEN, {}).get(case_id, []))


def completed_briefing_indices(data: GameData, state: Optional[InvestigationState]) -> List[int]:
    """Briefing objective indices completed in this investigation (for HQ / briefing)."""
    if state is None:
        return []
    engine = engine_for_case(data, state.case_id)
    if engine is None:
        return []
    return [o.briefing_index for o in engine.scenario.objectives
            if o.objective_id in state.completed_objectives and o.briefing_index is not None]
