"""Phase 7 test helpers: drive a whole investigation like a thorough (or careless) player."""

from __future__ import annotations

from engines import evaluation_session as es
from engines import lab_session
from engines.dialogue_engine import InteractionError
from tests.phase4_helpers import DATA, CaseSession


class Player(CaseSession):
    """A CaseSession that can also exhaust interviews, examinations and the Analysis Lab."""

    def __init__(self, case_id: str = "case_001"):
        super().__init__(case_id)
        self.lab = lab_session.lab_for_case(DATA, case_id)

    def examine_all(self):
        progress = True
        while progress:
            progress = False
            for ev in list(self.inv.unlocked_evidence):
                try:
                    views = self.exam.finding_views(self.inv, self.ist, ev)
                except InteractionError:
                    continue
                for v in views:
                    if v.available and not v.revealed:
                        self.examine(ev, v.finding.finding_id)
                        progress = True

    def talk_all(self):
        progress = True
        while progress:
            progress = False
            for ch in self.dialogue.interactions.characters:
                for v in self.dialogue.topic_views(self.inv, self.ist, ch):
                    if v.visible and v.available and v.topic.topic_id not in self.ist.asked.get(ch, []):
                        result, _ = self.talk(ch, v.topic.topic_id, expect_ok=False)
                        progress = progress or result is not None

    def solve_all(self, wrong_first=()):
        progress = True
        while progress:
            progress = False
            for v in self.lab.challenge_views(self.inv, self.ist):
                if v.status != "available":
                    continue
                cid = v.challenge.challenge_id
                if cid in wrong_first:
                    wrong = "0" if v.challenge.kind == "numeric" else (["X"] if v.challenge.kind == "select_records" else "zz-wrong")
                    lab_session.submit(self.session, DATA, self.case_id, cid, wrong, self.ist.seq)
                lab_session.submit(self.session, DATA, self.case_id, cid, self.lab.correct_answer(v.challenge), self.ist.seq)
                lab_session.pop_flash(self.session)
                progress = True

    def exhaust(self, wrong_first=()):
        for _ in range(3):
            self.examine_all()
            self.talk_all()
            self.solve_all(wrong_first)
        return self

    def play(self, path, thorough=True, wrong_first=()):
        """Follow `path`, doing all available side work before every decision when thorough."""
        for choice in path:
            if thorough:
                self.exhaust(wrong_first)
            self.choose(choice)
        return self

    def report(self):
        return es.report_for(self.session, DATA, self.case_id)
