"""
Intro sequence state — plays automatically once per browser session.

"Seen" is remembered two ways:
  * in session state, for the current Streamlit session;
  * as the URL query parameter ?intro=seen, so reloading the page in the
    same tab does not replay it. A fresh tab/visit without the parameter
    plays it again.
Replay is always available from the Main Menu.

Pure Python: `params` is any mapping (st.query_params in the app).
"""

from __future__ import annotations

from typing import Any, MutableMapping

from engines import navigation as nav

STATE_SEEN = "intro_seen"
STATE_REPLAY = "intro_replay"
STATE_JUST_FINISHED = "intro_just_finished"
QUERY_KEY = "intro"
QUERY_SEEN = "seen"
SCREEN = "intro"


def should_autoplay(state: MutableMapping[str, Any], params: MutableMapping[str, Any]) -> bool:
    return not state.get(STATE_SEEN) and params.get(QUERY_KEY) != QUERY_SEEN


def init_session(state: MutableMapping[str, Any], params: MutableMapping[str, Any]) -> None:
    """Call before navigation.init_state on every run; only acts on a session's first run."""
    if nav.STATE_SCREEN in state:
        return
    if should_autoplay(state, params):
        state[nav.STATE_SCREEN] = SCREEN
    else:
        state[STATE_SEEN] = True


def finish(state: MutableMapping[str, Any], params: MutableMapping[str, Any]) -> None:
    """Begin / Skip: remember the intro and open the Main Menu."""
    state[STATE_SEEN] = True
    state[STATE_REPLAY] = False
    state[STATE_JUST_FINISHED] = True
    try:
        params[QUERY_KEY] = QUERY_SEEN
    except Exception:  # noqa: BLE001 - query params are a convenience, never fatal
        pass
    nav.go_to(state, "menu")


def replay(state: MutableMapping[str, Any]) -> None:
    state[STATE_REPLAY] = True
    nav.go_to(state, SCREEN)


def consume_just_finished(state: MutableMapping[str, Any]) -> bool:
    """True once, right after the intro ends (used for the fade-in into the menu)."""
    return bool(state.pop(STATE_JUST_FINISHED, False))
