"""Phase 6 — Detective's Library: content, validation, navigation, search, references, bookmarks, progress, sessions."""

from __future__ import annotations

import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tests.phase4_helpers import DATA, CaseSession
import config
from engines import library_session as ls
from engines import navigation as nav
from engines.data_loader import load_game_data
from engines.library import CATEGORIES, LINK_KINDS, Library, make_snippet, validate_library
from engines.validator import library_reference_targets, validate_game_data

LIB = ls.library_for(DATA)
TARGETS = library_reference_targets(DATA)


def validate(raw_books):
    return validate_library(raw_books, cases=DATA.cases, evidence=DATA.evidence, **TARGETS)


class ContentTests(unittest.TestCase):
    def test_master_handbook_and_four_case_books_load(self):
        self.assertEqual([b.book_id for b in LIB.books],
                         ["master_handbook", "case001_book", "case002_book", "case003_book", "case004_book"])
        self.assertEqual(LIB.master().kind, "master")
        for case_id in ("case_001", "case_002", "case_003", "case_004"):
            book = LIB.case_book(case_id)
            self.assertIsNotNone(book, case_id)
            self.assertGreaterEqual(len(book.chapters), 3)
        self.assertGreaterEqual(len(LIB.master().chapters), 12)

    def test_master_handbook_covers_the_required_topics(self):
        titles = " ".join(c.title.lower() for c in LIB.master().chapters)
        for topic in ("cybersecurity fundamentals", "authentication and authorization", "password", "network fundamentals",
                      "ip addresses", "logs", "digital forensics", "evidence preservation", "social engineering",
                      "financial cybercrime", "incident response", "investigation methodology"):
            with self.subTest(topic=topic):
                self.assertIn(topic, titles)

    def test_every_chapter_has_the_required_parts(self):
        for c in LIB.chapters():
            with self.subTest(chapter=c.chapter_id):
                self.assertTrue(c.title and c.intro and c.sections and c.terms and c.examples and c.detective_notes and c.applications)
                self.assertIn(c.category, CATEGORIES)
                self.assertGreater(c.reading_minutes, 0)

    def test_shipped_library_is_valid(self):
        errors, warnings = validate(DATA.library)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])
        report = validate_game_data(DATA)
        self.assertEqual(report.errors, [])
        self.assertEqual(report.checked["library books"], 5)

    def test_case_books_reference_only_their_own_case(self):
        for book in LIB.books:
            if book.kind != "case":
                continue
            for c in book.chapters:
                for ev in c.links["evidence"]:
                    self.assertEqual(DATA.evidence[ev]["_case_id"], book.case_id)
                for ref in c.links["datasets"] + c.links["scenes"]:
                    self.assertTrue(ref.startswith(book.case_id + ":"), ref)

    def test_case_books_do_not_reveal_culprits_or_solutions(self):
        for book in LIB.books:
            if book.kind != "case":
                continue
            case = DATA.cases[book.case_id]
            text = json.dumps(DATA.library[book.book_id]).lower()
            explanation = case["solution"]["explanation"].lower()
            self.assertNotIn(explanation[:60], text)
            for word in ("culprit", "is guilty", "the attacker was", "solution"):
                self.assertNotIn(word, text, f"{book.book_id}: '{word}'")

    def test_case_books_do_not_print_lab_answers(self):
        """Chapters teach the method; the computed answers stay in the Lab."""
        from engines import lab_session
        for case_id in ("case_001", "case_002", "case_003", "case_004"):
            lab = lab_session.lab_for_case(DATA, case_id)
            book_text = json.dumps(DATA.library[LIB.case_book(case_id).book_id])
            master_text = json.dumps(DATA.library["master_handbook"])
            for ch in lab.config.challenges:
                answer = lab.correct_answer(ch)
                for value in (answer if isinstance(answer, list) else [answer]):
                    shown = f"{value:g}" if isinstance(value, float) else str(value)
                    if len(shown) < 4:      # short numbers (e.g. "17") occur naturally in prose
                        continue
                    with self.subTest(challenge=ch.challenge_id, value=shown):
                        self.assertNotIn(shown, book_text)
                        self.assertNotIn(shown, master_text)

    def test_every_game_object_has_a_library_reference(self):
        """Evidence-linked learning covers all evidence, findings, Lab challenges and datasets."""
        for ev in DATA.evidence:
            self.assertTrue(LIB.chapters_for("evidence", ev), ev)
        for f in TARGETS["findings"]:
            self.assertTrue(LIB.chapters_for("findings", f), f)
        for c in TARGETS["challenges"]:
            self.assertTrue(LIB.chapters_for("challenges", c), c)
        for d in TARGETS["datasets"]:
            self.assertTrue(LIB.chapters_for("datasets", d), d)

    def test_loader_rejects_duplicate_book_ids(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(config.DATA_DIR, tmp / "data")
            shutil.copy(tmp / "data/library/case001_book.json", tmp / "data/library/zz_copy.json")
            data = load_game_data(tmp / "data")
            self.assertTrue(any("duplicate book_id" in e for e in data.errors))
            self.assertEqual(len(data.library), 5)
        finally:
            shutil.rmtree(tmp)


class ValidationTests(unittest.TestCase):
    def broken(self, mutate):
        raw = copy.deepcopy(DATA.library)
        mutate(raw)
        return "\n".join(validate(raw)[0])

    def test_missing_fields(self):
        def m(raw):
            del raw["master_handbook"]["chapters"][0]["intro"]
            raw["master_handbook"]["chapters"][1]["terms"] = []
            raw["case001_book"]["title"] = ""
        text = self.broken(m)
        self.assertIn("missing or empty 'intro'", text)
        self.assertIn("missing or empty 'terms'", text)
        self.assertIn("missing or empty 'title'", text)

    def test_duplicate_and_malformed_ids(self):
        def m(raw):
            raw["case002_book"]["chapters"][0]["chapter_id"] = "mh_auth"
            raw["case003_book"]["chapters"][0]["chapter_id"] = "Bad-ID"
        text = self.broken(m)
        self.assertIn("duplicate chapter_id", text)
        self.assertIn("lowercase", text)

    def test_broken_links_and_references(self):
        def m(raw):
            ch = raw["case001_book"]["chapters"][0]
            ch["related_chapters"].append("no_such_chapter")
            ch["links"]["evidence"].append("ev_999_missing")
            ch["links"]["evidence"].append("ev_101_refund_api_log")      # other case
            ch["links"]["findings"].append("f_999")
            ch["links"]["challenges"].append("c999")
            ch["links"]["datasets"].append("auth")                        # missing case prefix
            ch["links"]["scenes"].append("case_002:scene_intro")         # other case
            ch["links"]["weather"] = ["x"]
            raw["master_handbook"]["chapters"][0]["related_chapters"].append("mh_cyber_fundamentals")
        text = self.broken(m)
        for fragment in ("related chapter 'no_such_chapter' does not exist", "unknown evidence 'ev_999_missing'",
                         "evidence 'ev_101_refund_api_log' belongs to another case", "unknown finding 'f_999'",
                         "unknown Analysis Lab challenge 'c999'", "unknown dataset 'auth'",
                         "scene 'case_002:scene_intro' belongs to another case", "unknown link kind", "lists itself as related"):
            self.assertIn(fragment, text)

    def test_case_and_category_checks(self):
        def m(raw):
            raw["case004_book"]["case_id"] = "case_999"
            raw["case003_book"]["chapters"][0]["category"] = "Astrology"
            raw["case002_book"]["chapters"][0]["applications"].append({"case_id": "case_001", "text": "x"})
            raw["case001_book"]["kind"] = "master"
            raw["master_handbook"]["chapters"][0]["diagram"] = {"kind": "flow", "steps": [{"label": "only one"}]}
        text = self.broken(m)
        for fragment in ("unknown case 'case_999'", "unknown category 'Astrology'", "inside the case_002 case book",
                         "expected exactly one master handbook", "diagram needs at least two steps"):
            self.assertIn(fragment, text)

    def test_shipped_data_still_validates_after_failed_copies(self):
        self.assertEqual(validate(DATA.library)[0], [])


class NavigationAndSearchTests(unittest.TestCase):
    def test_lookup_and_neighbours(self):
        first, last = LIB.master().chapters[0], LIB.master().chapters[-1]
        self.assertEqual(LIB.neighbours(first.chapter_id), (None, LIB.master().chapters[1]))
        self.assertEqual(LIB.neighbours(last.chapter_id)[1], None)
        self.assertEqual(LIB.book_of("cb003_two_clocks").case_id, "case_003")
        self.assertIsNone(LIB.chapter("nope"))
        self.assertEqual(LIB.neighbours("nope"), (None, None))
        self.assertEqual([c.number for c in LIB.case_book("case_001").chapters], list(range(1, 8)))

    def test_related_chapters_resolve(self):
        related = LIB.related("mh_time")
        self.assertTrue(related)
        self.assertTrue(all(LIB.chapter(c.chapter_id) for c in related))

    def test_search_ranking_and_filters(self):
        hits = LIB.search("clock offset")
        self.assertEqual(hits[0].chapter.chapter_id, "mh_time")
        self.assertIn("cb003_two_clocks", [h.chapter.chapter_id for h in hits[:3]])
        self.assertTrue(all("clock" in json.dumps(DATA.library[h.chapter.book_id]).lower() for h in hits))
        self.assertEqual({h.chapter.book_id for h in LIB.search("refund", book_id="case002_book")}, {"case002_book"})
        self.assertTrue(all(h.chapter.category == "Financial Crime" for h in LIB.search("", category="Financial Crime")))
        self.assertEqual(LIB.search("MFA"), LIB.search("mfa"))
        self.assertEqual(LIB.search("zzzz-not-a-word"), [])
        self.assertEqual(LIB.search("phishing", category="Systems & Infrastructure"), [])

    def test_search_all_words_required_and_safe_input(self):
        for h in LIB.search("password spraying"):
            blob = " ".join(t for _, t in h.chapter.text_fields()).lower()
            self.assertIn("password", blob)
            self.assertIn("spraying", blob)
        for weird in ("((", "[a-z]+", "c++", "\\", "' OR 1=1 --", "   "):
            LIB.search(weird)  # never raises

    def test_snippet(self):
        self.assertIn("offset", make_snippet("x " * 200 + "the clock offset matters " + "y " * 200, ["offset"]))
        self.assertTrue(make_snippet("short", []).startswith("short"))

    def test_categories_are_known_and_ordered(self):
        self.assertEqual(LIB.categories(), [c for c in CATEGORIES if c in {x.category for x in LIB.chapters()}])


class EvidenceLinkTests(unittest.TestCase):
    def test_references_for_split_concepts_and_case_books(self):
        refs = LIB.references_for("evidence", "ev_001_auth_log")
        self.assertTrue(refs["concept"])
        self.assertTrue(refs["case"])
        self.assertTrue(all(LIB.book(c.book_id).kind == "master" for c in refs["concept"]))
        self.assertTrue(all(LIB.book(c.book_id).case_id == "case_001" for c in refs["case"]))

    def test_learning_targets(self):
        targets = LIB.learning_targets([("findings", "f_001_exit"), ("evidence", "ev_001_auth_log")], "case_001", 4)
        kinds = [k for k, _ in targets]
        self.assertEqual(kinds[0], "case")
        self.assertIn("concept", kinds)
        ids = [c.chapter_id for _, c in targets]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertLessEqual(len(targets), 4)
        other = LIB.learning_targets([("evidence", "ev_001_auth_log")], "case_002", 4)
        self.assertFalse([c for k, c in other if k == "case"])           # never another case's book
        self.assertEqual(LIB.learning_targets([("evidence", "nope")], "case_001"), [])

    def test_challenge_dataset_scene_and_finding_links(self):
        self.assertIn("mh_data_analysis", [c.chapter_id for c in LIB.chapters_for("challenges", "c001_clean_count")])
        self.assertIn("cb003_two_clocks", [c.chapter_id for c in LIB.chapters_for("challenges", "c003_clock_offset")])
        self.assertIn("cb001_money", [c.chapter_id for c in LIB.chapters_for("datasets", "case_001:transfers")])
        self.assertIn("cb001_gateway_log", [c.chapter_id for c in LIB.chapters_for("scenes", "case_001:server_logs")])
        self.assertIn("mh_social_engineering", [c.chapter_id for c in LIB.chapters_for("findings", "f_002_domain")])

    def test_undiscovered_evidence_is_sealed(self):
        chapter = LIB.chapter("cb001_money")
        sealed = LIB.evidence_refs(chapter, DATA.evidence, [])
        self.assertTrue(sealed and all(not r.discovered and r.title == "" for r in sealed))
        open_ = LIB.evidence_refs(chapter, DATA.evidence, ["ev_004_transfer_batch"])
        self.assertEqual(open_[0].title, DATA.evidence["ev_004_transfer_batch"]["title"])


class SessionTests(unittest.TestCase):
    def test_state_round_trip_and_tolerant_loading(self):
        s = ls.LibraryState(book_id="master_handbook", chapter_id="mh_auth", bookmarks=["mh_auth"], read=["mh_time"],
                            history=["mh_time", "mh_auth"], return_to={"screen": "lab", "case_id": "case_001"})
        self.assertEqual(ls.LibraryState.from_dict(json.loads(json.dumps(s.to_dict()))), s)
        self.assertEqual(ls.LibraryState.from_dict(None), ls.LibraryState())
        self.assertEqual(ls.LibraryState.from_dict({"bookmarks": ["x"]}).read, [])
        session = {"library": {"read": ["mh_auth"]}}
        self.assertEqual(ls.get_state(session).read, ["mh_auth"])

    def test_bookmarks(self):
        session = {}
        self.assertTrue(ls.toggle_bookmark(session, DATA, "mh_auth"))
        self.assertTrue(ls.toggle_bookmark(session, DATA, "cb001_money"))
        self.assertEqual(ls.get_state(session).bookmarks, ["mh_auth", "cb001_money"])
        self.assertFalse(ls.toggle_bookmark(session, DATA, "mh_auth"))
        self.assertEqual(ls.get_state(session).bookmarks, ["cb001_money"])
        self.assertIsNone(ls.toggle_bookmark(session, DATA, "not_a_chapter"))
        self.assertIn("unknown chapter", ls.pop_flash(session)["message"])
        ls.get_state(session).bookmarks.append("removed_in_new_version")
        self.assertEqual(ls.valid_bookmarks(LIB, ls.get_state(session)), ["cb001_money"])

    def test_reading_progress(self):
        session = {}
        book = LIB.case_book("case_003")
        state = ls.get_state(session)
        self.assertEqual(ls.book_progress(LIB, state, book).percent, 0)
        ls.set_read(session, DATA, book.chapters[0].chapter_id)
        ls.set_read(session, DATA, book.chapters[0].chapter_id)           # idempotent
        p = ls.book_progress(LIB, state, book)
        self.assertEqual((p.read, p.total, p.percent), (1, 3, 33))
        self.assertFalse(ls.toggle_read(session, DATA, book.chapters[0].chapter_id))
        self.assertEqual(ls.book_progress(LIB, state, book).read, 0)
        total = ls.overall_progress(LIB, state)
        self.assertEqual(total.total, len(LIB.chapters()))

    def test_read_and_next(self):
        session = {}
        book = LIB.case_book("case_002")
        ls.open_chapter(session, DATA, book.chapters[0].chapter_id)
        for c in book.chapters:
            self.assertTrue(ls.read_and_next(session, DATA, ls.get_state(session).chapter_id))
        state = ls.get_state(session)
        self.assertEqual(state.chapter_id, book.chapters[-1].chapter_id)    # stays on the last chapter
        self.assertEqual(ls.book_progress(LIB, state, book).percent, 100)

    def test_open_close_and_history(self):
        session = {}
        nav.init_state(session)
        self.assertTrue(ls.open_library(session, DATA, chapter_id="cb004_firmware", from_screen="lab"))
        state = ls.get_state(session)
        self.assertEqual((session[nav.STATE_SCREEN], state.book_id, state.chapter_id), ("handbook", "case004_book", "cb004_firmware"))
        self.assertEqual(state.return_to["screen"], "lab")
        ls.open_chapter(session, DATA, "mh_auth")
        ls.open_chapter(session, DATA, "cb004_firmware")
        self.assertEqual(state.history, ["mh_auth", "cb004_firmware"])
        ls.close_chapter(session)
        self.assertEqual((state.book_id, state.chapter_id), ("case004_book", None))
        ls.show_shelf(session)
        self.assertEqual((state.book_id, state.chapter_id), (None, None))
        self.assertFalse(ls.open_library(session, DATA, chapter_id="ghost"))
        self.assertFalse(ls.open_book(session, DATA, "ghost_book"))
        self.assertFalse(ls.open_chapter(session, DATA, "ghost"))
        self.assertIsNotNone(ls.pop_flash(session))
        ls.set_search(session, "x" * 500, "Networks")
        self.assertEqual((len(state.query), state.category), (120, "Networks"))
        ls.set_search(session, None, clear_category=True)
        self.assertIsNone(state.category)

    def test_sessions_are_isolated(self):
        a, b = {}, {}
        ls.toggle_bookmark(a, DATA, "mh_auth")
        ls.set_read(a, DATA, "mh_time")
        self.assertEqual(ls.get_state(b).bookmarks, [])
        self.assertEqual(ls.get_state(b).read, [])
        self.assertIsNot(ls.get_state(a), ls.get_state(b))

    def test_library_never_changes_the_investigation(self):
        s = CaseSession()
        nav.init_state(s.session)
        s.choose("ch_open_logs")
        s.examine("ev_001_auth_log", "f_001_exit")
        before = (json.dumps(s.inv.to_dict(), sort_keys=True), json.dumps(s.ist.to_dict(), sort_keys=True))
        nav.go_to(s.session, "investigation")
        ls.open_library(s.session, DATA, chapter_id="cb001_gateway_log", from_screen="investigation")
        ls.toggle_bookmark(s.session, DATA, "cb001_gateway_log")
        ls.read_and_next(s.session, DATA, "cb001_gateway_log")
        ls.open_book(s.session, DATA, "master_handbook")
        ls.return_to_game(s.session)
        self.assertEqual(s.session[nav.STATE_SCREEN], "investigation")
        self.assertEqual((json.dumps(s.inv.to_dict(), sort_keys=True), json.dumps(s.ist.to_dict(), sort_keys=True)), before)
        s.choose("ch_trace_mfa")                                         # the investigation continues normally
        self.assertEqual(s.inv.current_scene, "mfa_trail")

    def test_return_without_origin_goes_to_hq(self):
        session = {}
        nav.init_state(session)
        ls.open_library(session, DATA, book_id="master_handbook", from_screen="menu")
        self.assertIsNone(ls.get_state(session).return_to)
        ls.return_to_game(session)
        self.assertEqual(session[nav.STATE_SCREEN], "hq")


class DataIntegrityTests(unittest.TestCase):
    def test_library_is_additive(self):
        """The Library links to existing data and never duplicates or edits it."""
        self.assertEqual(len(DATA.evidence), 12)
        self.assertEqual(len(DATA.handbooks), 1)
        for raw in DATA.library.values():
            for ch in raw["chapters"]:
                self.assertTrue(set(ch.get("links", {})) <= set(LINK_KINDS))


if __name__ == "__main__":
    unittest.main()
