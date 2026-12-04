"""Phase 8 — XP rewards: correct amounts, paid once, nothing for incorrect actions, completion upgrades."""

from __future__ import annotations

from collections import Counter

from engines import evaluation_session as es
from engines import investigation_session as inv
from engines import lab_session
from engines import navigation as nav
from engines.xp_engine import RewardTable, evaluation_actions, live_actions
from tests.phase4_helpers import DATA
from tests.phase8_helpers import PATHS, Player, TempDBCase, success_path

REWARDS = RewardTable.load()


class RewardTableTests(TempDBCase):
    def test_rewards_are_configured_not_hardcoded(self):
        raw = REWARDS.raw
        self.assertEqual(REWARDS.evidence(True), raw["evidence_discovered"]["critical"])
        self.assertEqual(REWARDS.finding("key"), raw["finding_revealed"]["key"])
        self.assertEqual(REWARDS.challenge(False), raw["challenge_solved"]["after_retry"])
        self.assertEqual(REWARDS.completion_value("S", "solved_strong"),
                         raw["case_completion"]["grade"]["S"] + raw["case_completion"]["outcome_bonus"]["solved_strong"])
        custom = RewardTable({**raw, "evidence_discovered": {"critical": 999, "standard": 1}})
        p = Player()
        acts = {a.key: a.amount for a in live_actions(es.context_for(DATA, "case_001"), p.inv, p.ist, custom)}
        self.assertEqual(acts["evidence:ev_001_auth_log"], 999)

    def test_failed_investigations_are_worth_less_than_successful_ones(self):
        values = {cls: REWARDS.completion_value(g, cls) for g, cls in
                  (("S", "solved_strong"), ("B", "solved_consequences"), ("C", "solved_weak"), ("D", "cold_case"), ("F", "wrong_accusation"))}
        self.assertEqual(values["wrong_accusation"], 0)
        self.assertGreater(values["solved_strong"], values["solved_consequences"])
        self.assertGreater(values["solved_consequences"], values["solved_weak"])
        self.assertGreater(values["solved_weak"], values["cold_case"])


