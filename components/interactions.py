"""
Phase 4 UI components: contacts, Interview Room, Evidence Vault, case notes.

HTML builders only: they read engine output (profiles, transcripts, vault
entries, evidence views) and never change state. Buttons live in screens.
"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, Iterable, List, Optional

from components.assets import icon, img, portrait
from components.ui import chip
from engines.evidence_network import short_evidence_id
from engines.evidence_vault import STATUS_LABELS

RELATION_VARIANT = {"Trusted": "cyan", "Cooperative": "cyan", "Neutral": "blue", "Guarded": "amber", "Hostile": "red"}
KIND_LABEL = {"question": ("Question", "blue"), "follow_up": ("Follow-up", "cyan"),
              "evidence": ("Evidence", "amber"), "confront": ("Confront", "red")}
SEVERITY_VARIANT = {"minor": "amber", "major": "red", "critical": "red"}
IMPORTANCE_VARIANT = {"critical": "red", "high": "amber", "medium": "blue", "low": "muted"}
STATUS_VARIANT = {"unexamined": "muted", "in_progress": "amber", "complete": "cyan"}


def _text(value: Any) -> str:
    return escape(str(value)).replace("\n", "<br/>")


def highlight(text: str, tokens: Iterable[str]) -> str:
    """Escape text, then wrap highlighted tokens in <mark>."""
    out = escape(str(text))
    for token in sorted(set(tokens), key=len, reverse=True):
        t = escape(token)
        if t and t in out:
            out = out.replace(t, f'<mark class="x-hl">{t}</mark>')
    return out.replace("\n", "<br/>")


def trust_meter_html(trust: int, label: str = "Trust") -> str:
    band = "high" if trust >= 60 else ("mid" if trust >= 40 else "low")
    return (f'<div class="x-trust x-trust--{band}"><span class="x-trust__label">{escape(label)}</span>'
            f'<span class="x-trust__track"><span class="x-trust__fill" style="width:{int(trust)}%"></span></span>'
            f'<span class="x-trust__value">{int(trust)}</span></div>')


# --- contacts -------------------------------------------------------------------------------
def contact_card_html(p: Dict[str, Any]) -> str:
    state = "is-closed" if p["closed"] else ("is-available" if p["available"] else "is-unavailable")
    sub = (f'<span class="x-contact__hint">{escape(p["unavailable_hint"])}</span>' if not p["available"] else
           f'<span class="x-contact__status">{escape(p["status"])}</span>')
    reaction = f'<span class="x-contact__reaction">{escape(p["reaction"])}</span>' if p["reaction"] and p["available"] else ""
    flags = ""
    if p["contradictions"]:
        flags = f'<span class="x-contact__flag">{len(p["contradictions"])} contradiction{"s" if len(p["contradictions"]) != 1 else ""}</span>'
    return (f'<div class="x-contact {state}" style="--accent:{escape(p["accent_color"])}">'
            f'<div class="x-contact__face">{img(portrait(p["portrait_asset"]))}</div>'
            f'<div class="x-contact__info"><span class="x-contact__name">{escape(p["name"])}</span>{sub}'
            f'{trust_meter_html(p["trust"]) if p["available"] else ""}'
            f'<div class="x-contact__meta">{chip(p["relationship"], RELATION_VARIANT.get(p["relationship"], "")) if p["available"] else ""}'
            f'{reaction}{flags}</div></div></div>')


# --- interview room ----------------------------------------------------------------------------
def interview_header_html(p: Dict[str, Any], greeting: str, case_label: str) -> str:
    facts = "".join(f'<li class="x-fact-item">{escape(f["text"])}</li>' for f in p["facts"])
    hidden = (f'<li class="x-fact-item is-hidden">{p["hidden_facts"]} more detail{"s" if p["hidden_facts"] != 1 else ""} '
              f'still unknown — keep investigating</li>') if p["hidden_facts"] else ""
    reaction = (f'<span class="x-interview__reaction">{img(icon("stat_streak"))}Reaction: {escape(p["reaction"])}</span>'
                if p["reaction"] else "")
    quote = f'<p class="x-interview__greeting">“{escape(greeting)}”</p>' if greeting else ""
    return f"""
    <section class="x-interview" style="--accent:{escape(p["accent_color"])}">
      <div class="x-interview__portrait">{img(portrait(p["portrait_asset"]))}<span class="x-interview__rec">● REC</span></div>
      <div class="x-interview__info">
        <p class="x-eyebrow">Interview Room // {escape(case_label)}</p>
        <h1 class="x-interview__name">{escape(p["name"])}</h1>
        <p class="x-interview__title">{escape(p["title"])}</p>
        <div class="x-chip-row">{chip(p["status"], "red" if "suspect" in p["status"].lower() else "blue")}
          {chip(p["relationship"], RELATION_VARIANT.get(p["relationship"], ""))}</div>
        {trust_meter_html(p["trust"])}
        {reaction}
        {quote}
        <ul class="x-facts-list">{facts}{hidden}</ul>
      </div>
    </section>
    """


def transcript_html(entries: List[Dict[str, Any]], p: Dict[str, Any], latest_seq: Optional[int]) -> str:
    if not entries:
        return '<p class="x-muted x-small">No questions asked yet. Choose a line of questioning.</p>'
    rows = []
    for e in entries:
        latest = " is-latest" if e["seq"] == latest_seq else ""
        lines = "".join(f'<p class="x-tline__text">{escape(l)}</p>' for l in e["lines"])
        delta = e.get("trust_delta", 0)
        badge = (f'<span class="x-tline__delta x-tline__delta--{"up" if delta > 0 else "down"}">'
                 f'{"+" if delta > 0 else ""}{delta} trust</span>') if delta else ""
        who = escape(p["name"]) + (" · " + escape(e["reaction"]) if e.get("reaction") else "")
        rows.append(
            f'<div class="x-tline x-tline--you{latest}"><span class="x-tline__who">You</span>'
            f'<p class="x-tline__text">{escape(e["prompt"])}</p></div>'
            f'<div class="x-tline x-tline--them{latest}" style="--accent:{escape(p["accent_color"])}">'
            f'<div class="x-tline__face">{img(portrait(p["portrait_asset"]))}</div><div class="x-tline__body">'
            f'<span class="x-tline__who">{who}</span>'
            f'{lines}{badge}</div></div>')
    return f'<div class="x-transcript">{"".join(rows)}</div>'


def topic_caption_html(kind: str, available: bool, reason: str) -> str:
    label, variant = KIND_LABEL.get(kind, ("Question", "blue"))
    lock = (f'<span class="x-choice__lock">{img(icon("lock"), "x-choice__lock-icon")}{escape(reason)}</span>'
            if not available and reason else "")
    return (f'<div class="x-topic"><span class="x-decision__tag x-decision__tag--{variant if available else "muted"}">'
            f'{escape(label)}</span>{lock}</div>')


def interaction_feedback_html(flash: Optional[Dict[str, Any]], data, contradictions: Dict[str, Dict[str, Any]],
                              statements: Dict[str, Dict[str, Any]], scenes: Dict[str, str]) -> str:
    if not flash:
        return ""
    if flash.get("kind") == "error":
        return f'<div class="x-notice x-notice--amber">Not processed — {escape(flash.get("message", ""))}</div>'
    items = []
    delta = flash.get("trust_delta", 0)
    if delta:
        items.append(f'<span class="x-feedback__item x-feedback__item--{"evidence" if delta > 0 else "lead"}">'
                     f'{img(icon("nav_profile"))}Trust {"+" if delta > 0 else ""}{delta}</span>')
    for sid in flash.get("statements", []):
        text = statements.get(sid, {}).get("text", sid)
        items.append(f'<span class="x-feedback__item x-feedback__item--objective">{img(icon("stat_cases"))}Statement recorded: {escape(text)}</span>')
    for cid in flash.get("contradictions", []):
        items.append(f'<span class="x-feedback__item x-feedback__item--lead x-feedback__item--alarm">{img(icon("alert"))}'
                     f'Contradiction: {escape(contradictions.get(cid, {}).get("title", cid))}</span>')
    for ev in flash.get("new_evidence", []):
        items.append(f'<span class="x-feedback__item x-feedback__item--evidence">{img(icon("stat_evidence"))}'
                     f'Evidence logged: {escape(data.evidence.get(ev, {}).get("title", ev))}</span>')
    for sc in flash.get("new_scenes", []):
        items.append(f'<span class="x-feedback__item x-feedback__item--lead">{img(icon("clue"))}'
                     f'New lead unlocked: {escape(scenes.get(sc, sc))}</span>')
    head = "Finding logged" if flash.get("action") == "examination" else "Response logged"
    body = "".join(items) or '<span class="x-feedback__item x-feedback__item--none">Noted. Nothing new from that.</span>'
    return (f'<div class="x-feedback"><div class="x-feedback__head"><span class="x-feedback__kicker">{head}</span>'
            f'<span class="x-feedback__label">{escape(flash.get("prompt", ""))}</span></div>'
            f'<div class="x-feedback__items">{body}</div></div>')


def statements_html(statements: List[Dict[str, Any]], names: Dict[str, str], show_who: bool = False) -> str:
    if not statements:
        return '<p class="x-muted x-small">No statements recorded yet.</p>'
    rows = []
    for s in statements:
        who = ('<span class="x-statement__who">' + escape(names.get(s.get("character_id"), "")) + "</span>") if show_who else ""
        tag = '<span class="x-statement__tag">Key</span>' if s.get("important") else ""
        cls = "x-statement is-important" if s.get("important") else "x-statement"
        rows.append(f'<li class="{cls}">{who}<span class="x-statement__text">{escape(s["text"])}</span>{tag}</li>')
    rows = "".join(rows)
    return f'<ul class="x-statements">{rows}</ul>'


def contradictions_html(items: List[Dict[str, Any]], names: Dict[str, str], evidence: Dict[str, Dict[str, Any]]) -> str:
    if not items:
        return '<p class="x-muted x-small">No contradictions detected yet.</p>'
    rows = []
    for c in items:
        ev = c.get("evidence_id")
        rows.append(
            f'<li class="x-contra x-contra--{escape(c.get("severity") or "minor")}"><div class="x-contra__top">'
            f'{chip((c.get("severity") or "minor").title(), SEVERITY_VARIANT.get(c.get("severity"), "amber"))}'
            f'<span class="x-contra__who">{escape(names.get(c.get("character_id"), ""))}</span></div>'
            f'<p class="x-contra__title">{escape(c.get("title", ""))}</p>'
            f'<p class="x-contra__desc">{escape(c.get("description", ""))}</p>'
            f'<span class="x-contra__ev x-mono">{escape(short_evidence_id(ev))} · {escape(evidence.get(ev, {}).get("title", ""))}</span></li>')
    return f'<ul class="x-contras">{"".join(rows)}</ul>'


def relationships_html(relationships: List[Dict[str, Any]], names: Dict[str, str]) -> str:
    if not relationships:
        return '<p class="x-muted x-small">No known relationships yet.</p>'
    rows = "".join(f'<li class="x-rel"><span class="x-rel__a">{escape(names.get(r["from"], r["from"]))}</span>'
                   f'<span class="x-rel__arrow">→</span><span class="x-rel__b">{escape(names.get(r["to"], r["to"]))}</span>'
                   f'<span class="x-rel__label">{escape(r.get("label", ""))}</span></li>' for r in relationships)
    return f'<ul class="x-rels">{rows}</ul>'


# --- evidence vault ---------------------------------------------------------------------------------
def vault_row_html(e: Dict[str, Any], selected: bool) -> str:
    progress = (f'{e["findings_done"]}/{e["findings_total"]} findings' if e["findings_total"] else "No inspection points")
    return (f'<div class="x-vrow{" is-selected" if selected else ""} x-vrow--{escape(e["importance"])}">'
            f'<div class="x-vrow__top"><span class="x-vrow__id">{escape(e["short_id"])}</span>'
            f'{chip(e["importance"].title(), IMPORTANCE_VARIANT.get(e["importance"], "blue"))}'
            f'{chip(STATUS_LABELS[e["status"]], STATUS_VARIANT[e["status"]])}</div>'
            f'<p class="x-vrow__title">{escape(e["title"])}</p>'
            f'<div class="x-vrow__meta"><span>{escape(e["category"])}</span><span>{escape(progress)}</span>'
            f'<span class="x-timestamp">Step {int(e["discovered_step"]):02d} · {escape(e["discovered_via"])}</span></div></div>')


def sealed_rows_html(count: int) -> str:
    return "".join('<div class="x-vrow is-sealed"><div class="x-vrow__top"><span class="x-vrow__id">EV-???</span>'
                   f'{chip("Sealed", "muted")}</div><p class="x-vrow__title">Not yet discovered</p></div>' for _ in range(count))


def vault_stats_html(entries: List[Dict[str, Any]], sealed: int, contradictions: int) -> str:
    total = len(entries) + sealed
    examined = sum(1 for e in entries if e["status"] == "complete")
    findings = sum(e["findings_done"] for e in entries)
    critical = sum(1 for e in entries if e["importance"] == "critical")
    cells = [("Discovered", f"{len(entries)}/{total}", "cyan"), ("Fully examined", examined, "blue"),
             ("Findings", findings, "amber"), ("Critical items", critical, "red"), ("Contradictions", contradictions, "red")]
    return '<div class="x-graph-head">' + "".join(
        f'<div class="x-graph-head__cell x-graph-head__cell--{v}"><span class="x-graph-head__value">{escape(str(n))}</span>'
        f'<span class="x-graph-head__label">{escape(k)}</span></div>' for k, n, v in cells) + "</div>"


def evidence_header_html(e: Dict[str, Any], ev: Dict[str, Any]) -> str:
    meta = [("Evidence ID", f'<span class="x-mono">{escape(e["evidence_id"])}</span>'), ("Category", escape(e["category"])),
            ("Source", escape(e["source"])), ("Collected (case time)", f'<span class="x-timestamp">{escape(e["collected_at"] or "—")}</span>'),
            ("Discovered", f'Step {int(e["discovered_step"]):02d} · {escape(e["discovered_via"])}'),
            ("Status", escape(STATUS_LABELS[e["status"]])), ("Importance", escape(e["importance"].title())),
            ("Linked persons", escape(", ".join(e["persons"]) or "—")),
            ("Integrity", f'<span class="x-evdetail__hash">{escape(ev.get("integrity_hash", ""))}</span>')]
    rows = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in meta)
    return (f'<div class="x-evdetail x-vault-detail"><div class="x-evdetail__top"><span class="x-evdetail__id">{escape(e["short_id"])}</span>'
            f'<div class="x-chip-row">{chip(e["importance"].title(), IMPORTANCE_VARIANT.get(e["importance"], "blue"))}'
            f'{chip(STATUS_LABELS[e["status"]], STATUS_VARIANT[e["status"]])}</div></div>'
            f'<h3 class="x-evdetail__title">{escape(e["title"])}</h3>'
            f'<p class="x-evdetail__summary">{escape(e["summary"])}</p>'
            f'<p class="x-vault-relevance"><b>Relevance</b> {escape(e["relevance"])}</p>'
            f'<dl class="x-evdetail__meta">{rows}</dl></div>')


def evidence_view_html(view: Dict[str, Any]) -> str:
    """Render an evidence view (email / log / table / chat / record) with highlights."""
    hl = view.get("highlights", [])
    kind = view.get("kind")
    if kind == "email":
        headers = "".join(f'<div class="x-email__h"><span class="x-email__k">{escape(k)}</span>'
                          f'<span class="x-email__v x-mono">{highlight(v, hl)}</span></div>' for k, v in view.get("headers", []))
        body = f'<div class="x-email__body">{highlight(view.get("body", ""), hl)}</div>'
        return f'<div class="x-view x-view--email"><div class="x-email__headers">{headers}</div>{body}</div>'
    if kind in ("log", "table"):
        cols = "".join(f"<th>{escape(c)}</th>" for c in view.get("columns", []))
        body = []
        for row in view.get("rows", []):
            hit = any(t in str(cell) for cell in row for t in hl)
            body.append(f'<tr class="{"is-hit" if hit else ""}">' + "".join(f"<td>{highlight(cell, hl)}</td>" for cell in row) + "</tr>")
        caption = f'<p class="x-view__caption">{escape(view.get("caption", ""))}</p>' if view.get("caption") else ""
        return (f'<div class="x-view x-view--table">{caption}<div class="x-table-scroll"><table class="x-table">'
                f'<thead><tr>{cols}</tr></thead><tbody>{"".join(body)}</tbody></table></div></div>')
    if kind == "chat":
        msgs = []
        for time, who, text in view.get("messages", []):
            hit = any(t in f"{time} {who} {text}" for t in hl)
            msgs.append(f'<div class="x-chat__msg{" is-hit" if hit else ""}"><span class="x-chat__time x-mono">{highlight(time, hl)}</span>'
                        f'<span class="x-chat__who">{highlight(who, hl)}</span><span class="x-chat__text">{highlight(text, hl)}</span></div>')
        return f'<div class="x-view x-view--chat"><p class="x-view__caption">{escape(view.get("channel", ""))}</p>{"".join(msgs)}</div>'
    fields = "".join(f'<dt>{escape(k)}</dt><dd class="x-mono">{highlight(v, hl)}</dd>' for k, v in view.get("fields", []))
    return f'<div class="x-view x-view--record"><dl class="x-record-kv">{fields}</dl></div>'


def finding_html(text: str, significance: str, action: str) -> str:
    return (f'<li class="x-finding x-finding--{escape(significance)}">{img(icon("clue"))}'
            f'<div><span class="x-finding__action">{escape(action)}</span><p class="x-finding__text">{escape(text)}</p></div></li>')
