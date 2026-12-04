"""Phase 9.2 — the culprit reveal is available after EVERY completed ending, and changes nothing.

The reveal is a storytelling and educational feature, not a reward. These tests cover the Phase 9.2
requirements at engine level; the rendered button, prompt and truth panel are checked headlessly by
tools/qa/ui_clickthrough.py (Streamlit stand-in).
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import config
from engines import evaluation_session as es
from engines import investigation_session as inv
from engines import progression_session as ps
from engines import reveal_session as rs
from engines import save_manager
from engines.reveal_engine import RevealCatalog, case_truth, culprit_identity
from tests.case_paths import CASE_PATHS
from tests.phase4_helpers import DATA
from tests.phase7_helpers import Player
from tests.phase8_helpers import PATHS, TempDBCase

ALL_CASES = ("case_001", "case_002", "case_003", "case_004")


def every_ending():
    """(case_id, ending_id, path) for all 22 authored endings."""
    for ending, path in PATHS.items():
        yield "case_001", ending, path
    for case_id, paths in CASE_PATHS.items():
        for ending, path in paths.items():
            yield case_id, ending, path


def full_reveal(session, case_id, run_id):
    assert rs.open_reveal(session, DATA, case_id, run_id)
    assert rs.declassify(session, DATA, case_id, run_id)
    assert rs.replay(session, DATA, case_id, run_id)
    rs.close(session, case_id)


class AvailabilityTests(TempDBCase):
    def setUp(self):
        super().setUp()
        rs.set_catalog(RevealCatalog.load())                      # the real supplied videos

    def tearDown(self):
        rs.reset_catalog()
        super().tearDown()

    def test_twenty_two_endings_across_four_cases(self):
        outcomes = {}
        for case_id, ending, path in every_ending():
            r = Player(case_id).play(path, thorough=False).report()
            outcomes.setdefault(r.ending_outcome, []).append(ending)
        self.assertEqual(sum(len(v) for v in outcomes.values()), 22)
        self.assertEqual(set(outcomes), {"success", "partial", "failure"})   # all three kinds are covered below

    def test_success_partial_and_failure_all_offer_the_reveal(self):
        seen = set()
        for case_id, ending, path in every_ending():
            with self.subTest(case=case_id, ending=ending):
                p = Player(case_id).play(path)
                r = p.report()
                seen.add((r.ending_outcome, r.outcome_class))
                self.assertIsNotNone(rs.eligible_report(p.session, DATA, case_id))
                self.assertTrue(rs.open_reveal(p.session, DATA, case_id, p.inv.started_at))
        classes = {c for _, c in seen}
        self.assertTrue({"solved_strong", "solved_consequences", "solved_weak", "wrong_accusation", "cold_case"} <= classes)

    def test_each_case_loads_only_its_own_video(self):
        for case_id, ending, path in every_ending():
            with self.subTest(case=case_id, ending=ending):
                asset = rs.catalog().video(case_id)
                self.assertEqual(asset.path, config.REVEAL_VIDEOS_DIR / f"{case_id}.mp4")
                self.assertTrue(asset.playable)
                others = {rs.catalog().video(c).path for c in ALL_CASES if c != case_id}
                self.assertNotIn(asset.path, others)

    def test_the_reveal_always_names_the_real_culprit_and_mechanism(self):
        for case_id in ALL_CASES:
            with self.subTest(case=case_id):
                solution = DATA.cases[case_id]["solution"]
                ident = culprit_identity(DATA, case_id)
                truth = case_truth(DATA, case_id)
                self.assertEqual(ident.character_id, solution["culprit_id"])
                self.assertEqual(truth.explanation, solution["explanation"])
                self.assertEqual(list(truth.key_evidence), [DATA.evidence[e]["title"] for e in solution["key_evidence"]])

    def test_missing_videos_still_allow_the_whole_reveal(self):
        empty = Path(tempfile.mkdtemp())
        try:
            rs.set_catalog(RevealCatalog.load(video_dir=empty))
            for case_id, ending, path in every_ending():
                with self.subTest(case=case_id, ending=ending):
                    p = Player(case_id).play(path)
                    self.assertFalse(rs.catalog().video(case_id).playable)
                    full_reveal(p.session, case_id, p.inv.started_at)
        finally:
            shutil.rmtree(empty, ignore_errors=True)


class IntegrityTests(TempDBCase):
    """The reveal never changes the ending, grade, accuracy, XP, achievements, objectives, saves or progression."""

    def setUp(self):
        super().setUp()
        rs.set_catalog(RevealCatalog.load())

    def tearDown(self):
        rs.reset_catalog()
        super().tearDown()

    def snapshot(self, p, case_id):
        db = self.store.db
        return {
            "investigation": json.dumps(p.inv.to_dict(), sort_keys=True),
            "evaluation": json.dumps(es.report_for(p.session, DATA, case_id).to_dict(), sort_keys=True, default=str),
            "ledger": [tuple(r) for r in db.query("SELECT action_key, amount FROM xp_ledger ORDER BY entry_id")],
            "player": tuple(self.store.player()[k] for k in ("total_xp", "rank_id")),
            "achievements": [r[0] for r in db.query("SELECT achievement_id FROM achievements_unlocked ORDER BY achievement_id")],
            # every column of every progress table, so nothing can change unnoticed
            **{t: [tuple(r) for r in db.query(f"SELECT * FROM {t} ORDER BY rowid")]
               for t in ("case_attempts", "saves", "rank_history", "evidence_log", "examination_log", "lab_log")},
        }

    def test_full_reveal_on_every_ending_changes_nothing(self):
        for case_id, ending, path in every_ending():
            with self.subTest(case=case_id, ending=ending):
                p = Player(case_id).play(path, thorough=True)
                self.sync(p)
                save_manager.save(self.store, p.session, DATA, case_id)
                before = self.snapshot(p, case_id)
                full_reveal(p.session, case_id, p.inv.started_at)
                self.assertEqual(ps.sync(p.session, DATA, self.store).xp_gained, 0)
                self.assertEqual(ps.sync(p.session, DATA, self.store, force=True).xp_gained, 0)
                ps.autosave_closed(p.session, DATA, self.store)
                after = self.snapshot(p, case_id)
                self.assertEqual(before, after)
                self.assertEqual(p.inv.ending_id, ending)
                self.assertEqual(self.store.consistency(), [])

    def test_wrong_accusation_keeps_its_f_and_penalty_after_the_reveal(self):
        for case_id, ending in (("case_001", "end_wrong_suspect"), ("case_002", "end_002_wrong_suspect"),
                                ("case_003", "end_003_wrong_doctor"), ("case_004", "end_004_wrong_engineer")):
            with self.subTest(case=case_id):
                path = PATHS[ending] if case_id == "case_001" else CASE_PATHS[case_id][ending]
                p = Player(case_id).play(path, thorough=True)
                full_reveal(p.session, case_id, p.inv.started_at)
                r = es.report_for(p.session, DATA, case_id)
                self.assertEqual((r.grade, r.accusation_correct, r.outcome_class), ("F", False, "wrong_accusation"))
                self.assertTrue(any(x.ref == "wrong_accusation" for x in r.penalties))

    def test_resume_after_a_reveal_restores_the_same_closed_case(self):
        p = Player("case_003").play(CASE_PATHS["case_003"]["end_003_wrong_doctor"], thorough=True)
        self.sync(p)
        full_reveal(p.session, "case_003", p.inv.started_at)
        ps.autosave_closed(p.session, DATA, self.store)
        store = self.reopen()
        q = Player("case_003")
        save_manager.restore(q.session, DATA, "case_003", save_manager.load(store, DATA, "case_003"))
        self.assertEqual((q.inv.ending_id, q.inv.started_at), ("end_003_wrong_doctor", p.inv.started_at))
        self.assertNotIn(rs.KEY, q.session)                     # the reveal is never saved
        self.assertIsNotNone(rs.available_run(q.session, DATA, "case_003"))
        self.assertEqual(ps.sync(q.session, DATA, store, force=True).xp_gained, 0)
