"""Phase 8 — ranks, persistence (SQLite), migrations, transactions, history and case unlocks."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import shutil
import unittest
from unittest import mock

import config
from engines import investigation_session as inv
from engines import progression_session as ps
from engines.database import MIGRATIONS, SCHEMA_VERSION, Database, PersistenceError
from engines.progression_engine import ProgressStore
from engines.xp_engine import Action, RankTable, load_json
from tests.phase4_helpers import DATA
from tests.phase8_helpers import PATHS, Player, TempDBCase, cold_path

RANKS = RankTable.load()


class RankTests(unittest.TestCase):
    def test_eight_configured_ranks_in_order(self):
        titles = [r.title for r in RANKS.ranks]
        self.assertEqual(titles, ["Trainee Detective", "Junior Investigator", "Field Investigator", "Cyber Detective",
                                  "Senior Cyber Detective", "Special Investigation Officer", "Elite Cyber Investigator", "Master Detective"])
        xs = [r.xp for r in RANKS.ranks]
        self.assertEqual(xs, sorted(xs))
        self.assertEqual(len(set(xs)), len(xs))
        self.assertEqual([r[0] for r in config.RANKS], [r.rank_id for r in RANKS.ranks])      # config reads the same file

    def test_thresholds(self):
        for r in RANKS.ranks:
            self.assertEqual(RANKS.rank_for(r.xp), r)
            if r.index > 1:
                self.assertEqual(RANKS.rank_for(r.xp - 1).index, r.index - 1)

    def test_progress_values(self):
        second = RANKS.ranks[1]
        p = RANKS.progress(second.xp + 100)
        self.assertEqual((p.rank, p.next_rank, p.into_rank, p.span), (second, RANKS.ranks[2], 100, RANKS.ranks[2].xp - second.xp))
        self.assertEqual(p.to_next, RANKS.ranks[2].xp - second.xp - 100)
        top = RANKS.progress(RANKS.ranks[-1].xp + 999)
        self.assertEqual((top.next_rank, top.percent, top.to_next), (None, 100, 0))

    def test_rank_never_decreases(self):
        held = RANKS.ranks[4]
        self.assertEqual(RANKS.resolve(0, held.rank_id), held)
        self.assertEqual(RANKS.resolve(RANKS.ranks[6].xp, held.rank_id), RANKS.ranks[6])

    def test_future_ranks_can_be_added(self):
        extended = RankTable(load_json("ranks.json")["ranks"] + [{"rank_id": "rank_09", "title": "Legend", "xp": 9000}])
        self.assertEqual(extended.rank_for(9500).title, "Legend")
        self.assertEqual(extended.progress(5200).next_rank.rank_id, "rank_09")

    def test_promotions_list_every_rank_passed(self):
        self.assertEqual([r.index for r in RANKS.promotions(RANKS.ranks[0], RANKS.ranks[3])], [2, 3, 4])


class RankUpTests(TempDBCase):
    def test_rank_up_notifications(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=True)
        result = self.sync(p)
        self.assertGreaterEqual(len(result.promotions), 2)
        rank = self.store.player()["rank_id"]
        self.assertEqual(result.rank.rank_id, rank)
        notices = ps.pop_notices(p.session)
        self.assertEqual([n["title"] for n in notices if n["kind"] == "rank"], [f"Promoted: {r.title}" for r in result.promotions])
        history = [r["rank_id"] for r in self.store.db.query("SELECT rank_id FROM rank_history ORDER BY total_xp, rank_id")]
        self.assertEqual(history[0], "rank_01")
        self.assertIn(rank, history)
        self.assertEqual(self.sync(p, force=True).promotions, [])

    def test_stored_rank_survives_a_lower_xp_table(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=True)
        self.sync(p)
        held = self.store.player()["rank_id"]
        harder = RankTable([{**r, "xp": r["xp"] * 10} for r in load_json("ranks.json")["ranks"]])
        store = ProgressStore(self.store.db, ranks=harder, player=DATA.player)
        store.record([])
        self.assertEqual(store.player()["rank_id"], held)                     # never demoted


class PersistenceTests(TempDBCase):
    def test_initialisation_creates_schema_and_player(self):
        self.assertEqual(self.store.db.schema_version, SCHEMA_VERSION)
        for table in ("players", "xp_ledger", "rank_history", "achievements_unlocked", "evidence_log", "examination_log",
                      "lab_log", "case_attempts", "saves", "schema_migrations"):
            self.assertIn(table, self.store.db.tables())
        player = self.store.player()
        self.assertEqual((player["player_id"], player["rank_id"], player["total_xp"]), ("det_0404", "rank_01", 0))
        self.assertTrue(self.store.db.integrity_ok())
        self.assertEqual(self.store.db.one("PRAGMA foreign_keys")[0], 1)

    def test_progress_survives_a_restart(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=True)
        self.sync(p)
        before = (self.store.player(), self.store.stats(), self.store.history(), [e["unlocked_at"] for e in self.store.achievement_status()])
        store = self.reopen()
        after = (store.player(), store.stats(), store.history(), [e["unlocked_at"] for e in store.achievement_status()])
        self.assertEqual(before, after)
        self.assertEqual(store.consistency(), [])

    def test_reopening_never_overwrites_progress(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=False)
        self.sync(p)
        xp = self.store.player()["total_xp"]
        for _ in range(3):
            self.reopen()
        self.assertEqual(self.store.player()["total_xp"], xp)
        self.assertEqual(self.store.db.migrate(), [])                       # nothing re-applied

    def test_migration_from_an_older_schema_keeps_data(self):
        old_path = os.path.join(self.tmp, "old.db")
        old = Database(old_path, migrations=MIGRATIONS[:1])
        self.assertEqual(old.schema_version, 1)
        self.assertNotIn("saves", old.tables())
        legacy = ProgressStore(old, player=DATA.player)
        p = Player().play(PATHS["end_clean_sweep"], thorough=False)
        legacy.record(ps.collect(p.session, DATA))
        xp = legacy.player()["total_xp"]
        old.close()
        upgraded = Database(old_path)
        self.assertEqual(upgraded.schema_version, SCHEMA_VERSION)
        self.assertIn("saves", upgraded.tables())
        self.assertEqual(upgraded.one("PRAGMA user_version")[0], SCHEMA_VERSION)
        self.assertEqual(ProgressStore(upgraded, player=DATA.player).player()["total_xp"], xp)
        versions = [r["version"] for r in upgraded.query("SELECT version FROM schema_migrations ORDER BY version")]
        self.assertEqual(versions, [m[0] for m in MIGRATIONS])
        upgraded.close()

    def test_transactions_prevent_partial_updates(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=True)
        before = (self.store.player()["total_xp"], len(self.ledger()), self.store.stats())
        with mock.patch.object(ProgressStore, "_unlock_achievements", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.store.record(ps.collect(p.session, DATA))
        self.assertEqual((self.store.player()["total_xp"], len(self.ledger()), self.store.stats()), before)
        self.store.record(ps.collect(p.session, DATA))                       # the retry succeeds in full
        self.assertEqual(self.store.consistency(), [])

    def test_constraints_reject_duplicates_and_negative_xp(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store.db.transaction() as conn:
                conn.execute("INSERT INTO xp_ledger (player_id, action_key, category, amount, created_at) VALUES ('det_0404', 'x', 't', -5, 'now')")
        with self.store.db.transaction() as conn:
            conn.execute("INSERT INTO xp_ledger (player_id, action_key, category, amount, created_at) VALUES ('det_0404', 'dup', 't', 5, 'now')")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store.db.transaction() as conn:
                conn.execute("INSERT INTO xp_ledger (player_id, action_key, category, amount, created_at) VALUES ('det_0404', 'dup', 't', 5, 'now')")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store.db.transaction() as conn:
                conn.execute("INSERT INTO evidence_log (player_id, evidence_id, case_id, first_at) VALUES ('ghost', 'e', 'c', 'now')")

    def test_database_errors_are_handled(self):
        bad_dir = os.path.join(self.tmp, "not_a_dir")
        open(bad_dir, "w").close()
        with self.assertRaises(PersistenceError):
            Database(os.path.join(bad_dir, "x.db"))
        garbage = os.path.join(self.tmp, "garbage.db")
        with open(garbage, "wb") as fh:
            fh.write(b"this is not a database" * 100)
        with self.assertRaises(PersistenceError):
            Database(garbage)
        with open(garbage, "rb") as fh:                                       # never deleted or overwritten
            self.assertTrue(fh.read().startswith(b"this is not a database"))
        session = {}
        with mock.patch.dict(os.environ, {"EXIT404_DB_PATH": garbage}):
            ps.reset_cache()
            self.assertIsNone(ps.store_for(DATA))
            self.assertIsNone(ps.sync(session, DATA))
        self.assertEqual(session[ps.KEY_NOTICES][0]["kind"], "offline")


class HistoryTests(TempDBCase):
    def test_multiple_case_histories_and_best_results(self):
        a = Player().play(PATHS["end_money_lost"], thorough=False)
        self.sync(a)
        inv.restart(a.session, DATA, "case_001")
        a.play(PATHS["end_clean_sweep"], thorough=True)
        self.sync(a)
        b = Player("case_002").play(cold_path("case_002"), thorough=False)
        self.sync(b)
        records = self.store.case_records(DATA.cases)
        self.assertEqual((records["case_001"].attempts, records["case_001"].completed, records["case_001"].best_grade), (2, 2, "S"))
        self.assertEqual(records["case_001"].status, "solved")
        r2 = records["case_002"]   # closed as a cold case: never "solved"; completed vs closed follows the success rule
        self.assertEqual((r2.completed, r2.solved, r2.status), (1, 0, "completed" if r2.successful else "closed"))
        self.assertEqual(records["case_003"].status, "new")
        history = self.store.history(10)
        self.assertEqual(len(history), 3)
        self.assertEqual({h["case_id"] for h in history}, {"case_001", "case_002"})
        stored = json.loads(self.store.db.one("SELECT evaluation_json FROM case_attempts WHERE grade = 'S'")["evaluation_json"])
        self.assertEqual(stored["ending_id"], "end_clean_sweep")

    def test_started_cases_are_tracked(self):
        p = Player()
        p.choose(*PATHS["end_clean_sweep"][:2])
        self.sync(p)
        records = self.store.case_records(DATA.cases)
        self.assertEqual((records["case_001"].attempts, records["case_001"].status), (1, "in_progress"))
        self.assertEqual(self.store.stats()["cases_started"], 1)

    def test_replaced_runs_are_marked_abandoned_and_restoring_reactivates(self):
        from engines import save_manager as sm
        p = Player()
        p.choose(*PATHS["end_clean_sweep"][:2])
        self.sync(p)
        sm.save(self.store, p.session, DATA, "case_001")
        old_run = p.inv.started_at
        inv.restart(p.session, DATA, "case_001")
        self.sync(p)
        statuses = {r["run_id"]: r["status"] for r in self.store.db.query("SELECT run_id, status FROM case_attempts")}
        self.assertEqual(statuses[old_run], "abandoned")
        self.assertEqual(list(statuses.values()).count("in_progress"), 1)
        sm.restore(p.session, DATA, "case_001", sm.load(self.store, DATA, "case_001"))
        self.sync(p)
        statuses = {r["run_id"]: r["status"] for r in self.store.db.query("SELECT run_id, status FROM case_attempts")}
        self.assertEqual(statuses[old_run], "in_progress")
        self.assertEqual(list(statuses.values()).count("in_progress"), 1)
        self.assertEqual(self.store.case_records(DATA.cases)["case_001"].attempts, 2)

    def test_success_and_failure_counts(self):
        good = Player().play(PATHS["end_clean_sweep"], thorough=False)
        self.sync(good)
        bad = Player().play(PATHS["end_wrong_suspect"], thorough=False)
        self.sync(bad)
        cold = Player().play(PATHS["end_cold_case"], thorough=False)
        self.sync(cold)
        stats = self.store.stats()
        self.assertEqual((stats["successful_investigations"], stats["failed_investigations"], stats["investigations_closed"]), (1, 2, 3))
        self.assertIsNotNone(stats["accuracy_pct"])

    def test_case_unlocks_follow_the_close_earlier_cases_rule(self):
        self.assertEqual(self.store.unlocked_cases(), [])
        cases = json.loads(json.dumps(DATA.cases))
        from engines.data_loader import load_game_data
        data = load_game_data()
        ps.apply_case_unlocks(data, self.store)
        self.assertEqual(data.cases["case_003"]["status"], "locked")
        self.assertEqual(data.cases["case_002"]["status"], "locked")         # Phase 9: 002 needs 001 closed
        for case_id in ("case_001", "case_002"):
            p = Player(case_id).play(PATHS["end_cold_case"] if case_id == "case_001" else cold_path(case_id), thorough=False)
            self.sync(p)
        self.assertEqual(self.store.unlocked_cases(), ["case_002", "case_003"])   # Phase 9: 002 rule added
        ps.apply_case_unlocks(data, self.store)
        self.assertEqual((data.cases["case_002"]["status"], data.cases["case_003"]["status"], data.cases["case_004"]["status"]),
                         ("available", "available", "locked"))
        ps.apply_case_unlocks(data, None)                                     # offline: original rule restored
        self.assertEqual(data.cases["case_003"]["status"], "locked")
        self.assertEqual(cases["case_003"]["status"], "locked")               # cached game data untouched


if __name__ == "__main__":
    unittest.main()
