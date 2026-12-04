"""
Validator — structural and cross-reference checks for game data.

Uses only the standard library (no jsonschema dependency). Schemas are
declared as {field: expected_type} maps so new fields are easy to add.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple, Type, Union

import config
from engines.data_loader import GameData
from engines.scenario_engine import Scenario, ScenarioEngine, ScenarioError, validate_definition

TypeSpec = Union[Type, Tuple[Type, ...]]

CASE_SCHEMA: Dict[str, TypeSpec] = {
    "schema_version": str, "case_id": str, "title": str, "status": str,
    "difficulty": str, "scenario_id": str, "synopsis": str, "briefing": dict,
    "characters": list, "evidence_ids": list, "solution": dict, "scoring": dict,
}
EVIDENCE_SCHEMA: Dict[str, TypeSpec] = {
    "evidence_id": str, "title": str, "type": str, "source": str,
    "unlocked_by_default": bool, "summary": str, "linked_characters": list, "clues": list,
}
SCENARIO_SCHEMA: Dict[str, TypeSpec] = {
    "schema_version": str, "scenario_id": str, "case_id": str, "title": str,
    "setting": dict, "entry_scene": str, "scenes": list,
}
SCENE_SCHEMA: Dict[str, TypeSpec] = {
    # 'unlocks_evidence' (schema 1.x) is optional since Phase 3; schema 2.x uses on_enter effects.
    "scene_id": str, "title": str, "narration": str, "dialogue": list, "choices": list,
}
CHARACTER_SCHEMA: Dict[str, TypeSpec] = {
    "character_id": str, "name": str, "role": str, "title": str,
    "bio": str, "traits": list, "appears_in": list, "trust_level": int,
}
HANDBOOK_SCHEMA: Dict[str, TypeSpec] = {
    "schema_version": str, "handbook_id": str, "title": str, "entries": list,
}
PLAYER_SCHEMA: Dict[str, TypeSpec] = {
    "schema_version": str, "player_id": str, "display_name": str, "callsign": str,
    "badge_number": str, "unit": str, "rank_id": str, "xp": int, "stats": dict, "achievements": list,
}
ACHIEVEMENT_SCHEMA: Dict[str, TypeSpec] = {
    "achievement_id": str, "title": str, "description": str, "icon": str, "unlocked": bool,
}


@dataclass
class ValidationReport:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    checked: Dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary_line(self) -> str:
        counts = ", ".join(f"{v} {k}" for k, v in self.checked.items())
        return f"{'PASS' if self.ok else 'FAIL'} — {counts}; {len(self.errors)} errors, {len(self.warnings)} warnings"


def _check_fields(record: Dict[str, Any], schema: Dict[str, TypeSpec], label: str,
                  report: ValidationReport) -> None:
    for key, expected in schema.items():
        if key not in record:
            report.errors.append(f"{label}: missing field '{key}'")
        elif not isinstance(record[key], expected) or (expected is int and isinstance(record[key], bool)):
            report.errors.append(f"{label}: field '{key}' should be {getattr(expected, '__name__', expected)}")


def _check_enum(value: Any, allowed: Tuple[str, ...], label: str, report: ValidationReport) -> None:
    if value not in allowed:
        report.errors.append(f"{label}: '{value}' is not one of {list(allowed)}")


def validate_game_data(data: GameData) -> ValidationReport:
    report = ValidationReport(errors=list(data.errors))
    report.checked = {
        "cases": len(data.cases), "evidence": len(data.evidence),
        "scenarios": len(data.scenarios), "characters": len(data.characters),
        "handbooks": len(data.handbooks), "player profiles": 1 if data.player else 0,
    }
    if not data.cases:
        report.errors.append("No cases found in data/cases/")

    # Characters
    for cid, char in data.characters.items():
        label = f"character '{cid}'"
        _check_fields(char, CHARACTER_SCHEMA, label, report)
        _check_enum(char.get("role"), config.CHARACTER_ROLES, label, report)
        trust = char.get("trust_level")
        if isinstance(trust, int) and not 0 <= trust <= 100:
            report.errors.append(f"{label}: trust_level must be 0–100")
        portrait = char.get("portrait_asset")
        if portrait and not (config.CHARACTER_ASSETS_DIR / portrait).is_file():
            report.warnings.append(f"{label}: portrait '{portrait}' not found")

    # Evidence
    for eid, ev in data.evidence.items():
        label = f"evidence '{eid}'"
        _check_fields(ev, EVIDENCE_SCHEMA, label, report)
        _check_enum(ev.get("type"), config.EVIDENCE_TYPES, label, report)
        for ref in ev.get("linked_characters", []):
            if ref not in data.characters:
                report.errors.append(f"{label}: unknown character '{ref}'")
        for clue in ev.get("clues", []):
            if not {"clue_id", "text", "is_critical"} <= set(clue):
                report.errors.append(f"{label}: clue missing clue_id/text/is_critical")
        dataset = ev.get("dataset_file")
        if dataset and not (config.DATASETS_DIR / dataset).is_file():
            report.errors.append(f"{label}: dataset file '{dataset}' not found")
        asset = ev.get("asset_file")
        if asset and not (config.EVIDENCE_ASSETS_DIR / asset).is_file():
            report.warnings.append(f"{label}: asset '{asset}' not found")

    # Scenarios
    for sid, scen in data.scenarios.items():
        label = f"scenario '{sid}'"
        _check_fields(scen, SCENARIO_SCHEMA, label, report)
        scene_ids = {s.get("scene_id") for s in scen.get("scenes", []) if isinstance(s, dict)}
        if scen.get("entry_scene") not in scene_ids:
            report.errors.append(f"{label}: entry_scene '{scen.get('entry_scene')}' not defined")
        if scen.get("case_id") not in data.cases:
            report.errors.append(f"{label}: unknown case '{scen.get('case_id')}'")
        for scene in scen.get("scenes", []):
            slabel = f"{label} › scene '{scene.get('scene_id')}'"
            _check_fields(scene, SCENE_SCHEMA, slabel, report)
            speaker = scene.get("speaker_id")
            if speaker and speaker not in data.characters:
                report.errors.append(f"{slabel}: unknown speaker '{speaker}'")
            if "unlocks_evidence" in scene and not isinstance(scene["unlocks_evidence"], list):
                report.errors.append(f"{slabel}: field 'unlocks_evidence' should be list")
        # Deep checks (choices, destinations, conditions, effects, endings) via the scenario engine.
        case_evidence = [e["evidence_id"] for e in data.evidence_for_case(scen.get("case_id", ""))]
        engine_errors, engine_warnings = validate_definition(scen, case_evidence, list(data.characters))
        report.errors.extend(engine_errors)
        report.warnings.extend(engine_warnings)

    # Cases (cross-references last, once everything is indexed)
    for case_id, case in data.cases.items():
        label = f"case '{case_id}'"
        _check_fields(case, CASE_SCHEMA, label, report)
        _check_enum(case.get("status"), config.CASE_STATUSES, label, report)
        _check_enum(case.get("difficulty"), config.DIFFICULTY_LEVELS, label, report)
        if case.get("scenario_id") not in data.scenarios:
            report.errors.append(f"{label}: unknown scenario '{case.get('scenario_id')}'")
        for ref in case.get("characters", []):
            if ref not in data.characters:
                report.errors.append(f"{label}: unknown character '{ref}'")
        for ref in case.get("evidence_ids", []):
            if ref not in data.evidence:
                report.errors.append(f"{label}: unknown evidence '{ref}'")
        solution = case.get("solution", {})
        if solution.get("culprit_id") not in case.get("characters", []):
            report.errors.append(f"{label}: culprit is not a case character")
        for ref in solution.get("key_evidence", []):
            if ref not in case.get("evidence_ids", []):
                report.errors.append(f"{label}: key evidence '{ref}' not listed in evidence_ids")
        cover = case.get("cover_asset")
        if cover and not (config.BACKGROUNDS_DIR / cover).is_file():
            report.warnings.append(f"{label}: cover '{cover}' not found")
        sequence = case.get("sequence")
        if sequence is not None and (not isinstance(sequence, int) or isinstance(sequence, bool)):
            report.errors.append(f"{label}: sequence should be int")
        issuer = case.get("briefing", {}).get("issued_by")
        if issuer and issuer not in data.characters:
            report.errors.append(f"{label}: briefing issuer '{issuer}' unknown")

    # Handbooks
    for hid, hb in data.handbooks.items():
        _check_fields(hb, HANDBOOK_SCHEMA, f"handbook '{hid}'", report)

    _validate_player(data, report)
    _validate_interactions(data, report)
    _validate_analysis(data, report)
    _validate_library(data, report)
    _validate_evaluation(data, report)
    _validate_progression(data, report)
    return report


def _validate_progression(data: GameData, report: ValidationReport) -> None:
    """Phase 8: ranks, XP rewards, achievements and unlock rules in data/progression/."""
    import json as _json
    from engines.achievement_engine import validate_achievements
    folder = config.DATA_DIR / "progression"
    raw: Dict[str, Any] = {}
    for name in ("ranks.json", "xp_rewards.json", "achievements.json", "progression.json"):
        try:
            with open(folder / name, encoding="utf-8") as fh:
                raw[name] = _json.load(fh)
        except (OSError, ValueError) as exc:
            report.errors.append(f"progression/{name}: {exc}")
    if len(raw) < 4:
        return
    ranks = raw["ranks.json"].get("ranks", [])
    report.checked["progression ranks"] = len(ranks)
    ids = [r.get("rank_id") for r in ranks]
    xps = [r.get("xp") for r in ranks]
    if not ranks or xps[0] != 0:
        report.errors.append("progression/ranks.json: the first rank must start at 0 XP")
    if len(set(ids)) != len(ids) or any(not isinstance(x, int) or x < 0 for x in xps) or xps != sorted(set(xps)):
        report.errors.append("progression/ranks.json: rank IDs must be unique and XP thresholds strictly increasing")
    # (the profile's rank_id is already checked against config.RANKS, which is loaded from this file)

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                if k not in ("schema_version", "description"):
                    walk(v, f"{path}.{k}")
        elif not isinstance(node, int) or node < 0:
            report.errors.append(f"progression/xp_rewards.json: {path} must be a non-negative integer")
    walk(raw["xp_rewards.json"], "rewards")
    report.errors.extend(f"progression/achievements.json: {e}" for e in validate_achievements(raw["achievements.json"], len(ranks)))
    report.checked["achievements"] = sum(1 for a in raw["achievements.json"].get("achievements", []) if a.get("enabled", True))
    for case_id, rule in dict(raw["progression.json"].get("case_unlocks", {})).items():
        if case_id not in data.cases:
            report.errors.append(f"progression/progression.json: unlock rule for unknown case '{case_id}'")
        for req in rule.get("requires_completed", []):
            if req not in data.cases or req == case_id:
                report.errors.append(f"progression/progression.json: '{case_id}' requires unknown or itself '{req}'")


def _validate_evaluation(data: GameData, report: ValidationReport) -> None:
    """Phase 7: evaluation rules — weights, thresholds, accusations, decision rules, every ending classified."""
    from engines.interaction_validator import scenario_known  # local imports keep module import order simple
    from engines.scoring_engine import validate_evaluation
    report.checked["evaluation rule sets"] = len(data.evaluation)
    for case_id, case in data.cases.items():
        raw = data.evaluation.get(case_id)
        if raw is None:
            report.warnings.append(f"case '{case_id}' has no evaluation rules (defaults apply)")
            continue
        scenario = data.scenarios.get(case.get("scenario_id", ""))
        if not scenario:
            continue
        try:
            engine = ScenarioEngine(Scenario.from_dict(scenario))
        except ScenarioError:
            continue
        evidence = [e for e, v in data.evidence.items() if v.get("_case_id") == case_id]
        targets = library_reference_targets(data)
        inter = data.interactions.get(case_id) or {}
        errors, warnings = validate_evaluation(
            case_id, raw, engine=engine, case=case, evidence=evidence,
            findings=[f for f, c in targets["findings"].items() if c == case_id],
            challenges=[c for c, k in targets["challenges"].items() if k == case_id],
            contradictions=[c.get("contradiction_id") for c in inter.get("contradictions", [])],
            known=scenario_known(engine, evidence))
        report.errors.extend(errors)
        report.warnings.extend(warnings)
    for case_id in data.evaluation:
        if case_id not in data.cases:
            report.errors.append(f"evaluation rules for unknown case '{case_id}'")


def library_reference_targets(data: GameData) -> Dict[str, Any]:
    """Every game object a Library chapter may link to (used by the validator and tests)."""
    findings = {f.get("finding_id"): case_id for case_id, raw in data.examinations.items()
                for e in raw.get("evidence", {}).values() for f in e.get("findings", [])}
    challenges = {c.get("challenge_id"): case_id for case_id, raw in data.analysis.items() for c in raw.get("challenges", [])}
    datasets = {f"{case_id}:{ds}" for case_id, raw in data.analysis.items() for ds in raw.get("datasets", {})}
    scenes = set()
    for case_id, case in data.cases.items():
        scenario = data.scenarios.get(case.get("scenario_id", ""), {})
        raw_scenes = scenario.get("scenes", [])
        for sc in (raw_scenes.values() if isinstance(raw_scenes, dict) else raw_scenes):
            scenes.add(f"{case_id}:{sc.get('scene_id')}")
    return {"findings": findings, "challenges": challenges, "datasets": datasets, "scenes": scenes}


def _validate_library(data: GameData, report: ValidationReport) -> None:
    """Phase 6: Detective's Library books — fields, unique ids, chapter links, case and evidence references."""
    from engines.library import validate_library  # local import keeps module import order simple
    report.checked["library books"] = len(data.library)
    report.checked["library chapters"] = sum(len(b.get("chapters", [])) for b in data.library.values())
    targets = library_reference_targets(data)
    errors, warnings = validate_library(data.library, cases=data.cases, evidence=data.evidence, **targets)
    report.errors.extend(errors)
    report.warnings.extend(warnings)


