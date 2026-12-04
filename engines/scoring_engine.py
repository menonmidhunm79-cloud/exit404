"""
Scoring engine — evaluates a closed investigation and produces a case report.

Case-independent: everything case-specific comes from
  * data/evaluation/<case_id>.json   (weights, decision rules, outcome classes,
                                      accusation flags, derived objectives)
  * the existing case, evidence, scenario, interaction, examination and
    analysis files (critical evidence, findings, contradictions, challenges,
    objectives, culprit, score maximum, wrong-accusation penalty)

Everything is computed from authoritative state (InvestigationState +
InteractionState) by pure functions: the same state always produces the same
EvaluationResult, nothing is mutated, and no Streamlit is imported.

Scoring model (transparent, shown in the report)
  1. Each category gets a score in [0, 1] from its items.
  2. Categories with nothing measurable in this case are "not applicable";
     their weight is shared out proportionally among the others.
  3. points = round(weighted average × max_score) − penalties (floor 0).
  4. A grade comes from the percentage; the outcome class then caps it, so a
     wrong accusation or a cold case can never become a good result.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from engines import interaction_conditions as icond
from engines.interaction_state import InteractionState
from engines.investigation_state import InvestigationState
from engines.scenario_engine import ScenarioEngine

RESULT_VERSION = 1
CATEGORIES: Tuple[str, ...] = ("evidence", "analysis", "decisions", "interviews", "objectives", "outcome")
CATEGORY_LABELS = {
    "evidence": "Evidence Collection", "analysis": "Digital Analysis", "decisions": "Investigation Decisions",
    "interviews": "Interviews & Contradictions", "objectives": "Objectives", "outcome": "Investigation Outcome",
}
DEFAULT_WEIGHTS = {"evidence": 22, "analysis": 18, "decisions": 20, "interviews": 10, "objectives": 12, "outcome": 18}
GRADES: Tuple[Tuple[str, str], ...] = (
    ("S", "Exceptional Detective"), ("A", "Excellent Investigation"), ("B", "Strong Investigation"),
    ("C", "Incomplete Investigation"), ("D", "Weak Investigation"), ("F", "Failed Investigation"),
)
GRADE_ORDER = [g for g, _ in GRADES]
GRADE_LABELS = dict(GRADES)
DEFAULT_THRESHOLDS = {"S": 90, "A": 80, "B": 70, "C": 55, "D": 40}
OUTCOME_CLASSES: Dict[str, Dict[str, Any]] = {
    "solved_strong": {"label": "Correct accusation, strong evidence", "ceiling": "S"},
    "solved_consequences": {"label": "Correct accusation, consequences not prevented", "ceiling": "B"},
    "solved_weak": {"label": "Correct accusation, insufficient evidence", "ceiling": "C"},
    "wrong_accusation": {"label": "Incorrect accusation", "ceiling": "F"},
    "cold_case": {"label": "Incomplete investigation — cold case", "ceiling": "D"},
    "preliminary": {"label": "Preliminary report filed", "ceiling": "B"},
}
EVIDENCE_WEIGHTS = {"critical": 2.0, "standard": 1.0}
FINDING_WEIGHTS = {"key": 2.0, "supporting": 1.0, "context": 0.5}
DEFAULT_ATTEMPT_CREDIT = (1.0, 0.85, 0.7, 0.6)


class EvaluationError(ValueError):
    """The investigation cannot be evaluated (not closed, unknown case…)."""


# ============================================================================ result objects
@dataclass(frozen=True)
class Item:
    label: str
    earned: float
    possible: float
    status: str            # done | partial | missed | mistake | info
    detail: str = ""
    ref: str = ""          # evidence / finding / challenge / objective / rule id


@dataclass(frozen=True)
class CategoryScore:
    category_id: str
    label: str
    weight: float          # configured weight
    effective_weight: float  # after redistributing non-applicable categories (sums to 100)
    score: float           # 0..1
    applicable: bool
    summary: str
    items: Tuple[Item, ...] = ()

    @property
    def percent(self) -> int:
        return round(self.score * 100)


@dataclass(frozen=True)
class EvaluationResult:
    version: int
    case_id: str
    case_number: str
    case_title: str
    run_id: str                 # InvestigationState.started_at — one evaluation per playthrough
    ending_id: str
    ending_title: str
    ending_outcome: str         # the scenario's own outcome tag (success / partial / failure)
    ending_summary: str
    outcome_class: str
    outcome_label: str
    accused_id: Optional[str]
    accused_name: str
    accusation_correct: Optional[bool]
    evidence_sufficient: Optional[bool]
    impact: str                 # prevented | not_prevented | not_applicable
    categories: Tuple[CategoryScore, ...]
    base_points: int
    penalties: Tuple[Item, ...]
    final_score: int
    max_score: int
    percent: int
    raw_grade: str
    grade: str
    grade_label: str
    ceiling: str
    capped: bool
    accuracy_correct: int
    accuracy_total: int
    discoveries: Tuple[str, ...]
    missed_critical: Tuple[str, ...]
    mistakes: Tuple[str, ...]
    reasoning: Tuple[str, ...]
    explanation: str
    recommendations: Tuple[Dict[str, str], ...] = ()

    @property
    def accuracy_percent(self) -> Optional[int]:
        return round(self.accuracy_correct * 100 / self.accuracy_total) if self.accuracy_total else None

    def category(self, category_id: str) -> Optional[CategoryScore]:
        return next((c for c in self.categories if c.category_id == category_id), None)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "EvaluationResult":
        cats = tuple(CategoryScore(**{**c, "items": tuple(Item(**i) for i in c.get("items", ()))}) for c in d["categories"])
        rest = {k: v for k, v in d.items() if k in cls.__dataclass_fields__ and k not in ("categories", "penalties")}  # type: ignore[attr-defined]
        for key in ("discoveries", "missed_critical", "mistakes", "reasoning", "recommendations"):
            rest[key] = tuple(rest.get(key, ()))
        return cls(categories=cats, penalties=tuple(Item(**p) for p in d.get("penalties", ())), **rest)


# ============================================================================ configuration
@dataclass(frozen=True)
class EvaluationConfig:
    case_id: str
    weights: Mapping[str, float]
    thresholds: Mapping[str, float]
    critical_evidence: Optional[Tuple[str, ...]]
    accusations: Mapping[str, str]                 # flag -> character_id
    sufficiency: Optional[Mapping[str, Any]]
    decision_rules: Tuple[Mapping[str, Any], ...]
    outcomes: Mapping[str, Mapping[str, Any]]      # ending_id -> {class, score, impact, note}
    objectives: Tuple[Mapping[str, Any], ...]      # derived objectives (cases without tracked ones)
    attempt_credit: Tuple[float, ...]

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "EvaluationConfig":
        return cls(case_id=str(d.get("case_id", "")), weights={**DEFAULT_WEIGHTS, **dict(d.get("weights", {}))},
                   thresholds={**DEFAULT_THRESHOLDS, **dict(d.get("grade_thresholds", {}))},
                   critical_evidence=tuple(d["critical_evidence"]) if d.get("critical_evidence") is not None else None,
                   accusations=dict(d.get("accusations", {})), sufficiency=d.get("evidence_sufficiency"),
                   decision_rules=tuple(d.get("decision_rules", [])), outcomes=dict(d.get("outcomes", {})),
                   objectives=tuple(d.get("objectives", [])),
                   attempt_credit=tuple(d.get("attempt_credit", DEFAULT_ATTEMPT_CREDIT)))


@dataclass(frozen=True)
class CaseContext:
    """Everything about a case the scorer reads. Built once from GameData; never mutated."""
    case: Mapping[str, Any]
    engine: ScenarioEngine
    evidence: Mapping[str, Mapping[str, Any]]            # evidence of this case only
    characters: Mapping[str, Mapping[str, Any]]
    findings: Mapping[str, Tuple[str, str, str]]         # finding_id -> (evidence_id, significance, text)
    contradictions: Tuple[Mapping[str, Any], ...]
    interview_characters: Tuple[str, ...]
    challenges: Tuple[Mapping[str, Any], ...]
    config: EvaluationConfig

    @classmethod
    def from_game_data(cls, data, case_id: str, engine: ScenarioEngine) -> "CaseContext":
        case = data.cases[case_id]
        evidence = {e: v for e, v in data.evidence.items() if v.get("_case_id") == case_id}
        exams = (data.examinations.get(case_id) or {}).get("evidence", {})
        findings = {f["finding_id"]: (ev, str(f.get("significance", "supporting")), str(f.get("text", "")))
                    for ev, e in exams.items() for f in e.get("findings", [])}
        inter = data.interactions.get(case_id) or {}
        chars = inter.get("characters", {})
        return cls(case=case, engine=engine, evidence=evidence, characters=data.characters, findings=findings,
                   contradictions=tuple(inter.get("contradictions", [])),
                   interview_characters=tuple(chars) if isinstance(chars, Mapping) else tuple(c.get("character_id") for c in chars),
                   challenges=tuple((data.analysis.get(case_id) or {}).get("challenges", [])),
                   config=EvaluationConfig.from_dict(data.evaluation.get(case_id) or {"case_id": case_id}))

    @property
    def max_score(self) -> int:
        return int((self.case.get("scoring") or {}).get("max_score", 1000))

    @property
    def wrong_accusation_penalty(self) -> int:
        return int((self.case.get("scoring") or {}).get("wrong_accusation_penalty", 0))

    def critical_evidence(self) -> List[str]:
        if self.config.critical_evidence is not None:
            return [e for e in self.config.critical_evidence if e in self.evidence]
        key = set((self.case.get("solution") or {}).get("key_evidence", []))
        return [e for e, v in self.evidence.items()
                if e in key or any(c.get("is_critical") for c in v.get("clues", []))]

    def character_name(self, character_id: Optional[str]) -> str:
        return str(self.characters.get(character_id or "", {}).get("name", character_id or ""))


def _eval(cond: Optional[Mapping[str, Any]], inv: InvestigationState, ist: InteractionState) -> bool:
    return icond.evaluate(cond, inv, ist, None, None)


def _ratio(earned: float, possible: float) -> float:
    return max(0.0, min(1.0, earned / possible)) if possible else 0.0


# ============================================================================ categories
def score_evidence(ctx: CaseContext, inv: InvestigationState, ist: InteractionState) -> Tuple[float, bool, str, List[Item]]:
    """Collected (weighted by criticality) and examined (weighted by finding significance), 50/50."""
    critical = set(ctx.critical_evidence())
    collected = set(inv.unlocked_evidence) & set(ctx.evidence)          # sets: a repeat unlock can never count twice
    items: List[Item] = []
    earned = possible = 0.0
    for ev_id, ev in ctx.evidence.items():
        w = EVIDENCE_WEIGHTS["critical" if ev_id in critical else "standard"]
        got = ev_id in collected
        possible += w
        earned += w if got else 0
        items.append(Item(str(ev.get("title", ev_id)), w if got else 0, w, "done" if got else "missed",
                          "critical evidence" if ev_id in critical else "supporting evidence", ev_id))
    collect_score = _ratio(earned, possible)
    revealed = {f for fs in ist.findings.values() for f in fs}
    f_earned = f_possible = 0.0
    for f_id, (ev_id, sig, text) in ctx.findings.items():
        w = FINDING_WEIGHTS.get(sig, 1.0)
        f_possible += w
        if f_id in revealed:
            f_earned += w
    exam_score = _ratio(f_earned, f_possible)
    if ctx.findings:
        n_rev = len(revealed & set(ctx.findings))
        items.append(Item(f"Findings examined ({n_rev}/{len(ctx.findings)})", round(f_earned, 2), f_possible,
                          "done" if n_rev == len(ctx.findings) else ("partial" if n_rev else "missed"),
                          "weighted: key ×2, supporting ×1, context ×0.5", "findings"))
        score = (collect_score + exam_score) / 2
    else:
        score = collect_score
    summary = f"{len(collected)}/{len(ctx.evidence)} evidence items, {len(collected & critical)}/{len(critical)} critical"
    if ctx.findings:
        summary += f"; {len(revealed & set(ctx.findings))}/{len(ctx.findings)} findings"
    return score, bool(ctx.evidence), summary, items


def score_analysis(ctx: CaseContext, inv: InvestigationState, ist: InteractionState) -> Tuple[float, bool, str, List[Item]]:
    """Each challenge: full credit on the first correct attempt, reduced by wrong attempts; unsolved = 0."""
    credit = ctx.config.attempt_credit or DEFAULT_ATTEMPT_CREDIT
    items, total = [], 0.0
    solved = set(ist.challenges_solved)
    for c in ctx.challenges:
        cid = c["challenge_id"]
        attempts = ist.challenge_attempts.get(cid, [])
        if cid in solved:
            tries = next((i + 1 for i, a in enumerate(attempts) if a.get("correct")), max(1, len(attempts)))
            value = credit[min(tries, len(credit)) - 1]
            total += value
            items.append(Item(str(c.get("title", cid)), value, 1, "done" if tries == 1 else "partial",
                              f"solved on attempt {tries}", cid))
        else:
            items.append(Item(str(c.get("title", cid)), 0, 1, "missed",
                              f"not solved ({len(attempts)} wrong attempt{'s' if len(attempts) != 1 else ''})" if attempts else "not attempted", cid))
    n = len(ctx.challenges)
    return _ratio(total, n), n > 0, f"{len(solved & {c['challenge_id'] for c in ctx.challenges})}/{n} challenges solved", items


def score_decisions(ctx: CaseContext, inv: InvestigationState, ist: InteractionState) -> Tuple[float, bool, str, List[Item], List[str]]:
    """Rules that apply to this playthrough; each is supported by evidence or recorded as a mistake."""
    items, mistakes = [], []
    earned = possible = 0.0
    for rule in ctx.config.decision_rules:
        if not _eval(rule.get("applies"), inv, ist):
            continue
        pts = float(rule.get("points", 1))
        ok = _eval(rule.get("supported"), inv, ist) if rule.get("supported") is not None else True
        possible += pts
        earned += pts if ok else 0
        items.append(Item(str(rule.get("label", rule.get("rule_id"))), pts if ok else 0, pts, "done" if ok else "mistake",
                          str(rule.get("praise" if ok else "mistake", "")), str(rule.get("rule_id", ""))))
        if not ok and rule.get("mistake") and rule.get("list_mistake", True):
            mistakes.append(str(rule["mistake"]))
    applicable = possible > 0
    return _ratio(earned, possible), applicable, f"{sum(1 for i in items if i.status == 'done')}/{len(items)} decisions supported by evidence", items, mistakes


def score_interviews(ctx: CaseContext, inv: InvestigationState, ist: InteractionState) -> Tuple[float, bool, str, List[Item]]:
    """Contradictions proven (70%) and people questioned (30%)."""
    if not ctx.contradictions and not ctx.interview_characters:
        return 0.0, False, "No interviews in this case file", []
    proven = {c.get("contradiction_id") for c in ist.contradictions}
    items = []
    weights = {"minor": 1.0, "major": 2.0, "critical": 3.0}
    c_earned = c_possible = 0.0
    for c in ctx.contradictions:
        w = weights.get(c.get("severity", "major"), 2.0)
        got = c.get("contradiction_id") in proven
        c_possible += w
        c_earned += w if got else 0
        items.append(Item(str(c.get("title", c.get("contradiction_id"))), w if got else 0, w, "done" if got else "missed",
                          f"{c.get('severity', 'major')} contradiction · {ctx.character_name(c.get('character_id'))}",
                          str(c.get("contradiction_id"))))
    questioned = [ch for ch in ctx.interview_characters if ist.asked.get(ch)]
    people = _ratio(len(questioned), len(ctx.interview_characters))
    items.append(Item(f"People questioned ({len(questioned)}/{len(ctx.interview_characters)})", len(questioned),
                      len(ctx.interview_characters), "done" if people == 1 else ("partial" if questioned else "missed"),
                      ", ".join(ctx.character_name(c) for c in questioned) or "nobody", "people"))
    score = 0.7 * _ratio(c_earned, c_possible) + 0.3 * people if ctx.contradictions else people
    return score, True, f"{len(proven)}/{len(ctx.contradictions)} contradictions proven, {len(questioned)} people questioned", items


def objective_items(ctx: CaseContext, inv: InvestigationState, ist: InteractionState) -> List[Item]:
    """Scenario-tracked objectives, or the evaluation file's derived objectives for cases that do not track them."""
    items = []
    if ctx.engine.scenario.objectives:
        for o in ctx.engine.scenario.objectives:
            done = o.objective_id in inv.completed_objectives
            items.append(Item(o.text, 1 if done else 0, 1, "done" if done else "missed", "mandatory", o.objective_id))
        return items
    for o in ctx.config.objectives:
        text = str(o.get("text", o.get("objective_id")))
        if o.get("tracked", True) is False:
            items.append(Item(text, 0, 0, "info", str(o.get("note", "Not covered by the current case file.")), str(o.get("objective_id"))))
            continue
        weight = 1.0 if o.get("mandatory", True) else 0.5
        done = _eval(o.get("when"), inv, ist)
        items.append(Item(text, weight if done else 0, weight, "done" if done else "missed",
                          "mandatory" if o.get("mandatory", True) else "optional", str(o.get("objective_id"))))
    return items


