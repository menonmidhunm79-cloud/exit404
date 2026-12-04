"""Phase 4 — safety of the scenario integration, network overlay, sessions and reuse."""

import copy
import json
import unittest

from tests.phase4_helpers import DATA, CaseSession
from engines import interaction_session as isess
from engines import investigation_session as inv
from engines.evidence_network import build_evidence_network
from engines.interaction_validator import condition_leaves, ending_protected_keys, validate_case
from engines.scenario_engine import ScenarioEngine, ScenarioError, explore


def all_external_effects(case_id):
    """Every effect any conversation or examination of the case can apply."""
    effects = []
    for script in DATA.interactions.get(case_id, {}).get("characters", {}).values():
        for topic in script.get("topics", []):
            for outcome in [topic] + topic.get("variants", []):
                if outcome.get("effects"):
                    effects.append(outcome["effects"])
    for entry in DATA.examinations.get(case_id, {}).get("evidence", {}).values():
        for f in entry.get("findings", []):
            if f.get("effects"):
                effects.append(f["effects"])
    return effects


class EndingSafetyTests(unittest.TestCase):
    def test_effects_never_touch_ending_conditions(self):
        engine = inv.engine_for_case(DATA, "case_001")
        protected = ending_protected_keys(engine)
        self.assertIn("accused_sam", protected["flag"])
        for effects in all_external_effects("case_001"):
            for flag in effects.get("set_flags", []):
                self.assertNotIn(flag, protected.get("flag", set()))
            for counter in effects.get("add_counters", {}):
                self.assertNotIn(counter, protected.get("counter", set()))

    def test_all_six_endings_reachable_even_with_every_external_effect(self):
        engine = inv.engine_for_case(DATA, "case_001")
        baseline = explore(engine)
        self.assertEqual(len(baseline.endings), 6)

        class Boosted(ScenarioEngine):
            """Start state with every conversation / examination effect already applied."""
            def start(self_inner):
                state = ScenarioEngine.start(self_inner)
                for i, effects in enumerate(all_external_effects("case_001")):
                    self_inner.apply_external(state, effects, f"test:{i}")
                return state

        boosted = explore(Boosted(engine.scenario))
        self.assertFalse(boosted.truncated)
        self.assertEqual(boosted.dead_ends, [])
        self.assertEqual(set(boosted.endings), set(baseline.endings))

    def test_apply_external_guards(self):
        engine = inv.engine_for_case(DATA, "case_001")
        state = engine.start()
        with self.assertRaises(ScenarioError):
            engine.apply_external(state, {"complete_objectives": ["obj_access"]}, "test")
        with self.assertRaises(ScenarioError):
            engine.apply_external(state, {"unlock_scenes": ["nowhere"]}, "test")
        result = engine.apply_external(state, {"unlock_evidence": ["ev_005_vpn_capture"]}, "test")
        self.assertEqual(result.new_evidence, ["ev_005_vpn_capture"])
        self.assertEqual(state.step, 0)

    def test_closed_investigation_ignores_external_effects(self):
        engine = inv.engine_for_case(DATA, "case_001")
        state = engine.start()
        for c in ["ch_open_logs", "ch_logs_to_warroom", "ch_premature_accuse", "ch_hold_case"]:
            engine.make_choice(state, c)
        before = json.dumps(state.to_dict())
        engine.apply_external(state, {"unlock_evidence": ["ev_006_contractor_account"]}, "test")
        self.assertEqual(json.dumps(state.to_dict()), before)


class ValidationTests(unittest.TestCase):
    def test_project_interactions_valid(self):
        for case_id in ("case_001", "case_002"):
            case = DATA.get_case(case_id)
            errors, _ = validate_case(case_id, DATA.interactions[case_id], DATA.examinations[case_id],
                                      inv.engine_for_case(DATA, case_id), case, DATA.evidence, DATA.characters)
            self.assertEqual(errors, [], case_id)

    def test_validator_catches_unsafe_and_broken_data(self):
        script = copy.deepcopy(DATA.interactions["case_001"])
        exams = copy.deepcopy(DATA.examinations["case_001"])
        topics = script["characters"]["char_lena_fischer"]["topics"]
        topics[0]["effects"] = {"set_flags": ["accused_sam"]}                 # ending flag
        topics[1]["effects"] = {"complete_objectives": ["obj_access"]}        # not allowed outside scenes
        topics[2]["requires"] = {"finding": "f_missing"}                       # unknown reference
        topics[3]["topic_id"] = topics[4]["topic_id"]                          # duplicate id
        exams["evidence"]["ev_001_auth_log"]["findings"][0]["effects"] = {"unlock_evidence": ["ev_999"]}
        script["contradictions"][0]["evidence_id"] = "ev_999"
        errors, _ = validate_case("case_001", script, exams, inv.engine_for_case(DATA, "case_001"),
                                  DATA.get_case("case_001"), DATA.evidence, DATA.characters)
        text = "\n".join(errors)
        for fragment in ("which an ending condition reads", "'complete_objectives' is not allowed",
                         "unknown finding 'f_missing'", "duplicate topic_id", "unknown evidence 'ev_999'"):
            self.assertIn(fragment, text)

    def test_condition_leaves(self):
        self.assertEqual(condition_leaves({"all": [{"flag": "a"}, {"not": {"visited": "b"}}]}), [("flag", "a"), ("visited", "b")])


