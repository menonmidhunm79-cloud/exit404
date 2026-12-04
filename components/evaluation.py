"""
Case Evaluation Report — HTML builders (pure functions of an EvaluationResult).

Every number shown comes from engines.scoring_engine; nothing is computed here.
"""

from __future__ import annotations

from html import escape
from typing import Iterable, Sequence

from components.assets import icon
from components.ui import chip, img
from engines.scoring_engine import GRADES, EvaluationResult, CategoryScore

GRADE_TONE = {"S": "cyan", "A": "cyan", "B": "blue", "C": "amber", "D": "amber", "F": "red"}
CLASS_TONE = {"solved_strong": "cyan", "solved_consequences": "amber", "solved_weak": "amber",
              "wrong_accusation": "red", "cold_case": "red", "preliminary": "blue"}
STATUS_MARK = {"done": ("✓", "done"), "partial": ("◐", "partial"), "missed": ("✕", "missed"),
               "mistake": ("!", "mistake"), "info": ("i", "info")}


def _fmt(n: float) -> str:
    return f"{n:g}" if isinstance(n, float) else str(n)


def report_header_html(r: EvaluationResult) -> str:
    tone = GRADE_TONE.get(r.grade, "blue")
    acc = r.accuracy_percent
    acc_text = f"{acc}%" if acc is not None else "—"
    acc_sub = f"{r.accuracy_correct}/{r.accuracy_total} conclusions" if r.accuracy_total else "no conclusions submitted"
    accused = ""
    if r.accused_id:
        verdict = "correct" if r.accusation_correct else "incorrect"
        accused = (f'<div class="x-eval-fact"><span>Accusation</span><b class="x-eval-fact--{verdict}">{escape(r.accused_name)} · '
                   f'{verdict}</b></div>')
    elif r.outcome_class == "cold_case":
        accused = '<div class="x-eval-fact"><span>Accusation</span><b class="x-eval-fact--incorrect">nobody named</b></div>'
    suff = ""
    if r.evidence_sufficient is not None:
        suff = (f'<div class="x-eval-fact"><span>Evidence</span><b class="x-eval-fact--{"correct" if r.evidence_sufficient else "incorrect"}">'
                f'{"sufficient" if r.evidence_sufficient else "insufficient"}</b></div>')
    impact = {"prevented": ("prevented", "correct"), "not_prevented": ("not prevented", "incorrect")}.get(r.impact)
    impact_html = (f'<div class="x-eval-fact"><span>Damage</span><b class="x-eval-fact--{impact[1]}">{impact[0]}</b></div>'
                   if impact else "")
    cap = (f'<p class="x-eval-cap">{img(icon("lock"))}Score alone would earn <b>{r.raw_grade}</b> · this outcome caps the grade at '
           f'<b>{r.ceiling}</b></p>') if r.capped else ""
    pct = max(0, min(100, r.percent))
    return f"""
    <section class="x-eval-head x-eval-head--{tone}">
      <div class="x-eval-head__stamp" aria-hidden="true">Case closed</div>
      <div class="x-eval-head__file">
        <p class="x-eyebrow">Case Evaluation Report // Case {escape(r.case_number)}</p>
        <h2 class="x-eval-head__case">{escape(r.case_title)}</h2>
        <div class="x-chip-row">{chip(r.outcome_label, CLASS_TONE.get(r.outcome_class, "blue"))}{chip("Ending: " + r.ending_title, "muted")}</div>
        <div class="x-eval-facts">{accused}{suff}{impact_html}</div>
        {cap}
      </div>
      <div class="x-eval-grade x-eval-grade--{tone}">
        <span class="x-eval-grade__letter">{escape(r.grade)}</span>
        <span class="x-eval-grade__label">{escape(r.grade_label)}</span>
      </div>
      <div class="x-eval-score">
        <span class="x-eval-score__value">{r.final_score:,}<small> / {r.max_score:,}</small></span>
        <span class="x-eval-score__label">Final score · {r.percent}%</span>
        <div class="x-eval-score__bar"><span style="width:{pct}%"></span></div>
        <div class="x-eval-acc"><span class="x-eval-acc__value">{acc_text}</span>
          <span class="x-eval-acc__label">Investigation accuracy · {escape(acc_sub)}</span></div>
      </div>
    </section>"""


def reasoning_html(r: EvaluationResult) -> str:
    items = "".join(f"<li>{escape(x)}</li>" for x in r.reasoning)
    return f'<div class="x-eval-why"><span class="x-eval-label">Why you received this result</span><ol>{items}</ol></div>'


def explanation_html(r: EvaluationResult) -> str:
    if not r.explanation:
        return ""
    return (f'<div class="x-eval-explain"><span class="x-eval-label">Final case explanation · declassified</span>'
            f'<p>{escape(r.explanation)}</p></div>')


