"""
Interaction state — conversations and evidence examination for one case.

Kept separate from InvestigationState so the branching engine stays
unchanged. JSON-compatible; lives in st.session_state during play.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class InteractionState:
    case_id: str
    seq: int = 0                                                  # increments once per processed action
    asked: Dict[str, List[str]] = field(default_factory=dict)       # character_id -> topic ids, in order
    trust_delta: Dict[str, int] = field(default_factory=dict)       # character_id -> change from conversations
    reactions: Dict[str, str] = field(default_factory=dict)         # character_id -> latest reaction
    transcript: List[Dict[str, Any]] = field(default_factory=list)  # every exchange, in order
    statements: List[Dict[str, Any]] = field(default_factory=list)  # recorded statements
    contradictions: List[Dict[str, Any]] = field(default_factory=list)
    findings: Dict[str, List[str]] = field(default_factory=dict)    # evidence_id -> finding ids, in order
    log: List[Dict[str, Any]] = field(default_factory=list)         # discoveries made through interactions
    # Phase 5 — Digital Analysis Lab
    challenges_solved: List[str] = field(default_factory=list)                   # challenge ids, in order
    challenge_attempts: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)  # challenge id -> attempts

    # --- queries ------------------------------------------------------------------
    def asked_topics(self) -> List[str]:
        return [t for topics in self.asked.values() for t in topics]

    def statement_ids(self) -> List[str]:
        return [s["statement_id"] for s in self.statements]

    def contradiction_ids(self) -> List[str]:
        return [c["contradiction_id"] for c in self.contradictions]

    def finding_ids(self) -> List[str]:
        return [f for items in self.findings.values() for f in items]

    def contradictions_for(self, character_id: str) -> List[Dict[str, Any]]:
        return [c for c in self.contradictions if c.get("character_id") == character_id]

    def transcript_for(self, character_id: str) -> List[Dict[str, Any]]:
        return [t for t in self.transcript if t.get("character_id") == character_id]

    # --- serialisation -------------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "InteractionState":
        known = set(cls.__dataclass_fields__)  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in known})
