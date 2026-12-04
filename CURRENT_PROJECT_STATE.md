# EXIT 404 V2.0 — Current Project State

**Last updated:** 3 December 2026
**Current phase:** Phase 9.2 — Universal Culprit Reveal ✅
**Roadmap:** all phases implemented (1–9, plus 9.1 and 9.2). No further phase is planned.

---

## Phase 9.2 — Universal Culprit Reveal (mandatory availability correction)

### Release status — read this first
| Item | Status |
|---|---|
| Automated tests | ✅ 437 run, 436 passed, 1 skipped (Plotly not installed in the build environment), 0 failures |
| `verify_project.py` | ✅ 82 checks OK (reveal policy `any_completed_ending`, all four videos). ❌ "streamlit not installed" (build environment only). ⚠️ "plotly not installed" |
| `python -m compileall -q .` | ✅ clean |
| Headless UI click-throughs (Streamlit stand-in) | ✅ 414/414 reveal with the supplied videos · 366/366 with no videos · 70/70 progression/save/unlock/all screens |
| Static Chrome renders (real CSS, real video) | ✅ failure prompt, truth panel after a wrong accusation, phone layout (screenshots 44–46); no horizontal overflow |
| **Live Streamlit browser session** | ❌ **not performed** — Streamlit cannot be installed in the build environment (no network). Run `streamlit run app.py` locally |
| Release ZIP | ✅ `EXIT404_V2_2_Final.zip` extracted into a new directory and fully re-tested there (results below) |

### Design decision
The culprit reveal is a **storytelling and educational feature, not a reward**. Every completed case lets the player
discover the truth, whether or not they solved it. This reverses the Phase 9 / 9.1 rule, which offered the reveal only after a
successful resolution (`success` ending + `solved_strong` + correct accusation).

### What changed
- **Policy as data.** `data/reveals/case_reveals.json` now holds `availability.policy = "any_completed_ending"` (schema 2.0)
  instead of the success-only `eligibility` block. The loader accepts only that policy and rejects the old block, so
  performance gating cannot be re-enabled by editing data.
- **Availability** (`engines/reveal_session.available_run`): offered when the current investigation has reached a terminal
  ending and the case has a mapped video — nothing else. Grade, score, accusation accuracy, outcome and objectives play no part.
  Never offered while an investigation is active. Stale clicks from an earlier run are still refused.
- **Outcome-aware prompt** (`components/reveal.prompt_html`): *Case successfully resolved — The truth has been uncovered*
  (success) · *Case closed · partially resolved — See what really happened* (partial, amber) · *Case closed · unresolved —
  Discover the truth* (failure, red). It names nobody.
- **The truth, after Declassify Identity** (`components/reveal.truth_html`, `engines/reveal_engine.case_truth`): the real
  culprit's identity card, *What really happened* (`solution.explanation`), *Evidence that established it*
  (`solution.key_evidence` titles), and *Your investigation*: the player's ending and outcome, their accusation compared with
  the truth (e.g. "You named Dr. Nisha Varma. The evidence established Owen Pereira instead."), the outcome note from the
  evaluation rules explaining why it was successful, partial or unsuccessful, and the final grade with "Watching the reveal
  does not change your result."
- **Explanation sealed on the evaluation screen.** The Phase 7 report's *Final case explanation* names the real culprit, so
  while the reveal is available the report shows a sealed placeholder and the explanation is declassified inside the reveal.
  With the reveal switched off (`config.FEATURES["enable_culprit_reveal"] = False`) the report shows it as in Phase 7.
- Unchanged: the four videos (hashes verified), the centred cinematic panel, native controls, no autoplay, no automatic
  fullscreen, Replay, Return to Evaluation Report, every ending, all scoring, XP, achievements, saves and unlocks.

### Evaluation integrity
The reveal only reads the evaluation. `tests/test_universal_reveal.py` plays all **22 endings** (6 + 5 + 5 + 6) with a
progress database, saves, runs the complete reveal (open → declassify → replay → close), re-syncs and autosaves, and compares
before/after: the investigation state, the evaluation (ending, grade, score, accusation accuracy), the XP ledger and total, the
rank, achievements and **every row of** `case_attempts`, `saves`, `rank_history`, `evidence_log`, `examination_log` and
`lab_log`. All identical; re-syncing pays 0 XP. The reveal state is session-only and never saved.

### Tests added or changed
- **New `tests/test_universal_reveal.py` (8 tests):** 22 endings across 4 cases; success, partial and failure all offer the
  reveal (all five outcome classes); each case loads only its own video; the reveal always names the real culprit and
  mechanism from `case.json`; missing videos still allow the whole reveal; the integrity test above; a wrong accusation keeps
  its F and penalty after the reveal; resume after a reveal restores the same closed case.
- **`tests/test_case_resolutions.py`:** wrong accusations stay F but reveal the real culprit (not the accused); every terminal
  ending of every case offers the reveal (22); active investigations never offer it, checked at every step of each case's
  route; a legacy preliminary save now offers it.
- **`tests/test_reveal.py`:** policy tests rewritten — every ending qualifies; performance fields ignored; only a missing
  ending or an unmapped case is refused; the old success-only config and unknown policies are rejected; stale-run, restart and
  forged-session protections kept and extended (forged entries for another run, an unknown stage or an active investigation
  are ignored).
- Mutation checks: restoring a success-only gate fails 55 tests; making the reveal alter the objectives fails 22.
- **QA:** `tools/qa/ui_clickthrough.py` now runs one complete check routine on all 22 endings through the UI: no button at
  any step of the active investigation; button and outcome-aware prompt on the ending; explanation sealed; the case's own
  MP4 (no autoplay) or the missing-video slate; real culprit, explanation, key evidence and *Your investigation* after
  declassifying (with the wrong-accusation contrast); replay; evaluation, XP and investigation state identical before and
  after. `tools/qa/ui_progression.py`: the replayed wrong-suspect ending now offers the reveal, declassifies Sam Okoro and
  changes no XP.

### Files
**Changed:** `data/reveals/case_reveals.json`, `engines/reveal_engine.py`, `engines/reveal_session.py`, `components/reveal.py`,
`styles/reveal.css`, `screens/investigation.py` (explanation sealed while the reveal is available), `verify_project.py`
(reveal line), `tests/test_reveal.py`, `tests/test_case_resolutions.py`, `tools/qa/ui_clickthrough.py`,
`tools/qa/ui_progression.py`, docs (`README.md`, this file, `data/reveals/README.md`, `assets/videos/case_reveals/README.md`).
**New:** `tests/test_universal_reveal.py`, `docs/screenshots/44–46`.
**Unchanged:** all case, scenario, evaluation, progression, interaction, Lab and Library data; scoring, XP, achievement, save
and scenario engines; the four videos.

### Testing results (exact)
- `python -m unittest discover -s tests -v`: **437 tests: 436 passed, 1 skipped** (`plotly not installed`), 0 failures, 0 errors.
- `python verify_project.py`: 82 `[ OK ]`; `[FAIL] streamlit not installed`; `[WARN] plotly not installed`.
- `python -m compileall -q .`: clean.
- `tools/qa/ui_clickthrough.py`: **414/414** (supplied videos, hashes unchanged) · `--no-videos`: **366/366** ·
  `tools/qa/ui_progression.py`: **70/70**.
- **Release check:** `EXIT404_V2_2_Final.zip` (338 entries; no `__pycache__`, `.pyc`, virtual environment, database or
  test-generated files) was extracted into a brand-new directory and everything above was re-run from that copy with identical
  results: 437 tests (436 passed, 1 skipped), compileall clean, `verify_project.py` 82 OK with the same FAIL/WARN lines,
  click-throughs 414/414, 366/366 and 70/70. The four videos passed `sha256sum -c` there before and after the QA runs, and
  afterwards `database/` held only `.gitkeep`.

### Known limitations
- **No live browser session** (see the table above).
- **Names still shown as investigation records.** Before *Declassify Identity* nothing identifies the real culprit, but the
  report header and ending text name the person the player accused, the interview breakdown names people in proven
  contradictions, the Evidence Network lists discovered people as "Person of interest", and Case 004's briefing objective
  mentions the alias "Kestrel" — as before Phase 9.2. Checked on every wrong and cold-case ending.
- **The reveal is not remembered** across restarts (session-only by design, so it never touches saves or progression).
- **Identity declassified by a click**, because the native player does not report the end of playback.
- The videos are supplied assets and were not modified. Five frames sampled from each show details of that case's real attack
  (e.g. the MFA reset and contractor account, `tk_test_77a`, the NTP skew, `svc_tomas` and its default password); they were not
  reviewed second by second. The declassified identity, explanation and evidence always come from `case.json`, whatever the video shows.
- Earlier limitations still apply: offline mode plays Case 001 only; automatic map layout for Cases 002–004; interviews for
  Cases 001–002 only; no login, multiplayer, leaderboard or cloud sync; Library bookmarks session-only; *Against the Clock*
  disabled.

### Remaining defects
None known. The only open item is the live browser check.

---

## Phase 9.1 — Final Gameplay Completion & Release Corrections

> Reveal policy superseded by Phase 9.2 (above): passages below that say the reveal appears only after a successful
> resolution, or that partial, cold-case, wrong-accusation or preliminary endings never reveal, describe the 9.1 build. The
> test numbers in this section are the 9.1 build's.

