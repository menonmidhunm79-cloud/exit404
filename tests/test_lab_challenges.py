"""Phase 5 — Analysis Lab challenges: computed answers, feedback, unlocking, state safety, validation, endings."""

from __future__ import annotations

import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from tests.phase4_helpers import DATA, CaseSession
from tests.test_scenario_engine import Case001Tests
import config
from engines import interaction_conditions as icond
from engines import lab_session
from engines.analysis_lab import AnalysisLab, LabConfig
from engines.interaction_state import InteractionState
from engines.interaction_validator import all_external_effects, explore_with_external_effects
from engines.lab_validator import all_lab_effects, validate_lab
from engines.scenario_engine import ScenarioEngine, explore
from engines import investigation_session as inv

ENDING_FLAGS = {"accused_arjun", "accused_lena", "accused_sam", "dormant_account_found", "funds_frozen", "funds_watched",
                "phishing_confirmed", "vpn_profile_linked"}


def raw_csv(name: str) -> pd.DataFrame:
    return pd.read_csv(config.DATASETS_DIR / name, dtype=str, keep_default_na=False, na_values=[""])


class Lab(CaseSession):
    def __init__(self, case_id: str = "case_001"):
        super().__init__(case_id)
        self.lab = lab_session.lab_for_case(DATA, case_id)

    def submit(self, cid, answer):
        result = lab_session.submit(self.session, DATA, self.case_id, cid, answer, self.ist.seq)
        return result, lab_session.pop_flash(self.session)

    def status(self, cid):
        return next(v.status for v in self.lab.challenge_views(self.inv, self.ist) if v.challenge.challenge_id == cid)

    def solve_available(self):
        solved = []
        progress = True
        while progress:
            progress = False
            for v in self.lab.challenge_views(self.inv, self.ist):
                if v.status == "available":
                    result, flash = self.submit(v.challenge.challenge_id, self.lab.correct_answer(v.challenge))
                    assert result and result.correct, flash
                    solved.append(v.challenge.challenge_id)
                    progress = True
        return solved


