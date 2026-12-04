"""Session layer (what the UI calls) and navigation integration — on plain dicts."""

import unittest

from tests.helpers import ROOT  # noqa: F401
from engines import investigation_session as inv
from engines import load_game_data, navigation as nav, validate_game_data


class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_game_data()

    def setUp(self):
        self.session = {}
        nav.init_state(self.session)

    def test_project_data_validates(self):
        report = validate_game_data(self.data)
        self.assertTrue(report.ok, report.errors)

    def test_every_case_has_an_engine(self):
        for case_id in self.data.cases:
            with self.subTest(case=case_id):
                self.assertIsNotNone(inv.engine_for_case(self.data, case_id))
        self.assertIsNone(inv.engine_for_case(self.data, "case_999"))

    def test_start_or_resume_is_idempotent(self):
        first = inv.start_or_resume(self.session, self.data, "case_001")
        inv.choose(self.session, self.data, "case_001", "ch_open_logs", expected_step=0)
        again = inv.start_or_resume(self.session, self.data, "case_001")
        self.assertIs(first, again)
        self.assertEqual(again.current_scene, "server_logs")

    def test_choose_records_flash_and_rejects_stale(self):
        inv.start_or_resume(self.session, self.data, "case_001")
        result = inv.choose(self.session, self.data, "case_001", "ch_open_logs", expected_step=0)
        self.assertIsNotNone(result)
        self.assertEqual(inv.pop_flash(self.session)["kind"], "result")
        self.assertIsNone(inv.choose(self.session, self.data, "case_001", "ch_open_logs", expected_step=0))
        flash = inv.pop_flash(self.session)
        self.assertEqual((flash["kind"], flash["error_type"]), ("error", "StaleDecisionError"))
        self.assertIsNone(inv.choose(self.session, self.data, "case_001", "ch_bogus", expected_step=1))
        self.assertEqual(inv.pop_flash(self.session)["error_type"], "InvalidChoiceError")
        self.assertEqual(inv.get_state(self.session, "case_001").step, 1)

    def test_state_survives_navigation(self):
        nav.enter_investigation(self.session, "case_001")
        inv.start_or_resume(self.session, self.data, "case_001")
        inv.choose(self.session, self.data, "case_001", "ch_network_feeds", expected_step=0)
        for screen in ("hq", "library", "profile", "menu"):
            nav.go_to(self.session, screen)
        nav.enter_investigation(self.session, "case_001")
        state = inv.start_or_resume(self.session, self.data, "case_001")
        self.assertEqual(state.current_scene, "network_analysis")
        self.assertEqual(self.session["screen"], "investigation")
        self.assertEqual(self.session["active_case_id"], "case_001")

    def test_investigations_are_per_case(self):
        inv.start_or_resume(self.session, self.data, "case_001")
        inv.start_or_resume(self.session, self.data, "case_002")
        inv.choose(self.session, self.data, "case_002", "ch_002_logs", expected_step=0)
        self.assertEqual(inv.get_state(self.session, "case_001").current_scene, "breach_alert")
        self.assertEqual(inv.get_state(self.session, "case_002").current_scene, "debug_route")   # Phase 9.1 scenario

    def test_endings_seen_and_restart(self):
        inv.start_or_resume(self.session, self.data, "case_001")
        for step, choice in enumerate(["ch_open_logs", "ch_logs_to_warroom", "ch_premature_accuse", "ch_hold_case"]):
            inv.choose(self.session, self.data, "case_001", choice, expected_step=step)
        self.assertEqual(inv.endings_seen(self.session, "case_001"), ["end_cold_case"])
        fresh = inv.restart(self.session, self.data, "case_001")
        self.assertEqual((fresh.step, fresh.current_scene), (0, "breach_alert"))
        self.assertEqual(inv.endings_seen(self.session, "case_001"), ["end_cold_case"])  # discoveries persist

    def test_completed_briefing_indices(self):
        state = inv.start_or_resume(self.session, self.data, "case_001")
        for step, choice in enumerate(["ch_open_logs", "ch_trace_mfa"]):
            inv.choose(self.session, self.data, "case_001", choice, expected_step=step)
        self.assertEqual(inv.completed_briefing_indices(self.data, state), [0])
        self.assertEqual(inv.completed_briefing_indices(self.data, None), [])

    def test_no_engine_flash(self):
        self.assertIsNone(inv.choose(self.session, self.data, "case_001", "ch_open_logs", expected_step=0))
        self.assertEqual(inv.pop_flash(self.session)["kind"], "error")


if __name__ == "__main__":
    unittest.main()
