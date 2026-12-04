# Progression data (Phase 8)

These four files configure XP, ranks, achievements and progression rules. All values can be changed
without touching code. `python verify_project.py` validates them (`engines/validator.py → _validate_progression`).

| File | Contents |
|---|---|
| `ranks.json` | The rank ladder, in order. The first rank must start at 0 XP. IDs must be unique and thresholds strictly increasing. Add ranks by appending entries. |
| `xp_rewards.json` | XP paid for each eligible action, plus the case-completion reward by grade and outcome. All values are non-negative integers. |
| `achievements.json` | Achievements: `achievement_id`, `name`, `description`, `icon`, `xp` (reward), `condition` and an optional `enabled`. |
| `progression.json` | Player ID, what counts as a *successful* investigation, case-unlock rules and the history length. |

## Ranks

| # | Rank | XP |
|---|---|---|
| 1 | Trainee Detective | 0 |
| 2 | Junior Investigator | 300 |
| 3 | Field Investigator | 900 |
| 4 | Cyber Detective | 1,700 |
| 5 | Senior Cyber Detective | 2,600 |
| 6 | Special Investigation Officer | 3,600 |
| 7 | Elite Cyber Investigator | 4,400 |
| 8 | Master Detective | 5,200 |

Perfect play of all four cases earns about 5,400 XP. A perfect Case 001 alone reaches rank 5, and Master
Detective requires strong play across every case. Rank is computed from total XP and **never drops**: replaying
a case cannot lower it, and lowering a threshold later never demotes anyone (`RankTable.resolve`).
`config.RANKS` is loaded from this file, so earlier screens use the same ladder.

## XP rules and idempotency keys

Every reward is written to `xp_ledger` with a `UNIQUE (player_id, action_key)` constraint, so it is paid **once per player**.
Reopening evidence, replaying a case, navigating or refreshing pays nothing again. Incorrect actions have no reward key.

| Action | Key | Reward (`xp_rewards.json`) |
|---|---|---|
| Evidence discovered | `evidence:<evidence_id>` | `critical` / `standard` |
| Finding revealed | `finding:<finding_id>` | by significance: `key` / `supporting` / `context` |
| Lab challenge solved | `challenge:<challenge_id>` | `first_try` / `after_retry` |
| Objective completed | `objective:<case>:<objective>` | `objective_completed` |
| Contradiction proven | `contradiction:<case>:<id>` | `contradiction_proven` |
| Decision backed by evidence | `decision:<case>:<rule>` | `decision_supported` (from the Phase 7 decision review) |
| Correct accusation | `accusation:<case>` | `correct_accusation` |
| Case completion | `completion:<case>:<value>` | `case_completion.grade[G] + outcome_bonus[class]` |
| Achievement reward | `achievement:<achievement_id>` | the achievement's `xp` |

The completion reward comes from the **stored Phase 7 evaluation** (grade and outcome class); the Phase 7 scoring is not changed.
A failed investigation (wrong accusation, cold case, grade F) earns little or nothing. If a replay earns a better result,
only the difference is paid. A worse replay pays nothing and never takes XP away.

## Achievements

Conditions are `{"metric": <name>, "gte": <number>}`. Metrics are computed from the database:

`always`, `cases_completed`, `cases_successful`, `evidence_discovered`, `evidence_examined`, `findings_revealed`,
`challenges_solved`, `contradictions_proven`, `correct_accusations`, `cases_no_missed_critical`,
`best_grade_index` (F=0 … S=5), `s_grades`, `rank_index` (1-based).

Icons must be one of the existing local SVGs: `ach_badge`, `ach_case`, `ach_clock`, `ach_eye`, `ach_network`, `ach_shield`.
`ach_against_clock` is kept with `"enabled": false` because the game does not track investigation time yet.
Its ID is reserved so that turning it on later is a data change only.

## Successful investigations and case unlocks

A completed attempt counts as **successful** when its outcome class is not listed in `success.exclude_outcomes` and its grade
is at least `success.min_grade`. A case shows **Solved** when an attempt named the right suspect, **Completed** when it was
successful without an accusation stage, and **Closed · unsuccessful** otherwise.

`case_unlocks` implements the existing Case Library rule "Close earlier cases to unlock this file". A case listed there opens
once every case in `requires_completed` has a completed attempt. Cases that are already open in `case.json` are never locked.

## Database

| Item | Value |
|---|---|
| File | `database/exit404.db` (created on first run, git-ignored) |
| Override | environment variable `EXIT404_DB_PATH` (tests and `verify_project.py` use temporary files) |
| Schema version | 2 (`schema_migrations` table, mirrored in `PRAGMA user_version`) |
| Migration 1 | `players`, `xp_ledger`, `rank_history`, `achievements_unlocked`, `evidence_log`, `examination_log`, `lab_log`, `case_attempts` |
| Migration 2 | `saves` (one slot per player and case; JSON payload with a SHA-256 checksum and a payload version) |

Migrations are numbered and applied in order inside a transaction. Existing data is never dropped. Foreign keys, CHECK
constraints, UNIQUE keys and indexes guard against duplicates and invalid values. Each sync is written in a single
`BEGIN IMMEDIATE` transaction and rolls back completely on error. If the file is unreadable, the game keeps running from
session state and shows an "offline" notice. The file is never deleted or overwritten.
