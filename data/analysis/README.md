# Analysis Lab files (`data/analysis/<case_id>.json`)

One file per case. It declares the case's datasets, the event timeline and the
analytical challenges. `python verify_project.py` validates every file and checks
that each answer can be computed from the data.

```json
{
  "schema_version": "1.0",
  "case_id": "case_001",
  "title": "…",
  "datasets": { "<dataset_id>": { … } },
  "timeline": { … },
  "challenges": [ { … } ]
}
```

## Datasets

```json
"auth": {
  "file": "case_001_auth_gateway.csv",
  "title": "Authentication gateway",
  "description": "What the player is looking at.",
  "kind": "auth_log",
  "id_column": "event_id",
  "time_column": "timestamp",
  "requires": {"evidence": "ev_001_auth_log"},
  "locked_hint": "Sealed dataset — released when related evidence enters your case file.",
  "columns": {
    "timestamp": {"type": "datetime", "description": "Gateway clock (IST)"},
    "user": {"type": "category", "normalize": "lower"},
    "location": {"type": "category", "missing": "unknown"}
  },
  "params": { … }
}
```

| Field | Meaning |
|---|---|
| `file` | A plain file name in `data/datasets/`: letters, digits, `_`, `-`, ending in `.csv` or `.json`. Paths, `..`, hidden files and symlinks out of the folder are refused. Limits: 5 MB, 100,000 rows. |
| `kind` | Free label shown on the dataset card (`auth_log`, `transactions`, `network`, …). |
| `id_column` / `time_column` | Record ID and the timestamp used for sorting, the timeline and hourly charts. Rows whose timestamp cannot be parsed are dropped during cleaning (and reported). |
| `requires` | Condition (scenario + interaction + `challenge` leaves). The dataset is sealed until true. Sealed datasets show only the `locked_hint`, never their title or file. |
| `columns` | Schema. `type`: `id`, `datetime`, `date`, `category`, `text`, `number`, `ip`. `normalize`: `lower` / `upper`. `missing`: placeholder for empty categorical cells. `formats`: explicit timestamp formats tried in order (default: `%Y-%m-%d %H:%M:%S`, `%d/%m/%Y %H:%M:%S`, `%Y-%m-%dT%H:%M:%S`, `%Y-%m-%d`). |
| `params.detector` | Anomaly detector: `{"type": "login", …}` → `analysis_engine.login_anomalies`, `{"type": "transactions", …}` → `analysis_engine.transaction_anomalies`. All other keys are passed as parameters. |
| `params.ip` | `user_col`, `result_col`, `fail_values` for the IP analysis table. |
| `params.frequency_columns`, `correlation_columns`, `amount_column`, `hourly_by` | Defaults for the Statistics and Patterns tabs. |

**Cleaning** (in this order): trim whitespace → normalise case → drop exact duplicate rows → parse
timestamps / numbers → fill missing placeholders → drop rows without a usable timestamp → sort.
The raw export is never changed; the Lab shows both.

## Timeline

```json
"timeline": {
  "title": "01:15 – 02:35 · the breach window",
  "start": "2026-11-14 01:15:00", "end": "2026-11-14 02:35:00",
  "sources": [
    {"dataset": "auth", "lane": "Gateway", "label_columns": ["user", "event", "result"],
     "filters": [{"column": "event", "op": "ne", "value": "heartbeat"}], "severity_column": "level"}
  ]
}
```

Only datasets the player has unlocked contribute to the timeline.

## Challenges

```json
{
  "challenge_id": "c001_exit_ip",
  "title": "Find the spray source",
  "skill": "Access analysis",
  "dataset": "auth",
  "kind": "choice",
  "question": "Which source IP produced the most failed logins?",
  "answer":  {"fn": "top_value", "dataset": "auth", "column": "source_ip",
              "filters": [{"column": "result", "op": "eq", "value": "failed"}]},
  "options": {"fn": "ranked_values", "dataset": "auth", "column": "source_ip", "n": 4},
  "alternatives": [{"spec": {…}, "message": "Feedback when the player's answer equals this other computed value"}],
  "requires": {"challenge": "c001_clean_count"},
  "locked_hint": "…",
  "hint": "Shown after a wrong attempt.",
  "explanation": "{answer} failed against many accounts…",
  "effects": {"add_counters": {"leads": 1}},
  "reveal_findings": [["ev_001_auth_log", "f_001_exit"]]
}
```

**The correct answer is never written in the file.** `answer` names a whitelisted analysis
function; the answer is computed from the cleaned dataset when the challenge is graded.

| `kind` | Player input | Matching |
|---|---|---|
| `numeric` | number (commas, ₹ allowed) | within `tolerance` |
| `choice` | one of the computed `options` | case-insensitive |
| `text` | free text | case-insensitive, trimmed |
| `select_records` | multiselect over `candidates` (`filters`, `label_columns`) | exact set of record IDs |

**Analysis functions** (`fn`): `count_rows`, `sum`, `top_value`, `ranked_values`, `distinct`,
`minutes_between`, `count_flagged`, `flagged_ids`, `record_ids`, `values_after_reference` (join
with another dataset), `common_public_values` (intersection across datasets), `recurring_minute`,
`clock_offset`, `first_value`. Most accept `filters`; `cleaned: false` uses the raw export (for
"you counted the duplicates" alternatives).

**Filters**: `{"column", "op", "value"}` with `op` in `eq`, `ne`, `in`, `not_in`, `contains`,
`gte`, `lte`, `gt`, `lt`, `between`, `isnull`, `notnull`. Timestamp columns accept
`"YYYY-MM-DD HH:MM:SS"` strings.

**Effects** follow the Phase 4 ending-safety rule: only `set_flags`, `add_counters`,
`unlock_scenes` and `unlock_evidence`; never a flag, counter or objective read by an ending
condition; flags and counters must already exist in the scenario. `reveal_findings` reveals
vault findings through `ExaminationEngine.grant_finding` (the finding's own `requires` still
apply, its effects apply once, and contradictions are detected as usual).

**Wrong answers** never change the investigation: they only add an attempt record and show
feedback (an `alternatives` message, "too high / too low", or which records are missing/extra).
