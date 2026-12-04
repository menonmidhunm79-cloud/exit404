"""
Scenario Engine — data-driven branching investigations.

Pure Python (no Streamlit). Scenario files in data/scenarios/ are parsed
into a Scenario; a ScenarioEngine runs an InvestigationState through it.

Supported scenario formats
    schema 1.x  Phase 1/2 files: scenes with choices -> next_scene.
                Scenes without choices end the investigation with the
                engine's default ending. Existing files work unchanged.
    schema 2.x  Adds routes, scene kinds (standard / shared / optional /
                hidden), locked scenes with unlock conditions, choice
                conditions and effects, objectives, conditional dialogue
                and condition-based endings.

All transitions are deterministic: the same decisions always produce the
same path. Nothing is random or generated.
"""

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from engines import conditions as cond
from engines.investigation_state import STATUS_COMPLETED, InvestigationState

SCENE_KINDS = ("standard", "shared", "optional", "hidden")
ENDING_OUTCOMES = ("success", "partial", "failure")
CONCLUDE_CHOICE_ID = "__conclude__"


# ===========================================================================
# Errors
# ===========================================================================
class ScenarioError(Exception):
    """Base class for engine errors."""


class ScenarioDefinitionError(ScenarioError):
    """The scenario JSON is structurally invalid."""


class InvalidChoiceError(ScenarioError):
    """The choice does not exist in the current scene or is not available."""


class InvalidTransitionError(ScenarioError):
    """The destination scene cannot be entered."""


class StaleDecisionError(ScenarioError):
    """The decision was made against an older state (e.g. a double click)."""


class InvestigationClosedError(ScenarioError):
    """The investigation has already reached an ending."""


# ===========================================================================
# Model
# ===========================================================================
@dataclass(frozen=True)
class Effects:
    set_flags: Tuple[str, ...] = ()
    clear_flags: Tuple[str, ...] = ()
    add_counters: Tuple[Tuple[str, int], ...] = ()
    complete_objectives: Tuple[str, ...] = ()
    unlock_scenes: Tuple[str, ...] = ()
    unlock_evidence: Tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, data: Optional[Mapping[str, Any]], extra_evidence: Sequence[str] = ()) -> "Effects":
        data = data or {}
        evidence = list(data.get("unlock_evidence", [])) + [e for e in extra_evidence if e not in data.get("unlock_evidence", [])]
        return cls(
            set_flags=tuple(data.get("set_flags", [])),
            clear_flags=tuple(data.get("clear_flags", [])),
            add_counters=tuple((str(k), int(v)) for k, v in dict(data.get("add_counters", {})).items()),
            complete_objectives=tuple(data.get("complete_objectives", [])),
            unlock_scenes=tuple(data.get("unlock_scenes", [])),
            unlock_evidence=tuple(evidence),
        )


@dataclass(frozen=True)
class Choice:
    choice_id: str
    label: str
    description: str = ""
    next_scene: Optional[str] = None
    ending_id: Optional[str] = None
    resolve_ending: bool = False
    conditions: Optional[Mapping[str, Any]] = None
    show_when_locked: bool = False
    locked_hint: str = ""
    once: bool = False
    tone: str = ""
    effects: Effects = Effects()

    @property
    def is_terminal(self) -> bool:
        return bool(self.ending_id or self.resolve_ending)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Choice":
        return cls(
            choice_id=str(data.get("choice_id", "")), label=str(data.get("label", "")),
            description=str(data.get("description", "")), next_scene=data.get("next_scene"),
            ending_id=data.get("ending_id"), resolve_ending=bool(data.get("resolve_ending", False)),
            conditions=data.get("conditions"), show_when_locked=bool(data.get("show_when_locked", False)),
            locked_hint=str(data.get("locked_hint", "")), once=bool(data.get("once", False)),
            tone=str(data.get("tone", "")), effects=Effects.from_dict(data.get("effects")),
        )


