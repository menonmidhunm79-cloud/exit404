"""Phase 8 — save and resume investigations."""

from __future__ import annotations

import json
from unittest import mock

from engines import evaluation_session as es
from engines import investigation_session as inv
from engines import lab_session
from engines import navigation as nav
from engines import progression_session as ps
from engines import save_manager as sm
from tests.phase4_helpers import DATA
from tests.phase8_helpers import PATHS, Player, TempDBCase


def fresh_session_from(store, case_id="case_001"):
    """A brand-new browser session that resumes from the database."""
    session = {}
    nav.init_state(session)
    loaded = sm.load(store, DATA, case_id)
    sm.restore(session, DATA, case_id, loaded)
    return session


class SaveResumeTests(TempDBCase):
    def play_midway(self):
        p = Player()
        p.choose(*PATHS["end_clean_sweep"][:2])
        p.exhaust(wrong_first=("c001_clean_count",))
        return p

    def test_save_and_resume_restores_everything(self):
        p = self.play_midway()
        sm.save(self.store, p.session, DATA, "case_001")
        store = self.reopen()                                                   # the app restarts
        session = fresh_session_from(store)
        restored, ri = session["investigations"]["case_001"], session["interactions"]["case_001"]
        self.assertEqual(restored.to_dict(), p.inv.to_dict())                  # scene, visited, decisions, evidence, objectives…
        self.assertEqual(ri.to_dict(), p.ist.to_dict())                        # conversations, findings, Lab progress…
        self.assertEqual(restored.current_scene, p.inv.current_scene)
        self.assertEqual(ri.challenge_attempts, p.ist.challenge_attempts)

    def test_branching_continues_after_resume(self):
        p = self.play_midway()
        sm.save(self.store, p.session, DATA, "case_001")
        q = Player()
        q.session = fresh_session_from(self.reopen())
        q.case_id = "case_001"
        for choice in PATHS["end_clean_sweep"][2:]:
            inv.choose(q.session, DATA, "case_001", choice, q.session["investigations"]["case_001"].step)
        self.assertEqual(q.session["investigations"]["case_001"].ending_id, "end_clean_sweep")

    def test_saving_does_not_reset_or_change_the_investigation(self):
        p = self.play_midway()
        before = (json.dumps(p.inv.to_dict()), json.dumps(p.ist.to_dict()))
        sm.save(self.store, p.session, DATA, "case_001")
        sm.save(self.store, p.session, DATA, "case_001")
        self.assertEqual((json.dumps(p.inv.to_dict()), json.dumps(p.ist.to_dict())), before)

    def test_resume_does_not_duplicate_rewards(self):
        p = self.play_midway()
        self.sync(p)
        sm.save(self.store, p.session, DATA, "case_001")
        xp = self.store.player()["total_xp"]
        session = fresh_session_from(self.reopen())
        self.assertEqual(ps.sync(session, DATA, self.store).xp_gained, 0)
        self.assertEqual(self.store.player()["total_xp"], xp)

    def test_completed_investigations_stay_completed(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=True)
        self.sync(p)                                                           # autosaves the closed case
        report = es.stored(p.session, "case_001")
        saves = sm.list_saves(self.store)
        self.assertEqual(saves["case_001"].status, "completed")
        session = fresh_session_from(self.reopen())
        state = session["investigations"]["case_001"]
        self.assertTrue(state.is_complete)
        self.assertEqual(es.stored(session, "case_001"), report)               # the frozen evaluation comes back
        self.assertEqual(self.store.case_records(DATA.cases)["case_001"].status, "solved")
        self.assertEqual(ps.sync(session, DATA, self.store).xp_gained, 0)

    def test_multiple_saves_do_not_overwrite_each_other(self):
        a = self.play_midway()
        b = Player("case_002")
        b.choose("ch_002_logs")
        sm.save(self.store, a.session, DATA, "case_001")
        sm.save(self.store, b.session, DATA, "case_002")
        saves = sm.list_saves(self.store)
        self.assertEqual(set(saves), {"case_001", "case_002"})
        self.assertEqual(sm.load(self.store, DATA, "case_001")["investigation"].to_dict(), a.inv.to_dict())
        self.assertEqual(sm.load(self.store, DATA, "case_002")["investigation"].to_dict(), b.inv.to_dict())
        a.choose(PATHS["end_clean_sweep"][2])
        sm.save(self.store, a.session, DATA, "case_001")                       # same case: replaces its own slot only
        self.assertEqual(sm.load(self.store, DATA, "case_002")["investigation"].to_dict(), b.inv.to_dict())

    def test_resume_callback_navigates_and_restores(self):
        p = self.play_midway()
        sm.save(self.store, p.session, DATA, "case_001")
        session = {}
        nav.init_state(session)
        with mock.patch.object(ps, "store_for", return_value=self.store):
            self.assertTrue(ps.resume_case(session, DATA, "case_001"))
        self.assertEqual(session[nav.STATE_SCREEN], "investigation")
        self.assertEqual(session[nav.STATE_ACTIVE_CASE], "case_001")
        self.assertEqual(ps.pop_flash(session)["kind"], "resumed")

    def test_save_callback_messages(self):
        p = self.play_midway()
        with mock.patch.object(ps, "store_for", return_value=self.store):
            self.assertTrue(ps.save_case(p.session, DATA, "case_001"))
            self.assertEqual(ps.pop_flash(p.session)["kind"], "saved")
            self.assertFalse(ps.save_case({}, DATA, "case_003"))               # nothing to save
            self.assertEqual(ps.pop_flash({}) , None)
        with mock.patch.object(ps, "store_for", return_value=None):
            self.assertFalse(ps.save_case(p.session, DATA, "case_001"))
            self.assertIn("unavailable", ps.pop_flash(p.session)["message"])


