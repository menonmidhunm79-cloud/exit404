"""
Evaluation session — evaluates a closed investigation exactly once per playthrough.

The result is stored in st.session_state["evaluations"][case_id] as a plain
dict (EvaluationResult.to_dict()). Rerenders, Library visits and any later
action reuse the stored result, so the score cannot drift or be applied twice:

  * finalize() computes the evaluation only if none is stored for this run
    (run = InvestigationState.started_at); otherwise it returns the stored one.
  * A stale request (expected_run that is not the current run) never computes.
  * A replay (restart) removes the stored evaluation; the new run gets its own.
  * Stored results from an older format are recomputed from the (unchanged)
    closed state; unreadable ones are discarded the same way.

No Streamlit import; never raises in normal use.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, MutableMapping, Optional

from engines import interaction_session as isess
from engines import investigation_session as inv_session
from engines.data_loader import GameData
from engines.scoring_engine import RESULT_VERSION, CaseContext, EvaluationError, EvaluationResult, evaluate, recommend

KEY = "evaluations"
KEY_STATS = "evaluation_stats"          # how many times each run was actually computed (diagnostics / tests)
_CTX: Dict[str, CaseContext] = {}


def context_for(data: GameData, case_id: str) -> Optional[CaseContext]:
    engine = inv_session.engine_for_case(data, case_id)
    if engine is None or case_id not in data.cases:
        return None
    key = f"{case_id}:{id(data)}:{id(engine)}"
    if key not in _CTX:
        _CTX[key] = CaseContext.from_game_data(data, case_id, engine)
    return _CTX[key]


def _store(session: MutableMapping[str, Any]) -> Dict[str, Any]:
    store = session.get(KEY)
    if not isinstance(store, dict):
        store = {}
        session[KEY] = store
    return store


def stored(session: MutableMapping[str, Any], case_id: str) -> Optional[EvaluationResult]:
    """The stored evaluation for the case's current run, if there is a valid one."""
    investigation = inv_session.get_state(session, case_id)
    raw = _store(session).get(case_id)
    if investigation is None or not isinstance(raw, dict):
        return None
    if raw.get("version") != RESULT_VERSION or raw.get("run_id") != investigation.started_at \
            or raw.get("ending_id") != investigation.ending_id:
        return None
    try:
        return EvaluationResult.from_dict(raw)
    except (KeyError, TypeError, ValueError):
        return None


def finalize(session: MutableMapping[str, Any], data: GameData, case_id: str,
             expected_run: Optional[str] = None) -> Optional[EvaluationResult]:
    investigation = inv_session.get_state(session, case_id)
    if investigation is None or not investigation.is_complete:
        return None
    existing = stored(session, case_id)
    if expected_run is not None and expected_run != investigation.started_at:
        return existing                              # stale request: never recompute
    if existing is not None:
        return existing
    ctx = context_for(data, case_id)
    if ctx is None:
        return None
    try:
        result = evaluate(ctx, investigation, isess.get_state(session, case_id))
    except EvaluationError:
        return None
    from engines import library_session              # recommendations are read-only extras
    result = replace(result, recommendations=tuple(recommend(result, library_session.library_for(data), case_id)))
    _store(session)[case_id] = result.to_dict()
    stats = session.setdefault(KEY_STATS, {})
    stats[f"{case_id}:{investigation.started_at}"] = stats.get(f"{case_id}:{investigation.started_at}", 0) + 1
    return result


def report_for(session: MutableMapping[str, Any], data: GameData, case_id: str) -> Optional[EvaluationResult]:
    """What the report screen calls on every render: the stored result, computed once if missing (old sessions)."""
    return stored(session, case_id) or finalize(session, data, case_id)