@dataclass(frozen=True)
class DialogueLine:
    text: str
    speaker_id: Optional[str] = None
    condition: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class Scene:
    scene_id: str
    title: str
    narration: str = ""
    speaker_id: Optional[str] = None
    dialogue: Tuple[DialogueLine, ...] = ()
    kind: str = "standard"
    route: str = "main"
    location: str = ""
    locked: bool = False
    unlock_when: Optional[Mapping[str, Any]] = None
    repeatable: bool = False
    on_enter: Effects = Effects()
    choices: Tuple[Choice, ...] = ()

    @property
    def is_terminal(self) -> bool:
        """A scene without authored choices concludes the investigation."""
        return not self.choices

    @property
    def is_hidden(self) -> bool:
        return self.kind == "hidden"

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Scene":
        speaker = data.get("speaker_id")
        lines = []
        for item in data.get("dialogue", []):
            if isinstance(item, str):
                lines.append(DialogueLine(text=item, speaker_id=speaker))
            else:
                lines.append(DialogueLine(text=str(item.get("text", "")),
                                          speaker_id=item.get("speaker_id", speaker),
                                          condition=item.get("if")))
        kind = data.get("kind", "standard")
        return cls(
            scene_id=str(data.get("scene_id", "")), title=str(data.get("title", "")),
            narration=str(data.get("narration", "")), speaker_id=speaker, dialogue=tuple(lines),
            kind=kind, route=str(data.get("route", "main")), location=str(data.get("location", "")),
            locked=bool(data.get("locked", kind == "hidden")), unlock_when=data.get("unlock_when"),
            repeatable=bool(data.get("repeatable", kind == "shared")),
            # schema 1.x 'unlocks_evidence' is folded into on_enter effects
            on_enter=Effects.from_dict(data.get("on_enter"), extra_evidence=data.get("unlocks_evidence", [])),
            choices=tuple(Choice.from_dict(c) for c in data.get("choices", [])),
        )


@dataclass(frozen=True)
class Ending:
    ending_id: str
    title: str
    outcome: str = "partial"
    priority: int = 100
    conditions: Optional[Mapping[str, Any]] = None
    summary: str = ""
    epilogue: str = ""

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Ending":
        return cls(ending_id=str(data.get("ending_id", "")), title=str(data.get("title", "")),
                   outcome=str(data.get("outcome", "partial")), priority=int(data.get("priority", 100)),
                   conditions=data.get("conditions"), summary=str(data.get("summary", "")),
                   epilogue=str(data.get("epilogue", "")))


DEFAULT_ENDING = Ending(
    ending_id="end_report_filed", title="Preliminary Report Filed", outcome="partial", priority=10_000,
    summary="You logged what you found and handed the file to the day shift. The case stays open.",
    epilogue="Every investigation leaves something behind. The next detective will start where you stopped.",
)


@dataclass(frozen=True)
class Objective:
    objective_id: str
    text: str
    briefing_index: Optional[int] = None


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    case_id: str
    title: str
    schema_version: str
    entry_scene: str
    scenes: Dict[str, Scene]
    scene_order: Tuple[str, ...]
    endings: Tuple[Ending, ...]
    objectives: Tuple[Objective, ...]
    routes: Dict[str, str]
    setting: Mapping[str, Any] = field(default_factory=dict)

    @property
    def is_branching(self) -> bool:
        return self.schema_version.startswith("2")

    def ending(self, ending_id: str) -> Optional[Ending]:
        if ending_id == DEFAULT_ENDING.ending_id:
            return DEFAULT_ENDING
        return next((e for e in self.endings if e.ending_id == ending_id), None)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Scenario":
        if not isinstance(data, Mapping):
            raise ScenarioDefinitionError("Scenario must be a JSON object")
        raw_scenes = data.get("scenes")
        if not isinstance(raw_scenes, list) or not raw_scenes:
            raise ScenarioDefinitionError(f"{data.get('scenario_id', '?')}: 'scenes' must be a non-empty list")
        scenes: Dict[str, Scene] = {}
        for raw in raw_scenes:
            if not isinstance(raw, Mapping) or not raw.get("scene_id"):
                raise ScenarioDefinitionError(f"{data.get('scenario_id', '?')}: every scene needs a scene_id")
            scene = Scene.from_dict(raw)
            if scene.scene_id in scenes:
                raise ScenarioDefinitionError(f"{data.get('scenario_id', '?')}: duplicate scene '{scene.scene_id}'")
            scenes[scene.scene_id] = scene
        return cls(
            scenario_id=str(data.get("scenario_id", "")), case_id=str(data.get("case_id", "")),
            title=str(data.get("title", "")), schema_version=str(data.get("schema_version", "1.0")),
            entry_scene=str(data.get("entry_scene", "")), scenes=scenes,
            scene_order=tuple(scenes), endings=tuple(Ending.from_dict(e) for e in data.get("endings", [])),
            objectives=tuple(Objective(str(o.get("objective_id", "")), str(o.get("text", "")), o.get("briefing_index"))
                             for o in data.get("objectives", [])),
            routes={str(k): str(v) for k, v in dict(data.get("routes", {})).items()},
            setting=dict(data.get("setting", {})),
        )


