"""
Progression engine — the player's persistent progress in SQLite.

ProgressStore turns game state into durable records, atomically:

    record(...)  one transaction per sync:
        case attempts (started / completed + the frozen Phase 7 evaluation)
        discovery logs (evidence, findings, Lab challenges) — first time only
        XP ledger rows — INSERT OR IGNORE on a UNIQUE action key, so nothing is paid twice
        case-completion XP — paid as an *upgrade* to the best result for that case
        total XP and rank — recomputed from the ledger; rank never goes down
        achievements — unlocked once, with their XP reward, until nothing new is met

Reading helpers feed the Profile, HQ, Case Library and Investigation screens.
No Streamlit import. Database errors surface as PersistenceError.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from engines.achievement_engine import Achievement, AchievementBook
from engines.database import Database, PersistenceError, now_iso
from engines.scoring_engine import GRADE_ORDER
from engines.xp_engine import Action, Rank, RankProgress, RankTable, RewardTable, evaluation_actions, is_successful, live_actions, load_json

GRADE_VALUE = {g: len(GRADE_ORDER) - 1 - i for i, g in enumerate(GRADE_ORDER)}     # S=5 … F=0


@dataclass
class SyncResult:
    xp_gained: int = 0
    entries: List[Tuple[str, int]] = field(default_factory=list)        # (description, amount) newly paid
    promotions: List[Rank] = field(default_factory=list)
    achievements: List[Achievement] = field(default_factory=list)
    total_xp: int = 0
    rank: Optional[Rank] = None

    @property
    def changed(self) -> bool:
        return bool(self.entries or self.promotions or self.achievements)


@dataclass(frozen=True)
class CaseRecord:
    case_id: str
    attempts: int
    completed: int
    successful: int
    best_grade: Optional[str]
    best_score: Optional[int]
    max_score: Optional[int]
    best_percent: Optional[int]
    best_ending: Optional[str]
    in_progress: bool
    last_played: Optional[str]
    solved: int = 0            # completed attempts that named the right suspect (outcome class solved_*)

    @property
    def status(self) -> str:
        if self.solved:
            return "solved"
        if self.successful:
            return "completed"
        if self.completed:
            return "closed"
        return "in_progress" if self.attempts else "new"


class ProgressStore:
    def __init__(self, db: Database, *, ranks: Optional[RankTable] = None, rewards: Optional[RewardTable] = None,
                 achievements: Optional[AchievementBook] = None, rules: Optional[Mapping[str, Any]] = None,
                 player: Optional[Mapping[str, Any]] = None):
        self.db = db
        self.ranks = ranks or RankTable.load()
        self.rewards = rewards or RewardTable.load()
        self.achievements = achievements or AchievementBook.load()
        self.rules = dict(rules or load_json("progression.json"))
        profile = dict(player or {})
        self.player_id = str(self.rules.get("player_id") or profile.get("player_id") or "det_0404")
        self._profile = profile
        self.ensure_player()

    # ------------------------------------------------------------------ player
    def ensure_player(self) -> None:
        with self.db.transaction() as conn:
            exists = conn.execute("SELECT 1 FROM players WHERE player_id = ?", (self.player_id,)).fetchone()
            if exists:
                return
            ts = now_iso()
            conn.execute("INSERT INTO players (player_id, display_name, callsign, total_xp, rank_id, created_at, updated_at) "
                         "VALUES (?, ?, ?, 0, ?, ?, ?)",
                         (self.player_id, str(self._profile.get("display_name", "Detective")),
                          str(self._profile.get("callsign", "")), self.ranks.ranks[0].rank_id, ts, ts))
            conn.execute("INSERT OR IGNORE INTO rank_history (player_id, rank_id, total_xp, reached_at) VALUES (?, ?, 0, ?)",
                         (self.player_id, self.ranks.ranks[0].rank_id, ts))
            self._unlock_achievements(conn, SyncResult())

    def player(self) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM players WHERE player_id = ?", (self.player_id,))
        return dict(row) if row else {}

    def rank_progress(self) -> RankProgress:
        p = self.player()
        return self.ranks.progress(int(p.get("total_xp", 0)), p.get("rank_id"))

    # ------------------------------------------------------------------ recording
    def record(self, cases: Sequence[Tuple[Any, Any, Any, Any]], active_case: Optional[str] = None) -> SyncResult:
        """
        cases: (ctx, investigation, interactions, evaluation-or-None) for every investigation in the session.
        All-or-nothing: any error rolls the whole sync back.
        """
        result = SyncResult()
        with self.db.transaction() as conn:
            before = self._player_row(conn)
            for ctx, inv, ist, evaluation in cases:
                self._record_attempt(conn, inv, evaluation)
                actions = live_actions(ctx, inv, ist, self.rewards)
                self._record_logs(conn, ctx, actions)
                for action in actions:
                    self._pay(conn, action, result)
                if evaluation is not None:
                    for action in evaluation_actions(evaluation, self.rewards):
                        if action.category == "completion":
                            self._pay_completion(conn, action, result)
                        else:
                            self._pay(conn, action, result)
            if active_case:
                conn.execute("UPDATE players SET last_active_case = ? WHERE player_id = ?", (active_case, self.player_id))
            self._update_rank(conn, before, result)
            self._unlock_achievements(conn, result)
            after = self._player_row(conn)
            result.total_xp = int(after["total_xp"])
            result.rank = self.ranks.get(after["rank_id"])
            result.xp_gained = result.total_xp - int(before["total_xp"])
        return result

    def _player_row(self, conn: sqlite3.Connection) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM players WHERE player_id = ?", (self.player_id,)).fetchone()
        if row is None:
            raise PersistenceError("Player record missing")
        return row

    def _record_attempt(self, conn, inv, evaluation) -> None:
        attempt_id = f"{self.player_id}:{inv.case_id}:{inv.started_at}"
        ts = now_iso()
        conn.execute("INSERT OR IGNORE INTO case_attempts (attempt_id, player_id, case_id, run_id, status, started_at, updated_at) "
                     "VALUES (?, ?, ?, ?, 'in_progress', ?, ?)", (attempt_id, self.player_id, inv.case_id, inv.started_at, ts, ts))
        # One open playthrough per case: an unfinished earlier run that was replaced (replay) is marked abandoned;
        # restoring an older save re-activates its run.
        conn.execute("UPDATE case_attempts SET status = 'in_progress' WHERE attempt_id = ? AND status = 'abandoned'", (attempt_id,))
        conn.execute("UPDATE case_attempts SET status = 'abandoned', updated_at = ? WHERE player_id = ? AND case_id = ? "
                     "AND attempt_id != ? AND status = 'in_progress'", (ts, self.player_id, inv.case_id, attempt_id))
        if evaluation is None:
            conn.execute("UPDATE case_attempts SET updated_at = ? WHERE attempt_id = ? AND status = 'in_progress'", (ts, attempt_id))
            return
        # A completed attempt is written once; the evaluation is frozen (Phase 7), so it is never overwritten.
        conn.execute(
            "UPDATE case_attempts SET status = 'completed', completed_at = ?, updated_at = ?, ending_id = ?, ending_title = ?, "
            "outcome_class = ?, grade = ?, final_score = ?, max_score = ?, percent = ?, accuracy_correct = ?, accuracy_total = ?, "
            "accusation_correct = ?, successful = ?, missed_critical = ?, evaluation_json = ? "
            "WHERE attempt_id = ? AND status = 'in_progress'",
            (ts, ts, evaluation.ending_id, evaluation.ending_title, evaluation.outcome_class, evaluation.grade, evaluation.final_score,
             evaluation.max_score, evaluation.percent, evaluation.accuracy_correct, evaluation.accuracy_total,
             None if evaluation.accusation_correct is None else int(evaluation.accusation_correct),
             int(is_successful(evaluation, self.rules)), len(evaluation.missed_critical),
             json.dumps(evaluation.to_dict(), ensure_ascii=False), attempt_id))

    def _record_logs(self, conn, ctx, actions: Iterable[Action]) -> None:
        ts = now_iso()
        for a in actions:
            if a.category == "evidence":
                conn.execute("INSERT OR IGNORE INTO evidence_log (player_id, evidence_id, case_id, first_at) VALUES (?, ?, ?, ?)",
                             (self.player_id, a.ref, a.case_id, ts))
            elif a.category == "finding":
                conn.execute("INSERT OR IGNORE INTO examination_log (player_id, finding_id, evidence_id, case_id, first_at) "
                             "VALUES (?, ?, ?, ?, ?)", (self.player_id, a.ref, ctx.findings[a.ref][0], a.case_id, ts))
            elif a.category == "challenge":
                conn.execute("INSERT OR IGNORE INTO lab_log (player_id, challenge_id, case_id, attempts, first_at) VALUES (?, ?, ?, ?, ?)",
                             (self.player_id, a.ref, a.case_id, max(1, a.extra), ts))

    def _pay(self, conn, action: Action, result: SyncResult) -> bool:
        if action.amount < 0:
            return False
        cur = conn.execute("INSERT OR IGNORE INTO xp_ledger (player_id, action_key, category, case_id, amount, description, created_at) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (self.player_id, action.key, action.category, action.case_id, action.amount, action.description, now_iso()))
        if cur.rowcount:
            result.entries.append((action.description, action.amount))
            return True
        return False

    def _pay_completion(self, conn, action: Action, result: SyncResult) -> None:
        """Completion XP = value of the best result for the case; a better replay pays only the difference."""
        paid = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM xp_ledger WHERE player_id = ? AND category = 'completion' AND case_id = ?",
                            (self.player_id, action.case_id)).fetchone()[0]
        exists = conn.execute("SELECT 1 FROM xp_ledger WHERE player_id = ? AND action_key = ?", (self.player_id, action.key)).fetchone()
        if exists:
            return
        delta = int(action.amount) - int(paid)
        upgrade = paid > 0 and delta > 0
        if delta <= 0 and paid > 0:
            return
        desc = action.description + (" (improved result)" if upgrade else "")
        self._pay(conn, Action(action.key, "completion", action.case_id, max(0, delta), desc, action.ref), result)

    def _update_rank(self, conn, before_row, result: SyncResult) -> None:
        total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM xp_ledger WHERE player_id = ?", (self.player_id,)).fetchone()[0]
        old_rank = self.ranks.get(before_row["rank_id"]) or self.ranks.ranks[0]
        current_row = self._player_row(conn)
        held = self.ranks.get(current_row["rank_id"]) or old_rank
        new_rank = self.ranks.resolve(int(total), held.rank_id)
        ts = now_iso()
        for r in self.ranks.promotions(held, new_rank):
            conn.execute("INSERT OR IGNORE INTO rank_history (player_id, rank_id, total_xp, reached_at) VALUES (?, ?, ?, ?)",
                         (self.player_id, r.rank_id, int(total), ts))
            if r not in result.promotions:
                result.promotions.append(r)
        conn.execute("UPDATE players SET total_xp = ?, rank_id = ?, updated_at = ? WHERE player_id = ?",
                     (int(total), new_rank.rank_id, ts, self.player_id))

    def _unlock_achievements(self, conn, result: SyncResult) -> None:
        for _ in range(len(self.achievements.all) + 1):           # rewards can raise rank → more unlocks; bounded
            unlocked = {r[0] for r in conn.execute("SELECT achievement_id FROM achievements_unlocked WHERE player_id = ?", (self.player_id,))}
            new = self.achievements.newly_met(self._metrics(conn), unlocked)
            if not new:
                return
            before = self._player_row(conn)
            for a in new:
                conn.execute("INSERT OR IGNORE INTO achievements_unlocked (player_id, achievement_id, xp_reward, unlocked_at) VALUES (?, ?, ?, ?)",
                             (self.player_id, a.achievement_id, a.xp, now_iso()))
                result.achievements.append(a)
                self._pay(conn, Action(f"achievement:{a.achievement_id}", "achievement", "", a.xp, f"Achievement unlocked: {a.name}"), result)
            self._update_rank(conn, before, result)

    # ------------------------------------------------------------------ metrics & reading
    def _metrics(self, conn) -> Dict[str, float]:
        def scalar(sql: str) -> int:
            return int(conn.execute(sql, (self.player_id,)).fetchone()[0] or 0)
        best = conn.execute("SELECT grade FROM case_attempts WHERE player_id = ? AND status = 'completed' AND grade IS NOT NULL",
                            (self.player_id,)).fetchall()
        player = self._player_row(conn)
        rank = self.ranks.get(player["rank_id"]) or self.ranks.ranks[0]
        return {
            "always": 1,
            "cases_completed": scalar("SELECT COUNT(DISTINCT case_id) FROM case_attempts WHERE player_id = ? AND status = 'completed'"),
            "cases_successful": scalar("SELECT COUNT(DISTINCT case_id) FROM case_attempts WHERE player_id = ? AND successful = 1"),
            "evidence_discovered": scalar("SELECT COUNT(*) FROM evidence_log WHERE player_id = ?"),
            "evidence_examined": scalar("SELECT COUNT(DISTINCT evidence_id) FROM examination_log WHERE player_id = ?"),
            "findings_revealed": scalar("SELECT COUNT(*) FROM examination_log WHERE player_id = ?"),
            "challenges_solved": scalar("SELECT COUNT(*) FROM lab_log WHERE player_id = ?"),
            "contradictions_proven": scalar("SELECT COUNT(*) FROM xp_ledger WHERE player_id = ? AND category = 'contradiction'"),
            "correct_accusations": scalar("SELECT COUNT(*) FROM case_attempts WHERE player_id = ? AND accusation_correct = 1"),
            "cases_no_missed_critical": scalar("SELECT COUNT(*) FROM case_attempts WHERE player_id = ? AND status = 'completed' AND missed_critical = 0"),
            "best_grade_index": max([GRADE_VALUE.get(r[0], 0) for r in best] or [0]) if best else 0,
            "s_grades": scalar("SELECT COUNT(*) FROM case_attempts WHERE player_id = ? AND grade = 'S'"),
            "rank_index": rank.index,
        }

    def metrics(self) -> Dict[str, float]:
        with self.db.transaction() as conn:
            return self._metrics(conn)

    def stats(self) -> Dict[str, Any]:
        """Lifetime numbers for the Profile and HQ."""
        m = self.metrics()
        pid = (self.player_id,)
        attempts = self.db.one("SELECT COUNT(*) AS n, SUM(CASE WHEN successful = 1 THEN 1 ELSE 0 END) AS ok, "
                               "SUM(CASE WHEN successful = 0 THEN 1 ELSE 0 END) AS bad, SUM(accuracy_correct) AS ac, "
                               "SUM(accuracy_total) AS at FROM case_attempts WHERE player_id = ? AND status = 'completed'", pid)
        started = self.db.one("SELECT COUNT(DISTINCT case_id) AS n FROM case_attempts WHERE player_id = ?", pid)
        unlocked = self.db.one("SELECT COUNT(*) AS n FROM achievements_unlocked WHERE player_id = ?", pid)
        total_acc = int(attempts["at"] or 0)
        return {
            "cases_started": int(started["n"] or 0),
            "cases_completed": int(m["cases_completed"]),
            "investigations_closed": int(attempts["n"] or 0),
            "successful_investigations": int(attempts["ok"] or 0),
            "failed_investigations": int(attempts["bad"] or 0),
            "evidence_discovered": int(m["evidence_discovered"]),
            "evidence_examined": int(m["evidence_examined"]),
            "findings_revealed": int(m["findings_revealed"]),
            "challenges_solved": int(m["challenges_solved"]),
            "achievements_unlocked": int(unlocked["n"] or 0),
            "achievements_total": len(self.achievements.active),
            "accuracy_pct": round(int(attempts["ac"] or 0) * 100 / total_acc) if total_acc else None,
        }

    def history(self, limit: int = 10, include_abandoned: bool = True) -> List[Dict[str, Any]]:
        rows = self.db.query("SELECT case_id, status, started_at, updated_at, completed_at, ending_title, outcome_class, grade, "
                             "final_score, max_score, percent, successful FROM case_attempts WHERE player_id = ? "
                             + ("" if include_abandoned else "AND status != 'abandoned' ")
                             + "ORDER BY updated_at DESC, started_at DESC LIMIT ?", (self.player_id, int(limit)))
        return [dict(r) for r in rows]

    def case_records(self, case_ids: Iterable[str]) -> Dict[str, CaseRecord]:
        out = {}
        for case_id in case_ids:
            agg = self.db.one("SELECT COUNT(*) AS n, SUM(status = 'completed') AS done, SUM(successful = 1) AS ok, "
                              "SUM(status = 'in_progress') AS open, MAX(updated_at) AS last, "
                              "SUM(status = 'completed' AND outcome_class LIKE 'solved%') AS solved FROM case_attempts "
                              "WHERE player_id = ? AND case_id = ?", (self.player_id, case_id))
            best = self.db.one("SELECT grade, final_score, max_score, percent, ending_title FROM case_attempts WHERE player_id = ? "
                               "AND case_id = ? AND status = 'completed' ORDER BY final_score DESC, completed_at ASC LIMIT 1",
                               (self.player_id, case_id))
            grades = [r["grade"] for r in self.db.query("SELECT grade FROM case_attempts WHERE player_id = ? AND case_id = ? "
                                                         "AND status = 'completed'", (self.player_id, case_id))]
            best_grade = max(grades, key=lambda g: GRADE_VALUE.get(g, -1)) if grades else None
            out[case_id] = CaseRecord(case_id, int(agg["n"] or 0), int(agg["done"] or 0), int(agg["ok"] or 0), best_grade,
                                      best["final_score"] if best else None, best["max_score"] if best else None,
                                      best["percent"] if best else None, best["ending_title"] if best else None,
                                      bool(agg["open"]), agg["last"], int(agg["solved"] or 0))
        return out

    def achievement_status(self) -> List[Dict[str, Any]]:
        unlocked = {r["achievement_id"]: r["unlocked_at"] for r in
                    self.db.query("SELECT achievement_id, unlocked_at FROM achievements_unlocked WHERE player_id = ?", (self.player_id,))}
        metrics = self.metrics()
        out = []
        for a in self.achievements.active:
            have, need = a.progress(metrics)
            out.append({"achievement": a, "unlocked_at": unlocked.get(a.achievement_id), "progress": have, "target": need})
        return out

    def recent_achievements(self, limit: int = 4) -> List[Dict[str, Any]]:
        rows = self.db.query("SELECT achievement_id, unlocked_at FROM achievements_unlocked WHERE player_id = ? "
                             "ORDER BY unlocked_at DESC, rowid DESC LIMIT ?", (self.player_id, int(limit)))
        return [{"achievement": self.achievements.get(r["achievement_id"]), "unlocked_at": r["unlocked_at"]}
                for r in rows if self.achievements.get(r["achievement_id"])]

    def recent_xp(self, limit: int = 6) -> List[Dict[str, Any]]:
        rows = self.db.query("SELECT description, amount, category, created_at FROM xp_ledger WHERE player_id = ? AND amount > 0 "
                             "ORDER BY entry_id DESC LIMIT ?", (self.player_id, int(limit)))
        return [dict(r) for r in rows]

    def completed_cases(self) -> List[str]:
        return [r["case_id"] for r in self.db.query("SELECT DISTINCT case_id FROM case_attempts WHERE player_id = ? AND status = 'completed'",
                                                    (self.player_id,))]

    def unlocked_cases(self) -> List[str]:
        """Cases whose progression unlock rule is met (close earlier cases to unlock later ones)."""
        done = set(self.completed_cases())
        # A case the player has already played stays open even if the rules later become stricter,
        # so tightening an unlock rule can never strand existing saves or history (Phase 9).
        played = {r["case_id"] for r in self.db.query("SELECT DISTINCT case_id FROM case_attempts WHERE player_id = ?",
                                                      (self.player_id,))}
        return [cid for cid, rule in dict(self.rules.get("case_unlocks", {})).items()
                if set(rule.get("requires_completed", [])) <= done or cid in played]

    def consistency(self) -> List[str]:
        """Invariants between XP, ranks, achievements and history (empty list = consistent)."""
        problems = []
        p = self.player()
        ledger = self.db.one("SELECT COALESCE(SUM(amount), 0) AS s FROM xp_ledger WHERE player_id = ?", (self.player_id,))["s"]
        if int(p["total_xp"]) != int(ledger):
            problems.append(f"total_xp {p['total_xp']} != ledger {ledger}")
        if self.ranks.rank_for(int(p["total_xp"])).index > (self.ranks.get(p["rank_id"]) or self.ranks.ranks[0]).index:
            problems.append("rank below the XP threshold")
        for row in self.db.query("SELECT achievement_id FROM achievements_unlocked WHERE player_id = ?", (self.player_id,)):
            if not self.db.one("SELECT 1 FROM xp_ledger WHERE player_id = ? AND action_key = ?", (self.player_id, f"achievement:{row[0]}")):
                problems.append(f"achievement {row[0]} without its ledger entry")
        return problems
