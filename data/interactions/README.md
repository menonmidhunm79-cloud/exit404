# Character interactions & evidence examination (Phase 4)

Two JSON files per case drive conversations and evidence examination:

| File | Engine | Purpose |
|---|---|---|
| `data/interactions/<case_id>.json` | `engines/dialogue_engine.py` | Characters, topics, statements, contradictions, relationships |
| `data/cases/<case_id>/examinations.json` | `engines/evidence_vault.py` | Vault metadata, evidence views, inspection points (findings) |

Both are optional. A case without them still gets an Evidence Vault (categories and importance are
derived from the evidence data) and no contacts. Run `python verify_project.py` after editing: it
validates every reference and proves all endings stay reachable with every effect applied.

## Conditions

Everything from `data/scenarios/README.md` (flag, visited, decision, objective, evidence,
scene_unlocked, counter, visited_count, all / any / not) plus:

```json
{"asked": "topic_id"}        {"statement": "statement_id"}     {"finding": "finding_id"}
{"examined": "evidence_id"}  {"contradiction": "contradiction_id"}
{"contradictions": {"gte": 2, "character": "char_x"}}           {"trust": {"gte": 50}}
```

`trust` refers to the character being interviewed unless `"character"` is given.

## Interaction file

```json
{
  "case_id": "case_001",
  "characters": {
    "char_lena_fischer": {
      "available_when": {"visited": "interview_lena"},
      "unavailable_hint": "Interview her in the investigation first.",
      "closed_when": {"asked": "..."}, "closed_line": "...",
      "trust_base": 75,
      "trust_modifiers": [{"if": {"flag": "lena_hostile"}, "delta": -40}],
      "greetings":      [{"if": {...}, "text": "..."}, {"text": "default"}],
      "facts":          [{"fact_id": "...", "if": {...}, "text": "..."}],
      "status_labels":  [{"if": {...}, "label": "Hostile witness"}, {"label": "Witness"}],
      "topics": [ ... ]
    }
  },
  "contradictions": [ ... ],
  "relationships":  [{"from": "char_a", "to": "char_b", "label": "...", "if": {...}}]
}
```

- **Trust** = `trust_base` (or the roster's `trust_level`) + matching `trust_modifiers` + changes from
  conversations, clamped to 0–100. Bands: Hostile < 20 ≤ Guarded < 40 ≤ Neutral < 60 ≤ Cooperative < 80 ≤ Trusted.
- **Greetings, facts, status labels and relationships** are shown when their `if` is true, so a character's
  information changes as the investigation progresses. Hidden facts are only counted, never shown.

### Topics

```json
{
  "topic_id": "lena_account", "kind": "follow_up",
  "prompt": "Did you notice anything else that night?",
  "requires": {"all": [{"asked": "lena_alert"}, {"trust": {"gte": 50}}]},
  "show_when_locked": true, "locked_hint": "She doesn't trust you enough to volunteer more.",
  "once": true,
  "response": ["line 1", "line 2"], "trust": 5, "reaction": "relieved",
  "statements": [{"statement_id": "lena_s2", "text": "...", "important": true}],
  "effects": {"set_flags": ["contractor_lead"], "add_counters": {"leads": 1}},
  "variants": [{"if": {"trust": {"lt": 45}}, "response": "...", "trust": 0, "reaction": "guarded"}]
}
```

- `kind`: `question`, `follow_up`, `evidence` or `confront`. Locked `evidence` and `confront` topics are
  **never shown**, so an undiscovered item can't be hinted at. Locked questions and follow-ups appear only
  with `show_when_locked`.
- The first `variants` entry whose `if` matches replaces the response and any fields it sets.
- `once` defaults to `true`; repeatable topics are logged each time.

### Contradictions

```json
{"contradiction_id": "sam_c1", "character_id": "char_sam_okoro", "title": "...", "description": "...",
 "statement_id": "sam_s1", "evidence_id": "ev_005_vpn_capture", "severity": "critical",
 "when": {"all": [{"statement": "sam_s1"}, {"finding": "f_005_cert"}]}}
```

Contradictions are detected automatically after every conversation or examination, whatever order the
player found the pieces in. They appear in the Interview Room and Case Notes, and as red edges in the
Evidence Network (only once the evidence is discovered).

## Examination file

```json
{
  "case_id": "case_001",
  "evidence": {
    "ev_002_phish_email": {
      "category": "Communications", "importance": "critical", "relevance": "...",
      "view": {"kind": "email", "headers": [["From", "..."]], "body": "..."},
      "findings": [
        {"finding_id": "f_002_replyto", "action": "Inspect the Reply-To header", "text": "...",
         "significance": "key", "highlight": ["sam.ext.ops@inboxvault.co"],
         "requires": {...}, "locked_hint": "...",
         "effects": {"set_flags": ["contractor_lead"]}}
      ]
    }
  }
}
```

- `view.kind`: `email` (headers + body), `log` (`dataset_file` from `data/datasets/`), `table`
  (`columns`, `rows`, `caption`), `chat` (`channel`, `messages` = [time, author, text]) or `record` (`fields`).
- `highlight` strings are marked in the view once the finding is revealed.
- `importance`: `critical`, `high`, `medium` or `low`. `significance`: `key`, `supporting` or `context`.
- Write each `locked_hint` generically: never name evidence the player may not have found yet.

## Effects and the safety rule

Conversation and examination `effects` may only use `set_flags`, `add_counters`, `unlock_scenes` and
`unlock_evidence`. They are applied through `ScenarioEngine.apply_external()`, which never changes
decisions, the step counter or the current scene. The validator also enforces these rules:

- Flags and counters must already be used by the scenario.
- Scene unlocks must target scenes the scenario marks as locked.
- **Nothing an ending condition reads may be changed.** Endings still depend only on scene decisions.
