"""Phase 9 — cross-module integration: unlock rule, full four-case campaign with restarts, data flow between systems."""

from __future__ import annotations

import json

import config
from engines import evaluation_session as es
from engines import save_manager
from engines.data_loader import load_game_data
from engines import progression_session as ps
from tests.phase4_helpers import DATA
from tests.phase7_helpers import Player
from tests.phase8_helpers import PATHS, TempDBCase, cold_path, success_path

ORDER = ("case_001", "case_002", "case_003", "case_004")


class UnlockRuleTests(TempDBCase):
    def statuses(self):
        data = load_game_data()
        ps.apply_case_unlocks(data, self.store)
        return {c: data.cases[c]["status"] for c in ORDER}

    def test_rule_data_matches_the_intended_chain(self):
        rules = json.loads((config.PROGRESSION_DIR / "progression.json").read_text(encoding="utf-8"))["case_unlocks"]
        self.assertEqual({k: v["requires_completed"] for k, v in rules.items()},
                         {"case_002": ["case_001"], "case_003": ["case_001", "case_002"],
                          "case_004": ["case_001", "case_002", "case_003"]})
        self.assertEqual(DATA.cases["case_001"]["status"], "available")
        for case_id in ORDER[1:]:
            self.assertEqual(DATA.cases[case_id]["status"], "locked", case_id)

    def test_each_case_opens_only_after_all_earlier_cases_close(self):
        self.assertEqual(self.statuses(), dict(zip(ORDER, ("available", "locked", "locked", "locked"))))
        for i, case_id in enumerate(ORDER):
            path = PATHS["end_cold_case"] if case_id == "case_001" else cold_path(case_id)
            self.sync(Player(case_id).play(path, thorough=False))
            expected = ["available"] * (i + 2) + ["locked"] * (len(ORDER) - i - 2)
            self.assertEqual(list(self.statuses().values()), expected[:4], case_id)

    def test_an_open_unfinished_case_does_not_unlock_the_next(self):
        p = Player("case_001").play(PATHS["end_clean_sweep"][:3])
        self.sync(p)
        self.assertEqual(self.statuses()["case_002"], "locked")

    def test_case_already_played_is_never_locked_again(self):
        """A player who started Case 002 before the rule existed keeps access to it and its save."""
        p = Player("case_002").play(success_path("case_002")[:1])
        self.sync(p)
        save_manager.save(self.store, p.session, DATA, "case_002")
        self.assertIn("case_002", self.store.unlocked_cases())
        self.assertEqual(self.statuses()["case_002"], "available")
        self.assertEqual(self.statuses()["case_003"], "locked")


class CampaignTests(TempDBCase):
    """All four cases, an application restart between each, nothing paid twice, nothing lost."""

    def test_four_case_campaign_with_restarts(self):
        totals, ranks = [], []
        for case_id in ORDER:
            path = PATHS["end_clean_sweep"] if case_id == "case_001" else success_path(case_id)
            p = Player(case_id).play(path[:1])
            self.sync(p)
            save_manager.save(self.store, p.session, DATA, case_id)
            before = (p.inv.step, sorted(p.inv.unlocked_evidence), {k: sorted(v) for k, v in p.ist.findings.items()})

            store = self.reopen()                                      # restart
            resumed = Player(case_id)
            save_manager.restore(resumed.session, DATA, case_id, save_manager.load(store, DATA, case_id))
            self.assertEqual(before, (resumed.inv.step, sorted(resumed.inv.unlocked_evidence),
                                      {k: sorted(v) for k, v in resumed.ist.findings.items()}))
            xp_resumed = ps.sync(resumed.session, DATA, store, force=True).xp_gained
            self.assertEqual(xp_resumed, 0, f"{case_id}: resuming paid XP again")

            resumed.play(path[1:])
            self.assertTrue(resumed.inv.is_complete)
            ps.sync(resumed.session, DATA, store)
            totals.append(store.player()["total_xp"])
            ranks.append(store.player()["rank_id"])
            self.assertEqual(store.consistency(), [])

        self.assertEqual(sorted(self.store.completed_cases()), list(ORDER))
        self.assertEqual(totals, sorted(totals))                              # XP only ever grows
        rank_ids = [r.rank_id for r in self.store.ranks.ranks]
        self.assertEqual([rank_ids.index(r) for r in ranks], sorted(rank_ids.index(r) for r in ranks))  # never drops
        keys = [r["action_key"] for r in self.ledger()]
        self.assertEqual(len(keys), len(set(keys)))
        history = self.store.history(limit=20)
        self.assertEqual({h["case_id"] for h in history if h.get("status") == "completed"}, set(ORDER))

        final = self.reopen()
        self.assertEqual(final.player()["total_xp"], totals[-1])
        for case_id in ORDER:
            self.assertTrue(save_manager.load(final, DATA, case_id)["investigation"].is_complete)


class DataFlowTests(TempDBCase):
    def test_examination_and_lab_flow_into_evaluation_and_xp(self):
        thorough = Player("case_001").play(PATHS["end_clean_sweep"])
        minimal = Player("case_001").play(PATHS["end_clean_sweep"], thorough=False)
        rt, rm = thorough.report(), minimal.report()
        self.assertGreater(rt.category("analysis").score, rm.category("analysis").score)
        self.assertGreater(rt.category("evidence").score, rm.category("evidence").score)
        self.assertGreater(rt.final_score, rm.final_score)
        first = self.sync(thorough)
        cats = {r["category"] for r in self.ledger()}
        self.assertTrue({"evidence", "finding", "challenge"} <= cats, cats)
        self.assertGreater(first.xp_gained, 0)

    def test_completion_reward_uses_the_stored_phase7_result(self):
        p = Player("case_001").play(PATHS["end_wrong_suspect"])
        self.sync(p)
        report = es.report_for(p.session, DATA, "case_001")
        self.assertEqual(report.grade, "F")
        completion = [r for r in self.ledger() if r["action_key"].startswith("completion:")]
        self.assertTrue(all(r["amount"] == 0 for r in completion) or not completion, completion)
        self.assertFalse([r for r in self.ledger() if r["action_key"].startswith("accusation:")])
