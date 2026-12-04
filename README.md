# EXIT 404 V2.0 — Digital Detective Simulator

A cinematic cybercrime investigation game built with **Python + Streamlit**.

> **Current build:** Phase 9.2 — Universal Culprit Reveal (V2.0 final).
> All four cases can be solved with an evidence-backed accusation. After **every** ending of every case, whatever the
> result, the player can watch that case's culprit-reveal video and declassify the real culprit
> (`assets/videos/case_reveals/case_001.mp4` … `case_004.mp4`, included).
> See [`CURRENT_PROJECT_STATE.md`](CURRENT_PROJECT_STATE.md) for the release status, test results and known limitations.

---

## Requirements

- Python **3.10 or newer** (3.11+ recommended)
- pip
- VS Code (optional, with the Microsoft *Python* extension)

Third-party dependencies (`requirements.txt`):

| Package | Why |
|---|---|
| `streamlit` ≥ 1.42 | the game UI (keyed containers) |
| `pandas` ≥ 2.0, `numpy` ≥ 1.26 | Analysis Lab: loading, cleaning, statistics, anomaly detection (Phase 5) |
| `plotly` ≥ 5.20 | Analysis Lab interactive charts (without it the Lab draws static SVG charts) |

No remote images, fonts or CDNs are used — every asset and dataset is local.

## Installation

Open the extracted `exit404` folder in VS Code, then open a terminal (**Terminal → New Terminal**).

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

> If PowerShell blocks activation, run once:
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

In VS Code, press `Ctrl+Shift+P` → **Python: Select Interpreter** → choose the `.venv` interpreter.

> Upgrading from Phase 4? Re-run `pip install -r requirements.txt` — Phase 5 adds pandas, numpy and plotly.

## Verify the project

```bash
python verify_project.py
```

Checks configuration, folders, CSS files, JSON parsing, cross-reference validation of all data,
plays every possible path through every scenario (dead ends, unreachable endings), and runs the
automated tests. It also checks the culprit-reveal configuration and the four reveal videos (size, MP4 header and, if
`ffprobe` is installed, codec, resolution and duration). With the requirements installed it ends with `ALL CHECKS PASSED`.
If a reveal video were missing it would be reported as a `[WARN]` line, not a failure, because the game keeps working without it.

Run only the automated tests (437; the Plotly figure test is skipped if Plotly is not installed):

```bash
python -m unittest discover -s tests -v
```

## Run

```bash
streamlit run app.py
```

The app opens at <http://localhost:8501>. Stop it with `Ctrl+C`.

Progress is saved to `database/exit404.db`, which is created on first run. To use a different file, set
`EXIT404_DB_PATH` (PowerShell: `$env:EXIT404_DB_PATH="C:\path\exit404.db"`; macOS/Linux: `export EXIT404_DB_PATH=/path/exit404.db`).
To start a fresh career, close the app and delete or rename that file.

**Reveal videos:** place the supplied `case_001.mp4` … `case_004.mp4` in `assets/videos/case_reveals/`
(see the README in that folder), then run `python verify_project.py` to confirm them.

**Headless UI checks (no browser needed):**

```bash
python tools/qa/ui_clickthrough.py               # all 22 endings through the UI: reveal on each, own video, real culprit, nothing changed (supplied videos, read-only, hash-checked)
python tools/qa/ui_clickthrough.py --no-videos   # same, proving the game survives missing videos
python tools/qa/ui_progression.py                # unlocks, every screen × every case, save → restart → resume, damaged saves
```

These run the real `app.py` through a Streamlit stand-in (`tools/qa/st_standin.py`) on a temporary database.
They are not a substitute for opening the game in a browser.

---

## Screens

