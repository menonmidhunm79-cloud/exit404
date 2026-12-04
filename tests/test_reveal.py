"""Phase 9 — Culprit Reveal Cinematic: eligibility, video mapping/lookup, identity source, session safety."""

from __future__ import annotations

import builtins
import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import config
from engines import progression_session as ps
from engines import reveal_session as rs
from engines.reveal_engine import (REVEALS_FILE, RevealCatalog, RevealConfigError, culprit_identity, inspect_video,
                                   validate_reveals)
from tests.phase4_helpers import DATA
from tests.phase7_helpers import Player
from tests.phase8_helpers import PATHS, TempDBCase
from tests.case_paths import CASE_PATHS, SUCCESS_ENDINGS

SUCCESS = {"end_caught_in_the_act", "end_clean_sweep"}
FTYP = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2"


def write_mp4(path: Path, extra: int = 64) -> None:
    path.write_bytes(FTYP + b"\x00" * extra)


class VideoDirCase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.catalog = RevealCatalog.load(video_dir=self.dir)
        rs.set_catalog(self.catalog)

    def tearDown(self):
        rs.reset_catalog()
        shutil.rmtree(self.dir, ignore_errors=True)


class ConfigTests(unittest.TestCase):
    def test_mapping_is_exactly_case_id_to_case_id_mp4(self):
        raw = json.loads(REVEALS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(raw["videos"], {f"case_00{n}": f"case_00{n}.mp4" for n in range(1, 5)})

    def test_video_folder_is_assets_videos_case_reveals(self):
        self.assertEqual(config.REVEAL_VIDEOS_DIR, config.BASE_DIR / "assets" / "videos" / "case_reveals")
        self.assertEqual(RevealCatalog.load().video_dir, config.REVEAL_VIDEOS_DIR)

    def test_shipped_configuration_validates(self):
        errors, _ = validate_reveals(RevealCatalog.load(), DATA)
        self.assertEqual(errors, [])

    def test_validation_rejects_bad_configurations(self):
        base = json.loads(REVEALS_FILE.read_text(encoding="utf-8"))
        cases = {
            "swapped": lambda r: r["videos"].update(case_002="case_001.mp4"),
            "traversal": lambda r: r["videos"].update(case_003="../case_003.mp4"),
            "unknown case": lambda r: r["videos"].update(case_999="case_999.mp4"),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                raw = copy.deepcopy(base)
                mutate(raw)
                errors, _ = validate_reveals(RevealCatalog.from_dict(raw), DATA)
                self.assertTrue(errors, name)

    def test_shipped_policy_is_universal(self):
        raw = json.loads(REVEALS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(raw["availability"], {"policy": "any_completed_ending"})
        self.assertNotIn("eligibility", raw)             # the Phase 9 success-only gate is gone

    def test_malformed_config_raises_cleanly(self):
        # Includes the old success-only format and any other policy: performance gating cannot be re-enabled by data.
        old_format = {"eligibility": {"ending_outcomes": ["success"], "outcome_classes": ["solved_strong"]},
                      "videos": {"case_001": "case_001.mp4"}}
        for raw in ({}, {"availability": {}, "videos": {}}, [], old_format,
                    {"availability": {"policy": "success_only"}, "videos": {}}):
            with self.subTest(raw=raw), self.assertRaises(RevealConfigError):
                RevealCatalog.from_dict(raw)

    def test_unreadable_config_disables_reveal_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "case_reveals.json"
            bad.write_text("{ not json", encoding="utf-8")
            with self.assertRaises(RevealConfigError):
                RevealCatalog.load(bad)
        rs.set_catalog(None)
        try:
            p = Player("case_001").play(PATHS["end_clean_sweep"])
            self.assertIsNone(rs.eligible_report(p.session, DATA, "case_001"))
        finally:
            rs.reset_catalog()


class EligibilityTests(VideoDirCase):
    """Phase 9.2: the reveal is offered after EVERY completed ending, whatever the performance."""

    def test_every_case001_ending_qualifies(self):
        for ending, path in PATHS.items():
            for thorough in (True, False):
                with self.subTest(ending=ending, thorough=thorough):
                    report = Player("case_001").play(path, thorough=thorough).report()
                    self.assertEqual(report.ending_id, ending)
                    self.assertTrue(self.catalog.is_eligible(report))

    def test_grade_does_not_matter(self):
        for ending in ("end_clean_sweep", "end_wrong_suspect", "end_cold_case"):
            report = Player("case_001").play(PATHS[ending], thorough=False).report()
            self.assertTrue(self.catalog.is_eligible(report), (ending, report.grade))

    def test_every_ending_of_cases_002_to_004_qualifies(self):
        for case_id, paths in CASE_PATHS.items():
            for ending, path in paths.items():
                for thorough in (True, False):
                    with self.subTest(case=case_id, ending=ending, thorough=thorough):
                        report = Player(case_id).play(path, thorough=thorough).report()
                        self.assertEqual(report.ending_id, ending)
                        self.assertTrue(self.catalog.is_eligible(report))

    def test_preliminary_reports_qualify(self):
        prelim = dict(case_id="case_002", ending_id="end_report_filed", ending_outcome="partial",
                      outcome_class="preliminary", accusation_correct=None)
        self.assertTrue(self.catalog.is_eligible(SimpleNamespace(**prelim)))

    def test_performance_fields_are_ignored(self):
        """Only 'is it a closed ending of a mapped case?' matters — never accuracy, class or outcome."""
        base = dict(case_id="case_001", ending_id="end_x", ending_outcome="success", outcome_class="solved_strong",
                    accusation_correct=True, grade="S")
        for change in ({"accusation_correct": False}, {"accusation_correct": None}, {"outcome_class": "wrong_accusation"},
                       {"outcome_class": "cold_case"}, {"ending_outcome": "partial"}, {"ending_outcome": "failure"},
                       {"grade": "F"}):
            with self.subTest(change=change):
                self.assertTrue(self.catalog.is_eligible(SimpleNamespace(**{**base, **change})))
        self.assertFalse(self.catalog.is_eligible(SimpleNamespace(**{**base, "case_id": "case_999"})))   # no video mapped
        self.assertFalse(self.catalog.is_eligible(SimpleNamespace(**{**base, "ending_id": ""})))         # not an ending
        self.assertFalse(self.catalog.is_eligible(None))

    def test_open_investigation_is_never_eligible(self):
        p = Player("case_001").play(PATHS["end_clean_sweep"][:-1])
        self.assertFalse(p.inv.is_complete)
        self.assertIsNone(rs.eligible_report(p.session, DATA, "case_001"))
        self.assertFalse(rs.open_reveal(p.session, DATA, "case_001", p.inv.started_at))

    def test_feature_flag_turns_the_reveal_off(self):
        p = Player("case_001").play(PATHS["end_clean_sweep"])
        old = config.FEATURES.get("enable_culprit_reveal")
        config.FEATURES["enable_culprit_reveal"] = False
        try:
            self.assertIsNone(rs.eligible_report(p.session, DATA, "case_001"))
        finally:
            config.FEATURES["enable_culprit_reveal"] = old


class VideoLookupTests(VideoDirCase):
    def test_missing_video_is_reported_not_raised(self):
        asset = self.catalog.video("case_001")
        self.assertFalse(asset.exists)
        self.assertFalse(asset.playable)
        self.assertEqual(asset.problem, "missing")
        _, warnings = validate_reveals(self.catalog, DATA)
        self.assertTrue(any("case_001.mp4: missing" in w for w in warnings))

    def test_valid_mp4_header_is_playable(self):
        write_mp4(self.dir / "case_002.mp4")
        asset = self.catalog.video("case_002")
        self.assertTrue(asset.playable)
        self.assertEqual((asset.container, asset.brand, asset.path.name), ("mp4", "isom", "case_002.mp4"))

    def test_empty_and_non_mp4_files_are_not_playable(self):
        (self.dir / "case_003.mp4").write_bytes(b"")
        (self.dir / "case_004.mp4").write_bytes(b"<html>not a video</html>" * 4)
        self.assertEqual(self.catalog.video("case_003").problem, "empty file")
        self.assertEqual(self.catalog.video("case_004").problem, "not an MP4 container")

    def test_each_case_resolves_to_its_own_file(self):
        for n in range(1, 5):
            write_mp4(self.dir / f"case_00{n}.mp4", extra=n)
        for n in range(1, 5):
            asset = self.catalog.video(f"case_00{n}")
            self.assertEqual(asset.path, self.dir / f"case_00{n}.mp4")
            self.assertEqual(asset.size_bytes, len(FTYP) + n)

    def test_lookup_reads_only_the_header_and_never_writes(self):
        target = self.dir / "case_001.mp4"
        write_mp4(target, extra=5 * 1024 * 1024)
        before = (target.stat().st_mtime_ns, target.read_bytes()[:64])
        reads, real_open = [], builtins.open

        def spy(file, mode="r", *a, **k):
            fh = real_open(file, mode, *a, **k)
            if str(file) == str(target):
                self.assertNotIn("w", mode)
                self.assertNotIn("a", mode)
                orig = fh.read
                fh.read = lambda n=-1: reads.append(n) or orig(n)
            return fh

        builtins.open = spy
        try:
            for _ in range(3):
                self.assertTrue(self.catalog.video("case_001").playable)
        finally:
            builtins.open = real_open
        self.assertTrue(reads and all(0 < n <= 12 for n in reads), reads)
        self.assertEqual(before, (target.stat().st_mtime_ns, target.read_bytes()[:64]))

    def test_inspect_video_handles_unreadable_path(self):
        os.mkdir(self.dir / "case_001.mp4")       # a directory where a file should be
        self.assertEqual(inspect_video("case_001", "case_001.mp4", self.dir).problem, "missing")


class IdentityTests(unittest.TestCase):
    def test_identity_comes_from_case_solution_and_characters(self):
        for case_id, case in DATA.cases.items():
            with self.subTest(case_id):
                ident = culprit_identity(DATA, case_id)
                char = DATA.characters[case["solution"]["culprit_id"]]
                self.assertEqual((ident.name, ident.title, ident.case_title, ident.codename),
                                 (char["name"], char["title"], case["title"], case["codename"]))

    def test_no_culprit_name_is_hardcoded_in_reveal_code(self):
        names = {DATA.characters[c["solution"]["culprit_id"]]["name"].strip('"') for c in DATA.cases.values()}
        for module in ("engines/reveal_engine.py", "engines/reveal_session.py", "components/reveal.py", "styles/reveal.css",
                       "data/reveals/case_reveals.json"):
            text = (config.BASE_DIR / module).read_text(encoding="utf-8")
            for name in names:
                self.assertNotIn(name, text, f"{name} hard-coded in {module}")

    def test_unknown_case_has_no_identity(self):
        self.assertIsNone(culprit_identity(DATA, "case_999"))


class SessionTests(VideoDirCase):
    def closed(self, ending="end_clean_sweep"):
        return Player("case_001").play(PATHS[ending])

    def test_full_flow(self):
        p = self.closed()
        run = p.inv.started_at
        self.assertEqual(rs.stage(p.session, DATA, "case_001"), (None, 0))
        self.assertFalse(rs.declassify(p.session, DATA, "case_001", run))      # cannot skip the cinematic step
        self.assertTrue(rs.open_reveal(p.session, DATA, "case_001", run))
        self.assertEqual(rs.stage(p.session, DATA, "case_001")[0], "playing")
        self.assertTrue(rs.declassify(p.session, DATA, "case_001", run))
        self.assertEqual(rs.stage(p.session, DATA, "case_001")[0], "declassified")
        self.assertTrue(rs.replay(p.session, DATA, "case_001", run))
        self.assertEqual(rs.stage(p.session, DATA, "case_001"), ("declassified", 1))
        rs.close(p.session, "case_001")
        self.assertEqual(rs.stage(p.session, DATA, "case_001"), (None, 0))

    def test_every_ending_can_open_and_declassify(self):
        for ending in PATHS:
            with self.subTest(ending):
                p = self.closed(ending)
                self.assertTrue(rs.open_reveal(p.session, DATA, "case_001", p.inv.started_at))
                self.assertTrue(rs.declassify(p.session, DATA, "case_001", p.inv.started_at))
                self.assertEqual(rs.stage(p.session, DATA, "case_001")[0], "declassified")

    def test_stale_run_and_restart_discard_the_reveal(self):
        from engines import investigation_session as inv
        p = self.closed()
        old = p.inv.started_at
        rs.open_reveal(p.session, DATA, "case_001", old)
        inv.restart(p.session, DATA, "case_001")
        self.assertEqual(rs.stage(p.session, DATA, "case_001"), (None, 0))
        self.assertFalse(rs.open_reveal(p.session, DATA, "case_001", old))
        self.assertFalse(rs.open_reveal(p.session, DATA, "case_001", p.inv.started_at))   # active again: no reveal
        p.play(PATHS["end_wrong_suspect"])
        self.assertFalse(rs.open_reveal(p.session, DATA, "case_001", old))                # stale run still refused
        self.assertTrue(rs.open_reveal(p.session, DATA, "case_001", p.inv.started_at))    # the new ending: allowed

    def test_forged_session_entry_is_ignored(self):
        p = self.closed("end_wrong_suspect")
        p.session[rs.KEY] = {"case_001": {"run_id": "1999-01-01T00:00:00", "stage": "declassified", "nonce": 3}}
        self.assertEqual(rs.stage(p.session, DATA, "case_001"), (None, 0))                # wrong run
        p.session[rs.KEY] = {"case_001": {"run_id": p.inv.started_at, "stage": "hacked", "nonce": 3}}
        self.assertEqual(rs.stage(p.session, DATA, "case_001"), (None, 0))                # unknown stage
        active = Player("case_001").play(PATHS["end_wrong_suspect"][:-1])
        active.session[rs.KEY] = {"case_001": {"run_id": active.inv.started_at, "stage": "declassified", "nonce": 0}}
        self.assertEqual(rs.stage(active.session, DATA, "case_001"), (None, 0))           # investigation still active
        p.session[rs.KEY] = "garbage"
        self.assertEqual(rs.stage(p.session, DATA, "case_001"), (None, 0))

    def test_reveal_never_changes_evaluation_or_investigation(self):
        p = self.closed()
        evaluations, investigation = copy.deepcopy(p.session["evaluations"]), copy.deepcopy(p.inv)
        rs.open_reveal(p.session, DATA, "case_001", p.inv.started_at)
        rs.declassify(p.session, DATA, "case_001", p.inv.started_at)
        rs.replay(p.session, DATA, "case_001", p.inv.started_at)
        rs.close(p.session, "case_001")
        self.assertEqual(p.session["evaluations"], evaluations)
        self.assertEqual(p.inv, investigation)


class RevealProgressionTests(TempDBCase):
    def setUp(self):
        super().setUp()
        rs.set_catalog(RevealCatalog.load(video_dir=Path(self.tmp)))

    def tearDown(self):
        rs.reset_catalog()
        super().tearDown()

    def test_reveal_pays_no_xp_and_records_nothing(self):
        p = Player("case_001").play(PATHS["end_clean_sweep"])
        first = self.sync(p)
        ledger = self.ledger()
        attempts = self.store.db.one("SELECT COUNT(*) AS n FROM case_attempts")["n"]
        run = p.inv.started_at
        for action in (rs.open_reveal, rs.declassify, rs.replay):
            action(p.session, DATA, "case_001", run)
            self.assertEqual(ps.sync(p.session, DATA, self.store).xp_gained, 0)
        self.assertEqual(ps.sync(p.session, DATA, self.store, force=True).xp_gained, 0)
        self.assertEqual(self.ledger(), ledger)
        self.assertEqual(self.store.db.one("SELECT COUNT(*) AS n FROM case_attempts")["n"], attempts)
        self.assertEqual(self.store.player()["total_xp"], first.total_xp)
        self.assertEqual(self.store.consistency(), [])


if __name__ == "__main__":
    unittest.main()
