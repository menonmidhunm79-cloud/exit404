"""Phase 4 — Evidence Vault listing, search/filter and evidence examination."""

import json
import unittest

from tests.phase4_helpers import DATA, CaseSession
from engines.dialogue_engine import StaleInteractionError, UnavailableError
from engines.evidence_vault import (
    DuplicateFindingError,
    LockedEvidenceError,
    filter_entries,
    load_dataset,
)


class VaultListingTests(unittest.TestCase):
    def test_only_discovered_evidence_listed(self):
        c = CaseSession()
        entries = c.exam.entries(c.inv, c.ist)
        self.assertEqual([e["evidence_id"] for e in entries], ["ev_001_auth_log", "ev_002_phish_email"])
        self.assertEqual(c.exam.sealed_count(c.inv), 4)

    def test_entries_never_leak_locked_evidence(self):
        c = CaseSession()
        blob = json.dumps(c.exam.entries(c.inv, c.ist))
        for ev_id in ("ev_003_chat_export", "ev_004_transfer_batch", "ev_005_vpn_capture", "ev_006_contractor_account"):
            self.assertNotIn(ev_id, blob)
            self.assertNotIn(DATA.evidence[ev_id]["title"], blob)

    def test_entry_fields(self):
        c = CaseSession()
        e = c.exam.entries(c.inv, c.ist)[0]
        for key in ("short_id", "title", "category", "importance", "relevance", "summary", "source", "collected_at",
                    "discovered_step", "discovered_via", "status", "findings_done", "findings_total"):
            self.assertIn(key, e)
        self.assertEqual((e["short_id"], e["category"], e["importance"]), ("EV-001", "Access logs", "critical"))
        self.assertEqual((e["status"], e["discovered_via"]), ("unexamined", "Scene — The Call"))

    def test_discovery_source_recorded(self):
        c = CaseSession()
        c.examine("ev_002_phish_email", "f_002_replyto")
        c.examine("ev_001_auth_log", "f_001_exit")
        c.talk("char_mira_kade", "mira_capture")
        entry = next(e for e in c.exam.entries(c.inv, c.ist) if e["evidence_id"] == "ev_005_vpn_capture")
        self.assertEqual(entry["discovered_via"], "Interview — Mira Kade")

    def test_search_filter_sort(self):
        c = CaseSession().choose("ch_interview_lena", "ch_reassure_lena")
        entries = c.exam.entries(c.inv, c.ist)
        self.assertEqual([e["short_id"] for e in filter_entries(entries, "phish")], ["EV-002"])
        self.assertEqual([e["short_id"] for e in filter_entries(entries, "ev-003")], ["EV-003"])
        self.assertEqual([e["short_id"] for e in filter_entries(entries, "lena")], ["EV-003"])     # linked person
        self.assertEqual(len(filter_entries(entries, category="Communications")), 2)
        self.assertEqual([e["short_id"] for e in filter_entries(entries, sort="importance")][-1], "EV-003")
        c.examine("ev_001_auth_log", "f_001_exit")
        entries = c.exam.entries(c.inv, c.ist)
        self.assertEqual([e["short_id"] for e in filter_entries(entries, status="in_progress")], ["EV-001"])
        self.assertEqual([e["short_id"] for e in filter_entries(entries, "anonymising")], ["EV-001"])  # revealed finding text


