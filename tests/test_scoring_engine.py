"""Phase 7 — evaluation, scoring and endings."""

from __future__ import annotations

import copy
import json
import unittest
from collections import deque
from dataclasses import replace

from tests.phase4_helpers import DATA
from tests.phase7_helpers import Player
from tests.test_scenario_engine import Case001Tests
from tests.case_paths import CASE_PATHS, SUCCESS_ENDINGS, cold_path, success_path
from engines import evaluation_session as es
from engines import investigation_session as inv
from engines import lab_session
from engines import library_session as ls
from engines import navigation as nav
from engines.interaction_state import InteractionState
from engines.investigation_state import InvestigationState
from engines.interaction_validator import scenario_known
from engines.scoring_engine import (
    CATEGORIES, GRADE_ORDER, OUTCOME_CLASSES, EvaluationConfig, EvaluationError, EvaluationResult, cap_grade, evaluate,
    grade_for, recommend, validate_evaluation,
)
from engines.validator import library_reference_targets, validate_game_data

PATHS = Case001Tests.PATHS
CTX1 = es.context_for(DATA, "case_001")


def closed(path, case_id="case_001", thorough=False, wrong_first=()):
    return Player(case_id).play(path, thorough=thorough, wrong_first=wrong_first)



def at_least(grade, ceiling):
    """True when `grade` is no better than `ceiling`."""
    return GRADE_ORDER.index(grade) >= GRADE_ORDER.index(ceiling)


class GradeTests(unittest.TestCase):
    def test_thresholds(self):
        th = EvaluationConfig.from_dict({}).thresholds
        self.assertEqual([grade_for(p, th) for p in (100, 90, 89, 80, 70, 55, 54, 40, 39, 0)],
                         ["S", "S", "A", "A", "B", "C", "D", "D", "F", "F"])

    def test_ceiling(self):
        self.assertEqual(cap_grade("S", "B"), "B")
        self.assertEqual(cap_grade("D", "B"), "D")
        self.assertEqual(cap_grade("A", "F"), "F")
        self.assertEqual(cap_grade("C", "S"), "C")

    def test_outcome_classes_cover_the_required_distinctions(self):
        for cls in ("solved_strong", "solved_weak", "solved_consequences", "wrong_accusation", "cold_case"):
            self.assertIn(cls, OUTCOME_CLASSES)
        self.assertEqual(OUTCOME_CLASSES["wrong_accusation"]["ceiling"], "F")
        self.assertEqual(len({c["label"] for c in OUTCOME_CLASSES.values()}), len(OUTCOME_CLASSES))


