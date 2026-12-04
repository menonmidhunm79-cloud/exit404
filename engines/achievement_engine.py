"""
Achievement engine — definitions from data/progression/achievements.json and
condition checks against player metrics. Pure; no database, no Streamlit.

Condition: {"metric": <name>, "gte": <number>}. Metrics (computed by the
progress store from the database):

    always                    1
    cases_completed           distinct cases closed at least once
    cases_successful          distinct cases with a successful investigation
    evidence_discovered       distinct evidence items ever discovered
    evidence_examined         distinct evidence items with at least one finding revealed
    findings_revealed         distinct findings revealed
    challenges_solved         distinct Analysis Lab challenges solved
    contradictions_proven     distinct contradictions proven
    correct_accusations       closed attempts with the right suspect named
    cases_no_missed_critical  closed attempts that missed no critical evidence
    best_grade_index          best grade as a number (F=0 … S=5)
    s_grades                  closed attempts graded S
    rank_index                current rank position (1 = first rank)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from engines.xp_engine import load_json

METRICS: Tuple[str, ...] = (
    "always", "cases_completed", "cases_successful", "evidence_discovered", "evidence_examined", "findings_revealed",
    "challenges_solved", "contradictions_proven", "correct_accusations", "cases_no_missed_critical", "best_grade_index",
    "s_grades", "rank_index",
)
ICONS: Tuple[str, ...] = ("ach_badge", "ach_case", "ach_clock", "ach_eye", "ach_network", "ach_shield")


@dataclass(frozen=True)
class Achievement:
    achievement_id: str
    name: str
    description: str
    icon: str
    xp: int
    metric: str
    target: float
    enabled: bool = True
    note: str = ""

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "Achievement":
        cond = d.get("condition") or {}
        return cls(str(d.get("achievement_id", "")), str(d.get("name", "")), str(d.get("description", "")),
                   str(d.get("icon", "ach_badge")), int(d.get("xp", 0)), str(cond.get("metric", "")),
                   float(cond.get("gte", 1)), bool(d.get("enabled", True)), str(d.get("note", "")))

    def met(self, metrics: Mapping[str, float]) -> bool:
        return self.enabled and float(metrics.get(self.metric, 0)) >= self.target

    def progress(self, metrics: Mapping[str, float]) -> Tuple[float, float]:
        return min(float(metrics.get(self.metric, 0)), self.target), self.target


class AchievementBook:
    def __init__(self, raw: Sequence[Mapping[str, Any]]):
        self.all: Tuple[Achievement, ...] = tuple(Achievement.from_dict(a) for a in raw)
        self._by_id = {a.achievement_id: a for a in self.all}

    @classmethod
    def load(cls) -> "AchievementBook":
        return cls(load_json("achievements.json")["achievements"])

    @property
    def active(self) -> List[Achievement]:
        return [a for a in self.all if a.enabled]

    def get(self, achievement_id: str) -> Optional[Achievement]:
        return self._by_id.get(achievement_id)

    def newly_met(self, metrics: Mapping[str, float], unlocked: Iterable[str]) -> List[Achievement]:
        have = set(unlocked)
        return [a for a in self.active if a.achievement_id not in have and a.met(metrics)]


def validate_achievements(raw: Mapping[str, Any], rank_count: int) -> List[str]:
    errors: List[str] = []
    ids: List[str] = []
    for i, a in enumerate(raw.get("achievements", [])):
        where = f"achievement {i + 1} ('{a.get('achievement_id')}')"
        ids.append(a.get("achievement_id"))
        for key in ("achievement_id", "name", "description", "icon", "condition"):
            if not a.get(key):
                errors.append(f"{where}: missing '{key}'")
        cond = a.get("condition") or {}
        if cond.get("metric") not in METRICS:
            errors.append(f"{where}: unknown metric '{cond.get('metric')}'")
        if not isinstance(cond.get("gte", 1), (int, float)) or cond.get("gte", 1) < 0:
            errors.append(f"{where}: 'gte' must be a non-negative number")
        if cond.get("metric") == "rank_index" and cond.get("gte", 1) > rank_count:
            errors.append(f"{where}: rank_index {cond.get('gte')} is above the top rank ({rank_count})")
        if a.get("icon") not in ICONS:
            errors.append(f"{where}: icon must be one of {ICONS}")
        if not isinstance(a.get("xp", 0), int) or a.get("xp", 0) < 0:
            errors.append(f"{where}: xp must be a non-negative integer")
    for dup in sorted({x for x in ids if ids.count(x) > 1 and x}):
        errors.append(f"duplicate achievement_id '{dup}'")
    return errors
