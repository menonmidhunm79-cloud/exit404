"""
Navigation engine — screen routing on top of any mutable mapping.

Works on st.session_state in the app and on a plain dict in tests, so it
has no Streamlit import. Only session-level state is kept; nothing is
persisted (persistence arrives with the database phase).
"""

from __future__ import annotations

from typing import Any, MutableMapping, Optional

import config

STATE_SCREEN = "screen"
STATE_PREVIOUS = "previous_screen"
STATE_SELECTED_CASE = "selected_case_id"
STATE_ACTIVE_CASE = "active_case_id"
STATE_TRANSITION = "transition_id"

MAX_HISTORY = 20
STATE_HISTORY = "screen_history"


class NavigationError(ValueError):
    """Raised when navigating to an unknown screen."""


def init_state(state: MutableMapping[str, Any], active_case_id: Optional[str] = None) -> None:
    """Populate navigation keys once per session (idempotent)."""
    state.setdefault(STATE_SCREEN, config.DEFAULT_SCREEN)
    state.setdefault(STATE_PREVIOUS, None)
    state.setdefault(STATE_HISTORY, [])
    state.setdefault(STATE_SELECTED_CASE, config.DEFAULT_CASE_ID)
    state.setdefault(STATE_ACTIVE_CASE, active_case_id)
    state.setdefault(STATE_TRANSITION, 0)


def current_screen(state: MutableMapping[str, Any]) -> str:
    screen = state.get(STATE_SCREEN, config.DEFAULT_SCREEN)
    return screen if screen in config.SCREENS else config.DEFAULT_SCREEN


def go_to(state: MutableMapping[str, Any], screen: str, case_id: Optional[str] = None) -> None:
    """Switch screen. Optionally select a case (used by the briefing screen)."""
    if screen not in config.SCREENS:
        raise NavigationError(f"Unknown screen '{screen}'")
    previous = current_screen(state)
    if previous != screen:
        history = list(state.get(STATE_HISTORY, []))
        history.append(previous)
        state[STATE_HISTORY] = history[-MAX_HISTORY:]
        state[STATE_PREVIOUS] = previous
    if case_id is not None:
        state[STATE_SELECTED_CASE] = case_id
    state[STATE_SCREEN] = screen
    # Bumped on every navigation so the UI can replay entry animations.
    state[STATE_TRANSITION] = int(state.get(STATE_TRANSITION, 0)) + 1


def go_back(state: MutableMapping[str, Any]) -> None:
    history = list(state.get(STATE_HISTORY, []))
    target = history.pop() if history else config.DEFAULT_SCREEN
    state[STATE_HISTORY] = history
    state[STATE_PREVIOUS] = current_screen(state)
    state[STATE_SCREEN] = target
    state[STATE_TRANSITION] = int(state.get(STATE_TRANSITION, 0)) + 1


def accept_case(state: MutableMapping[str, Any], case_id: str) -> None:
    """Mark a case as the session's active investigation and open HQ."""
    state[STATE_ACTIVE_CASE] = case_id
    state[STATE_SELECTED_CASE] = case_id
    go_to(state, "hq")


def can_continue(state: MutableMapping[str, Any]) -> bool:
    return bool(state.get(STATE_ACTIVE_CASE))


def continue_investigation(state: MutableMapping[str, Any]) -> None:
    if can_continue(state):
        go_to(state, "hq")


def enter_investigation(state: MutableMapping[str, Any], case_id: str) -> None:
    """Make the case active (if it isn't already) and open the investigation console."""
    state[STATE_ACTIVE_CASE] = case_id
    go_to(state, "investigation", case_id)