class Case001EndingTests(unittest.TestCase):
    expected = {
        "end_caught_in_the_act": ("solved_strong", True, True, "prevented"),
        "end_clean_sweep": ("solved_strong", True, True, "prevented"),
        "end_money_lost": ("solved_consequences", True, None, "not_prevented"),
        "end_shaky_case": ("solved_weak", True, None, "not_applicable"),
        "end_wrong_suspect": ("wrong_accusation", False, None, "not_prevented"),
        "end_cold_case": ("cold_case", None, None, "not_prevented"),
    }

    def test_all_six_endings_are_evaluated_from_the_resolved_ending(self):
        self.assertEqual(set(PATHS), set(self.expected))
        for ending_id, path in PATHS.items():
            with self.subTest(ending=ending_id):
                for thorough in (False, True):
                    p = closed(path, thorough=thorough)
                    r = p.report()
                    cls, correct, sufficient, impact = self.expected[ending_id]
                    self.assertEqual(r.ending_id, p.inv.ending_id)
                    self.assertEqual(r.ending_id, ending_id)
                    self.assertEqual(r.ending_title, CTX1.engine.scenario.ending(ending_id).title)
                    self.assertEqual(r.outcome_class, cls)
                    self.assertEqual(r.accusation_correct, correct)
                    self.assertEqual(r.impact, impact)
                    if sufficient is not None:
                        self.assertEqual(r.evidence_sufficient, sufficient)
                    self.assertTrue(at_least(r.grade, OUTCOME_CLASSES[cls]["ceiling"]))

    def test_thorough_strong_endings_can_reach_the_top_grade(self):
        r = closed(PATHS["end_clean_sweep"], thorough=True).report()
        self.assertEqual((r.grade, r.final_score, r.max_score), ("S", 1000, 1000))
        self.assertEqual(r.missed_critical, ())
        self.assertEqual(r.mistakes, ())

    def test_wrong_accusation_is_always_failed(self):
        r = closed(PATHS["end_wrong_suspect"], thorough=True).report()
        self.assertEqual(r.grade, "F")
        self.assertIn("wrong_accusation", [p.ref for p in r.penalties])
        self.assertEqual(-250, sum(p.earned for p in r.penalties))       # from case.json scoring
        self.assertEqual(r.base_points - 250, r.final_score)
        self.assertTrue(any("did not commit" in m for m in r.mistakes))

    def test_high_score_cannot_rescue_a_weak_outcome(self):
        for ending_id, ceiling in (("end_money_lost", "B"), ("end_shaky_case", "C"), ("end_cold_case", "D")):
            r = closed(PATHS[ending_id], thorough=True).report()
            self.assertTrue(at_least(r.grade, ceiling), (ending_id, r.grade))
            if GRADE_ORDER.index(r.raw_grade) < GRADE_ORDER.index(ceiling):
                self.assertTrue(r.capped)
                self.assertTrue(any("caps the grade" in x for x in r.reasoning))

    def test_every_closed_state_obeys_the_outcome_rules(self):
        """Breadth-first over every reachable closed Case 001 state (interactions empty)."""
        engine = CTX1.engine
        start = engine.start()
        queue, seen, closed_states = deque([start]), set(), 0
        while queue:
            state = queue.popleft()
            if state.is_complete:
                closed_states += 1
                ist = InteractionState(case_id="case_001")
                r = evaluate(CTX1, state, ist)
                self.assertEqual(r, evaluate(CTX1, state, ist))                              # deterministic
                self.assertTrue(at_least(r.grade, OUTCOME_CLASSES[r.outcome_class]["ceiling"]))
                accused_wrong = bool({"accused_lena", "accused_arjun"} & set(state.flags))
                self.assertEqual(r.outcome_class == "wrong_accusation", accused_wrong)
                if accused_wrong:
                    self.assertEqual(r.grade, "F")
                if "accused_sam" in state.flags:
                    self.assertTrue(r.outcome_class.startswith("solved_"))
                self.assertGreaterEqual(r.final_score, 0)
                self.assertLessEqual(r.final_score, r.max_score)
                continue
            for choice in engine.available_choices(state):
                nxt = InvestigationState.from_dict(json.loads(json.dumps(state.to_dict())))
                engine.make_choice(nxt, choice.choice_id, expected_step=nxt.step)
                key = json.dumps([nxt.current_scene, sorted(nxt.flags), sorted(nxt.completed_objectives),
                                  sorted(nxt.unlocked_evidence), sorted(nxt.decision_ids()), nxt.ending_id])
                if key not in seen:
                    seen.add(key)
                    queue.append(nxt)
        self.assertGreater(closed_states, 100)

    def test_culprit_comes_from_case_data_not_code(self):
        p = closed(PATHS["end_clean_sweep"])
        case = copy.deepcopy(CTX1.case)
        case["solution"]["culprit_id"] = "char_lena_fischer"
        r = evaluate(replace(CTX1, case=case), p.inv, p.ist)
        self.assertFalse(r.accusation_correct)
        self.assertEqual((r.outcome_class, r.grade), ("wrong_accusation", "F"))