| Screen | Reached from | What it shows |
|---|---|---|
| **Intro** | First visit in a browser tab; *Replay Intro* on the Main Menu | Cinematic opening: encrypted transmission, masked investigator, terminal, EXIT 404 logo, *Press Enter to Begin* / *Skip Intro* |
| **Main Menu** | App start, *Menu* button | New Investigation, Continue, Case Library, Detective's Library, Player Profile, HQ; player card; priority case; system diagnostics |
| **Cybercrime Headquarters** | *HQ* tab, accepting a case | Player overview, rank progress (from the database), saved investigations with *Resume*, recent achievements and activity, active investigation, recent discoveries, division status, quick access |
| **Case Library** | *Cases* tab | Four case cards (cover, status, difficulty, codename, synopsis) with a progress strip (solved / completed / in progress, best grade, attempts, last save, *Resume*); classified cases unlock as earlier cases close |
| **Mission Briefing** | *Open Briefing*, *New Investigation* | Incident report, situation, objectives, evidence manifest (sealed items redacted), investigator, briefing officer, persons involved |
| **Player Profile** | *Profile* tab | Detective identity, rank card and ladder, XP to next rank, lifetime service record (cases, successes, failures, evidence, Lab, achievements, accuracy), case history, locked and unlocked achievements |
| **Detective's Library** | *Library* tab; *Learn the concept* / *Open case reference* links in the Vault, Analysis Lab and Investigation Console | Classified archive: Master Handbook (14 chapters) and four Case Books, search with topic and book filters, chapter index, reading view (sections, diagrams, terminology, field examples, detective's notes, applications), related concepts, related evidence (sealed until discovered), bookmarks, mark-as-read and reading progress, previous / next, *Return to …* the screen you came from, field cards |
| **Evidence Vault** | *Vault* tab, *Open Evidence Vault* in the console | Discovered evidence with ID, category, discovery step and source, description, examination status, importance and relevance; search, category, status and sort controls; inspection view (email / log / table / chat / record) with examination findings |
| **Analysis Lab** | *Lab* tab, *Open Analysis Lab* in the console | Case datasets (sealed until related evidence is found): preview with search/filter/sort, raw vs cleaned, cleaning report, missing values and duplicates, column profile, descriptive statistics, histograms, frequencies, correlation, anomaly detectors (logins, transactions), IP analysis, hourly activity, recurring times, clock offsets, merged event timeline, analytical challenges |
| **Interview Room** | *Interview* on a console contact | Character dossier (trust, relationship, reaction, revealed facts), transcript, conditional questions, follow-ups and evidence-based questions, statements, contradictions, relationships |
| **Investigation Console** | *Enter Investigation* (Briefing / HQ), *Continue* | Cinematic scene stage with character introductions, decision cards with feedback, mission status, evidence collected; tabs for the **Evidence Network**, **Investigation Map** and Case Log; cinematic ending screen with the **Case Evaluation Report** (grade, score, outcome, accuracy, category breakdown, discoveries, missed evidence, mistakes, recommended reading; the case explanation is sealed until the reveal) and, after every ending, **REVEAL THE CULPRIT** (Phase 9.2) |

Navigation and investigations use `st.session_state` (see `engines/navigation.py` and
`engines/investigation_session.py`). Career progress (XP, rank, achievements, case history) is written to
SQLite automatically. An investigation in progress is kept across sessions when you press *Save Investigation*,
and closed cases are saved automatically. The Library's bookmarks and reading progress are still session-only.

## Investigation engine

`engines/scenario_engine.py` runs data-driven, deterministic branching investigations from
`data/scenarios/*.json`: multiple routes, shared and optional scenes, hidden scenes unlocked by
conditions, decision effects (flags, counters, objectives, evidence, unlocks), conditional dialogue and
condition-based endings. Case 001 — The Midnight Breach is the full demonstration (13 scenes, 6
endings); Cases 002–004 run their existing scenario files on the same engine. The format is
documented in [`data/scenarios/README.md`](data/scenarios/README.md).

## Digital Analysis Lab

`engines/datasets.py` loads local CSV/JSON datasets **by file name only** from `data/datasets/`
(no paths, no `..`, no symlinks out of the folder, 5 MB / 100,000-row limits), validates them
against the schema in the case's analysis file and cleans them deterministically (trim, case
normalisation, multi-format timestamps, numeric coercion, missing-value placeholders, exact
duplicate removal). `engines/analysis_engine.py` holds reusable Pandas/NumPy analysis:
filters, search, sort, descriptive statistics, frequency, correlation, IP analysis, login and
transaction anomaly detectors, recurring times, gaps, clock offsets and timeline merging.

