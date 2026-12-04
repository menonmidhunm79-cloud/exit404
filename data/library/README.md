# Detective's Library books (`data/library/*.json`)

One file per book: exactly one **master** handbook and one **case** book per case.
`python verify_project.py` validates every book, checks every link, and fails if any
evidence item, examination finding, Analysis Lab challenge or Lab dataset has no chapter.

## Book

```json
{
  "schema_version": "1.0",
  "book_id": "case001_book",
  "kind": "case",                 // "master" or "case"
  "case_id": "case_001",          // case books only; null for the master handbook
  "title": "Case Book 001 — The Midnight Breach",
  "subtitle": "…",
  "description": "…",
  "file_code": "LIB-CB-001",      // shown on the archive card
  "classification": "CASE FILE · OPERATION NIGHTFALL",
  "chapters": [ … ]
}
```

Books are shown in this order: the master handbook, then case books by case number.
Chapters keep the order of the file (that is the previous / next order).

## Chapter

```json
{
  "chapter_id": "cb001_gateway_log",          // unique across the library; lowercase, digits, _
  "title": "Reading the Settlement Gateway Log",
  "category": "Logs & Time",
  "reading_minutes": 4,                         // optional; estimated from length if missing
  "intro": "Short introduction.",
  "sections": [{"heading": "…", "body": "…", "points": ["…", "…"]}],
  "diagram": {"kind": "flow", "title": "…", "steps": [{"label": "…", "detail": "…"}]},
  "terms": [{"term": "…", "definition": "…"}],
  "examples": [{"title": "…", "body": "…"}],
  "detective_notes": ["…"],
  "applications": [{"case_id": "case_001", "text": "…"}],
  "related_chapters": ["mh_logs", "cb001_takeover"],
  "links": {
    "evidence":   ["ev_001_auth_log"],
    "findings":   ["f_001_exit"],
    "challenges": ["c001_exit_ip"],
    "datasets":   ["case_001:auth"],
    "scenes":     ["case_001:server_logs"]
  },
  "tags": ["authentication log", "SIEM"]
}
```

| Field | Rules |
|---|---|
| required | `chapter_id`, `title`, `category`, `intro`, `sections`, `terms`, `examples`, `detective_notes`, `applications` (non-empty) |
| `category` | one of: Foundations, Identity & Access, Networks, Logs & Time, Digital Forensics, Social Engineering, Financial Crime, Data Analysis, Systems & Infrastructure, Response & Method |
| `sections` | each needs a `heading` and a `body` and/or `points` |
| `diagram` | optional. `flow` and `layers` need ≥ 2 `steps`; `compare` needs `left` and `right` (`title`, `points`) |
| `applications` | `case_id` must exist; inside a case book it must be that book's case (or null) |
| `related_chapters` | must exist; a chapter cannot list itself |
| `links` | **how the game finds the chapter.** Evidence and finding IDs as in the case files, challenge IDs as in `data/analysis/`, datasets and scenes as `case_id:id`. Case books may only link to their own case |

## How links are used

| Where | What is shown | Uses |
|---|---|---|
| Evidence Vault — inspection | **Learn the concept**: case-book chapters (OPEN CASE REFERENCE), then Master Handbook chapters (LEARN THE CONCEPT) | `evidence` + every finding revealed so far |
| Evidence Vault — examination result | **Related handbook chapter** for the finding just revealed | `findings` |
| Analysis Lab — dataset card | **Related handbook chapters** | `datasets` |
| Analysis Lab — challenge card (open or solved) | **Learn the concept** | `challenges` |
| Investigation console — sidebar | **Case reference** for the current scene, or the case book | `scenes` |
| Library chapter view | Related evidence (sealed until discovered), Inspect in the Vault | `evidence` |

## Writing guidelines

- Case books explain **method** and what each record contains. They must not name culprits,
  state conclusions, or print Analysis Lab answers (a test checks the answers).
- Facts must match the case, evidence, scenario and dataset files.
- Keep paragraphs short; prefer points, terms, examples and diagrams.
