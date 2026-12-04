"""Phase 5 — analysis engine: statistics, filters, anomaly detection, IP/time analysis, timeline, chart specs."""

from __future__ import annotations

import json
import unittest

import numpy as np
import pandas as pd

from tests.helpers import ROOT  # noqa: F401  (sets sys.path)
from engines import analysis_engine as ae
from engines import chart_specs as charts
from engines import chart_render as lab_charts

T = pd.Timestamp


def auth_frame() -> pd.DataFrame:
    rows = [
        ("E1", "2026-01-01 09:00:00", "ana", "login", "10.0.0.5", "success"),
        ("E2", "2026-01-01 18:00:00", "ana", "logout", "10.0.0.5", "success"),
        ("E3", "2026-01-02 01:00:00", "ana", "mfa_reset", "49.205.18.9", "approved"),
        ("E4", "2026-01-02 01:10:00", "ana", "login", "49.205.18.9", "success"),
        ("E5", "2026-01-02 09:00:00", "bob", "login", "10.0.0.6", "success"),
    ]
    rows += [(f"F{i}", f"2026-01-02 00:{i:02d}:00", "bob", "login", "185.220.101.9", "failed") for i in range(6)]
    df = pd.DataFrame(rows, columns=["id", "t", "user", "event", "ip", "result"])
    df["t"] = pd.to_datetime(df["t"])
    return df.sort_values("t", kind="mergesort").reset_index(drop=True)


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.df = auth_frame()

    def test_operators(self):
        f = ae.apply_filters
        self.assertEqual(len(f(self.df, [{"column": "result", "op": "eq", "value": "failed"}])), 6)
        self.assertEqual(len(f(self.df, [{"column": "user", "op": "in", "value": ["ana"]}])), 4)
        self.assertEqual(len(f(self.df, [{"column": "ip", "op": "contains", "value": "49.205"}])), 2)
        self.assertEqual(len(f(self.df, [{"column": "t", "op": "between", "value": ["2026-01-02 00:00:00", "2026-01-02 00:59:59"]}])), 6)
        self.assertEqual(len(f(self.df, [{"column": "t", "op": "gte", "value": "2026-01-02 01:00:00"},
                                         {"column": "event", "op": "ne", "value": "mfa_reset"}])), 2)

    def test_bad_filters_raise(self):
        with self.assertRaises(KeyError):
            ae.apply_filters(self.df, [{"column": "nope", "op": "eq", "value": 1}])
        with self.assertRaises(ValueError):
            ae.apply_filters(self.df, [{"column": "user", "op": "regex", "value": "."}])

    def test_search_and_sort(self):
        self.assertEqual(len(ae.search(self.df, "185.220")), 6)
        self.assertEqual(len(ae.search(self.df, "")), len(self.df))
        self.assertEqual(ae.sort(self.df, "user", ascending=False).iloc[0]["user"], "bob")
        self.assertIs(ae.sort(self.df, "missing_col"), self.df)


class StatisticsTests(unittest.TestCase):
    def test_describe_matches_numpy(self):
        values = pd.Series([1, 2, 3, 4, 100], dtype=float)
        d = ae.describe_numeric(values)
        self.assertEqual(d["count"], 5)
        self.assertAlmostEqual(d["mean"], float(np.mean(values)))
        self.assertAlmostEqual(d["std"], float(np.std(values, ddof=1)))
        self.assertAlmostEqual(d["median"], 3.0)
        self.assertAlmostEqual(d["iqr"], 2.0)
        self.assertAlmostEqual(d["sum"], 110.0)
        self.assertGreater(d["skew"], 1)
        self.assertEqual(ae.describe_numeric(pd.Series([], dtype=float)), {"count": 0})

    def test_frequency(self):
        freq = ae.frequency(auth_frame(), "user")
        self.assertEqual(freq.iloc[0].to_dict()["value"], "bob")
        self.assertEqual(int(freq["count"].sum()), 11)
        self.assertAlmostEqual(float(freq["share_pct"].sum()), 100.0, places=1)

    def test_correlation(self):
        df = pd.DataFrame({"a": [1, 2, 3, 4], "b": [2, 4, 6, 8], "c": [4, 3, 2, 1], "k": [5, 5, 5, 5]})
        m = ae.correlation(df)
        self.assertAlmostEqual(m.loc["a", "b"], 1.0)
        self.assertAlmostEqual(m.loc["a", "c"], -1.0)
        self.assertNotIn("k", m.columns)  # constant columns have no correlation

    def test_hourly_counts(self):
        h = ae.hourly_counts(auth_frame(), "t")
        self.assertEqual(len(h), 24)
        self.assertEqual(int(h.loc[0, "count"]), 6)
        by = ae.hourly_counts(auth_frame(), "t", "result")
        self.assertEqual(int(by.loc[0, "failed"]), 6)