`data/analysis/<case_id>.json` declares each case's datasets, timeline and challenges.
Challenge answers are **never stored**: each challenge names a whitelisted analysis function and
the answer is computed from the dataset at runtime. Correct findings reveal vault findings and
apply flags, counters and evidence through the existing engines (the same ending-safety rule as
conversations). Wrong answers only record an attempt. Format: [`data/analysis/README.md`](data/analysis/README.md).
Datasets are regenerated deterministically with `python tools/generate_datasets.py`.

## Detective's Library

`data/library/*.json` holds the Master Handbook and one Case Book per case (format:
[`data/library/README.md`](data/library/README.md)). `engines/library.py` loads, indexes,
searches and validates the books; each chapter declares which evidence, findings, Lab
challenges, datasets and scenes it explains, so the Vault, the Analysis Lab and the
Investigation Console can open the right chapter. Bookmarks, read chapters and the
return path live in `st.session_state["library"]` (`engines/library_session.py`) and never
touch investigation state.

## Evaluation & scoring

When an investigation closes, `engines/scoring_engine.py` evaluates it once from the
investigation and interaction state. It scores six categories: evidence, Analysis Lab,
decisions, interviews, objectives and outcome. Category weights and outcome rules come from
`data/evaluation/<case>.json` (format: [`data/evaluation/README.md`](data/evaluation/README.md)).
The case's maximum score, wrong-accusation penalty and culprit come from `case.json`.
The grade (S–F) is capped by the outcome, so a wrong accusation or a cold case can never earn a
good grade. The result is stored in `st.session_state["evaluations"]` (`engines/evaluation_session.py`),
so rerenders and Library visits never change it.

## Progression, XP & persistence

Phase 8 adds a persistent career stored in a local SQLite database (`database/exit404.db`).
- **XP** is paid once for each eligible action: discovering evidence, revealing findings, solving Lab challenges, completing
  objectives, proving contradictions, decisions backed by evidence, a correct accusation and closing a case.
  Every reward has an idempotency key, so reopening evidence, replaying or navigating never pays twice.
  The completion reward comes from the stored Phase 7 evaluation (grade + outcome), so failed investigations earn less.
- **Ranks:** eight ranks from Trainee Detective to Master Detective. Promotion is automatic, rank never drops,
  and a toast announces each promotion.
- **Achievements:** 13 achievements, including First Blood, Evidence Hunter, Detail Detective, Digital Analyst,
  Sharp Mind, Perfect Investigation, Case Closer and Master Investigator. Each unlocks once, persists and grants a
  configurable XP reward. Locked achievements show their progress.
- **Save & resume:** *Save Investigation* in the console saves the full investigation, interactions and evaluation to a
  checksummed slot per case. *Resume* buttons appear on HQ, in the Case Library and on the briefing.
  Saves are validated against the scenario before loading, so a damaged save is rejected without touching the current game.
- **Screens:** HQ shows rank, XP, recent achievements and activity. The Profile shows full lifetime statistics,
  case history and achievements. The Case Library shows status, best grade, attempts, saves and unlock status.
- **Case unlocks:** Case 002 opens after Case 001 is closed, Case 003 after Cases 001 and 002, and Case 004 after
  001–003 (the "Close earlier cases to unlock this file" rule). Closing a case with any ending counts. A case the player
  has already played is never locked again, even if the rules are tightened later.

All values live in `data/progression/` (format: [`data/progression/README.md`](data/progression/README.md)).

## Culprit Reveal Cinematic

The culprit reveal is a **storytelling and educational feature, not a reward** (Phase 9.2). Every completed case lets
the player discover the truth, whether or not they solved it.

1. The investigation closes and the Phase 7 **Case Evaluation Report** appears with the result the player earned.
2. On **every** ending a panel offers **REVEAL THE CULPRIT**. Its wording follows the real outcome — *Case successfully
   resolved*, *Case closed · partially resolved* or *Case closed · unresolved* — and it names nobody. The report's
   case explanation, which names the culprit, is sealed until the reveal declassifies it. Nothing plays until the
   player clicks, and the button never appears while an investigation is still active.
