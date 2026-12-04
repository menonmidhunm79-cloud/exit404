"""Phase 4 — character interactions and the dialogue engine (Case 001)."""

import unittest

from tests.phase4_helpers import CaseSession
from engines.dialogue_engine import DialogueEngine

MIRA, LENA, ARJUN, SAM = "char_mira_kade", "char_lena_fischer", "char_arjun_rao", "char_sam_okoro"


class AvailabilityTests(unittest.TestCase):
    def test_contacts_follow_investigation_progress(self):
        c = CaseSession()
        available = {p["character_id"]: p["available"] for p in c.dialogue.contacts(c.inv, c.ist)}
        self.assertEqual(available, {MIRA: True, LENA: False, ARJUN: False, SAM: False})
        c.choose("ch_interview_lena")
        self.assertTrue(c.profile(LENA)["available"])
        c.examine("ev_002_phish_email", "f_002_domain")
        self.assertTrue(c.profile(ARJUN)["available"])
        c.examine("ev_002_phish_email", "f_002_replyto")          # contractor lead
        self.assertTrue(c.profile(SAM)["available"])

    def test_unavailable_character_cannot_be_interviewed(self):
        c = CaseSession()
        _, flash = c.talk(SAM, "sam_whereabouts", expect_ok=False)
        self.assertEqual(flash["error_type"], "UnavailableError")
        self.assertEqual(c.ist.seq, 0)

    def test_unscripted_character_rejected(self):
        c = CaseSession()
        _, flash = c.talk("char_priya_menon", "anything", expect_ok=False)
        self.assertEqual(flash["error_type"], "UnavailableError")


class TrustAndReactionTests(unittest.TestCase):
    def test_trust_modifiers_from_scenario_choices(self):
        calm = CaseSession().choose("ch_interview_lena", "ch_reassure_lena")
        harsh = CaseSession().choose("ch_interview_lena", "ch_pressure_lena")
        self.assertEqual(calm.trust(LENA), 85)     # 75 + 10 cooperative
        self.assertEqual(harsh.trust(LENA), 35)    # 75 - 40 hostile
        self.assertEqual(harsh.profile(LENA)["relationship"], "Guarded")
        self.assertEqual(harsh.profile(LENA)["status"], "Hostile witness")

    def test_conversation_changes_trust_and_reaction(self):
        c = CaseSession().choose("ch_interview_lena", "ch_pressure_lena")
        result, _ = c.talk(LENA, "lena_apologise")
        self.assertEqual(result.trust_delta, 25)
        self.assertEqual(c.trust(LENA), 60)
        self.assertEqual(c.profile(LENA)["reaction"], "wary")
        self.assertEqual(c.profile(LENA)["status"], "Witness")

    def test_trust_is_clamped(self):
        self.assertEqual(DialogueEngine.relationship(100), "Trusted")
        self.assertEqual(DialogueEngine.relationship(0), "Hostile")
        c = CaseSession()
        c.ist.trust_delta[MIRA] = 500
        self.assertEqual(c.trust(MIRA), 100)

    def test_conditional_greetings(self):
        c = CaseSession().choose("ch_interview_lena", "ch_pressure_lena")
        self.assertIn("said what I had to say", c.dialogue.greeting(c.inv, c.ist, LENA))
        c.talk(LENA, "lena_apologise")
        self.assertEqual(c.dialogue.greeting(c.inv, c.ist, LENA), "Fine. Go on.")


