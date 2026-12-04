"""Evidence network: built from real investigation data, never leaks undiscovered evidence."""

import json
import unittest

from tests.helpers import ROOT, play  # noqa: F401
from engines import investigation_session as inv
from engines import load_game_data
from engines.evidence_network import (
    build_evidence_network,
    evidence_details,
    evidence_origin,
    is_optional_evidence,
    evidence_sources,
    short_evidence_id,
)

FULL_PATH = ["ch_network_feeds", "ch_trace_vpn", "ch_vpn_to_dormant", "ch_dormant_to_warroom", "ch_warroom_lena",
             "ch_reassure_lena", "ch_notes_to_warroom", "ch_follow_money", "ch_freeze_funds"]


class EvidenceNetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_game_data()
        cls.engine = inv.engine_for_case(cls.data, "case_001")
        cls.case_evidence = [e["evidence_id"] for e in cls.data.evidence_for_case("case_001")]

    def graph(self, choices, **kw):
        state = play(self.engine, choices)
        return state, build_evidence_network(self.data, self.engine, state, **kw)

    def test_start_shows_only_unlocked_evidence(self):
        state, g = self.graph([])
        evidence = [n for n in g.nodes if n.kind == "evidence"]
        self.assertEqual({n.meta["evidence_id"] for n in evidence}, set(state.unlocked_evidence))
        self.assertEqual(g.meta["sealed"], len(self.case_evidence) - len(state.unlocked_evidence))
        self.assertEqual(g.meta["total"], 6)

    def test_never_reveals_undiscovered_evidence(self):
        for path in ([], ["ch_open_logs"], ["ch_interview_lena", "ch_reassure_lena"]):
            with self.subTest(path=path):
                state, g = self.graph(path)
                blob = json.dumps([n.__dict__ for n in g.nodes] + [e.__dict__ for e in g.edges])
                for ev_id in self.case_evidence:
                    if ev_id in state.unlocked_evidence:
                        continue
                    ev = self.data.evidence[ev_id]
                    self.assertNotIn(ev_id, blob)
                    self.assertNotIn(ev["title"], blob)
                    for clue in ev["clues"]:
                        self.assertNotIn(clue["text"], blob)
                sealed = [n for n in g.nodes if n.kind == "sealed"]
                self.assertTrue(all(n.label == "Sealed evidence" and not n.meta for n in sealed))

    def test_details_refused_for_locked_evidence(self):
        state = play(self.engine, [])
        self.assertIsNone(evidence_details(self.data, self.engine, state, "ev_006_contractor_account"))
        self.assertIsNone(evidence_details(self.data, self.engine, state, "ev_unknown"))
        detail = evidence_details(self.data, self.engine, state, "ev_001_auth_log")
        self.assertEqual(detail["short_id"], "EV-001")
        self.assertEqual(detail["uncovered_in"], "The Call")

    def test_edges_connect_existing_nodes(self):
        _, g = self.graph(FULL_PATH)
        ids = {n.node_id for n in g.nodes}
        for edge in g.edges:
            self.assertIn(edge.source, ids)
            self.assertIn(edge.target, ids)
            self.assertIn(edge.kind, ("uncovered", "linked"))

    def test_events_are_scenes_where_evidence_was_found(self):
        state, g = self.graph(FULL_PATH)
        origin = evidence_origin(state)
        self.assertEqual(origin["ev_005_vpn_capture"], "network_analysis")
        self.assertEqual(origin["ev_006_contractor_account"], "dormant_account")
        self.assertEqual(origin["ev_003_chat_export"], "lena_notes")
        events = {n.meta["scene_id"] for n in g.nodes if n.kind == "event"}
        self.assertEqual(events, set(origin.values()))

    def test_persons_come_from_discovered_evidence(self):
        state, g = self.graph(["ch_open_logs"])
        expected = {c for e in state.unlocked_evidence for c in self.data.evidence[e]["linked_characters"]}
        self.assertEqual({n.meta["character_id"] for n in g.nodes if n.kind == "person"}, expected)
        self.assertNotIn("person:char_lena_fischer", {n.node_id for n in g.nodes})
        _, later = self.graph(["ch_interview_lena", "ch_reassure_lena"])
        self.assertIn("person:char_lena_fischer", {n.node_id for n in later.nodes})

    def test_full_investigation_reveals_everything(self):
        _, g = self.graph(FULL_PATH)
        self.assertEqual(g.meta["discovered"], 6)
        self.assertEqual(g.meta["sealed"], 0)

    def test_optional_evidence_classification(self):
        sources = evidence_sources(self.engine)
        self.assertTrue(is_optional_evidence("ev_006_contractor_account", sources))   # hidden scene only
        self.assertFalse(is_optional_evidence("ev_003_chat_export", sources))
        _, g = self.graph(FULL_PATH)
        flags = {n.meta["evidence_id"]: n.optional for n in g.nodes if n.kind == "evidence"}
        self.assertTrue(flags["ev_006_contractor_account"])
        self.assertFalse(flags["ev_001_auth_log"])

    def test_new_and_selected_highlighting(self):
        _, g = self.graph(["ch_network_feeds"], new_evidence=["ev_005_vpn_capture"],
                          selected="evidence:ev_005_vpn_capture")
        node = g.node("evidence:ev_005_vpn_capture")
        self.assertEqual(node.status, "new")
        self.assertTrue(node.meta["related"])
        self.assertTrue(all(e.highlight for e in g.edges if "ev_005" in e.source or "ev_005" in e.target))

    def test_layout_within_canvas(self):
        _, g = self.graph(FULL_PATH)
        for n in g.nodes:
            self.assertTrue(0 < n.x < 1 and 0 < n.y < 1, n.node_id)

    def test_short_ids(self):
        self.assertEqual(short_evidence_id("ev_005_vpn_capture"), "EV-005")
        self.assertEqual(short_evidence_id("ev_101_refund_api_log"), "EV-101")

    def test_legacy_case_network(self):
        engine = inv.engine_for_case(self.data, "case_002")
        state = engine.start()
        g = build_evidence_network(self.data, engine, state)
        self.assertEqual(g.meta["discovered"], 1)
        self.assertEqual(g.meta["sealed"], 1)


if __name__ == "__main__":
    unittest.main()