3. The case-reconstruction video opens in a centred cinematic panel (about 72% of the content width, at most 850px,
   full width on phones), with native play/pause/scrub controls, the original aspect ratio, rounded corners, no
   autoplay and no automatic fullscreen.
4. **DECLASSIFY IDENTITY** shows the **real** culprit (from `case.json → solution.culprit_id` and `characters.json`) —
   after a wrong accusation too — then *What really happened* (`solution.explanation`), *Evidence that established it*
   (`solution.key_evidence`) and *Your investigation*: the player's ending, their accusation compared with the truth,
   why the outcome was successful, partial or unsuccessful, and the final grade. Streamlit's built-in player cannot
   tell the app when playback ends, so the player chooses when to declassify.
5. **Replay cinematic** restarts the video; **Return to Evaluation Report** closes the panel.

**What it never changes.** The ending, grade, score, accusation accuracy, XP, rank, achievements, objectives, saves, case
history and unlocks. The policy is data (`data/reveals/case_reveals.json → availability.policy = "any_completed_ending"`),
and any other policy, including the old success-only rule, is rejected by the loader.

**Video files.** `assets/videos/case_reveals/case_00N.mp4` for case `case_00N`. Only the open case's video is served,
only while its panel is open, and the files are never modified. A missing or damaged file shows a *Reconstruction
footage unavailable* panel instead. The game keeps working.

## Case resolutions (Phase 9.1)

Cases 002–004 used to end with a *Preliminary Report Filed*. Each now has a full investigation in the same style as
Case 001: scenes that establish facts, a hidden scene that opens only when the key facts connect to a person, a
consequence decision, an accusation and several endings. Every fact the scenes state comes from the existing case data,
datasets and solutions. No evidence item, character or accomplice was added, and no culprit changed.

| Case | Successful resolution needs | Consequence decision | Other endings |
|---|---|---|---|
| **002 — The Phantom Transaction** | the 214 refunds on `/v1/refunds/_debug` → the March test token `tk_test_77a` → *Whose Shortcut?* (the route sits in the refund service Victor Hale wrote; his team held the token) → accuse **Victor Hale** | hold or release the next settlement for the 214 listed accounts (₹1,30,00,000) | Right Name, Money Moved · A Name Without a File · Wrong Suspect (Dev Iyer or Priya Menon) · Phantom Still Paying |
| **003 — The 11:47 Mystery** | Dr. Varma's alibi tested (THEATRE-3 22:50–00:40; edits and mails from IT-04) → `ehr_cleanup` at 23:47 → server 132 s ahead, synced to an internal host → *Who Holds the Clock* (job, clock and cached credentials) → accuse **Owen Pereira** | preserve, resync and suspend the job — or just reset the clock | Right Name, Broken Clock · A Name Without a Mechanism · The Log Lied (accusing Dr. Varma) · The Clock Keeps Ticking |
| **004 — The Broken System** | syslog: `svc_tomas` pushed `4.2.1-k` to all 48 controllers → Junction 14 image (account still on its installation password) → the ransom note's inside-only serial number → *One Operator* → attribute to **Kestrel** | contain, preserve, restore the vendor's verified 4.2.1 and harden — or reflash without preserving, or pay | Paid in Full · Right Name, Wrong Recovery · A Name on a Note · The Name on the Account (accusing Tomás Reyes) · Red Light City |

Endings depend only on scene decisions, never on interview or Lab effects, as the engine's safety rule requires. The Interview
Room, Evidence Vault and Analysis Lab still raise the score and unlock evidence. Accusing Dr. Varma or Tomás Reyes is a
wrong accusation: the endings say why the audit log and the account name were misleading. The original scene, choice and
objective IDs are kept, so Library links still work, objective XP is never paid twice, and saves made before Phase 9.1 still
load (a closed one still shows its preliminary report; since Phase 9.2 it, too, offers the reveal).

## Project structure