class ConditionalDialogueTests(unittest.TestCase):
    def test_variant_depends_on_trust(self):
        harsh = CaseSession().choose("ch_interview_lena", "ch_pressure_lena")
        calm = CaseSession().choose("ch_interview_lena", "ch_reassure_lena")
        r1, _ = harsh.talk(LENA, "lena_alert")
        r2, _ = calm.talk(LENA, "lena_alert")
        self.assertNotEqual(r1.lines, r2.lines)
        self.assertEqual(r1.reaction, "guarded")
        self.assertEqual(r2.reaction, "earnest")

    def test_variant_depends_on_progress(self):
        c = CaseSession()
        first, _ = c.talk(MIRA, "mira_next")
        c.examine("ev_001_auth_log", "f_001_exit")
        second, _ = c.talk(MIRA, "mira_next")
        self.assertIn("gateway logs", first.lines[0])
        self.assertIn("Contractors", second.lines[0])

    def test_follow_up_requires_previous_question_and_trust(self):
        c = CaseSession().choose("ch_interview_lena", "ch_pressure_lena")
        view = {v.topic.topic_id: v for v in c.dialogue.topic_views(c.inv, c.ist, LENA)}
        self.assertTrue(view["lena_account"].visible and not view["lena_account"].available)
        c.talk(LENA, "lena_alert")
        _, flash = c.talk(LENA, "lena_account", expect_ok=False)      # trust 35 < 50
        self.assertEqual(flash["error_type"], "UnavailableError")
        c.talk(LENA, "lena_apologise")
        result, _ = c.talk(LENA, "lena_account")
        self.assertIn("s.okoro_ext", result.lines[0])

    def test_evidence_questions_hidden_until_earned(self):
        c = CaseSession()
        c.examine("ev_002_phish_email", "f_002_replyto")
        self.assertNotIn("sam_vpn", c.topics(SAM))                  # needs the certificate finding
        self.assertNotIn("sam_account", c.topics(SAM))              # needs the contractor record
        self.assertIn("sam_email", c.topics(SAM))                  # unlocked by the reply-to finding
        self.assertGreater(c.dialogue.hidden_topic_count(c.inv, c.ist, SAM), 0)

    def test_profile_facts_change_with_progress(self):
        c = CaseSession()
        c.examine("ev_002_phish_email", "f_002_replyto")
        before = c.profile(SAM)
        self.assertEqual(len(before["facts"]), 1)
        c.examine("ev_002_phish_email", "f_002_domain")
        c.examine("ev_002_phish_email", "f_002_registrant")
        after = c.profile(SAM)
        self.assertTrue(any("phishing domain" in f["text"] for f in after["facts"]))
        self.assertEqual(after["hidden_facts"], before["hidden_facts"] - 1)
        self.assertTrue(any(r["label"] == "Phished his security key" for r in after["relationships"]))


class StatementsAndContradictionsTests(unittest.TestCase):
    def test_statement_recorded_once(self):
        c = CaseSession().choose("ch_open_logs", "ch_trace_mfa")
        result, _ = c.talk(ARJUN, "arjun_email")
        self.assertEqual([s["statement_id"] for s in result.new_statements], ["arjun_s1"])
        self.assertEqual(c.ist.statement_ids(), ["arjun_s1"])

    def test_contradiction_from_statement_plus_finding(self):
        c = CaseSession().choose("ch_open_logs", "ch_trace_mfa")
        c.talk(ARJUN, "arjun_email")
        result, _ = c.examine("ev_001_auth_log", "f_001_mfa")
        self.assertEqual([x["contradiction_id"] for x in result.new_contradictions], ["arjun_c1"])
        self.assertEqual(c.profile(ARJUN)["status"], "Victim (compromised credentials)")
        result, _ = c.talk(ARJUN, "arjun_code")                       # confront unlocked by the finding
        self.assertEqual(result.new_contradictions, [])               # detected only once
        self.assertIn("arjun_s2", c.ist.statement_ids())

    def test_contradiction_order_independent(self):
        a = CaseSession()
        a.examine("ev_002_phish_email", "f_002_replyto")
        a.talk(SAM, "sam_whereabouts")
        a.talk(MIRA, "mira_capture", expect_ok=False)                 # needs 2 leads; has 1
        a.examine("ev_001_auth_log", "f_001_exit")
        a.talk(MIRA, "mira_capture")
        a.examine("ev_005_vpn_capture", "f_005_cert")
        b = CaseSession()
        b.examine("ev_002_phish_email", "f_002_replyto")
        b.examine("ev_001_auth_log", "f_001_exit")
        b.talk(MIRA, "mira_capture")
        b.examine("ev_005_vpn_capture", "f_005_cert")
        b.talk(SAM, "sam_whereabouts")
        self.assertEqual(a.ist.contradiction_ids(), ["sam_c1"])
        self.assertEqual(b.ist.contradiction_ids(), ["sam_c1"])

    def test_sam_breaks_and_closes_conversation(self):
        c = CaseSession().choose("ch_network_feeds", "ch_trace_vpn", "ch_vpn_to_dormant")
        c.talk(SAM, "sam_whereabouts")
        c.examine("ev_005_vpn_capture", "f_005_cert")
        result, _ = c.talk(SAM, "sam_account")                        # variant after contradiction
        self.assertIn("noticed it still worked", result.lines[0])
        self.assertIn("sam_c2", c.ist.contradiction_ids())
        self.assertEqual(c.profile(SAM)["status"], "Prime suspect")
        c.talk(SAM, "sam_pressure")
        self.assertTrue(c.profile(SAM)["closed"])
        self.assertEqual(c.dialogue.topic_views(c.inv, c.ist, SAM), [])
        _, flash = c.talk(SAM, "sam_role", expect_ok=False)
        self.assertEqual(flash["error_type"], "UnavailableError")


