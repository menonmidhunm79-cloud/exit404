"""
Game screens, routed by session state (see engines/navigation.py).

Screens live here rather than in pages/ because Streamlit turns every file
in pages/ into a sidebar page; EXIT 404 uses its own in-game navigation.
Every screen module exposes render(ctx: ScreenContext) -> None.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict

from engines import GameData, ValidationReport


@dataclass
class ScreenContext:
    data: GameData
    report: ValidationReport
    css_result: Any
    state: Any  # st.session_state


from screens import (  # noqa: E402
    briefing, case_library, detective_library, headquarters, investigation, main_menu, profile,
)
from screens import intro as intro_screen  # noqa: E402
from screens import interview, lab, vault  # noqa: E402

SCREEN_RENDERERS: Dict[str, Callable[[ScreenContext], None]] = {
    "menu": main_menu.render,
    "hq": headquarters.render,
    "library": case_library.render,
    "handbook": detective_library.render,
    "profile": profile.render,
    "briefing": briefing.render,
    "investigation": investigation.render,
    "intro": intro_screen.render,
    "vault": vault.render,
    "interview": interview.render,
    "lab": lab.render,
}

__all__ = ["ScreenContext", "SCREEN_RENDERERS"]