### Release status — read this first
| Item | Status |
|---|---|
| Automated tests | ✅ 427 run, 426 passed, 1 skipped (Plotly not installed in the build environment), 0 failures |
| `verify_project.py` | ✅ 82 checks OK, including all four videos. ❌ "streamlit not installed" (build environment only). ⚠️ "plotly not installed" |
| `python -m compileall -q .` | ✅ clean |
| Headless UI click-throughs (Streamlit stand-in) | ✅ 176/176 reveal with the supplied videos · 165/165 with no videos · 68/68 progression/save/unlock/all screens |
| Reveal videos | ✅ all four included, readable H.264/AAC MP4s, unchanged (SHA-256 in `assets/videos/case_reveals/README.md`) |
| **Live Streamlit browser session** | ❌ **not performed**. Streamlit and Plotly cannot be installed in the build environment (no network). Run `streamlit run app.py` locally |
| Release ZIP | ✅ `EXIT404_V2_1_Final.zip` extracted into a new directory and fully re-tested there (results below) |

### Case catalogue
| Case | Title / codename | Unlock | Scenario | Endings (outcome) | Culprit (authored) | Reveal |
|---|---|---|---|---|---|---|
| case_001 | The Midnight Breach · Operation Nightfall | starting case | 2.0 · 13 scenes (unchanged) | 2 success · 2 partial · 2 failure | `char_sam_okoro` | *Caught in the Act*, *Clean Sweep* → `case_001.mp4` |
| case_002 | The Phantom Transaction · Operation Ghostpay | after 001 | 2.0 · 9 scenes | 1 success · 2 partial · 2 failure | `char_victor_hale` | *Ghost Route Closed* → `case_002.mp4` |
| case_003 | The 11:47 Mystery · Operation Still Hour | after 001 + 002 | 2.0 · 10 scenes | 1 success · 2 partial · 2 failure | `char_owen_pereira` | *The Still Hour, Broken* → `case_003.mp4` |
| case_004 | The Broken System · Operation Gridlock | after 001–003 | 2.0 · 10 scenes | 1 success · 3 partial · 2 failure | `char_kestrel` | *Green Across the City* → `case_004.mp4` |