def score_objectives(ctx: CaseContext, inv: InvestigationState, ist: InteractionState) -> Tuple[float, bool, str, List[Item]]:
    items = objective_items(ctx, inv, ist)
    scored = [i for i in items if i.possible > 0]
    earned, possible = sum(i.earned for i in scored), sum(i.possible for i in scored)
    done = sum(1 for i in scored if i.status == "done")
    return _ratio(earned, possible), bool(scored), f"{done}/{len(scored)} objectives completed", items


# ============================================================================ outcome
def accusation(ctx: CaseContext, inv: InvestigationState) -> Tuple[Optional[str], Optional[bool]]:
    """(accused character, correct?) from the accusation flags; (None, None) when nobody was named."""
    for flag, character_id in ctx.config.accusations.items():
        if flag in inv.flags:
            culprit = (ctx.case.get("solution") or {}).get("culprit_id")
            return character_id, character_id == culprit
    return None, None


def grade_for(percent: float, thresholds: Mapping[str, float]) -> str:
    for g in ("S", "A", "B", "C", "D"):
        if percent >= thresholds[g]:
            return g
    return "F"


def cap_grade(grade: str, ceiling: str) -> str:
    return grade if GRADE_ORDER.index(grade) >= GRADE_ORDER.index(ceiling) else ceiling


