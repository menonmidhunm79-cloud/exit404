"""
Lab session — connects the Analysis Lab to session state for the UI.

Lab progress (solved challenges, attempts) lives in the case's
InteractionState, so it is reset with the investigation and shares its
action sequence (stale / double clicks are rejected). Every function is
safe in a button callback: errors become a flash message.
"""

from __future__ import annotations

from typing import Any, Dict, MutableMapping, Optional

from engines import interaction_session as isess
from engines import investigation_session as inv_session
from engines.analysis_lab import AnalysisLab, LabConfig, LabResult
from engines.data_loader import GameData
from engines.scenario_engine import ScenarioError

KEY_FLASH = "lab_flash"
_CACHE: Dict[str, AnalysisLab] = {}


def lab_for_case(data: GameData, case_id: str) -> Optional[AnalysisLab]:
    sysm = isess.systems(data, case_id)
    if sysm is None:
        return None
    raw = data.analysis.get(case_id)
    key = f"{case_id}:{id(sysm[0])}:{id(raw)}"
    if key not in _CACHE:
        config = LabConfig.from_dict(raw) if raw else LabConfig.empty(case_id)
        _CACHE[key] = AnalysisLab(config, sysm[0], sysm[1])
    return _CACHE[key]


def submit(session: MutableMapping[str, Any], data: GameData, case_id: str, challenge_id: str, answer: Any,
           expected_seq: Optional[int]) -> Optional[LabResult]:
    lab = lab_for_case(data, case_id)
    investigation = inv_session.get_state(session, case_id)
    if lab is None or investigation is None:
        session[KEY_FLASH] = {"kind": "error", "message": "Open the investigation for this case first."}
        return None
    try:
        result = lab.submit(investigation, isess.get_state(session, case_id), challenge_id, answer, expected_seq)
    except ScenarioError as exc:
        session[KEY_FLASH] = {"kind": "error", "challenge_id": challenge_id, "message": str(exc), "error_type": type(exc).__name__}
        return None
    session[KEY_FLASH] = {"kind": "result", "challenge_id": challenge_id, "correct": result.correct,
                          "feedback": result.feedback, "explanation": result.explanation, "attempts": result.attempts,
                          "new_evidence": result.new_evidence, "new_scenes": result.new_scenes,
                          "revealed_findings": [list(f) for f in result.revealed_findings],
                          "contradictions": [c["contradiction_id"] for c in result.new_contradictions]}
    return result


def pop_flash(session: MutableMapping[str, Any]) -> Optional[Dict[str, Any]]:
    return session.pop(KEY_FLASH, None)
