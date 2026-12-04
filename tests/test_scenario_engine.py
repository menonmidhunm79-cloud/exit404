"""Scenario engine: loading, transitions, branching, conditions, endings, safety."""

import json
import unittest

from tests.helpers import case001_engine, load_legacy_scenario, load_scenario, mini_scenario, play
from engines.investigation_state import InvestigationState
from engines.scenario_engine import (
    CONCLUDE_CHOICE_ID,
    DEFAULT_ENDING,
    InvalidChoiceError,
    InvalidTransitionError,
    InvestigationClosedError,
    Scenario,
    ScenarioDefinitionError,
    ScenarioEngine,
    ScenarioError,
    StaleDecisionError,
    explore,
    validate_definition,
)


class LoadingTests(unittest.TestCase):
    def test_all_project_scenarios_load_and_validate(self):
        for name in ("scenario_001", "scenario_002", "scenario_003", "scenario_004"):
            with self.subTest(name=name):
                data = load_scenario(name)
                engine = ScenarioEngine.from_dict(data)
                self.assertEqual(engine.scenario.scenario_id, name)
                errors, _ = validate_definition(data)
                self.assertEqual(errors, [])

    def test_case001_is_branching_schema(self):
        engine = case001_engine()
        self.assertTrue(engine.scenario.is_branching)
        self.assertEqual(len(engine.scenario.scenes), 13)
        self.assertEqual(len(engine.scenario.endings), 6)

    def test_legacy_scenarios_use_default_ending(self):
        # Phase 9.1: Cases 002–004 now ship schema 2.0 scenarios; the original 1.x files are fixtures.
        for name in ("scenario_002", "scenario_003", "scenario_004"):
            with self.subTest(name=name):
                report = explore(ScenarioEngine.from_dict(load_legacy_scenario(name)))
                self.assertEqual(set(report.endings), {DEFAULT_ENDING.ending_id})
                self.assertEqual(report.dead_ends, [])

    def test_legacy_unlocks_evidence_still_applies(self):
        engine = ScenarioEngine.from_dict(load_scenario("scenario_002"))
        state = engine.start()
        self.assertIn("ev_101_refund_api_log", state.unlocked_evidence)

    def test_malformed_definitions_rejected(self):
        with self.assertRaises(ScenarioDefinitionError):
            Scenario.from_dict({"scenario_id": "x", "scenes": []})
        with self.assertRaises(ScenarioDefinitionError):
            Scenario.from_dict({"scenario_id": "x", "scenes": [{"scene_id": "a"}, {"scene_id": "a"}]})
        with self.assertRaises(ScenarioDefinitionError):
            ScenarioEngine.from_dict({"scenario_id": "x", "entry_scene": "nope", "scenes": [{"scene_id": "a"}]})


class ValidationTests(unittest.TestCase):
    def test_mini_scenario_valid(self):
        self.assertEqual(validate_definition(mini_scenario(), evidence_ids=["ev_a"]), ([], []))

    def test_detects_definition_errors(self):
        data = mini_scenario()
        scenes = {s["scene_id"]: s for s in data["scenes"]}
        scenes["start"]["choices"][0]["next_scene"] = "missing"
        scenes["start"]["choices"][1]["ending_id"] = "end_ok"          # two destinations
        scenes["a1"]["choices"][0]["conditions"] = {"flag": "never_set"}
        scenes["a1"]["on_enter"]["complete_objectives"] = ["obj_missing"]
        scenes["hub"]["choices"][0]["choice_id"] = "go_a"               # duplicate choice id
        data["endings"] = [e for e in data["endings"] if e.get("conditions")]  # no fallback ending
        errors, _ = validate_definition(data, evidence_ids=["ev_a"])
        text = "\n".join(errors)
        for fragment in ["'missing' not defined", "exactly one of", "unknown flag 'never_set'",
                         "unknown objective 'obj_missing'", "duplicate choice_id 'go_a'", "fallback ending"]:
            self.assertIn(fragment, text)

    def test_unknown_evidence_and_speaker(self):
        data = mini_scenario()
        data["scenes"][0]["speaker_id"] = "char_nobody"
        errors, _ = validate_definition(data, evidence_ids=[], character_ids=["char_mira_kade"])
        self.assertTrue(any("unknown evidence 'ev_a'" in e for e in errors))
        self.assertTrue(any("unknown speaker 'char_nobody'" in e for e in errors))

    def test_locked_scene_without_unlock_path(self):
        data = mini_scenario()
        for s in data["scenes"]:
            if s["scene_id"] == "gated":
                s.pop("unlock_when")
        errors, _ = validate_definition(data, evidence_ids=["ev_a"])
        self.assertTrue(any("no way to be unlocked" in e for e in errors))

    def test_unreachable_scene_warning(self):
        data = mini_scenario()
        data["scenes"].append({"scene_id": "orphan", "title": "Orphan", "route": "core", "narration": "",
                               "dialogue": [], "choices": [{"choice_id": "orphan_end", "label": "x", "resolve_ending": True}]})
        _, warnings = validate_definition(data, evidence_ids=["ev_a"])
        self.assertTrue(any("'orphan' is unreachable" in w for w in warnings))