# ============================================================================ evaluate
def evaluate(ctx: CaseContext, inv: InvestigationState, ist: InteractionState) -> EvaluationResult:
    """Pure: evaluates a *closed* investigation. Raises EvaluationError if it is still open."""
    if not inv.is_complete or not inv.ending_id:
        raise EvaluationError("Only a closed investigation can be evaluated")
    if inv.case_id != ctx.case.get("case_id"):
        raise EvaluationError(f"State for {inv.case_id} cannot be scored with {ctx.case.get('case_id')}'s rules")
    ending = ctx.engine.ending_for(inv)
    if ending is None:
        raise EvaluationError(f"Unknown ending '{inv.ending_id}'")
    rule = dict(ctx.config.outcomes.get(ending.ending_id) or {})
    outcome_class = str(rule.get("class") or {"success": "solved_strong", "failure": "cold_case"}.get(ending.outcome, "preliminary"))
    meta = OUTCOME_CLASSES[outcome_class]
    accused_id, correct = accusation(ctx, inv)
    if correct is False:                         # authoritative safety net, independent of the ending mapping
        outcome_class, meta = "wrong_accusation", OUTCOME_CLASSES["wrong_accusation"]
    sufficient = _eval(ctx.config.sufficiency, inv, ist) if ctx.config.sufficiency is not None else None

    raw: Dict[str, Tuple[float, bool, str, List[Item]]] = {}
    raw["evidence"] = score_evidence(ctx, inv, ist)
    raw["analysis"] = score_analysis(ctx, inv, ist)
    d_score, d_app, d_sum, d_items, mistakes = score_decisions(ctx, inv, ist)
    raw["decisions"] = (d_score, d_app, d_sum, d_items)
    raw["interviews"] = score_interviews(ctx, inv, ist)
    raw["objectives"] = score_objectives(ctx, inv, ist)
    o_score = float(rule.get("score", {"success": 1.0, "partial": 0.5}.get(ending.outcome, 0.0)))
    if outcome_class == "wrong_accusation":
        o_score = 0.0
    raw["outcome"] = (o_score, True, meta["label"], [Item(ending.title, o_score, 1, "done" if o_score >= 0.99 else
                                                          ("partial" if o_score > 0 else "missed"), str(rule.get("note", "")), ending.ending_id)])

    weights = {c: float(ctx.config.weights.get(c, 0)) for c in CATEGORIES}
    applicable_weight = sum(w for c, w in weights.items() if raw[c][1])
    categories = []
    weighted = 0.0
    for c in CATEGORIES:
        score, applicable, summary, items = raw[c]
        eff = (weights[c] * 100 / applicable_weight) if (applicable and applicable_weight) else 0.0
        weighted += score * eff / 100
        categories.append(CategoryScore(c, CATEGORY_LABELS[c], weights[c], round(eff, 2), round(score, 4), applicable, summary, tuple(items)))

    max_score = ctx.max_score
    base = round(weighted * max_score)
    penalties: List[Item] = []
    if correct is False and ctx.wrong_accusation_penalty:
        penalties.append(Item(f"Wrong accusation: {ctx.character_name(accused_id)}", -ctx.wrong_accusation_penalty, 0, "mistake",
                              "case penalty for naming the wrong person", "wrong_accusation"))
    for r in ctx.config.decision_rules:
        if r.get("penalty") and _eval(r.get("applies"), inv, ist) and not _eval(r.get("supported"), inv, ist):
            penalties.append(Item(str(r.get("label")), -int(r["penalty"]), 0, "mistake", str(r.get("mistake", "")), str(r.get("rule_id"))))
    final = max(0, base + int(sum(p.earned for p in penalties)))
    percent = round(final * 100 / max_score) if max_score else 0
    raw_grade = grade_for(percent, ctx.config.thresholds)
    ceiling = str(rule.get("ceiling", meta["ceiling"])) if outcome_class != "wrong_accusation" else "F"
    grade = cap_grade(raw_grade, ceiling)

    # --- report content ---------------------------------------------------------------
    critical = ctx.critical_evidence()
    collected = set(inv.unlocked_evidence)
    revealed = {f for fs in ist.findings.values() for f in fs}
    discoveries = [str(ctx.evidence[e].get("title", e)) for e in critical if e in collected]
    discoveries += [ctx.findings[f][2] for f in ctx.findings if f in revealed and ctx.findings[f][1] == "key"]
    discoveries += [f"Contradiction proven: {c.get('title')}" for c in ist.contradictions]
    missed = [str(ctx.evidence[e].get("title", e)) for e in critical if e not in collected]
    if correct is False:
        mistakes.insert(0, f"Accused {ctx.character_name(accused_id)}, who did not commit the crime.")
    if outcome_class == "cold_case":
        mistakes.append("Closed the case without naming anyone.")
    wrong_attempts = sum(1 for a in ist.challenge_attempts.values() for x in a if not x.get("correct"))
    if wrong_attempts:
        mistakes.append(f"{wrong_attempts} incorrect Analysis Lab answer{'s' if wrong_attempts != 1 else ''} submitted.")

    attempts_total = sum(len(a) for a in ist.challenge_attempts.values())
    attempts_ok = sum(1 for a in ist.challenge_attempts.values() for x in a if x.get("correct"))
    acc_total = attempts_total + (1 if correct is not None else 0)
    acc_ok = attempts_ok + (1 if correct else 0)

    reasoning = _reasoning(ctx, ending, outcome_class, meta, accused_id, correct, sufficient, rule, raw_grade, grade, ceiling,
                           percent, categories)
    explanation = str((ctx.case.get("solution") or {}).get("explanation", ""))
    return EvaluationResult(
        version=RESULT_VERSION, case_id=inv.case_id, case_number=str(ctx.case.get("case_number", "")),
        case_title=str(ctx.case.get("title", "")), run_id=inv.started_at, ending_id=ending.ending_id, ending_title=ending.title,
        ending_outcome=ending.outcome, ending_summary=ending.summary, outcome_class=outcome_class, outcome_label=meta["label"],
        accused_id=accused_id, accused_name=ctx.character_name(accused_id) if accused_id else "",
        accusation_correct=correct, evidence_sufficient=sufficient, impact=str(rule.get("impact", "not_applicable")),
        categories=tuple(categories), base_points=base, penalties=tuple(penalties), final_score=final, max_score=max_score,
        percent=percent, raw_grade=raw_grade, grade=grade, grade_label=GRADE_LABELS[grade], ceiling=ceiling,
        capped=grade != raw_grade, accuracy_correct=acc_ok, accuracy_total=acc_total, discoveries=tuple(discoveries),
        missed_critical=tuple(missed), mistakes=tuple(mistakes), reasoning=tuple(reasoning), explanation=explanation,
    )