class DuplicateProtectionTests(unittest.TestCase):
    def test_once_topic_cannot_repeat(self):
        c = CaseSession()
        c.examine("ev_002_phish_email", "f_002_replyto")
        c.talk(SAM, "sam_whereabouts")
        _, flash = c.talk(SAM, "sam_whereabouts", expect_ok=False)
        self.assertEqual(flash["error_type"], "UnavailableError")
        self.assertEqual(c.ist.asked[SAM], ["sam_whereabouts"])

    def test_stale_click_rejected(self):
        c = CaseSession()
        seq = c.ist.seq
        c.talk(MIRA, "mira_next")
        from engines import interaction_session as isess
        from tests.phase4_helpers import DATA
        self.assertIsNone(isess.talk(c.session, DATA, "case_001", MIRA, "mira_next", seq))
        self.assertEqual(isess.pop_flash(c.session)["error_type"], "StaleInteractionError")
        self.assertEqual(len(c.ist.transcript), 1)

    def test_repeatable_topic_logs_each_time(self):
        c = CaseSession()
        c.talk(MIRA, "mira_next")
        c.talk(MIRA, "mira_next")
        self.assertEqual(len(c.ist.transcript_for(MIRA)), 2)


class ScenarioIntegrationTests(unittest.TestCase):
    def test_conversation_unlocks_hidden_scene_without_touching_decisions(self):
        c = CaseSession().choose("ch_interview_lena", "ch_pressure_lena", "ch_defensive_to_warroom")
        step, path = c.inv.step, list(c.inv.path())
        self.assertNotIn("dormant_account", c.inv.unlocked_scenes)
        c.talk(LENA, "lena_apologise")
        c.talk(LENA, "lena_alert")
        result, _ = c.talk(LENA, "lena_account")
        self.assertEqual(result.new_scenes, ["dormant_account"])
        self.assertEqual((c.inv.step, c.inv.path()), (step, path))
        choices = [ch.choice_id for ch in c.dialogue.scenario_engine.available_choices(c.inv)]
        self.assertIn("ch_warroom_dormant", choices)                   # new investigation opportunity
        c.choose("ch_warroom_dormant")
        self.assertEqual(c.inv.current_scene, "dormant_account")

    def test_conversation_discovers_evidence_once(self):
        c = CaseSession().choose("ch_open_logs", "ch_trace_mfa")
        c.talk(ARJUN, "arjun_email")
        result, _ = c.talk(ARJUN, "arjun_transfers")
        self.assertEqual(result.new_evidence, ["ev_004_transfer_batch"])
        c.choose("ch_mfa_to_warroom", "ch_follow_money")                  # scene would unlock it again
        self.assertEqual(c.inv.unlocked_evidence.count("ev_004_transfer_batch"), 1)

    def test_interactions_never_change_scene_or_step(self):
        c = CaseSession()
        c.examine("ev_002_phish_email", "f_002_replyto")
        c.examine("ev_001_auth_log", "f_001_exit")
        c.talk(MIRA, "mira_capture")
        self.assertEqual((c.inv.current_scene, c.inv.step, c.inv.decisions), ("breach_alert", 0, []))


if __name__ == "__main__":
    unittest.main()