class CategoryTests(unittest.TestCase):
    def test_effective_weights_and_arithmetic(self):
        for path, case_id in ((PATHS["end_clean_sweep"], "case_001"), (success_path("case_003"), "case_003")):
            r = closed(path, case_id).report()
            eff = [c.effective_weight for c in r.categories if c.applicable]
            self.assertAlmostEqual(sum(eff), 100, places=1)
            self.assertTrue(all(c.effective_weight == 0 for c in r.categories if not c.applicable))
            weighted = sum(c.score * c.effective_weight / 100 for c in r.categories)
            self.assertAlmostEqual(r.base_points, round(weighted * r.max_score), delta=1)
            self.assertEqual(r.final_score, max(0, r.base_points + int(sum(p.earned for p in r.penalties))))
            self.assertEqual([c.category_id for c in r.categories], list(CATEGORIES))
        r3 = closed(success_path("case_003"), "case_003").report()
        self.assertFalse(r3.category("interviews").applicable)          # Case 003 has no interview script
        self.assertTrue(r3.category("decisions").applicable)            # Phase 9.1: decision rules added

    def test_weights_are_configurable(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=False)
        base = evaluate(CTX1, p.inv, p.ist)
        cfg = replace(CTX1.config, weights={**CTX1.config.weights, "analysis": 0, "outcome": 100})
        other = evaluate(replace(CTX1, config=cfg), p.inv, p.ist)
        self.assertGreater(other.percent, base.percent)        # outcome 100%, analysis (0%) no longer counts
        self.assertEqual(other.category("analysis").effective_weight, 0)

    def test_critical_evidence_comes_from_case_data(self):
        self.assertEqual(sorted(CTX1.critical_evidence()), ["ev_001_auth_log", "ev_002_phish_email", "ev_004_transfer_batch",
                                                            "ev_005_vpn_capture", "ev_006_contractor_account"])

    def test_duplicate_evidence_and_findings_never_count_twice(self):
        p = Player().play(PATHS["end_clean_sweep"], thorough=False)
        p.examine("ev_001_auth_log", "f_001_exit")
        r1 = evaluate(CTX1, p.inv, p.ist)
        inv2 = InvestigationState.from_dict(p.inv.to_dict())
        inv2.unlocked_evidence += list(inv2.unlocked_evidence)
        ist2 = InteractionState.from_dict(json.loads(json.dumps(p.ist.to_dict())))
        ist2.findings["ev_001_auth_log"] = ist2.findings["ev_001_auth_log"] * 3
        r2 = evaluate(CTX1, inv2, ist2)
        self.assertEqual(r1.category("evidence").score, r2.category("evidence").score)
        self.assertEqual(r1.final_score, r2.final_score)

    def test_examined_findings_raise_the_evidence_score(self):
        a = Player().play(PATHS["end_clean_sweep"], thorough=False)
        b = Player()
        b.choose(*PATHS["end_clean_sweep"][:1])
        b.examine("ev_001_auth_log", "f_001_exit")            # a key finding (weight 2)
        b.choose(*PATHS["end_clean_sweep"][1:])
        ra, rb = a.report(), b.report()
        self.assertGreater(rb.category("evidence").score, ra.category("evidence").score)
        self.assertIn("Findings examined (1/", " ".join(i.label for i in rb.category("evidence").items))

    def test_analysis_attempt_credit(self):
        first = closed(PATHS["end_clean_sweep"], thorough=True).report()
        retry = closed(PATHS["end_clean_sweep"], thorough=True, wrong_first=("c001_exit_ip",)).report()
        item = next(i for i in retry.category("analysis").items if i.ref == "c001_exit_ip")
        self.assertEqual((item.earned, item.status), (0.85, "partial"))
        self.assertLess(retry.category("analysis").score, first.category("analysis").score)
        self.assertTrue(any("incorrect Analysis Lab answer" in m for m in retry.mistakes))
        self.assertEqual((retry.accuracy_correct, retry.accuracy_total), (first.accuracy_correct, first.accuracy_total + 1))

    def test_wrong_answers_alone_earn_nothing(self):
        p = Player()
        lab_session.submit(p.session, DATA, "case_001", "c001_clean_count", "125", p.ist.seq)
        p.choose(*PATHS["end_clean_sweep"])
        r = p.report()
        item = next(i for i in r.category("analysis").items if i.ref == "c001_clean_count")
        self.assertEqual((item.earned, item.status), (0, "missed"))
        self.assertEqual((r.accuracy_correct, r.accuracy_total), (1, 2))   # wrong answer + correct accusation

    def test_unsupported_accusation_and_premature_naming(self):
        r = closed(PATHS["end_shaky_case"]).report()
        rules = {i.ref: i.status for i in r.category("decisions").items}
        self.assertEqual(rules["accusation_backed"], "mistake")
        self.assertIn("premature_accusation", rules)
        self.assertTrue(any("Named the suspect before" in m for m in r.mistakes))

    def test_different_valid_routes_are_not_penalised(self):
        """Two different routes that both end in a supported Clean Sweep score the decisions category equally."""
        routes = [PATHS["end_clean_sweep"]]
        engine = CTX1.engine
        # find another closed state with the same ending through a different first decision
        start = engine.start()
        queue, seen = deque([(start, [])]), set()
        while queue and len(routes) < 2:
            state, path = queue.popleft()
            if state.is_complete:
                if state.ending_id == "end_clean_sweep" and path[0] != routes[0][0]:
                    routes.append(path)
                continue
            for c in engine.available_choices(state):
                nxt = InvestigationState.from_dict(json.loads(json.dumps(state.to_dict())))
                engine.make_choice(nxt, c.choice_id, expected_step=nxt.step)
                key = json.dumps([nxt.current_scene, sorted(nxt.flags), sorted(nxt.decision_ids())])
                if key not in seen:
                    seen.add(key)
                    queue.append((nxt, path + [c.choice_id]))
        self.assertEqual(len(routes), 2)
        scores = [closed(r).report().category("decisions").score for r in routes]
        self.assertEqual(scores, [1.0, 1.0])

    def test_objectives(self):
        r = closed(PATHS["end_clean_sweep"]).report()
        self.assertEqual([i.status for i in r.category("objectives").items], ["done", "done", "done"])
        # Phase 9.1: Case 002 tracks its briefing objectives in the scenario (same ids as before).
        r2 = closed(cold_path("case_002"), "case_002").report()
        items = {i.ref: i for i in r2.category("objectives").items}
        self.assertEqual(items["obj2_refund_path"].status, "done")          # the cold path still reads the API log
        self.assertEqual(items["obj2_api_access"].status, "missed")
        self.assertEqual((items["obj2_beneficiaries"].status, items["obj2_beneficiaries"].possible), ("missed", 1))
        r3 = closed(success_path("case_002"), "case_002").report()
        self.assertEqual([i.status for i in r3.category("objectives").items], ["done", "done", "done"])


