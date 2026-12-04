"""
Analysis Lab — case configuration, dataset access, analytical challenges.

data/analysis/<case_id>.json declares a case's datasets (file, schema,
unlock condition, detector parameters), the investigation timeline and the
analytical challenges.

Challenge answers are NEVER stored in the JSON. Each challenge names a
whitelisted analysis function and its parameters; the correct answer is
computed from the loaded, cleaned dataset at runtime. Wrong answers can be
recognised (e.g. "you counted duplicates") by computing alternative
results the same way.

Solving a challenge applies its effects through the existing engines:
  * effects        -> ScenarioEngine.apply_external (flags, counters, scene
                      unlocks, evidence) — the same ending-safety rules as Phase 4
  * reveal_findings -> ExaminationEngine.grant_finding (vault findings)
Wrong answers only add an attempt record; investigation state never changes.

No Streamlit import.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import pandas as pd

from engines import analysis_engine as ae
from engines.datasets import CleaningReport, DatasetError, DatasetSpec, clean, read_raw, resolve_dataset_path, validate_frame
from engines.dialogue_engine import DialogueEngine, InteractionError, InteractionResult, StaleInteractionError, UnavailableError
from engines.evidence_vault import ExaminationEngine
from engines.interaction_state import InteractionState
from engines.investigation_state import InvestigationState

CHALLENGE_KINDS = ("numeric", "choice", "text", "select_records")
SKILLS = ("Cleaning", "Statistics", "Anomaly detection", "Correlation", "Timeline", "Access analysis", "Transactions")


class AlreadySolvedError(InteractionError):
    """The challenge has already been solved."""


class InvalidAnswerError(InteractionError):
    """The answer has the wrong form for this challenge (state unchanged, no attempt recorded)."""


# ============================================================================ model
@dataclass(frozen=True)
class Challenge:
    challenge_id: str
    title: str
    question: str
    kind: str
    dataset: str
    skill: str
    answer: Mapping[str, Any]
    options: Optional[Mapping[str, Any]] = None
    candidates: Optional[Mapping[str, Any]] = None
    tolerance: float = 0.0
    unit: str = ""
    requires: Optional[Mapping[str, Any]] = None
    locked_hint: str = ""
    hint: str = ""
    explanation: str = ""
    alternatives: Tuple[Mapping[str, Any], ...] = ()
    effects: Mapping[str, Any] = field(default_factory=dict)
    reveal_findings: Tuple[Tuple[str, str], ...] = ()

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "Challenge":
        return cls(challenge_id=str(d.get("challenge_id", "")), title=str(d.get("title", "")),
                   question=str(d.get("question", "")), kind=str(d.get("kind", "numeric")), dataset=str(d.get("dataset", "")),
                   skill=str(d.get("skill", "Statistics")), answer=dict(d.get("answer", {})), options=d.get("options"),
                   candidates=d.get("candidates"), tolerance=float(d.get("tolerance", 0)), unit=str(d.get("unit", "")),
                   requires=d.get("requires"), locked_hint=str(d.get("locked_hint", "")), hint=str(d.get("hint", "")),
                   explanation=str(d.get("explanation", "")), alternatives=tuple(d.get("alternatives", [])),
                   effects=dict(d.get("effects", {})),
                   reveal_findings=tuple((str(a), str(b)) for a, b in d.get("reveal_findings", [])))


@dataclass(frozen=True)
class LabConfig:
    case_id: str
    datasets: Dict[str, DatasetSpec]
    order: Tuple[str, ...]
    timeline: Mapping[str, Any]
    challenges: Tuple[Challenge, ...]

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "LabConfig":
        specs = {k: DatasetSpec.from_dict(k, v) for k, v in dict(d.get("datasets", {})).items()}
        return cls(case_id=str(d.get("case_id", "")), datasets=specs, order=tuple(specs),
                   timeline=dict(d.get("timeline", {})), challenges=tuple(Challenge.from_dict(c) for c in d.get("challenges", [])))

    @classmethod
    def empty(cls, case_id: str) -> "LabConfig":
        return cls(case_id=case_id, datasets={}, order=(), timeline={}, challenges=())

    def challenge(self, challenge_id: str) -> Optional[Challenge]:
        return next((c for c in self.challenges if c.challenge_id == challenge_id), None)


# ============================================================================ cached loading
@lru_cache(maxsize=64)
def _load(file: str, spec_key: str, _mtime: float) -> Tuple[pd.DataFrame, pd.DataFrame, CleaningReport]:
    spec = _SPEC_REGISTRY[spec_key]
    raw = read_raw(file)
    cleaned, report = clean(raw, spec)
    return raw, cleaned, report


_SPEC_REGISTRY: Dict[str, DatasetSpec] = {}


def load_dataset(spec: DatasetSpec) -> Tuple[pd.DataFrame, pd.DataFrame, CleaningReport]:
    """(raw, cleaned, report). Cached per file + modification time; callers get copies."""
    path = resolve_dataset_path(spec.file)
    key = f"{spec.dataset_id}:{spec.file}:{id(spec)}"
    _SPEC_REGISTRY[key] = spec
    raw, cleaned, report = _load(spec.file, key, path.stat().st_mtime)
    return raw.copy(), cleaned.copy(), report


# ============================================================================ answer functions (whitelist)
def _frame(lab: "AnalysisLab", dataset: str, cleaned: bool = True) -> pd.DataFrame:
    raw, clean_df, _ = load_dataset(lab.config.datasets[dataset])
    return clean_df if cleaned else raw


def _metric(frame: pd.DataFrame, column: str, metric: str) -> pd.Series:
    if metric == "count":
        return frame.groupby(column).size()
    kind, _, target = metric.partition(":")
    grouped = frame.groupby(column)[target]
    return {"mean": grouped.mean, "sum": grouped.sum, "max": grouped.max, "nunique": grouped.nunique}[kind]()


def fn_count_rows(lab, dataset, filters=None, cleaned=True, **_):
    return int(len(ae.apply_filters(_frame(lab, dataset, cleaned), filters)))


def fn_sum(lab, dataset, column, filters=None, cleaned=True, **_):
    return float(pd.to_numeric(ae.apply_filters(_frame(lab, dataset, cleaned), filters)[column], errors="coerce").sum())


def fn_ranked_values(lab, dataset, column, filters=None, metric="count", n=None, **_):
    data = ae.apply_filters(_frame(lab, dataset), filters)
    ranked = _metric(data, column, metric)
    table = pd.DataFrame({"value": ranked.index.astype(str), "score": ranked.to_numpy()})
    table = table.sort_values(["score", "value"], ascending=[False, True], kind="mergesort")
    values = table["value"].tolist()
    return values[:n] if n else values


def fn_top_value(lab, dataset, column, filters=None, metric="count", **_):
    values = fn_ranked_values(lab, dataset, column, filters, metric)
    return values[0] if values else None


def fn_distinct(lab, dataset, column, filters=None, **_):
    return sorted(ae.apply_filters(_frame(lab, dataset), filters)[column].dropna().astype(str).unique().tolist())


def fn_minutes_between(lab, dataset, first, then, time_column=None, round_to=0, **_):
    spec = lab.config.datasets[dataset]
    tc = time_column or spec.time_column
    data = _frame(lab, dataset)
    a = ae.apply_filters(data, first)
    if a.empty:
        return None
    t0 = a[tc].min()
    b = ae.apply_filters(data[data[tc] > t0], then)
    if b.empty:
        return None
    return round((b[tc].min() - t0).total_seconds() / 60.0, round_to)


def fn_flagged(lab, dataset, flag, filters=None, detector=None, **_):
    data = lab.detect(dataset, detector)
    data = data[data["flags"].str.split(",").apply(lambda f: flag in f)]
    return ae.apply_filters(data, filters)


def fn_count_flagged(lab, dataset, flag, filters=None, detector=None, **_):
    return int(len(fn_flagged(lab, dataset, flag, filters, detector)))


def fn_flagged_ids(lab, dataset, flag, filters=None, detector=None, **_):
    spec = lab.config.datasets[dataset]
    return sorted(fn_flagged(lab, dataset, flag, filters, detector)[spec.id_column].astype(str).tolist())


def fn_record_ids(lab, dataset, filters=None, **_):
    spec = lab.config.datasets[dataset]
    return sorted(ae.apply_filters(_frame(lab, dataset), filters)[spec.id_column].astype(str).tolist())


def fn_values_after_reference(lab, dataset, key, reference, reference_key, reference_date, filters=None,
                              reference_filters=None, **_):
    """Values of `key` with activity after the matching reference row's date (e.g. logins after contract end)."""
    spec = lab.config.datasets[dataset]
    data = ae.apply_filters(_frame(lab, dataset), filters)
    ref = ae.apply_filters(_frame(lab, reference), reference_filters).dropna(subset=[reference_date])
    ends = dict(zip(ref[reference_key].astype(str), ref[reference_date]))
    hits = {str(k) for k, t in zip(data[key].astype(str), data[spec.time_column]) if k in ends and t > ends[k]}
    return sorted(hits)