class CorruptSaveTests(TempDBCase):
    def setUp(self):
        super().setUp()
        self.p = Player()
        self.p.choose(*PATHS["end_clean_sweep"][:2])
        sm.save(self.store, self.p.session, DATA, "case_001")

    def tamper(self, mutate, fix_checksum=True):
        row = self.store.db.one("SELECT payload FROM saves WHERE case_id = 'case_001'")
        payload = json.loads(row["payload"])
        mutate(payload)
        with self.store.db.transaction() as conn:
            conn.execute("UPDATE saves SET payload = ?, checksum = ? WHERE case_id = 'case_001'",
                         (json.dumps(payload), sm.checksum(payload) if fix_checksum else "0" * 64))

    def assert_refused(self, fragment):
        with self.assertRaises(sm.SaveError) as ctx:
            sm.load(self.store, DATA, "case_001")
        self.assertIn(fragment, str(ctx.exception))

    def test_integrity_check(self):
        self.tamper(lambda p: p["investigation"].update(step=99), fix_checksum=False)
        self.assert_refused("integrity")

    def test_unreadable_payload(self):
        with self.store.db.transaction() as conn:
            conn.execute("UPDATE saves SET payload = '{broken' WHERE case_id = 'case_001'")
        self.assert_refused("corrupted")

    def test_unknown_scene_evidence_and_version(self):
        self.tamper(lambda p: p["investigation"].update(current_scene="scene_that_never_was"))
        self.assert_refused("scene")
        self.tamper(lambda p: p["investigation"].update(current_scene="server_logs", unlocked_evidence=["ev_101_refund_api_log"]))
        self.assert_refused("evidence")
        self.tamper(lambda p: p.update(version=99))
        self.assert_refused("not supported")

    def test_incomplete_payload_and_wrong_case(self):
        self.tamper(lambda p: p.update(version=1, investigation={"nonsense": True}))
        self.assert_refused("incomplete")
        self.tamper(lambda p: p.update(case_id="case_002"))
        self.assert_refused("different case")

    def test_missing_save_and_failed_resume_leave_session_untouched(self):
        with self.assertRaises(sm.SaveError):
            sm.load(self.store, DATA, "case_004")
        self.tamper(lambda p: p["investigation"].update(current_scene="nowhere"))
        session = {"investigations": {"case_001": self.p.inv}}
        with mock.patch.object(ps, "store_for", return_value=self.store):
            self.assertFalse(ps.resume_case(session, DATA, "case_001"))
        self.assertIs(session["investigations"]["case_001"], self.p.inv)
        self.assertIn("Could not resume", ps.pop_flash(session)["message"])

    def test_stale_evaluation_in_a_save_is_dropped(self):
        q = Player().play(PATHS["end_clean_sweep"], thorough=False)
        sm.save(self.store, q.session, DATA, "case_001")
        self.tamper(lambda p: p["evaluation"].update(run_id="someone-else"))
        loaded = sm.load(self.store, DATA, "case_001")
        self.assertIsNone(loaded["evaluation"])
        session = {}
        sm.restore(session, DATA, "case_001", loaded)
        self.assertEqual(es.report_for(session, DATA, "case_001").ending_id, "end_clean_sweep")   # recomputed