def _validate_analysis(data: GameData, report: ValidationReport) -> None:
    """Phase 5: Analysis Lab files — datasets, challenges, computable answers, ending safety."""
    from engines.analysis_lab import AnalysisLab, LabConfig  # local imports: avoid cycles at package import
    from engines.dialogue_engine import CaseInteractions, DialogueEngine
    from engines.evidence_vault import ExaminationCatalog, ExaminationEngine
    from engines.lab_validator import validate_lab
    report.checked["analysis labs"] = len(data.analysis)
    for case_id in sorted(data.analysis):
        case = data.cases.get(case_id)
        raw_s = data.scenarios.get((case or {}).get("scenario_id", ""))
        if not case or not raw_s:
            report.errors.append(f"analysis file for unknown or scenario-less case '{case_id}'")
            continue
        try:
            engine = ScenarioEngine(Scenario.from_dict(raw_s))
        except ScenarioError:
            continue
        lab = None
        try:
            interactions = data.interactions.get(case_id)
            dialogue = DialogueEngine(CaseInteractions.from_dict(interactions) if interactions else CaseInteractions.empty(case_id),
                                      engine, data.characters)
            raw_e = data.examinations.get(case_id)
            examiner = ExaminationEngine(ExaminationCatalog.from_dict(raw_e) if raw_e else ExaminationCatalog.empty(case_id), dialogue, data)
            lab = AnalysisLab(LabConfig.from_dict(data.analysis[case_id]), dialogue, examiner)
        except (TypeError, ValueError, KeyError, AttributeError) as exc:
            report.errors.append(f"analysis '{case_id}': cannot build lab ({exc})")
        errors, warnings = validate_lab(case_id, data.analysis[case_id], engine, data.evidence, data.examinations.get(case_id), lab)
        report.errors.extend(errors)
        report.warnings.extend(warnings)