class NetworkOverlayTests(unittest.TestCase):
    def build(self, c):
        overlay = isess.network_overlay(c.session, DATA, "case_001")
        return build_evidence_network(DATA, c.dialogue.scenario_engine, c.inv, overlay=overlay)

    def test_contradiction_edges_and_sources(self):
        c = CaseSession()
        c.examine("ev_002_phish_email", "f_002_replyto")
        c.examine("ev_001_auth_log", "f_001_exit")
        c.talk("char_mira_kade", "mira_capture")
        c.talk("char_sam_okoro", "sam_whereabouts")
        c.examine("ev_005_vpn_capture", "f_005_cert")
        g = self.build(c)
        self.assertEqual(g.meta["contradictions"], 1)
        self.assertIn(("evidence:ev_005_vpn_capture", "person:char_sam_okoro", "contradicts"),
                      {(e.source, e.target, e.kind) for e in g.edges})
        self.assertIn("event:conversation:char_mira_kade", {n.node_id for n in g.nodes})
        self.assertEqual(g.node("evidence:ev_005_vpn_capture").meta["examined"], (1, 2))

    def test_overlay_never_reveals_locked_evidence(self):
        c = CaseSession()
        overlay = {"examined": {"ev_006_contractor_account": (2, 2)},
                   "contradictions": [{"character_id": "char_sam_okoro", "evidence_id": "ev_006_contractor_account"}]}
        g = build_evidence_network(DATA, c.dialogue.scenario_engine, c.inv, overlay=overlay)
        blob = json.dumps([n.__dict__ for n in g.nodes] + [e.__dict__ for e in g.edges], default=str)
        self.assertNotIn("ev_006", blob)
        self.assertEqual(g.meta["contradictions"], 0)

    def test_network_without_overlay_unchanged(self):
        c = CaseSession()
        g = build_evidence_network(DATA, c.dialogue.scenario_engine, c.inv)
        self.assertTrue(all(e.kind in ("uncovered", "linked") for e in g.edges))


class SessionTests(unittest.TestCase):
    def test_restart_resets_interactions(self):
        c = CaseSession()
        c.talk("char_mira_kade", "mira_next")
        inv.restart(c.session, DATA, "case_001")
        self.assertEqual(isess.get_state(c.session, "case_001").transcript, [])

    def test_no_investigation_gives_error_flash(self):
        session = {}
        self.assertIsNone(isess.talk(session, DATA, "case_001", "char_mira_kade", "mira_next", 0))
        self.assertEqual(isess.pop_flash(session)["kind"], "error")

    def test_open_interview_navigates(self):
        c = CaseSession()
        from engines import navigation as nav
        nav.init_state(c.session)
        isess.open_interview(c.session, "case_001", "char_mira_kade")
        self.assertEqual((c.session["screen"], c.session[isess.STATE_CHARACTER]), ("interview", "char_mira_kade"))

    def test_state_round_trip(self):
        from engines.interaction_state import InteractionState
        c = CaseSession()
        c.talk("char_mira_kade", "mira_next")
        restored = InteractionState.from_dict(json.loads(json.dumps(c.ist.to_dict())))
        self.assertEqual(restored.to_dict(), c.ist.to_dict())


class ReuseTests(unittest.TestCase):
    def test_case002_conversation_and_examination(self):
        c = CaseSession("case_002")
        result, _ = c.talk("char_priya_menon", "priya_merchants")
        self.assertEqual(result.new_evidence, ["ev_102_merchant_statement"])
        c.choose("ch_002_logs")
        c.talk("char_victor_hale", "victor_debug")
        result, _ = c.examine("ev_101_refund_api_log", "f_101_debug")
        self.assertEqual([x["contradiction_id"] for x in result.new_contradictions], ["victor_c1"])
        self.assertIn("victor_route", c.topics("char_victor_hale"))

    def test_cases_without_scripts_still_work(self):
        for case_id in ("case_003", "case_004"):
            dialogue, exam = isess.systems(DATA, case_id)
            state = dialogue.scenario_engine.start()
            from engines.interaction_state import InteractionState
            ist = InteractionState(case_id=case_id)
            self.assertEqual(dialogue.contacts(state, ist), [])
            entries = exam.entries(state, ist)
            self.assertEqual(len(entries), 1)
            self.assertTrue(entries[0]["category"])                    # derived from evidence type


if __name__ == "__main__":
    unittest.main()