class OtherCaseTests(unittest.TestCase):
    """Phase 9.1: Cases 002–004 have full accusation stages (they used to end in a preliminary report)."""

    def test_cases_002_to_004(self):
        for case_id in ("case_002", "case_003", "case_004"):
            with self.subTest(case=case_id):
                careless = closed(success_path(case_id), case_id).report()
                thorough = closed(success_path(case_id), case_id, thorough=True).report()
                for r in (careless, thorough):
                    self.assertEqual((r.ending_id, r.outcome_class), (SUCCESS_ENDINGS[case_id], "solved_strong"))
                    self.assertTrue(r.accusation_correct)
                    self.assertTrue(r.evidence_sufficient)
                    self.assertEqual(r.max_score, DATA.cases[case_id]["scoring"]["max_score"])
                self.assertGreater(thorough.final_score, careless.final_score)
                self.assertEqual(thorough.grade, "S")
                self.assertEqual(thorough.category("analysis").score, 1.0)
                self.assertEqual(thorough.category("objectives").score, 1.0)
                for ending_id, path in CASE_PATHS[case_id].items():
                    if ending_id == SUCCESS_ENDINGS[case_id]:
                        continue
                    r = closed(path, case_id, thorough=True).report()
                    self.assertNotIn(r.grade, ("S", "A"), ending_id)          # outcome caps hold
                    self.assertNotEqual(r.outcome_class, "solved_strong", ending_id)
                    if r.accusation_correct is False:
                        self.assertEqual(r.grade, "F")
                        self.assertTrue(any(p.ref == "wrong_accusation" for p in r.penalties))
                        self.assertEqual(-sum(p.earned for p in r.penalties if p.ref == "wrong_accusation"),
                                         DATA.cases[case_id]["scoring"]["wrong_accusation_penalty"])