def _validate_interactions(data: GameData, report: ValidationReport) -> None:
    """Phase 4: dialogue scripts and examination catalogs (incl. the ending-safety rule)."""
    from engines.interaction_validator import validate_case  # local import: avoids a cycle at package import
    report.checked["interaction scripts"] = len(data.interactions)
    report.checked["examination catalogs"] = len(data.examinations)
    for case_id in sorted(set(data.interactions) | set(data.examinations)):
        case = data.cases.get(case_id)
        raw = data.scenarios.get((case or {}).get("scenario_id", ""))
        if not case or not raw:
            report.errors.append(f"interactions/examinations for unknown or scenario-less case '{case_id}'")
            continue
        try:
            engine = ScenarioEngine(Scenario.from_dict(raw))
        except ScenarioError:
            continue  # scenario errors are reported by the scenario checks
        errors, warnings = validate_case(case_id, data.interactions.get(case_id), data.examinations.get(case_id),
                                         engine, case, data.evidence, data.characters)
        report.errors.extend(errors)
        report.warnings.extend(warnings)


def _validate_player(data: GameData, report: ValidationReport) -> None:
    player = data.player
    if not player:
        report.errors.append("No player profile found in data/player/")
        return
    label = f"player '{player.get('player_id', '?')}'"
    _check_fields(player, PLAYER_SCHEMA, label, report)
    if player.get("rank_id") not in {r[0] for r in config.RANKS}:
        report.errors.append(f"{label}: unknown rank_id '{player.get('rank_id')}'")
    active = player.get("active_case_id")
    if active is not None and active not in data.cases:
        report.errors.append(f"{label}: active_case_id '{active}' is not a known case")
    stats = player.get("stats", {})
    for key, value in stats.items() if isinstance(stats, dict) else []:
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            report.errors.append(f"{label}: stat '{key}' must be a non-negative int")
    seen = set()
    for ach in player.get("achievements", []):
        alabel = f"{label} › achievement '{ach.get('achievement_id')}'"
        _check_fields(ach, ACHIEVEMENT_SCHEMA, alabel, report)
        if ach.get("achievement_id") in seen:
            report.errors.append(f"{alabel}: duplicate id")
        seen.add(ach.get("achievement_id"))
        icon = ach.get("icon")
        if icon and not (config.ICONS_DIR / icon).is_file():
            report.warnings.append(f"{alabel}: icon '{icon}' not found")
    portrait = player.get("portrait_asset")
    if portrait and not (config.CHARACTER_ASSETS_DIR / portrait).is_file():
        report.warnings.append(f"{label}: portrait '{portrait}' not found")
