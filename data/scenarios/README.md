# Scenario format

Scenarios drive the investigation engine (`engines/scenario_engine.py`). One JSON file per case;
the case links to it with `scenario_id`. Run `python verify_project.py` after every edit: it
validates the file and plays every possible path to check for dead ends and unreachable endings.

## Schema versions

| `schema_version` | Used by | Notes |
|---|---|---|
| `1.x` | No shipped case since Phase 9.1 (the original 1.x files of Cases 002–004 are kept as test fixtures in `tests/fixtures/`) | Scenes with choices → `next_scene`. A scene without choices offers "Conclude investigation" and ends with the engine's default ending. Still supported by the engine. |
| `2.x` | Cases 001–004 | Everything below. |

## Top level (2.x)

```json
{
  "schema_version": "2.0", "scenario_id": "scenario_001", "case_id": "case_001", "title": "...",
  "setting": { ... }, "entry_scene": "breach_alert",
  "routes": { "core": "Command", "logs": "Server Logs" },
  "objectives": [ { "objective_id": "obj_access", "text": "...", "briefing_index": 0 } ],
  "scenes": [ ... ],
  "endings": [ ... ]
}
```

`briefing_index` links an objective to the matching line in the case briefing, so HQ and the
Mission Briefing can mark it complete.

## Scenes

| Field | Meaning |
|---|---|
| `scene_id`, `title`, `narration` | Required. |
| `dialogue` | Strings (spoken by `speaker_id`) or `{"speaker_id", "text", "if": condition}` objects. Lines with a false `if` are skipped. |
| `kind` | `standard` · `shared` (repeatable meeting point) · `optional` · `hidden` (locked and undisclosed until unlocked). |
| `route` | Key from `routes`, used for grouping in the investigation map. |
| `location` | Short location line shown in the scene header. |
| `locked`, `unlock_when` | Locked scenes open when `unlock_when` becomes true or another scene/choice unlocks them. |
| `repeatable` | Defaults to `true` for `shared`, `false` otherwise. Non-repeatable scenes are visited once only. |
| `on_enter` | Effects applied on the **first** visit (see below). 1.x `unlocks_evidence` still works. |
| `choices` | List of choices. No choices = terminal scene. |

## Choices

| Field | Meaning |
|---|---|
| `choice_id`, `label` | Required. Choice ids are unique across the whole scenario. |
| `description` | Shown under the button. |
| `next_scene` **or** `ending_id` **or** `"resolve_ending": true` | Exactly one destination. `resolve_ending` picks the first ending whose conditions match. |
| `conditions` | Choice is only available when true. |
| `show_when_locked`, `locked_hint` | Show an unavailable choice disabled, with a hint. |
| `once` | The choice disappears after it is taken. |
| `tone` | `careful` · `risky` · `aggressive` · `optional`: styling only. |
| `effects` | Applied when the choice is taken. |

Choices leading to an already-visited non-repeatable scene, or to an undiscovered hidden scene, are
hidden automatically.

## Effects

```json
{ "set_flags": ["a"], "clear_flags": ["b"], "add_counters": {"leads": 1},
  "complete_objectives": ["obj_access"], "unlock_scenes": ["dormant_account"], "unlock_evidence": ["ev_005_vpn_capture"] }
```

## Conditions

```json
{"flag": "x"}  {"visited": "scene"}  {"decision": "choice"}  {"objective": "obj"}  {"evidence": "ev"}
{"scene_unlocked": "scene"}  {"counter": "leads", "gte": 3}  {"visited_count": {"gte": 4}}  {"always": true}
{"all": [...]}  {"any": [...]}  {"not": {...}}
```

Counter comparators: `gte`, `lte`, `gt`, `lt`, `eq`. Every referenced flag, counter, scene, choice,
objective and evidence id is checked by the validator.

## Endings

```json
{ "ending_id": "end_clean_sweep", "title": "Clean Sweep", "outcome": "success", "priority": 20,
  "conditions": { "all": [ {"flag": "accused_sam"}, {"flag": "funds_frozen"} ] },
  "summary": "...", "epilogue": "..." }
```

`outcome` is `success`, `partial` or `failure`. Endings are checked in ascending `priority`; at least
one ending must have no `conditions` (the fallback).
