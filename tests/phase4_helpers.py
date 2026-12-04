"""Shared fixtures for Phase 4 tests: a Case 001 session with dialogue + examination engines."""

from __future__ import annotations

from tests.helpers import ROOT  # noqa: F401  (sets sys.path)
from engines import interaction_session as isess
from engines import investigation_session as inv
from engines import load_game_data

DATA = load_game_data()


class CaseSession:
    """A fresh investigation + interaction state for one case, driven like the UI."""

    def __init__(self, case_id: str = "case_001"):
        self.case_id = case_id
        self.session = {}
        inv.start_or_resume(self.session, DATA, case_id)
        self.dialogue, self.exam = isess.systems(DATA, case_id)

    @property
    def inv(self):
        return inv.get_state(self.session, self.case_id)

    @property
    def ist(self):
        return isess.get_state(self.session, self.case_id)

    def choose(self, *choices):
        for c in choices:
            assert inv.choose(self.session, DATA, self.case_id, c, self.inv.step), inv.pop_flash(self.session)
        return self

    def talk(self, character, topic, expect_ok=True):
        result = isess.talk(self.session, DATA, self.case_id, character, topic, self.ist.seq)
        flash = isess.pop_flash(self.session)
        if expect_ok:
            assert result is not None, flash
        return result, flash

    def examine(self, evidence, finding, expect_ok=True):
        result = isess.examine(self.session, DATA, self.case_id, evidence, finding, self.ist.seq)
        flash = isess.pop_flash(self.session)
        if expect_ok:
            assert result is not None, flash
        return result, flash

    def trust(self, character):
        return self.dialogue.trust(self.inv, self.ist, character)

    def profile(self, character):
        return self.dialogue.profile(self.inv, self.ist, character)

    def topics(self, character, visible_only=True):
        return [v.topic.topic_id for v in self.dialogue.topic_views(self.inv, self.ist, character) if v.visible or not visible_only]
