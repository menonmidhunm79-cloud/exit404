"""Shared fixtures for the test suite."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.scenario_engine import ScenarioEngine  # noqa: E402

SCENARIOS_DIR = ROOT / "data" / "scenarios"


def load_scenario(name: str) -> Dict[str, Any]:
    return json.loads((SCENARIOS_DIR / f"{name}.json").read_text(encoding="utf-8"))


def load_legacy_scenario(name: str) -> Dict[str, Any]:
    """The original schema 1.x scenarios of Cases 002–004 (before Phase 9.1), kept as fixtures so the
    engine's legacy support (default ending, 'Conclude investigation') stays tested."""
    path = Path(__file__).resolve().parent / "fixtures" / f"legacy_{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def case001_engine() -> ScenarioEngine:
    return ScenarioEngine.from_dict(load_scenario("scenario_001"))


def play(engine: ScenarioEngine, choices: List[str]):
    """Start an investigation and apply choices in order (with step guards)."""
    state = engine.start()
    for choice_id in choices:
        engine.make_choice(state, choice_id, expected_step=state.step)
    return state


def mini_scenario() -> Dict[str, Any]:
    """Small schema-2 scenario exercising every engine feature."""
    return copy.deepcopy({
        "schema_version": "2.0", "scenario_id": "mini", "case_id": "case_x", "title": "Mini",
        "entry_scene": "start",
        "routes": {"core": "Core", "a": "Route A", "b": "Route B", "secret": "Secret"},
        "objectives": [{"objective_id": "obj_a", "text": "Do A", "briefing_index": 0}],
        "scenes": [
            {"scene_id": "start", "title": "Start", "route": "core", "narration": "", "dialogue": [],
             "choices": [{"choice_id": "go_a", "label": "A", "next_scene": "a1"},
                         {"choice_id": "go_b", "label": "B", "next_scene": "b1"}]},
            {"scene_id": "a1", "title": "A1", "route": "a", "narration": "", "dialogue": [],
             "on_enter": {"set_flags": ["saw_a"], "complete_objectives": ["obj_a"], "add_counters": {"leads": 1},
                          "unlock_evidence": ["ev_a"]},
             "choices": [{"choice_id": "a_hub", "label": "Hub", "next_scene": "hub"},
                         {"choice_id": "a_opt", "label": "Optional", "next_scene": "opt"}]},
            {"scene_id": "opt", "title": "Optional", "kind": "optional", "route": "a", "narration": "", "dialogue": [],
             "on_enter": {"set_flags": ["did_optional"]},
             "choices": [{"choice_id": "opt_hub", "label": "Hub", "next_scene": "hub"}]},
            {"scene_id": "b1", "title": "B1", "route": "b", "narration": "", "dialogue": [],
             "on_enter": {"add_counters": {"leads": 1}},
             "choices": [{"choice_id": "b_hub", "label": "Hub", "next_scene": "hub",
                          "effects": {"unlock_scenes": ["secret"]}}]},
            {"scene_id": "secret", "title": "Secret", "kind": "hidden", "route": "secret", "narration": "", "dialogue": [],
             "on_enter": {"set_flags": ["found_secret"]},
             "choices": [{"choice_id": "secret_hub", "label": "Hub", "next_scene": "hub"}]},
            {"scene_id": "gated", "title": "Gated", "route": "core", "locked": True,
             "unlock_when": {"counter": "leads", "gte": 2}, "narration": "", "dialogue": [],
             "choices": [{"choice_id": "gated_end", "label": "Finish", "resolve_ending": True}]},
            {"scene_id": "hub", "title": "Hub", "kind": "shared", "route": "core", "narration": "",
             "dialogue": ["always", {"text": "secret line", "if": {"flag": "found_secret"}}],
             "choices": [{"choice_id": "hub_a", "label": "Go A", "next_scene": "a1"},
                         {"choice_id": "hub_b", "label": "Go B", "next_scene": "b1"},
                         {"choice_id": "hub_secret", "label": "Secret", "next_scene": "secret"},
                         {"choice_id": "hub_gated", "label": "Gated", "next_scene": "gated",
                          "show_when_locked": True, "locked_hint": "Need two leads"},
                         {"choice_id": "hub_wait", "label": "Wait", "next_scene": "hub", "once": True,
                          "effects": {"add_counters": {"waits": 1}}},
                         {"choice_id": "hub_quit", "label": "Quit", "ending_id": "end_quit",
                          "conditions": {"flag": "saw_a"}, "show_when_locked": True}]},
        ],
        "endings": [
            {"ending_id": "end_best", "title": "Best", "outcome": "success", "priority": 1,
             "conditions": {"all": [{"flag": "found_secret"}, {"objective": "obj_a"}]}},
            {"ending_id": "end_quit", "title": "Quit", "outcome": "failure", "priority": 50,
             "conditions": {"always": False}},
            {"ending_id": "end_ok", "title": "OK", "outcome": "partial", "priority": 99},
        ],
    })
