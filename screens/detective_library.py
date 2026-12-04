"""
Detective's Library — the classified training archive (Phase 6).

Three views on one screen, driven by engines.library_session.LibraryState:
  * archive shelf (landing): search, topic filter, Master Handbook, four Case Books,
    bookmarks, recently opened, field cards
  * book index: every chapter with read / bookmark marks and progress
  * chapter reading view: index panel, chapter, evidence references (sealed until
    discovered), related concepts, bookmark / read / previous / next

The Library never changes investigation, interaction or lab state, so the
player can step in from any screen and return exactly where they were.
"""

from __future__ import annotations

from html import escape
from typing import TYPE_CHECKING, Any, Dict, List, Optional

import streamlit as st

from components import render_footer
from components.library import (
    book_card_html,
    chapter_html,
    chapter_row_html,
    evidence_refs_html,
    progress_bar_html,
    search_hit_html,
)
from components.navigation import render_top_nav
from components.ui import chips, empty_state, html, screen_header, section_heading
from engines import investigation_session as inv
from engines import library_session as lsess
from engines import navigation as nav

if TYPE_CHECKING:
    from screens import ScreenContext

ALL_TOPICS = "All topics"
ALL_BOOKS = "All books"
RETURN_LABELS = {"investigation": "Investigation", "vault": "Evidence Vault", "lab": "Analysis Lab",
                 "interview": "Interview Room", "briefing": "Mission Briefing", "hq": "Headquarters"}


# ---------------------------------------------------------------------------- callbacks
def _cb(fn, *args) -> None:
    fn(st.session_state, *args)


def _return(target: Dict[str, Any]) -> None:
    lsess.get_state(st.session_state).return_to = dict(target)
    lsess.return_to_game(st.session_state)


def _open_in_vault(case_id: str, evidence_id: str) -> None:
    """Jump to the Vault with this evidence selected (only offered for the active, discovered case)."""
    investigation = inv.get_state(st.session_state, case_id)
    if investigation is None:
        return
    st.session_state[f"vault_sel_{case_id}_{investigation.started_at}"] = evidence_id
    lsess.get_state(st.session_state).return_to = None
    nav.go_to(st.session_state, "vault")


def _clear_search(query_key: str, topic_key: str, book_key: str) -> None:
    st.session_state[query_key] = ""
    st.session_state[topic_key] = ALL_TOPICS
    st.session_state[book_key] = ALL_BOOKS
    lsess.set_search(st.session_state, "", clear_category=True)


# ---------------------------------------------------------------------------- helpers
def _all_discovered(data, state) -> set:
    found = set()
    for case_id in data.cases:
        investigation = inv.get_state(state, case_id)
        if investigation is not None:
            found |= set(investigation.unlocked_evidence)
    return found


def _return_target(state) -> Optional[Dict[str, Any]]:
    lib_state = lsess.get_state(state)
    if lib_state.return_to and lib_state.return_to.get("screen") in RETURN_LABELS:
        return lib_state.return_to
    previous = state.get(nav.STATE_PREVIOUS)
    if previous in RETURN_LABELS and previous != "hq":
        return {"screen": previous, "case_id": state.get(nav.STATE_ACTIVE_CASE)}
    return None


def _render_return_bar(state) -> None:
    target = _return_target(state)
    if not target:
        return
    label = RETURN_LABELS[target["screen"]]
    case = state.get(nav.STATE_ACTIVE_CASE)
    with st.container(key="lib_returnbar"):
        c1, c2 = st.columns([7, 3], vertical_alignment="center")
        with c1:
            html(f'<p class="x-lib-return">Reading from the <b>{escape(label)}</b>'
                 + (f' · case {escape(str(case).replace("case_", ""))}' if case else "")
                 + ' — your investigation is paused exactly where you left it.</p>')
        with c2:
            st.button(f"Return to {label}", key="lib_return", type="primary", icon=":material/undo:",
                      on_click=_return, args=(target,))


def _stats(lib, lib_state) -> str:
    overall = lsess.overall_progress(lib, lib_state)
    cells = [("Chapters read", f"{overall.read}/{overall.total}", "cyan"),
             ("Bookmarks", str(len(lsess.valid_bookmarks(lib, lib_state))), "amber"),
             ("Books", str(len(lib.books)), "blue"), ("Topics", str(len(lib.categories())), "red")]
    return '<div class="x-graph-head x-lib-stats">' + "".join(
        f'<div class="x-graph-head__cell x-graph-head__cell--{tone}"><span class="x-graph-head__value">{escape(v)}</span>'
        f'<span class="x-graph-head__label">{escape(k)}</span></div>' for k, v, tone in cells) + "</div>"