class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.engine = ScenarioEngine.from_dict(mini_scenario())

    def test_start_state(self):
        state = self.engine.start()
        self.assertEqual(state.current_scene, "start")
        self.assertEqual(state.visited, ["start"])
        self.assertEqual(state.step, 0)
        self.assertFalse(state.is_complete)

    def test_valid_choice_moves_and_applies_effects(self):
        state = self.engine.start()
        result = self.engine.make_choice(state, "go_a", expected_step=0)
        self.assertEqual((result.from_scene, result.to_scene), ("start", "a1"))
        self.assertEqual(state.current_scene, "a1")
        self.assertIn("saw_a", state.flags)
        self.assertEqual(result.new_objectives, ["obj_a"])
        self.assertEqual(result.new_evidence, ["ev_a"])
        self.assertEqual(state.counters["leads"], 1)
        self.assertEqual(state.decision_ids(), ["go_a"])

    def test_choice_from_other_scene_rejected(self):
        state = self.engine.start()
        with self.assertRaises(InvalidChoiceError):
            self.engine.make_choice(state, "a_hub")
        with self.assertRaises(InvalidChoiceError):
            self.engine.make_choice(state, "does_not_exist")
        self.assertEqual(state.step, 0)
        self.assertEqual(state.current_scene, "start")

    def test_stale_decision_not_processed_twice(self):
        state = self.engine.start()
        self.engine.make_choice(state, "go_a", expected_step=0)
        snapshot = json.dumps(state.to_dict())
        with self.assertRaises(StaleDecisionError):
            self.engine.make_choice(state, "go_a", expected_step=0)
        self.assertEqual(json.dumps(state.to_dict()), snapshot)

    def test_failed_decision_leaves_state_untouched(self):
        state = play(self.engine, ["go_a", "a_hub"])
        snapshot = json.dumps(state.to_dict())
        with self.assertRaises(InvalidChoiceError):
            self.engine.make_choice(state, "hub_gated")  # locked
        self.assertEqual(json.dumps(state.to_dict()), snapshot)

    def test_no_duplicate_visit_of_non_repeatable_scene(self):
        state = play(self.engine, ["go_a", "a_hub"])
        visible = {v.choice.choice_id for v in self.engine.choice_views(state) if v.visible}
        self.assertNotIn("hub_a", visible)
        with self.assertRaises(InvalidChoiceError):
            self.engine.make_choice(state, "hub_a")

    def test_shared_scene_is_repeatable_and_effects_apply_once(self):
        state = play(self.engine, ["go_a", "a_opt", "opt_hub"])
        self.assertEqual(state.visit_counts["hub"], 1)
        self.engine.make_choice(state, "hub_wait")
        self.assertEqual(state.visit_counts["hub"], 2)
        self.assertEqual(state.visited.count("hub"), 1)
        self.assertEqual(state.counters["waits"], 1)

    def test_once_choice_disappears(self):
        state = play(self.engine, ["go_a", "a_hub", "hub_wait"])
        ids = [c.choice_id for c in self.engine.available_choices(state)]
        self.assertNotIn("hub_wait", ids)
        with self.assertRaises(InvalidChoiceError):
            self.engine.make_choice(state, "hub_wait")

    def test_closed_investigation_rejects_choices(self):
        state = play(self.engine, ["go_a", "a_hub", "hub_quit"])
        self.assertTrue(state.is_complete)
        with self.assertRaises(InvestigationClosedError):
            self.engine.make_choice(state, "hub_b")
        self.assertEqual(self.engine.choice_views(state), [])

    def test_state_from_other_scenario_rejected(self):
        state = case001_engine().start()
        with self.assertRaises(ScenarioError):
            self.engine.make_choice(state, "go_a")

    def test_direct_transition_into_locked_scene_blocked(self):
        state = self.engine.start()
        with self.assertRaises(InvalidTransitionError):
            self.engine._enter(state, "gated", type("D", (), {"evidence": [], "objectives": [], "scenes": []})())


