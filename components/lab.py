"""HTML builders for the Analysis Lab (no Streamlit calls; every number comes from the caller)."""

from __future__ import annotations

from html import escape
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from components.assets import icon
from components.ui import chip, img

SKILL_VARIANT = {"Cleaning": "muted", "Statistics": "blue", "Anomaly detection": "red", "Correlation": "cyan",
                 "Timeline": "amber", "Access analysis": "cyan", "Transactions": "amber"}


def _fmt(value: Any, digits: int = 2) -> str:
    if isinstance(value, float):
        return f"{value:,.0f}" if value.is_integer() or abs(value) >= 1000 else f"{value:,.{digits}f}"
    if isinstance(value, int):
        return f"{value:,}"
    return escape(str(value))


def stat_cells_html(cells: Sequence[tuple]) -> str:
    """[(label, value, tone)] -> the shared stat strip used across the console."""
    return '<div class="x-graph-head x-lab-stats">' + "".join(
        f'<div class="x-graph-head__cell x-graph-head__cell--{tone}"><span class="x-graph-head__value">{_fmt(v) if not isinstance(v, str) else escape(v)}</span>'
        f'<span class="x-graph-head__label">{escape(label)}</span></div>' for label, v, tone in cells) + "</div>"


def dataset_card_html(spec, raw_rows: int, clean_rows: int, columns: int, validation) -> str:
    status = chip("Schema valid", "cyan") if validation.ok else chip("Schema errors", "red")
    warn = chip(f"{len(validation.warnings)} warning(s)", "amber") if validation.warnings else ""
    return (f'<div class="x-lab-dataset"><div class="x-lab-dataset__top"><span class="x-lab-dataset__file">{escape(spec.file)}</span>'
            f'<div class="x-chip-row">{chip(spec.kind.replace("_", " "), "muted")}{status}{warn}</div></div>'
            f'<h3 class="x-lab-dataset__title">{escape(spec.title)}</h3><p class="x-lab-dataset__desc">{escape(spec.description)}</p>'
            f'<dl class="x-lab-dataset__meta"><div><dt>Raw rows</dt><dd>{raw_rows:,}</dd></div><div><dt>After cleaning</dt><dd>{clean_rows:,}</dd></div>'
            f'<div><dt>Columns</dt><dd>{columns}</dd></div><div><dt>Time column</dt><dd>{escape(spec.time_column or "—")}</dd></div></dl></div>')


def sealed_datasets_html(count: int, hints: Iterable[str]) -> str:
    if not count:
        return ""
    hint = next(iter(hints), "")
    return (f'<div class="x-lab-sealed">{img(icon("lock"), "x-lab-sealed__icon")}<div><b>{count} sealed dataset{"s" if count != 1 else ""}</b>'
            f'<span>{escape(hint)}</span></div></div>')


def cleaning_report_html(report) -> str:
    if not report.steps:
        return '<p class="x-muted x-small">The dataset needed no cleaning.</p>'
    rows = "".join(f'<li class="x-lab-clean__step"><span class="x-lab-clean__n">{s.affected:,}</span><span class="x-lab-clean__what">'
                   f'<b>{escape(s.step.capitalize())}</b> · <span class="x-mono">{escape(s.column)}</span> — {escape(s.detail)}</span></li>'
                   for s in report.steps)
    return (f'<div class="x-lab-clean"><div class="x-lab-clean__flow"><span>{report.rows_before:,} raw rows</span>'
            f'<span class="x-lab-clean__arrow">→</span><span>{report.rows_after:,} clean rows</span></div><ol>{rows}</ol></div>')


def describe_html(column: str, stats: Mapping[str, Any]) -> str:
    if not stats.get("count"):
        return '<p class="x-muted x-small">No numeric values.</p>'
    keys = [("count", "Count"), ("sum", "Sum"), ("mean", "Mean"), ("median", "Median"), ("std", "Std dev"),
            ("min", "Min"), ("q1", "Q1"), ("q3", "Q3"), ("max", "Max"), ("iqr", "IQR"), ("skew", "Skew")]
    cells = "".join(f'<div class="x-lab-desc__cell"><span>{label}</span><b>{_fmt(stats[k])}</b></div>' for k, label in keys if k in stats)
    return f'<div class="x-lab-desc"><p class="x-lab-desc__col x-mono">{escape(column)}</p><div class="x-lab-desc__grid">{cells}</div></div>'