# ===========================================================================
# Engine views & results
# ===========================================================================
@dataclass(frozen=True)
class ChoiceView:
    choice: Choice
    visible: bool
    available: bool
    reason: str = ""


@dataclass
class TransitionResult:
    from_scene: str
    choice_id: str
    to_scene: Optional[str] = None
    ending: Optional[Ending] = None
    new_evidence: List[str] = field(default_factory=list)
    new_objectives: List[str] = field(default_factory=list)
    new_unlocked_scenes: List[str] = field(default_factory=list)

    @property
    def ended(self) -> bool:
        return self.ending is not None


@dataclass
class _Delta:
    evidence: List[str] = field(default_factory=list)
    objectives: List[str] = field(default_factory=list)
    scenes: List[str] = field(default_factory=list)


# ===========================================================================
# Engine
# ===========================================================================
class ScenarioEngine:
    """Runs investigations through one scenario. Stateless: all state is passed in."""

    def __init__(self, scenario: Scenario):
        if scenario.entry_scene not in scenario.scenes:
            raise ScenarioDefinitionError(f"{scenario.scenario_id}: entry scene '{scenario.entry_scene}' not defined")
        self.scenario = scenario

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ScenarioEngine":
        return cls(Scenario.from_dict(data))

    # --- lifecycle ------------------------------------------------------------
    def start(self) -> InvestigationState:
        state = InvestigationState(case_id=self.scenario.case_id, scenario_id=self.scenario.scenario_id,
                                   current_scene=self.scenario.entry_scene)
        state.log("start", scene_id=self.scenario.entry_scene)
        self._enter(state, self.scenario.entry_scene, _Delta())
        return state

    def restart(self, state: InvestigationState) -> InvestigationState:
        return self.start()

    # --- queries --------------------------------------------------------------
    def scene(self, scene_id: str) -> Scene:
        try:
            return self.scenario.scenes[scene_id]
        except KeyError as exc:
            raise InvalidTransitionError(f"Unknown scene '{scene_id}'") from exc

    def current_scene(self, state: InvestigationState) -> Scene:
        self._check_state(state)
        return self.scene(state.current_scene)

    def is_scene_unlocked(self, state: InvestigationState, scene_id: str) -> bool:
        scene = self.scene(scene_id)
        return (not scene.locked) or scene_id in state.unlocked_scenes

    def dialogue(self, state: InvestigationState, scene: Optional[Scene] = None) -> List[DialogueLine]:
        scene = scene or self.current_scene(state)
        return [line for line in scene.dialogue if cond.evaluate(line.condition, state)]

    def scene_choices(self, scene: Scene) -> Tuple[Choice, ...]:
        if scene.is_terminal:
            return (Choice(choice_id=CONCLUDE_CHOICE_ID, label="Conclude investigation",
                           description="File your findings and close this line of inquiry.", resolve_ending=True),)
        return scene.choices

    def choice_views(self, state: InvestigationState) -> List[ChoiceView]:
        """Every authored choice of the current scene with visibility/availability."""
        if state.is_complete:
            return []
        return [self._view(state, choice) for choice in self.scene_choices(self.current_scene(state))]

    def available_choices(self, state: InvestigationState) -> List[Choice]:
        return [v.choice for v in self.choice_views(state) if v.available]

    def resolve_ending(self, state: InvestigationState) -> Ending:
        for ending in sorted(self.scenario.endings, key=lambda e: e.priority):
            if cond.evaluate(ending.conditions, state):
                return ending
        return DEFAULT_ENDING

    def ending_for(self, state: InvestigationState) -> Optional[Ending]:
        return self.scenario.ending(state.ending_id) if state.ending_id else None

    def all_endings(self) -> List[Ending]:
        return sorted(self.scenario.endings, key=lambda e: e.priority) or [DEFAULT_ENDING]

    def route_map(self, state: InvestigationState) -> List[Dict[str, Any]]:
        """Scene statuses for the UI: current / visited / available / locked / hidden."""
        rows = []
        for scene_id in self.scenario.scene_order:
            scene = self.scenario.scenes[scene_id]
            unlocked = self.is_scene_unlocked(state, scene_id)
            if scene_id == state.current_scene and not state.is_complete:
                status = "current"
            elif scene_id in state.visited:
                status = "visited"
            elif scene.is_hidden and not unlocked:
                status = "hidden"
            elif not unlocked:
                status = "locked"
            else:
                status = "available"
            rows.append({"scene_id": scene_id, "title": "Unknown lead" if status == "hidden" else scene.title,
                         "route": scene.route, "kind": scene.kind, "status": status})
        return rows

    def progress(self, state: InvestigationState) -> Dict[str, Any]:
        objectives = [o.objective_id for o in self.scenario.objectives]
        return {
            "scenes_visited": len(state.visited), "scenes_total": len(self.scenario.scenes),
            "decisions": len(state.decisions),
            "objectives_done": len([o for o in objectives if o in state.completed_objectives]),
            "objectives_total": len(objectives), "evidence": len(state.unlocked_evidence),
            "hidden_found": len([s for s in state.visited if self.scenario.scenes[s].is_hidden]),
            "hidden_total": len([s for s in self.scenario.scenes.values() if s.is_hidden]),
        }

    # --- the one mutation entry point -------------------------------------------
    def make_choice(self, state: InvestigationState, choice_id: str,
                    expected_step: Optional[int] = None) -> TransitionResult:
        """
        Apply a decision. Raises instead of changing state when the decision is
        invalid, so a rejected click never leaves a half-applied transition.
        `expected_step` guards against processing the same click twice.
        """
        self._check_state(state)
        if state.is_complete:
            raise InvestigationClosedError(f"Investigation already closed ({state.ending_id})")
        if expected_step is not None and expected_step != state.step:
            raise StaleDecisionError(f"Decision for step {expected_step} ignored; investigation is at step {state.step}")
        scene = self.current_scene(state)
        choice = next((c for c in self.scene_choices(scene) if c.choice_id == choice_id), None)
        if choice is None:
            raise InvalidChoiceError(f"Choice '{choice_id}' is not part of scene '{scene.scene_id}'")
        view = self._view(state, choice)
        if not view.available:
            raise InvalidChoiceError(f"Choice '{choice_id}' is not available: {view.reason or 'hidden'}")

        delta = _Delta()
        state.decisions.append({"step": state.step, "scene_id": scene.scene_id, "choice_id": choice.choice_id,
                                "label": choice.label})
        state.log("choice", scene_id=scene.scene_id, choice_id=choice.choice_id, label=choice.label)
        self._apply(state, choice.effects, delta)
        state.step += 1
        result = TransitionResult(from_scene=scene.scene_id, choice_id=choice.choice_id)

        if choice.is_terminal:
            ending = self.scenario.ending(choice.ending_id) if choice.ending_id else self.resolve_ending(state)
            ending = ending or DEFAULT_ENDING
            state.ending_id = ending.ending_id
            state.status = STATUS_COMPLETED
            state.log("ending", ending_id=ending.ending_id, title=ending.title, outcome=ending.outcome)
            result.ending = ending
        else:
            self._enter(state, choice.next_scene, delta)  # availability already verified the target
            result.to_scene = choice.next_scene
        result.new_evidence, result.new_objectives, result.new_unlocked_scenes = delta.evidence, delta.objectives, delta.scenes
        return result

    # --- Phase 4: effects from outside the scene graph -----------------------------------
    EXTERNAL_EFFECT_KEYS = ("set_flags", "add_counters", "unlock_scenes", "unlock_evidence")

    def apply_external(self, state: InvestigationState, effects: Mapping[str, Any], source: str) -> TransitionResult:
        """
        Apply effects produced outside the scene graph (conversations, evidence
        examination). Only flags, counters, scene unlocks and evidence unlocks
        are accepted; decisions, the step counter and the current scene never
        change, so scene decisions and ending resolution work exactly as before.
        Closed investigations are left untouched.
        """
        self._check_state(state)
        result = TransitionResult(from_scene=state.current_scene, choice_id=f"external:{source}")
        if state.is_complete or not effects:
            return result
        unknown = set(effects) - set(self.EXTERNAL_EFFECT_KEYS)
        if unknown:
            raise ScenarioError(f"External effects may not use {sorted(unknown)}")
        for scene_id in effects.get("unlock_scenes", []):
            if scene_id not in self.scenario.scenes:
                raise InvalidTransitionError(f"External effect unlocks unknown scene '{scene_id}'")
        delta = _Delta()
        state.log("external", source=source)
        self._apply(state, Effects.from_dict(effects), delta)
        result.new_evidence, result.new_objectives, result.new_unlocked_scenes = delta.evidence, delta.objectives, delta.scenes
        return result

    # --- internals ------------------------------------------------------------------
    def _check_state(self, state: InvestigationState) -> None:
        if state.scenario_id != self.scenario.scenario_id:
            raise ScenarioError(f"State belongs to '{state.scenario_id}', engine runs '{self.scenario.scenario_id}'")
        if state.current_scene not in self.scenario.scenes:
            raise InvalidTransitionError(f"State points at unknown scene '{state.current_scene}'")

    def _view(self, state: InvestigationState, choice: Choice) -> ChoiceView:
        if choice.once and choice.choice_id in state.decision_ids():
            return ChoiceView(choice, visible=False, available=False, reason="Already chosen")
        if choice.next_scene and not choice.is_terminal:
            target = self.scenario.scenes.get(choice.next_scene)
            if target is None:
                return ChoiceView(choice, visible=False, available=False, reason="Unknown destination")
            unlocked = self.is_scene_unlocked(state, target.scene_id) or target.scene_id in choice.effects.unlock_scenes
            if target.is_hidden and not unlocked:
                return ChoiceView(choice, visible=False, available=False, reason="Undiscovered")
            if target.scene_id in state.visited and not target.repeatable:
                return ChoiceView(choice, visible=False, available=False, reason="Already investigated")
            if not unlocked:
                return ChoiceView(choice, visible=choice.show_when_locked, available=False,
                                  reason=choice.locked_hint or "Locked")
        if not cond.evaluate(choice.conditions, state):
            return ChoiceView(choice, visible=choice.show_when_locked, available=False,
                              reason=choice.locked_hint or "Requirements not met")
        return ChoiceView(choice, visible=True, available=True)

    def _enter(self, state: InvestigationState, scene_id: Optional[str], delta: _Delta) -> None:
        if not scene_id or scene_id not in self.scenario.scenes:
            raise InvalidTransitionError(f"Cannot enter unknown scene '{scene_id}'")
        scene = self.scenario.scenes[scene_id]
        if not self.is_scene_unlocked(state, scene_id):
            raise InvalidTransitionError(f"Scene '{scene_id}' is locked")
        first_visit = scene_id not in state.visited
        if not first_visit and not scene.repeatable:
            raise InvalidTransitionError(f"Scene '{scene_id}' has already been investigated")
        state.current_scene = scene_id
        state.visit_counts[scene_id] = state.visit_counts.get(scene_id, 0) + 1
        if first_visit:
            state.visited.append(scene_id)
        state.log("enter", scene_id=scene_id, title=scene.title, first_visit=first_visit)
        if first_visit:  # entry effects never apply twice
            self._apply(state, scene.on_enter, delta)

    def _apply(self, state: InvestigationState, effects: Effects, delta: _Delta) -> None:
        for flag in effects.set_flags:
            state.add_flag(flag)
        for flag in effects.clear_flags:
            if flag in state.flags:
                state.flags.remove(flag)
        for name, amount in effects.add_counters:
            state.counters[name] = int(state.counters.get(name, 0)) + amount
        for objective_id in effects.complete_objectives:
            if state.add_objective(objective_id):
                delta.objectives.append(objective_id)
                state.log("objective", objective_id=objective_id)
        for evidence_id in effects.unlock_evidence:
            if state.add_evidence(evidence_id):
                delta.evidence.append(evidence_id)
                state.log("evidence", evidence_id=evidence_id)
        for scene_id in effects.unlock_scenes:
            self._unlock(state, scene_id, delta)
        self._refresh_conditional_unlocks(state, delta)

    def _unlock(self, state: InvestigationState, scene_id: str, delta: _Delta) -> None:
        scene = self.scenario.scenes.get(scene_id)
        if scene and scene.locked and state.add_unlocked_scene(scene_id):
            delta.scenes.append(scene_id)
            state.log("unlock", scene_id=scene_id, title=scene.title)

    def _refresh_conditional_unlocks(self, state: InvestigationState, delta: _Delta) -> None:
        for scene in self.scenario.scenes.values():
            if scene.locked and scene.unlock_when and scene.scene_id not in state.unlocked_scenes:
                if cond.evaluate(scene.unlock_when, state):
                    self._unlock(state, scene.scene_id, delta)