def _chapter_button(data, chapter, key: str, label: Optional[str] = None, primary: bool = False) -> None:
    st.button(label or "Open", key=key, type="primary" if primary else "secondary", icon=":material/menu_book:",
              on_click=_cb, args=(lsess.open_chapter, data, chapter.chapter_id))


# ---------------------------------------------------------------------------- views
def _render_search(ctx, lib, lib_state) -> bool:
    """Search row. Returns True when a search/filter is active (results were drawn)."""
    data, state = ctx.data, ctx.state
    query_key, topic_key, book_key = "lib_query", "lib_topic", "lib_book_filter"
    with st.container(key="lib_search"):
        c1, c2, c3 = st.columns([5, 3, 3])
        with c1:
            query = st.text_input("Search the archive", key=query_key, placeholder="MFA, clock offset, IFSC, phishing…")
        with c2:
            topics = [ALL_TOPICS] + lib.categories()
            topic = st.selectbox("Topic", topics, key=topic_key)
        with c3:
            books = {ALL_BOOKS: None, **{b.title: b.book_id for b in lib.books}}
            book_label = st.selectbox("Book", list(books), key=book_key)
    category = None if topic in (None, ALL_TOPICS) else topic
    book_id = books.get(book_label)
    lsess.set_search(state, query or "", category, clear_category=category is None)
    if not (query or "").strip() and not category and not book_id:
        return False
    hits = lib.search(query or "", category=category, book_id=book_id)
    filters = [f'"{query.strip()}"'] if (query or "").strip() else []
    filters += [category] if category else []
    filters += [book_label] if book_id else []
    html(section_heading("Search results", f"{len(hits)} chapter{'s' if len(hits) != 1 else ''} · " + " · ".join(filters), "nav_library"))
    st.button("Clear search", key="lib_clear", icon=":material/close:", on_click=_clear_search,
              args=(query_key, topic_key, book_key))
    if not hits:
        html(empty_state("Nothing in the archive matches", "Try a shorter word, or a different topic.", "nav_library"))
        return True
    read, marks = set(lib_state.read), set(lib_state.bookmarks)
    for i, hit in enumerate(hits):
        with st.container(key=f"libhit_{hit.chapter.chapter_id}"):
            html(search_hit_html(hit, lib.book(hit.chapter.book_id), hit.chapter.chapter_id in read, hit.chapter.chapter_id in marks))
            _chapter_button(data, hit.chapter, f"lib_hit_{i}_{hit.chapter.chapter_id}", "Read chapter")
    return True