class BranchingTests(unittest.TestCase):
    def setUp(self):
        self.engine = ScenarioEngine.from_dict(mini_scenario())

    def test_optional_scene_can_be_taken_or_skipped(self):
        with_opt = play(self.engine, ["go_a", "a_opt", "opt_hub"])
        without = play(self.engine, ["go_a", "a_hub"])
        self.assertIn("opt", with_opt.visited)
        self.assertNotIn("opt", without.visited)
        self.assertEqual(with_opt.current_scene, without.current_scene)

    def test_hidden_scene_invisible_until_unlocked(self):
        state = play(self.engine, ["go_a", "a_hub"])
        visible = {v.choice.choice_id for v in self.engine.choice_views(state) if v.visible}
        self.assertNotIn("hub_secret", visible)
        statuses = {r["scene_id"]: r for r in self.engine.route_map(state)}
        self.assertEqual(statuses["secret"]["status"], "hidden")
        self.assertEqual(statuses["secret"]["title"], "Unknown lead")
        with self.assertRaises(InvalidChoiceError):
            self.engine.make_choice(state, "hub_secret")

    def test_hidden_scene_unlocked_by_choice_effect(self):
        state = play(self.engine, ["go_b"])
        result = self.engine.make_choice(state, "b_hub")
        self.assertEqual(result.new_unlocked_scenes, ["secret"])
        self.assertIn("hub_secret", [c.choice_id for c in self.engine.available_choices(state)])
        self.engine.make_choice(state, "hub_secret")
        self.assertEqual(state.current_scene, "secret")

    def test_conditional_unlock_by_counter(self):
        state = play(self.engine, ["go_a", "a_hub"])
        gated = next(v for v in self.engine.choice_views(state) if v.choice.choice_id == "hub_gated")
        self.assertTrue(gated.visible)
        self.assertFalse(gated.available)
        self.assertEqual(gated.reason, "Need two leads")
        self.engine.make_choice(state, "hub_b")      # second lead -> unlock_when satisfied
        self.assertIn("gated", state.unlocked_scenes)
        self.engine.make_choice(state, "b_hub")
        self.assertIn("hub_gated", [c.choice_id for c in self.engine.available_choices(state)])

    def test_conditional_choice_visible_but_locked(self):
        state = play(self.engine, ["go_b", "b_hub"])
        quit_view = next(v for v in self.engine.choice_views(state) if v.choice.choice_id == "hub_quit")
        self.assertTrue(quit_view.visible)
        self.assertFalse(quit_view.available)

    def test_conditional_dialogue(self):
        state = play(self.engine, ["go_a", "a_hub"])
        self.assertEqual([l.text for l in self.engine.dialogue(state)], ["always"])
        state = play(self.engine, ["go_b", "b_hub", "hub_secret", "secret_hub"])
        self.assertEqual([l.text for l in self.engine.dialogue(state)], ["always", "secret line"])

    def test_endings_depend_on_progress(self):
        best = play(self.engine, ["go_a", "a_hub", "hub_b", "b_hub", "hub_secret", "secret_hub", "hub_gated", "gated_end"])
        ok = play(self.engine, ["go_b", "b_hub", "hub_a", "a_hub", "hub_gated", "gated_end"])
        direct = play(self.engine, ["go_a", "a_hub", "hub_quit"])
        self.assertEqual(best.ending_id, "end_best")
        self.assertEqual(ok.ending_id, "end_ok")
        self.assertEqual(direct.ending_id, "end_quit")  # explicit ending_id bypasses resolution


