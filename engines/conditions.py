"""
Condition language for the scenario engine.

Conditions are plain JSON objects — no eval, no expressions in strings —
so scenario files stay data and can be validated statically.

Leaf conditions
    {"flag": "phishing_confirmed"}           flag is set
    {"visited": "server_logs"}               scene has been visited
    {"decision": "ch_reassure_lena"}         choice has been taken
    {"objective": "obj_access"}              objective completed
    {"evidence": "ev_005_vpn_capture"}       evidence unlocked
    {"scene_unlocked": "dormant_account"}    scene unlocked
    {"counter": "leads", "gte": 3}           counter compare: gte / lte / eq / gt / lt
    {"visited_count": {"gte": 4}}            number of distinct scenes visited
    {"always": true}                         constant (true/false)

Combinators
    {"all": [cond, ...]}   {"any": [cond, ...]}   {"not": cond}

An empty / missing condition is always true.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Set

from engines.investigation_state import InvestigationState

LEAF_KEYS = ("flag", "visited", "decision", "objective", "evidence", "scene_unlocked")
COMPARATORS = ("gte", "lte", "eq", "gt", "lt")
COMBINATORS = ("all", "any", "not")


class ConditionError(ValueError):
    """Raised for malformed condition objects."""


def _compare(value: int, spec: Mapping[str, Any]) -> bool:
    ops = {"gte": value >= spec.get("gte", value), "lte": value <= spec.get("lte", value),
           "eq": value == spec.get("eq", value), "gt": value > spec.get("gt", value - 1),
           "lt": value < spec.get("lt", value + 1)}
    return all(ops[k] for k in COMPARATORS if k in spec)


def evaluate(condition: Optional[Mapping[str, Any]], state: InvestigationState) -> bool:
    """Evaluate a condition against investigation state."""
    if not condition:
        return True
    if not isinstance(condition, Mapping):
        raise ConditionError(f"Condition must be an object, got {type(condition).__name__}")
    if "all" in condition:
        return all(evaluate(c, state) for c in condition["all"])
    if "any" in condition:
        return any(evaluate(c, state) for c in condition["any"])
    if "not" in condition:
        return not evaluate(condition["not"], state)
    if "always" in condition:
        return bool(condition["always"])
    if "flag" in condition:
        return condition["flag"] in state.flags
    if "visited" in condition:
        return condition["visited"] in state.visited
    if "decision" in condition:
        return condition["decision"] in state.decision_ids()
    if "objective" in condition:
        return condition["objective"] in state.completed_objectives
    if "evidence" in condition:
        return condition["evidence"] in state.unlocked_evidence
    if "scene_unlocked" in condition:
        return condition["scene_unlocked"] in state.unlocked_scenes
    if "counter" in condition:
        return _compare(int(state.counters.get(condition["counter"], 0)), condition)
    if "visited_count" in condition:
        return _compare(len(state.visited), condition["visited_count"])
    raise ConditionError(f"Unknown condition: {dict(condition)}")


def validate(condition: Any, known: Dict[str, Set[str]], where: str) -> List[str]:
    """
    Static check of a condition. `known` maps leaf kinds (flag, visited,
    decision, objective, evidence, scene_unlocked, counter) to valid ids.
    Flags and counters are checked against those set anywhere in the scenario.
    """
    errors: List[str] = []
    if condition in (None, {}):
        return errors
    if not isinstance(condition, Mapping):
        return [f"{where}: condition must be an object"]
    keys = set(condition)
    if keys & set(COMBINATORS):
        if len(keys) != 1:
            return [f"{where}: combinator must be the only key, got {sorted(keys)}"]
        if "not" in condition:
            return validate(condition["not"], known, where)
        items = condition.get("all", condition.get("any"))
        if not isinstance(items, list) or not items:
            return [f"{where}: 'all'/'any' needs a non-empty list"]
        for item in items:
            errors += validate(item, known, where)
        return errors
    if "always" in condition:
        return errors
    for kind in LEAF_KEYS:
        if kind in condition:
            ref = condition[kind]
            if not isinstance(ref, str):
                errors.append(f"{where}: '{kind}' must be a string")
            elif ref not in known.get(kind, set()):
                errors.append(f"{where}: unknown {kind} '{ref}'")
            return errors
    if "counter" in condition:
        if condition["counter"] not in known.get("counter", set()):
            errors.append(f"{where}: unknown counter '{condition['counter']}'")
        if not any(k in condition for k in COMPARATORS):
            errors.append(f"{where}: counter condition needs one of {COMPARATORS}")
        return errors
    if "visited_count" in condition:
        spec = condition["visited_count"]
        if not isinstance(spec, Mapping) or not any(k in spec for k in COMPARATORS):
            errors.append(f"{where}: visited_count needs one of {COMPARATORS}")
        return errors
    return [f"{where}: unknown condition {sorted(keys)}"]