def _item_html(i) -> str:
    mark, cls = STATUS_MARK.get(i.status, ("·", "info"))
    pts = "" if i.possible == 0 and i.status == "info" else f'<span class="x-eval-item__pts">{_fmt(round(i.earned, 2))}/{_fmt(i.possible)}</span>'
    detail = f'<span class="x-eval-item__detail">{escape(i.detail)}</span>' if i.detail else ""
    return (f'<li class="x-eval-item x-eval-item--{cls}"><span class="x-eval-item__mark">{mark}</span>'
            f'<span class="x-eval-item__text"><b>{escape(i.label)}</b>{detail}</span>{pts}</li>')


def category_html(c: CategoryScore) -> str:
    if not c.applicable:
        return (f'<details class="x-eval-cat x-eval-cat--na"><summary><span class="x-eval-cat__name">{escape(c.label)}</span>'
                f'<span class="x-eval-cat__na">not applicable · weight shared out</span></summary>'
                f'<p class="x-eval-cat__sum">{escape(c.summary or "Nothing to assess in this case file.")}</p></details>')
    tone = "cyan" if c.score >= 0.8 else ("blue" if c.score >= 0.55 else ("amber" if c.score >= 0.3 else "red"))
    items = "".join(_item_html(i) for i in c.items)
    return (f'<details class="x-eval-cat x-eval-cat--{tone}"><summary>'
            f'<span class="x-eval-cat__name">{escape(c.label)}</span>'
            f'<span class="x-eval-cat__bar"><span style="width:{c.percent}%"></span></span>'
            f'<span class="x-eval-cat__pct">{c.percent}%</span>'
            f'<span class="x-eval-cat__w">weight {_fmt(round(c.effective_weight, 1))}%</span></summary>'
            f'<p class="x-eval-cat__sum">{escape(c.summary)}</p><ul class="x-eval-items">{items}</ul></details>')


def breakdown_html(r: EvaluationResult) -> str:
    cats = "".join(category_html(c) for c in r.categories)
    pen = "".join(f'<li><span>{escape(p.label)}</span><b>{int(p.earned):,}</b></li>' for p in r.penalties)
    arithmetic = (f'<div class="x-eval-math"><div><span>Weighted performance</span><b>{r.base_points:,}</b></div>'
                  + (f'<ul>{pen}</ul>' if pen else "")
                  + f'<div class="x-eval-math__total"><span>Final score</span><b>{r.final_score:,} / {r.max_score:,}</b></div>'
                  f'<p class="x-eval-math__note">Grades: {" · ".join(f"{g} {lbl}" for g, lbl in GRADES)}. '
                  f'Thresholds S ≥ 90%, A ≥ 80%, B ≥ 70%, C ≥ 55%, D ≥ 40%; the outcome can cap the grade.</p></div>')
    return f'<div class="x-eval-breakdown">{cats}</div>{arithmetic}'


def _list(title: str, tone: str, rows: Sequence[str], empty: str, icon_name: str) -> str:
    body = "".join(f"<li>{escape(x)}</li>" for x in rows) if rows else f'<li class="x-eval-list__empty">{escape(empty)}</li>'
    return (f'<div class="x-eval-list x-eval-list--{tone}"><div class="x-eval-list__head">{img(icon(icon_name))}'
            f'<span>{escape(title)}</span><b>{len(rows)}</b></div><ul>{body}</ul></div>')


def findings_html(r: EvaluationResult) -> str:
    return ('<div class="x-eval-lists">'
            + _list("Important discoveries", "cyan", r.discoveries, "No critical discoveries were made.", "clue")
            + _list("Missed critical evidence", "amber", r.missed_critical, "Every critical item was collected.", "stat_evidence")
            + _list("Investigation mistakes", "red", r.mistakes, "No mistakes recorded.", "alert")
            + "</div>")


def objectives_html(r: EvaluationResult) -> str:
    cat = r.category("objectives")
    if not cat or not cat.items:
        return '<p class="x-muted x-small">This case file defines no objectives.</p>'
    rows = []
    for i in cat.items:
        state = {"done": "done", "missed": "open", "info": "na"}.get(i.status, "open")
        label = {"done": "Completed", "open": "Not completed", "na": "Not scored"}[state]
        rows.append(f'<li class="x-eval-obj x-eval-obj--{state}"><span class="x-eval-obj__state">{label}</span>'
                    f'<span>{escape(i.label)}</span>' + (f'<small>{escape(i.detail)}</small>' if state == "na" else "") + "</li>")
    return '<ul class="x-eval-objs">' + "".join(rows) + "</ul>"
