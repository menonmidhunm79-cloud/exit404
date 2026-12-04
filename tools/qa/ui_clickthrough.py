"""
Phase 9 headless UI click-through (Streamlit stand-in — NOT a live browser test).

Runs the real app.py through tools/qa/st_standin.py on a temporary database and
clicks through every ending of every case like a player (Phase 9.2: the reveal is offered
after every completed ending and must change nothing). It never touches the
real database or the real video folder.

    python tools/qa/ui_clickthrough.py                  # uses the supplied videos (read-only; hash-checked)
    python tools/qa/ui_clickthrough.py --no-videos      # proves the game survives missing videos

Exit code 0 = every check passed.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

TMP = Path(tempfile.mkdtemp(prefix="exit404_qa_"))
os.environ["EXIT404_DB_PATH"] = str(TMP / "qa.db")

import st_standin as S  # noqa: E402

S.install()

from engines import investigation_session as inv  # noqa: E402
from engines import reveal_session  # noqa: E402
from engines.reveal_engine import RevealCatalog  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail and not cond else ""))
    return cond


def make_videos(folder: Path, missing=()):
    folder.mkdir(parents=True, exist_ok=True)
    for n in ("001", "002", "003", "004"):
        if f"case_{n}" in missing:
            continue
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=12:duration=1",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(folder / f"case_{n}.mp4")], check=True)


CASE001 = {
    "end_caught_in_the_act": ["ch_network_feeds", "ch_trace_vpn", "ch_vpn_to_dormant", "ch_dormant_to_warroom",
                              "ch_follow_money", "ch_watch_funds", "ch_accuse_sam"],
    "end_clean_sweep": ["ch_open_logs", "ch_trace_mfa", "ch_call_cfo", "ch_cfo_to_warroom", "ch_warroom_lena",
                        "ch_reassure_lena", "ch_notes_to_dormant", "ch_dormant_to_warroom", "ch_follow_money",
                        "ch_freeze_funds", "ch_accuse_sam"],
    "end_money_lost": ["ch_open_logs", "ch_trace_mfa", "ch_mfa_to_warroom", "ch_follow_money", "ch_watch_funds", "ch_accuse_sam"],
    "end_shaky_case": ["ch_open_logs", "ch_logs_to_warroom", "ch_premature_accuse", "ch_accuse_sam"],
    "end_wrong_suspect": ["ch_interview_lena", "ch_pressure_lena", "ch_defensive_to_warroom", "ch_premature_accuse", "ch_accuse_arjun"],
    "end_cold_case": ["ch_network_feeds", "ch_network_to_warroom", "ch_premature_accuse", "ch_hold_case"],
}
CULPRITS = {"case_001": "Sam Okoro", "case_002": "Victor Hale", "case_003": "Owen Pereira", "case_004": "Kestrel"}


class Driver:
    def __init__(self):
        self.app = S.App(str(ROOT / "app.py"))
        self.r = self.app.run()
        if "intro_skip" in self.r.buttons:
            self.r = self.app.run(click="intro_skip")

    def click(self, key):
        self.r = self.app.run(click=key)
        return self.r

    def goto(self, screen):
        S.STATE["screen"] = screen
        self.r = self.app.run()
        return self.r

    @property
    def screen(self):
        return S.STATE.get("screen")

    def open_case(self, case_id):
        self.goto("library")
        self.click(f"lib_open_case_{case_id[-3:]}" if f"lib_open_case_{case_id[-3:]}" in self.r.buttons else f"lib_open_{case_id}")
        return self.r

    def play(self, case_id, path):
        self.open_case(case_id)
        self.click("brief_enter")
        for choice in path:
            step = inv.get_state(S.STATE, case_id).step
            self.click(f"inv_choice_{step}_{choice}")
        return inv.get_state(S.STATE, case_id)


from tests.case_paths import CASE_PATHS, SUCCESS_ENDINGS  # noqa: E402  (authored paths, shared with the tests)


def sha256(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


PROMPT_STATUS = {"success": "Case successfully resolved", "partial": "Case closed · partially resolved",
                 "failure": "Case closed · unresolved"}


def check_ending(case_id, ending, path, with_video):
    """Play one ending through the UI and check the complete Phase 9.2 reveal flow on it."""
    from html import escape
    from engines import evaluation_session as es
    from engines import load_game_data, progression_session
    from engines.reveal_engine import case_truth, culprit_identity
    data = load_game_data()
    tag = f"{case_id} {ending}"
    S.App.new_session()
    d = Driver()
    d.open_case(case_id)
    d.click("brief_enter")
    shown_early = []
    for choice in path:                                              # active investigation: never a reveal
        if "reveal_open" in d.r.buttons:
            shown_early.append(choice)
        d.click(f"inv_choice_{inv.get_state(S.STATE, case_id).step}_{choice}")
    check(f"{tag}: no reveal at any step of the active investigation", not shown_early, shown_early)
    state = inv.get_state(S.STATE, case_id)
    check(f"{tag}: ending reached via UI", state.is_complete and state.ending_id == ending, state.ending_id)
    report = es.report_for(S.STATE, data, case_id)
    store = progression_session.store_for(data)
    before = (json.dumps(report.to_dict(), sort_keys=True, default=str), store.player()["total_xp"],
              json.dumps(state.to_dict(), sort_keys=True))
    solution = data.cases[case_id]["solution"]
    explanation = escape(solution["explanation"])
    culprit = escape(culprit_identity(data, case_id).name)
    txt = d.r.text
    check(f"{tag}: evaluation report shown", "x-eval-head" in txt)
    check(f"{tag}: no duplicate keys", not d.r.duplicate_keys, d.r.duplicate_keys)
    check(f"{tag}: REVEAL THE CULPRIT shown", "reveal_open" in d.r.buttons and d.r.buttons["reveal_open"]["label"] == "REVEAL THE CULPRIT")
    check(f"{tag}: prompt wording matches the outcome ({report.ending_outcome})", PROMPT_STATUS[report.ending_outcome] in txt)
    check(f"{tag}: no video before click", not d.r.videos)
    check(f"{tag}: explanation sealed on the evaluation screen", explanation not in txt and "Final case explanation · sealed" in txt)
    check(f"{tag}: no identity card before declassifying", "x-reveal-id__name" not in txt)
    r = d.click("reveal_open")
    if with_video:
        check(f"{tag}: exactly one video, this case's own file",
              len(r.videos) == 1 and Path(str(r.videos[0]["data"])).name == f"{case_id}.mp4", [v["data"] for v in r.videos])
        check(f"{tag}: no autoplay", bool(r.videos) and r.videos[0]["autoplay"] is False)
    else:
        check(f"{tag}: missing-video slate", not r.videos and "Reconstruction footage unavailable" in r.text)
    check(f"{tag}: identity and explanation hidden while playing", "x-reveal-id__name" not in r.text and explanation not in r.text)
    r = d.click("reveal_declassify")
    check(f"{tag}: the real culprit is declassified", "x-reveal-id__name" in r.text and culprit in r.text, culprit)
    check(f"{tag}: what really happened + key evidence shown", explanation in r.text and
          all(escape(t) in r.text for t in case_truth(data, case_id).key_evidence))
    check(f"{tag}: your investigation compared with the truth", "Your investigation" in r.text and escape(report.ending_title) in r.text
          and f"Final grade {report.grade}" in r.text)
    if report.accusation_correct is False:
        check(f"{tag}: wrong accusation contrasted with the real culprit",
              f"You named {escape(report.accused_name)}. The evidence established {culprit} instead." in r.text)
    if with_video:
        before_keys = [c for c in r.containers if c.startswith("reveal_player_")]
        r = d.click("reveal_replay")
        after_keys = [c for c in r.containers if c.startswith("reveal_player_")]
        check(f"{tag}: replay re-mounts the player", before_keys and after_keys and before_keys != after_keys and len(r.videos) == 1)
    r = d.click("reveal_return")
    check(f"{tag}: return closes the cinematic and keeps the report", not r.videos and "x-reveal-theater" not in r.text
          and "reveal_open" in r.buttons and "x-eval-head" in r.text)
    after_report = es.report_for(S.STATE, data, case_id)
    after = (json.dumps(after_report.to_dict(), sort_keys=True, default=str), store.player()["total_xp"],
             json.dumps(inv.get_state(S.STATE, case_id).to_dict(), sort_keys=True))
    check(f"{tag}: ending, evaluation, grade and XP unchanged by the reveal", before == after)


def run(no_videos=False):
    import config
    supplied = RevealCatalog.load()
    hashes = {}
    if no_videos:
        video_dir, mode = TMP / "no_videos", "no videos"
    elif all(a.playable for a in supplied.all_videos()):
        video_dir, mode = config.REVEAL_VIDEOS_DIR, "supplied videos (read-only)"
        hashes = {a.path: sha256(a.path) for a in supplied.all_videos()}
    else:
        video_dir, mode = TMP / "videos", "throwaway test clips (supplied videos missing)"
        make_videos(video_dir)
    print(f"video mode: {mode}")
    reveal_session.set_catalog(RevealCatalog.load(video_dir=video_dir))
    with_video = not no_videos
    d = Driver()
    check("intro skipped to menu", d.screen == "menu", d.screen)
    check("no duplicate widget keys on menu", not d.r.duplicate_keys, d.r.duplicate_keys)

    # ---- Unlock Cases 002–004 once (close each in order) ---------------------------------------
    d.play("case_001", CASE001["end_clean_sweep"])
    for case_id in ("case_002", "case_003", "case_004"):
        d.goto("library")
        lib_key = f"lib_open_{case_id}"
        check(f"{case_id}: unlocked after the earlier cases close", lib_key in d.r.buttons and not d.r.buttons[lib_key]["disabled"])
        d.play(case_id, CASE_PATHS[case_id][SUCCESS_ENDINGS[case_id]])

    # ---- Phase 9.2: every one of the 22 endings, through the UI ------------------------------------
    endings = [("case_001", e, p) for e, p in CASE001.items()] + \
              [(c, e, p) for c, paths in CASE_PATHS.items() for e, p in paths.items()]
    check("22 authored endings covered", len(endings) == 22, len(endings))
    for case_id, ending, path in endings:
        check_ending(case_id, ending, path, with_video)

    # ---- Replay resets the reveal; a later failure still offers it ----------------------------------
    S.App.new_session()
    d = Driver()
    d.play("case_001", CASE001["end_clean_sweep"])
    d.click("reveal_open")
    d.click("inv_replay")
    check("replay investigation: reveal gone while the new run is active", "reveal_open" not in d.r.buttons and not d.r.videos
          and not inv.get_state(S.STATE, "case_001").is_complete)
    d.play("case_001", CASE001["end_wrong_suspect"])
    check("replay → wrong suspect: reveal offered again", "reveal_open" in d.r.buttons)

    # ---- Stale click protection ------------------------------------------------------------
    S.App.new_session()
    d = Driver()
    d.play("case_001", CASE001["end_caught_in_the_act"])
    spec = d.r.buttons["reveal_open"]
    old_run = spec["args"][2]
    d.click("inv_replay")
    ok = reveal_session.open_reveal(S.STATE, spec["args"][0], "case_001", old_run)
    check("stale REVEAL click from a previous run is refused", ok is False)

    # ---- Navigation away and back keeps state; HQ round trip ----------------------------------
    S.App.new_session()
    d = Driver()
    d.play("case_001", CASE001["end_cold_case"])
    d.click("reveal_open")
    d.click("reveal_declassify")
    d.goto("hq")
    d.goto("investigation")
    check("reveal stage survives HQ round-trip", "x-reveal-id__name" in d.r.text)

    for path, digest in hashes.items():
        check(f"supplied video unchanged: {path.name}", sha256(path) == digest)

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-videos", action="store_true")
    args = ap.parse_args()
    try:
        code = run(args.no_videos)
    finally:
        reveal_session.reset_catalog()
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)
