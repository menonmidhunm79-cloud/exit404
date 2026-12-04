"""Phase 9.1 — complete resolutions for Cases 002–004, reveal integration and regression protection.

Numbered comments refer to the Phase 9.1 testing requirements.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import config
from engines import evaluation_session as es
from engines import investigation_session as inv
from engines import progression_session as ps
from engines import reveal_session as rs
from engines import save_manager
from engines.database import Database
from engines.progression_engine import ProgressStore
from engines.reveal_engine import RevealCatalog
from engines.scenario_engine import ScenarioEngine, explore
from engines.validator import validate_game_data
from tests.case_paths import CASE_PATHS, COLD_ENDINGS, SUCCESS_ENDINGS, WRONG_ENDINGS, success_path
from tests.helpers import load_legacy_scenario
from tests.phase4_helpers import DATA
from tests.phase7_helpers import Player
from tests.phase8_helpers import PATHS, TempDBCase

ALL_CASES = ("case_001", "case_002", "case_003", "case_004")
SUCCESS = {"case_001": "end_clean_sweep", **SUCCESS_ENDINGS}


def success_route(case_id):
    return list(PATHS["end_clean_sweep"]) if case_id == "case_001" else success_path(case_id)


def all_paths(case_id):
    return dict(PATHS) if case_id == "case_001" else dict(CASE_PATHS[case_id])


class SuccessfulResolutionTests(unittest.TestCase):
    """1, 2. Every case reaches its successful resolution through valid play, and the culprit is recognised."""

    def test_every_case_reaches_its_success_ending(self):
        for case_id in ALL_CASES:
            for thorough in (False, True):
                with self.subTest(case=case_id, thorough=thorough):
                    p = Player(case_id).play(success_route(case_id), thorough=thorough)
                    r = p.report()
                    self.assertEqual(p.inv.ending_id, SUCCESS[case_id])
                    self.assertEqual((r.ending_outcome, r.outcome_class), ("success", "solved_strong"))
                    self.assertTrue(r.evidence_sufficient)

    def test_correct_culprit_is_recognised_from_case_json(self):
        for case_id in ALL_CASES:
            with self.subTest(case=case_id):
                r = Player(case_id).play(success_route(case_id)).report()
                culprit = DATA.cases[case_id]["solution"]["culprit_id"]
                self.assertEqual(r.accused_id, culprit)
                self.assertTrue(r.accusation_correct)
                self.assertEqual(r.accused_name, DATA.characters[culprit]["name"])

    def test_established_culprits_and_facts_unchanged(self):
        expected = {"case_001": "char_sam_okoro", "case_002": "char_victor_hale", "case_003": "char_owen_pereira",
                    "case_004": "char_kestrel"}
        for case_id, culprit in expected.items():
            solution = DATA.cases[case_id]["solution"]
            self.assertEqual((solution["culprit_id"], solution["accomplice_id"]), (culprit, None))
        self.assertEqual(DATA.cases["case_002"]["briefing"]["location"], "VaultLine Payments, Lower Parel, Mumbai")
        self.assertEqual(DATA.cases["case_003"]["briefing"]["location"], "St. Aurelia General Hospital, Kochi")
        self.assertEqual(DATA.cases["case_004"]["briefing"]["location"], "Integrated Traffic Command Centre, Hyderabad")

    def test_every_authored_path_reaches_its_ending(self):
        for case_id, paths in CASE_PATHS.items():
            for ending, path in paths.items():
                with self.subTest(case=case_id, ending=ending):
                    self.assertEqual(Player(case_id).play(path, thorough=False).inv.ending_id, ending)

    def test_success_requires_every_link_in_the_chain(self):
        """Exhaustive: every reachable closed state with the success ending has the full evidence chain,
        all three objectives and a correct accusation — there is no shortcut to a successful resolution."""
        from collections import deque
        from engines.investigation_state import InvestigationState
        sufficiency = {"case_002": {"debug_route_found", "token_traced", "route_owner_linked", "settlement_held"},
                       "case_003": {"account_misused", "cleanup_job_found", "clock_skew_found", "owen_linked", "trail_secured"},
                       "case_004": {"entry_established", "ransom_analysed", "kestrel_linked", "grid_restored"}}
        culprit_flag = {"case_002": "accused_victor", "case_003": "accused_owen", "case_004": "accused_kestrel"}
        for case_id, needed in sufficiency.items():
            with self.subTest(case=case_id):
                engine = inv.engine_for_case(DATA, case_id)
                start = engine.start()
                queue, seen, successes = deque([start]), set(), 0
                while queue:
                    state = queue.popleft()
                    if state.is_complete:
                        if state.ending_id == SUCCESS[case_id]:
                            successes += 1
                            self.assertTrue(needed <= set(state.flags), sorted(needed - set(state.flags)))
                            self.assertIn(culprit_flag[case_id], state.flags)
                            self.assertEqual(len(set(state.completed_objectives)), 3)
                        continue
                    for choice in engine.available_choices(state):
                        nxt = InvestigationState.from_dict(json.loads(json.dumps(state.to_dict())))
                        engine.make_choice(nxt, choice.choice_id, expected_step=nxt.step)
                        key = json.dumps([nxt.current_scene, sorted(nxt.flags), sorted(nxt.visited), nxt.status,
                                          sorted(nxt.completed_objectives), nxt.ending_id])
                        if key not in seen:
                            seen.add(key)
                            queue.append(nxt)
                self.assertGreater(successes, 0)


class AccusationAndRevealTests(unittest.TestCase):
    """3, 4, 5, 6. Reveal only after a genuine success; each case its own video; missing videos are safe."""

    def setUp(self):
        self.catalog = RevealCatalog.load()          # the real supplied videos
        rs.set_catalog(self.catalog)

    def tearDown(self):
        rs.reset_catalog()

    def test_wrong_accusations_stay_failures_but_reveal_the_real_culprit(self):
        """Phase 9.2: a wrong accusation still scores F, yet the reveal is offered and names the REAL culprit."""
        from engines.reveal_engine import culprit_identity
        for case_id, ending in {"case_001": "end_wrong_suspect", **WRONG_ENDINGS}.items():
            with self.subTest(case=case_id):
                p = Player(case_id).play(all_paths(case_id)[ending], thorough=True)
                r = p.report()
                self.assertEqual((r.accusation_correct, r.outcome_class, r.grade), (False, "wrong_accusation", "F"))
                self.assertTrue(rs.open_reveal(p.session, DATA, case_id, p.inv.started_at))
                self.assertTrue(rs.declassify(p.session, DATA, case_id, p.inv.started_at))
                ident = culprit_identity(DATA, case_id)
                self.assertEqual(ident.character_id, DATA.cases[case_id]["solution"]["culprit_id"])
                self.assertNotEqual(ident.character_id, r.accused_id)
                after = es.report_for(p.session, DATA, case_id)
                self.assertEqual((after.grade, after.accusation_correct, after.final_score), (r.grade, False, r.final_score))

    def test_every_terminal_ending_of_every_case_offers_the_reveal(self):
        """Phase 9.2: success, partial, failure, wrong accusation and cold case — all 22 endings."""
        count = 0
        for case_id in ALL_CASES:
            for ending, path in all_paths(case_id).items():
                with self.subTest(case=case_id, ending=ending):
                    p = Player(case_id).play(path, thorough=False)
                    self.assertTrue(p.inv.is_complete)
                    self.assertEqual(rs.available_run(p.session, DATA, case_id), p.inv.started_at)
                    self.assertTrue(rs.open_reveal(p.session, DATA, case_id, p.inv.started_at))
                    count += 1
        self.assertEqual(count, 22)

    def test_active_investigations_never_offer_the_reveal(self):
        for case_id in ALL_CASES:
            route = success_route(case_id)
            for n in range(len(route)):                       # every step before the final decision
                with self.subTest(case=case_id, step=n):
                    p = Player(case_id).play(route[:n], thorough=False)
                    self.assertFalse(p.inv.is_complete)
                    self.assertIsNone(rs.available_run(p.session, DATA, case_id))
                    self.assertFalse(rs.open_reveal(p.session, DATA, case_id, p.inv.started_at))

    def test_each_success_opens_its_own_supplied_video(self):
        seen = set()
        for case_id in ALL_CASES:
            with self.subTest(case=case_id):
                p = Player(case_id).play(success_route(case_id))
                self.assertTrue(rs.open_reveal(p.session, DATA, case_id, p.inv.started_at))
                self.assertEqual(rs.stage(p.session, DATA, case_id)[0], "playing")
                asset = self.catalog.video(case_id)
                self.assertEqual(asset.path, config.REVEAL_VIDEOS_DIR / f"{case_id}.mp4")
                self.assertTrue(asset.playable, asset.problem)
                self.assertEqual(asset.container, "mp4")
                seen.add(hashlib.sha256(asset.path.read_bytes()).hexdigest())
        self.assertEqual(len(seen), 4, "each case must map to a different video file")

    def test_missing_videos_never_break_the_reveal_or_records(self):
        empty = Path(tempfile.mkdtemp())
        try:
            rs.set_catalog(RevealCatalog.load(video_dir=empty))
            for case_id in ALL_CASES:
                with self.subTest(case=case_id):
                    p = Player(case_id).play(success_route(case_id))
                    before = json.dumps(p.session["evaluations"], sort_keys=True, default=str)
                    self.assertTrue(rs.open_reveal(p.session, DATA, case_id, p.inv.started_at))
                    self.assertFalse(rs.catalog().video(case_id).playable)
                    self.assertTrue(rs.declassify(p.session, DATA, case_id, p.inv.started_at))
                    self.assertEqual(json.dumps(p.session["evaluations"], sort_keys=True, default=str), before)
        finally:
            shutil.rmtree(empty, ignore_errors=True)

    def test_dr_varma_and_tomas_are_never_presented_as_culprits(self):
        r = Player("case_003").play(CASE_PATHS["case_003"]["end_003_wrong_doctor"]).report()
        self.assertEqual((r.accused_id, r.accusation_correct), ("char_nisha_varma", False))
        r = Player("case_004").play(CASE_PATHS["case_004"]["end_004_wrong_engineer"]).report()
        self.assertEqual((r.accused_id, r.accusation_correct), ("char_tomas_reyes", False))
        s3 = DATA.scenarios["scenario_003"]
        success3 = next(e for e in s3["endings"] if e["ending_id"] == "end_003_still_hour_broken")
        self.assertIn("Dr. Varma was cleared", success3["summary"])
        s4 = DATA.scenarios["scenario_004"]
        for e in s4["endings"]:
            if e["ending_id"] != "end_004_wrong_engineer":
                self.assertNotIn("Tomás", e["summary"] + e["epilogue"], e["ending_id"])


class RegressionTests(unittest.TestCase):
    """7, 12. Case 001 unchanged; no broken transitions, unreachable endings or invalid references."""

    CASE001_ENDINGS = {"end_caught_in_the_act": ("success", "solved_strong"), "end_clean_sweep": ("success", "solved_strong"),
                       "end_money_lost": ("partial", "solved_consequences"), "end_shaky_case": ("partial", "solved_weak"),
                       "end_wrong_suspect": ("failure", "wrong_accusation"), "end_cold_case": ("failure", "cold_case")}

    def test_case001_six_endings_unchanged(self):
        engine = inv.engine_for_case(DATA, "case_001")
        self.assertEqual(len(engine.scenario.scenes), 13)
        self.assertEqual({e.ending_id for e in engine.all_endings()}, set(self.CASE001_ENDINGS))
        for ending, (outcome, cls) in self.CASE001_ENDINGS.items():
            with self.subTest(ending=ending):
                r = Player("case_001").play(PATHS[ending]).report()
                self.assertEqual((r.ending_id, r.ending_outcome, r.outcome_class), (ending, outcome, cls))

    def test_every_scenario_fully_reachable_without_dead_ends(self):
        for case_id in ALL_CASES:
            with self.subTest(case=case_id):
                engine = inv.engine_for_case(DATA, case_id)
                report = explore(engine)
                self.assertFalse(report.truncated)
                self.assertEqual(report.dead_ends, [])
                self.assertEqual(set(report.endings), {e.ending_id for e in engine.all_endings()})
                self.assertEqual(report.scenes_reached, set(engine.scenario.scenes))

    def test_game_data_validates_cleanly(self):
        report = validate_game_data(DATA)
        self.assertEqual((report.errors, report.warnings), ([], []))

    def test_original_scene_and_choice_ids_kept_for_saves_and_library_links(self):
        kept = {"case_002": ({"scene_intro", "scene_merchant"}, {"ch_002_logs"}),
                "case_003": ({"scene_intro", "scene_doctor"}, {"ch_003_doctor"}),
                "case_004": ({"scene_intro", "scene_ciso"}, {"ch_004_ciso"})}
        for case_id, (scenes, choices) in kept.items():
            engine = inv.engine_for_case(DATA, case_id)
            self.assertTrue(scenes <= set(engine.scenario.scenes))
            self.assertTrue(choices <= {c.choice_id for s in engine.scenario.scenes.values() for c in s.choices})

    def test_objective_ids_unchanged_so_xp_is_not_paid_twice(self):
        for case_id, ids in {"case_002": ["obj2_refund_path", "obj2_api_access", "obj2_beneficiaries"],
                             "case_003": ["obj3_account_use", "obj3_why_1147", "obj3_audit_trail"],
                             "case_004": ["obj4_entry", "obj4_kestrel", "obj4_restore"]}.items():
            engine = inv.engine_for_case(DATA, case_id)
            self.assertEqual([o.objective_id for o in engine.scenario.objectives], ids)


class ProgressionTests(TempDBCase):
    """8, 9, 11. XP idempotent; save/restart/resume for every case; consistency after replay."""

    def test_xp_is_idempotent_for_every_case(self):
        for case_id in ALL_CASES:
            with self.subTest(case=case_id):
                p = Player(case_id).play(success_route(case_id), thorough=True)
                self.assertGreater(self.sync(p).xp_gained, 0)
                self.assertEqual(self.sync(p).xp_gained, 0)
                self.assertEqual(self.sync(p, force=True).xp_gained, 0)
                again = Player(case_id).play(success_route(case_id), thorough=True)   # same actions, new run
                self.assertEqual(self.sync(again).xp_gained, 0)
        keys = [r["action_key"] for r in self.ledger()]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(self.store.consistency(), [])

    def test_mid_run_save_restart_resume_for_every_case(self):
        for case_id in ALL_CASES:
            with self.subTest(case=case_id):
                route = success_route(case_id)
                p = Player(case_id).play(route[: len(route) // 2], thorough=True)
                self.sync(p)
                save_manager.save(self.store, p.session, DATA, case_id)
                snap = (p.inv.current_scene, p.inv.step, sorted(p.inv.flags), sorted(p.inv.unlocked_evidence),
                        sorted(p.inv.completed_objectives), {k: sorted(v) for k, v in p.ist.findings.items()})
                xp = self.store.player()["total_xp"]
                store = self.reopen()
                q = Player(case_id)
                save_manager.restore(q.session, DATA, case_id, save_manager.load(store, DATA, case_id))
                self.assertEqual(snap, (q.inv.current_scene, q.inv.step, sorted(q.inv.flags), sorted(q.inv.unlocked_evidence),
                                        sorted(q.inv.completed_objectives), {k: sorted(v) for k, v in q.ist.findings.items()}))
                self.assertEqual(ps.sync(q.session, DATA, store, force=True).xp_gained, 0)
                self.assertEqual(store.player()["total_xp"], xp)
                q.play(route[len(route) // 2:])
                self.assertEqual(q.inv.ending_id, SUCCESS[case_id])

    def test_replay_keeps_evaluation_and_progression_consistent(self):
        for case_id in ("case_002", "case_003", "case_004"):
            with self.subTest(case=case_id):
                p = Player(case_id).play(success_route(case_id), thorough=True)
                self.sync(p)
                best = self.store.case_records(DATA.cases)[case_id].best_grade
                xp, rank = self.store.player()["total_xp"], self.store.player()["rank_id"]
                first_run = p.inv.started_at
                inv.restart(p.session, DATA, case_id)
                self.assertIsNone(rs.eligible_report(p.session, DATA, case_id))
                p.play(CASE_PATHS[case_id][COLD_ENDINGS[case_id]])
                self.sync(p)
                r = es.report_for(p.session, DATA, case_id)
                self.assertNotEqual(r.run_id, first_run)
                self.assertEqual(r.outcome_class, "cold_case")
                record = self.store.case_records(DATA.cases)[case_id]
                self.assertEqual(record.best_grade, best)
                self.assertGreaterEqual(self.store.player()["total_xp"], xp)
                ranks = [x.rank_id for x in self.store.ranks.ranks]
                self.assertGreaterEqual(ranks.index(self.store.player()["rank_id"]), ranks.index(rank))
                self.assertEqual(self.store.consistency(), [])


class LegacySaveTests(TempDBCase):
    """Saves made before Phase 9.1 (schema 1.0 scenarios) still load safely after the upgrade."""

    def _legacy_data(self):
        old = copy.deepcopy(DATA)
        for n in ("002", "003", "004"):
            old.scenarios[f"scenario_{n}"] = load_legacy_scenario(f"scenario_{n}")
        return old

    def test_closed_preliminary_save_loads_and_offers_the_reveal(self):
        old = self._legacy_data()
        for case_id, first in (("case_002", "ch_002_logs"), ("case_003", "ch_003_doctor"), ("case_004", "ch_004_ciso")):
            with self.subTest(case=case_id):
                session = {}
                inv.start_or_resume(session, old, case_id)
                for choice in (first, "__conclude__"):
                    self.assertTrue(inv.choose(session, old, case_id, choice, inv.get_state(session, case_id).step))
                es.finalize(session, old, case_id)
                save_manager.save(self.store, session, old, case_id)
                loaded = save_manager.load(self.reopen(), DATA, case_id)             # current data
                new = {}
                save_manager.restore(new, DATA, case_id, loaded)
                r = es.report_for(new, DATA, case_id)
                self.assertEqual((r.ending_id, r.outcome_class), ("end_report_filed", "preliminary"))
                self.assertIsNotNone(rs.available_run(new, DATA, case_id))          # Phase 9.2: every ending
                self.assertEqual(r.grade, es.report_for(new, DATA, case_id).grade)
                new["evaluations"].pop(case_id)                                         # recomputed safely
                self.assertEqual(es.report_for(new, DATA, case_id).outcome_class, "preliminary")

    def test_in_progress_legacy_save_continues_into_the_new_investigation(self):
        old = self._legacy_data()
        session = {}
        inv.start_or_resume(session, old, "case_003")
        inv.choose(session, old, "case_003", "ch_003_doctor", 0)
        save_manager.save(self.store, session, old, "case_003")
        new = {}
        save_manager.restore(new, DATA, "case_003", save_manager.load(self.reopen(), DATA, "case_003"))
        engine = inv.engine_for_case(DATA, "case_003")
        choices = [c.choice_id for c in engine.available_choices(inv.get_state(new, "case_003"))]
        self.assertIn("ch_003_check_alibi", choices)
        self.assertNotIn("__conclude__", choices)


class VideoAssetTests(unittest.TestCase):
    """The four supplied videos are present, readable MP4s and are never modified by the game or the tests."""

    def test_supplied_videos_present_and_readable(self):
        for n in range(1, 5):
            path = config.REVEAL_VIDEOS_DIR / f"case_00{n}.mp4"
            with self.subTest(video=path.name):
                self.assertTrue(path.is_file())
                with open(path, "rb") as fh:
                    head = fh.read(12)
                self.assertEqual(head[4:8], b"ftyp")
                self.assertGreater(path.stat().st_size, 1_000_000)


if __name__ == "__main__":
    unittest.main()
