"""
Static validation of Analysis Lab files (data/analysis/<case_id>.json).

Checks: structure, safe dataset names, schema vs data, conditions,
finding references, whitelisted analysis functions (every answer must be
computable from the data), and the Phase 4 ending-safety rule for effects.
No Streamlit import.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

from engines import interaction_conditions as icond
from engines.analysis_lab import ANSWER_FUNCTIONS, CHALLENGE_KINDS, SKILLS, AnalysisLab, LabConfig
from engines.datasets import COLUMN_TYPES, DatasetError, read_raw, resolve_dataset_path, validate_frame
from engines.interaction_validator import _check_effects, ending_protected_keys, scenario_known
from engines.scenario_engine import ScenarioEngine


def _fn_specs(challenge: Mapping[str, Any]) -> List[Tuple[str, Any]]:
    out = [("answer", challenge.get("answer"))]
    if challenge.get("options"):
        out.append(("options", challenge["options"]))
    out += [(f"alternatives[{i}]", a.get("spec")) for i, a in enumerate(challenge.get("alternatives", []))]
    return out


def validate_lab(case_id: str, raw: Mapping[str, Any], engine: ScenarioEngine, evidence: Mapping[str, Mapping[str, Any]],
                 examinations: Optional[Mapping[str, Any]], lab: Optional[AnalysisLab] = None) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    where0 = f"analysis '{case_id}'"
    if raw.get("case_id") != case_id:
        errors.append(f"{where0}: case_id mismatch")
    case_evidence = {e for e, ev in evidence.items() if ev.get("_case_id") == case_id}
    known = scenario_known(engine, case_evidence)
    protected = ending_protected_keys(engine)
    exam_entries = dict((examinations or {}).get("evidence", {}))
    finding_ids = {f.get("finding_id"): ev for ev, e in exam_entries.items() for f in e.get("findings", [])}
    challenges = list(raw.get("challenges", []))
    challenge_ids = [c.get("challenge_id") for c in challenges]
    for dup in sorted({c for c in challenge_ids if challenge_ids.count(c) > 1}):
        errors.append(f"{where0}: duplicate challenge_id '{dup}'")
    known_all = {**known, "finding": set(finding_ids), "examined": set(exam_entries), "challenge": set(challenge_ids)}

    datasets = dict(raw.get("datasets", {}))
    if not datasets:
        errors.append(f"{where0}: no datasets")
    try:
        config = LabConfig.from_dict(raw)
    except (TypeError, ValueError, AttributeError) as exc:
        return errors + [f"{where0}: malformed file ({exc})"], warnings

    # --- datasets -------------------------------------------------------------------------
    for ds_id, spec in config.datasets.items():
        where = f"{where0} › dataset '{ds_id}'"
        errors.extend(icond.validate(spec.requires, known_all, f"{where} › requires"))
        for col in spec.columns:
            if col.type not in COLUMN_TYPES:
                errors.append(f"{where}: column '{col.name}' type must be one of {COLUMN_TYPES}")
        try:
            resolve_dataset_path(spec.file)
            result = validate_frame(read_raw(spec.file), spec)
        except DatasetError as exc:
            errors.append(f"{where}: {exc}")
            continue
        errors.extend(result.errors)
        warnings.extend(result.warnings)

    # --- timeline -------------------------------------------------------------------------
    for i, src in enumerate(config.timeline.get("sources", [])):
        ds = config.datasets.get(src.get("dataset"))
        if ds is None:
            errors.append(f"{where0} › timeline source {i}: unknown dataset '{src.get('dataset')}'")
        elif not ds.time_column:
            errors.append(f"{where0} › timeline source {i}: dataset has no time_column")

    # --- challenges -------------------------------------------------------------------------
    for c in challenges:
        cid = c.get("challenge_id")
        where = f"{where0} › challenge '{cid}'"
        if not cid or not c.get("question") or not c.get("title"):
            errors.append(f"{where}: needs challenge_id, title and question")
        if c.get("kind") not in CHALLENGE_KINDS:
            errors.append(f"{where}: kind must be one of {CHALLENGE_KINDS}")
        if c.get("skill") not in SKILLS:
            warnings.append(f"{where}: unusual skill '{c.get('skill')}'")
        if c.get("dataset") not in config.datasets:
            errors.append(f"{where}: unknown dataset '{c.get('dataset')}'")
        if c.get("kind") == "choice" and not c.get("options"):
            errors.append(f"{where}: choice challenges need computed 'options'")
        if c.get("kind") == "select_records" and not c.get("candidates"):
            errors.append(f"{where}: select_records challenges need 'candidates'")
        if c.get("requires") and not c.get("locked_hint"):
            warnings.append(f"{where}: locked challenge without a 'locked_hint'")
        errors.extend(icond.validate(c.get("requires"), known_all, f"{where} › requires"))
        for label, fn in _fn_specs(c):
            if not isinstance(fn, Mapping) or fn.get("fn") not in ANSWER_FUNCTIONS:
                errors.append(f"{where} › {label}: unknown analysis function {fn.get('fn') if isinstance(fn, Mapping) else fn!r}")
        for pair in c.get("reveal_findings", []):
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                errors.append(f"{where}: reveal_findings entries must be [evidence_id, finding_id]")
            elif finding_ids.get(pair[1]) != pair[0]:
                errors.append(f"{where}: finding '{pair[1]}' does not belong to evidence '{pair[0]}'")
        errors.extend(_check_effects(c.get("effects", {}), where, engine, known, protected, case_evidence))

    # --- answers must be computable from the data ---------------------------------------------
    if lab is not None and not errors:
        for challenge in lab.config.challenges:
            where = f"{where0} › challenge '{challenge.challenge_id}'"
            try:
                answer = lab.correct_answer(challenge)
                if answer in (None, [], ""):
                    errors.append(f"{where}: the answer computes to nothing on the current data")
                if challenge.kind == "choice":
                    opts = lab.options(challenge)
                    if len(opts) < 2:
                        errors.append(f"{where}: fewer than two computed options")
                if challenge.kind == "select_records":
                    ids = set(lab.candidates(challenge).iloc[:, 0].astype(str))
                    if not set(map(str, answer)) <= ids:
                        errors.append(f"{where}: correct records are not all among the candidates")
            except (KeyError, ValueError, TypeError, DatasetError) as exc:
                errors.append(f"{where}: answer cannot be computed ({type(exc).__name__}: {exc})")
    return errors, warnings


def all_lab_effects(raw: Optional[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """Every scenario effect an Analysis Lab file can apply (finding effects are covered by the examinations)."""
    return [c["effects"] for c in (raw or {}).get("challenges", []) if c.get("effects")]