def _reasoning(ctx, ending, outcome_class, meta, accused_id, correct, sufficient, rule, raw_grade, grade, ceiling,
               percent, categories) -> List[str]:
    out = [f"The investigation closed with “{ending.title}”: {meta['label'].lower()}."]
    if correct is True:
        out.append(f"You named {ctx.character_name(accused_id)} — the right person.")
    elif correct is False:
        out.append(f"You named {ctx.character_name(accused_id)}, but the evidence points elsewhere; "
                   f"the case penalty of {ctx.wrong_accusation_penalty} points applies and the grade is capped at F.")
    elif ctx.config.accusations:
        out.append("Nobody was named before the case closed.")
    if sufficient is True:
        out.append("Your file held enough independent evidence to support the conclusion.")
    elif sufficient is False and correct:
        out.append("Your file did not hold enough independent evidence to make the accusation stick.")
    impact = rule.get("impact")
    if impact == "prevented":
        out.append("The financial or operational damage was prevented.")
    elif impact == "not_prevented":
        out.append("The damage was not prevented.")
    if rule.get("note"):
        out.append(str(rule["note"]))
    strong = [c.label for c in categories if c.applicable and c.score >= 0.8 and c.category_id != "outcome"]
    weak = [c.label for c in categories if c.applicable and c.score < 0.5 and c.category_id != "outcome"]
    if strong:
        out.append("Strongest work: " + ", ".join(strong) + ".")
    if weak:
        out.append("Weakest areas: " + ", ".join(weak) + ".")
    if grade != raw_grade:
        out.append(f"Your score ({percent}%) alone would earn {raw_grade}, but this outcome caps the grade at {ceiling}.")
    return out