def _render_shelf(ctx, lib, lib_state) -> None:
    data = ctx.data
    master = lib.master()
    if master:
        html(section_heading("Master Handbook", "core training file", "nav_library"))
        with st.container(key="libbook_master"):
            p = lsess.book_progress(lib, lib_state, master)
            html(book_card_html(master, p.read, featured=True))
            b1, b2, _ = st.columns([3, 3, 4])
            with b1:
                st.button("Open handbook", key=f"lib_open_{master.book_id}", type="primary", icon=":material/menu_book:",
                          on_click=_cb, args=(lsess.open_book, data, master.book_id))
            with b2:
                nxt = next((c for c in master.chapters if c.chapter_id not in lib_state.read), None)
                if nxt:
                    _chapter_button(data, nxt, f"lib_next_{master.book_id}", "Start reading" if p.read == 0 else "Continue reading")
    case_books = [b for b in lib.books if b.kind == "case"]
    if case_books:
        html(section_heading("Case Books", f"{len(case_books)} operations", "nav_cases"))
        cols = st.columns(len(case_books), gap="small")
        for col, book in zip(cols, case_books):
            with col:
                with st.container(key=f"libbook_case_{book.book_id}"):
                    p = lsess.book_progress(lib, lib_state, book)
                    html(book_card_html(book, p.read, data.cases.get(book.case_id or "", {})))
                    st.button("Open case book", key=f"lib_open_{book.book_id}", icon=":material/folder_open:",
                              on_click=_cb, args=(lsess.open_book, data, book.book_id))
    left, right = st.columns(2, gap="large")
    with left:
        marks = lsess.valid_bookmarks(lib, lib_state)
        html(section_heading("Bookmarks", f"{len(marks)} saved", "clue"))
        if not marks:
            html('<p class="x-muted x-small">Bookmark a chapter while reading to keep it here.</p>')
        for i, cid in enumerate(reversed(marks)):
            c = lib.chapter(cid)
            with st.container(key=f"libmark_{cid}"):
                html(chapter_row_html(c, len(lib.book(c.book_id).chapters), cid in lib_state.read, True))
                _chapter_button(data, c, f"lib_bm_{i}_{cid}", "Open")
    with right:
        recent = [c for c in reversed(lib_state.history) if lib.chapter(c)][:5]
        html(section_heading("Recently opened", f"{len(recent)} chapter{'s' if len(recent) != 1 else ''}", "stat_time"))
        if not recent:
            html('<p class="x-muted x-small">Chapters you open appear here.</p>')
        for i, cid in enumerate(recent):
            c = lib.chapter(cid)
            with st.container(key=f"librecent_{cid}"):
                html(chapter_row_html(c, len(lib.book(c.book_id).chapters), cid in lib_state.read, cid in lib_state.bookmarks))
                _chapter_button(data, c, f"lib_recent_{i}_{cid}", "Open")
    # Phase 2 field cards, kept as a quick reference.
    handbooks = list(data.handbooks.values())
    for handbook in handbooks:
        html(section_heading("Field Cards", handbook.get("title", "Quick reference"), "stat_cases"))
        cards = "".join(_field_card(i, e) for i, e in enumerate(handbook.get("entries", []), start=1))
        html(f'<div class="x-guide-grid x-lib-fieldcards">{cards}</div>')


def _field_card(index: int, entry: dict) -> str:
    types = [t.replace("_", " ") for t in entry.get("related_evidence_types", [])]
    return (f'<article class="x-guide"><span class="x-guide__index">{index:02d}</span>'
            f'<h3 class="x-guide__topic">{escape(entry.get("topic", ""))}</h3>'
            f'<p class="x-guide__body">{escape(entry.get("body", ""))}</p>'
            f'<div class="x-chip-row">{chips(types, "blue")}</div></article>')


def _render_book(ctx, lib, lib_state, book) -> None:
    data = ctx.data
    case = data.cases.get(book.case_id or "", {})
    with st.container(key="lib_bookhead"):
        st.button("Archive", key="lib_to_shelf", icon=":material/arrow_back:", on_click=_cb, args=(lsess.show_shelf,))
        p = lsess.book_progress(lib, lib_state, book)
        html(book_card_html(book, p.read, case or None, featured=True))
    html(section_heading("Chapter index", f"{len(book.chapters)} chapters · {book.reading_minutes} min", "nav_library"))
    read, marks = set(lib_state.read), set(lib_state.bookmarks)
    for c in book.chapters:
        with st.container(key=f"libidx_{c.chapter_id}"):
            html(chapter_row_html(c, len(book.chapters), c.chapter_id in read, c.chapter_id in marks))
            _chapter_button(data, c, f"lib_ch_{c.chapter_id}", "Read")


