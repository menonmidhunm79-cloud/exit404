"""Investigation map: mirrors the real engine state; hidden scenes stay hidden."""

import unittest

from tests.helpers import case001_engine, load_scenario, play
from engines.route_graph import ENDING_NODE, auto_layout, build_route_graph, load_layout, validate_layout
from engines.scenario_engine import ScenarioEngine


class RouteGraphTests(unittest.TestCase):
    def setUp(self):
        self.engine = case001_engine()

    def statuses(self, graph):
        return {n.node_id: n.status for n in graph.nodes}

    def test_layout_file_is_valid(self):
        layout = load_layout("scenario_001")
        self.assertIsNotNone(layout)
        self.assertEqual(validate_layout(layout, self.engine), [])

    def test_layout_validation_catches_problems(self):
        layout = load_layout("scenario_001")
        broken = dict(layout, positions=dict(layout["positions"]))
        broken["positions"].pop("war_room")
        broken["positions"]["ghost"] = [0, 0]
        broken["positions"]["accusation"] = list(broken["positions"]["breach_alert"])
        text = "\n".join(validate_layout(broken, self.engine))
        for fragment in ("no position for scene 'war_room'", "unknown scene 'ghost'", "overlaps"):
            self.assertIn(fragment, text)

    def test_every_scene_plus_verdict(self):
        graph = build_route_graph(self.engine, self.engine.start())
        self.assertEqual({n.node_id for n in graph.nodes}, set(self.engine.scenario.scenes) | {ENDING_NODE})

    def test_start_state(self):
        s = self.statuses(build_route_graph(self.engine, self.engine.start()))
        self.assertEqual(s["breach_alert"], "current")
        for scene in ("server_logs", "interview_lena", "network_analysis"):
            self.assertEqual(s[scene], "available")
        self.assertEqual(s["dormant_account"], "hidden")
        self.assertEqual(s["war_room"], "unexplored")
        self.assertEqual(s[ENDING_NODE], "locked")

    def test_statuses_follow_engine(self):
        state = play(self.engine, ["ch_open_logs", "ch_logs_to_warroom"])
        graph = build_route_graph(self.engine, state)
        s = self.statuses(graph)
        engine_status = {r["scene_id"]: r["status"] for r in self.engine.route_map(state)}
        for scene_id in state.visited:
            if scene_id != state.current_scene:
                self.assertIn(s[scene_id], ("completed", "available"))
        self.assertEqual(s["war_room"], "current")
        self.assertEqual(s["ledger_trace"], "locked")          # visible but gated choice
        self.assertEqual(s["accusation"], "available")
        self.assertEqual(s["dormant_account"], engine_status["dormant_account"])
        available = {c.next_scene for c in self.engine.available_choices(state) if c.next_scene}
        self.assertEqual({k for k, v in s.items() if v == "available"}, available)

    def test_hidden_scene_masked_and_unlinked(self):
        state = play(self.engine, ["ch_open_logs", "ch_logs_to_warroom"])
        graph = build_route_graph(self.engine, state)
        node = graph.node("dormant_account")
        self.assertEqual(node.label, "Unknown lead")
        self.assertEqual(node.sublabel, "")
        self.assertFalse([e for e in graph.edges if "dormant_account" in (e.source, e.target)])

    def test_hidden_scene_revealed_after_unlock(self):
        state = play(self.engine, ["ch_interview_lena", "ch_reassure_lena"])
        graph = build_route_graph(self.engine, state)
        node = graph.node("dormant_account")
        self.assertEqual(node.label, "The Account That Never Died")
        self.assertEqual(node.status, "available")
        self.assertTrue([e for e in graph.edges if e.target == "dormant_account" and e.kind == "available"])

    def test_path_edges_match_decisions(self):
        state = play(self.engine, ["ch_network_feeds", "ch_trace_vpn", "ch_vpn_to_warroom", "ch_warroom_logs"])
        graph = build_route_graph(self.engine, state)
        path_edges = {(e.source, e.target) for e in graph.edges if e.kind == "path"}
        p = state.path()
        self.assertEqual(path_edges, set(zip(p, p[1:])))

    def test_shared_and_optional_flags(self):
        graph = build_route_graph(self.engine, self.engine.start())
        self.assertTrue(graph.node("war_room").meta["shared"])
        self.assertTrue(graph.node("call_cfo").optional)

    def test_completed_investigation(self):
        state = play(self.engine, ["ch_open_logs", "ch_logs_to_warroom", "ch_premature_accuse", "ch_hold_case"])
        graph = build_route_graph(self.engine, state, ending_title="Cold Case")
        verdict = graph.node(ENDING_NODE)
        self.assertEqual((verdict.status, verdict.label), ("visited", "Cold Case"))
        self.assertIn(("accusation", ENDING_NODE), {(e.source, e.target) for e in graph.edges if e.kind == "path"})
        self.assertFalse([e for e in graph.edges if e.kind == "available"])
        self.assertNotIn("current", self.statuses(graph).values())

    def test_auto_layout_for_legacy_scenarios(self):
        for name in ("scenario_002", "scenario_003", "scenario_004"):
            with self.subTest(name=name):
                engine = ScenarioEngine.from_dict(load_scenario(name))
                layout = auto_layout(engine)
                self.assertEqual(validate_layout(layout, engine), [])
                graph = build_route_graph(engine, engine.start())
                self.assertEqual(len(graph.nodes), len(engine.scenario.scenes) + 1)

    def test_auto_layout_valid_for_case001(self):
        self.assertEqual(validate_layout(auto_layout(self.engine), self.engine), [])


if __name__ == "__main__":
    unittest.main()
