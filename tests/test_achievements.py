"""Phase 8 — achievements: definitions, conditions, unlock once, persistence, rewards."""

from __future__ import annotations

import copy

from engines.achievement_engine import METRICS, AchievementBook, validate_achievements
from engines import progression_session as ps
from engines.progression_engine import ProgressStore
from engines.xp_engine import load_json
from tests.phase4_helpers import DATA
from tests.phase8_helpers import PATHS, Player, TempDBCase, success_path

BOOK = AchievementBook.load()
RAW = load_json("achievements.json")


class DefinitionTests(TempDBCase):
    def test_definitions_are_valid_and_complete(self):
        self.assertEqual(validate_achievements(RAW, 8), [])
        ids = [a.achievement_id for a in BOOK.all]
        self.assertEqual(len(ids), len(set(ids)))
        for a in BOOK.active:
            self.assertTrue(a.name and a.description and a.icon and a.metric in METRICS)
        names = {a.name for a in BOOK.active}
        for wanted in ("First Blood", "Evidence Hunter", "Detail Detective", "Digital Analyst", "Sharp Mind",
                       "Perfect Investigation", "Case Closer", "Master Investigator"):
            self.assertIn(wanted, names)

    def test_original_placeholder_ids_are_kept(self):
        ids = {a.achievement_id for a in BOOK.all}
        for original in ("ach_badge_issued", "ach_first_case", "ach_sharp_eye", "ach_clean_record", "ach_against_clock", "ach_network_ghost"):
            self.assertIn(original, ids)
        self.assertFalse(BOOK.get("ach_against_clock").enabled)               # needs timing, which is not implemented
        self.assertNotIn("ach_against_clock", {a.achievement_id for a in BOOK.active})

    def test_validation_catches_bad_definitions(self):
        raw = copy.deepcopy(RAW)
        raw["achievements"][1]["achievement_id"] = raw["achievements"][0]["achievement_id"]
        raw["achievements"][2]["condition"] = {"metric": "luck", "gte": 1}
        raw["achievements"][3]["icon"] = "missing"
        raw["achievements"][4]["xp"] = -1
        raw["achievements"][5]["condition"] = {"metric": "rank_index", "gte": 99}
        text = "\n".join(validate_achievements(raw, 8))
        for fragment in ("duplicate achievement_id", "unknown metric 'luck'", "icon must be one of", "xp must be", "above the top rank"):
            self.assertIn(fragment, text)

    def test_conditions(self):
        a = BOOK.get("ach_digital_analyst")
        self.assertFalse(a.met({"challenges_solved": a.target - 1}))
        self.assertTrue(a.met({"challenges_solved": a.target}))
        self.assertEqual(a.progress({"challenges_solved": 99}), (a.target, a.target))


class UnlockTests(TempDBCase):
    def unlocked(self):
        return {r["achievement_id"] for r in self.store.db.query("SELECT achievement_id FROM achievements_unlocked")}

    def test_badge_issued_on_enlistment(self):
        self.assertEqual(self.unlocked(), {"ach_badge_issued"})

    def test_first_case_and_quality_achievements(self):
        p = Player().play(PATHS["end_cold_case"], thorough=False)
        result = self.sync(p)
        self.assertIn("ach_first_case", {a.achievement_id for a in result.achievements})
        self.assertNotIn("ach_clean_record", self.unlocked())                 # nobody named
        self.assertNotIn("ach_sharp_mind", self.unlocked())
        q = Player().play(PATHS["end_clean_sweep"], thorough=True)
        self.sync(q)
        for a in ("ach_clean_record", "ach_sharp_mind", "ach_perfect_investigation", "ach_sharp_eye", "ach_truth_seeker", "ach_detail_detective"):
            self.assertIn(a, self.unlocked(), a)

    def test_wrong_accusation_does_not_unlock_success_achievements(self):
        p = Player().play(PATHS["end_wrong_suspect"], thorough=True)
        self.sync(p)
        self.assertNotIn("ach_clean_record", self.unlocked())
        self.assertNotIn("ach_perfect_investigation", self.unlocked())
        self.assertNotIn("ach_case_closer", self.unlocked())

    def test_awarded_once_with_reward_once(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=True)
        first = self.sync(p)
        again = self.sync(p, force=True)
        self.assertTrue(first.achievements)
        self.assertEqual(again.achievements, [])
        rows = self.store.db.query("SELECT achievement_id, COUNT(*) AS n FROM achievements_unlocked GROUP BY achievement_id")
        self.assertTrue(all(r["n"] == 1 for r in rows))
        for a in first.achievements:
            ledger = self.store.db.query("SELECT amount FROM xp_ledger WHERE action_key = ?", (f"achievement:{a.achievement_id}",))
            self.assertEqual([r["amount"] for r in ledger], [a.xp])

    def test_unlocked_achievements_persist_and_stay_unlocked(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=True)
        self.sync(p)
        have = self.unlocked()
        store = self.reopen()
        self.assertEqual({r["achievement_id"] for r in store.db.query("SELECT achievement_id FROM achievements_unlocked")}, have)
        statuses = {e["achievement"].achievement_id: e["unlocked_at"] for e in store.achievement_status()}
        self.assertTrue(all(statuses[a] for a in have if a in statuses))
        # A later, worse result never re-locks anything.
        q = Player().play(PATHS["end_wrong_suspect"], thorough=False)
        ps.sync(q.session, DATA, store)
        self.assertTrue(have <= {r["achievement_id"] for r in store.db.query("SELECT achievement_id FROM achievements_unlocked")})

    def test_full_career_unlocks_everything_including_master(self):
        for case_id, path in (("case_001", PATHS["end_clean_sweep"]), ("case_002", success_path("case_002")),
                              ("case_003", success_path("case_003")), ("case_004", success_path("case_004"))):
            self.sync(Player(case_id).play(path, thorough=True))
        self.assertEqual(self.unlocked(), {a.achievement_id for a in BOOK.active})
        self.assertEqual(self.store.player()["rank_id"], "rank_08")
        notices = []
        self.assertEqual(self.store.consistency(), [])

    def test_status_shows_progress_for_locked_achievements(self):
        p = Player()
        p.choose(*PATHS["end_clean_sweep"][:1])
        self.sync(p)
        status = {e["achievement"].achievement_id: e for e in self.store.achievement_status()}
        hunter = status["ach_evidence_hunter"]
        self.assertIsNone(hunter["unlocked_at"])
        self.assertEqual(hunter["progress"], self.store.metrics()["evidence_discovered"])