def _render_chapter(ctx, lib, lib_state, chapter) -> None:
    data, state = ctx.data, ctx.state
    book = lib.book(chapter.book_id)
    is_read = chapter.chapter_id in lib_state.read
    marked = chapter.chapter_id in lib_state.bookmarks
    prev_c, next_c = lib.neighbours(chapter.chapter_id)
    index_col, body = st.columns([3, 9], gap="large")
    with index_col:
        with st.container(key="lib_index"):
            st.button("Archive", key="lib_to_shelf", icon=":material/arrow_back:", on_click=_cb, args=(lsess.show_shelf,))
            st.button(book.title, key="lib_to_book", icon=":material/menu_book:", on_click=_cb,
                      args=(lsess.open_book, data, book.book_id))
            p = lsess.book_progress(lib, lib_state, book)
            html(progress_bar_html(p.read, p.total))
            for c in book.chapters:
                current = c.chapter_id == chapter.chapter_id
                tag = "cur" if current else ("read" if c.chapter_id in lib_state.read else "unread")
                with st.container(key=f"libnav_{tag}_{c.chapter_id}"):
                    st.button(f"{c.number:02d} · {c.title}", key=f"lib_nav_{c.chapter_id}",
                              type="primary" if current else "secondary", disabled=current,
                              on_click=_cb, args=(lsess.open_chapter, data, c.chapter_id))
    with body:
        with st.container(key="lib_actions"):
            a1, a2, a3 = st.columns([3, 3, 4])
            with a1:
                st.button("Remove bookmark" if marked else "Bookmark", key="lib_bookmark",
                          icon=":material/bookmark_remove:" if marked else ":material/bookmark_add:",
                          on_click=_cb, args=(lsess.toggle_bookmark, data, chapter.chapter_id))
            with a2:
                st.button("Mark as unread" if is_read else "Mark as read", key="lib_read",
                          icon=":material/remove_done:" if is_read else ":material/done_all:",
                          on_click=_cb, args=(lsess.toggle_read, data, chapter.chapter_id))
        refs = lib.evidence_refs(chapter, data.evidence, _all_discovered(data, state))
        with st.container(key=f"lib_reader_{chapter.chapter_id}"):
            html(chapter_html(chapter, book, data.cases, is_read, marked, refs))
        if refs:
            html(section_heading("Related evidence", f"{sum(r.discovered for r in refs)} of {len(refs)} discovered", "stat_evidence"))
            html(evidence_refs_html(refs, data.cases))
            active = state.get(nav.STATE_ACTIVE_CASE)
            for r in refs:
                if r.discovered and r.case_id == active:
                    st.button(f"Inspect {r.title} in the Vault", key=f"lib_vault_{r.evidence_id}", icon=":material/inventory_2:",
                              on_click=_open_in_vault, args=(r.case_id, r.evidence_id))
        related = lib.related(chapter.chapter_id)
        if related:
            html(section_heading("Related concepts", f"{len(related)} chapter{'s' if len(related) != 1 else ''}", "nav_library"))
            with st.container(key="lib_related"):
                cols = st.columns(min(len(related), 4))
                for i, c in enumerate(related):
                    with cols[i % len(cols)]:
                        other = lib.book(c.book_id)
                        html(f'<span class="x-lib-links__kicker x-lib-links__kicker--{"concept" if other.kind == "master" else "case"}">'
                             f'{"RELATED HANDBOOK CHAPTER" if other.kind == "master" else "OPEN CASE REFERENCE"}</span>')
                        st.button(c.title, key=f"lib_rel_{c.chapter_id}", icon=":material/link:",
                                  on_click=_cb, args=(lsess.open_chapter, data, c.chapter_id))
        with st.container(key="lib_pager"):
            p1, p2, p3 = st.columns(3)
            with p1:
                if prev_c:
                    st.button(f"← {prev_c.title}", key="lib_prev", on_click=_cb, args=(lsess.open_chapter, data, prev_c.chapter_id))
            with p2:
                if next_c:
                    st.button("Mark read & next", key="lib_read_next", type="primary", icon=":material/done:",
                              on_click=_cb, args=(lsess.read_and_next, data, chapter.chapter_id))
                else:
                    st.button("End of book · back to index", key="lib_book_end", icon=":material/list:",
                              on_click=_cb, args=(lsess.open_book, data, book.book_id))
            with p3:
                if next_c:
                    st.button(f"{next_c.title} →", key="lib_next", on_click=_cb, args=(lsess.open_chapter, data, next_c.chapter_id))


# ---------------------------------------------------------------------------- screen
def render(ctx: "ScreenContext") -> None:
    render_top_nav("handbook")
    data, state = ctx.data, ctx.state
    lib = lsess.library_for(data)
    lib_state = lsess.get_state(state)
    total = len(lib.chapters())
    html(screen_header("Classified Archive // Training Division", "Detective's Library",
                       f"{len(lib.books)} books · {total} chapters · Master Handbook and Case Books for every operation."))
    flash = lsess.pop_flash(state)
    if flash:
        html(f'<div class="x-notice x-notice--amber">{escape(flash.get("message", ""))}</div>')
    _render_return_bar(state)
    if not lib.books:
        html(empty_state("Archive empty", "No library books were found in data/library/.", "nav_library"))
        render_footer()
        return
    html(_stats(lib, lib_state))
    chapter = lib.chapter(lib_state.chapter_id)
    book = lib.book(lib_state.book_id)
    if chapter:
        _render_chapter(ctx, lib, lib_state, chapter)
    elif book:
        _render_book(ctx, lib, lib_state, book)
    else:
        if not _render_search(ctx, lib, lib_state):
            _render_shelf(ctx, lib, lib_state)
    render_footer()