class ComputedAnswerTests(unittest.TestCase):
    """Answers are computed from the datasets; cross-check them with independent pandas code."""

    @classmethod
    def setUpClass(cls):
        cls.s = Lab()
        cls.lab = cls.s.lab
        cls.c = {c.challenge_id: c for c in cls.lab.config.challenges}

    def test_clean_count_is_rows_minus_duplicates(self):
        auth = raw_csv("case_001_auth_gateway.csv").apply(lambda s: s.str.strip())
        for col in ("user", "event", "result"):
            auth[col] = auth[col].str.lower()
        self.assertEqual(self.lab.correct_answer(self.c["c001_clean_count"]), len(auth.drop_duplicates()))

    def test_spray_ip_is_the_top_failing_address(self):
        auth = raw_csv("case_001_auth_gateway.csv")
        failed = auth[auth["result"].str.strip().str.lower() == "failed"].drop_duplicates()
        self.assertEqual(self.lab.correct_answer(self.c["c001_exit_ip"]), failed["source_ip"].value_counts().idxmax())

    def test_fresh_beneficiary_count_matches_independent_computation(self):
        tx = raw_csv("case_001_transfers.csv").drop_duplicates()
        def when(col):
            out = pd.to_datetime(tx[col], format="%Y-%m-%d %H:%M:%S", errors="coerce")
            for fmt in ("%d/%m/%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
                out = out.fillna(pd.to_datetime(tx[col], format=fmt, errors="coerce"))
            return out
        minutes = (when("timestamp") - when("beneficiary_added_at")).dt.total_seconds() / 60
        expected = int((minutes < 60).sum())
        self.assertEqual(self.lab.correct_answer(self.c["c001_fresh_beneficiaries"]), expected)
        alt = self.lab.compute(self.c["c001_fresh_beneficiaries"].alternatives[0]["spec"])
        self.assertGreater(alt, expected)  # the raw export holds duplicate rows of the batch

    def test_mfa_gap_from_timestamps(self):
        auth = raw_csv("case_001_auth_gateway.csv")
        t = pd.to_datetime(auth["timestamp"], format="%Y-%m-%d %H:%M:%S", errors="coerce")
        reset = t[auth["event"].str.strip().str.lower() == "mfa_reset"].min()
        login = t[(auth["user"].str.strip().str.lower() == "arjun.rao") & (auth["event"].str.lower() == "login")
                  & (auth["result"].str.lower() == "success") & (t > reset)].min()
        self.assertEqual(self.lab.correct_answer(self.c["c001_mfa_gap"]), round((login - reset).total_seconds() / 60))

    def test_batch_total_matches_vault_figure(self):
        _, tx, _ = self.lab.load("transfers")
        batch = tx[tx["batch_id"] == "SB-7731"]
        self.assertEqual(len(batch), 37)
        self.assertEqual(int(batch["amount_inr"].sum()), 48_200_000)

    def test_other_cases_compute_answers(self):
        for case_id, expected in {"case_002": {"c002_debug_total": 13_000_000.0, "c002_token": "tk_test_77a"},
                                  "case_003": {"c003_recurring_minute": "23:47", "c003_clock_offset": 132.0},
                                  "case_004": {"c004_pusher": "svc_tomas", "c004_watchdog": 41}}.items():
            lab = lab_session.lab_for_case(DATA, case_id)
            for cid, value in expected.items():
                with self.subTest(challenge=cid):
                    self.assertEqual(lab.correct_answer(lab.config.challenge(cid)), value)

    def test_choice_options_come_from_data_and_contain_answer(self):
        for c in self.lab.config.challenges:
            if c.kind == "choice":
                opts = self.lab.options(c)
                self.assertIn(str(self.lab.correct_answer(c)), opts)
                self.assertGreaterEqual(len(opts), 3)

    def test_answers_are_not_stored_in_the_case_file(self):
        raw = DATA.analysis["case_001"]
        for c in raw["challenges"]:
            answer = self.lab.correct_answer(self.lab.config.challenge(c["challenge_id"]))
            values = answer if isinstance(answer, list) else [answer]
            text = json.dumps({k: v for k, v in c.items() if k not in ("question",)})
            for v in values:
                shown = f"{v:g}" if isinstance(v, float) else str(v)
                with self.subTest(challenge=c["challenge_id"], value=shown):
                    self.assertNotIn(f'"{shown}"', text)

    def test_answers_follow_the_data(self):
        """Change the dataset and the computed answer changes — nothing is hard-coded."""
        tmp = Path(tempfile.mkdtemp())
        try:
            auth = raw_csv("case_001_auth_gateway.csv").iloc[:-10]
            auth.to_csv(tmp / "case_001_auth_gateway.csv", index=False)
            old = config.DATASETS_DIR
            config.DATASETS_DIR = tmp
            try:
                lab = AnalysisLab(LabConfig.from_dict(DATA.analysis["case_001"]), self.s.dialogue, self.s.exam)
                self.assertLess(lab.correct_answer(lab.config.challenge("c001_clean_count")),
                                self.lab.correct_answer(self.c["c001_clean_count"]))
            finally:
                config.DATASETS_DIR = old
        finally:
            shutil.rmtree(tmp)


class SubmissionTests(unittest.TestCase):
    def setUp(self):
        self.s = Lab()

    def test_wrong_answer_changes_nothing_but_attempts(self):
        before = json.dumps(self.s.inv.to_dict(), sort_keys=True)
        findings = copy.deepcopy(self.s.ist.findings)
        result, flash = self.s.submit("c001_exit_ip", "10.0.2.52")
        self.assertFalse(result.correct)
        self.assertEqual(json.dumps(self.s.inv.to_dict(), sort_keys=True), before)
        self.assertEqual(self.s.ist.findings, findings)
        self.assertEqual(len(self.s.ist.challenge_attempts["c001_exit_ip"]), 1)
        self.assertEqual(self.s.ist.challenges_solved, [])
        self.assertTrue(flash["feedback"])

    def test_alternative_feedback_explains_the_mistake(self):
        _, flash = self.s.submit("c001_clean_count", "125")
        self.assertIn("duplicates", flash["feedback"])
        _, flash = self.s.submit("c001_clean_count", "200")
        self.assertTrue(flash["feedback"].startswith("Too high"))

    def test_numeric_tolerance(self):
        result, _ = self.s.submit("c001_mfa_gap", "18")
        self.assertTrue(result.correct)

    def test_invalid_answers_are_rejected_without_an_attempt(self):
        for bad in ("", "abc", "nan", None):
            result, flash = self.s.submit("c001_clean_count", bad)
            self.assertIsNone(result)
            self.assertEqual(flash["kind"], "error")
        self.assertNotIn("c001_clean_count", self.s.ist.challenge_attempts)
        result, flash = self.s.submit("c001_new_ip_logins", "AUTH-00072")
        self.assertIsNone(result)

    def test_correct_answer_reveals_finding_and_applies_effects(self):
        result, flash = self.s.submit("c001_exit_ip", "185.220.101.47")
        self.assertTrue(result.correct)
        self.assertEqual(result.revealed_findings, [("ev_001_auth_log", "f_001_exit")])
        self.assertIn("exit_node_found", self.s.inv.flags)
        self.assertEqual(self.s.inv.counters.get("leads"), 1)
        self.assertIn("exit node", flash["explanation"].lower())

    def test_select_records_exact_set(self):
        c = self.s.lab.config.challenge("c001_new_ip_logins")
        answer = self.s.lab.correct_answer(c)
        result, flash = self.s.submit("c001_new_ip_logins", answer + ["AUTH-00070"])
        self.assertFalse(result.correct)
        self.assertIn("not suspicious", flash["feedback"])
        result, _ = self.s.submit("c001_new_ip_logins", list(reversed(answer)))
        self.assertTrue(result.correct)

    def test_case_insensitive_choice(self):
        result, _ = self.s.submit("c001_expired_contract", "  S.Okoro_Ext ")
        self.assertTrue(result.correct)
        self.assertIn("ev_006_contractor_account", self.s.inv.unlocked_evidence)

    def test_locked_already_solved_and_stale(self):
        result, flash = self.s.submit("c001_branch", "SHCB0000412")
        self.assertIsNone(result)
        self.assertEqual(flash["error_type"], "UnavailableError")
        self.assertEqual(self.s.status("c001_fresh_beneficiaries"), "locked")
        self.s.submit("c001_clean_count", "111")
        result, flash = self.s.submit("c001_clean_count", "111")
        self.assertEqual(flash["error_type"], "AlreadySolvedError")
        lab_session.submit(self.s.session, DATA, "case_001", "c001_exit_ip", "185.220.101.47", self.s.ist.seq - 1)
        self.assertEqual(lab_session.pop_flash(self.s.session)["error_type"], "StaleInteractionError")
        result, flash = self.s.submit("no_such_challenge", "1")
        self.assertIsNone(result)

    def test_datasets_unlock_with_evidence(self):
        views = {v.spec.dataset_id: v.available for v in self.s.lab.dataset_views(self.s.inv, self.s.ist)}
        self.assertEqual(views, {"auth": True, "directory": True, "transfers": False, "netflow": False})
        self.s.choose("ch_network_feeds")
        self.assertTrue(self.s.lab.is_available(self.s.inv, self.s.ist, "netflow"))

    def test_timeline_uses_unlocked_datasets_only(self):
        lanes = set(self.s.lab.timeline(self.s.inv, self.s.ist)["lane"])
        self.assertEqual(lanes, {"Gateway"})
        self.s.choose("ch_network_feeds")
        self.assertEqual(set(self.s.lab.timeline(self.s.inv, self.s.ist)["lane"]), {"Gateway", "Network"})

    def test_finding_requirements_still_apply(self):
        self.s.choose("ch_network_feeds")
        self.s.inv.unlocked_evidence.append("ev_004_transfer_batch")
        # f_004_session requires f_001_exit; granting it early does nothing
        self.assertIsNone(self.s.exam.grant_finding(self.s.inv, self.s.ist, "ev_004_transfer_batch", "f_004_session", "test"))
        self.assertIsNone(self.s.exam.grant_finding(self.s.inv, self.s.ist, "ev_006_contractor_account", "f_006_ticket", "test"))

    def test_lab_finding_and_examination_do_not_double_apply(self):
        self.s.examine("ev_001_auth_log", "f_001_exit")
        leads = self.s.inv.counters.get("leads")
        result, _ = self.s.submit("c001_exit_ip", "185.220.101.47")
        self.assertTrue(result.correct)
        self.assertEqual(result.revealed_findings, [])
        self.assertEqual(self.s.inv.counters.get("leads"), leads)

    def test_restart_resets_lab_progress(self):
        self.s.submit("c001_clean_count", "111")
        inv.restart(self.s.session, DATA, "case_001")
        self.assertEqual(self.s.ist.challenges_solved, [])
        self.assertEqual(self.s.ist.challenge_attempts, {})


class StateAndConditionTests(unittest.TestCase):
    def test_interaction_state_round_trip_and_backward_compatibility(self):
        ist = InteractionState(case_id="case_001", challenges_solved=["a"], challenge_attempts={"a": [{"seq": 0, "answer": 1, "correct": True}]})
        self.assertEqual(InteractionState.from_dict(json.loads(json.dumps(ist.to_dict()))), ist)
        old = {k: v for k, v in ist.to_dict().items() if not k.startswith("challenge")}
        self.assertEqual(InteractionState.from_dict(old).challenges_solved, [])

    def test_challenge_condition_leaf(self):
        s = Lab()
        self.assertFalse(icond.evaluate({"challenge": "c001_clean_count"}, s.inv, s.ist, None, s.dialogue._ctx(s.inv, s.ist)))
        s.submit("c001_clean_count", "111")
        self.assertTrue(icond.evaluate({"challenge": "c001_clean_count"}, s.inv, s.ist, None, s.dialogue._ctx(s.inv, s.ist)))
        self.assertEqual(icond.validate({"challenge": "x"}, {"challenge": {"x"}}, "w"), [])
        self.assertTrue(icond.validate({"challenge": "y"}, {"challenge": {"x"}}, "w"))


class ValidatorTests(unittest.TestCase):
    def _validate(self, raw, case_id="case_001"):
        engine = inv.engine_for_case(DATA, case_id)
        s = Lab(case_id)
        lab = AnalysisLab(LabConfig.from_dict(raw), s.dialogue, s.exam)
        return validate_lab(case_id, raw, engine, DATA.evidence, DATA.examinations.get(case_id), lab)

    def test_shipped_files_are_valid(self):
        for case_id, raw in DATA.analysis.items():
            with self.subTest(case=case_id):
                errors, _ = self._validate(raw, case_id)
                self.assertEqual(errors, [])

    def test_validator_catches_problems(self):
        raw = copy.deepcopy(DATA.analysis["case_001"])
        raw["datasets"]["auth"]["file"] = "../config.py"
        raw["challenges"][0]["answer"] = {"fn": "eval", "code": "1"}
        raw["challenges"][1]["effects"] = {"set_flags": ["accused_sam"]}
        raw["challenges"][2]["requires"] = {"challenge": "nope"}
        raw["challenges"][3]["reveal_findings"] = [["ev_002_phish_email", "f_001_mfa"]]
        raw["challenges"][4]["kind"] = "essay"
        raw["challenges"][5]["challenge_id"] = raw["challenges"][6]["challenge_id"]
        errors, _ = self._validate(raw)
        text = "\n".join(errors)
        for fragment in ("Unsafe dataset name", "unknown analysis function", "which an ending condition reads",
                         "unknown challenge 'nope'", "does not belong to evidence", "kind must be one of", "duplicate challenge_id"):
            self.assertIn(fragment, text)

    def test_uncomputable_answer_is_reported(self):
        raw = copy.deepcopy(DATA.analysis["case_001"])
        raw["challenges"][1]["answer"]["column"] = "no_such_column"
        errors, _ = self._validate(raw)
        self.assertTrue(any("cannot be computed" in e for e in errors))


class EndingSafetyTests(unittest.TestCase):
    def test_lab_effects_never_touch_ending_flags(self):
        for effects in all_lab_effects(DATA.analysis["case_001"]):
            self.assertFalse(set(effects.get("set_flags", [])) & ENDING_FLAGS)

    def test_all_six_endings_reachable_with_every_lab_and_interaction_effect(self):
        engine = inv.engine_for_case(DATA, "case_001")
        effects = all_external_effects(DATA.interactions["case_001"], DATA.examinations["case_001"]) + all_lab_effects(DATA.analysis["case_001"])
        boosted = explore_with_external_effects(engine, effects)
        self.assertFalse(boosted.truncated)
        self.assertEqual(boosted.dead_ends, [])
        self.assertEqual(set(boosted.endings), set(explore(engine).endings))
        self.assertEqual(len(boosted.endings), 6)

    def test_each_ending_still_reached_when_solving_every_available_challenge(self):
        for ending_id, path in Case001Tests.PATHS.items():
            with self.subTest(ending=ending_id):
                s = Lab()
                solved = s.solve_available()
                for choice in path:
                    s.choose(choice)
                    solved += s.solve_available()
                self.assertEqual(s.inv.ending_id, ending_id)
                self.assertGreaterEqual(len(solved), 5)

    def test_closed_investigation_accepts_no_lab_effects(self):
        s = Lab()
        for c in Case001Tests.PATHS["end_cold_case"]:
            s.choose(c)
        before = json.dumps(s.inv.to_dict(), sort_keys=True)
        result, _ = s.submit("c001_exit_ip", "185.220.101.47")
        self.assertEqual(json.dumps(s.inv.to_dict(), sort_keys=True), before)


if __name__ == "__main__":
    unittest.main()