class ReportTests(unittest.TestCase):
    def test_report_content_matches_state(self):
        p = Player()
        p.choose(*PATHS["end_money_lost"])
        r = p.report()
        self.assertEqual((r.case_number, r.case_title), ("001", "The Midnight Breach"))
        self.assertEqual(r.explanation, DATA.cases["case_001"]["solution"]["explanation"])
        collected = set(p.inv.unlocked_evidence)
        titles = {e: DATA.evidence[e]["title"] for e in CTX1.critical_evidence()}
        self.assertEqual(set(r.missed_critical), {t for e, t in titles.items() if e not in collected})
        self.assertTrue({t for e, t in titles.items() if e in collected} <= set(r.discoveries))
        self.assertEqual(r.accused_name, "Sam Okoro")
        self.assertTrue(r.reasoning and "Right Name, Empty Accounts" in r.reasoning[0])
        self.assertEqual(r.grade_label, dict(zip(GRADE_ORDER, ["Exceptional Detective", "Excellent Investigation",
                                                               "Strong Investigation", "Incomplete Investigation",
                                                               "Weak Investigation", "Failed Investigation"]))[r.grade])

    def test_result_serialises(self):
        r = closed(PATHS["end_clean_sweep"], thorough=True).report()
        again = EvaluationResult.from_dict(json.loads(json.dumps(r.to_dict())))
        self.assertEqual(again, r)

    def test_open_investigation_cannot_be_evaluated(self):
        p = Player()
        with self.assertRaises(EvaluationError):
            evaluate(CTX1, p.inv, p.ist)
        self.assertIsNone(es.finalize(p.session, DATA, "case_001"))
        other = closed(success_path("case_002"), "case_002")
        with self.assertRaises(EvaluationError):
            evaluate(CTX1, other.inv, other.ist)

    def test_evaluation_does_not_mutate_state_or_data(self):
        p = closed(PATHS["end_clean_sweep"], thorough=True)
        before = (json.dumps(p.inv.to_dict(), sort_keys=True), json.dumps(p.ist.to_dict(), sort_keys=True),
                  json.dumps(DATA.scenarios["scenario_001"], sort_keys=True), json.dumps(DATA.evidence, sort_keys=True, default=str))
        evaluate(CTX1, p.inv, p.ist)
        es.report_for(p.session, DATA, "case_001")
        after = (json.dumps(p.inv.to_dict(), sort_keys=True), json.dumps(p.ist.to_dict(), sort_keys=True),
                 json.dumps(DATA.scenarios["scenario_001"], sort_keys=True), json.dumps(DATA.evidence, sort_keys=True, default=str))
        self.assertEqual(before, after)


class SessionTests(unittest.TestCase):
    def test_closing_the_case_evaluates_exactly_once(self):
        p = closed(PATHS["end_clean_sweep"])
        key = f"case_001:{p.inv.started_at}"
        self.assertEqual(p.session[es.KEY_STATS][key], 1)           # computed by the closing decision
        first = p.report()
        for _ in range(5):
            self.assertEqual(p.report(), first)                    # rerenders reuse it
        self.assertEqual(p.session[es.KEY_STATS][key], 1)

    def test_later_actions_cannot_change_the_stored_result(self):
        p = closed(PATHS["end_clean_sweep"])
        first = p.report()
        lab_session.submit(p.session, DATA, "case_001", "c001_clean_count", "111", p.ist.seq)   # after closing
        ls.open_library(p.session, DATA, chapter_id="mh_auth", from_screen="investigation")
        ls.toggle_bookmark(p.session, DATA, "mh_auth")
        ls.return_to_game(p.session)
        self.assertEqual(p.report(), first)
        self.assertEqual(es.finalize(p.session, DATA, "case_001"), first)

    def test_stale_request_never_recomputes(self):
        p = closed(PATHS["end_clean_sweep"])
        first = p.report()
        p.session[es.KEY].pop("case_001")
        self.assertIsNone(es.finalize(p.session, DATA, "case_001", expected_run="an-old-run"))
        self.assertEqual(es.finalize(p.session, DATA, "case_001", expected_run=p.inv.started_at), first)

    def test_replay_gets_a_fresh_evaluation(self):
        p = closed(PATHS["end_wrong_suspect"])
        self.assertEqual(p.report().grade, "F")
        inv.restart(p.session, DATA, "case_001")
        self.assertNotIn("case_001", p.session[es.KEY])
        self.assertIsNone(es.report_for(p.session, DATA, "case_001"))
        p.choose(*PATHS["end_clean_sweep"])
        self.assertEqual(p.report().ending_id, "end_clean_sweep")

    def test_old_and_damaged_session_formats(self):
        p = closed(PATHS["end_clean_sweep"])
        good = p.report()
        del p.session[es.KEY]                                       # session from before Phase 7
        self.assertEqual(es.report_for(p.session, DATA, "case_001"), good)
        p.session[es.KEY]["case_001"] = {"version": 0, "run_id": p.inv.started_at}
        self.assertEqual(es.report_for(p.session, DATA, "case_001"), good)
        p.session[es.KEY]["case_001"] = {**good.to_dict(), "categories": "garbage"}
        self.assertEqual(es.report_for(p.session, DATA, "case_001"), good)
        p.session[es.KEY] = "not a dict"
        self.assertEqual(es.report_for(p.session, DATA, "case_001"), good)

    def test_navigation_after_close_keeps_the_report(self):
        p = closed(PATHS["end_clean_sweep"])
        nav.init_state(p.session)
        first = p.report()
        nav.go_to(p.session, "hq")
        nav.go_to(p.session, "investigation")
        self.assertEqual(p.report(), first)

    def test_sessions_are_isolated(self):
        a = closed(PATHS["end_clean_sweep"])
        b = closed(PATHS["end_wrong_suspect"])
        self.assertNotEqual(a.report().grade, b.report().grade)
        self.assertIsNot(a.session[es.KEY], b.session[es.KEY])