```
exit404/
├── app.py                  # Entry point: page config, CSS, data, screen router
├── config.py               # Central settings: metadata, paths, theme, fonts, ranks, screens, flags
├── verify_project.py       # Self-check script
├── requirements.txt
├── CURRENT_PROJECT_STATE.md
├── .streamlit/config.toml  # Streamlit theme (Cyber-Noir palette)
├── screens/                # One module per game screen (render(ctx))
│   ├── intro.py      main_menu.py  headquarters.py  case_library.py  investigation.py
│   ├── vault.py      interview.py     lab.py
│   └── briefing.py   profile.py       detective_library.py
├── components/             # Reusable UI building blocks
│   ├── case_card.py        #   case cards (+ action button)
│   ├── character_card.py   #   character dossiers (full / compact)
│   ├── stats.py            #   stat tiles, XP bar, rank insignia & ladder, achievements
│   ├── mission.py          #   briefing banner, incident facts, objectives, evidence, discoveries
│   ├── navigation.py       #   top nav bar + navigation callbacks
│   ├── investigation.py    #   console: stage, dialogue, decision cards, mission status, endings
│   ├── graph_view.py       #   Evidence Network + Investigation Map renderer
│   ├── interactions.py     #   contacts, Interview Room, Evidence Vault, case notes
│   ├── lab.py              #   Analysis Lab cards, cleaning report, challenges, verdicts
│   ├── library.py          #   Library archive cards, chapter view, learn-the-concept links
│   ├── evaluation.py       #   Case Evaluation Report (header, breakdown, evidence review)
│   ├── progression.py      #   rank card, lifetime stats, case history, notices, save/resume controls
│   ├── achievements.py     #   achievement cards and grids
│   ├── reveal.py           #   Phase 9: REVEAL THE CULPRIT prompt, cinematic panel, identity card
│   ├── lab_charts.py       #   Plotly chart rendering (SVG fallback)
│   ├── intro.py            #   cinematic intro markup + Enter-key bridge
│   ├── ui.py               #   chips, difficulty pips, headings, empty states, date formatting
│   ├── assets.py           #   local asset → data URI helpers
│   ├── styles.py           #   CSS bundle + embedded fonts + theme variables
│   └── layout.py           #   Phase 1 shell: status bar, hero, diagnostics, footer
├── engines/                # Pure-Python logic (no Streamlit imports)
│   ├── data_loader.py      #   loads & indexes all JSON data
│   ├── validator.py        #   schema + cross-reference validation
│   ├── navigation.py       #   screen routing on session state
│   ├── scenario_engine.py  #   branching investigation engine, validation, path explorer
│   ├── conditions.py       #   JSON condition language
│   ├── investigation_state.py   # per-playthrough state (serialisable)
│   ├── investigation_session.py # investigations in session state (used by the UI)
│   ├── evidence_network.py #   evidence graph from real investigation data (no leaks)
│   ├── route_graph.py      #   investigation map graph + layouts
│   ├── intro.py            #   intro plays once per browser session
│   ├── dialogue_engine.py  #   Phase 4: characters, topics, trust, statements, contradictions
│   ├── evidence_vault.py   #   Phase 4: vault listing, search/filter, examination, findings
│   ├── interaction_*.py    #   state, conditions, session glue, validator (ending-safety rule)
│   ├── datasets.py         #   Phase 5: safe dataset access, schema validation, profiling, cleaning
│   ├── analysis_engine.py  #   Phase 5: statistics, detectors, IP/time analysis, timeline (Pandas/NumPy)
│   ├── analysis_lab.py     #   Phase 5: case lab config, computed challenge answers, grading
│   ├── lab_session.py  lab_validator.py  chart_specs.py  chart_render.py
│   ├── library.py          #   Phase 6: books, chapters, search, cross-references, validation
│   ├── library_session.py  #   Phase 6: bookmarks, reading progress, return path (session state)
│   ├── scoring_engine.py   #   Phase 7: generic evaluation, grades, outcome ceilings, validation
│   ├── evaluation_session.py # Phase 7: evaluate once per playthrough, stored in session state
│   ├── database.py         #   Phase 8: SQLite connection, numbered migrations, transactions
│   ├── xp_engine.py        #   Phase 8: rank table, reward table, eligible XP actions
│   ├── achievement_engine.py # Phase 8: achievement definitions, conditions, validation
│   ├── progression_engine.py # Phase 8: ProgressStore — records attempts, pays XP, ranks, achievements, stats
│   ├── save_manager.py     #   Phase 8: checksummed save slots, validation, restore
│   ├── progression_session.py # Phase 8: Streamlit glue — sync, notices, unlocks, save/resume callbacks
│   ├── reveal_engine.py    #   Phase 9/9.2: reveal policy (any completed ending), video lookup (header only), culprit identity, case truth, validation
│   ├── reveal_session.py   #   Phase 9: reveal stages per playthrough (stale-click and replay safe)
├── tools/generate_datasets.py  # deterministic generator for the Phase 5 datasets
├── tools/qa/               # Phase 9 headless UI click-through checks (Streamlit stand-in, temporary database)
├── tests/                  # unittest suite (437 tests): engine, maps, intro, dialogue, vault, datasets, analysis, lab, library, scoring, XP, progression, achievements, saves, reveal, Phase 9 integration, Phase 9.1 case resolutions, Phase 9.2 universal reveal
│   ├── case_paths.py       #   authored paths to every ending of Cases 002–004 (shared with tools/qa)
│   └── fixtures/           #   the original schema 1.x scenarios of Cases 002–004 (engine legacy-support tests)
├── docs/screenshots/       # screenshots (01–46; 40–46 = culprit reveal, 44–46 = Phase 9.2)
├── pages/                  # Reserved (Streamlit multipage dir; intentionally empty)
├── data/
│   ├── cases/case_00N/     #   case.json + evidence.json (001–004)
│   ├── interactions/       #   Phase 4 conversations per case (format: interactions/README.md)
│   ├── analysis/           #   Phase 5 Analysis Lab per case (format: analysis/README.md)
│   ├── library/            #   Phase 6 Master Handbook + Case Books (format: library/README.md)
│   ├── evaluation/         #   Phase 7 scoring rules per case (format: evaluation/README.md)
│   ├── progression/        #   Phase 8 ranks, XP rewards, achievements, rules (format: progression/README.md)
│   ├── reveals/            #   reveal availability policy + case → video mapping (format: reveals/README.md)
│   ├── scenarios/          #   branching scenario per case (format: scenarios/README.md)
│   │   └── layouts/        #   display-only map positions (Investigation Map)
│   ├── characters/         #   character roster
│   ├── handbooks/          #   field handbook
│   ├── player/             #   default player profile
│   └── datasets/           #   local CSV datasets analysed in the Lab
├── assets/
│   ├── backgrounds/        #   skyline, case covers, investigator room, ops room, noise (SVG)
│   ├── characters/         #   character portraits (SVG)
│   ├── icons/              #   UI and achievement icons (SVG)
│   ├── fonts/              #   Tektur, Jura, Outfit, IBM Plex Mono (WOFF) + licences
│   ├── videos/case_reveals/ #  Phase 9 culprit reveal videos case_001–004.mp4 (supplied separately)
│   ├── evidence/  sounds/  #   reserved for later phases
├── styles/                 # main, layout, components, screens, investigation, graphs, interactions, lab, library, evaluation, progression, reveal, intro,
│                           # animations, typography (font authority), responsive
├── database/               # exit404.db — SQLite progress database (created on first run, git-ignored)
└── reports/                # reserved for generated reports
```