def recommend(result: EvaluationResult, library, case_id: str, limit: int = 4) -> List[Dict[str, str]]:
    """
    Educational Library suggestions for what was missed. Read-only: they never
    feed back into the score. Ordered: missed critical evidence, unsolved
    challenges, unexamined key findings, weak categories.
    """
    if library is None:
        return []
    refs: List[Tuple[str, str, str]] = []          # (kind, id, reason)
    ev_cat = result.category("evidence")
    for item in (ev_cat.items if ev_cat else ()):
        if item.status == "missed" and item.detail == "critical evidence":
            refs.append(("evidence", item.ref, f"You missed: {item.label}"))
    an = result.category("analysis")
    for item in (an.items if an else ()):
        if item.status == "missed":
            refs.append(("challenges", item.ref, f"Unsolved Lab challenge: {item.label}"))
        elif item.status == "partial":
            refs.append(("challenges", item.ref, f"Took several attempts: {item.label}"))
    out, seen = [], set()
    for kind, ref, reason in refs:
        for k, chapter in library.learning_targets([(kind, ref)], case_id, 2):
            if chapter.chapter_id not in seen:
                seen.add(chapter.chapter_id)
                out.append({"chapter_id": chapter.chapter_id, "title": chapter.title, "reason": reason,
                            "kind": k, "book_id": chapter.book_id})
            if len(out) >= limit:
                return out
    weak_map = {"decisions": "mh_methodology", "interviews": "mh_methodology", "outcome": "mh_methodology"}
    for c in result.categories:
        ch_id = weak_map.get(c.category_id)
        if c.applicable and c.score < 0.5 and ch_id and ch_id not in seen and library.chapter(ch_id):
            chapter = library.chapter(ch_id)
            seen.add(ch_id)
            out.append({"chapter_id": ch_id, "title": chapter.title, "reason": f"Weak area: {c.label}", "kind": "concept",
                        "book_id": chapter.book_id})
        if len(out) >= limit:
            break
    return out[:limit]


