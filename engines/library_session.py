"""
Library session state — reading position, bookmarks, read chapters, return path.

Everything lives in st.session_state["library"] (a plain dict, serialisable),
so each browser session has its own bookmarks and progress and nothing is
shared between players. Investigation, interaction and lab state are never
touched: leaving for the Library and coming back resumes exactly where the
player was.

Every function is safe as a Streamlit button callback: unknown ids become a
flash message instead of an exception.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Mapping, MutableMapping, Optional

from engines import navigation as nav
from engines.data_loader import GameData
from engines.library import Book, Library

KEY = "library"
KEY_FLASH = "library_flash"
RETURN_SCREENS = ("investigation", "vault", "lab", "interview", "briefing", "hq")
_CACHE: Dict[int, Library] = {}


@dataclass
class LibraryState:
    book_id: Optional[str] = None          # open book (index view) or None for the landing page
    chapter_id: Optional[str] = None       # open chapter (reading view)
    query: str = ""
    category: Optional[str] = None
    bookmarks: List[str] = field(default_factory=list)      # chapter ids, in the order they were added
    read: List[str] = field(default_factory=list)           # chapter ids marked as read
    history: List[str] = field(default_factory=list)        # recently opened chapters, newest last
    return_to: Optional[Dict[str, Any]] = None              # {"screen", "case_id", "label"} when opened from the game

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Optional[Mapping[str, Any]]) -> "LibraryState":
        d = dict(d or {})
        return cls(book_id=d.get("book_id"), chapter_id=d.get("chapter_id"), query=str(d.get("query", "") or ""),
                   category=d.get("category"), bookmarks=list(d.get("bookmarks", [])), read=list(d.get("read", [])),
                   history=list(d.get("history", [])), return_to=d.get("return_to"))


def library_for(data: GameData) -> Library:
    key = id(data)
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = Library.from_raw(data.library, data.cases)
    return _CACHE[key]


def get_state(session: MutableMapping[str, Any]) -> LibraryState:
    raw = session.get(KEY)
    state = raw if isinstance(raw, LibraryState) else LibraryState.from_dict(raw if isinstance(raw, Mapping) else None)
    session[KEY] = state
    return state


def _flash(session, message: str) -> None:
    session[KEY_FLASH] = {"kind": "error", "message": message}


def pop_flash(session: MutableMapping[str, Any]) -> Optional[Dict[str, Any]]:
    return session.pop(KEY_FLASH, None)


# ---------------------------------------------------------------------------- navigation
def open_library(session: MutableMapping[str, Any], data: GameData, chapter_id: Optional[str] = None,
                 book_id: Optional[str] = None, from_screen: Optional[str] = None) -> bool:
    """
    Go to the Library screen. With chapter_id/book_id it opens that chapter/book;
    with from_screen (an in-game screen) a "Return to …" path is remembered.
    """
    lib = library_for(data)
    state = get_state(session)
    if chapter_id is not None and lib.chapter(chapter_id) is None:
        _flash(session, f"Library chapter '{chapter_id}' is not in the archive.")
        return False
    if book_id is not None and lib.book(book_id) is None:
        _flash(session, f"Library book '{book_id}' is not in the archive.")
        return False
    if from_screen in RETURN_SCREENS:
        state.return_to = {"screen": from_screen, "case_id": session.get(nav.STATE_ACTIVE_CASE)}
    elif from_screen is not None:
        state.return_to = None
    if chapter_id:
        _open(state, lib, chapter_id)
    elif book_id:
        state.book_id, state.chapter_id = book_id, None
    nav.go_to(session, "handbook")
    return True


def _open(state: LibraryState, lib: Library, chapter_id: str) -> None:
    state.chapter_id = chapter_id
    state.book_id = lib.chapter(chapter_id).book_id
    state.history = [c for c in state.history if c != chapter_id][-9:] + [chapter_id]


def open_chapter(session: MutableMapping[str, Any], data: GameData, chapter_id: str) -> bool:
    lib = library_for(data)
    if lib.chapter(chapter_id) is None:
        _flash(session, f"Library chapter '{chapter_id}' is not in the archive.")
        return False
    _open(get_state(session), lib, chapter_id)
    return True


def open_book(session: MutableMapping[str, Any], data: GameData, book_id: str) -> bool:
    if library_for(data).book(book_id) is None:
        _flash(session, f"Library book '{book_id}' is not in the archive.")
        return False
    state = get_state(session)
    state.book_id, state.chapter_id = book_id, None
    return True


def show_shelf(session: MutableMapping[str, Any]) -> None:
    state = get_state(session)
    state.book_id = state.chapter_id = None


def close_chapter(session: MutableMapping[str, Any]) -> None:
    get_state(session).chapter_id = None


def return_to_game(session: MutableMapping[str, Any]) -> None:
    """Back to the screen the Library was opened from (investigation state is untouched)."""
    state = get_state(session)
    target = state.return_to or {}
    screen = target.get("screen") if target.get("screen") in RETURN_SCREENS else "hq"
    case_id = target.get("case_id")
    state.return_to = None
    nav.go_to(session, screen, case_id if screen in ("briefing",) else None)


def set_search(session: MutableMapping[str, Any], query: Optional[str] = None, category: Optional[str] = None,
               clear_category: bool = False) -> None:
    state = get_state(session)
    if query is not None:
        state.query = str(query)[:120]
    if category is not None or clear_category:
        state.category = category


# ---------------------------------------------------------------------------- bookmarks & progress
def toggle_bookmark(session: MutableMapping[str, Any], data: GameData, chapter_id: str) -> Optional[bool]:
    if library_for(data).chapter(chapter_id) is None:
        _flash(session, f"Cannot bookmark unknown chapter '{chapter_id}'.")
        return None
    state = get_state(session)
    if chapter_id in state.bookmarks:
        state.bookmarks.remove(chapter_id)
        return False
    state.bookmarks.append(chapter_id)
    return True


def set_read(session: MutableMapping[str, Any], data: GameData, chapter_id: str, read: bool = True) -> Optional[bool]:
    if library_for(data).chapter(chapter_id) is None:
        _flash(session, f"Cannot mark unknown chapter '{chapter_id}'.")
        return None
    state = get_state(session)
    if read and chapter_id not in state.read:
        state.read.append(chapter_id)
    if not read and chapter_id in state.read:
        state.read.remove(chapter_id)
    return read


def toggle_read(session: MutableMapping[str, Any], data: GameData, chapter_id: str) -> Optional[bool]:
    return set_read(session, data, chapter_id, chapter_id not in get_state(session).read)


def read_and_next(session: MutableMapping[str, Any], data: GameData, chapter_id: str) -> bool:
    """Mark the chapter read and open the next one in the same book (stays put on the last chapter)."""
    if set_read(session, data, chapter_id, True) is None:
        return False
    _, nxt = library_for(data).neighbours(chapter_id)
    if nxt:
        _open(get_state(session), library_for(data), nxt.chapter_id)
    return True


@dataclass(frozen=True)
class Progress:
    read: int
    total: int

    @property
    def percent(self) -> int:
        return round(self.read * 100 / self.total) if self.total else 0


def book_progress(lib: Library, state: LibraryState, book: Book) -> Progress:
    ids = {c.chapter_id for c in book.chapters}
    return Progress(len(ids & set(state.read)), len(ids))


def overall_progress(lib: Library, state: LibraryState) -> Progress:
    ids = {c.chapter_id for c in lib.chapters()}
    return Progress(len(ids & set(state.read)), len(ids))


def valid_bookmarks(lib: Library, state: LibraryState) -> List[str]:
    """Bookmarks that still exist in the archive (content may change between versions)."""
    return [c for c in state.bookmarks if lib.chapter(c)]