## Theme — Dark Cinematic Cyber-Noir

| Token          | Hex       | Use                         |
|----------------|-----------|-----------------------------|
| Midnight Navy  | `#0B1020` | App background              |
| Deep Slate     | `#151E32` | Panels                      |
| Raised Slate   | `#1D2940` | Cards                       |
| Electric Blue  | `#2389FF` | Primary actions             |
| Cyber Cyan     | `#18C8D9` | Highlights, OK states       |
| Alert Red      | `#F05252` | Alerts, suspects            |
| Signal Amber   | `#E6AA48` | Warnings, rank, difficulty  |
| Soft White     | `#E8EEF7` | Text                        |

Colours live in `config.THEME` and are injected as CSS variables (`--electric-blue`, etc.).

**Typography (Phase 3.1):** four roles, all embedded locally.

| Role | Preferred | Bundled now | Used for |
|---|---|---|---|
| Display | Orbitron | Tektur | Logo, major titles, cinematic headings |
| Interface | Rajdhani | Jura | Navigation, buttons, interface headings, labels |
| Body | Sora | Outfit | Dialogue, narration, descriptions |
| Mono | IBM Plex Mono | IBM Plex Mono | Terminal text, IPs, timestamps, logs, evidence IDs |

Orbitron, Rajdhani and Sora were not available offline at build time. Drop their files into
`assets/fonts/` and they are used automatically (see `assets/fonts/README.md`).

