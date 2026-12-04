"""
EXIT 404 — Phase 1 self-check.

Run:  python verify_project.py

Checks that config loads, required folders exist, CSS files are readable,
every JSON file parses, case data passes validation, every scenario can be
played to an ending without dead ends (exhaustive exploration), and the
automated test suite passes. Exit code 0 = OK.
Phase 5: the Analysis Lab needs pandas and numpy; Plotly is optional at
runtime (static SVG charts are drawn without it) but listed in requirements.
Phase 6: the Detective's Library (data/library/) is validated and its links checked.
Phase 7: every reachable ending is evaluated once and its grade checked against the outcome ceiling.
Phase 8: XP, ranks, achievements, history and saves are exercised on a temporary SQLite database.
Phase 9: culprit reveal configuration, case→video mapping and the supplied reveal videos are checked (read-only).
Only the final checks need Streamlit / Plotly installed.
"""

from __future__ import annotations

import io
import json
import sys
import unittest
from pathlib import Path

import config
from engines import load_game_data, validate_game_data
from engines.route_graph import load_layout, validate_layout
from engines.scenario_engine import Scenario, ScenarioEngine, explore

OK, FAIL, WARN = "[ OK ]", "[FAIL]", "[WARN]"


def _probe_video(path: Path) -> str:
    """Duration / resolution / codec via ffprobe when it is installed (optional; read-only)."""
    import shutil
    import subprocess
    if not shutil.which("ffprobe"):
        return ""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=codec_name,width,height:format=duration", "-of", "json", str(path)],
                             capture_output=True, text=True, timeout=20)
        info = json.loads(out.stdout or "{}")
        stream = (info.get("streams") or [{}])[0]
        duration = float((info.get("format") or {}).get("duration") or 0)
        if not stream:
            return " — no video stream found by ffprobe"
        return f", {stream.get('codec_name')} {stream.get('width')}×{stream.get('height')}, {duration:.1f}s"
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def main() -> int:
    failures = 0
    try:
        import numpy
        import pandas
    except ImportError as exc:
        print(f"{FAIL} {exc.name} not installed — run: pip install -r requirements.txt")
        return 1
    print(f"{OK} pandas {pandas.__version__}, numpy {numpy.__version__}")

    print(f"{OK} config loaded — {config.APP_NAME} v{config.APP_VERSION} ({config.APP_PHASE})")

    for directory in config.REQUIRED_DIRS:
        if not directory.is_dir():
            print(f"{FAIL} missing directory: {directory.relative_to(config.BASE_DIR)}")
            failures += 1
    print(f"{OK} {len(config.REQUIRED_DIRS)} required directories checked")

    for name in config.CSS_FILES:
        path = config.STYLES_DIR / name
        if path.is_file() and path.read_text(encoding="utf-8").strip():
            print(f"{OK} styles/{name} ({path.stat().st_size} bytes)")
        else:
            print(f"{FAIL} styles/{name} missing or empty")
            failures += 1

    for path in sorted(config.DATA_DIR.rglob("*.json")):
        try:
            json.loads(path.read_text(encoding=config.JSON_ENCODING))
            print(f"{OK} {path.relative_to(config.BASE_DIR)} parses")
        except json.JSONDecodeError as exc:
            print(f"{FAIL} {path.relative_to(config.BASE_DIR)}: {exc}")
            failures += 1

    data = load_game_data()
    report = validate_game_data(data)
    print(f"{OK if report.ok else FAIL} validation: {report.summary_line()}")
    for message in report.errors:
        print(f"       error: {message}")
    for message in report.warnings:
        print(f"       warning: {message}")
    failures += len(report.errors)

    # Scenario engine: play every reachable path of every scenario.
    for scenario_id, raw in sorted(data.scenarios.items()):
        try:
            engine = ScenarioEngine(Scenario.from_dict(raw))
            result = explore(engine)
        except Exception as exc:  # noqa: BLE001 - report any engine failure as a failed check
            print(f"{FAIL} scenario {scenario_id}: engine error — {exc}")
            failures += 1
            continue
        endings_defined = {e.ending_id for e in engine.all_endings()}
        problems = []
        if result.truncated:
            problems.append("exploration truncated")
        if result.dead_ends:
            problems.append(f"{len(result.dead_ends)} dead end(s), e.g. at '{result.dead_ends[0][0]}'")
        if endings_defined - set(result.endings):
            problems.append(f"unreachable endings: {sorted(endings_defined - set(result.endings))}")
        if set(engine.scenario.scenes) - result.scenes_reached:
            problems.append(f"unreachable scenes: {sorted(set(engine.scenario.scenes) - result.scenes_reached)}")
        summary = (f"scenario {scenario_id} (schema {engine.scenario.schema_version}): {len(engine.scenario.scenes)} scenes, "
                   f"{len(result.endings)}/{len(endings_defined)} endings reachable, {result.states} states explored")
        if problems:
            print(f"{FAIL} {summary} — {'; '.join(problems)}")
            failures += 1
        else:
            print(f"{OK} {summary}")

    # Phase 4: conversations & examinations must never break endings or create dead ends.
    from engines.interaction_validator import all_external_effects, explore_with_external_effects
    for case_id in sorted(set(data.interactions) | set(data.examinations)):
        raw = data.scenarios.get(data.cases.get(case_id, {}).get("scenario_id", ""))
        if not raw:
            continue
        engine = ScenarioEngine(Scenario.from_dict(raw))
        effects = all_external_effects(data.interactions.get(case_id), data.examinations.get(case_id))
        boosted = explore_with_external_effects(engine, effects)
        expected = {e.ending_id for e in engine.all_endings()}
        if boosted.dead_ends or set(boosted.endings) != expected or boosted.truncated:
            print(f"{FAIL} interactions {case_id}: endings {len(boosted.endings)}/{len(expected)}, "
                  f"{len(boosted.dead_ends)} dead end(s) with interaction effects applied")
            failures += 1
        else:
            script = data.interactions.get(case_id, {})
            topics = sum(len(c.get("topics", [])) for c in script.get("characters", {}).values())
            findings = sum(len(e.get("findings", [])) for e in data.examinations.get(case_id, {}).get("evidence", {}).values())
            print(f"{OK} interactions {case_id}: {len(script.get('characters', {}))} characters, {topics} topics, "
                  f"{findings} findings; {len(boosted.endings)}/{len(expected)} endings still reachable with all {len(effects)} effects applied")

    # Phase 5: Analysis Lab — answers computed from data; findings + interactions + lab effects keep every ending reachable.
    from engines.lab_validator import all_lab_effects
    from engines import lab_session
    for case_id in sorted(data.analysis):
        raw = data.scenarios.get(data.cases.get(case_id, {}).get("scenario_id", ""))
        if not raw:
            continue
        engine = ScenarioEngine(Scenario.from_dict(raw))
        effects = all_external_effects(data.interactions.get(case_id), data.examinations.get(case_id)) + \
            all_lab_effects(data.analysis[case_id])
        boosted = explore_with_external_effects(engine, effects)
        expected = {e.ending_id for e in engine.all_endings()}
        lab = lab_session.lab_for_case(data, case_id)
        try:
            answers = [lab.correct_answer(c) for c in lab.config.challenges]
            rows = sum(lab.load(d)[1].shape[0] for d in lab.config.order)
            computed = all(a not in (None, [], "") for a in answers)
        except Exception as exc:  # noqa: BLE001 - report anything as a failed check
            computed, rows = False, 0
            print(f"{FAIL} analysis lab {case_id}: {type(exc).__name__}: {exc}")
        if boosted.dead_ends or set(boosted.endings) != expected or boosted.truncated or not computed:
            print(f"{FAIL} analysis lab {case_id}: endings {len(boosted.endings)}/{len(expected)}, "
                  f"{len(boosted.dead_ends)} dead end(s), answers computed: {computed}")
            failures += 1
        else:
            print(f"{OK} analysis lab {case_id}: {len(lab.config.order)} datasets ({rows} clean rows), "
                  f"{len(answers)} challenges computed from data; {len(boosted.endings)}/{len(expected)} endings reachable "
                  f"with all {len(effects)} interaction + lab effects applied")

    # Phase 6: Detective's Library — books load, every chapter link resolves, every game object has a reference.
    from engines.library import Library
    from engines.validator import library_reference_targets
    library = Library.from_raw(data.library, data.cases)
    targets = library_reference_targets(data)
    uncovered = ([e for e in data.evidence if not library.chapters_for("evidence", e)]
                 + [f for f in targets["findings"] if not library.chapters_for("findings", f)]
                 + [c for c in targets["challenges"] if not library.chapters_for("challenges", c)]
                 + [d for d in targets["datasets"] if not library.chapters_for("datasets", d)])
    case_books = [b for b in library.books if b.kind == "case"]
    if library.master() is None or len(case_books) != len(data.cases) or uncovered:
        print(f"{FAIL} detective's library: master={library.master() is not None}, case books {len(case_books)}/{len(data.cases)}, "
              f"objects without a chapter: {uncovered}")
        failures += 1
    else:
        links = sum(len(ids) for c in library.chapters() for ids in c.links.values())
        print(f"{OK} detective's library: {len(library.books)} books, {len(library.chapters())} chapters, "
              f"{len(library.categories())} topics, {links} evidence/finding/challenge/dataset/scene links; "
              f"all {len(data.evidence)} evidence items, {len(targets['findings'])} findings, "
              f"{len(targets['challenges'])} Lab challenges and {len(targets['datasets'])} datasets have a chapter")

    # Phase 7: evaluation — every reachable ending of every case is scored; grades respect outcome ceilings; scored once.
    from engines import evaluation_session
    from engines import investigation_session as inv_session
    from engines.scoring_engine import GRADE_ORDER, OUTCOME_CLASSES
    for case_id in sorted(data.cases):
        engine = inv_session.engine_for_case(data, case_id)
        if engine is None:
            continue
        exploration = explore(engine)
        problems, summary = [], []
        for ending_id, path in sorted(exploration.endings.items()):
            session: dict = {}
            inv_session.start_or_resume(session, data, case_id)
            for choice in path:
                state = inv_session.get_state(session, case_id)
                inv_session.choose(session, data, case_id, choice, state.step)
            first = evaluation_session.report_for(session, data, case_id)
            again = evaluation_session.report_for(session, data, case_id)
            runs = list(session.get(evaluation_session.KEY_STATS, {}).values())
            if first is None or first != again or runs != [1]:
                problems.append(f"{ending_id}: not evaluated exactly once")
                continue
            ceiling = OUTCOME_CLASSES[first.outcome_class]["ceiling"]
            if GRADE_ORDER.index(first.grade) < GRADE_ORDER.index(ceiling) or first.ending_id != ending_id:
                problems.append(f"{ending_id}: grade {first.grade} above ceiling {ceiling}")
            summary.append(f"{ending_id.replace('end_', '')}={first.grade}")
        if problems or not exploration.endings:
            print(f"{FAIL} evaluation {case_id}: {problems or 'no endings'}")
            failures += 1
        else:
            print(f"{OK} evaluation {case_id}: {len(exploration.endings)} ending(s) scored once, grades within outcome "
                  f"ceilings (minimal play: {', '.join(summary)})")

    # Phase 8: progression & persistence — exercised on a temporary database (real progress is never touched).
    import shutil
    import tempfile
    from engines import progression_session, save_manager
    from engines.database import Database, SCHEMA_VERSION
    from engines.progression_engine import ProgressStore
    tmp_dir = tempfile.mkdtemp(prefix="exit404_verify_")
    try:
        db_path = Path(tmp_dir) / "verify.db"
        store = ProgressStore(Database(db_path), player=data.player)
        engine = inv_session.engine_for_case(data, "case_001")
        path = sorted(explore(engine).endings.items())[0][1]
        session: dict = {}
        inv_session.start_or_resume(session, data, "case_001")
        for choice in path:
            inv_session.choose(session, data, "case_001", choice, inv_session.get_state(session, "case_001").step)
        first = progression_session.sync(session, data, store, force=True)
        again = progression_session.sync(session, data, store, force=True)
        saved = save_manager.list_saves(store).get("case_001")           # closed cases autosave
        store.db.close()
        reopened = ProgressStore(Database(db_path), player=data.player)  # simulated restart
        loaded = save_manager.load(reopened, data, "case_001")
        problems = []
        if first is None or first.xp_gained <= 0 or again is None or again.xp_gained != 0:
            problems.append("XP not awarded exactly once")
        if reopened.player()["total_xp"] != first.total_xp or reopened.consistency():
            problems.append(f"state after restart inconsistent {reopened.consistency()}")
        if saved is None or not loaded["investigation"].is_complete or reopened.db.schema_version != SCHEMA_VERSION:
            problems.append("save / schema check failed")
        if problems:
            print(f"{FAIL} progression & persistence: {problems}")
            failures += 1
        else:
            print(f"{OK} progression & persistence: SQLite schema v{SCHEMA_VERSION}, {first.xp_gained} XP for one closed case "
                  f"(re-sync +0), rank {first.rank.title}, {len(first.achievements)} achievement(s); "
                  f"progress, history and save survive a restart; ledger consistent")
        reopened.db.close()
    except Exception as exc:  # noqa: BLE001 - any failure is a failed check
        print(f"{FAIL} progression & persistence: {type(exc).__name__}: {exc}")
        failures += 1
    finally:
        progression_session.reset_cache()
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # Phase 9: Culprit Reveal Cinematic — configuration, mapping and the supplied video files (read-only checks).
    from engines.reveal_engine import RevealCatalog, RevealConfigError, LARGE_VIDEO_BYTES, validate_reveals
    try:
        catalog = RevealCatalog.load()
        errors, _warnings = validate_reveals(catalog, data)
        if errors:
            print(f"{FAIL} culprit reveal config: {errors[0]}" + (f" (+{len(errors) - 1} more)" if len(errors) > 1 else ""))
            failures += len(errors)
        else:
            print(f"{OK} culprit reveal config: {len(catalog.videos)} cases mapped (case_00N → case_00N.mp4); "
                  f"policy '{catalog.rules.policy}': offered after every completed ending, never during an investigation")
        missing = []
        for asset in catalog.all_videos():
            rel = asset.path.relative_to(config.BASE_DIR) if asset.path.is_relative_to(config.BASE_DIR) else asset.path
            if asset.playable:
                detail = _probe_video(asset.path)
                big = " — large file, consider a lighter encode" if asset.size_bytes > LARGE_VIDEO_BYTES else ""
                print(f"{OK} reveal video {rel}: {asset.size_label}, MP4 ({asset.brand}){detail}{big}")
            else:
                missing.append(asset.filename)
                print(f"{WARN} reveal video {rel}: {asset.problem.upper()} — the game shows a 'footage unavailable' panel instead")
        if missing:
            print(f"{WARN} {len(missing)} of {len(catalog.videos)} reveal videos not installed: {', '.join(missing)} "
                  f"(place the supplied files in {config.REVEAL_VIDEOS_DIR.relative_to(config.BASE_DIR)}/)")
    except RevealConfigError as exc:
        print(f"{FAIL} culprit reveal config: {exc}")
        failures += 1

    # Investigation-map layouts (display-only files in data/scenarios/layouts/).
    for scenario_id, raw in sorted(data.scenarios.items()):
        layout = load_layout(scenario_id)
        if layout is None:
            continue
        errors = validate_layout(layout, ScenarioEngine(Scenario.from_dict(raw)))
        if errors:
            print(f"{FAIL} map layout {scenario_id}: {errors[0]}" + (f" (+{len(errors) - 1} more)" if len(errors) > 1 else ""))
            failures += 1
        else:
            print(f"{OK} map layout {scenario_id}: {len(layout['positions'])} scenes positioned")

    # Typography: bundled faces present with licences; preferred faces optional.
    missing = [f"{f['family']} {f['weight']}" for f in config.FONT_FACES
               if f["family"] in config.BUNDLED_FONT_FAMILIES and not any((config.FONTS_DIR / n).is_file() for n in f["files"])]
    preferred = sorted({f["family"] for f in config.FONT_FACES if f["family"] in config.PREFERRED_FONT_FAMILIES
                        and any((config.FONTS_DIR / n).is_file() for n in f["files"])})
    licences = [p.name for p in config.FONTS_DIR.glob("*-OFL.txt")]
    if missing:
        print(f"{FAIL} fonts: bundled faces missing: {', '.join(missing)}")
        failures += 1
    else:
        note = f"preferred installed: {', '.join(preferred)}" if preferred else "preferred Orbitron/Rajdhani/Sora not installed — fallbacks active"
        print(f"{OK} fonts: {', '.join(config.BUNDLED_FONT_FAMILIES)} bundled ({len(licences)} licences); {note}")

    # Automated tests (tests/), run quietly.
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(config.BASE_DIR / "tests"), top_level_dir=str(config.BASE_DIR))
    outcome = unittest.TextTestRunner(stream=stream, verbosity=0).run(suite)
    if outcome.wasSuccessful():
        skipped = f" ({len(outcome.skipped)} skipped: {outcome.skipped[0][1]})" if outcome.skipped else ""
        print(f"{OK} automated tests: {outcome.testsRun - len(outcome.skipped)} passed{skipped}")
    else:
        print(f"{FAIL} automated tests: {len(outcome.failures)} failed, {len(outcome.errors)} errors of {outcome.testsRun}")
        print("       run: python -m unittest discover -s tests -v")
        failures += len(outcome.failures) + len(outcome.errors)

    try:
        import streamlit  # noqa: F401
        print(f"{OK} streamlit {streamlit.__version__} installed")
    except ImportError:
        print(f"{FAIL} streamlit not installed — run: pip install -r requirements.txt")
        failures += 1
    try:
        import plotly  # noqa: F401
        print(f"{OK} plotly {plotly.__version__} installed — interactive charts")
    except ImportError:
        print(f"{WARN} plotly not installed — the Analysis Lab falls back to static SVG charts (pip install -r requirements.txt)")

    print("\nALL CHECKS PASSED" if failures == 0 else f"\n{failures} CHECK(S) FAILED")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