# ===========================================================================
# Static validation
# ===========================================================================
def validate_definition(data: Mapping[str, Any], evidence_ids: Optional[Iterable[str]] = None,
                        character_ids: Optional[Iterable[str]] = None) -> Tuple[List[str], List[str]]:
    """Return (errors, warnings) for a raw scenario dict."""
    sid = data.get("scenario_id", "?") if isinstance(data, Mapping) else "?"
    try:
        scenario = Scenario.from_dict(data)
    except ScenarioDefinitionError as exc:
        return [str(exc)], []
    errors: List[str] = []
    warnings: List[str] = []
    where = f"scenario '{sid}'"
    scene_ids = set(scenario.scenes)
    evidence = set(evidence_ids) if evidence_ids is not None else None
    characters = set(character_ids) if character_ids is not None else None
    ending_ids = [e.ending_id for e in scenario.endings]
    objective_ids = [o.objective_id for o in scenario.objectives]

    if scenario.entry_scene not in scene_ids:
        errors.append(f"{where}: entry_scene '{scenario.entry_scene}' not defined")
    for label, ids in (("ending", ending_ids), ("objective", objective_ids)):
        for dup in {i for i in ids if ids.count(i) > 1}:
            errors.append(f"{where}: duplicate {label} '{dup}'")

    choices = [(s, c) for s in scenario.scenes.values() for c in s.choices]
    choice_ids = [c.choice_id for _, c in choices]
    for dup in sorted({i for i in choice_ids if choice_ids.count(i) > 1}):
        errors.append(f"{where}: duplicate choice_id '{dup}' (choice ids are scenario-wide)")

    all_effects = [s.on_enter for s in scenario.scenes.values()] + [c.effects for _, c in choices]
    known = {
        "flag": {f for e in all_effects for f in e.set_flags},
        "counter": {k for e in all_effects for k, _ in e.add_counters},
        "visited": scene_ids, "scene_unlocked": scene_ids, "decision": set(choice_ids),
        "objective": set(objective_ids),
        "evidence": evidence if evidence is not None else {ev for e in all_effects for ev in e.unlock_evidence},
    }

    def check_effects(effects: Effects, at: str) -> None:
        for o in effects.complete_objectives:
            if o not in objective_ids:
                errors.append(f"{at}: completes unknown objective '{o}'")
        for s in effects.unlock_scenes:
            if s not in scene_ids:
                errors.append(f"{at}: unlocks unknown scene '{s}'")
            elif not scenario.scenes[s].locked:
                warnings.append(f"{at}: unlocks '{s}', which is never locked")
        if evidence is not None:
            for ev in effects.unlock_evidence:
                if ev not in evidence:
                    errors.append(f"{at}: unlocks unknown evidence '{ev}'")

    for scene in scenario.scenes.values():
        at = f"{where} › scene '{scene.scene_id}'"
        if scene.kind not in SCENE_KINDS:
            errors.append(f"{at}: kind '{scene.kind}' not one of {SCENE_KINDS}")
        if scenario.routes and scene.route not in scenario.routes:
            errors.append(f"{at}: route '{scene.route}' not declared in routes")
        if characters is not None:
            speakers = {scene.speaker_id} | {line.speaker_id for line in scene.dialogue}
            for speaker in sorted(s for s in speakers if s):
                if speaker not in characters:
                    errors.append(f"{at}: unknown speaker '{speaker}'")
        for line in scene.dialogue:
            errors += cond.validate(line.condition, known, f"{at} › dialogue")
        errors += cond.validate(scene.unlock_when, known, f"{at} › unlock_when")
        if scene.is_hidden and not scene.locked:
            errors.append(f"{at}: hidden scenes must be locked")
        if scene.locked and not scene.unlock_when and not any(scene.scene_id in e.unlock_scenes for e in all_effects):
            errors.append(f"{at}: locked scene has no way to be unlocked")
        if scene.scene_id == scenario.entry_scene and scene.locked:
            errors.append(f"{at}: entry scene cannot be locked")
        check_effects(scene.on_enter, at)
        for choice in scene.choices:
            cat = f"{at} › choice '{choice.choice_id}'"
            if not choice.choice_id or not choice.label:
                errors.append(f"{cat}: needs choice_id and label")
            destinations = sum(bool(x) for x in (choice.next_scene, choice.ending_id, choice.resolve_ending))
            if destinations != 1:
                errors.append(f"{cat}: needs exactly one of next_scene / ending_id / resolve_ending")
            if choice.next_scene and choice.next_scene not in scene_ids:
                errors.append(f"{cat}: next_scene '{choice.next_scene}' not defined")
            if choice.ending_id and choice.ending_id not in ending_ids:
                errors.append(f"{cat}: ending '{choice.ending_id}' not defined")
            if choice.next_scene == scene.scene_id and not scene.repeatable:
                errors.append(f"{cat}: loops to its own non-repeatable scene")
            errors += cond.validate(choice.conditions, known, cat)
            check_effects(choice.effects, cat)

    for ending in scenario.endings:
        at = f"{where} › ending '{ending.ending_id}'"
        if ending.outcome not in ENDING_OUTCOMES:
            errors.append(f"{at}: outcome '{ending.outcome}' not one of {ENDING_OUTCOMES}")
        errors += cond.validate(ending.conditions, known, at)
    if scenario.endings and not any(not e.conditions for e in scenario.endings):
        errors.append(f"{where}: needs a fallback ending without conditions")
    for objective in scenario.objectives:
        if objective.briefing_index is not None and not isinstance(objective.briefing_index, int):
            errors.append(f"{where} › objective '{objective.objective_id}': briefing_index must be int")

    # Static reachability (ignores conditions): every scene should be reachable from the entry.
    if scenario.entry_scene in scene_ids:
        seen, queue = {scenario.entry_scene}, deque([scenario.entry_scene])
        while queue:
            for choice in scenario.scenes[queue.popleft()].choices:
                if choice.next_scene in scene_ids and choice.next_scene not in seen:
                    seen.add(choice.next_scene)
                    queue.append(choice.next_scene)
        for unreachable in sorted(scene_ids - seen):
            warnings.append(f"{where}: scene '{unreachable}' is unreachable from the entry scene")
    return errors, warnings