class DetectorTests(unittest.TestCase):
    def test_ip_analysis(self):
        ip = ae.ip_analysis(auth_frame(), "ip", "user", "result", ["failed"])
        top = ip.iloc[0]
        self.assertEqual(top["ip"], "185.220.101.9")
        self.assertEqual(int(top["failed"]), 6)
        self.assertEqual(top["scope"], "public")
        self.assertEqual(ip.set_index("ip").loc["10.0.0.5", "scope"], "private")
        self.assertIn("first_seen", ip.columns)

    def test_is_private_ip(self):
        self.assertTrue(ae.is_private_ip("10.8.0.14"))
        self.assertFalse(ae.is_private_ip("185.220.101.47"))
        self.assertFalse(ae.is_private_ip("not-an-ip"))

    def test_login_anomalies(self):
        out = ae.login_anomalies(auth_frame(), time_col="t", user_col="user", ip_col="ip", event_col="event", result_col="result",
                                 baseline_end="2026-01-02 00:00:00", burst_threshold=5, burst_window_min=10)
        flags = dict(zip(out["id"], out["flags"].str.split(",")))
        self.assertTrue({"new_ip", "public_ip", "off_hours", "mfa_then_login"} <= set(flags["E4"]))
        self.assertTrue(all("failed_burst" in flags[f"F{i}"] for i in range(6)))
        self.assertNotIn("E1", flags)          # baseline login in office hours
        self.assertIn("new_ip", flags["E5"])   # first login from that IP after the baseline

    def test_transaction_anomalies(self):
        df = pd.DataFrame({
            "t": pd.to_datetime(["2026-01-01 10:00"] * 6 + ["2026-01-02 02:00"]),
            "added": pd.to_datetime(["2025-01-01 00:00"] * 6 + ["2026-01-02 01:55"]),
            "amount": [100, 110, 90, 105, 95, 100, 1_000_000], "bank": list("ABCABC") + ["Z"], "batch": ["b1"] * 6 + ["b2"]})
        out = ae.transaction_anomalies(df, amount_col="amount", time_col="t", added_col="added", bank_col="bank", window_col="batch",
                                       structuring_limit=1_000_100)
        last = out.iloc[-1]["flags"].split(",")
        self.assertTrue({"outlier_amount", "new_beneficiary", "off_hours", "structuring"} <= set(last))
        self.assertEqual(out.iloc[0]["flags"], "")
        self.assertAlmostEqual(float(out.iloc[-1]["minutes_since_added"]), 5.0)

    def test_concentration_needs_volume(self):
        df = pd.DataFrame({"t": pd.to_datetime(["2026-01-01 10:00"] * 6), "amount": [1] * 6, "bank": ["X"] * 6, "batch": ["b"] * 6})
        out = ae.transaction_anomalies(df, amount_col="amount", time_col="t", bank_col="bank", window_col="batch")
        self.assertTrue(out["flags"].str.contains("bank_concentration").all())


class TimeTests(unittest.TestCase):
    def test_clock_offset(self):
        df = pd.DataFrame({"a": pd.to_datetime(["2026-01-01 00:02:12", "2026-01-01 01:02:12"]),
                           "b": pd.to_datetime(["2026-01-01 00:00:00", "2026-01-01 01:00:00"])})
        self.assertEqual(ae.clock_offset_seconds(df, "a", "b")["median"], 132.0)

    def test_recurring_minutes(self):
        df = pd.DataFrame({"t": pd.to_datetime(["2026-01-01 23:47:01", "2026-01-01 23:47:30", "2026-01-02 23:47:05",
                                                 "2026-01-03 23:47:09", "2026-01-02 10:00:00"])})
        rec = ae.recurring_minutes(df, "t")
        self.assertEqual(rec.iloc[0]["hhmm"], "23:47")
        self.assertEqual(int(rec.iloc[0]["days"]), 3)  # counted per distinct day

    def test_gaps(self):
        df = pd.DataFrame({"t": pd.to_datetime(["2026-01-01 00:00", "2026-01-01 00:10", "2026-01-01 02:00"])})
        g = ae.gaps(df, "t", 30)
        self.assertEqual(len(g), 1)
        self.assertEqual(float(g.iloc[0]["minutes"]), 110.0)

    def test_timeline_merges_and_orders(self):
        a = auth_frame()
        b = pd.DataFrame({"tid": ["X1"], "t": pd.to_datetime(["2026-01-02 01:05:00"]), "what": ["transfer"]})
        tl = ae.build_timeline([
            {"frame": a, "time_column": "t", "lane": "Auth", "label_columns": ["user", "event"], "id_column": "id"},
            {"frame": b, "time_column": "t", "lane": "Ledger", "label_columns": ["what"], "id_column": "tid"},
        ], start="2026-01-02 01:00:00", end="2026-01-02 01:30:00")
        self.assertEqual(tl["record_id"].tolist(), ["E3", "X1", "E4"])
        self.assertTrue(tl["time"].is_monotonic_increasing)
        self.assertTrue(ae.build_timeline([]).empty)


