"""
Interaction session — conversations and examinations in a session mapping
(st.session_state in the app, a plain dict in tests).

    interactions        {case_id: InteractionState}
    interaction_flash   result / error of the last action, for the next render
    selected_character  character open in the Interview Room

Like investigation_session, every function here is safe to call from a
button callback: rejected actions become an error flash and change nothing.
"""

from __future__ import annotations

from typing import Any, Dict, MutableMapping, Optional, Tuple

from engines import investigation_session as inv_session
from engines import navigation as nav
from engines.data_loader import GameData
from engines.dialogue_engine import CaseInteractions, DialogueEngine, InteractionResult
from engines.evidence_vault import ExaminationCatalog, ExaminationEngine
from engines.interaction_state import InteractionState
from engines.scenario_engine import ScenarioError

KEY_INTERACTIONS = "interactions"
KEY_FLASH = "interaction_flash"
STATE_CHARACTER = "selected_character"

_CACHE: Dict[str, Tuple[DialogueEngine, ExaminationEngine]] = {}


def systems(data: GameData, case_id: str) -> Optional[Tuple[DialogueEngine, ExaminationEngine]]:
    """Dialogue + examination engines for a case (None if the case has no playable scenario)."""
    scenario_engine = inv_session.engine_for_case(data, case_id)
    if scenario_engine is None:
        return None
    raw_i, raw_e = data.interactions.get(case_id), data.examinations.get(case_id)
    key = f"{case_id}:{id(scenario_engine)}:{id(raw_i)}:{id(raw_e)}"
    if key not in _CACHE:
        interactions = CaseInteractions.from_dict(raw_i) if raw_i else CaseInteractions.empty(case_id)
        catalog = ExaminationCatalog.from_dict(raw_e) if raw_e else ExaminationCatalog.empty(case_id)
        dialogue = DialogueEngine(interactions, scenario_engine, data.characters)
        _CACHE[key] = (dialogue, ExaminationEngine(catalog, dialogue, data))
    return _CACHE[key]


def get_state(session: MutableMapping[str, Any], case_id: str) -> InteractionState:
    store = session.setdefault(KEY_INTERACTIONS, {})
    if case_id not in store:
        store[case_id] = InteractionState(case_id=case_id)
    return store[case_id]


def reset(session: MutableMapping[str, Any], case_id: str) -> None:
    session.get(KEY_INTERACTIONS, {}).pop(case_id, None)


def open_interview(session: MutableMapping[str, Any], case_id: str, character_id: str) -> None:
    session[STATE_CHARACTER] = character_id
    nav.go_to(session, "interview", case_id)


def _flash_result(result: InteractionResult) -> Dict[str, Any]:
    return {"kind": "result", "action": result.kind, "character_id": result.character_id, "topic_id": result.topic_id,
            "prompt": result.prompt, "lines": result.lines, "trust_delta": result.trust_delta,
            "reaction": result.reaction, "evidence_id": result.evidence_id, "finding_id": result.finding_id,
            "statements": [s["statement_id"] for s in result.new_statements],
            "contradictions": [c["contradiction_id"] for c in result.new_contradictions],
            "new_evidence": result.new_evidence, "new_scenes": result.new_scenes}


def _run(session, data, case_id, action) -> Optional[InteractionResult]:
    sysm = systems(data, case_id)
    investigation = inv_session.get_state(session, case_id)
    if sysm is None or investigation is None:
        session[KEY_FLASH] = {"kind": "error", "message": "Open the investigation for this case first."}
        return None
    try:
        result = action(sysm, investigation, get_state(session, case_id))
    except ScenarioError as exc:
        session[KEY_FLASH] = {"kind": "error", "message": str(exc), "error_type": type(exc).__name__}
        return None
    session[KEY_FLASH] = _flash_result(result)
    return result


def talk(session: MutableMapping[str, Any], data: GameData, case_id: str, character_id: str, topic_id: str,
         expected_seq: Optional[int]) -> Optional[InteractionResult]:
    return _run(session, data, case_id,
                lambda s, inv, ist: s[0].ask(inv, ist, character_id, topic_id, expected_seq=expected_seq))


def examine(session: MutableMapping[str, Any], data: GameData, case_id: str, evidence_id: str, finding_id: str,
            expected_seq: Optional[int]) -> Optional[InteractionResult]:
    return _run(session, data, case_id,
                lambda s, inv, ist: s[1].examine(inv, ist, evidence_id, finding_id, expected_seq=expected_seq))


def pop_flash(session: MutableMapping[str, Any]) -> Optional[Dict[str, Any]]:
    return session.pop(KEY_FLASH, None)


def network_overlay(session: MutableMapping[str, Any], data: GameData, case_id: str) -> Dict[str, Any]:
    """Examination progress + contradictions for the Evidence Network (discovered evidence only)."""
    sysm = systems(data, case_id)
    investigation = inv_session.get_state(session, case_id)
    if sysm is None or investigation is None:
        return {}
    ist = get_state(session, case_id)
    catalog = sysm[1].catalog.entries
    examined = {ev: (len(ist.findings.get(ev, [])), len(catalog[ev].findings) if ev in catalog else 0)
                for ev in investigation.unlocked_evidence}
    return {"examined": examined, "contradictions": list(ist.contradictions)}