# ===========================================================================
# Exhaustive exploration (design-time analysis, used by tests & verify_project)
# ===========================================================================
@dataclass
class ExplorationReport:
    states: int = 0
    truncated: bool = False
    endings: Dict[str, List[str]] = field(default_factory=dict)   # ending_id -> one example choice path
    scenes_reached: Set[str] = field(default_factory=set)
    dead_ends: List[Tuple[str, List[str]]] = field(default_factory=list)
    max_depth: int = 0


def _state_key(state: InvestigationState) -> str:
    return json.dumps([state.current_scene, sorted(state.visited), sorted(state.flags), sorted(state.counters.items()),
                       sorted(state.completed_objectives), sorted(state.unlocked_scenes),
                       sorted(set(state.decision_ids())), state.ending_id], separators=(",", ":"))


def explore(engine: ScenarioEngine, max_states: int = 50_000) -> ExplorationReport:
    """Breadth-first search over every reachable investigation state."""
    report = ExplorationReport()
    start = engine.start()
    queue: deque = deque([(start, [])])
    seen = {_state_key(start)}
    while queue:
        state, path = queue.popleft()
        report.states += 1
        report.scenes_reached.update(state.visited)
        report.max_depth = max(report.max_depth, len(path))
        if state.is_complete:
            report.endings.setdefault(state.ending_id, path)
            continue
        available = engine.available_choices(state)
        if not available:
            report.dead_ends.append((state.current_scene, path))
            continue
        for choice in available:
            nxt = InvestigationState.from_dict(json.loads(json.dumps(state.to_dict())))
            engine.make_choice(nxt, choice.choice_id, expected_step=nxt.step)
            key = _state_key(nxt)
            if key in seen:
                continue
            if len(seen) >= max_states:
                report.truncated = True
                return report
            seen.add(key)
            queue.append((nxt, path + [choice.choice_id]))
    return report