### What changed in each case
All three follow Case 001's structure: fact-finding scenes set flags and complete the briefing objectives; a **hidden** scene
opens only when the key facts are established and connects them to a person; a gated **consequence decision**; an
**accusation** scene; endings checked in priority order (success → consequences → thin file → wrong person → cold case).
Ending conditions read only scene decisions (the engine's safety rule), so interviews, examinations and the Lab add score
and evidence but cannot force an ending. Every fact stated in the new scenes comes from `case.json`, `evidence.json`,
`examinations.json`, the datasets (each figure was recomputed from the CSVs) or the Library case books' method notes.
No evidence items, characters or accomplices were added, and no culprit, location or established fact changed.

**Case 002 — The Phantom Transaction** (VaultLine Payments, Lower Parel, Mumbai)
- *A Route Missing From the Docs*: 214 refunds through `/v1/refunds/_debug`, which skips order matching → objective 1.
- *A Key From March*: every debug call used `tk_test_77a`, issued to the integration team in March, never revoked, accepted by the live service.
- Hidden *Whose Shortcut?* (route **and** token found): the route sits in the refund service Victor Hale wrote; the token was issued to his team → objective 2.
- *Before the Money Moves* (needs the route): 214 refunds to 214 customer accounts at three merchants, ₹1,30,00,000 (de-duplicated CSV) → objective 3; **hold** or **release** the next settlement.
- Optional *Refunds Nobody Asked For* (Dev Iyer). Victor's interview now opens after the merchant scene **or** the debug route (it used to need the merchant scene only, which a valid new route could skip).
- Endings: **Ghost Route Closed** (success) · Right Name, Money Moved · A Name Without a File · Wrong Suspect (Dev Iyer or Priya Menon) · Phantom Still Paying.

**Case 003 — The 11:47 Mystery** (St. Aurelia General Hospital, Kochi)
- *Three Independent Records*: THEATRE-3 booked for Dr. Varma 22:50–00:40 each night 24–30 Nov; the 23:47 edits under her account came from IT-04, as did the change-summary mails → objective 1.
- *The 23:47 Job*: `ehr_cleanup`, daily at 23:47, last edited from the IT office → objective 2.
- *Two Clocks*: the records server ignored the hospital time source, synced to an internal host, and runs 132 s ahead.
- Hidden *Who Holds the Clock* (job **and** clock): both are administrator settings; the systems administrator is Owen Pereira; the job ran under a cached copy of Dr. Varma's credentials.
- *Before 11:47 Comes Again* (needs the clock): **preserve, resync and suspend** (objective 3) or **just reset the clock**. Optional *IT office* interview with Owen.
- Endings: **The Still Hour, Broken** (success; states that Dr. Varma was cleared) · Right Name, Broken Clock · A Name Without a Mechanism · **The Log Lied** (accusing Dr. Varma is a wrong accusation, F) · The Clock Keeps Ticking. No scene presents Dr. Varma as the culprit.

**Case 004 — The Broken System** (Integrated Traffic Command Centre, Hyderabad)
- *Ninety-Four Seconds*: `svc_tomas` applied `4.2.1-k` to all 48 controllers 17:52:03–17:53:37; checksum mismatch on JN-14 at 17:55:14; 41 watchdog resets; ALL RED from 18:05; ransom banner 18:06:30.
- *Junction 14*: the seized controller ran 4.2.1 until 17:52, then the modified 4.2.1-k via the vendor remote-maintenance account, unchanged since installation (the default password) → objective 1.
- *Unbreakable* (Tomás Reyes): explains the account carries his name because he did the install, that its password was never changed, and supplies the verified 4.2.1 image.
- *Signed With a Bird*: the note quotes an inside-only controller serial; its wallet was used in a 2025 attack on a European port (the scene states that this does not prove who ran this attack).
- Hidden *One Operator* (entry **and** note): note, intrusion and firmware push tied to the operator signing as Kestrel → objective 2. The operator's real identity is not in the case file and is not invented.
- *Six Hours* (needs the entry point): **contain, preserve, restore, harden** (needs the vendor's verified image; objective 3), **reflash without imaging**, or **pay**.
- Endings: **Green Across the City** (success) · Paid in Full · Right Name, Wrong Recovery · A Name on a Note · **The Name on the Account** (accusing Tomás is a wrong accusation; the text says an account name shows whose credentials were used, not who typed them) · Red Light City.

### How the four reveal videos were triggered in 9.1 (superseded by Phase 9.2)
`engines/reveal_engine.py` and `data/reveals/case_reveals.json` were **unchanged** from Phase 9: a run qualified only if the
scenario ending is `success`, the stored Phase 7 class is `solved_strong` and the accusation is correct. The new success
endings meet that rule; the rule was not loosened. On the ending screen the player clicks **REVEAL THE CULPRIT** → the case's
own `case_00N.mp4` opens in the centred cinematic panel (native controls, no autoplay, no automatic fullscreen) →
**DECLASSIFY IDENTITY** shows the culprit from `case.json` → Replay / Return to Evaluation Report. An exhaustive search of
every reachable state proves that every success ending requires the full evidence chain, all three objectives and the
correct accusation.

### Evaluation and scoring
`data/evaluation/case_002–004.json` now mirror the scenarios as Case 001 does: accusation flags (checked against the culprit
in `case.json`), evidence sufficiency equal to the success chain, five decision rules (accusation backed, accusation matches
the evidence, case brought to a conclusion, the consequence decision, timing of a premature accusation) and an outcome class
per ending. The six-category model, weights redistribution, case penalties and grade ceilings are unchanged. Measured: the
success endings reach S with thorough play (B–D when minimal); partial endings never exceed B; wrong accusations are always F
with the case penalty (375 / 550 / 750 score points for Cases 002 / 003 / 004); cold cases never exceed D. Case 001's rules are untouched.

### Compatibility
- Original scene, choice and objective IDs are kept, so Library scene links still resolve and objective XP keys
  (`objective:<case>:<id>`) are never paid twice.
- Saves made before Phase 9.1: an in-progress save continues into the new investigation; a closed save still loads and shows
  its *Preliminary Report Filed* (class `preliminary`, never eligible for the reveal). Tested by creating real saves under the
  original 1.0 scenarios and loading them with the 9.1 data.
- XP, ranks, achievements, history and the unlock chain are unchanged. With the four success paths played thoroughly, a career
  reaches all 13 achievements and Master Detective (tested).

### Files
**Changed:** `data/scenarios/scenario_002–004.json` (schema 2.0), `data/evaluation/case_002–004.json`,
`data/interactions/case_002.json` (Victor's availability, 2 lines), `tools/qa/ui_clickthrough.py`, `tools/qa/ui_progression.py`,
tests that assumed the preliminary design (`test_scenario_engine`, `test_scoring_engine`, `test_reveal`, `test_progression`,
`test_xp`, `test_achievements`, `test_investigation_session`, `test_phase9_integration`, `test_save_manager` (one import), `phase8_helpers`, `helpers`), and the
docs: `README.md`, this file, `assets/videos/case_reveals/README.md`, `data/reveals/README.md`, `data/scenarios/README.md`,
`data/evaluation/README.md`.
**New:** `tests/test_case_resolutions.py` (21 tests), `tests/case_paths.py`, `tests/fixtures/legacy_scenario_002–004.json`.
**Unchanged:** all engines, screens, components and styles; Case 001's data; case, evidence, character, examination, dataset,
Lab, Library, progression and reveal data; the four videos.

### Testing results (exact)
- `python -m unittest discover -s tests -v`: **427 tests: 426 passed, 1 skipped** (`plotly not installed`), 0 failures, 0 errors.
  - The 21 new tests cover the twelve Phase 9.1 requirements: every success path; culprit recognition; wrong, partial,
    cold and preliminary outcomes never reveal; each case opens its own supplied MP4; missing videos; Case 001's six
    endings; XP idempotency; save → restart → resume mid-run for all four cases; unlock chain; replay consistency;
    full reachability with no dead ends; legacy saves.
  - Mutation-checked: removing the settlement condition from Case 002's success ending fails 4 tests; reclassing Case 003's
    wrong-accusation ending as a success fails 1.
  - Earlier tests that asserted "Cases 002–004 end in a preliminary report" were updated to the new design without
    weakening them; the engine's schema 1.x support is still tested against the original files (`tests/fixtures/`).
- `python verify_project.py`: 82 `[ OK ]`. Scenario explorer: 002 → 9 scenes, 5/5 endings, 1,594 states; 003 → 10 scenes,
  5/5, 2,185; 004 → 10 scenes, 6/6, 2,922; 001 unchanged (13 scenes, 6/6, 5,307). Validation 0 errors, 0 warnings. Remaining
  lines: `[FAIL] streamlit not installed`, `[WARN] plotly not installed`.
- `python -m compileall -q .`: clean.
- `tools/qa/ui_clickthrough.py`: **176/176**: every ending of all four cases played through the UI; the reveal appears only on
  the success endings and loads that case's own supplied file; the authored culprit is declassified; the four video hashes are
  unchanged afterwards. `--no-videos`: **165/165**. `tools/qa/ui_progression.py`: **68/68**, now including the three new
  cases' success paths through the UI and a restart that resumes all four closed cases with their reveals and identical XP.
- **Release check:** `EXIT404_V2_1_Final.zip` (334 entries; no `__pycache__`, `.pyc`, virtual environment, database or
  test-generated files) was extracted into a brand-new directory and everything above was re-run from that copy with
  identical results: 427 tests (426 passed, 1 skipped), compileall clean, `verify_project.py` 82 OK with the same FAIL/WARN
  lines, click-throughs 176/176, 165/165 and 68/68. The four videos passed `sha256sum -c` and `ffprobe` there before and after
  the QA runs, and afterwards `database/` held only `.gitkeep`.

### Known limitations
- **No live browser session**: tested by automated tests, a Streamlit stand-in and (in Phase 9) static Chrome renders of the
  reveal panel. Run `streamlit run app.py` and play once before a demonstration.
- **The Phase 7 report's case explanation names the culprit** after every ending, as before Phase 9; the reveal panel itself
  names nobody until *Declassify Identity*.
- **The identity is declassified by a click**, because the native player does not report the end of playback.
- **Offline mode**: without a usable database, unlocks cannot be read, so only Case 001 is playable that session.
- **Investigation Map**: only Case 001 has a hand-placed layout; Cases 002–004 use the automatic layered layout (all scenes
  positioned, no overlaps).
- **Interviews** exist for Cases 001 and 002 only; Cases 003 and 004 tell their witnesses' accounts in scenes (their interview
  category is "not applicable" and its weight is redistributed).
- **Not implemented:** login or sign-up, multiplayer, online or global leaderboards, cloud sync. One local player per database file.
- Earlier limitations still apply: Library bookmarks session-only; *Against the Clock* disabled; `time_bonus_threshold_minutes` unused.

### Remaining defects
None known. The only open item is the live browser check above.

### Final status by phase
✅A = passed automated tests (unit tests, `verify_project.py`, stand-in click-throughs). 🖥 = checked as static Chrome renders with
the real CSS (this or earlier phases). **No phase has been checked in a live Streamlit session.**
| Phase | Automated | Browser render | Live Streamlit |
|---|---|---|---|
| 1 Foundation & architecture | ✅A | — | not run |
| 2 Visual game interface | ✅A | 🖥 | not run |
| 3 Branching investigation engine | ✅A | 🖥 | not run |
| 3.1 Cinematic UI enhancement | ✅A | 🖥 | not run |
| 4 Characters, dialogue & evidence | ✅A | 🖥 | not run |
| 5 Digital Analysis Lab | ✅A (Plotly chart test skipped) | 🖥 (SVG fallback charts) | not run |
| 6 Detective's Library | ✅A | 🖥 | not run |
| 7 Evaluation, scoring & endings | ✅A | 🖥 | not run |
| 8 Progression, XP & persistence | ✅A | 🖥 | not run |
| 9 Integration & QA, culprit reveal | ✅A | 🖥 (screenshots 40–43) | not run |
| 9.1 Case resolutions, video integration | ✅A | — (no new screens; new content renders through existing screens, checked headless) | not run |

**Verdict:** EXIT 404 V2.0 is complete: all four cases can be solved with evidence-backed accusations, and each unlocks its own
reveal video. It passes all automated and headless verification and is **ready for academic demonstration after one live
run** (`streamlit run app.py`) to confirm browser playback.

---


## Phase 9 — Final Integration, QA & Release

> Superseded in part by Phase 9.1 (above): its release status, case catalogue, four-case results, test numbers, limitations and
> phase table described the build *before* Cases 002–004 had accusation stages and before the videos were supplied, so those
> subsections were removed. The parts below are still accurate.

### What was built
**Culprit Reveal Cinematic** (availability superseded by Phase 9.2: now offered after every ending). After the Phase 7 report, a successful resolution shows *Case successfully resolved — The
truth has been uncovered* and a **REVEAL THE CULPRIT** button. The click opens a centred cinematic panel with the
case's video (native controls, no autoplay, no automatic fullscreen, original aspect ratio, rounded corners, ~72% of the
content width up to 850px, full width on phones). **DECLASSIFY IDENTITY** shows the culprit from the authored case data;
**Replay cinematic** restarts the video; **Return to Evaluation Report** closes the panel.

| Layer | Module | Role |
|---|---|---|
| Data | `data/reveals/case_reveals.json` | eligibility rule + exact mapping `case_00N → case_00N.mp4` |
| Rules | `engines/reveal_engine.py` | `RevealCatalog.is_eligible(result)` from the stored Phase 7 result; `video()` stats the file and reads its 12-byte header only; `culprit_identity()`; `validate_reveals()` |
| Session | `engines/reveal_session.py` | stages `playing` / `declassified` per playthrough run ID; re-checks eligibility on every action |
| UI | `components/reveal.py`, `styles/reveal.css` | prompt, theater, missing-footage slate, identity card |
| Hook | `screens/investigation.py` | one call under the report header in `_render_ending` |

**Eligibility in Phase 9 (superseded by Phase 9.2)** (all must hold): scenario ending tagged `success`, Phase 7 outcome class `solved_strong`, accusation
correct. This is decided from the stored evaluation, never from the route. Grade does not matter: a minimal but
successful *Clean Sweep* (grade C) still qualifies. Verified for every Case 001 ending, played both minimally and thoroughly:
| Ending | Ending tag | Outcome class | Reveal |
|---|---|---|---|
| Caught in the Act / Clean Sweep | success | solved_strong | **shown** |
| Right Name, Empty Accounts | partial | solved_consequences | hidden |
| A Shaky Case | partial | solved_weak | hidden |
| Wrong Suspect | failure | wrong_accusation | hidden |
| Cold Case | failure | cold_case | hidden |
| Cases 002–004 Preliminary Report Filed (Phase 9 build; replaced by full endings in Phase 9.1) | partial | preliminary | hidden |

**Safety.** Nothing plays or is named before a click. A stale click from an earlier run, a replayed case or a forged
session entry is refused. The reveal never changes the evaluation, investigation state, XP, ledger, attempts or saves (tested).
Only the open case's file reaches `st.video`, and only while its panel is open. Videos are never written. A missing,
empty or non-MP4 file shows *Reconstruction footage unavailable* and the game continues. The feature flag
`config.FEATURES["enable_culprit_reveal"]` turns it off.

### Defects found and fixed
1. **Case 002 was playable from the start**, contradicting the intended rule "Case 002 unlocks after Case 001 is closed".
   Fix: added `case_002 → requires_completed [case_001]` to `data/progression/progression.json` and set Case 002's base
   status to `locked` (the same mechanism as Cases 003/004). To avoid stranding existing players,
   `ProgressStore.unlocked_cases()` also keeps any case the player has already played unlocked.
   `test_progression.test_case_unlocks_follow_the_close_earlier_cases_rule` now expects `["case_002", "case_003"]` and
   additionally asserts Case 002's status (it asserts more than before, not less).
2. **A failed Resume from HQ, the Case Library or a briefing showed no message.** The save/resume flash was only
   rendered by the console's save panel, so a damaged save silently did nothing. If the player then opened another case,
   the message was discarded. Fix: `components/progression.render_notices` shows the flash on any screen except the
   console, where the save panel still shows it. Caught by the progression click-through (tampered-save check).
3. **Phone layout: the report's CASE CLOSED stamp overlapped the report kicker** at ≤640px (Phase 7 CSS). Fix: extra top
   padding on narrow screens (`styles/evaluation.css`). Measured with no overlap at 390, 640 and 1440px.
4. Phase 9's own layout bug (caught before release): the theater exceeded 850px and overflowed on phones because padding was
   added to the width. Fixed with `box-sizing: border-box`; measured again.

### Integration and data-flow verification
| Flow | How verified |
|---|---|
| Investigation → Evidence Vault | click-through: every evidence item discovered in the console has its *Inspect* button in the vault |
| Examination → investigation state → evaluation | click-through examines findings in the vault; unit test: thorough play scores higher evidence and analysis than minimal |
| Analysis Lab → evaluation and XP | click-through answers challenges through the real widgets; unit test: ledger has evidence, finding and challenge rewards |
| Interviews | click-through opens a contact, answers topics, returns to the console |
| Phase 7 result → Phase 8 completion reward | unit test: wrong accusation earns no completion bonus and no accusation XP |
| XP → rank → achievements | 4-case campaign test: XP non-decreasing, rank never drops, ledger keys unique, `consistency()` empty |
| Case history → Profile | click-through: the closed case appears on the Profile |
| Completion → Case Library unlocks | unit + click-through: 001 → 002 → 003 → 004 chain; HQ, Library, briefing and console agree |
| Save → restart → resume | click-through and unit test (below) |

### Save and resume
Through the UI: start Case 001, take decisions, examine evidence, answer interview topics, solve Lab challenges, save →
simulated Streamlit restart (new process caches, new DB connection, new session) → HQ *Resume*. Verified:
- scene, step, evidence, flags, findings and Lab attempts restored exactly;
- XP not duplicated; rank and achievements unchanged; ledger consistent;
- Case 002 saved separately and both saves restored independently;
- the completed Case 001 remains completed after another restart, and its reveal is still offered;
- a worse replay never lowers XP or rank;
- a tampered save is rejected with a plain message (no SQL or paths shown), with XP and history untouched;
- an unreadable database file is left byte-for-byte untouched and the game keeps running.

The unit test `CampaignTests` repeats save → restart → resume for all four cases in one career.

### Performance and reliability
| Measure | Result |
|---|---|
| Data load + validation (first run, cached by `st.cache_data`) | 0.003 s + 0.33 s |
| Cached data copied per rerun | 173 KB pickled, ≈1 ms |
| Python render time per screen (stand-in) | 4–6 ms; Analysis Lab ≈57 ms (live dataset analysis) |
| Peak memory (load + validate) | ≈73 MB |
| Videos | never pre-loaded; one video at a time, only while its panel is open (Streamlit's media manager holds that one file in memory while it is shown) |

No performance changes were needed.

### Files
**New:** `engines/reveal_engine.py`, `engines/reveal_session.py`, `components/reveal.py`, `styles/reveal.css`,
`data/reveals/case_reveals.json` + `README.md`, `assets/videos/case_reveals/README.md`, `tests/test_reveal.py` (27),
`tests/test_phase9_integration.py` (7), `tools/qa/st_standin.py`, `tools/qa/ui_clickthrough.py`,
`tools/qa/ui_progression.py`, `docs/screenshots/40–43`.

**Modified (all additive or minimal):** `config.py` (phase label, reveal paths, `reveal.css`, feature flag),
`screens/investigation.py` (2 lines), `components/progression.py` (flash fix), `engines/progression_engine.py`
(played cases stay unlocked), `data/progression/progression.json` (Case 002 rule), `data/cases/case_002/case.json`
(`status` only), `styles/evaluation.css` (phone stamp), `verify_project.py` (reveal/video check),
`tests/test_progression.py` (updated unlock expectation), `.gitignore` (SQLite side-files), `README.md`, this file.

**Unchanged:** every scenario, ending, evidence item, character, interaction, examination, dataset, Lab challenge,
Library chapter and scoring rule; the scenario, dialogue, analysis, scoring, XP, achievement and save engines.


## Phases 1–3.1 (unchanged, still passing)
- **Phase 1:** project foundation, config, theme, data model, validator, `verify_project.py`.
- **Phase 2:** Main Menu, HQ, Case Library (4 cases), Profile, Mission Briefing, Detective's Library.
- **Phase 3:** data-driven branching engine (`engines/scenario_engine.py`), with 13 scenes and 6 endings for Case 001,
  and the Investigation Console.
- **Phase 3.1:** cinematic intro, masked investigator art, console redesign, Evidence Network,
  Investigation Map, four-role typography (Tektur / Jura / Outfit / IBM Plex Mono fallbacks).

## Phase 8 — Progression, XP & Persistence ✅

### What was built
A persistent detective career stored in SQLite, built on the existing engines.
The scenario engine, interactions, Lab, Library and Phase 7 scoring are unchanged.
- **XP** for evidence, findings, Lab challenges, objectives, contradictions, decisions backed by evidence, a correct accusation
  and case completion. Each reward is paid once, using an idempotency key in a ledger with a UNIQUE constraint.
  Reopening, replaying and navigating pay nothing, and incorrect actions earn nothing.
- **Completion reward** taken from the stored Phase 7 evaluation: grade value plus outcome bonus. Wrong accusations and cold cases get no bonus.
  A better replay pays only the difference, and a worse replay pays nothing and removes nothing.
- **Ranks:** eight ranks (Trainee Detective → Master Detective) from `data/progression/ranks.json`, which `config.RANKS` now loads.
  Promotion is automatic with a toast, rank never drops, and new ranks can be added as data.
- **Achievements:** 13 active, configurable achievements, each with an ID, name, description, condition (metric ≥ target), icon and XP reward.
  They unlock once, persist, and show as locked (with progress) or unlocked, with notifications.
  *Against the Clock* is reserved but disabled, because investigation timing is not implemented.
- **Save & resume:** one checksummed, versioned slot per case. *Save Investigation* in the console shows a "Last saved … · up to date" status.
  *Resume* is offered on HQ, in the Case Library and on the briefing. Closed cases are autosaved.
  Saves are validated against the scenario before restore: case, scenario ID, scenes, choices, evidence and ending.
- **Case history:** started, completed (with frozen evaluation JSON), abandoned ("Replaced") and in-progress attempts; best grade and
  score per case; attempt counts; a successful/failed classification (`progression.json → success`).
- **Case unlocks:** the existing "Close earlier cases to unlock this file" rule. Case 003 opens after 001+002 are closed, and 004 after 001–003.
- **UI:**
  - HQ: rank card, saved investigations, recent achievements, recent activity and XP.
  - Profile: identity, rank card and ladder, eight-tile service record, case history and the achievement grid.
  - Case Library: per-case progress strip.
  - Console: save controls.
  - Toast notifications for XP, rank-ups and achievements.

### Architecture
| Layer | Module | Role |
|---|---|---|
| Storage | `engines/database.py` | SQLite connection (`foreign_keys=ON`, busy timeout), numbered migrations in `schema_migrations` + `user_version`, `BEGIN IMMEDIATE` transactions |
| Rules | `engines/xp_engine.py` | `RankTable` (no demotion), `RewardTable`, `live_actions` / `evaluation_actions` → `Action(key, amount, …)` |
| Rules | `engines/achievement_engine.py` | `AchievementBook`, metric conditions, validation |
| Store | `engines/progression_engine.py` | `ProgressStore.record()` writes attempts, logs, XP, rank and achievements in one transaction. It also provides stats, history, case records and a consistency check |
| Saves | `engines/save_manager.py` | build / validate / save / load / restore slots (SHA-256 checksum, payload version) |
| Glue | `engines/progression_session.py` | per-run sync (skipped when the session fingerprint is unchanged), notices, unlocks, save/resume callbacks |
| UI | `components/progression.py`, `components/achievements.py`, `styles/progression.css` | rank card, stats, history, activity, toasts, save controls, achievement cards |

Database: `database/exit404.db` (git-ignored), overridable with `EXIT404_DB_PATH`. Schema v2:
- Tables: `players`, `xp_ledger`, `rank_history`, `achievements_unlocked`, `evidence_log`, `examination_log`, `lab_log`, `case_attempts` and `saves`.
- Every table has a primary key; the others reference `players` through foreign keys. CHECK constraints, UNIQUE keys and indexes are in place.
- Total XP is always recomputed as the ledger sum, and `consistency()` checks this.

### Safety
- One transaction per sync. Any error rolls back everything, and the game continues from session state.
- An unreadable database is never deleted or overwritten. The game shows an "offline" notice and keeps running.
- The player row is created with INSERT OR IGNORE, so existing progress is never overwritten. Migrations only add.
- Corrupt, tampered, stale or mismatched saves are rejected with a plain message. No SQL or paths are shown in the UI.
- Run IDs now include microseconds (`investigation_state._now`), so two runs started in the same second stay separate attempts.

### Files
**New:**
- `data/progression/`: `ranks.json`, `xp_rewards.json`, `achievements.json`, `progression.json` and `README.md`.
- Engines: `engines/database.py`, `xp_engine.py`, `achievement_engine.py`, `progression_engine.py`, `save_manager.py`, `progression_session.py`.
- UI: `components/progression.py`, `components/achievements.py`, `styles/progression.css`.
- Tests: `tests/phase8_helpers.py`, `test_xp.py` (11), `test_progression.py` (20), `test_achievements.py` (11), `test_save_manager.py` (14).
- Screenshots: `docs/screenshots/35–39`.

**Modified:**
- `config.py`: phase label, `PROGRESSION_DIR`, `enable_database`, `progression.css`, ranks from JSON.
- `app.py`: store, case unlocks, sync and notices.
- `engines/investigation_state.py`: microsecond timestamps.
- `engines/validator.py`: progression validation.
- `verify_project.py`: progression and persistence check.
- Screens: `screens/profile.py`, `headquarters.py`, `case_library.py`, `briefing.py`, `investigation.py`.
- Docs: `README.md`, this file.

### Verification
- `python -m unittest discover -s tests -v`: **371 tests, 370 passed, 1 skipped** (the Plotly figure test, because Plotly is not installed here). 0 failures.
- `python verify_project.py`: **ALL CHECKS PASSED**. The progression check reports schema v2, 995 XP for one minimally played case,
  +0 on re-sync, rank Field Investigator, 3 achievements, and that progress, history and saves survive a restart with a consistent ledger.
- `python -m compileall -q .`: clean. Every module also compiles under Python 3.11.
- UI click-through suites, against a Streamlit stand-in with a temporary database:
  - Phase 8: 27 checks.
  - Phase 7: 20.
  - Phase 6: 38.
  - Phase 5: 46.
  - Phase 4: 36.
  - Phase 3.1 regression under Phase 8: 61.
  - Phase 1 regression: all passing.
- Page previews rendered in Chrome via Playwright: screenshots 35–39.

### Known limitations
- Streamlit and Plotly are not installed in the build environment. The UI was exercised with a stand-in and static HTML previews,
  not a live Streamlit browser session. Run `streamlit run app.py` locally for the real check.
- There is one local player per database file. There are no accounts or cloud sync.
- *Against the Clock* is disabled until investigation timing exists.
- Case 003/004 unlocking applies the existing in-game hint. The rule is data in `progression.json` and can be changed.
- The Library's bookmarks and reading progress are still session-only.
- Notifications are rendered HTML toasts (not `st.toast`), so they show on the next page render after the action.
- Saving is manual during an investigation (closed cases are autosaved). Leaving without saving keeps the run only for the browser session.

---

## Phase 7 — Evaluation, Scoring & Endings ✅ (unchanged, still passing)

### What was built
When an investigation closes, the game evaluates it once and shows a **Case Evaluation Report** on the ending screen.
The ending screen keeps every authored ending, its conditions and its story text.

| Module | Responsibility |
|---|---|
| `engines/scoring_engine.py` | Generic, case-independent and Streamlit-free scoring (details in *Scoring model* below). Also produces the report content and Library recommendations, and validates the rules |
| `engines/evaluation_session.py` | Evaluates **once per playthrough**: stores the result dict in `st.session_state["evaluations"][case_id]`, keyed by the run ID and ending |
| `data/evaluation/case_001…004.json` | Case-specific rules: weights, accusation flags, evidence sufficiency, decision rules, outcome class per ending, derived objectives. Format: `data/evaluation/README.md` |
| `components/evaluation.py`, `styles/evaluation.css` | Report header (CASE CLOSED stamp, grade seal, score bar, accuracy, outcome facts), reasoning, explanation, collapsible category breakdown, score arithmetic, evidence review, derived objectives |
| `screens/investigation.py` (`_render_ending`) | Shows the report around the existing ending panel, endings gallery, objectives, path and Replay / HQ / Case Library actions |

**Scoring model** (`engines/scoring_engine.py`):
- **Categories:** evidence collection, digital analysis, investigation decisions, interviews and contradictions,
  objectives, investigation outcome.
- **Not-applicable categories:** a category with nothing to measure in a case has its weight shared out among the others.
- **Score and grade:** case penalties are subtracted. Grades run S–F, and the outcome caps the grade.

### Where the numbers come from (no invented facts)
- `case.json`: maximum score (1000 / 1500 / 2200 / 3000), wrong-accusation penalty (250 / 375 / 550 / 750), culprit, and the
  solution explanation. The explanation is declassified only after closing.
- **Evidence:**
  - Critical items are those with a critical clue, or listed in `solution.key_evidence`. Each collected critical item
    counts twice; collected and examined evidence count 50/50.
  - Finding weights come from their `significance` (key ×2, supporting ×1, context ×0.5).
  - Evidence and findings are counted as sets, so duplicates can never count twice.
- **Analysis Lab:** credit per challenge: 1.0 first try, then 0.85 / 0.7 / 0.6. Unsolved challenges get nothing, and
  wrong answers alone earn nothing.
- **Decisions** (Case 001):
  - Rules judge whether a decision was backed by evidence, never which route was taken:
    - accusation backed by the file;
    - accusation matches the evidence;
    - case brought to a conclusion;
    - decision on the mule accounts;
    - timing of an early accusation.
  - A test proves that two different routes to the same supported ending score the same.
- **Interviews:** contradictions proven, weighted by severity (70%), plus the share of people questioned (30%).
- **Objectives:**
  - Case 001 uses the scenario's tracked objectives.
  - Cases 002–004 use briefing objectives, checked against findings, challenges and evidence.
  - Objectives the case data cannot support are listed as *not scored* rather than invented.
- **Outcome:** the ending that `ScenarioEngine` actually resolved. Each ending is mapped to an outcome class.

| Outcome class | Case 001 endings | Grade ceiling |
|---|---|---|
| Correct accusation, strong evidence | Caught in the Act, Clean Sweep | S |
| Correct accusation, consequences not prevented | Right Name, Empty Accounts | B |
| Correct accusation, insufficient evidence | A Shaky Case | C |
| Incorrect accusation | Wrong Suspect | **F** (always, plus the case penalty) |
| Incomplete investigation — cold case | Cold Case | D |
| Preliminary report (no accusation stage) | Cases 002–004 *Preliminary Report Filed* (until Phase 9.1; now only in older saves) | B |

The wrong-accusation rule is enforced twice: by the ending mapping, and independently by comparing the accusation flag
with `case.json`'s culprit.

### Report
The report contains:
- case number and title, outcome label, ending title;
- the accusation and whether it was correct, whether the evidence was sufficient, and whether the damage was prevented;
- the grade and its label, the final score out of the maximum, the percentage, and investigation accuracy (correct Lab
  answers plus the accusation, out of all conclusions);
- "Why you received this result" (step-by-step reasoning, including any grade cap) and the declassified case explanation;
- a breakdown of the six categories (weight, percentage, every item with its points) and the score arithmetic;
- important discoveries, missed critical evidence and investigation mistakes;
- objectives;
- up to four **Recommended Reading** chapters from the Detective's Library, chosen from missed evidence, unsolved or
  retried challenges and weak areas. They are educational only and never change the score.

Before the case closes, nothing about the culprit, the ending or the report is shown (tested).

### State safety
- The evaluation is computed once by the closing decision (`investigation_session.choose`) and stored. Every later
  render, Library visit, post-closure Lab submission or HQ round-trip reuses it. Tests count the computations.
- A stale request (wrong run ID) never recomputes.
- Replay (restart) removes the stored evaluation, so the new run gets its own.
- Old sessions without `evaluations`, and stored dicts that are damaged or in an old format, are recomputed from the
  unchanged closed state.
- Evaluation never mutates investigation, interaction, scenario or evidence data (tested).

### Files
**Added**:
- Engines: `engines/scoring_engine.py`, `engines/evaluation_session.py`
- UI: `components/evaluation.py`, `styles/evaluation.css`
- Data: `data/evaluation/case_001.json`–`case_004.json`, `README.md`
- Tests: `tests/phase7_helpers.py`, `tests/test_scoring_engine.py` (49 tests)
- Screenshots: `docs/screenshots/31–34`

**Modified (additive)**:
- `screens/investigation.py`: the ending screen now shows the report.
- `engines/investigation_session.py`: two lines — evaluate on closing, and clear on restart.
- Config, loading and validation:
  - `config.py`: phase label, `EVALUATION_DIR`, `evaluation.css`.
  - `engines/data_loader.py`: loads `data/evaluation/`.
  - `engines/validator.py`: rule validation.
- Project files: `verify_project.py` (scores every reachable ending once), `README.md`

**Unchanged**:
- Scenario, dialogue and analysis engines, and all six Case 001 endings (IDs, conditions, priorities, reachability).
- All case, evidence, scenario, interaction, examination, analysis, dataset and library data, and every existing test file.
- The player profile's XP, rank and achievement placeholders are untouched. No progression or persistence was added.

### Verification
- **Automated tests:** `python -m unittest discover -s tests -v` runs **315 tests: 314 pass, 1 skipped** (Plotly).
  - The previous 266 are unchanged; 49 are new.
  - They cover:
    - grade thresholds and ceilings;
    - all six Case 001 endings, played both minimally and thoroughly;
    - an exhaustive check of every reachable closed Case 001 state: grades within ceilings, a wrong accusation always F,
      deterministic results;
    - weights and their redistribution, critical evidence from data, duplicate protection, finding weights;
    - Lab attempt credit, decision rules, route neutrality, and both kinds of objectives;
    - Cases 002–004, report accuracy, serialisation, and no state mutation;
    - idempotency, stale requests, replay, old and damaged session formats, navigation, session isolation;
    - recommendations and rule validation.
- **`python verify_project.py`:** all checks pass.
  - Validation: 4 evaluation rule sets, 0 errors, 0 warnings.
  - Every reachable ending of every case is scored exactly once, with its grade within the outcome ceiling.
  - 6/6 Case 001 endings still reachable.
- **Compilation:** `python -m compileall -q .` succeeds; every file also compiles on Python 3.11.
- **Headless UI click-throughs** with a Streamlit stand-in:
  - **20 new Phase 7 checks:**
    - no report or solution before closing;
    - transition, report header, reasoning and explanation, breakdown, evidence review, arithmetic;
    - the existing ending panel is kept;
    - no re-evaluation on rerender;
    - a recommendation opens the Library, and returning shows an identical report;
    - HQ round-trip, replay, wrong-accusation F, Case 002 preliminary report, cross-case isolation.
  - Earlier suites still pass: 61 Phase 3.1, 36 Phase 4, 46 Phase 5 and 38 Phase 6 checks. Only the stylesheet count
    changed, now 14.
- **Visual review** in headless Chrome (`docs/screenshots/31–34`).

### Known limitations
- **Not run on live Streamlit:** Streamlit and Plotly are not installed in the build environment, so the UI was driven by
  a stand-in and real-CSS renders.
- **Cases 002–004:**
  - Their scenarios have no accusation stage and end in the engine's default *Preliminary Report Filed*, so they are
    graded as preliminary reports (ceiling B).
  - Two Case 004 objectives (identifying Kestrel, restoring signals) and one Case 002 objective (beneficiary list) have
    no supporting data, so they are shown but not scored.
  - Cases 003/004 are still locked in the Case Library, as before. Their evaluation is tested at engine level.
- **Time bonus:** the `time_bonus_threshold_minutes` in `case.json` is not used, because session time is not a reliable
  measure yet.
- **Session-only state:** evaluations last for the browser session. Persistence is Phase 8 (now done: completed evaluations are stored in SQLite).

## Phase 6 — Detective's Library ✅ (unchanged, still passing)

### What was built
An in-game classified archive with a **Master Handbook**, four **Case Books**, search, reading progress and bookmarks,
plus **evidence-linked learning**: the Vault, examination results, Analysis Lab and Investigation Console open the right
chapter.

| Module | Responsibility |
|---|---|
| `data/library/*.json` | Content. Master Handbook (14 chapters) and Case Books 001 (7), 002 (4), 003 (3) and 004 (3): 31 chapters, 10 topics. Format: `data/library/README.md` |
| `engines/library.py` | Book and chapter model, ordering, lookup, previous/next, related chapters, AND-keyword search with topic and book filters and snippets, reverse indexes from game objects to chapters, learning targets, sealed evidence references, **validation** |
| `engines/library_session.py` | `LibraryState` in `st.session_state["library"]`: open book/chapter, search, bookmarks, read chapters, history, return path. Callback-safe (unknown IDs become a flash message) |
| `engines/validator.py` | `_validate_library` and `library_reference_targets` (all linkable findings, challenges, datasets and scenes) |
| `screens/detective_library.py` | Rewritten as the archive: landing shelf, book index and chapter reading view |
| `components/library.py`, `styles/library.css` | Archive file cards, progress bars, chapter rows, reading view, diagrams (flow / layers / compare), sealed evidence list, learning-link strip |

### Content
- **Master Handbook** (general, beginner-friendly but technical):
  - Cybersecurity fundamentals; authentication and authorization; password security and account compromise.
  - Network fundamentals; IP addresses and traffic; server logs and event analysis; timestamps and clock offsets.
  - Digital forensics; evidence preservation and integrity; social engineering; financial cybercrime.
  - Data analysis for investigators; incident response; investigation methodology.
- **Each chapter has:** title, introduction, structured sections with points, key terminology, field examples, detective's
  notes and applications in the cases. Most chapters also have a diagram.
- **Case Books** are written from the actual case, evidence, scenario, examination, dataset and Analysis Lab files.
  - They explain what each record contains and which technique applies.
  - They do **not** name culprits, state conclusions or print Lab answers. Tests check this against the case solutions
    and the computed Lab answers.
  - Examples in the Master Handbook use invented values, so they never give away a challenge.

### Evidence-linked learning
Each chapter declares `links` to evidence, findings, Lab challenges, datasets (`case:id`) and scenes (`case:id`).
Every one of the 12 evidence items, 18 findings, 18 Lab challenges and 9 datasets is linked to at least one chapter;
`verify_project.py` fails otherwise.

| Where | Shown |
|---|---|
| Vault inspection | **Learn the concept** panel: OPEN CASE REFERENCE chapters first, then LEARN THE CONCEPT, for the evidence and every finding revealed |
| Vault examination result | **Related handbook chapter** for the finding just revealed |
| Analysis Lab | Related chapters on the dataset card; a learning link under every open or solved challenge (none on locked ones) |
| Investigation Console | **Case reference** for the current scene, or the Case Book |
| Library chapter | Related evidence: discovered items are named, with *Inspect in the Vault* for the active case. Undiscovered items show as **EV-??? Sealed evidence reference** |

The links only navigate. Examination, challenge grading, scenario progression and endings are untouched.

### Interface
- **Landing:**
  - Stat strip: chapters read, bookmarks, books, topics.
  - Search with topic and book filters.
  - Master Handbook file card with *Start* or *Continue reading*.
  - Four Case Book cards; cases still locked are stamped *Case classified*.
  - Bookmarks and recently opened chapters.
  - The Phase 2 field cards, kept as a quick reference.
- **Book index:** chapter rows with number, category, minutes, and READ / SAVED marks.
- **Chapter view:**
  - Sticky chapter index with progress.
  - Bookmark and Mark as read buttons.
  - The chapter, under a classified band.
  - Related evidence, related concepts, previous / *Mark read & next* / next.
- **Return path:** a *Return to Investigation / Vault / Lab* bar appears whenever the Library was opened from the game,
  including through the top navigation. The investigation is paused, not reset.
- **Style:** existing fonts (Tektur, Jura, Outfit, IBM Plex Mono), palette and components. Animations are subtle
  (card lift on hover, a chapter fade) and respect reduced motion.

### Files
**Added**:
- Engines: `engines/library.py`, `engines/library_session.py`
- UI: `components/library.py`, `styles/library.css`
- Data: `data/library/master_handbook.json`, `case001_book.json`–`case004_book.json`, `README.md`
- Tests: `tests/test_library.py` (33 tests)
- Screenshots: `docs/screenshots/23–30`

**Modified**:
- `screens/detective_library.py` (rewritten as the archive)
- Integration points:
  - `screens/vault.py`: learning panel and examination-result link.
  - `screens/lab.py`: dataset and challenge links.
  - `screens/investigation.py`: case reference in the sidebar.
- Config, loading and validation:
  - `config.py`: phase label, `LIBRARY_DIR`, `library.css`.
  - `engines/data_loader.py`: loads `data/library/`.
  - `engines/validator.py`: library validation.
- `verify_project.py` (library check), `README.md`

**Unchanged**: scenario, dialogue and analysis engines, endings, Lab calculations, every case, evidence, scenario,
interaction, examination, analysis and dataset file, and every existing test file.

### Verification
- **Automated tests:** `python -m unittest discover -s tests -v` runs **266 tests: 265 pass, 1 skipped** (Plotly).
  - The previous 233 are unchanged; 33 are new.
  - New tests cover loading, required topics and fields, validation of broken content, and the culprit/answer spoiler checks.
  - They also cover coverage of every game object, navigation, search and filters, learning targets and sealed evidence.
  - Session tests cover bookmarks, progress, read-and-next, history, the return path, session isolation, and that the
    Library never changes the investigation.
- **`python verify_project.py`:** all checks pass.
  - Validation: 5 library books, 31 chapters, 0 errors, 0 warnings.
  - Library coverage check passes.
  - 6/6 Case 001 endings still reachable.
- **Python 3.10+ syntax:** all files compile on Python 3.11.
- **Headless UI click-throughs** with a Streamlit stand-in:
  - 61 Phase 3.1, 36 Phase 4 and 46 Phase 5 checks still pass. Only the stylesheet count changed, now 13.
  - **38 new Phase 6 checks:**
    - shelf, search and topic filter, book index;
    - chapter parts, bookmark, mark read / next / previous / unread, related links, sealed references, progress;
    - case reference from a scene, return to the investigation with identical state, return via the top navigation;
    - Vault and examination links, *Inspect in the Vault*, Lab dataset and challenge links with grading unaffected;
    - invalid chapter flash, fresh session isolation.
- **Visual review** in headless Chrome (`docs/screenshots/23–30`).

### Known limitations
- **Not run on live Streamlit** (as before): the UI was driven by a stand-in and real-CSS renders.
  - Streamlit and Plotly are not installed in the build environment.
  - New widget usage: `st.columns(vertical_alignment=…)`, already used by the top navigation.
- **Session-only state:** bookmarks and reading progress last for the browser session. Persistence is a later phase.
- **Content scope:** Case Books for 002–004 are shorter (3–4 chapters), matching how much case data exists. Chapters are
  English only.
- **Search:** keyword-based (all words must appear), not fuzzy; spelling variants are not matched.

## Phase 5 — Digital Analysis Lab ✅ (unchanged, still passing)

### Architecture (all analysis logic is independent of Streamlit)
| Module | Responsibility |
|---|---|
| `engines/datasets.py` | **Safe file access** (plain file names only, resolved inside `data/datasets/`; no paths, `..`, hidden files, symlinks out, other extensions; 5 MB / 100,000-row limits). CSV/JSON loading as text, schema validation, explicit multi-format timestamp parsing, missing values, duplicate detection, column profile, deterministic cleaning pipeline with a step-by-step report |
| `engines/analysis_engine.py` | Pandas/NumPy analysis: filters (12 operators), search, sort, descriptive statistics (incl. IQR, skew), frequency, Pearson correlation, hourly activity, IP analysis (public/private, failures, users, first/last seen), **login anomaly detector** (new IP vs baseline, public IP, off-hours, failed-login bursts, login right after MFA reset), **transaction anomaly detector** (robust z-score/MAD outliers, minutes-old beneficiaries, structuring, branch concentration, off-hours), clock offset, recurring times, silent gaps, multi-dataset timeline |
| `engines/analysis_lab.py` | Case lab configuration, cached dataset loading, pattern orchestration, timeline from **unlocked** datasets only, challenge views, **answers computed at runtime from whitelisted analysis functions**, grading, targeted feedback, effects through the existing engines |
| `engines/lab_session.py` | Session glue for the UI (never raises; stale and double submits are rejected via the shared interaction sequence) |
| `engines/lab_validator.py` | Validates `data/analysis/*.json`: datasets, schemas, conditions, functions, findings, the ending-safety rule, and that every answer computes on the current data |
| `engines/chart_specs.py`, `engines/chart_render.py` | Chart specs built from analysis results; Plotly figures (interactive) or a static SVG fallback. Categorical colours use a fixed order validated for colour-vision deficiency; extra series fold into "Other"; *failed* is always red |
| `screens/lab.py`, `components/lab.py`, `components/lab_charts.py`, `styles/lab.css` | The Analysis Lab screen |

**Additive hooks in existing engines (nothing rewritten):**
- `InteractionState`: two new fields, `challenges_solved` and `challenge_attempts`. Old state dicts still load.
- `interaction_conditions`: a new `challenge` condition leaf.
- `ExaminationEngine.grant_finding()`: reveals a vault finding produced by the Lab, with the same rules as examination.
- `evidence_vault.load_dataset()`: now goes through the safe resolver.
- `data_loader`: loads `data/analysis/`. `validator`: calls the lab validator.

**Unchanged:** the scenario engine, dialogue engine, endings, and all scenario, case, evidence, interaction and examination data.

### Datasets (local CSV, deterministic)
Generated by `tools/generate_datasets.py` with a fixed seed; identical output on Python 3.11 and 3.13.

| Case | Dataset | Raw → clean rows | Planted data-quality problems |
|---|---|---|---|
| 001 | `case_001_auth_gateway.csv` (authentication gateway) | 125 → 111 | 14 double-ingested rows, mixed date formats, user casing/whitespace, upper-case results, missing locations |
| 001 | `case_001_directory.csv` (staff directory, contract end dates) | 22 → 22 | — |
| 001 | `case_001_transfers.csv` (settlement ledger) | 255 → 252 | 3 duplicated SB-7731 rows, mixed date formats |
| 001 | `case_001_netflow.csv` (network flows 22:00–03:00) | 325 → 325 | missing VPN profiles |
| 002 | `case_002_refunds.csv` (refund API) | 780 → 774 | duplicates; refunds with no order ID |
| 003 | `case_003_ehr_access.csv`, `case_003_theatre_schedule.csv`, `case_003_mail_log.csv` | 192 / 7 / 14 | two clocks (server vs NTP) |
| 004 | `case_004_controller_syslog.csv` (traffic controllers) | 256 → 256 | — |

The data is consistent with the existing story: SB-7731 has 37 clean transfers totalling exactly ₹4.82 crore, and the
first eight match the vault's transfer table. The original `case_001_auth_log.csv` (vault log view) is untouched.

### Case 001 — what the player can find
Datasets unlock with the evidence that justifies them:
- the gateway log and staff directory with the auth log;
- transfers with the transfer batch;
- network flows with the VPN capture.

Sealed datasets show only a generic hint; their title and file name never appear.

| # | Challenge | Skill | Kind | Computed answer | Result in the investigation |
|---|---|---|---|---|---|
| C01 | Clean the export | Cleaning | numeric | 111 events (125 raw gives "duplicates" feedback) | — |
| C02 | Find the spray source | Access analysis | choice | 185.220.101.47 | reveals vault finding *f_001_exit* (sets `exit_node_found`, +1 lead) |
| C03 | Unfamiliar addresses | Anomaly detection | select records | 3 logins (incl. a benign VPN one) | +1 lead |
| C04 | Reset to takeover | Timeline | numeric ±1 | 17 minutes (26 gives "measured from the email" feedback) | reveals *f_001_mfa* |
| C05 | Ghost contractor | Correlation (join with directory) | choice | s.okoro_ext | `contractor_lead`, +1 lead, **unlocks evidence** *Contractor Account Record* |
| C06 | Where the money went | Transactions | choice | SHCB0000412 | reveals *f_004_branch* |
| C07 | Minutes-old payees | Anomaly detection | numeric | 37 (40 gives "exported twice" feedback) | reveals *f_004_session* |
| C08 | The quiet tunnel | Access analysis | choice | ext-okoro | reveals *f_005_cert* (`contractor_lead`, +1 lead) |
| C09 | One address, three systems | Correlation (3 datasets) | text | 185.220.101.47 | +1 lead |

Lab leads count towards the scenario's existing *Follow the money* gate (`leads ≥ 3`), so analysis opens a route
without changing any decision or ending logic. The UI test plays exactly that path.

### Cases 002–004 (reuse)
| Case | Challenges |
|---|---|
| 002 | Route of refunds with no order ID → reveals *f_101_debug*. Debug-route total (₹1.3 crore; the raw total gives "duplicates" feedback) → unlocks the merchant statement. Token → reveals *f_101_token* |
| 003 | Recurring minute 23:47. Server-vs-NTP clock offset of 132 s → unlocks the NTP capture. Mail client IT-04 |
| 004 | Firmware pusher `svc_tomas` → unlocks the firmware image. First ERROR component. 41 watchdog resets |

Scenarios 002–004 are schema 1, so their effects only unlock evidence. Their existing content is untouched.

### Analysis Lab screen (`screens/lab.py`)
- **Header and dataset picker:**
  - Stat strip: datasets open, challenges solved, open challenges, submissions.
  - Buttons for open datasets and a sealed-dataset notice.
  - Dataset card: file, kind, schema status, raw and clean row counts, columns, time column.
- **Tabs:**
  - **Preview**: search across columns, cleaned vs raw, column/value filter, sort and order, up to 500 rows, column glossary.
  - **Clean & Profile**: duplicates and missing cells, cleaning pipeline report, column profile, missing-values chart,
    the duplicate rows themselves.
  - **Statistics**: numeric summary and histogram, frequency chart, correlation heatmap.
  - **Patterns & Anomalies**: detector flags with a flag filter, flagged records, amount-over-time scatter,
    IP analysis table and chart, activity by hour, recurring times, silent periods, clock comparison.
  - **Timeline**: merged multi-dataset timeline chart, with lane filter and table.
  - **Challenges**: cards (number, skill, status, attempts), inputs by kind (radio / text / multiselect), Submit, verdict panel.
    - Wrong answer: amber panel ("your investigation is unchanged"), plus a hint after the first attempt.
    - Right answer: cyan panel with the computed explanation, vault findings, evidence logged and new leads.
- Reached from the **Lab** tab in the top navigation and **Open Analysis Lab** in the console sidebar. It uses the existing
  typography roles, cyber-noir panels and reduced-motion rules.

### Ending safety
- Lab effects pass the Phase 4 ending-safety rule: they never touch the 8 flags Case 001 endings read.
- `verify_project.py` re-explores every case with **all interaction and lab effects applied**:
  - Case 001: 6/6 endings, 14 effects, no dead ends.
  - Cases 002–004: 1/1 ending each.
- A test plays all six scripted ending paths while solving every challenge as soon as it opens. Each path still reaches its
  own ending.

### Files
**Added**:
- Engines: `engines/datasets.py`, `analysis_engine.py`, `analysis_lab.py`, `lab_session.py`, `lab_validator.py`,
  `chart_specs.py`, `chart_render.py`
- UI: `screens/lab.py`, `components/lab.py`, `components/lab_charts.py`, `styles/lab.css`
- Data: `data/analysis/case_001.json`–`case_004.json`, `data/analysis/README.md`; 10 CSVs in `data/datasets/`
- Tools: `tools/generate_datasets.py`
- Tests: `tests/test_datasets.py` (19), `tests/test_analysis_engine.py` (20, one Plotly test skipped without Plotly),
  `tests/test_lab_challenges.py` (43)
- Screenshots: `docs/screenshots/16–22`

**Modified (additive)**:
- Engines: `engines/interaction_state.py`, `interaction_conditions.py`, `evidence_vault.py`, `data_loader.py`, `validator.py`.
- Config and navigation: `config.py` (phase label, `ANALYSIS_DIR`, `lab` screen and nav entry, `lab.css`),
  `components/navigation.py`, `screens/__init__.py`, `screens/investigation.py` (one button).
- Project files: `verify_project.py` (dependency check, lab exploration, Plotly notice), `requirements.txt`
  (pandas, numpy, plotly), `README.md`.

### Verification
- **Automated tests:** `python -m unittest discover -s tests` runs **233 tests: 232 pass, 1 skipped**.
  - The original 151 are unchanged and pass; 82 are new.
  - The skipped test builds real Plotly figures and runs once Plotly is installed.
- **`python verify_project.py`:** all checks pass.
  - Validation: 4 analysis labs, 0 errors, 0 warnings.
  - Every challenge answer computes from data.
  - 6/6 Case 001 endings with all effects applied.
  - In this build environment Streamlit and Plotly are not installed. Streamlit was replaced by a stand-in, and Plotly
    shows as a warning.
- **Python 3.10+ syntax:** all files compile on Python 3.11.
- **Headless UI click-throughs** with a Streamlit stand-in:
  - 61 Phase 3.1 checks and 36 Phase 4 checks still pass. Only the stylesheet count changed, from 11 to 12.
  - **46 new Phase 5 checks:**
    - navigation, offline state, sealed datasets with no leaks, computed counts;
    - search, filter and raw/clean toggle; cleaning report and duplicate rows; SVG charts; detectors and IP analysis;
    - timeline lanes; locked questions hidden;
    - wrong answer leaves state unchanged; correct answer reveals a finding; stale double-submit rejected;
    - partial-selection and method feedback; join challenge unlocks evidence; datasets unseal from scenes;
    - lab leads open *Follow the money*; all 9 challenges solved; the case still concludes;
    - replay resets the Lab; Cases 002–004 Labs render.
- **Visual review** in headless Chrome of the Preview, Cleaning, Patterns, Statistics, Transactions, Timeline and
  Challenges views (`docs/screenshots/16–22`).

### Known limitations
- **Plotly not exercised here:** Plotly was not installable in the build environment, so the screenshots show the static
  SVG fallback. On your machine, `pip install -r requirements.txt` installs Plotly and the Lab draws interactive charts
  (hover, zoom, legend toggling). The Plotly test then runs as well.
- **pandas versions:** tested on pandas 3.0 and NumPy 2.5. The code sticks to APIs that behave the same on pandas 2.x
  (explicit date formats, text-typed loading, stable sorts), but pandas 2 was not available to test against.
- **Not run on live Streamlit:** as in earlier phases, the UI was exercised through a stand-in and real-CSS renders.
  - New widgets: `st.dataframe`, `st.multiselect`, `st.radio`, `st.plotly_chart`.
  - Width keywords adapt to the installed Streamlit version.
- **Tab selection:** Streamlit keeps the selected tab across reruns. Results appear inside the Challenges tab.
- **Session-only state:** lab progress lives in the browser session, like conversations; there is no persistence yet.
- **No scoring yet:** attempts are recorded but don't feed any score.

## Phase 4 — Characters, Dialogue & Evidence System ✅ (unchanged, still passing)

### Architecture
| Module | Responsibility |
|---|---|
| `engines/dialogue_engine.py` | Characters, availability, trust (base + modifiers + conversation), relationship bands, reactions, conditional greetings, facts and status labels, topics with conditional variants, statements, automatic contradiction detection |
| `engines/evidence_vault.py` | Vault entries (ID, title, category, discovery step and source, description, source, status, importance, relevance), search / filter / sort, evidence views, examination findings with requirements, highlights and effects |
| `engines/interaction_state.py` | `InteractionState`: questions asked, trust changes, reactions, transcript, statements, contradictions, findings (serialisable) |
| `engines/interaction_conditions.py` | Scenario conditions plus `asked`, `statement`, `finding`, `examined`, `contradiction(s)`, `trust` |
| `engines/interaction_session.py` | Session glue for the UI (never raises; errors become a flash message), Interview navigation, network overlay |
| `engines/interaction_validator.py` | Static validation plus the **ending-safety rule**; exploration with all effects applied |
| `ScenarioEngine.apply_external()` | **The only engine change, purely additive.** Applies conversation and examination effects (flags, counters, scene unlocks, evidence) through the engine's existing effect handling. It never touches decisions, the step counter or the current scene, and does nothing once a case is closed |

Data is JSON: `data/interactions/<case>.json` and `data/cases/<case>/examinations.json`
(format: `data/interactions/README.md`). State lives in `st.session_state["interactions"][case_id]`
and resets with *Restart investigation*.

### Safety of the branching engine
- Endings in Case 001 read only 8 flags. Conversation and examination effects are validated never to touch
  them (nor any counter, objective or evidence an ending reads), and may only use flags and counters the scenario
  already knows. Scene unlocks must target scenes the scenario marks as locked.
- `verify_project.py` re-explores Case 001 **with every interaction effect already applied**: 6/6 endings remain
  reachable and there are no dead ends.
- `scenario_engine.py` otherwise unchanged. All scenario, case, evidence and character data files are unchanged.

### Case 001 — The Midnight Breach
**Interviews (4 characters, 18 topics):**

| Character | Reachable when | Highlights |
|---|---|---|
| Mira Kade (lead investigator) | Always | Progress-aware hints; pulls the VPN capture once you have 2 leads (**evidence via conversation**); reviews contradictions |
| Lena Fischer (witness) | After interviewing her in the scenario | Trust depends on how you treated her (reassured +10 / pressed −40). Pressed → hostile; an **apology** (+25) reopens her. At trust ≥ 50 she reveals `s.okoro_ext`, which **unlocks the hidden "Account That Never Died" scene** even on the aggressive route. Hands over the chat export. Contradiction: "clear alert" vs her "probably nothing" message |
| Arjun Rao (victim) | After the MFA trail, the CFO call, or examining the phishing domain | Claims he never typed a code → **contradiction** once the log shows his authenticator approved the reset → confession. Forwards the transfer batch (**evidence via conversation**). Reveals he hired Sam |
| Sam Okoro (suspect) | Once a contractor lead exists | Alibi "no access" contradicted by the VPN certificate; admits logging in after the first contradiction; denies the reply-to alias, contradicted by the domain registrant. Status moves from Person of interest to Suspect: caught lying to Prime suspect. After two lies he **asks for a lawyer and the conversation closes** |

- **5 contradictions** (minor → critical), each linking a statement to evidence; detected in any order.
- **Relationships** revealed by progress (Arjun → Sam "hired him", Lena → Sam "saw his account online", Sam → Arjun "phished his key").

**Examination (6 evidence items, 16 findings):** log (from the CSV dataset), phishing email (headers + body),
chat export, transfer table, VPN capture table, account record. Findings highlight the relevant parts of the view,
some need earlier findings, and some add **leads** that can open the scenario's "Follow the money" gate. Several set
the scenario's `contractor_lead` flag, which **unlocks the hidden scene** and makes Sam interviewable.

### Evidence Vault (`screens/vault.py`)
- Lists only discovered evidence; undiscovered items appear as anonymous "EV-???" sealed slots.
- Each entry shows ID, title, category, importance, examination status, number of findings, and the discovery step and source
  (scene, interview or examination).
- Search by ID, title, source, person or revealed finding text; filter by category (pills) and examination status;
  sort by discovery order, importance or ID.
- The inspection view shows full metadata, relevance, integrity hash, the evidence view with highlights,
  the findings revealed so far, and the inspection points still available or locked, with generic hints.

### Interview Room (`screens/interview.py`)
- The dossier header shows portrait, title, a status label that changes with progress, the relationship, an animated trust meter,
  the current reaction, a conditional greeting, and facts (still-hidden facts are only counted).
- Chat-style transcript with trust changes, plus feedback chips: trust ±, statement recorded, contradiction, evidence logged,
  lead unlocked.
- Questions are tagged Question / Follow-up / Evidence / Confront. Evidence-based questions stay invisible until earned,
  with a count of how many more may open.
- Panels for statements, contradictions and relationships; a contact switcher; Back to investigation.

### Console and network integration
- Console sidebar: **Contacts** (trust, relationship, reaction, contradiction count, Interview button) and
  **Open Evidence Vault**.
- New **Case Notes** tab: statements, contradictions, findings and interview counts.
- **Evidence Network:**
  - Interviews and examinations appear as event nodes.
  - Contradictions show as red animated edges from evidence to person.
  - Evidence nodes carry examination progress badges.
  - The existing hidden-evidence protection is kept: the overlay ignores undiscovered evidence (tested).
- The Case Log shows interview and examination entries. Top nav gains a **Vault** tab.

### Case 002 (reuse)
A small script and catalogue on the schema-1 scenario:
- Priya hands over the merchant statement (evidence via conversation).
- Victor's "debug routes never reach production" is contradicted by an API-log finding.
- Cases 003/004 have no scripts; the vault still works, with derived categories.
