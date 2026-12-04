"""
Investigation state — everything the engine knows about one playthrough.

A plain dataclass of JSON-compatible fields: it lives in st.session_state
during play and serialises with to_dict()/from_dict(), which is what the
future persistence phase will store.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

STATUS_IN_PROGRESS = "in_progress"
STATUS_COMPLETED = "completed"


def _now() -> str:
    # Phase 8: microsecond precision so two playthroughs started in the same second stay distinct runs
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@dataclass
class InvestigationState:
    case_id: str
    scenario_id: str
    current_scene: str
    status: str = STATUS_IN_PROGRESS
    step: int = 0                                     # increments once per processed decision
    visited: List[str] = field(default_factory=list)  # distinct scenes, first-visit order
    visit_counts: Dict[str, int] = field(default_factory=dict)
    decisions: List[Dict[str, Any]] = field(default_factory=list)
    unlocked_scenes: List[str] = field(default_factory=list)
    flags: List[str] = field(default_factory=list)
    counters: Dict[str, int] = field(default_factory=dict)
    completed_objectives: List[str] = field(default_factory=list)
    unlocked_evidence: List[str] = field(default_factory=list)
    history: List[Dict[str, Any]] = field(default_factory=list)
    ending_id: Optional[str] = None
    started_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    # --- queries ------------------------------------------------------------
    @property
    def is_complete(self) -> bool:
        return self.status == STATUS_COMPLETED

    def decision_ids(self) -> List[str]:
        return [d["choice_id"] for d in self.decisions]

    def path(self) -> List[str]:
        """Scenes in the order they were entered (including revisits)."""
        return [h["scene_id"] for h in self.history if h.get("type") == "enter"]

    # --- mutations (used by the engine only) ---------------------------------
    def log(self, event_type: str, **details: Any) -> None:
        self.history.append({"step": self.step, "type": event_type, **details})
        self.updated_at = _now()

    @staticmethod
    def _add_unique(items: List[str], value: str) -> bool:
        if value in items:
            return False
        items.append(value)
        return True

    def add_flag(self, flag: str) -> bool:
        return self._add_unique(self.flags, flag)

    def add_objective(self, objective_id: str) -> bool:
        return self._add_unique(self.completed_objectives, objective_id)

    def add_evidence(self, evidence_id: str) -> bool:
        return self._add_unique(self.unlocked_evidence, evidence_id)

    def add_unlocked_scene(self, scene_id: str) -> bool:
        return self._add_unique(self.unlocked_scenes, scene_id)

    # --- serialisation -------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "InvestigationState":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in known})
