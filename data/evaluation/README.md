# Evaluation rules (`data/evaluation/<case_id>.json`)

One file per case. The generic scoring engine (`engines/scoring_engine.py`) reads these rules
together with the existing case data. `python verify_project.py` validates every file and scores
every reachable ending once.

## What comes from existing data (not from this file)

| Input | Source |
|---|---|
| Maximum score, wrong-accusation penalty | `case.json` → `scoring.max_score`, `scoring.wrong_accusation_penalty` |
| Culprit | `case.json` → `solution.culprit_id` (shown, with `solution.explanation`, only after the case closes) |
| Critical evidence | evidence with a critical clue, plus `solution.key_evidence` (override with `critical_evidence`) |
| Findings and their weight | `examinations.json` `significance`: key ×2, supporting ×1, context ×0.5 |
| Contradictions | `data/interactions/<case>.json` (minor ×1, major ×2, critical ×3) |
| Lab challenges and attempts | `data/analysis/<case>.json` + the player's attempts |
| Objectives | the scenario's tracked objectives; otherwise `objectives` below |
| The ending | whatever `ScenarioEngine.resolve_ending()` returned — never recalculated |

## File format

```json
{
  "schema_version": "1.0",
  "case_id": "case_001",
  "weights": {"evidence": 22, "analysis": 18, "decisions": 20, "interviews": 10, "objectives": 12, "outcome": 18},
  "grade_thresholds": {"S": 90, "A": 80, "B": 70, "C": 55, "D": 40},
  "attempt_credit": [1.0, 0.85, 0.7, 0.6],
  "accusations": {"accused_sam": "char_sam_okoro"},
  "evidence_sufficiency": {"all": [{"flag": "dormant_account_found"}]},
  "decision_rules": [
    {"rule_id": "accusation_backed", "label": "Accusation backed by the file", "points": 3,
     "applies": {"flag": "accused_sam"}, "supported": {"flag": "dormant_account_found"},
     "praise": "…", "mistake": "…", "list_mistake": true, "penalty": 0}
  ],
  "objectives": [
    {"objective_id": "obj2_refund_path", "text": "…", "mandatory": true, "when": {"finding": "f_101_debug"}},
    {"objective_id": "obj2_beneficiaries", "text": "…", "tracked": false, "note": "Why it is not scored"}
  ],
  "outcomes": {
    "end_clean_sweep": {"class": "solved_strong", "score": 1.0, "impact": "prevented", "note": "…", "ceiling": "S"}
  }
}
```

| Field | Meaning |
|---|---|
| `weights` | Category weights. A category with nothing to measure in this case (no interviews, no decision rules) is *not applicable* and its weight is shared out proportionally. |
| `attempt_credit` | Credit for a challenge solved on attempt 1, 2, 3, 4+ (non-increasing, 0–1). Unsolved = 0. |
| `accusations` | Scenario flag → accused character. Compared with the culprit in `case.json`; a wrong accusation always gives grade **F** and the case penalty. |
| `evidence_sufficiency` | Condition for "the file was strong enough" (shown in the report). |
| `decision_rules` | Only rules whose `applies` is true count. `supported` true → full points; false → a mistake (listed unless `list_mistake` is false; optional `penalty` points). Conditions use the scenario and interaction condition language (`flag`, `decision`, `objective`, `evidence`, `finding`, `challenge`, `contradiction`, `all` / `any` / `not`). Rules judge whether a decision was backed by evidence, never which route was taken. |
| `objectives` | Only for scenarios that do not track objectives. Derived from the briefing; `tracked: false` lists an objective the case data cannot support, without scoring it. Optional objectives (`mandatory: false`) count half. |
| `outcomes` | Every ending of the scenario must have one. `class` is one of the outcome classes below; `score` (0–1) is the outcome category score; `impact` is `prevented`, `not_prevented` or `not_applicable`. A failure ending cannot use a class whose ceiling is above C. |

## Outcome classes and grade ceilings

| Class | Report label | Highest grade |
|---|---|---|
| `solved_strong` | Correct accusation, strong evidence | S |
| `solved_consequences` | Correct accusation, consequences not prevented | B |
| `solved_weak` | Correct accusation, insufficient evidence | C |
| `wrong_accusation` | Incorrect accusation | F |
| `cold_case` | Incomplete investigation — cold case | D |
| `preliminary` | Preliminary report filed (scenario has no accusation stage) | B — no shipped scenario uses it since Phase 9.1; kept for saves closed before then |

Final score = round(weighted category average × max score) − penalties (floor 0).
Grade = threshold grade for the percentage, then capped by the outcome class.
