"""
Dialogue engine — JSON-driven character conversations.

A case's interaction file (data/interactions/<case_id>.json) defines, per
character: when they can be interviewed, trust modifiers, conditional
greetings, revealed profile facts, status labels, relationships and topics.
A topic is a question with a response; variants pick a different response
(and different consequences) when their condition holds. Topics can record
statements, change trust, set a reaction and produce *external effects*
(evidence, scene unlocks, lead flags) that are applied to the investigation
through ScenarioEngine.apply_external().

Contradictions are declared once per case and detected automatically when
their condition becomes true (e.g. a statement plus an examination finding).

Pure Python: no Streamlit. All state lives in InteractionState and
InvestigationState and is passed in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

from engines import interaction_conditions as icond
from engines.interaction_state import InteractionState
from engines.investigation_state import InvestigationState
from engines.scenario_engine import ScenarioEngine, ScenarioError

TOPIC_KINDS = ("question", "follow_up", "evidence", "confront")
RELATIONSHIP_BANDS = ((80, "Trusted"), (60, "Cooperative"), (40, "Neutral"), (20, "Guarded"), (0, "Hostile"))


class InteractionError(ScenarioError):
    """Base class for conversation / examination errors."""


class StaleInteractionError(InteractionError):
    """The action was made against an older interaction state (e.g. a double click)."""


class UnavailableError(InteractionError):
    """Character, topic or finding is not available right now."""


# ===========================================================================
# Model
# ===========================================================================
@dataclass(frozen=True)
class Outcome:
    """What a topic (or one of its variants) says and does."""
    lines: Tuple[str, ...]
    trust: int = 0
    reaction: str = ""
    statements: Tuple[Mapping[str, Any], ...] = ()
    effects: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], fallback: Optional["Outcome"] = None) -> "Outcome":
        fb = fallback or Outcome(lines=())
        response = data.get("response")
        lines = tuple([response] if isinstance(response, str) else response) if response is not None else fb.lines
        return cls(lines=lines, trust=int(data.get("trust", fb.trust if fallback else 0)),
                   reaction=str(data.get("reaction", fb.reaction)),
                   statements=tuple(data.get("statements", fb.statements if fallback else ())),
                   effects=dict(data.get("effects", fb.effects if fallback else {})))


@dataclass(frozen=True)
class Topic:
    topic_id: str
    prompt: str
    kind: str
    requires: Optional[Mapping[str, Any]]
    once: bool
    show_when_locked: bool
    locked_hint: str
    outcome: Outcome
    variants: Tuple[Tuple[Mapping[str, Any], Outcome], ...]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Topic":
        outcome = Outcome.from_dict(data)
        variants = tuple((v.get("if") or {}, Outcome.from_dict(v, fallback=outcome)) for v in data.get("variants", []))
        return cls(topic_id=str(data.get("topic_id", "")), prompt=str(data.get("prompt", "")),
                   kind=str(data.get("kind", "question")), requires=data.get("requires"),
                   once=bool(data.get("once", True)), show_when_locked=bool(data.get("show_when_locked", False)),
                   locked_hint=str(data.get("locked_hint", "")), outcome=outcome, variants=variants)


@dataclass(frozen=True)
class CharacterScript:
    character_id: str
    available_when: Optional[Mapping[str, Any]]
    unavailable_hint: str
    closed_when: Optional[Mapping[str, Any]]
    closed_line: str
    trust_base: Optional[int]
    trust_modifiers: Tuple[Mapping[str, Any], ...]
    greetings: Tuple[Mapping[str, Any], ...]
    facts: Tuple[Mapping[str, Any], ...]
    status_labels: Tuple[Mapping[str, Any], ...]
    topics: Tuple[Topic, ...]

    @classmethod
    def from_dict(cls, character_id: str, data: Mapping[str, Any]) -> "CharacterScript":
        return cls(character_id=character_id, available_when=data.get("available_when"),
                   unavailable_hint=str(data.get("unavailable_hint", "Not reachable yet.")),
                   closed_when=data.get("closed_when"), closed_line=str(data.get("closed_line", "")),
                   trust_base=data.get("trust_base"), trust_modifiers=tuple(data.get("trust_modifiers", [])),
                   greetings=tuple(data.get("greetings", [])), facts=tuple(data.get("facts", [])),
                   status_labels=tuple(data.get("status_labels", [])),
                   topics=tuple(Topic.from_dict(t) for t in data.get("topics", [])))

    def topic(self, topic_id: str) -> Optional[Topic]:
        return next((t for t in self.topics if t.topic_id == topic_id), None)


@dataclass(frozen=True)
class CaseInteractions:
    case_id: str
    characters: Dict[str, CharacterScript]
    order: Tuple[str, ...]
    contradictions: Tuple[Mapping[str, Any], ...]
    relationships: Tuple[Mapping[str, Any], ...]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CaseInteractions":
        chars = {cid: CharacterScript.from_dict(cid, c) for cid, c in dict(data.get("characters", {})).items()}
        return cls(case_id=str(data.get("case_id", "")), characters=chars, order=tuple(chars),
                   contradictions=tuple(data.get("contradictions", [])),
                   relationships=tuple(data.get("relationships", [])))

    @classmethod
    def empty(cls, case_id: str) -> "CaseInteractions":
        return cls(case_id=case_id, characters={}, order=(), contradictions=(), relationships=())


@dataclass(frozen=True)
class TopicView:
    topic: Topic
    visible: bool
    available: bool
    reason: str = ""


@dataclass
class InteractionResult:
    """Outcome of one processed action (question or examination)."""
    kind: str                         # conversation | examination
    character_id: Optional[str] = None
    topic_id: Optional[str] = None
    prompt: str = ""
    lines: List[str] = field(default_factory=list)
    trust_delta: int = 0
    reaction: str = ""
    new_statements: List[Dict[str, Any]] = field(default_factory=list)
    new_contradictions: List[Dict[str, Any]] = field(default_factory=list)
    new_evidence: List[str] = field(default_factory=list)
    new_scenes: List[str] = field(default_factory=list)
    evidence_id: Optional[str] = None
    finding_id: Optional[str] = None


# ===========================================================================
# Engine
# ===========================================================================
class DialogueEngine:
    def __init__(self, interactions: CaseInteractions, scenario_engine: ScenarioEngine,
                 roster: Mapping[str, Mapping[str, Any]]):
        self.interactions = interactions
        self.scenario_engine = scenario_engine
        self.roster = roster

    # --- trust & profile -------------------------------------------------------------
    def base_trust(self, character_id: str) -> int:
        script = self.interactions.characters.get(character_id)
        if script and script.trust_base is not None:
            return int(script.trust_base)
        return int(self.roster.get(character_id, {}).get("trust_level", 50))

    def trust(self, inv: InvestigationState, ist: InteractionState, character_id: str) -> int:
        value = self.base_trust(character_id)
        script = self.interactions.characters.get(character_id)
        for mod in (script.trust_modifiers if script else ()):
            if icond.evaluate(mod.get("if"), inv, ist, character_id, None):
                value += int(mod.get("delta", 0))
        value += int(ist.trust_delta.get(character_id, 0))
        return max(0, min(100, value))

    @staticmethod
    def relationship(trust: int) -> str:
        return next(label for floor, label in RELATIONSHIP_BANDS if trust >= floor)

    def _ctx(self, inv: InvestigationState, ist: InteractionState):
        return lambda cid: self.trust(inv, ist, cid)

    def _eval(self, cond, inv, ist, character_id=None) -> bool:
        return icond.evaluate(cond, inv, ist, character_id, self._ctx(inv, ist))

    def is_available(self, inv: InvestigationState, ist: InteractionState, character_id: str) -> bool:
        script = self.interactions.characters.get(character_id)
        return bool(script) and self._eval(script.available_when, inv, ist, character_id)

    def is_closed(self, inv: InvestigationState, ist: InteractionState, character_id: str) -> bool:
        script = self.interactions.characters.get(character_id)
        return bool(script and script.closed_when) and self._eval(script.closed_when, inv, ist, character_id)

    def greeting(self, inv: InvestigationState, ist: InteractionState, character_id: str) -> str:
        script = self.interactions.characters[character_id]
        if self.is_closed(inv, ist, character_id) and script.closed_line:
            return script.closed_line
        for g in script.greetings:
            if self._eval(g.get("if"), inv, ist, character_id):
                return str(g.get("text", ""))
        return ""

    def profile(self, inv: InvestigationState, ist: InteractionState, character_id: str) -> Dict[str, Any]:
        """Everything the UI shows about a character at this point of the investigation."""
        roster = dict(self.roster.get(character_id, {}))
        script = self.interactions.characters.get(character_id)
        trust = self.trust(inv, ist, character_id)
        status = next((s.get("label") for s in (script.status_labels if script else ())
                       if self._eval(s.get("if"), inv, ist, character_id)), None)
        facts = [f for f in (script.facts if script else ()) if self._eval(f.get("if"), inv, ist, character_id)]
        hidden_facts = len(script.facts) - len(facts) if script else 0
        relationships = [r for r in self.interactions.relationships
                         if character_id in (r.get("from"), r.get("to")) and self._eval(r.get("if"), inv, ist, character_id)]
        return {
            "character_id": character_id, "name": roster.get("name", character_id), "title": roster.get("title", ""),
            "role": roster.get("role", ""), "portrait_asset": roster.get("portrait_asset"),
            "accent_color": roster.get("accent_color", "#18C8D9"), "bio": roster.get("bio", ""),
            "trust": trust, "relationship": self.relationship(trust), "reaction": ist.reactions.get(character_id, ""),
            "status": status or roster.get("role", "").title(), "facts": facts, "hidden_facts": hidden_facts,
            "relationships": relationships, "available": self.is_available(inv, ist, character_id),
            "closed": self.is_closed(inv, ist, character_id),
            "unavailable_hint": script.unavailable_hint if script else "",
            "statements": [s for s in ist.statements if s.get("character_id") == character_id],
            "contradictions": ist.contradictions_for(character_id),
            "exchanges": len(ist.transcript_for(character_id)), "scripted": script is not None,
        }

    def contacts(self, inv: InvestigationState, ist: InteractionState) -> List[Dict[str, Any]]:
        return [self.profile(inv, ist, cid) for cid in self.interactions.order]

    # --- topics ----------------------------------------------------------------------
    def topic_views(self, inv: InvestigationState, ist: InteractionState, character_id: str) -> List[TopicView]:
        script = self.interactions.characters.get(character_id)
        if not script or not self.is_available(inv, ist, character_id) or self.is_closed(inv, ist, character_id):
            return []
        asked = ist.asked.get(character_id, [])
        views = []
        for topic in script.topics:
            if topic.once and topic.topic_id in asked:
                views.append(TopicView(topic, visible=False, available=False, reason="Already asked"))
            elif not self._eval(topic.requires, inv, ist, character_id):
                # Evidence-based lines stay invisible until earned, so locked topics never leak evidence.
                show = topic.show_when_locked and topic.kind in ("question", "follow_up")
                views.append(TopicView(topic, visible=show, available=False, reason=topic.locked_hint or "Not yet"))
            else:
                views.append(TopicView(topic, visible=True, available=True))
        return views

    def hidden_topic_count(self, inv: InvestigationState, ist: InteractionState, character_id: str) -> int:
        return sum(1 for v in self.topic_views(inv, ist, character_id) if not v.visible and v.reason != "Already asked")

    def _outcome(self, topic: Topic, inv, ist, character_id) -> Outcome:
        for cond, outcome in topic.variants:
            if self._eval(cond, inv, ist, character_id):
                return outcome
        return topic.outcome

    # --- the conversation action -------------------------------------------------------
    def ask(self, inv: InvestigationState, ist: InteractionState, character_id: str, topic_id: str,
            expected_seq: Optional[int] = None) -> InteractionResult:
        if expected_seq is not None and expected_seq != ist.seq:
            raise StaleInteractionError(f"Question for action {expected_seq} ignored; conversation is at {ist.seq}")
        script = self.interactions.characters.get(character_id)
        if script is None:
            raise UnavailableError(f"No conversation is defined for '{character_id}'")
        if not self.is_available(inv, ist, character_id):
            raise UnavailableError(f"{character_id} cannot be interviewed yet")
        if self.is_closed(inv, ist, character_id):
            raise UnavailableError(f"{character_id} has ended the conversation")
        view = next((v for v in self.topic_views(inv, ist, character_id) if v.topic.topic_id == topic_id), None)
        if view is None:
            raise UnavailableError(f"Topic '{topic_id}' does not belong to {character_id}")
        if not view.available:
            raise UnavailableError(f"Topic '{topic_id}' is not available: {view.reason}")

        topic = view.topic
        outcome = self._outcome(topic, inv, ist, character_id)
        result = InteractionResult(kind="conversation", character_id=character_id, topic_id=topic_id,
                                   prompt=topic.prompt, lines=list(outcome.lines), trust_delta=outcome.trust,
                                   reaction=outcome.reaction)
        ist.asked.setdefault(character_id, []).append(topic_id)
        if outcome.trust:
            ist.trust_delta[character_id] = int(ist.trust_delta.get(character_id, 0)) + outcome.trust
        if outcome.reaction:
            ist.reactions[character_id] = outcome.reaction
        for st in outcome.statements:
            if st["statement_id"] not in ist.statement_ids():
                record = {"statement_id": st["statement_id"], "character_id": character_id, "text": st.get("text", ""),
                          "important": bool(st.get("important", False)), "seq": ist.seq}
                ist.statements.append(record)
                result.new_statements.append(record)
        ist.transcript.append({"seq": ist.seq, "character_id": character_id, "topic_id": topic_id, "prompt": topic.prompt,
                               "lines": list(outcome.lines), "trust_delta": outcome.trust, "reaction": outcome.reaction,
                               "scenario_step": inv.step})
        self._apply_external(inv, ist, outcome.effects, f"conversation:{character_id}", result)
        result.new_contradictions = self.detect_contradictions(inv, ist)
        ist.seq += 1
        return result

    # --- shared helpers (also used by the examination engine) ----------------------------
    def _apply_external(self, inv, ist, effects, source, result: InteractionResult) -> None:
        if not effects:
            return
        transition = self.scenario_engine.apply_external(inv, effects, source)
        result.new_evidence, result.new_scenes = transition.new_evidence, transition.new_unlocked_scenes
        for ev in transition.new_evidence:
            ist.log.append({"seq": ist.seq, "type": "evidence", "evidence_id": ev, "source": source})
        for sc in transition.new_unlocked_scenes:
            ist.log.append({"seq": ist.seq, "type": "scene", "scene_id": sc, "source": source})

    def detect_contradictions(self, inv: InvestigationState, ist: InteractionState) -> List[Dict[str, Any]]:
        found = []
        for c in self.interactions.contradictions:
            if c["contradiction_id"] in ist.contradiction_ids():
                continue
            if self._eval(c.get("when"), inv, ist, c.get("character_id")):
                record = {k: c.get(k) for k in ("contradiction_id", "character_id", "title", "description",
                                                 "statement_id", "evidence_id", "severity")}
                record["seq"] = ist.seq
                ist.contradictions.append(record)
                found.append(record)
        return found
