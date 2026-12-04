"""
Culprit Reveal session state (Phase 9).

    session["culprit_reveal"][case_id] = {"run_id": <InvestigationState.started_at>,
                                          "stage": "playing" | "declassified",
                                          "nonce": <int, bumped by Replay>}

Availability (Phase 9.2): the reveal is offered after ANY completed ending of a case — success,
partial, failure, wrong accusation, cold case or a preliminary report from an older save — and
never during an active investigation. Grade, score and accusation accuracy play no part.

Stages (all deliberate player actions — nothing opens or plays by itself):
    hidden        the ending screen shows the REVEAL THE CULPRIT button
    playing       the cinematic panel is open; the culprit's name is not shown yet
    declassified  the identity card is shown under the player

Every action re-checks that the current run is closed and matches the run the button was
drawn for, so a stale click or a replayed (now active) case can never open the reveal.
Nothing here touches the ending, scores, grades, XP, achievements, saves or case history.

No Streamlit import.
"""

from __future__ import annotations

from typing import Any, Dict, MutableMapping, Optional, Tuple

import config
from engines import evaluation_session as es
from engines import investigation_session as inv_session
from engines.data_loader import GameData
from engines.reveal_engine import RevealCatalog, RevealConfigError

KEY = "culprit_reveal"
STAGES = ("playing", "declassified")
_CATALOG: Dict[str, Optional[RevealCatalog]] = {}


def catalog() -> Optional[RevealCatalog]:
    """The reveal catalog, loaded once per process. None if the configuration is unusable."""
    if "default" not in _CATALOG:
        try:
            _CATALOG["default"] = RevealCatalog.load()
        except RevealConfigError:
            _CATALOG["default"] = None
    return _CATALOG["default"]


def set_catalog(value: Optional[RevealCatalog]) -> None:
    """Tests and QA tools point the game at another catalog / video folder."""
    _CATALOG["default"] = value


def reset_catalog() -> None:
    _CATALOG.pop("default", None)


def enabled() -> bool:
    return bool(config.FEATURES.get("enable_culprit_reveal", True))


def _store(session: MutableMapping[str, Any]) -> Dict[str, Any]:
    store = session.get(KEY)
    if not isinstance(store, dict):
        store = {}
        session[KEY] = store
    return store


def available_run(session: MutableMapping[str, Any], data: GameData, case_id: str) -> Optional[str]:
    """The run id of the current investigation if it has reached a terminal ending and the case has a reveal."""
    if not enabled():
        return None
    cat = catalog()
    state = inv_session.get_state(session, case_id)
    if cat is None or state is None or not state.is_complete or not state.ending_id or case_id not in cat.videos:
        return None
    return state.started_at


def eligible_report(session: MutableMapping[str, Any], data: GameData, case_id: str):
    """The stored evaluation of the current closed run when the reveal is available (any ending); else None.
    The evaluation is display context only — it is read, never changed."""
    run_id = available_run(session, data, case_id)
    if run_id is None:
        return None
    report = es.report_for(session, data, case_id)
    if report is None or report.run_id != run_id:
        return None
    return report if catalog().is_eligible(report) else None


def stage(session: MutableMapping[str, Any], data: GameData, case_id: str) -> Tuple[Optional[str], int]:
    """(stage or None, nonce). Entries from an earlier run or an ineligible run are discarded."""
    entry = _store(session).get(case_id)
    if not isinstance(entry, dict):
        return None, 0
    run_id = available_run(session, data, case_id)
    if run_id is None or entry.get("run_id") != run_id or entry.get("stage") not in STAGES:
        _store(session).pop(case_id, None)
        return None, 0
    return entry["stage"], int(entry.get("nonce", 0))


def open_reveal(session: MutableMapping[str, Any], data: GameData, case_id: str, run_id: str) -> bool:
    if available_run(session, data, case_id) != run_id or run_id is None:
        return False
    current = _store(session).get(case_id)
    nonce = int(current.get("nonce", 0)) + 1 if isinstance(current, dict) and current.get("run_id") == run_id else 0
    _store(session)[case_id] = {"run_id": run_id, "stage": "playing", "nonce": nonce}
    return True


def declassify(session: MutableMapping[str, Any], data: GameData, case_id: str, run_id: str) -> bool:
    current, _ = stage(session, data, case_id)
    if current is None or _store(session)[case_id].get("run_id") != run_id:
        return False
    _store(session)[case_id]["stage"] = "declassified"
    return True


def replay(session: MutableMapping[str, Any], data: GameData, case_id: str, run_id: str) -> bool:
    """Re-mount the player so the cinematic starts again from the beginning (identity stays declassified)."""
    current, nonce = stage(session, data, case_id)
    if current is None or _store(session)[case_id].get("run_id") != run_id:
        return False
    _store(session)[case_id]["nonce"] = nonce + 1
    return True


def close(session: MutableMapping[str, Any], case_id: str) -> None:
    _store(session).pop(case_id, None)
