"""
Analysis Lab — explore the case's datasets, clean them, compute statistics,
detect anomalies, build a timeline and submit analytical findings.

All numbers on this screen are computed from the loaded datasets
(engines/datasets.py, engines/analysis_engine.py, engines/analysis_lab.py).
Submissions go through engines/lab_session.submit(), which applies results
to the investigation through the existing scenario/examination engines.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List

import pandas as pd
import streamlit as st

from components import render_footer
from components import lab_charts
from components.lab import (
    challenge_card_html,
    cleaning_report_html,
    dataset_card_html,
    describe_html,
    flag_summary_html,
    lab_feedback_html,
    sealed_datasets_html,
    stat_cells_html,
)
from components.library import render_learning_links
from components.navigation import enter_investigation, goto, render_top_nav
from components.ui import empty_state, html, screen_header, section_heading
from engines import analysis_engine as ae
from engines import chart_specs as charts
from engines import interaction_session as isess
from engines import investigation_session as inv
from engines import lab_session
from engines import navigation as nav
from engines.datasets import duplicate_mask, missing_values, profile

if TYPE_CHECKING:
    from screens import ScreenContext

ANY = "(any)"
PREVIEW_LIMIT = 500
FLAG_LABELS = {
    "failed_burst": "failed-login bursts", "off_hours": "off-hours", "new_ip": "new IP for user", "public_ip": "public IP login",
    "mfa_then_login": "login right after MFA reset", "outlier_amount": "outlier amounts", "new_beneficiary": "minutes-old beneficiary",
    "structuring": "just under limit", "bank_concentration": "branch concentration",
}
TABS = ["Preview", "Clean & Profile", "Statistics", "Patterns & Anomalies", "Timeline", "Challenges"]


# ---------------------------------------------------------------------------- callbacks
def _pick_dataset(key: str, dataset_id: str) -> None:
    st.session_state[key] = dataset_id


def _submit(data, case_id: str, challenge_id: str, widget_key: str, seq: int) -> None:
    lab_session.submit(st.session_state, data, case_id, challenge_id, st.session_state.get(widget_key), expected_seq=seq)


def _show(frame: pd.DataFrame, key: str, height: int = 360) -> None:
    shown = frame.head(PREVIEW_LIMIT)
    for col in shown.columns:  # readable timestamps, no nanosecond noise
        if pd.api.types.is_datetime64_any_dtype(shown[col]):
            shown = shown.assign(**{col: shown[col].dt.strftime("%Y-%m-%d %H:%M:%S")})
    try:
        st.dataframe(shown, key=key, hide_index=True, height=height, **lab_charts.stretch_kwargs())
    except Exception:  # noqa: BLE001 - versions differ in which width keyword they accept
        st.dataframe(shown, hide_index=True, height=height, use_container_width=True)


# ---------------------------------------------------------------------------- tabs
def _tab_preview(lab, ds_id: str, raw: pd.DataFrame, clean: pd.DataFrame, suffix: str) -> None:
    spec = lab.config.datasets[ds_id]
    with st.container(key="lab_preview_controls"):
        c1, c2, c3, c4 = st.columns([4, 3, 3, 3])
        with c1:
            query = st.text_input("Search all columns", key=f"lab_q_{suffix}", placeholder="IP, user, ID, text…")
        with c2:
            version = st.radio("Version", ["Cleaned", "Raw export"], horizontal=True, key=f"lab_ver_{suffix}")
        frame = clean if version == "Cleaned" else raw
        filterable = [c.name for c in spec.columns if c.type in ("category", "ip") and c.name in frame.columns]
        with c3:
            fcol = st.selectbox("Filter column", [ANY] + filterable, key=f"lab_fcol_{suffix}")
        with c4:
            values = [ANY] + (sorted(frame[fcol].dropna().astype(str).unique().tolist())[:300] if fcol != ANY else [])
            fval = st.selectbox("Value", values, key=f"lab_fval_{suffix}_{fcol}", disabled=fcol == ANY)
        s1, s2 = st.columns([3, 2])
        with s1:
            sort_col = st.selectbox("Sort by", list(frame.columns), key=f"lab_sort_{suffix}",
                                    index=list(frame.columns).index(spec.time_column) if spec.time_column in frame.columns else 0)
        with s2:
            order = st.radio("Order", ["Ascending", "Descending"], horizontal=True, key=f"lab_order_{suffix}")
    shown = ae.search(frame, query or "")
    if fcol != ANY and fval not in (None, ANY):
        shown = shown[shown[fcol].astype(str) == fval]
    shown = ae.sort(shown, sort_col, ascending=order == "Ascending")
    html(section_heading("Records", f"{len(shown):,} of {len(frame):,} rows" + (f" · first {PREVIEW_LIMIT} shown" if len(shown) > PREVIEW_LIMIT else ""), "stat_evidence"))
    _show(shown, f"lab_tbl_{suffix}")
    html('<p class="x-lab-colhelp">' + " · ".join(f'<b>{c.name}</b> {c.description}' for c in spec.columns if c.description) + "</p>")


def _tab_clean(lab, ds_id: str, raw: pd.DataFrame, clean: pd.DataFrame, report, suffix: str) -> None:
    spec = lab.config.datasets[ds_id]
    dups = int(duplicate_mask(raw.apply(lambda s: s.str.strip() if s.dtype == object else s)).sum())
    miss = missing_values(raw)
    html(stat_cells_html([("Raw rows", len(raw), "cyan"), ("Duplicate rows", dups, "red"),
                          ("Missing cells", int(miss["missing"].sum()), "amber"), ("Clean rows", len(clean), "blue")]))
    left, right = st.columns([6, 5], gap="large")
    with left:
        html(section_heading("Cleaning pipeline", f"{len(report.steps)} step(s) applied", "stat_accuracy"))
        html(cleaning_report_html(report))
        html(section_heading("Column profile", "raw export", "stat_cases"))
        _show(profile(raw, spec), f"lab_prof_{suffix}", height=300)
    with right:
        lab_charts.render(charts.missing_chart(miss), key=f"lab_miss_{suffix}")
        if dups:
            html(section_heading("Duplicate rows", f"{dups} in the raw export", "alert"))
            _show(raw[duplicate_mask(raw)], f"lab_dups_{suffix}", height=220)


def _tab_stats(lab, ds_id: str, clean: pd.DataFrame, suffix: str) -> None:
    spec = lab.config.datasets[ds_id]
    numeric = lab.numeric_columns(ds_id)
    left, right = st.columns(2, gap="large")
    with left:
        if numeric:
            default = spec.params.get("amount_column")
            col = st.selectbox("Numeric column", numeric, key=f"lab_num_{suffix}",
                               index=numeric.index(default) if default in numeric else 0)
            html(describe_html(col, ae.describe_numeric(clean[col])))
            lab_charts.render(charts.histogram_chart(clean[col], f"Distribution of {col}", x_title=col), key=f"lab_hist_{suffix}_{col}")
        else:
            html(empty_state("No numeric columns", "This dataset is categorical — use the frequency view.", "stat_cases"))
    with right:
        cats = spec.params.get("frequency_columns") or [c.name for c in spec.columns if c.type in ("category", "ip")]
        cats = [c for c in cats if c in clean.columns]
        if cats:
            fcol = st.selectbox("Frequency of", cats, key=f"lab_freq_{suffix}")
            freq = ae.frequency(clean, fcol)
            lab_charts.render(charts.frequency_chart(freq, f"Records by {fcol}"), key=f"lab_freqc_{suffix}_{fcol}")
            html(f'<p class="x-muted x-small">{len(freq):,} distinct values · top value covers {freq["share_pct"].iloc[0]:.1f}% of rows</p>')
    corr_cols = spec.params.get("correlation_columns")
    if corr_cols:
        frame = clean
        if any(c not in clean.columns for c in corr_cols) and "detector" in spec.params:
            frame = lab.detect(ds_id)
        cols = [c for c in corr_cols if c in frame.columns]
        matrix = ae.correlation(frame, cols)
        if not matrix.empty:
            html(section_heading("Correlation", "Pearson r between numeric measures", "stat_accuracy"))
            lab_charts.render(charts.heatmap_chart(matrix, "Correlation matrix"), key=f"lab_corr_{suffix}")


def _tab_patterns(lab, ds_id: str, clean: pd.DataFrame, suffix: str) -> None:
    spec = lab.config.datasets[ds_id]
    found = lab.patterns(ds_id)
    if not found:
        html(empty_state("Reference data", "This dataset has no time or address columns. Join it with others in the Challenges tab.", "stat_cases"))
        return
    if "flag_counts" in found:
        kind = found["detector_type"]
        html(section_heading("Anomaly detector", f"{len(found['flagged']):,} flagged of {len(found['detected']):,} rows" if kind == "transactions"
                             else f"{len(found['flagged']):,} flagged events", "alert"))
        html(flag_summary_html(found["flag_counts"], FLAG_LABELS))
        flag = st.selectbox("Show records flagged as", ["(all flags)"] + list(found["flag_counts"]), key=f"lab_flag_{suffix}",
                            format_func=lambda f: FLAG_LABELS.get(f, f))
        flagged = found["flagged"]
        if kind == "transactions":
            flagged = flagged[flagged["risk"] > 0]
        if flag != "(all flags)":
            flagged = flagged[flagged["flags"].str.split(",").apply(lambda fl: flag in fl)]
        _show(flagged, f"lab_flagged_{suffix}", height=280)
        if kind == "transactions":
            det = found["detected"].assign(group=lambda d: d["flags"].str.contains("new_beneficiary").map({True: "flagged", False: "normal"}))
            amount = spec.params["detector"]["amount_col"]
            lab_charts.render(charts.scatter_time_chart(det, spec.time_column, amount, "group", f"{amount} over time (minutes-old payees flagged)",
                                                        text_col="beneficiary" if "beneficiary" in det else None), key=f"lab_scatter_{suffix}")
    if "ip" in found:
        html(section_heading("IP analysis", f"{len(found['ip'])} addresses in {found['ip_column']}", "location"))
        c1, c2 = st.columns([5, 6], gap="large")
        with c1:
            _show(found["ip"], f"lab_ip_{suffix}", height=300)
        with c2:
            lab_charts.render(charts.ip_chart(found["ip"]), key=f"lab_ipc_{suffix}")
    if "hourly" in found:
        lab_charts.render(charts.stacked_hourly_chart(found["hourly"], f"Activity by hour ({spec.time_column})"), key=f"lab_hourly_{suffix}")
        c1, c2 = st.columns(2, gap="large")
        with c1:
            html(section_heading("Recurring times", "HH:MM seen on the most distinct days", "stat_time"))
            _show(found["recurring"], f"lab_rec_{suffix}", height=240)
        with c2:
            html(section_heading("Silent periods", "gaps longer than 45 minutes", "stat_time"))
            _show(found["gaps"], f"lab_gaps_{suffix}", height=240)
    if "clock_offset" in found:
        off = found["clock_offset"]
        a, b = off["columns"]
        html(section_heading("Clock comparison", f"{a} − {b}", "stat_time"))
        html(stat_cells_html([("Median offset (s)", off["median"], "amber"), ("Min (s)", off["min"], "blue"),
                              ("Max (s)", off["max"], "blue"), ("Rows compared", off["count"], "cyan")]))


def _tab_timeline(lab, investigation, ist, suffix: str) -> None:
    timeline = lab.timeline(investigation, ist)
    cfg = lab.config.timeline
    html(section_heading("Event timeline", cfg.get("title", ""), "stat_time"))
    if timeline.empty:
        html(empty_state("No events yet", "Unlock more datasets to build the timeline.", "stat_time"))
        return
    lab_charts.render(charts.timeline_chart(timeline, cfg.get("title", "Event timeline")), key=f"lab_tl_{suffix}")
    lanes = ["All lanes"] + sorted(timeline["lane"].unique().tolist())
    lane = st.radio("Lane", lanes, horizontal=True, key=f"lab_lane_{suffix}")
    shown = timeline if lane == "All lanes" else timeline[timeline["lane"] == lane]
    if not shown["severity"].astype(str).str.strip().any():
        shown = shown.drop(columns=["severity"])
    _show(shown, f"lab_tlt_{suffix}", height=320)


def _challenge_input(lab, view, data, case_id: str, seq: int, suffix: str) -> None:
    c = view.challenge
    key = f"lab_ans_{c.challenge_id}_{suffix}"
    if c.kind == "choice":
        st.radio("Your answer", lab.options(c), key=key, index=None, horizontal=True)
    elif c.kind == "select_records":
        cand = lab.candidates(c)
        id_col = cand.columns[0]
        labels = {str(r[id_col]): " · ".join(str(r[x]) if not isinstance(r[x], pd.Timestamp) else r[x].strftime("%d %b %H:%M:%S")
                                             for x in cand.columns) for _, r in cand.iterrows()}
        st.multiselect("Select records", list(labels), key=key, format_func=lambda i: labels[i])
    else:
        st.text_input("Your answer" + (f" ({c.unit})" if c.unit else ""), key=key,
                      placeholder="number" if c.kind == "numeric" else "value")
    b1, b2 = st.columns([2, 5])
    with b1:
        st.button("Submit finding", key=f"lab_submit_{c.challenge_id}_{seq}", type="primary", icon=":material/task_alt:",
                  on_click=_submit, args=(data, case_id, c.challenge_id, key, seq))
    with b2:
        if c.hint and view.attempts:
            html(f'<p class="x-exam-hint">Hint: {c.hint}</p>')


def _tab_challenges(lab, investigation, ist, data, case_id: str, suffix: str, feedback: str) -> None:
    views = lab.challenge_views(investigation, ist)
    solved = sum(v.status == "solved" for v in views)
    html(section_heading("Analytical challenges", f"{solved}/{len(views)} confirmed", "stat_accuracy"))
    html(feedback)
    for i, v in enumerate(views, 1):
        with st.container(key=f"labch_{v.status}_{v.challenge.challenge_id}"):
            html(challenge_card_html(v, i, lab.explanation(v.challenge) if v.status == "solved" else ""))
            if v.status == "available":
                _challenge_input(lab, v, data, case_id, ist.seq, suffix)
            if v.status != "locked":  # Phase 6: learn the concept behind the challenge
                render_learning_links(data, [("challenges", v.challenge.challenge_id)], key=f"lab_ch_{v.challenge.challenge_id}",
                                      from_screen="lab", case_id=case_id, limit=2, compact=True)


# ---------------------------------------------------------------------------- screen
def render(ctx: "ScreenContext") -> None:
    data, state = ctx.data, ctx.state
    render_top_nav("lab")
    case_id = state.get(nav.STATE_ACTIVE_CASE) or state.get(nav.STATE_SELECTED_CASE)
    case = data.get_case(case_id) if case_id else None
    investigation = inv.get_state(state, case_id) if case else None
    lab = lab_session.lab_for_case(data, case_id) if case else None
    html(screen_header("Forensic Data // Digital Analysis Lab", "Analysis Lab",
                       f"Case {case.get('case_number')} — {case.get('title')}" if case else "No active case"))
    if not case or lab is None:
        html(empty_state("No active case", "Accept a case from the library to open its datasets.", "nav_cases"))
        st.button("Open Case Library", key="lab_to_library", type="primary", on_click=goto, args=("library",))
        render_footer()
        return
    if investigation is None:
        html(empty_state("Lab offline", "Start the investigation to receive the case datasets.", "lock"))
        st.button("Enter Investigation", key="lab_enter", type="primary", icon=":material/travel_explore:",
                  on_click=enter_investigation, args=(data, case_id))
        render_footer()
        return

    ist = isess.get_state(state, case_id)
    views = lab.dataset_views(investigation, ist)
    open_views = [v for v in views if v.available]
    if not views:
        html(empty_state("No datasets for this case", "This case has no digital evidence to analyse.", "stat_cases"))
        render_footer()
        return

    flash = lab_session.pop_flash(state)
    sysm = isess.systems(data, case_id)
    finding_text = {f.finding_id: f.text for e in sysm[1].catalog.entries.values() for f in e.findings} if sysm else {}
    feedback = lab_feedback_html(flash, {c.challenge_id: c.title for c in lab.config.challenges}, data.evidence, finding_text,
                                 {k: v.title for k, v in sysm[0].scenario_engine.scenario.scenes.items()} if sysm else {})
    ch_views = lab.challenge_views(investigation, ist)
    attempts = sum(len(a) for a in ist.challenge_attempts.values())
    html(stat_cells_html([("Datasets open", f"{len(open_views)}/{len(views)}", "cyan"),
                          ("Challenges solved", f"{sum(v.status == 'solved' for v in ch_views)}/{len(ch_views)}", "blue"),
                          ("Open challenges", sum(v.status == "available" for v in ch_views), "amber"),
                          ("Submissions", attempts, "red")]))

    suffix_base = f"{case_id}_{investigation.started_at}"
    pick_key = f"lab_ds_{suffix_base}"
    ids = [v.spec.dataset_id for v in open_views]
    current = state.get(pick_key) if state.get(pick_key) in ids else (ids[0] if ids else None)
    with st.container(key="lab_datasets"):
        cols = st.columns(max(len(open_views), 1))
        for col, v in zip(cols, open_views):
            with col:
                st.button(v.spec.title, key=f"lab_pick_{v.spec.dataset_id}", icon=":material/dataset:",
                          type="primary" if v.spec.dataset_id == current else "secondary",
                          on_click=_pick_dataset, args=(pick_key, v.spec.dataset_id))
        sealed = [v for v in views if not v.available]
        html(sealed_datasets_html(len(sealed), [v.reason for v in sealed]))
    if current is None:
        html(feedback)
        html(empty_state("All datasets sealed", "Discover related evidence to receive data.", "lock"))
        render_footer()
        return

    raw, clean, report = lab.load(current)
    html(dataset_card_html(lab.config.datasets[current], len(raw), len(clean), raw.shape[1], lab.validate(current)))
    render_learning_links(data, [("datasets", f"{case_id}:{current}")], key=f"lab_ds_{current}", from_screen="lab",
                          case_id=case_id, title="Related handbook chapters", limit=3)
    suffix = f"{suffix_base}_{current}"
    tabs = st.tabs(TABS)
    with tabs[0]:
        _tab_preview(lab, current, raw, clean, suffix)
    with tabs[1]:
        _tab_clean(lab, current, raw, clean, report, suffix)
    with tabs[2]:
        _tab_stats(lab, current, clean, suffix)
    with tabs[3]:
        _tab_patterns(lab, current, clean, suffix)
    with tabs[4]:
        _tab_timeline(lab, investigation, ist, suffix)
    with tabs[5]:
        _tab_challenges(lab, investigation, ist, data, case_id, suffix, feedback)
    render_footer()
