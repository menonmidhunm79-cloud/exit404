"""
Detective's Library — books, chapters, search, cross-references and validation.

Content lives in data/library/*.json (one file per book; format in
data/library/README.md). This module turns it into an indexed, read-only
Library:

  * books in a stable order (Master Handbook first, then case books by case number)
  * chapter lookup, previous / next navigation, related chapters
  * keyword search with category / book filters and a text snippet
  * reverse indexes from game objects to chapters, so the Vault, examination
    findings, Analysis Lab challenges, datasets and scenes can link to the
    right chapter ("LEARN THE CONCEPT", "OPEN CASE REFERENCE")
  * evidence references resolved against an investigation, so undiscovered
    evidence is only ever shown as a sealed reference

No Streamlit import.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

CATEGORIES: Tuple[str, ...] = (
    "Foundations", "Identity & Access", "Networks", "Logs & Time", "Digital Forensics", "Social Engineering",
    "Financial Crime", "Data Analysis", "Systems & Infrastructure", "Response & Method",
)
LINK_KINDS: Tuple[str, ...] = ("evidence", "findings", "challenges", "datasets", "scenes")
BOOK_KINDS: Tuple[str, ...] = ("master", "case")
SECTION_FIELDS = ("heading",)
DIAGRAM_KINDS = ("flow", "compare", "layers")
REQUIRED_CHAPTER_FIELDS: Dict[str, type] = {
    "chapter_id": str, "title": str, "category": str, "intro": str, "sections": list, "terms": list,
    "examples": list, "detective_notes": list, "applications": list,
}
REQUIRED_BOOK_FIELDS: Dict[str, type] = {
    "schema_version": str, "book_id": str, "kind": str, "title": str, "subtitle": str, "description": str,
    "file_code": str, "classification": str, "chapters": list,
}
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_]*$")


# ============================================================================ model
@dataclass(frozen=True)
class Chapter:
    chapter_id: str
    book_id: str
    number: int
    title: str
    category: str
    intro: str
    reading_minutes: int
    sections: Tuple[Mapping[str, Any], ...]
    diagram: Optional[Mapping[str, Any]]
    terms: Tuple[Mapping[str, str], ...]
    examples: Tuple[Mapping[str, str], ...]
    detective_notes: Tuple[str, ...]
    applications: Tuple[Mapping[str, str], ...]
    related_chapters: Tuple[str, ...]
    links: Mapping[str, Tuple[str, ...]]
    tags: Tuple[str, ...]

    @classmethod
    def from_dict(cls, d: Mapping[str, Any], book_id: str, number: int) -> "Chapter":
        links = {k: tuple(str(v) for v in (d.get("links") or {}).get(k, [])) for k in LINK_KINDS}
        return cls(
            chapter_id=str(d.get("chapter_id", "")), book_id=book_id, number=number, title=str(d.get("title", "")),
            category=str(d.get("category", "")), intro=str(d.get("intro", "")),
            reading_minutes=int(d.get("reading_minutes", 0) or 0) or estimate_minutes(d),
            sections=tuple(d.get("sections", [])), diagram=d.get("diagram"), terms=tuple(d.get("terms", [])),
            examples=tuple(d.get("examples", [])), detective_notes=tuple(str(n) for n in d.get("detective_notes", [])),
            applications=tuple(d.get("applications", [])), related_chapters=tuple(d.get("related_chapters", [])),
            links=links, tags=tuple(str(t) for t in d.get("tags", [])),
        )

    def text_fields(self) -> Iterable[Tuple[str, str]]:
        """(field, text) pairs used for search, most important first."""
        yield "title", self.title
        yield "tags", " ".join(self.tags)
        for t in self.terms:
            yield "term", f"{t.get('term', '')} {t.get('definition', '')}"
        yield "intro", self.intro
        for s in self.sections:
            yield "section", " ".join([str(s.get("heading", "")), str(s.get("body", ""))] + [str(p) for p in s.get("points", [])])
        for e in self.examples:
            yield "example", f"{e.get('title', '')} {e.get('body', '')}"
        for n in self.detective_notes:
            yield "note", n
        for a in self.applications:
            yield "application", str(a.get("text", ""))


@dataclass(frozen=True)
class Book:
    book_id: str
    kind: str
    case_id: Optional[str]
    title: str
    subtitle: str
    description: str
    file_code: str
    classification: str
    chapters: Tuple[Chapter, ...]

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "Book":
        book_id = str(d.get("book_id", ""))
        chapters = tuple(Chapter.from_dict(c, book_id, i) for i, c in enumerate(d.get("chapters", []), start=1))
        return cls(book_id=book_id, kind=str(d.get("kind", "")), case_id=d.get("case_id"), title=str(d.get("title", "")),
                   subtitle=str(d.get("subtitle", "")), description=str(d.get("description", "")),
                   file_code=str(d.get("file_code", "")), classification=str(d.get("classification", "")), chapters=chapters)

    @property
    def reading_minutes(self) -> int:
        return sum(c.reading_minutes for c in self.chapters)


@dataclass(frozen=True)
class SearchHit:
    chapter: Chapter
    score: int
    field: str
    snippet: str


@dataclass(frozen=True)
class EvidenceRef:
    evidence_id: str
    case_id: str
    discovered: bool
    title: str          # "" when sealed: undiscovered evidence is never named


def estimate_minutes(raw: Mapping[str, Any]) -> int:
    words = len(re.findall(r"\w+", str(raw)))
    return max(1, round(words / 200))


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


# ============================================================================ the library
class Library:
    def __init__(self, books: Sequence[Book], case_numbers: Optional[Mapping[str, str]] = None):
        numbers = dict(case_numbers or {})
        self.books: Tuple[Book, ...] = tuple(sorted(
            books, key=lambda b: (b.kind != "master", numbers.get(b.case_id or "", b.case_id or ""), b.book_id)))
        self._books = {b.book_id: b for b in self.books}
        self._chapters: Dict[str, Chapter] = {}
        for b in self.books:
            for c in b.chapters:
                self._chapters.setdefault(c.chapter_id, c)
        self._index: Dict[Tuple[str, str], List[str]] = {}
        for c in self.chapters():
            for kind, ids in c.links.items():
                for ref in ids:
                    self._index.setdefault((kind, ref), []).append(c.chapter_id)

    @classmethod
    def from_raw(cls, raw_books: Mapping[str, Mapping[str, Any]], cases: Optional[Mapping[str, Mapping[str, Any]]] = None) -> "Library":
        numbers = {cid: str(c.get("case_number", cid)) for cid, c in (cases or {}).items()}
        return cls([Book.from_dict(b) for b in raw_books.values()], numbers)

    # --- lookup --------------------------------------------------------------------------
    def book(self, book_id: Optional[str]) -> Optional[Book]:
        return self._books.get(book_id or "")

    def chapter(self, chapter_id: Optional[str]) -> Optional[Chapter]:
        return self._chapters.get(chapter_id or "")

    def book_of(self, chapter_id: str) -> Optional[Book]:
        c = self.chapter(chapter_id)
        return self.book(c.book_id) if c else None

    def chapters(self, book_id: Optional[str] = None) -> List[Chapter]:
        books = [self.book(book_id)] if book_id else list(self.books)
        return [c for b in books if b for c in b.chapters]

    def master(self) -> Optional[Book]:
        return next((b for b in self.books if b.kind == "master"), None)

    def case_book(self, case_id: Optional[str]) -> Optional[Book]:
        return next((b for b in self.books if b.kind == "case" and b.case_id == case_id), None)

    def categories(self) -> List[str]:
        present = {c.category for c in self.chapters()}
        return [c for c in CATEGORIES if c in present]

    # --- navigation --------------------------------------------------------------------------
    def neighbours(self, chapter_id: str) -> Tuple[Optional[Chapter], Optional[Chapter]]:
        book = self.book_of(chapter_id)
        if not book:
            return None, None
        ids = [c.chapter_id for c in book.chapters]
        i = ids.index(chapter_id)
        return (book.chapters[i - 1] if i > 0 else None, book.chapters[i + 1] if i + 1 < len(ids) else None)

    def related(self, chapter_id: str) -> List[Chapter]:
        c = self.chapter(chapter_id)
        return [self._chapters[r] for r in (c.related_chapters if c else ()) if r in self._chapters]

    # --- cross references ------------------------------------------------------------------------
    def chapters_for(self, kind: str, ref_id: str) -> List[Chapter]:
        """Chapters that reference a game object (kind: evidence, findings, challenges, datasets, scenes)."""
        return [self._chapters[c] for c in self._index.get((kind, ref_id), [])]

    def references_for(self, kind: str, ref_id: str) -> Dict[str, List[Chapter]]:
        """Split into concept chapters (Master Handbook) and case references (case books)."""
        out: Dict[str, List[Chapter]] = {"concept": [], "case": []}
        for c in self.chapters_for(kind, ref_id):
            book = self.book(c.book_id)
            out["concept" if book and book.kind == "master" else "case"].append(c)
        return out

    def learning_targets(self, refs: Iterable[Tuple[str, str]], case_id: Optional[str] = None,
                         limit: int = 4) -> List[Tuple[str, Chapter]]:
        """
        Chapters to offer for a set of game objects, as [("case" | "concept", chapter)]:
        this case's Case Book references first (at most half the slots), then Master
        Handbook concepts; no duplicates. Case chapters of other cases are never offered.
        """
        concept: List[Chapter] = []
        case_refs: List[Chapter] = []
        for kind, ref_id in refs:
            found = self.references_for(kind, ref_id)
            concept += [c for c in found["concept"] if c not in concept]
            for c in found["case"]:
                book = self.book(c.book_id)
                if c not in case_refs and (case_id is None or (book is not None and book.case_id == case_id)):
                    case_refs.append(c)
        out = [("case", c) for c in case_refs[:max(1, limit // 2)]]
        out += [("concept", c) for c in concept[:max(0, limit - len(out))]]
        return out[:limit]

    def evidence_refs(self, chapter: Chapter, evidence: Mapping[str, Mapping[str, Any]],
                      discovered: Iterable[str]) -> List[EvidenceRef]:
        """Evidence a chapter refers to; titles only for evidence the player has discovered."""
        found = set(discovered)
        refs = []
        for ev_id in chapter.links.get("evidence", ()):
            ev = evidence.get(ev_id, {})
            ok = ev_id in found
            refs.append(EvidenceRef(ev_id, str(ev.get("_case_id", "")), ok, str(ev.get("title", "")) if ok else ""))
        return refs

    # --- search --------------------------------------------------------------------------------
    FIELD_WEIGHT = {"title": 12, "tags": 8, "term": 6, "intro": 4, "section": 3, "example": 2, "note": 2, "application": 2}

    def search(self, query: str, category: Optional[str] = None, book_id: Optional[str] = None,
               limit: int = 40) -> List[SearchHit]:
        """All words must appear in the chapter (any field). Deterministic ranking: score, then book order."""
        words = [w for w in re.findall(r"[\w.:/-]+", _norm(query or "")) if w]
        order = {c.chapter_id: i for i, c in enumerate(self.chapters())}
        hits = []
        for c in self.chapters(book_id):
            if category and c.category != category:
                continue
            fields = [(f, t) for f, t in c.text_fields()]
            blob = _norm(" ".join(t for _, t in fields))
            if words and not all(w in blob for w in words):
                continue
            score, best_field, snippet = 0, "", ""
            for f, t in fields:
                low = _norm(t)
                n = sum(low.count(w) for w in words)
                if n:
                    gained = n * self.FIELD_WEIGHT.get(f, 1)
                    score += gained
                    if not snippet:
                        best_field, snippet = f, make_snippet(t, words)
            if not words:
                best_field, snippet = "intro", make_snippet(c.intro, [])
            hits.append(SearchHit(c, score, best_field, snippet))
        hits.sort(key=lambda h: (-h.score, order[h.chapter.chapter_id]))
        return hits[:limit]


def make_snippet(text: str, words: Sequence[str], width: int = 160) -> str:
    plain = re.sub(r"\s+", " ", str(text)).strip()
    if not words:
        return plain[:width] + ("…" if len(plain) > width else "")
    low = plain.lower()
    pos = min([low.find(w) for w in words if low.find(w) >= 0] or [0])
    start = max(0, pos - width // 3)
    piece = plain[start:start + width]
    return ("…" if start else "") + piece + ("…" if start + width < len(plain) else "")


# ============================================================================ validation
def validate_library(raw_books: Mapping[str, Mapping[str, Any]], *, cases: Mapping[str, Mapping[str, Any]],
                     evidence: Mapping[str, Mapping[str, Any]], findings: Mapping[str, str],
                     challenges: Mapping[str, str], datasets: Iterable[str], scenes: Iterable[str]) -> Tuple[List[str], List[str]]:
    """
    findings / challenges: id -> case_id.  datasets / scenes: "case_id:id" strings.
    Returns (errors, warnings).
    """
    errors: List[str] = []
    warnings: List[str] = []
    datasets, scenes = set(datasets), set(scenes)
    seen_chapters: Dict[str, str] = {}
    case_books: Dict[str, str] = {}
    masters = 0
    all_related: List[Tuple[str, str, str]] = []
    for book_id, raw in raw_books.items():
        where = f"library book '{book_id}'"
        for key, typ in REQUIRED_BOOK_FIELDS.items():
            if not isinstance(raw.get(key), typ) or (typ is str and not raw.get(key).strip()) or (typ is list and not raw.get(key)):
                errors.append(f"{where}: missing or empty '{key}'")
        kind = raw.get("kind")
        if kind not in BOOK_KINDS:
            errors.append(f"{where}: kind must be one of {BOOK_KINDS}")
        if kind == "master":
            masters += 1
        if kind == "case":
            case_id = raw.get("case_id")
            if case_id not in cases:
                errors.append(f"{where}: unknown case '{case_id}'")
            elif case_id in case_books:
                errors.append(f"{where}: case '{case_id}' already has book '{case_books[case_id]}'")
            else:
                case_books[case_id] = book_id
        book_case = raw.get("case_id") if kind == "case" else None
        for i, ch in enumerate(raw.get("chapters") or [], start=1):
            cid = ch.get("chapter_id") if isinstance(ch, Mapping) else None
            cw = f"{where} › chapter {i} ('{cid}')"
            if not isinstance(ch, Mapping):
                errors.append(f"{cw}: not an object")
                continue
            for key, typ in REQUIRED_CHAPTER_FIELDS.items():
                value = ch.get(key)
                if not isinstance(value, typ) or (typ is str and not value.strip()) or (typ is list and not value):
                    errors.append(f"{cw}: missing or empty '{key}'")
            if cid:
                if not ID_PATTERN.match(cid):
                    errors.append(f"{cw}: chapter_id must be lowercase letters, digits and '_'")
                if cid in seen_chapters:
                    errors.append(f"{cw}: duplicate chapter_id (also in '{seen_chapters[cid]}')")
                seen_chapters[cid] = book_id
            if ch.get("category") not in CATEGORIES:
                errors.append(f"{cw}: unknown category '{ch.get('category')}'")
            for j, s in enumerate(ch.get("sections") or []):
                if not isinstance(s, Mapping) or not str(s.get("heading", "")).strip() or not (s.get("body") or s.get("points")):
                    errors.append(f"{cw} › section {j + 1}: needs a heading and a body or points")
            for t in ch.get("terms") or []:
                if not isinstance(t, Mapping) or not t.get("term") or not t.get("definition"):
                    errors.append(f"{cw}: every term needs 'term' and 'definition'")
            for e in ch.get("examples") or []:
                if not isinstance(e, Mapping) or not e.get("title") or not e.get("body"):
                    errors.append(f"{cw}: every example needs 'title' and 'body'")
            for a in ch.get("applications") or []:
                if not isinstance(a, Mapping) or not a.get("text"):
                    errors.append(f"{cw}: every application needs 'text'")
                elif a.get("case_id") is not None and a.get("case_id") not in cases:
                    errors.append(f"{cw}: application refers to unknown case '{a.get('case_id')}'")
                elif book_case and a.get("case_id") not in (None, book_case):
                    errors.append(f"{cw}: application for '{a.get('case_id')}' inside the {book_case} case book")
            diagram = ch.get("diagram")
            if diagram is not None:
                if not isinstance(diagram, Mapping) or diagram.get("kind") not in DIAGRAM_KINDS:
                    errors.append(f"{cw}: diagram kind must be one of {DIAGRAM_KINDS}")
                elif diagram["kind"] in ("flow", "layers") and len(diagram.get("steps") or []) < 2:
                    errors.append(f"{cw}: {diagram['kind']} diagram needs at least two steps")
                elif diagram["kind"] == "compare" and not (diagram.get("left") and diagram.get("right")):
                    errors.append(f"{cw}: compare diagram needs 'left' and 'right'")
            for r in ch.get("related_chapters") or []:
                all_related.append((cw, str(cid), r))
            links = ch.get("links") or {}
            unknown_kinds = set(links) - set(LINK_KINDS)
            if unknown_kinds:
                errors.append(f"{cw}: unknown link kind(s) {sorted(unknown_kinds)}")
            for ev in links.get("evidence", []):
                if ev not in evidence:
                    errors.append(f"{cw}: unknown evidence '{ev}'")
                elif book_case and evidence[ev].get("_case_id") != book_case:
                    errors.append(f"{cw}: evidence '{ev}' belongs to another case")
            for f in links.get("findings", []):
                if f not in findings:
                    errors.append(f"{cw}: unknown finding '{f}'")
                elif book_case and findings[f] != book_case:
                    errors.append(f"{cw}: finding '{f}' belongs to another case")
            for c in links.get("challenges", []):
                if c not in challenges:
                    errors.append(f"{cw}: unknown Analysis Lab challenge '{c}'")
                elif book_case and challenges[c] != book_case:
                    errors.append(f"{cw}: challenge '{c}' belongs to another case")
            for kind_name, valid in (("datasets", datasets), ("scenes", scenes)):
                for ref in links.get(kind_name, []):
                    if ref not in valid:
                        errors.append(f"{cw}: unknown {kind_name[:-1]} '{ref}' (use 'case_id:id')")
                    elif book_case and not ref.startswith(book_case + ":"):
                        errors.append(f"{cw}: {kind_name[:-1]} '{ref}' belongs to another case")
            if not any(links.get(k) for k in LINK_KINDS) and kind == "case":
                warnings.append(f"{cw}: case chapter links to no evidence, dataset, challenge or scene")
    for cw, cid, r in all_related:
        if r not in seen_chapters:
            errors.append(f"{cw}: related chapter '{r}' does not exist")
        elif r == cid:
            errors.append(f"{cw}: chapter lists itself as related")
    if raw_books and masters != 1:
        errors.append(f"library: expected exactly one master handbook, found {masters}")
    for case_id in cases:
        if raw_books and case_id not in case_books:
            warnings.append(f"library: case '{case_id}' has no case book")
    return errors, warnings
