"""
Detective's Library components.

HTML builders (pure functions of the Library data and the reader's state)
plus `render_learning_links`, the small "LEARN THE CONCEPT / OPEN CASE
REFERENCE" strip that other screens use to open the right chapter.
"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import streamlit as st

from components.assets import icon
from components.ui import chip, html, img
from engines import library_session as lsess
from engines.library import Book, Chapter, EvidenceRef, Library, SearchHit

CATEGORY_TONE = {
    "Foundations": "blue", "Identity & Access": "cyan", "Networks": "blue", "Logs & Time": "amber",
    "Digital Forensics": "cyan", "Social Engineering": "red", "Financial Crime": "amber", "Data Analysis": "cyan",
    "Systems & Infrastructure": "red", "Response & Method": "muted",
}
LINK_LABELS = {"concept": "LEARN THE CONCEPT", "case": "OPEN CASE REFERENCE", "related": "RELATED HANDBOOK CHAPTER"}


def _cat(category: str) -> str:
    return chip(category, CATEGORY_TONE.get(category, "blue"))


def progress_bar_html(read: int, total: int, label: str = "read") -> str:
    pct = round(read * 100 / total) if total else 0
    return (f'<div class="x-lib-progress" role="progressbar" aria-valuenow="{pct}" aria-valuemin="0" aria-valuemax="100">'
            f'<div class="x-lib-progress__bar"><span style="width:{pct}%"></span></div>'
            f'<span class="x-lib-progress__text">{read}/{total} {escape(label)} · {pct}%</span></div>')


# ---------------------------------------------------------------------------- shelf
def book_card_html(book: Book, read: int, case: Optional[Mapping[str, Any]] = None, featured: bool = False) -> str:
    kind = "Master Handbook" if book.kind == "master" else f"Case {escape(str((case or {}).get('case_number', '')))}"
    codename = escape(str((case or {}).get("codename", ""))) if case else "ALL OPERATIONS"
    status = (case or {}).get("status")
    stamp = '<span class="x-lib-stamp x-lib-stamp--locked">Case classified</span>' if status == "locked" else ""
    cats = []
    for c in book.chapters:
        if c.category not in cats:
            cats.append(c.category)
    return (f'<article class="x-lib-book{" x-lib-book--featured" if featured else ""} x-lib-book--{book.kind}">'
            f'<div class="x-lib-book__band"><span>{escape(book.classification)}</span><span>{escape(book.file_code)}</span></div>'
            f'<div class="x-lib-book__body"><span class="x-lib-book__kind">{kind} · {codename}</span>{stamp}'
            f'<h3 class="x-lib-book__title">{escape(book.title)}</h3>'
            f'<p class="x-lib-book__sub">{escape(book.subtitle)}</p>'
            + (f'<p class="x-lib-book__desc">{escape(book.description)}</p>' if featured else "")
            + f'<div class="x-lib-book__meta"><span>{len(book.chapters)} chapters</span><span>{book.reading_minutes} min</span>'
            f'<span>{len(cats)} topics</span></div>'
            + (f'<div class="x-chip-row x-lib-book__cats">{"".join(_cat(c) for c in cats[:6])}</div>' if featured else "")
            + progress_bar_html(read, len(book.chapters)) + "</div></article>")


def chapter_row_html(chapter: Chapter, total: int, is_read: bool, bookmarked: bool, current: bool = False) -> str:
    marks = ('<span class="x-lib-mark x-lib-mark--read" title="Read">READ</span>' if is_read else "") + \
            ('<span class="x-lib-mark x-lib-mark--bm" title="Bookmarked">SAVED</span>' if bookmarked else "")
    return (f'<div class="x-lib-row{" x-lib-row--current" if current else ""}{" x-lib-row--read" if is_read else ""}">'
            f'<span class="x-lib-row__num">{chapter.number:02d}<small>/{total:02d}</small></span>'
            f'<div class="x-lib-row__main"><span class="x-lib-row__title">{escape(chapter.title)}</span>'
            f'<span class="x-lib-row__meta">{_cat(chapter.category)}<span class="x-lib-row__min">{chapter.reading_minutes} min</span></span></div>'
            f'<span class="x-lib-row__marks">{marks}</span></div>')


def search_hit_html(hit: SearchHit, book: Book, is_read: bool, bookmarked: bool) -> str:
    where = {"title": "title", "tags": "keywords", "term": "terminology", "intro": "introduction", "section": "text",
             "example": "example", "note": "detective notes", "application": "applications"}.get(hit.field, hit.field)
    return (f'<div class="x-lib-hit"><div class="x-lib-hit__top"><span class="x-lib-hit__book">{escape(book.file_code)} · '
            f'{escape(book.title)}</span>{_cat(hit.chapter.category)}'
            + ('<span class="x-lib-mark x-lib-mark--read">READ</span>' if is_read else "")
            + ('<span class="x-lib-mark x-lib-mark--bm">SAVED</span>' if bookmarked else "")
            + f'</div><span class="x-lib-hit__title">{escape(hit.chapter.title)}</span>'
            f'<p class="x-lib-hit__snip"><span class="x-lib-hit__where">match in {escape(where)}</span>{escape(hit.snippet)}</p></div>')


# ---------------------------------------------------------------------------- reading view
def _diagram_html(d: Mapping[str, Any]) -> str:
    title = f'<figcaption class="x-lib-dia__title">{escape(str(d.get("title", "")))}</figcaption>'
    kind = d.get("kind")
    if kind == "compare":
        def side(s, tone):
            return (f'<div class="x-lib-dia__side x-lib-dia__side--{tone}"><b>{escape(str(s.get("title", "")))}</b><ul>'
                    + "".join(f"<li>{escape(str(p))}</li>" for p in s.get("points", [])) + "</ul></div>")
        body = f'<div class="x-lib-dia__compare">{side(d["left"], "a")}<span class="x-lib-dia__vs">VS</span>{side(d["right"], "b")}</div>'
    elif kind == "layers":
        body = '<ol class="x-lib-dia__layers">' + "".join(
            f'<li style="--i:{i}"><b>{escape(str(s.get("label", "")))}</b><span>{escape(str(s.get("detail", "")))}</span></li>'
            for i, s in enumerate(d.get("steps", []))) + "</ol>"
    else:
        body = '<ol class="x-lib-dia__flow">' + "".join(
            f'<li><span class="x-lib-dia__n">{i:02d}</span><b>{escape(str(s.get("label", "")))}</b>'
            f'<span>{escape(str(s.get("detail", "")))}</span></li>' for i, s in enumerate(d.get("steps", []), start=1)) + "</ol>"
    return f'<figure class="x-lib-dia x-lib-dia--{escape(str(kind))}">{title}{body}</figure>'


def chapter_html(chapter: Chapter, book: Book, cases: Mapping[str, Mapping[str, Any]], is_read: bool,
                 bookmarked: bool, evidence_refs: Sequence[EvidenceRef]) -> str:
    total = len(book.chapters)
    status = ('<span class="x-lib-mark x-lib-mark--read">READ</span>' if is_read else '<span class="x-lib-mark">UNREAD</span>') + \
             ('<span class="x-lib-mark x-lib-mark--bm">BOOKMARKED</span>' if bookmarked else "")
    parts = [
        f'<article class="x-lib-chapter"><header class="x-lib-chapter__head">'
        f'<div class="x-lib-chapter__band"><span>{escape(book.classification)}</span>'
        f'<span>{escape(book.file_code)} / CH-{chapter.number:02d}</span></div>'
        f'<span class="x-lib-chapter__kicker">{escape(book.title)} · Chapter {chapter.number} of {total}</span>'
        f'<h2 class="x-lib-chapter__title">{escape(chapter.title)}</h2>'
        f'<div class="x-lib-chapter__meta">{_cat(chapter.category)}<span>{chapter.reading_minutes} min read</span>'
        f'<span>{len(chapter.terms)} terms</span><span>{len(evidence_refs)} evidence ref{"s" if len(evidence_refs) != 1 else ""}</span>'
        f'{status}</div></header>',
        f'<p class="x-lib-chapter__intro">{escape(chapter.intro)}</p>',
    ]
    for s in chapter.sections:
        points = "".join(f"<li>{escape(str(p))}</li>" for p in s.get("points", []))
        parts.append(f'<section class="x-lib-sec"><h3>{escape(str(s.get("heading", "")))}</h3>'
                     + (f'<p>{escape(str(s["body"]))}</p>' if s.get("body") else "")
                     + (f"<ul>{points}</ul>" if points else "") + "</section>")
        if s is chapter.sections[0] and chapter.diagram:
            parts.append(_diagram_html(chapter.diagram))
    if chapter.terms:
        parts.append('<section class="x-lib-terms"><h3>Key terminology</h3><dl>' + "".join(
            f'<div><dt>{escape(str(t.get("term", "")))}</dt><dd>{escape(str(t.get("definition", "")))}</dd></div>'
            for t in chapter.terms) + "</dl></section>")
    for e in chapter.examples:
        parts.append(f'<aside class="x-lib-example"><span class="x-lib-label">Field example</span>'
                     f'<b>{escape(str(e.get("title", "")))}</b><p>{escape(str(e.get("body", "")))}</p></aside>')
    if chapter.detective_notes:
        parts.append('<aside class="x-lib-notes"><span class="x-lib-label">Detective\'s notes</span><ul>'
                     + "".join(f"<li>{escape(n)}</li>" for n in chapter.detective_notes) + "</ul></aside>")
    if chapter.applications:
        rows = []
        for a in chapter.applications:
            case = cases.get(a.get("case_id") or "", {})
            tag = f'Case {escape(str(case.get("case_number", "")))}' if case else "All cases"
            rows.append(f'<li><span class="x-lib-app__case">{tag}</span><span>{escape(str(a.get("text", "")))}</span></li>')
        parts.append('<section class="x-lib-apps"><h3>In the investigation</h3><ul>' + "".join(rows) + "</ul></section>")
    parts.append("</article>")
    return "".join(parts)


def evidence_code(evidence_id: str) -> str:
    """ev_001_auth_log -> EV-001 (the Vault's short code)."""
    parts = evidence_id.split("_")
    return f"EV-{parts[1]}" if len(parts) > 1 and parts[1].isdigit() else evidence_id


def evidence_refs_html(refs: Sequence[EvidenceRef], cases: Mapping[str, Mapping[str, Any]]) -> str:
    if not refs:
        return ""
    items = []
    for r in refs:
        case = cases.get(r.case_id, {})
        num = escape(str(case.get("case_number", "")))
        if r.discovered:
            items.append(f'<li class="x-lib-ev x-lib-ev--open">{img(icon("stat_evidence"))}<span class="x-lib-ev__id">'
                         f'{escape(evidence_code(r.evidence_id))}</span>'
                         f'<span class="x-lib-ev__title">{escape(r.title)}</span><span class="x-lib-ev__case">Case {num}</span></li>')
        else:
            items.append(f'<li class="x-lib-ev x-lib-ev--sealed">{img(icon("lock"))}<span class="x-lib-ev__id">EV-???</span>'
                         f'<span class="x-lib-ev__title">Sealed evidence reference</span><span class="x-lib-ev__case">Case {num}</span></li>')
    return '<ul class="x-lib-evlist">' + "".join(items) + "</ul>"


# ---------------------------------------------------------------------------- contextual links (other screens)
def _open(data, chapter_id: str, from_screen: str) -> None:
    lsess.open_library(st.session_state, data, chapter_id=chapter_id, from_screen=from_screen)


def _open_book(data, book_id: str, from_screen: str) -> None:
    lsess.open_library(st.session_state, data, book_id=book_id, from_screen=from_screen)


def render_case_book_button(data, case_id: str, *, key: str, from_screen: str) -> bool:
    """'OPEN CASE REFERENCE' button for a case's book index. Returns False when the case has no book."""
    book = lsess.library_for(data).case_book(case_id)
    if not book:
        return False
    with st.container(key=f"liblinks_{key}"):
        html(f'<span class="x-lib-links__kicker x-lib-links__kicker--case">{LINK_LABELS["case"]}</span>')
        st.button(book.title, key=f"libbook_{key}_{book.book_id}", icon=":material/folder_open:",
                  on_click=_open_book, args=(data, book.book_id, from_screen))
    return True


def render_learning_links(data, refs: Iterable[Tuple[str, str]], *, key: str, from_screen: str,
                          case_id: Optional[str] = None, title: str = "Learn the concept", limit: int = 4,
                          compact: bool = False) -> int:
    """Draw library links for game objects. Returns how many links were drawn (0 draws nothing)."""
    lib = lsess.library_for(data)
    targets = lib.learning_targets(list(refs), case_id, limit)
    if not targets:
        return 0
    read = set(lsess.get_state(st.session_state).read)
    with st.container(key=f"liblinks_{key}"):
        if not compact:
            html(f'<div class="x-lib-links__head">{img(icon("nav_library"))}<span>{escape(title)}</span>'
                 f'<span class="x-lib-links__src">Detective\'s Library</span></div>')
        for i, (kind, chapter) in enumerate(targets):
            label = LINK_LABELS[kind]
            book = lib.book(chapter.book_id)
            html(f'<span class="x-lib-links__kicker x-lib-links__kicker--{kind}">{label}'
                 f'{" · READ" if chapter.chapter_id in read else ""}</span>')
            st.button(f"{chapter.title}", key=f"liblink_{key}_{i}_{chapter.chapter_id}",
                      icon=":material/menu_book:" if kind == "concept" else ":material/folder_open:",
                      help=f"{book.title if book else ''} · {chapter.category} · {chapter.reading_minutes} min",
                      on_click=_open, args=(data, chapter.chapter_id, from_screen))
    return len(targets)