def fn_common_public_values(lab, columns, **_):
    sets = []
    for item in columns:
        values = set(ae.apply_filters(_frame(lab, item["dataset"]), item.get("filters"))[item["column"]].dropna().astype(str))
        sets.append({v for v in values if not ae.is_private_ip(v)})
    common = set.intersection(*sets) if sets else set()
    return sorted(common)


def fn_recurring_minute(lab, dataset, filters=None, time_column=None, **_):
    spec = lab.config.datasets[dataset]
    table = ae.recurring_minutes(_frame(lab, dataset), time_column or spec.time_column, filters)
    return table.iloc[0]["hhmm"] if len(table) else None


def fn_clock_offset(lab, dataset, a, b, round_to=0, **_):
    stats = ae.clock_offset_seconds(_frame(lab, dataset), a, b)
    return round(stats["median"], round_to) if stats.get("count") else None


def fn_first_value(lab, dataset, column, filters=None, **_):
    spec = lab.config.datasets[dataset]
    data = ae.apply_filters(_frame(lab, dataset), filters).sort_values(spec.time_column, kind="mergesort")
    return str(data.iloc[0][column]) if len(data) else None


ANSWER_FUNCTIONS: Dict[str, Callable[..., Any]] = {
    "count_rows": fn_count_rows, "sum": fn_sum, "top_value": fn_top_value, "ranked_values": fn_ranked_values,
    "distinct": fn_distinct, "minutes_between": fn_minutes_between, "count_flagged": fn_count_flagged,
    "flagged_ids": fn_flagged_ids, "record_ids": fn_record_ids, "values_after_reference": fn_values_after_reference,
    "common_public_values": fn_common_public_values, "recurring_minute": fn_recurring_minute,
    "clock_offset": fn_clock_offset, "first_value": fn_first_value,
}