# ============================================================================ validation
def validate_evaluation(case_id: str, raw: Mapping[str, Any], *, engine: ScenarioEngine, case: Mapping[str, Any],
                        evidence: Iterable[str], findings: Iterable[str], challenges: Iterable[str],
                        contradictions: Iterable[str], known: Mapping[str, Any]) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    where = f"evaluation '{case_id}'"
    if raw.get("case_id") != case_id:
        errors.append(f"{where}: case_id mismatch")
    weights = {**DEFAULT_WEIGHTS, **dict(raw.get("weights", {}))}
    for k, v in weights.items():
        if k not in CATEGORIES:
            errors.append(f"{where}: unknown category weight '{k}'")
        elif not isinstance(v, (int, float)) or v < 0:
            errors.append(f"{where}: weight '{k}' must be a non-negative number")
    if sum(v for v in weights.values() if isinstance(v, (int, float))) <= 0:
        errors.append(f"{where}: weights must not all be zero")
    th = {**DEFAULT_THRESHOLDS, **dict(raw.get("grade_thresholds", {}))}
    if [th[g] for g in ("S", "A", "B", "C", "D")] != sorted([th[g] for g in ("S", "A", "B", "C", "D")], reverse=True):
        errors.append(f"{where}: grade thresholds must decrease from S to D")
    credit = list(raw.get("attempt_credit", DEFAULT_ATTEMPT_CREDIT))
    if not credit or any(not 0 <= c <= 1 for c in credit) or credit != sorted(credit, reverse=True):
        errors.append(f"{where}: attempt_credit must be non-increasing values between 0 and 1")
    evidence = set(evidence)
    for e in raw.get("critical_evidence") or []:
        if e not in evidence:
            errors.append(f"{where}: critical evidence '{e}' is not part of this case")
    culprit = (case.get("solution") or {}).get("culprit_id")
    for flag, ch in dict(raw.get("accusations", {})).items():
        if flag not in known.get("flag", set()):
            errors.append(f"{where}: accusation flag '{flag}' is never set by the scenario")
        if ch not in case.get("characters", []):
            errors.append(f"{where}: accused character '{ch}' is not in this case")
    if raw.get("accusations") and culprit not in dict(raw["accusations"]).values():
        errors.append(f"{where}: no accusation flag names the case culprit")
    known_all = {**known, "finding": set(findings), "challenge": set(challenges), "contradiction": set(contradictions)}
    for c in [raw.get("evidence_sufficiency")]:
        errors.extend(icond.validate(c, known_all, f"{where} › evidence_sufficiency"))
    ids = []
    for i, r in enumerate(raw.get("decision_rules", [])):
        rw = f"{where} › decision rule {i + 1} ('{r.get('rule_id')}')"
        ids.append(r.get("rule_id"))
        if not r.get("rule_id") or not r.get("label") or r.get("applies") is None:
            errors.append(f"{rw}: needs rule_id, label and applies")
        if not isinstance(r.get("points", 1), (int, float)) or r.get("points", 1) <= 0:
            errors.append(f"{rw}: points must be positive")
        if r.get("supported") is not None and not r.get("mistake"):
            warnings.append(f"{rw}: no 'mistake' text for when it is unsupported")
        errors.extend(icond.validate(r.get("applies"), known_all, f"{rw} › applies"))
        errors.extend(icond.validate(r.get("supported"), known_all, f"{rw} › supported"))
    for dup in sorted({x for x in ids if ids.count(x) > 1 and x}):
        errors.append(f"{where}: duplicate rule_id '{dup}'")
    endings = {e.ending_id for e in engine.all_endings()}
    outcomes = dict(raw.get("outcomes", {}))
    for ending_id in endings:
        if ending_id not in outcomes:
            errors.append(f"{where}: ending '{ending_id}' has no outcome rule")
    for ending_id, o in outcomes.items():
        ow = f"{where} › outcome '{ending_id}'"
        if ending_id not in endings:
            errors.append(f"{ow}: not an ending of this scenario")
        if o.get("class") not in OUTCOME_CLASSES:
            errors.append(f"{ow}: class must be one of {sorted(OUTCOME_CLASSES)}")
        if not 0 <= float(o.get("score", -1)) <= 1:
            errors.append(f"{ow}: score must be between 0 and 1")
        if o.get("ceiling") and o["ceiling"] not in GRADE_ORDER:
            errors.append(f"{ow}: unknown ceiling grade '{o['ceiling']}'")
        if o.get("impact", "not_applicable") not in ("prevented", "not_prevented", "not_applicable"):
            errors.append(f"{ow}: impact must be prevented, not_prevented or not_applicable")
        ending = engine.scenario.ending(ending_id)
        cls = o.get("class")
        if ending is not None and cls in OUTCOME_CLASSES:
            if ending.outcome == "failure" and OUTCOME_CLASSES[cls]["ceiling"] in ("S", "A", "B"):
                errors.append(f"{ow}: a failure ending cannot be classed as '{cls}'")
    if engine.scenario.objectives and raw.get("objectives"):
        warnings.append(f"{where}: the scenario tracks objectives; derived objectives are ignored")
    for o in raw.get("objectives", []):
        if o.get("tracked", True) is not False:
            errors.extend(icond.validate(o.get("when"), known_all, f"{where} › objective '{o.get('objective_id')}'"))
            if o.get("when") is None:
                errors.append(f"{where} › objective '{o.get('objective_id')}': tracked objectives need 'when'")
    return errors, warnings