class AwardTests(TempDBCase):
    def test_initial_evidence_is_paid_once(self):
        p = Player()
        result = self.sync(p)
        self.assertEqual(result.xp_gained, 2 * REWARDS.evidence(True))     # auth log + phishing email are critical
        self.assertEqual(self.sync(p).xp_gained, 0)
        self.assertEqual(self.sync(p, force=True).xp_gained, 0)

    def test_every_action_type_is_rewarded_with_the_configured_amount(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=True)
        self.sync(p)
        cats = Counter(r["category"] for r in self.ledger())
        for cat in ("evidence", "finding", "challenge", "objective", "contradiction", "decision", "accusation", "completion", "achievement"):
            self.assertIn(cat, cats, cat)
        by_key = {r["action_key"]: r["amount"] for r in self.ledger()}
        self.assertEqual(by_key["challenge:c001_exit_ip"], REWARDS.challenge(True))
        self.assertEqual(by_key["accusation:case_001"], REWARDS["correct_accusation"])
        self.assertEqual(by_key["objective:case_001:obj_access"], REWARDS["objective_completed"])
        self.assertEqual(by_key[f"completion:case_001:{REWARDS.completion_value('S', 'solved_strong')}"],
                         REWARDS.completion_value("S", "solved_strong"))
        self.assertEqual(self.store.player()["total_xp"], sum(r["amount"] for r in self.ledger()))

    def test_no_duplicate_xp_for_reopening_navigation_or_resync(self):
        p = Player()
        p.choose(*PATHS["end_clean_sweep"][:1])
        p.examine("ev_001_auth_log", "f_001_exit")
        self.sync(p)
        total = self.store.player()["total_xp"]
        nav.init_state(p.session)
        for screen in ("vault", "hq", "lab", "handbook", "investigation", "profile"):
            nav.go_to(p.session, screen)
            self.assertEqual(self.sync(p, force=True).xp_gained, 0)
        p.ist.findings["ev_001_auth_log"].append("f_001_exit")              # a duplicate in state cannot pay twice
        self.assertEqual(self.sync(p, force=True).xp_gained, 0)
        self.assertEqual(self.store.player()["total_xp"], total)
        keys = [r["action_key"] for r in self.ledger()]
        self.assertEqual(len(keys), len(set(keys)))

    def test_incorrect_actions_earn_nothing(self):
        p = Player()
        for wrong in ("125", "200", "0"):
            lab_session.submit(p.session, DATA, "case_001", "c001_clean_count", wrong, p.ist.seq)
        self.sync(p)
        self.assertFalse([r for r in self.ledger() if r["category"] == "challenge"])
        lab_session.submit(p.session, DATA, "case_001", "c001_clean_count", "111", p.ist.seq)
        self.sync(p)
        row = next(r for r in self.ledger() if r["action_key"] == "challenge:c001_clean_count")
        self.assertEqual(row["amount"], REWARDS.challenge(False))            # solved after retries: reduced reward

    def test_wrong_accusation_gets_no_accusation_or_completion_xp(self):
        p = Player().play(PATHS["end_wrong_suspect"], thorough=False)
        self.sync(p)
        keys = {r["action_key"]: r["amount"] for r in self.ledger()}
        self.assertNotIn("accusation:case_001", keys)
        completion = [a for k, a in keys.items() if k.startswith("completion:case_001")]
        self.assertEqual(completion, [0])
        self.assertTrue(all(r["amount"] >= 0 for r in self.ledger()))

    def test_replay_does_not_duplicate_one_time_rewards(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=True)
        self.sync(p)
        total = self.store.player()["total_xp"]
        inv.restart(p.session, DATA, "case_001")
        p.play(PATHS["end_clean_sweep"], thorough=True)
        self.sync(p)
        self.assertEqual(self.store.player()["total_xp"], total)
        self.assertEqual(self.store.stats()["investigations_closed"], 2)        # but the attempt is recorded

    def test_better_replay_pays_only_the_upgrade(self):
        weak = Player().play(PATHS["end_money_lost"], thorough=False)
        self.sync(weak)
        weak_eval = es.stored(weak.session, "case_001")
        first = REWARDS.completion_value(weak_eval.grade, weak_eval.outcome_class)
        inv.restart(weak.session, DATA, "case_001")
        weak.play(PATHS["end_clean_sweep"], thorough=True)
        self.sync(weak)
        best = REWARDS.completion_value("S", "solved_strong")
        completion = [r for r in self.ledger() if r["category"] == "completion"]
        self.assertEqual(sum(r["amount"] for r in completion), best)
        self.assertEqual(completion[-1]["amount"], best - first)
        inv.restart(weak.session, DATA, "case_001")                             # a worse replay pays nothing more
        weak.play(PATHS["end_wrong_suspect"], thorough=False)
        self.sync(weak)
        self.assertEqual(sum(r["amount"] for r in self.ledger() if r["category"] == "completion"), best)

    def test_evaluation_actions_only_from_the_frozen_phase7_result(self):
        p = Player().play(PATHS["end_shaky_case"], thorough=False)
        r = es.stored(p.session, "case_001")
        acts = {a.key for a in evaluation_actions(r, REWARDS)}
        self.assertIn("accusation:case_001", acts)                              # right suspect named
        self.assertNotIn("decision:case_001:accusation_backed", acts)           # but not backed by the file
        self.assertTrue(any(k.startswith("completion:case_001:") for k in acts))

    def test_other_cases_award_xp(self):
        for case_id in ("case_002", "case_003", "case_004"):
            p = Player(case_id).play(success_path(case_id), thorough=True)
            gained = self.sync(p).xp_gained
            self.assertGreater(gained, 0, case_id)
            self.assertTrue(any(r["action_key"].startswith(f"completion:{case_id}") for r in self.ledger()))