## Data model

| File | Key | References |
|------|-----|-----------|
| `data/cases/<id>/case.json` | `case_id` | `scenario_id`, `characters[]`, `evidence_ids[]`, `solution.culprit_id`, `cover_asset` |
| `data/cases/<id>/evidence.json` | `evidence[].evidence_id` | `linked_characters[]`, `dataset_file` |
| `data/scenarios/*.json` | `scenario_id` | `case_id`, speakers, evidence, scenes, choices, objectives, endings (see `data/scenarios/README.md`) |
| `data/characters/*.json` | `characters[].character_id` | `appears_in[]`, `portrait_asset` |
| `data/handbooks/*.json` | `handbook_id` | — |
| `data/interactions/<case>.json` | `case_id` | characters, topics, statements, contradictions, relationships (see `data/interactions/README.md`) |
| `data/cases/<id>/examinations.json` | `case_id` | evidence views, findings, vault metadata |
| `data/evaluation/<case>.json` | `case_id` | weights, accusation flags → characters, decision rules, outcome class per ending, derived objectives (see `data/evaluation/README.md`) |
| `data/library/<book>.json` | `book_id` | `case_id`; chapter links to evidence, findings, challenges, datasets (`case:id`), scenes (`case:id`) (see `data/library/README.md`) |
| `data/analysis/<case>.json` | `case_id` | datasets (file, schema, unlock condition, detector parameters), timeline, challenges (see `data/analysis/README.md`) |
| `data/player/profile.json` | `player_id` | `rank_id` (→ `config.RANKS`), `active_case_id`, achievement `icon` |

To add a case: create `data/cases/case_005/` with `case.json` and `evidence.json`, add its
scenario, characters and a cover in `assets/backgrounds/`, then run `python verify_project.py`.

---

All characters, companies and events are fictional.

## Known limitations

- **What the ending screen can still show before the reveal.** Nothing on the ending screen *identifies* the real culprit
  before *Declassify Identity*: the case explanation is sealed and the reveal prompt names nobody. People are still named as
  part of the player's own investigation record, as before Phase 9.2: the report header and ending text name the person the
  player *accused*; the interview breakdown names people in proven contradictions; the Evidence Network lists discovered
  people as "Person of interest"; and Case 004's alias "Kestrel" appears in its briefing objective. Checked on every wrong
  and cold-case ending. If the reveal is switched off (`config.FEATURES["enable_culprit_reveal"]`), the report shows the
  explanation as it did in Phase 7.
- **The reveal is not remembered.** Its open/declassified state lives in the browser session; after a restart the player
  clicks *Reveal the Culprit* again. This is deliberate: it keeps the reveal out of saves and progression.
- **Identity is revealed by a click, not at the end of the video.** Streamlit's native player does not report when
  playback finishes.
- **Offline mode locks later cases.** If the progress database cannot be opened, only Case 001 can be played that session,
  because unlocks come from the database.
- **No login, multiplayer or leaderboard.** There is one local player per database file, with no accounts, sign-up, online
  multiplayer, global leaderboard or cloud sync. Library bookmarks are session-only;
  *Against the Clock* is disabled until investigation timing exists.
- **Investigation map layout.** Only Case 001 has a hand-placed Investigation Map layout; Cases 002–004 use the automatic layout.
- **Tested headless.** The release was tested with automated tests, a Streamlit stand-in and static Chrome renders, not a
  live Streamlit session. See `CURRENT_PROJECT_STATE.md`.
