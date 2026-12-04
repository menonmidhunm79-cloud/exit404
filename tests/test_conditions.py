"""Condition evaluator and validator."""

import unittest

from tests.helpers import ROOT  # noqa: F401  (sets sys.path)
from engines import conditions as cond
from engines.investigation_state import InvestigationState


def make_state(**kw) -> InvestigationState:
    state = InvestigationState(case_id="c", scenario_id="s", current_scene="x")
    for key, value in kw.items():
        setattr(state, key, value)
    return state


class EvaluateTests(unittest.TestCase):
    def setUp(self):
        self.state = make_state(flags=["f1"], visited=["a", "b"], completed_objectives=["o1"],
                                unlocked_evidence=["e1"], unlocked_scenes=["h1"], counters={"leads": 3},
                                decisions=[{"choice_id": "c1", "step": 0, "scene_id": "a", "label": ""}])

    def test_empty_is_true(self):
        self.assertTrue(cond.evaluate(None, self.state))
        self.assertTrue(cond.evaluate({}, self.state))

    def test_leaves(self):
        for c, expected in [({"flag": "f1"}, True), ({"flag": "nope"}, False), ({"visited": "b"}, True),
                            ({"decision": "c1"}, True), ({"decision": "c2"}, False), ({"objective": "o1"}, True),
                            ({"evidence": "e1"}, True), ({"scene_unlocked": "h1"}, True), ({"always": False}, False)]:
            with self.subTest(c=c):
                self.assertEqual(cond.evaluate(c, self.state), expected)

    def test_counters_and_visited_count(self):
        self.assertTrue(cond.evaluate({"counter": "leads", "gte": 3}, self.state))
        self.assertFalse(cond.evaluate({"counter": "leads", "gt": 3}, self.state))
        self.assertTrue(cond.evaluate({"counter": "missing", "eq": 0}, self.state))
        self.assertTrue(cond.evaluate({"counter": "leads", "gte": 2, "lte": 3}, self.state))
        self.assertTrue(cond.evaluate({"visited_count": {"eq": 2}}, self.state))

    def test_combinators(self):
        self.assertTrue(cond.evaluate({"all": [{"flag": "f1"}, {"visited": "a"}]}, self.state))
        self.assertFalse(cond.evaluate({"all": [{"flag": "f1"}, {"visited": "z"}]}, self.state))
        self.assertTrue(cond.evaluate({"any": [{"flag": "zz"}, {"visited": "a"}]}, self.state))
        self.assertTrue(cond.evaluate({"not": {"flag": "zz"}}, self.state))

    def test_unknown_condition_raises(self):
        with self.assertRaises(cond.ConditionError):
            cond.evaluate({"weather": "rain"}, self.state)


class ValidateTests(unittest.TestCase):
    known = {"flag": {"f1"}, "visited": {"a"}, "counter": {"leads"}, "decision": set(), "objective": set(),
             "evidence": set(), "scene_unlocked": {"a"}}

    def test_valid(self):
        self.assertEqual(cond.validate({"all": [{"flag": "f1"}, {"counter": "leads", "gte": 1}]}, self.known, "w"), [])

    def test_errors(self):
        cases = [{"flag": "unknown"}, {"counter": "leads"}, {"all": []}, {"all": [{"flag": "f1"}], "x": 1},
                 {"mystery": 1}, "not-an-object", {"visited": 5}]
        for c in cases:
            with self.subTest(c=c):
                self.assertTrue(cond.validate(c, self.known, "w"))


if __name__ == "__main__":
    unittest.main()
