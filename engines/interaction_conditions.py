"""
Conditions for conversations and examinations.

Everything from engines/conditions.py works (flag, visited, decision,
objective, evidence, scene_unlocked, counter, visited_count, always,
all/any/not), plus interaction leaves:

    {"asked": "topic_id"}                    topic has been asked
    {"statement": "statement_id"}            statement recorded
    {"finding": "finding_id"}                examination finding revealed
    {"examined": "evidence_id"}              at least one finding on that evidence
    {"contradiction": "contradiction_id"}    contradiction detected
    {"contradictions": {"gte": 2, "character": "char_id"}}   count (character optional)
    {"trust": {"gte": 50, "character": "char_id"}}           trust (defaults to the current character)
    {"challenge": "challenge_id"}            Analysis Lab challenge solved (Phase 5)
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Mapping, Optional, Set

from engines import conditions as base
from engines.interaction_state import InteractionState
from engines.investigation_state import InvestigationState

INTERACTION_LEAVES = ("asked", "statement", "finding", "examined", "contradiction", "challenge")
COUNT_LEAVES = ("contradictions", "trust")

TrustLookup = Callable[[str], int]


def _compare(value: int, spec: Mapping[str, Any]) -> bool:
    return base._compare(value, spec)  # same comparator semantics as scenario conditions


def evaluate(condition: Optional[Mapping[str, Any]], inv: InvestigationState, ist: InteractionState,
             character_id: Optional[str] = None, trust_of: Optional[TrustLookup] = None) -> bool:
    if not condition:
        return True
    if "all" in condition:
        return all(evaluate(c, inv, ist, character_id, trust_of) for c in condition["all"])
    if "any" in condition:
        return any(evaluate(c, inv, ist, character_id, trust_of) for c in condition["any"])
    if "not" in condition:
        return not evaluate(condition["not"], inv, ist, character_id, trust_of)
    if "asked" in condition:
        return condition["asked"] in ist.asked_topics()
    if "statement" in condition:
        return condition["statement"] in ist.statement_ids()
    if "finding" in condition:
        return condition["finding"] in ist.finding_ids()
    if "examined" in condition:
        return bool(ist.findings.get(condition["examined"]))
    if "contradiction" in condition:
        return condition["contradiction"] in ist.contradiction_ids()
    if "challenge" in condition:
        return condition["challenge"] in ist.challenges_solved
    if "contradictions" in condition:
        spec = condition["contradictions"]
        who = spec.get("character")
        count = len(ist.contradictions_for(who)) if who else len(ist.contradictions)
        return _compare(count, spec)
    if "trust" in condition:
        spec = condition["trust"]
        who = spec.get("character", character_id)
        if not who or trust_of is None:
            raise base.ConditionError("trust condition needs a character")
        return _compare(trust_of(who), spec)
    return base.evaluate(condition, inv)


def validate(condition: Any, known: Dict[str, Set[str]], where: str) -> List[str]:
    """`known` adds asked/statement/finding/examined/contradiction/character to the scenario kinds."""
    if condition in (None, {}):
        return []
    if not isinstance(condition, Mapping):
        return [f"{where}: condition must be an object"]
    keys = set(condition)
    if keys & {"all", "any", "not"}:
        if len(keys) != 1:
            return [f"{where}: combinator must be the only key"]
        if "not" in condition:
            return validate(condition["not"], known, where)
        items = condition.get("all", condition.get("any"))
        if not isinstance(items, list) or not items:
            return [f"{where}: 'all'/'any' needs a non-empty list"]
        return [e for item in items for e in validate(item, known, where)]
    for kind in INTERACTION_LEAVES:
        if kind in condition:
            ref = condition[kind]
            return [] if ref in known.get(kind, set()) else [f"{where}: unknown {kind} '{ref}'"]
    for kind in COUNT_LEAVES:
        if kind in condition:
            spec = condition[kind]
            errors = []
            if not isinstance(spec, Mapping) or not any(k in spec for k in base.COMPARATORS):
                errors.append(f"{where}: '{kind}' needs one of {base.COMPARATORS}")
            elif spec.get("character") and spec["character"] not in known.get("character", set()):
                errors.append(f"{where}: unknown character '{spec['character']}'")
            return errors
    return base.validate(condition, known, where)