class RecommendationTests(unittest.TestCase):
    def test_missed_evidence_and_unsolved_challenges_suggest_chapters(self):
        r = closed(PATHS["end_shaky_case"]).report()
        lib = ls.library_for(DATA)
        self.assertTrue(r.recommendations)
        for rec in r.recommendations:
            self.assertIsNotNone(lib.chapter(rec["chapter_id"]))
            self.assertTrue(rec["reason"])
        self.assertTrue(any(rec["reason"].startswith("You missed") for rec in r.recommendations))
        self.assertLessEqual(len(r.recommendations), 4)
        self.assertEqual(len({x["chapter_id"] for x in r.recommendations}), len(r.recommendations))

    def test_case_references_stay_in_the_case(self):
        r = closed(cold_path("case_003"), "case_003").report()
        lib = ls.library_for(DATA)
        for rec in r.recommendations:
            book = lib.book(rec["book_id"])
            self.assertTrue(book.kind == "master" or book.case_id == "case_003")

    def test_recommendations_never_change_the_score(self):
        p = closed(PATHS["end_shaky_case"])
        r = p.report()
        with_recs = replace(evaluate(CTX1, p.inv, p.ist), recommendations=tuple(recommend(r, ls.library_for(DATA), "case_001")))
        self.assertEqual(replace(with_recs, recommendations=()), replace(r, recommendations=()))
        self.assertEqual(recommend(r, None, "case_001"), [])

    def test_perfect_run_needs_no_evidence_or_lab_reading(self):
        r = closed(PATHS["end_clean_sweep"], thorough=True).report()
        self.assertEqual(r.recommendations, ())


class ValidationTests(unittest.TestCase):
    def _validate(self, raw, case_id="case_001"):
        engine = inv.engine_for_case(DATA, case_id)
        evidence = [e for e, v in DATA.evidence.items() if v.get("_case_id") == case_id]
        t = library_reference_targets(DATA)
        inter = DATA.interactions.get(case_id) or {}
        return validate_evaluation(case_id, raw, engine=engine, case=DATA.cases[case_id], evidence=evidence,
                                   findings=[f for f, c in t["findings"].items() if c == case_id],
                                   challenges=[c for c, k in t["challenges"].items() if k == case_id],
                                   contradictions=[c["contradiction_id"] for c in inter.get("contradictions", [])],
                                   known=scenario_known(engine, evidence))

    def test_shipped_rules_are_valid(self):
        for case_id, raw in DATA.evaluation.items():
            with self.subTest(case=case_id):
                self.assertEqual(self._validate(raw, case_id), ([], []))
        report = validate_game_data(DATA)
        self.assertEqual(report.errors, [])
        self.assertEqual(report.checked["evaluation rule sets"], 4)

    def test_broken_rules_are_reported(self):
        raw = copy.deepcopy(DATA.evaluation["case_001"])
        del raw["outcomes"]["end_cold_case"]
        raw["outcomes"]["end_wrong_suspect"]["class"] = "solved_strong"
        raw["outcomes"]["end_ghost"] = {"class": "cold_case", "score": 0}
        raw["weights"]["luck"] = 5
        raw["grade_thresholds"] = {"S": 50, "A": 80}
        raw["accusations"] = {"accused_nobody": "char_priya_menon"}
        raw["decision_rules"][0]["supported"] = {"finding": "f_999"}
        raw["decision_rules"][1]["rule_id"] = raw["decision_rules"][0]["rule_id"]
        raw["attempt_credit"] = [0.5, 1.0]
        raw["critical_evidence"] = ["ev_101_refund_api_log"]
        text = "\n".join(self._validate(raw)[0])
        for fragment in ("'end_cold_case' has no outcome rule", "a failure ending cannot be classed", "not an ending of this scenario",
                         "unknown category weight 'luck'", "thresholds must decrease", "never set by the scenario",
                         "not in this case", "no accusation flag names the case culprit", "unknown finding 'f_999'",
                         "duplicate rule_id", "attempt_credit", "is not part of this case"):
            self.assertIn(fragment, text)


if __name__ == "__main__":
    unittest.main()