class ExaminationTests(unittest.TestCase):
    def test_examine_reveals_finding_and_status(self):
        c = CaseSession()
        result, flash = c.examine("ev_001_auth_log", "f_001_exit")
        self.assertIn("exit node", result.lines[0])
        self.assertEqual(flash["action"], "examination")
        self.assertEqual(c.exam.status(c.inv, c.ist, "ev_001_auth_log"), "in_progress")
        c.examine("ev_001_auth_log", "f_001_mfa")
        c.examine("ev_001_auth_log", "f_001_sessions")
        self.assertEqual(c.exam.status(c.inv, c.ist, "ev_001_auth_log"), "complete")

    def test_duplicate_finding_rejected(self):
        c = CaseSession()
        c.examine("ev_001_auth_log", "f_001_exit")
        with self.assertRaises(DuplicateFindingError):
            c.exam.examine(c.inv, c.ist, "ev_001_auth_log", "f_001_exit")
        self.assertEqual(c.ist.findings["ev_001_auth_log"], ["f_001_exit"])
        self.assertEqual(c.inv.counters["leads"], 1)                   # effect applied once

    def test_locked_evidence_cannot_be_examined_or_viewed(self):
        c = CaseSession()
        with self.assertRaises(LockedEvidenceError):
            c.exam.examine(c.inv, c.ist, "ev_005_vpn_capture", "f_005_cert")
        with self.assertRaises(LockedEvidenceError):
            c.exam.view(c.inv, c.ist, "ev_005_vpn_capture")
        with self.assertRaises(LockedEvidenceError):
            c.exam.finding_views(c.inv, c.ist, "ev_006_contractor_account")
        self.assertEqual(c.ist.seq, 0)

    def test_requirements_and_hints(self):
        c = CaseSession()
        views = {v.finding.finding_id: v for v in c.exam.finding_views(c.inv, c.ist, "ev_002_phish_email")}
        self.assertFalse(views["f_002_registrant"].available)
        self.assertIn("sender domain", views["f_002_registrant"].reason)
        self.assertNotIn("Perimeter", views["f_002_origin"].reason)     # hints never name locked evidence
        with self.assertRaises(UnavailableError):
            c.exam.examine(c.inv, c.ist, "ev_002_phish_email", "f_002_registrant")
        c.examine("ev_002_phish_email", "f_002_domain")
        c.examine("ev_002_phish_email", "f_002_replyto")
        c.examine("ev_002_phish_email", "f_002_registrant")
        self.assertEqual(c.inv.counters["leads"], 2)

    def test_unknown_finding_and_stale_sequence(self):
        c = CaseSession()
        with self.assertRaises(UnavailableError):
            c.exam.examine(c.inv, c.ist, "ev_001_auth_log", "f_999")
        with self.assertRaises(StaleInteractionError):
            c.exam.examine(c.inv, c.ist, "ev_001_auth_log", "f_001_exit", expected_seq=5)

    def test_finding_unlocks_investigation_opportunity(self):
        c = CaseSession().choose("ch_open_logs", "ch_logs_to_warroom")
        result, _ = c.examine("ev_002_phish_email", "f_002_replyto")
        self.assertEqual(result.new_scenes, ["dormant_account"])
        self.assertIn("ch_warroom_dormant", [ch.choice_id for ch in c.dialogue.scenario_engine.available_choices(c.inv)])

    def test_leads_from_examination_open_the_money_trail(self):
        c = CaseSession().choose("ch_open_logs", "ch_logs_to_warroom")   # 1 lead, gate closed
        gate = lambda: "ch_follow_money" in [ch.choice_id for ch in c.dialogue.scenario_engine.available_choices(c.inv)]
        self.assertFalse(gate())
        c.examine("ev_002_phish_email", "f_002_replyto")
        c.examine("ev_001_auth_log", "f_001_exit")
        self.assertTrue(gate())

    def test_views_and_highlights(self):
        c = CaseSession()
        log = c.exam.view(c.inv, c.ist, "ev_001_auth_log")
        self.assertEqual(log["columns"][0], "timestamp")
        self.assertEqual(len(log["rows"]), 9)
        self.assertEqual(log["highlights"], [])
        c.examine("ev_001_auth_log", "f_001_exit")
        self.assertEqual(c.exam.view(c.inv, c.ist, "ev_001_auth_log")["highlights"], ["185.220.101.47"])
        email = c.exam.view(c.inv, c.ist, "ev_002_phish_email")
        self.assertEqual(email["kind"], "email")
        self.assertIn(["Reply-To", "sam.ext.ops@inboxvault.co"], email["headers"])

    def test_every_case001_view_renders(self):
        c = CaseSession()
        for ev_id in DATA.examinations["case_001"]["evidence"]:
            if ev_id not in c.inv.unlocked_evidence:
                c.inv.unlocked_evidence.append(ev_id)     # test-only: pretend it was discovered
            view = c.exam.view(c.inv, c.ist, ev_id)
            self.assertIn(view["kind"], ("email", "log", "table", "chat", "record"))

    def test_load_dataset_missing_file(self):
        self.assertEqual(load_dataset("nope.csv"), {"columns": [], "rows": []})


if __name__ == "__main__":
    unittest.main()