def flag_summary_html(counts: Mapping[str, int], labels: Mapping[str, str]) -> str:
    if not counts:
        return '<p class="x-muted x-small">No anomalies flagged by this detector.</p>'
    return '<div class="x-lab-flags">' + "".join(
        f'<span class="x-lab-flag"><b>{n:,}</b>{escape(labels.get(k, k))}</span>' for k, n in counts.items()) + "</div>"


def challenge_card_html(view, number: int, explanation: str = "") -> str:
    c = view.challenge
    state = view.status
    badge = {"solved": chip("Solved", "cyan"), "available": chip("Open", "amber"), "locked": chip("Locked", "muted")}[state]
    tries = f'<span class="x-lab-ch__tries">{view.attempts} attempt{"s" if view.attempts != 1 else ""}</span>' if view.attempts else ""
    body = ""
    if state == "locked":
        body = f'<p class="x-lab-ch__locked">{img(icon("lock"))}{escape(view.reason)}</p>'
    else:
        body = f'<p class="x-lab-ch__q">{escape(c.question)}</p>'
        if state == "solved" and explanation:
            body += f'<p class="x-lab-ch__answer">{img(icon("stat_accuracy"))}{escape(explanation)}</p>'
    return (f'<div class="x-lab-ch x-lab-ch--{state}"><div class="x-lab-ch__top"><span class="x-lab-ch__num">C{number:02d}</span>'
            f'<span class="x-lab-ch__title">{escape(c.title)}</span><div class="x-chip-row">{chip(c.skill, SKILL_VARIANT.get(c.skill, "blue"))}{badge}</div>{tries}</div>'
            f'{body}</div>')


def lab_feedback_html(flash: Optional[Dict[str, Any]], titles: Mapping[str, str], evidence: Mapping[str, Mapping[str, Any]],
                      finding_text: Mapping[str, str], scenes: Mapping[str, str]) -> str:
    if not flash:
        return ""
    title = escape(titles.get(flash.get("challenge_id", ""), "Analysis"))
    if flash.get("kind") == "error":
        return f'<div class="x-notice x-notice--amber">{title}: not submitted — {escape(flash.get("message", ""))}</div>'
    if not flash.get("correct"):
        return (f'<div class="x-lab-verdict x-lab-verdict--wrong"><span class="x-lab-verdict__kicker">{img(icon("alert"))}Not confirmed · {title}</span>'
                f'<p>{escape(flash.get("feedback", ""))}</p><span class="x-lab-verdict__note">Your investigation is unchanged. Try again.</span></div>')
    items = []
    for ev_id, f_id in flash.get("revealed_findings", []):
        items.append(f'<span class="x-feedback__item x-feedback__item--objective">{img(icon("stat_accuracy"))}'
                     f'Vault finding: {escape(finding_text.get(f_id, f_id))}</span>')
    for ev in flash.get("new_evidence", []):
        items.append(f'<span class="x-feedback__item x-feedback__item--evidence">{img(icon("stat_evidence"))}'
                     f'Evidence logged: {escape(evidence.get(ev, {}).get("title", ev))}</span>')
    for sc in flash.get("new_scenes", []):
        items.append(f'<span class="x-feedback__item x-feedback__item--lead">{img(icon("clue"))}New lead unlocked: {escape(scenes.get(sc, sc))}</span>')
    for cid in flash.get("contradictions", []):
        items.append(f'<span class="x-feedback__item x-feedback__item--lead x-feedback__item--alarm">{img(icon("alert"))}Contradiction: {escape(cid)}</span>')
    body = '<div class="x-feedback__items">' + "".join(items) + "</div>" if items else ""
    return (f'<div class="x-lab-verdict x-lab-verdict--right"><span class="x-lab-verdict__kicker">{img(icon("stat_accuracy"))}Finding confirmed · {title}</span>'
            f'<p>{escape(flash.get("explanation", ""))}</p>{body}</div>')