class Case001Tests(unittest.TestCase):
    """The flagship investigation: routes, shared point, optional + hidden scenes, 6 endings."""

    PATHS = {
        "end_caught_in_the_act": ["ch_network_feeds", "ch_trace_vpn", "ch_vpn_to_dormant", "ch_dormant_to_warroom",
                                  "ch_follow_money", "ch_watch_funds", "ch_accuse_sam"],
        "end_clean_sweep": ["ch_open_logs", "ch_trace_mfa", "ch_call_cfo", "ch_cfo_to_warroom", "ch_warroom_lena",
                            "ch_reassure_lena", "ch_notes_to_dormant", "ch_dormant_to_warroom", "ch_follow_money",
                            "ch_freeze_funds", "ch_accuse_sam"],
        "end_money_lost": ["ch_open_logs", "ch_trace_mfa", "ch_mfa_to_warroom", "ch_follow_money", "ch_watch_funds", "ch_accuse_sam"],
        "end_shaky_case": ["ch_open_logs", "ch_logs_to_warroom", "ch_premature_accuse", "ch_accuse_sam"],
        "end_wrong_suspect": ["ch_interview_lena", "ch_pressure_lena", "ch_defensive_to_warroom", "ch_premature_accuse", "ch_accuse_arjun"],
        "end_cold_case": ["ch_network_feeds", "ch_network_to_warroom", "ch_premature_accuse", "ch_hold_case"],
    }

    def setUp(self):
        self.engine = case001_engine()

    def test_scripted_paths_reach_each_ending(self):
        for ending_id, path in self.PATHS.items():
            with self.subTest(ending=ending_id):
                state = play(self.engine, path)
                self.assertTrue(state.is_complete)
                self.assertEqual(state.ending_id, ending_id)

    def test_endings_are_distinct_outcomes(self):
        outcomes = {e.ending_id: e.outcome for e in self.engine.all_endings()}
        self.assertEqual(set(outcomes.values()), {"success", "partial", "failure"})

    def test_three_independent_routes_from_breach(self):
        targets = {}
        for choice in ("ch_open_logs", "ch_interview_lena", "ch_network_feeds"):
            targets[choice] = play(self.engine, [choice]).current_scene
        self.assertEqual(set(targets.values()), {"server_logs", "interview_lena", "network_analysis"})

    def test_every_route_converges_on_shared_war_room(self):
        for path in (["ch_open_logs", "ch_logs_to_warroom"], ["ch_interview_lena", "ch_reassure_lena", "ch_notes_to_warroom"],
                     ["ch_network_feeds", "ch_network_to_warroom"]):
            with self.subTest(path=path):
                self.assertEqual(play(self.engine, path).current_scene, "war_room")

    def test_different_choices_produce_different_state(self):
        calm = play(self.engine, ["ch_interview_lena", "ch_reassure_lena"])
        harsh = play(self.engine, ["ch_interview_lena", "ch_pressure_lena"])
        self.assertNotEqual(calm.current_scene, harsh.current_scene)
        self.assertIn("contractor_lead", calm.flags)
        self.assertNotIn("contractor_lead", harsh.flags)
        self.assertIn("dormant_account", calm.unlocked_scenes)
        self.assertNotIn("dormant_account", harsh.unlocked_scenes)

    def test_same_destination_different_consequence(self):
        freeze = play(self.engine, ["ch_open_logs", "ch_trace_mfa", "ch_mfa_to_warroom", "ch_follow_money", "ch_freeze_funds"])
        watch = play(self.engine, ["ch_open_logs", "ch_trace_mfa", "ch_mfa_to_warroom", "ch_follow_money", "ch_watch_funds"])
        self.assertEqual(freeze.current_scene, watch.current_scene)
        self.assertIn("funds_frozen", freeze.flags)
        self.assertIn("funds_watched", watch.flags)

    def test_optional_cfo_call(self):
        state = play(self.engine, ["ch_open_logs", "ch_trace_mfa"])
        self.assertIn("ch_call_cfo", [c.choice_id for c in self.engine.available_choices(state)])
        self.assertEqual(self.engine.scene("call_cfo").kind, "optional")

    def test_hidden_dormant_account_unlocks_by_condition(self):
        state = play(self.engine, ["ch_open_logs", "ch_logs_to_warroom"])
        self.assertNotIn("dormant_account", state.unlocked_scenes)
        self.assertNotIn("ch_warroom_dormant", [v.choice.choice_id for v in self.engine.choice_views(state) if v.visible])
        state = play(self.engine, ["ch_network_feeds", "ch_trace_vpn"])  # sets contractor_lead
        self.assertIn("dormant_account", state.unlocked_scenes)

    def test_follow_money_gate(self):
        thin = play(self.engine, ["ch_open_logs", "ch_logs_to_warroom"])
        view = next(v for v in self.engine.choice_views(thin) if v.choice.choice_id == "ch_follow_money")
        self.assertTrue(view.visible and not view.available)
        by_objective = play(self.engine, ["ch_open_logs", "ch_trace_mfa", "ch_mfa_to_warroom"])
        two_leads = play(self.engine, ["ch_network_feeds", "ch_trace_vpn", "ch_vpn_to_warroom"])
        self.assertNotIn("ch_follow_money", [c.choice_id for c in self.engine.available_choices(two_leads)])
        by_leads = play(self.engine, ["ch_network_feeds", "ch_trace_vpn", "ch_vpn_to_dormant", "ch_dormant_to_warroom"])
        for state in (by_objective, by_leads):
            self.assertIn("ch_follow_money", [c.choice_id for c in self.engine.available_choices(state)])

    def test_objectives_map_to_briefing(self):
        state = play(self.engine, self.PATHS["end_clean_sweep"])
        self.assertEqual(sorted(state.completed_objectives), ["obj_access", "obj_funds", "obj_insider"])
        self.assertEqual(sorted(o.briefing_index for o in self.engine.scenario.objectives), [0, 1, 2])

    def test_exhaustive_exploration(self):
        report = explore(self.engine)
        self.assertFalse(report.truncated)
        self.assertEqual(report.dead_ends, [])
        self.assertEqual(set(report.endings), set(self.PATHS))
        self.assertEqual(report.scenes_reached, set(self.engine.scenario.scenes))

    def test_deterministic(self):
        a = play(self.engine, self.PATHS["end_money_lost"])
        b = play(self.engine, self.PATHS["end_money_lost"])
        strip = lambda s: {k: v for k, v in s.to_dict().items() if k not in ("started_at", "updated_at")}
        self.assertEqual(strip(a), strip(b))


