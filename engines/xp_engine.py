"""
XP engine — reward rules, rank ladder and the list of rewardable actions.

Pure functions over game state; no database, no Streamlit.

Every reward has an *action key* that identifies the action, not the moment:
    evidence:<evidence_id>                 first discovery of an evidence item (any playthrough)
    finding:<finding_id>                   first time a finding is revealed
    challenge:<challenge_id>               first correct answer to an Analysis Lab challenge
    objective:<case_id>:<objective_id>     first completion of an objective
    contradiction:<case_id>:<id>           first time a contradiction is proven
    decision:<case_id>:<rule_id>           first evidence-backed decision (from the Phase 7 evaluation)
    accusation:<case_id>                   first correct accusation
    completion:<case_id>:<value>           case completion, paid as an upgrade to the best result so far
    achievement:<achievement_id>           achievement reward

The progress store records keys under a UNIQUE constraint, so an action can
never be paid twice — reopening evidence, replaying a case, resuming a save or
navigating between screens produces the same keys and therefore nothing new.
Incorrect actions (wrong Lab answers, wrong accusations) have no key at all.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import config
from engines.interaction_state import InteractionState
from engines.investigation_state import InvestigationState

PROGRESSION_DIR: Path = config.DATA_DIR / "progression"


def load_json(name: str) -> Dict[str, Any]:
    with open(PROGRESSION_DIR / name, encoding="utf-8") as fh:
        return json.load(fh)


# ============================================================================ ranks
@dataclass(frozen=True)
class Rank:
    rank_id: str
    title: str
    xp: int
    index: int          # 1-based position on the ladder


@dataclass(frozen=True)
class RankProgress:
    rank: Rank
    next_rank: Optional[Rank]
    xp: int
    into_rank: int      # XP earned since reaching the current rank
    span: int           # XP between the current and the next rank (0 at the top)
    to_next: int        # XP still needed for the next rank (0 at the top)

    @property
    def percent(self) -> int:
        return 100 if not self.span else max(0, min(100, round(self.into_rank * 100 / self.span)))


class RankTable:
    def __init__(self, ranks: Sequence[Mapping[str, Any]]):
        ordered = sorted(ranks, key=lambda r: int(r["xp"]))
        self.ranks: Tuple[Rank, ...] = tuple(Rank(str(r["rank_id"]), str(r["title"]), int(r["xp"]), i)
                                             for i, r in enumerate(ordered, start=1))
        self._by_id = {r.rank_id: r for r in self.ranks}

    @classmethod
    def load(cls) -> "RankTable":
        return cls(load_json("ranks.json")["ranks"])

    def get(self, rank_id: Optional[str]) -> Optional[Rank]:
        return self._by_id.get(rank_id or "")

    def rank_for(self, xp: int) -> Rank:
        current = self.ranks[0]
        for r in self.ranks:
            if xp >= r.xp:
                current = r
        return current

    def resolve(self, xp: int, stored_rank_id: Optional[str] = None) -> Rank:
        """Rank for this XP, but never below a rank already held (ranks never go down)."""
        computed = self.rank_for(xp)
        held = self.get(stored_rank_id)
        return held if held and held.index > computed.index else computed

    def progress(self, xp: int, stored_rank_id: Optional[str] = None) -> RankProgress:
        rank = self.resolve(xp, stored_rank_id)
        nxt = self.ranks[rank.index] if rank.index < len(self.ranks) else None
        span = (nxt.xp - rank.xp) if nxt else 0
        return RankProgress(rank, nxt, xp, max(0, xp - rank.xp), span, max(0, nxt.xp - xp) if nxt else 0)

    def promotions(self, before: Rank, after: Rank) -> List[Rank]:
        """Every rank passed through when moving from `before` to `after` (for notifications)."""
        return [r for r in self.ranks if before.index < r.index <= after.index]


# ============================================================================ rewards
@dataclass(frozen=True)
class Action:
    key: str
    category: str       # evidence | finding | challenge | objective | contradiction | decision | accusation | completion
    case_id: str
    amount: int
    description: str
    ref: str = ""       # evidence / finding / challenge id, used for discovery logs
    extra: int = 0      # e.g. attempts needed to solve a challenge


class RewardTable:
    def __init__(self, raw: Mapping[str, Any]):
        self.raw = dict(raw)

    @classmethod
    def load(cls) -> "RewardTable":
        return cls(load_json("xp_rewards.json"))

    def evidence(self, critical: bool) -> int:
        return int(self.raw["evidence_discovered"]["critical" if critical else "standard"])

    def finding(self, significance: str) -> int:
        table = self.raw["finding_revealed"]
        return int(table.get(significance, table.get("supporting", 0)))

    def challenge(self, first_try: bool) -> int:
        return int(self.raw["challenge_solved"]["first_try" if first_try else "after_retry"])

    def completion_value(self, grade: str, outcome_class: str) -> int:
        table = self.raw["case_completion"]
        return int(table["grade"].get(grade, 0)) + int(table["outcome_bonus"].get(outcome_class, 0))

    def __getitem__(self, key: str) -> int:
        return int(self.raw[key])


def live_actions(ctx, inv: InvestigationState, ist: InteractionState, rewards: RewardTable) -> List[Action]:
    """Rewardable actions visible in the current state of one investigation (open or closed)."""
    case_id = inv.case_id
    critical = set(ctx.critical_evidence())
    out: List[Action] = []
    for ev_id in dict.fromkeys(inv.unlocked_evidence):          # dict.fromkeys: ordered, de-duplicated
        if ev_id in ctx.evidence:
            title = str(ctx.evidence[ev_id].get("title", ev_id))
            out.append(Action(f"evidence:{ev_id}", "evidence", case_id, rewards.evidence(ev_id in critical),
                              f"Evidence discovered: {title}", ev_id))
    for ev_id, finding_ids in ist.findings.items():
        for f_id in dict.fromkeys(finding_ids):
            if f_id in ctx.findings:
                _, significance, _ = ctx.findings[f_id]
                out.append(Action(f"finding:{f_id}", "finding", case_id, rewards.finding(significance),
                                  f"Finding uncovered ({significance})", f_id, extra=0))
    titles = {c["challenge_id"]: c.get("title", c["challenge_id"]) for c in ctx.challenges}
    for cid in dict.fromkeys(ist.challenges_solved):
        if cid not in titles:
            continue
        attempts = ist.challenge_attempts.get(cid, [])
        tries = next((i + 1 for i, a in enumerate(attempts) if a.get("correct")), max(1, len(attempts)))
        out.append(Action(f"challenge:{cid}", "challenge", case_id, rewards.challenge(tries == 1),
                          f"Lab challenge solved: {titles[cid]}" + ("" if tries == 1 else f" (attempt {tries})"), cid, tries))
    objectives = {o.objective_id: o.text for o in ctx.engine.scenario.objectives}
    for obj in dict.fromkeys(inv.completed_objectives):
        if obj in objectives:
            out.append(Action(f"objective:{case_id}:{obj}", "objective", case_id, rewards["objective_completed"],
                              f"Objective completed: {objectives[obj]}", obj))
    for c in ist.contradictions:
        cid = c.get("contradiction_id")
        if cid:
            out.append(Action(f"contradiction:{case_id}:{cid}", "contradiction", case_id, rewards["contradiction_proven"],
                              f"Contradiction proven: {c.get('title', cid)}", cid))
    return out


def evaluation_actions(evaluation, rewards: RewardTable) -> List[Action]:
    """Rewards that need the Phase 7 evaluation of a closed case (read-only use of its result)."""
    case_id = evaluation.case_id
    out: List[Action] = []
    decisions = evaluation.category("decisions")
    for item in (decisions.items if decisions and decisions.applicable else ()):
        if item.status == "done" and item.ref:
            out.append(Action(f"decision:{case_id}:{item.ref}", "decision", case_id, rewards["decision_supported"],
                              f"Decision backed by evidence: {item.label}", item.ref))
    objectives = evaluation.category("objectives")
    for item in (objectives.items if objectives else ()):
        if item.status == "done" and item.ref:          # derived objectives (scenario ones are paid live, same key)
            out.append(Action(f"objective:{case_id}:{item.ref}", "objective", case_id, rewards["objective_completed"],
                              f"Objective completed: {item.label}", item.ref))
    if evaluation.accusation_correct is True:
        out.append(Action(f"accusation:{case_id}", "accusation", case_id, rewards["correct_accusation"],
                          f"Correct accusation: {evaluation.accused_name}", evaluation.accused_id or ""))
    value = rewards.completion_value(evaluation.grade, evaluation.outcome_class)
    out.append(Action(f"completion:{case_id}:{value}", "completion", case_id, value,
                      f"Case {evaluation.case_number} closed — grade {evaluation.grade}, {evaluation.outcome_label.lower()}",
                      evaluation.ending_id))
    return out


def is_successful(evaluation, rules: Mapping[str, Any]) -> bool:
    """Successful investigation = not an excluded outcome and grade at least the configured minimum."""
    from engines.scoring_engine import GRADE_ORDER
    success = rules.get("success", {})
    if evaluation.outcome_class in set(success.get("exclude_outcomes", ["wrong_accusation", "cold_case"])):
        return False
    return GRADE_ORDER.index(evaluation.grade) <= GRADE_ORDER.index(success.get("min_grade", "D"))
