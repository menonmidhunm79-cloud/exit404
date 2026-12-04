"""Phase 5 — dataset loading, validation, safe file access and cleaning."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from tests.helpers import ROOT  # noqa: F401  (sets sys.path)
import config
from engines.datasets import (
    DatasetError, DatasetSpec, clean, duplicate_mask, missing_values, parse_datetime, profile, read_raw,
    resolve_dataset_path, validate_frame,
)
from engines.evidence_vault import load_dataset as vault_load

AUTH = DatasetSpec.from_dict("auth", {
    "file": "case_001_auth_gateway.csv", "id_column": "event_id", "time_column": "timestamp",
    "columns": {"event_id": {"type": "id"}, "timestamp": {"type": "datetime"}, "user": {"type": "category", "normalize": "lower"},
                "event": {"type": "category", "normalize": "lower"}, "source_ip": {"type": "ip"},
                "location": {"type": "category", "missing": "unknown"}, "device": {"type": "category"},
                "result": {"type": "category", "normalize": "lower"}}})


class SafeAccessTests(unittest.TestCase):
    def test_valid_names_resolve_inside_the_datasets_folder(self):
        path = resolve_dataset_path("case_001_auth_gateway.csv")
        self.assertEqual(path.parent, config.DATASETS_DIR.resolve())

    def test_unsafe_names_are_refused(self):
        for bad in ["../config.py", "/etc/passwd", "..\\x.csv", "sub/a.csv", "a.py", ".hidden.csv", "a.csv.exe", "", None, 5,
                    "case_001_auth_gateway.csv/..", "~/x.csv", "C:\\x.csv"]:
            with self.subTest(name=bad), self.assertRaises(DatasetError):
                resolve_dataset_path(bad)

    def test_missing_file_refused(self):
        with self.assertRaises(DatasetError):
            resolve_dataset_path("does_not_exist.csv")

    def test_symlink_escaping_the_folder_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "datasets"
            base.mkdir()
            outside = Path(tmp) / "secret.csv"
            outside.write_text("a\n1\n")
            try:
                (base / "link.csv").symlink_to(outside)
            except OSError:
                self.skipTest("symlinks not available")
            with self.assertRaises(DatasetError):
                resolve_dataset_path("link.csv", base)

    def test_oversized_file_refused(self):
        import engines.datasets as ds
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "big.csv").write_text("a\n" + "1\n" * 10)
            old = ds.MAX_BYTES
            ds.MAX_BYTES = 5
            try:
                with self.assertRaises(DatasetError):
                    resolve_dataset_path("big.csv", Path(tmp))
            finally:
                ds.MAX_BYTES = old

    def test_vault_log_view_uses_safe_access(self):
        self.assertEqual(vault_load("../config.py"), {"columns": [], "rows": []})
        self.assertEqual(len(vault_load("case_001_auth_log.csv")["rows"]), 9)

    def test_json_datasets_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "d.json").write_text('[{"a": "1", "b": null}, {"a": "2", "b": "x"}]')
            frame = read_raw("d.json", Path(tmp))
            self.assertEqual(list(frame.columns), ["a", "b"])
            self.assertEqual(int(frame["b"].isna().sum()), 1)


class ValidationTests(unittest.TestCase):
    def test_real_dataset_matches_schema(self):
        result = validate_frame(read_raw(AUTH.file), AUTH)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.rows, 125)

    def test_missing_required_column_is_an_error(self):
        raw = read_raw(AUTH.file).drop(columns=["source_ip"])
        result = validate_frame(raw, AUTH)
        self.assertFalse(result.ok)
        self.assertTrue(any("source_ip" in e for e in result.errors))

    def test_unparseable_values_are_warnings(self):
        raw = read_raw(AUTH.file)
        raw.loc[0, "timestamp"] = "yesterday"
        result = validate_frame(raw, AUTH)
        self.assertTrue(result.ok)
        self.assertTrue(any("unparseable" in w for w in result.warnings))

    def test_explicit_datetime_formats(self):
        parsed = parse_datetime(pd.Series(["2026-11-14 01:02:03", "14/11/2026 01:02:03", "2026-11-14T01:02:03", "nope", None]))
        self.assertEqual(parsed.iloc[:3].nunique(), 1)
        self.assertTrue(parsed.iloc[3:].isna().all())


class CleaningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = read_raw(AUTH.file)
        cls.clean, cls.report = clean(cls.raw, AUTH)

    def test_missing_values_detected(self):
        miss = missing_values(self.raw).set_index("column")["missing"]
        self.assertEqual(int(miss["location"]), int(self.raw["location"].isna().sum()))
        self.assertGreater(int(miss["location"]), 0)
        self.assertEqual(int(self.clean["location"].isna().sum()), 0)
        self.assertIn("unknown", set(self.clean["location"]))

    def test_duplicates_detected_and_removed(self):
        normalised = self.raw.apply(lambda s: s.str.strip())
        expected = int(normalised.duplicated().sum())
        self.assertEqual(expected, 14)
        self.assertEqual(len(self.clean), len(self.raw) - expected)
        self.assertEqual(int(duplicate_mask(self.clean.astype(str)).sum()), 0)
        step = next(s for s in self.report.steps if s.step == "drop duplicates")
        self.assertEqual(step.affected, expected)

    def test_normalisation_and_types(self):
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(self.clean["timestamp"]))
        self.assertEqual(set(self.clean["result"]), {r.lower() for r in self.clean["result"]})
        self.assertFalse(self.clean["user"].str.contains(r"^\s|\s$|[A-Z]").any())
        self.assertTrue(self.clean["timestamp"].is_monotonic_increasing)

    def test_raw_frame_untouched(self):
        self.assertEqual(len(self.raw), 125)
        self.assertTrue(self.raw["result"].str.contains("FAILED").any())

    def test_report_counts_match_data(self):
        self.assertEqual(self.report.rows_before, 125)
        self.assertEqual(self.report.rows_after, len(self.clean))
        steps = {s.step for s in self.report.steps}
        self.assertTrue({"trim", "normalise case", "drop duplicates", "standardise timestamps", "fill missing"} <= steps)

    def test_deterministic(self):
        again, _ = clean(read_raw(AUTH.file), AUTH)
        pd.testing.assert_frame_equal(again, self.clean)

    def test_profile(self):
        prof = profile(self.raw, AUTH).set_index("column")
        self.assertEqual(int(prof.loc["event_id", "non_null"]), 125)
        self.assertEqual(prof.loc["timestamp", "type"], "datetime")

    def test_numeric_coercion(self):
        spec = DatasetSpec.from_dict("t", {"file": "x.csv", "columns": {"amount": {"type": "number"}}})
        cleaned, _ = clean(pd.DataFrame({"amount": ["1,200", "abc", None, "7"]}), spec)
        self.assertEqual(cleaned["amount"].tolist()[0], 1200)
        self.assertTrue(pd.isna(cleaned["amount"].iloc[1]))


if __name__ == "__main__":
    unittest.main()