class ChartSpecTests(unittest.TestCase):
    def test_specs_are_json_and_match_data(self):
        df = auth_frame()
        freq = ae.frequency(df, "user")
        spec = charts.frequency_chart(freq, "Users")
        json.dumps(spec)
        self.assertEqual(sum(spec["series"][0]["x"]), 11)
        hist = charts.histogram_chart(pd.Series([1, 2, 3, 4, 5, 6]), "h", bins=3)
        self.assertEqual(sum(hist["series"][0]["y"]), 6)
        tl = charts.timeline_chart(ae.build_timeline([{"frame": df, "time_column": "t", "lane": "Auth", "label_columns": ["user"]}]))
        json.dumps(tl)
        self.assertEqual(len(tl["series"][0]["x"]), len(df))

    def test_series_are_folded_not_cycled(self):
        table = pd.DataFrame({f"s{i}": [i + 1, 1] for i in range(9)}, index=[0, 1])
        folded = charts.fold_columns(table)
        self.assertEqual(folded.shape[1], len(charts.PALETTE))
        self.assertEqual(list(folded.columns)[-1], "Other")
        self.assertEqual(int(folded.to_numpy().sum()), int(table.to_numpy().sum()))
        spec = charts.window_chart(pd.DataFrame({"a": [1]}, index=[pd.Timestamp("2026-01-01")]), "w")
        self.assertEqual(spec["series"][0]["color"], "cyan")

    def test_svg_fallback_draws_every_spec_kind(self):
        df = auth_frame()
        specs = [charts.missing_chart(pd.DataFrame({"column": ["a"], "missing": [3]})),
                 charts.stacked_hourly_chart(ae.hourly_counts(df, "t", "result"), "h"),
                 charts.ip_chart(ae.ip_analysis(df, "ip", "user", "result", ["failed"])),
                 charts.scatter_time_chart(df.assign(v=1), "t", "v", None, "s"),
                 charts.heatmap_chart(pd.DataFrame([[1, .5], [.5, 1]], index=["a", "b"], columns=["a", "b"]), "c"),
                 charts.timeline_chart(ae.build_timeline([{"frame": df, "time_column": "t", "lane": "Auth", "label_columns": ["user"]}]))]
        for spec in specs:
            out = lab_charts.to_svg_html(spec)
            self.assertIn("x-chart", out)
            self.assertNotIn("http", out)


@unittest.skipUnless(lab_charts.plotly_available(), "plotly not installed (pip install -r requirements.txt)")
class PlotlyTests(unittest.TestCase):
    def test_every_spec_becomes_a_valid_figure(self):
        df = auth_frame()
        specs = [charts.frequency_chart(ae.frequency(df, "user"), "u"), charts.stacked_hourly_chart(ae.hourly_counts(df, "t", "result"), "h"),
                 charts.ip_chart(ae.ip_analysis(df, "ip", "user", "result", ["failed"])),
                 charts.heatmap_chart(pd.DataFrame([[1, .5], [.5, 1]], index=["a", "b"], columns=["a", "b"]), "c"),
                 charts.timeline_chart(ae.build_timeline([{"frame": df, "time_column": "t", "lane": "Auth", "label_columns": ["user"]}]))]
        for spec in specs:
            fig = lab_charts.to_plotly(spec)
            self.assertGreaterEqual(len(fig.data), 1)
            fig.to_dict()


if __name__ == "__main__":
    unittest.main()
