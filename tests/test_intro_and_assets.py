"""Intro session logic, typography bundle and Phase 3.1 asset hygiene."""

import re
import unittest
import xml.dom.minidom

from tests.helpers import ROOT  # noqa: F401
import config
from engines import intro, navigation as nav


class IntroTests(unittest.TestCase):
    def test_first_visit_starts_on_intro(self):
        state, params = {}, {}
        intro.init_session(state, params)
        nav.init_state(state)
        self.assertEqual(state["screen"], "intro")

    def test_finish_remembers_and_opens_menu(self):
        state, params = {}, {}
        intro.init_session(state, params)
        nav.init_state(state)
        intro.finish(state, params)
        self.assertEqual(state["screen"], "menu")
        self.assertTrue(state[intro.STATE_SEEN])
        self.assertEqual(params[intro.QUERY_KEY], intro.QUERY_SEEN)
        self.assertTrue(intro.consume_just_finished(state))
        self.assertFalse(intro.consume_just_finished(state))   # fade plays once

    def test_reload_with_query_param_skips_intro(self):
        state, params = {}, {intro.QUERY_KEY: intro.QUERY_SEEN}
        intro.init_session(state, params)
        nav.init_state(state)
        self.assertEqual(state["screen"], "menu")
        self.assertTrue(state[intro.STATE_SEEN])

    def test_init_only_acts_on_first_run(self):
        state, params = {}, {}
        intro.init_session(state, params)
        nav.init_state(state)
        nav.go_to(state, "library")
        intro.init_session(state, params)
        self.assertEqual(state["screen"], "library")

    def test_replay(self):
        state, params = {}, {intro.QUERY_KEY: intro.QUERY_SEEN}
        intro.init_session(state, params)
        nav.init_state(state)
        intro.replay(state)
        self.assertEqual(state["screen"], "intro")
        self.assertTrue(state[intro.STATE_REPLAY])
        intro.finish(state, params)
        self.assertFalse(state[intro.STATE_REPLAY])
        self.assertEqual(state["screen"], "menu")

    def test_finish_tolerates_read_only_params(self):
        class ReadOnly(dict):
            def __setitem__(self, k, v):
                raise RuntimeError("read-only")
        state = {}
        nav.init_state(state)
        intro.finish(state, ReadOnly())
        self.assertEqual(state["screen"], "menu")


class TypographyTests(unittest.TestCase):
    def test_bundled_fonts_present_with_licences(self):
        for family in config.BUNDLED_FONT_FAMILIES:
            faces = [f for f in config.FONT_FACES if f["family"] == family]
            self.assertTrue(faces, family)
            for face in faces:
                self.assertTrue(any((config.FONTS_DIR / name).is_file() for name in face["files"]), f"{family} {face['weight']}")
        for licence in ("Tektur-OFL.txt", "Jura-OFL.txt", "Outfit-OFL.txt", "IBMPlexMono-OFL.txt"):
            self.assertTrue((config.FONTS_DIR / licence).is_file(), licence)

    def test_font_roles_prefer_requested_families(self):
        stacks = config.FONT_STACKS
        self.assertTrue(stacks["--font-display"].startswith('"Orbitron", "Tektur"'))
        self.assertTrue(stacks["--font-ui"].startswith('"Rajdhani", "Jura"'))
        self.assertTrue(stacks["--font-body"].startswith('"Sora", "Outfit"'))
        self.assertTrue(stacks["--font-mono"].startswith('"IBM Plex Mono"'))

    def test_every_font_reference_uses_a_role_variable(self):
        for name in config.CSS_FILES:
            css = (config.STYLES_DIR / name).read_text(encoding="utf-8")
            for value in re.findall(r"font-family:\s*([^;}]+)", css):
                with self.subTest(file=name, value=value):
                    self.assertTrue(value.strip().startswith("var(--font-"), value)

    def test_typography_loaded_after_component_sheets(self):
        order = list(config.CSS_FILES)
        for sheet in ("components.css", "screens.css", "investigation.css", "graphs.css", "intro.css"):
            self.assertLess(order.index(sheet), order.index("typography.css"))


class AssetTests(unittest.TestCase):
    def test_cinematic_svgs_well_formed_and_light(self):
        for name, budget in (("investigator_room.svg", 80_000), ("ops_room.svg", 80_000), ("noise.svg", 2_000)):
            path = config.BACKGROUNDS_DIR / name
            with self.subTest(name=name):
                self.assertTrue(path.is_file())
                xml.dom.minidom.parse(str(path))
                self.assertLess(path.stat().st_size, budget)

    def test_no_remote_resources(self):
        pattern = re.compile(r"(?:url\(|src=|href=)\s*['\"]?https?://", re.I)
        files = list(config.STYLES_DIR.glob("*.css")) + list(config.ASSETS_DIR.rglob("*.svg")) + \
            list((config.BASE_DIR / "components").glob("*.py")) + list((config.BASE_DIR / "screens").glob("*.py"))
        for path in files:
            with self.subTest(file=path.name):
                self.assertIsNone(pattern.search(path.read_text(encoding="utf-8")))

    def test_animations_respect_reduced_motion(self):
        for name in ("intro.css", "investigation.css", "graphs.css", "animations.css"):
            css = (config.STYLES_DIR / name).read_text(encoding="utf-8")
            with self.subTest(file=name):
                self.assertIn("prefers-reduced-motion", css)
        for name in ("investigator_room.svg", "ops_room.svg"):
            self.assertIn("prefers-reduced-motion", (config.BACKGROUNDS_DIR / name).read_text(encoding="utf-8"))

    def test_screen_transition_keeps_fixed_overlays_working(self):
        css = (config.STYLES_DIR / "animations.css").read_text(encoding="utf-8")
        block = css[css.index("@keyframes x-screen-enter"):]
        block = block[:block.index("}\n}") + 3]
        self.assertNotIn("transform", block)
        self.assertNotIn("filter", block)


if __name__ == "__main__":
    unittest.main()
