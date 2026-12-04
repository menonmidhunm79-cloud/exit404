"""
Static validation for interaction scripts and examination catalogs.

Besides structure and references, it enforces the Phase 4 safety rule:
conversation / examination effects may only set flags and counters that
the scenario already knows, may only unlock scenes the scenario marks as
locked, and may never touch anything an ending condition reads. Endings
therefore depend on scene decisions exactly as before.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Set, Tuple

from engines import interaction_conditions as icond
from engines.dialogue_engine import TOPIC_KINDS
from engines.evidence_vault import IMPORTANCE_ORDER, VIEW_KINDS
from engines.scenario_engine import ScenarioEngine

import config


def condition_leaves(condition: Any) -> List[Tuple[str, Any]]:
    """Flatten a condition into (kind, reference) leaves."""
    if not isinstance(condition, Mapping) or not condition:
        return []
    for key in ("all", "any"):
        if key in condition:
            return [leaf for c in condition[key] for leaf in condition_leaves(c)]
    if "not" in condition:
        return condition_leaves(condition["not"])
    return [(k, v) for k, v in condition.items() if k not in ("gte", "lte", "gt", "lt", "eq")]


def ending_protected_keys(engine: ScenarioEngine) -> Dict[str, Set[str]]:
    protected: Dict[str, Set[str]] = {}
    for ending in engine.scenario.endings:
        for kind, ref in condition_leaves(ending.conditions):
            if isinstance(ref, str):
                protected.setdefault(kind, set()).add(ref)
    return protected


def scenario_known(engine: ScenarioEngine, evidence_ids: Iterable[str]) -> Dict[str, Set[str]]:
    scenes = engine.scenario.scenes.values()
    effects = [s.on_enter for s in scenes] + [c.effects for s in scenes for c in s.choices]
    conds = [s.unlock_when for s in scenes] + [c.conditions for s in scenes for c in s.choices] + \
            [l.condition for s in scenes for l in s.dialogue] + [e.conditions for e in engine.scenario.endings]
    referenced = [leaf for c in conds for leaf in condition_leaves(c)]
    return {
        "flag": {f for e in effects for f in e.set_flags} | {r for k, r in referenced if k == "flag"},
        "counter": {k for e in effects for k, _ in e.add_counters} | {r for k, r in referenced if k == "counter"},
        "visited": set(engine.scenario.scenes), "scene_unlocked": set(engine.scenario.scenes),
        "decision": {c.choice_id for s in scenes for c in s.choices},
        "objective": {o.objective_id for o in engine.scenario.objectives},
        "evidence": set(evidence_ids),
    }


def _check_effects(effects: Mapping[str, Any], where: str, engine: ScenarioEngine, known: Dict[str, Set[str]],
                   protected: Dict[str, Set[str]], evidence: Set[str]) -> List[str]:
    errors: List[str] = []
    allowed = set(ScenarioEngine.EXTERNAL_EFFECT_KEYS)
    for key in set(effects) - allowed:
        errors.append(f"{where}: effect '{key}' is not allowed outside scenes (allowed: {sorted(allowed)})")
    for flag in effects.get("set_flags", []):
        if flag not in known["flag"]:
            errors.append(f"{where}: sets flag '{flag}' that the scenario does not use")
        if flag in protected.get("flag", set()):
            errors.append(f"{where}: sets flag '{flag}', which an ending condition reads")
    for counter in dict(effects.get("add_counters", {})):
        if counter not in known["counter"]:
            errors.append(f"{where}: changes counter '{counter}' that the scenario does not use")
        if counter in protected.get("counter", set()):
            errors.append(f"{where}: changes counter '{counter}', which an ending condition reads")
    for scene_id in effects.get("unlock_scenes", []):
        scene = engine.scenario.scenes.get(scene_id)
        if scene is None or not scene.locked:
            errors.append(f"{where}: unlocks '{scene_id}', which is not a locked scene")
    for ev in effects.get("unlock_evidence", []):
        if ev not in evidence:
            errors.append(f"{where}: unlocks unknown evidence '{ev}'")
        if ev in protected.get("evidence", set()):
            errors.append(f"{where}: unlocks evidence '{ev}', which an ending condition reads")
    return errors


def validate_case(case_id: str, interactions: Mapping[str, Any] | None, examinations: Mapping[str, Any] | None,
                  engine: ScenarioEngine, case: Mapping[str, Any], evidence: Mapping[str, Mapping[str, Any]],
                  characters: Mapping[str, Any]) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    case_evidence = {e for e, ev in evidence.items() if ev.get("_case_id") == case_id}
    known = scenario_known(engine, case_evidence)
    protected = ending_protected_keys(engine)
    interactions = interactions or {}
    examinations = examinations or {}

    # Collect ids first so conditions can reference anything in either file.
    char_scripts = dict(interactions.get("characters", {}))
    topics = [(cid, t) for cid, c in char_scripts.items() for t in c.get("topics", [])]
    topic_ids = [t.get("topic_id") for _, t in topics]
    statement_owner: Dict[str, str] = {}
    for cid, t in topics:
        outcomes = [t] + list(t.get("variants", []))
        for o in outcomes:
            for st in o.get("statements", []):
                owner = statement_owner.setdefault(st.get("statement_id"), t.get("topic_id"))
                if owner != t.get("topic_id"):
                    errors.append(f"interactions '{case_id}': statement '{st.get('statement_id')}' used by two topics")
    exam_entries = dict(examinations.get("evidence", {}))
    finding_ids = [f.get("finding_id") for e in exam_entries.values() for f in e.get("findings", [])]
    contradiction_ids = [c.get("contradiction_id") for c in interactions.get("contradictions", [])]
    for label, ids in (("topic_id", topic_ids), ("finding_id", finding_ids), ("contradiction_id", contradiction_ids)):
        for dup in sorted({i for i in ids if ids.count(i) > 1}):
            errors.append(f"case '{case_id}': duplicate {label} '{dup}'")
    known_all = {**known, "asked": set(topic_ids), "statement": set(statement_owner), "finding": set(finding_ids),
                 "examined": set(exam_entries), "contradiction": set(contradiction_ids), "character": set(char_scripts)}

    def cond(c: Any, where: str) -> None:
        errors.extend(icond.validate(c, known_all, where))

    # --- interactions --------------------------------------------------------------------
    if interactions and interactions.get("case_id") != case_id:
        errors.append(f"interactions for '{case_id}': case_id mismatch")
    case_chars = set(case.get("characters", []))
    for cid, script in char_scripts.items():
        where = f"interactions '{case_id}' › {cid}"
        if cid not in characters:
            errors.append(f"{where}: unknown character")
        elif cid not in case_chars:
            errors.append(f"{where}: character is not part of the case")
        for key in ("available_when", "closed_when"):
            cond(script.get(key), f"{where} › {key}")
        for i, mod in enumerate(script.get("trust_modifiers", [])):
            cond(mod.get("if"), f"{where} › trust_modifiers[{i}]")
            if not isinstance(mod.get("delta"), int):
                errors.append(f"{where} › trust_modifiers[{i}]: 'delta' must be int")
        for group in ("greetings", "facts", "status_labels"):
            for i, item in enumerate(script.get(group, [])):
                cond(item.get("if"), f"{where} › {group}[{i}]")
        if not script.get("topics"):
            warnings.append(f"{where}: no topics")
        for t in script.get("topics", []):
            tw = f"{where} › topic '{t.get('topic_id')}'"
            if t.get("kind", "question") not in TOPIC_KINDS:
                errors.append(f"{tw}: kind must be one of {TOPIC_KINDS}")
            if not t.get("prompt") or not t.get("response"):
                errors.append(f"{tw}: needs 'prompt' and 'response'")
            cond(t.get("requires"), f"{tw} › requires")
            for j, outcome in enumerate([t] + list(t.get("variants", []))):
                ow = tw if j == 0 else f"{tw} › variant {j}"
                if j:
                    cond(outcome.get("if"), ow)
                if not isinstance(outcome.get("trust", 0), int):
                    errors.append(f"{ow}: 'trust' must be int")
                errors.extend(_check_effects(outcome.get("effects", {}), ow, engine, known, protected, case_evidence))
    for c in interactions.get("contradictions", []):
        where = f"interactions '{case_id}' › contradiction '{c.get('contradiction_id')}'"
        if c.get("character_id") not in char_scripts:
            errors.append(f"{where}: unknown character '{c.get('character_id')}'")
        if c.get("statement_id") not in statement_owner:
            errors.append(f"{where}: unknown statement '{c.get('statement_id')}'")
        if c.get("evidence_id") not in case_evidence:
            errors.append(f"{where}: unknown evidence '{c.get('evidence_id')}'")
        if not c.get("when"):
            errors.append(f"{where}: needs a 'when' condition")
        cond(c.get("when"), where)
    for i, r in enumerate(interactions.get("relationships", [])):
        where = f"interactions '{case_id}' › relationships[{i}]"
        for end in ("from", "to"):
            if r.get(end) not in characters:
                errors.append(f"{where}: unknown character '{r.get(end)}'")
        cond(r.get("if"), where)

    # --- examinations ----------------------------------------------------------------------
    if examinations and examinations.get("case_id") != case_id:
        errors.append(f"examinations for '{case_id}': case_id mismatch")
    for ev_id, entry in exam_entries.items():
        where = f"examinations '{case_id}' › {ev_id}"
        if ev_id not in case_evidence:
            errors.append(f"{where}: evidence is not part of the case")
        if entry.get("importance") and entry["importance"] not in IMPORTANCE_ORDER:
            errors.append(f"{where}: importance must be one of {list(IMPORTANCE_ORDER)}")
        view = entry.get("view", {})
        if view and view.get("kind") not in VIEW_KINDS:
            errors.append(f"{where}: view kind must be one of {VIEW_KINDS}")
        if view.get("kind") == "log" and view.get("dataset_file") and not (config.DATASETS_DIR / view["dataset_file"]).is_file():
            errors.append(f"{where}: dataset '{view['dataset_file']}' not found")
        for f in entry.get("findings", []):
            fw = f"{where} › finding '{f.get('finding_id')}'"
            if not f.get("action") or not f.get("text"):
                errors.append(f"{fw}: needs 'action' and 'text'")
            cond(f.get("requires"), f"{fw} › requires")
            if f.get("requires") and not f.get("locked_hint"):
                warnings.append(f"{fw}: locked finding without a 'locked_hint'")
            errors.extend(_check_effects(f.get("effects", {}), fw, engine, known, protected, case_evidence))
    return errors, warnings


def all_external_effects(interactions: Mapping[str, Any] | None, examinations: Mapping[str, Any] | None) -> List[Mapping[str, Any]]:
    """Every effect a case's conversations and examinations can apply."""
    effects: List[Mapping[str, Any]] = []
    for script in dict((interactions or {}).get("characters", {})).values():
        for topic in script.get("topics", []):
            for outcome in [topic] + list(topic.get("variants", [])):
                if outcome.get("effects"):
                    effects.append(outcome["effects"])
    for entry in dict((examinations or {}).get("evidence", {})).values():
        for finding in entry.get("findings", []):
            if finding.get("effects"):
                effects.append(finding["effects"])
    return effects


def explore_with_external_effects(engine: ScenarioEngine, effects: List[Mapping[str, Any]]):
    """
    Exhaustive exploration starting from a state where every interaction
    effect has already been applied — the most permissive state players can
    reach. Used to prove conversations/examinations never break endings.
    """
    from engines.scenario_engine import explore

    class _Boosted(ScenarioEngine):
        def start(self_inner):  # noqa: N805 - mirrors ScenarioEngine.start
            state = ScenarioEngine.start(self_inner)
            for i, eff in enumerate(effects):
                self_inner.apply_external(state, eff, f"verify:{i}")
            return state

    return explore(_Boosted(engine.scenario))