class StateTests(unittest.TestCase):
    def test_round_trip_and_resume(self):
        engine = case001_engine()
        state = play(engine, ["ch_open_logs", "ch_trace_mfa"])
        restored = InvestigationState.from_dict(json.loads(json.dumps(state.to_dict())))
        self.assertEqual(restored.to_dict(), state.to_dict())
        engine.make_choice(restored, "ch_mfa_to_warroom", expected_step=restored.step)
        self.assertEqual(restored.current_scene, "war_room")

    def test_history_and_path(self):
        engine = case001_engine()
        state = play(engine, ["ch_open_logs", "ch_logs_to_warroom", "ch_warroom_network", "ch_network_to_warroom"])
        self.assertEqual(state.path(), ["breach_alert", "server_logs", "war_room", "network_analysis", "war_room"])
        kinds = {h["type"] for h in state.history}
        self.assertTrue({"start", "enter", "choice", "evidence"} <= kinds)

    def test_conclude_choice_for_terminal_legacy_scene(self):
        engine = ScenarioEngine.from_dict(load_legacy_scenario("scenario_003"))
        state = play(engine, ["ch_003_doctor"])
        self.assertEqual([c.choice_id for c in engine.available_choices(state)], [CONCLUDE_CHOICE_ID])
        engine.make_choice(state, CONCLUDE_CHOICE_ID)
        self.assertEqual(engine.ending_for(state), DEFAULT_ENDING)

    def test_progress_summary(self):
        engine = case001_engine()
        state = play(engine, CASE := Case001Tests.PATHS["end_clean_sweep"])
        progress = engine.progress(state)
        self.assertEqual(progress["objectives_done"], 3)
        self.assertEqual(progress["hidden_found"], 1)
        self.assertEqual(progress["decisions"], len(CASE))


if __name__ == "__main__":
    unittest.main()