# ============================================================================ views & results
@dataclass(frozen=True)
class DatasetView:
    spec: DatasetSpec
    available: bool
    reason: str = ""


@dataclass(frozen=True)
class ChallengeView:
    challenge: Challenge
    status: str              # solved | available | locked
    reason: str = ""
    attempts: int = 0


@dataclass
class LabResult:
    challenge_id: str
    correct: bool
    feedback: str
    explanation: str = ""
    attempts: int = 0
    new_evidence: List[str] = field(default_factory=list)
    new_scenes: List[str] = field(default_factory=list)
    revealed_findings: List[Tuple[str, str]] = field(default_factory=list)
    new_contradictions: List[Dict[str, Any]] = field(default_factory=list)


# ============================================================================ the lab
class AnalysisLab:
    def __init__(self, config: LabConfig, dialogue: DialogueEngine, examiner: ExaminationEngine):
        self.config = config
        self.dialogue = dialogue
        self.examiner = examiner
        self._answers: Dict[str, Any] = {}

    # --- datasets -------------------------------------------------------------------
    def dataset_views(self, inv: InvestigationState, ist: InteractionState) -> List[DatasetView]:
        out = []
        for dataset_id in self.config.order:
            spec = self.config.datasets[dataset_id]
            ok = self.dialogue._eval(spec.requires, inv, ist)
            out.append(DatasetView(spec, ok, "" if ok else spec.locked_hint))
        return out

    def is_available(self, inv, ist, dataset_id: str) -> bool:
        return any(v.spec.dataset_id == dataset_id and v.available for v in self.dataset_views(inv, ist))

    def load(self, dataset_id: str) -> Tuple[pd.DataFrame, pd.DataFrame, CleaningReport]:
        return load_dataset(self.config.datasets[dataset_id])

    def validate(self, dataset_id: str):
        spec = self.config.datasets[dataset_id]
        return validate_frame(read_raw(spec.file), spec)

    def detect(self, dataset_id: str, detector: Optional[str] = None) -> pd.DataFrame:
        """Run the dataset's detector (parameters come from the case file, never from code)."""
        spec = self.config.datasets[dataset_id]
        _, data, _ = self.load(dataset_id)
        params = dict(spec.params.get(detector or "detector", {}))
        kind = params.pop("type", None)
        if kind == "login":
            return ae.login_anomalies(data, **params)
        if kind == "transactions":
            return ae.transaction_anomalies(data, **params)
        raise ValueError(f"Dataset '{dataset_id}' has no detector '{detector or 'detector'}'")

    def ip_columns(self, dataset_id: str) -> List[str]:
        return [c.name for c in self.config.datasets[dataset_id].columns if c.type == "ip"]

    def datetime_columns(self, dataset_id: str) -> List[str]:
        return [c.name for c in self.config.datasets[dataset_id].columns if c.type == "datetime"]

    def numeric_columns(self, dataset_id: str) -> List[str]:
        return [c.name for c in self.config.datasets[dataset_id].columns if c.type == "number"]

    def patterns(self, dataset_id: str) -> Dict[str, Any]:
        """
        Every pattern analysis that applies to a dataset, driven by its schema and
        case parameters: detector output + flag counts, per-IP activity, hourly
        activity, recurring minutes, clock offsets between timestamp columns.
        """
        spec = self.config.datasets[dataset_id]
        _, data, _ = self.load(dataset_id)
        out: Dict[str, Any] = {}
        if "detector" in spec.params:
            detected = self.detect(dataset_id)
            flagged = detected[detected["flags"] != ""] if "flags" in detected else detected
            counts: Dict[str, int] = {}
            for flags in flagged["flags"]:
                for f in str(flags).split(","):
                    if f:
                        counts[f] = counts.get(f, 0) + 1
            out["detector_type"] = spec.params["detector"].get("type")
            out["detected"] = detected
            out["flagged"] = flagged
            out["flag_counts"] = dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
        ips = self.ip_columns(dataset_id)
        if ips:
            p = dict(spec.params.get("ip", {}))
            out["ip_column"] = ips[0]
            out["ip"] = ae.ip_analysis(data, ips[0], p.get("user_col"), p.get("result_col"), p.get("fail_values", ()))
        if spec.time_column:
            by = spec.params.get("hourly_by")
            out["hourly"] = ae.hourly_counts(data, spec.time_column, by if by in data.columns else None)
            out["recurring"] = ae.recurring_minutes(data, spec.time_column).head(10)
            out["gaps"] = ae.gaps(data, spec.time_column, 45)
        times = self.datetime_columns(dataset_id)
        if len(times) >= 2 and spec.kind != "transactions":
            out["clock_offset"] = {"columns": times[:2], **ae.clock_offset_seconds(data, times[0], times[1])}
        return out

    def timeline(self, inv: InvestigationState, ist: InteractionState):
        """Merged timeline across the case's *unlocked* datasets only."""
        cfg = self.config.timeline
        sources = []
        for src in cfg.get("sources", []):
            if not self.is_available(inv, ist, src["dataset"]):
                continue
            spec = self.config.datasets[src["dataset"]]
            _, data, _ = self.load(src["dataset"])
            sources.append({**src, "frame": data, "time_column": spec.time_column, "id_column": spec.id_column})
        return ae.build_timeline(sources, cfg.get("start"), cfg.get("end"))

    def explanation(self, challenge: Challenge) -> str:
        return self._explain(challenge, self.correct_answer(challenge))

    # --- challenges --------------------------------------------------------------------
    def compute(self, spec: Mapping[str, Any]) -> Any:
        spec = dict(spec)
        name = spec.pop("fn", None)
        if name not in ANSWER_FUNCTIONS:
            raise ValueError(f"Unknown analysis function '{name}'")
        return ANSWER_FUNCTIONS[name](self, **spec)

    def correct_answer(self, challenge: Challenge) -> Any:
        if challenge.challenge_id not in self._answers:
            value = self.compute(challenge.answer)
            if challenge.kind in ("choice", "text") and isinstance(value, list):
                value = value[0] if len(value) == 1 else (value or None)
            self._answers[challenge.challenge_id] = value
        return self._answers[challenge.challenge_id]

    def options(self, challenge: Challenge) -> List[str]:
        """Choice options computed from the data; the correct answer is always present; stable order."""
        values = [str(v) for v in (self.compute(challenge.options) if challenge.options else [])]
        answer = self.correct_answer(challenge)
        for a in (answer if isinstance(answer, list) else [answer]):
            if a is not None and str(a) not in values:
                values.append(str(a))
        return sorted(dict.fromkeys(values))

    def candidates(self, challenge: Challenge) -> pd.DataFrame:
        """Rows offered for select_records challenges (id + label columns)."""
        spec = self.config.datasets[challenge.dataset]
        cand = dict(challenge.candidates or {})
        _, data, _ = self.load(challenge.dataset)
        data = ae.apply_filters(data, cand.get("filters"))
        cols = [spec.id_column] + [c for c in cand.get("label_columns", []) if c != spec.id_column]
        return data[cols].reset_index(drop=True)

    def challenge_views(self, inv: InvestigationState, ist: InteractionState) -> List[ChallengeView]:
        out = []
        for c in self.config.challenges:
            attempts = len(ist.challenge_attempts.get(c.challenge_id, []))
            if c.challenge_id in ist.challenges_solved:
                out.append(ChallengeView(c, "solved", attempts=attempts))
            elif not self.is_available(inv, ist, c.dataset):
                out.append(ChallengeView(c, "locked", self.config.datasets[c.dataset].locked_hint, attempts))
            elif not self.dialogue._eval(c.requires, inv, ist):
                out.append(ChallengeView(c, "locked", c.locked_hint or "Complete earlier analysis first.", attempts))
            else:
                out.append(ChallengeView(c, "available", attempts=attempts))
        return out

    # --- grading ---------------------------------------------------------------------------
    @staticmethod
    def _norm(value: Any) -> str:
        return str(value).strip().lower()

    def _parse(self, c: Challenge, answer: Any) -> Any:
        if c.kind == "numeric":
            try:
                value = float(str(answer).replace(",", "").replace("₹", "").strip())
            except (TypeError, ValueError):
                raise InvalidAnswerError("Enter a number")
            if math.isnan(value) or math.isinf(value):
                raise InvalidAnswerError("Enter a finite number")
            return value
        if c.kind == "select_records":
            if not isinstance(answer, (list, tuple, set)):
                raise InvalidAnswerError("Select one or more records")
            return sorted({str(a) for a in answer})
        if answer is None or not str(answer).strip():
            raise InvalidAnswerError("Enter an answer")
        return str(answer).strip()

    def _matches(self, c: Challenge, given: Any, expected: Any) -> bool:
        if expected is None:
            return False
        if c.kind == "numeric":
            return abs(given - float(expected)) <= c.tolerance + 1e-9
        if c.kind == "select_records":
            return set(given) == set(map(str, expected))
        if isinstance(expected, (list, tuple, set)):      # several equally valid answers
            return self._norm(given) in {self._norm(e) for e in expected}
        return self._norm(given) == self._norm(expected)

    def _feedback(self, c: Challenge, given: Any, expected: Any) -> str:
        for alt in c.alternatives:
            try:
                value = self.compute(alt["spec"])
            except (KeyError, ValueError):
                continue
            if self._matches(c, given, value):
                return str(alt.get("message", "Close — check your method."))
        if c.kind == "numeric" and expected is not None:
            return "Too high. " + (c.hint or "Re-check your filters.") if given > float(expected) else \
                "Too low. " + (c.hint or "Re-check your filters.")
        if c.kind == "select_records":
            exp = set(map(str, expected))
            missing, extra = len(exp - set(given)), len(set(given) - exp)
            parts = []
            if missing:
                parts.append(f"{missing} suspicious record{'s' if missing != 1 else ''} still unselected")
            if extra:
                parts.append(f"{extra} selected record{'s' if extra != 1 else ''} not suspicious")
            return "; ".join(parts).capitalize() + ". " + c.hint
        return "Not quite. " + c.hint

    def _explain(self, c: Challenge, expected: Any) -> str:
        shown = ", ".join(map(str, expected)) if isinstance(expected, (list, tuple, set)) else (
            f"{expected:,.0f}" if isinstance(expected, float) and float(expected).is_integer() else str(expected))
        try:
            return c.explanation.format(answer=shown, unit=c.unit)
        except (KeyError, IndexError, ValueError):
            return c.explanation

    def submit(self, inv: InvestigationState, ist: InteractionState, challenge_id: str, answer: Any,
               expected_seq: Optional[int] = None) -> LabResult:
        if expected_seq is not None and expected_seq != ist.seq:
            raise StaleInteractionError(f"Answer for action {expected_seq} ignored; lab is at {ist.seq}")
        c = self.config.challenge(challenge_id)
        if c is None:
            raise UnavailableError(f"Unknown challenge '{challenge_id}'")
        view = next(v for v in self.challenge_views(inv, ist) if v.challenge.challenge_id == challenge_id)
        if view.status == "solved":
            raise AlreadySolvedError(f"'{c.title}' is already solved")
        if view.status == "locked":
            raise UnavailableError(f"'{c.title}' is locked: {view.reason}")
        given = self._parse(c, answer)              # raises InvalidAnswerError; nothing recorded
        expected = self.correct_answer(c)
        correct = self._matches(c, given, expected)
        attempts = ist.challenge_attempts.setdefault(challenge_id, [])
        attempts.append({"seq": ist.seq, "answer": given if not isinstance(given, list) else list(given), "correct": correct})
        result = LabResult(challenge_id=challenge_id, correct=correct, feedback="", attempts=len(attempts))
        if not correct:
            result.feedback = self._feedback(c, given, expected)
            ist.seq += 1
            return result
        ist.challenges_solved.append(challenge_id)
        ist.log.append({"seq": ist.seq, "type": "challenge", "challenge_id": challenge_id})
        result.feedback = "Finding confirmed."
        result.explanation = self._explain(c, expected)
        if c.effects:
            temp = InteractionResult(kind="analysis")
            self.dialogue._apply_external(inv, ist, c.effects, f"analysis:{challenge_id}", temp)
            result.new_evidence += temp.new_evidence
            result.new_scenes += temp.new_scenes
        for evidence_id, finding_id in c.reveal_findings:
            granted = self.examiner.grant_finding(inv, ist, evidence_id, finding_id, f"analysis:{challenge_id}")
            if granted:
                result.revealed_findings.append((evidence_id, finding_id))
                result.new_evidence += [e for e in granted.new_evidence if e not in result.new_evidence]
                result.new_scenes += [s for s in granted.new_scenes if s not in result.new_scenes]
        result.new_contradictions = self.dialogue.detect_contradictions(inv, ist)
        ist.seq += 1
        return result
