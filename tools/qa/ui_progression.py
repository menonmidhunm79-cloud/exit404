"""
Phase 9 headless UI QA — progression, unlocks, save/resume and every screen
(Streamlit stand-in — NOT a live browser test). Uses a temporary database only.

    python tools/qa/ui_progression.py
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
TMP = Path(tempfile.mkdtemp(prefix="exit404_qa_prog_"))
DB = TMP / "qa.db"
os.environ["EXIT404_DB_PATH"] = str(DB)

import st_standin as S  # noqa: E402

S.install()

from engines import interaction_session as isess  # noqa: E402
from engines import investigation_session as inv  # noqa: E402
from engines import lab_session, progression_session, reveal_session  # noqa: E402
from engines.data_loader import load_game_data  # noqa: E402
from engines.reveal_engine import RevealCatalog  # noqa: E402
from ui_clickthrough import CASE001, RESULTS, Driver, check  # noqa: E402
from tests.case_paths import SUCCESS_ENDINGS, success_path  # noqa: E402

os.environ["EXIT404_DB_PATH"] = str(DB)   # ui_clickthrough sets its own path on import

CASES = ("case_001", "case_002", "case_003", "case_004")
SCREENS = ("menu", "hq", "library", "handbook", "profile", "briefing", "investigation", "vault", "interview", "lab")


def restart_streamlit():
    """Equivalent of stopping and re-running `streamlit run app.py`: every process cache and connection is new."""
    progression_session.reset_cache()
    S._cache.clear()
    S.App.new_session()
    return Driver()


def snapshot(case_id):
    st = inv.get_state(S.STATE, case_id)
    ist = isess.get_state(S.STATE, case_id)
    return dict(scene=st.current_scene, step=st.step, choices=list(st.history) if hasattr(st, "history") else None,
                evidence=sorted(st.unlocked_evidence), flags=sorted(st.flags), complete=st.is_complete,
                findings={k: sorted(v) for k, v in ist.findings.items()}, solved=sorted(getattr(ist, "solved", {}) or {}),
                attempts={k: len(v) for k, v in ist.challenge_attempts.items()})


def store_numbers():
    store = progression_session.store_for(load_game_data())
    p = store.player()
    ach = [r[0] for r in store.db.query("SELECT achievement_id FROM achievements_unlocked ORDER BY achievement_id")]
    ledger_keys = [r[0] for r in store.db.query("SELECT action_key FROM xp_ledger")]
    return dict(xp=int(p["total_xp"]), rank=p["rank_id"], achievements=ach, ledger=len(ledger_keys),
                unique=len(set(ledger_keys)) == len(ledger_keys), consistency=store.consistency(),
                completed=sorted(store.completed_cases()))


def lib_state(d):
    d.goto("library")
    return {c: (f"lib_open_{c}" in d.r.buttons and not d.r.buttons[f"lib_open_{c}"]["disabled"]) for c in CASES}


def examine_some(d, case_id, limit=3):
    """Open the vault and click Examine on available findings, like a player."""
    S.STATE["active_case_id"] = case_id
    d.goto("vault")
    done = 0
    for ev in sorted(inv.get_state(S.STATE, case_id).unlocked_evidence):
        if f"vault_open_{ev}" not in d.r.buttons:
            continue
        d.click(f"vault_open_{ev}")
        for key in [k for k in d.r.buttons if k.startswith("exam_") and not d.r.buttons[k]["disabled"]]:
            if done >= limit:
                return done
            d.click(key)
            done += 1
            break
    return done


def solve_some(d, case_id, limit=2):
    """Answer available Lab challenges through the real answer widgets."""
    data = load_game_data()
    lab = lab_session.lab_for_case(data, case_id)
    S.STATE["active_case_id"] = case_id
    solved = 0
    for _ in range(limit):
        d.goto("lab")
        views = [v for v in lab.challenge_views(inv.get_state(S.STATE, case_id), isess.get_state(S.STATE, case_id)) if v.status == "available"]
        if not views:
            break
        c = views[0].challenge
        ans_key = next((k for k in d.r.widgets if k.startswith(f"lab_ans_{c.challenge_id}_")), None)
        sub_key = next((k for k in d.r.buttons if k.startswith(f"lab_submit_{c.challenge_id}_")), None)
        if not ans_key or not sub_key:
            break
        answer = lab.correct_answer(c)
        S.STATE[ans_key] = [str(x) for x in answer] if c.kind == "select_records" else (answer if c.kind == "choice" else str(answer))
        d.click(sub_key)
        solved += 1
    return solved


def screen_sweep(d, label):
    """Every screen for every case: renders, no duplicate keys, no error banners, no Python tracebacks."""
    problems = []
    for case_id in CASES:
        S.STATE["selected_case_id"] = case_id
        if d.r and (S.STATE.get("active_case_id") is None):
            S.STATE["active_case_id"] = case_id
        for screen in SCREENS:
            try:
                d.goto(screen)
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{case_id}/{screen}: {type(exc).__name__}: {exc}")
                continue
            if d.r.duplicate_keys:
                problems.append(f"{case_id}/{screen}: duplicate keys {d.r.duplicate_keys}")
            errs = [m for m in d.r.messages if m[0] == "error"]
            if errs:
                problems.append(f"{case_id}/{screen}: error banner {errs}")
            if "Traceback" in d.r.text or "None</" in d.r.text:
                problems.append(f"{case_id}/{screen}: suspicious output")
            if not d.r.text.strip():
                problems.append(f"{case_id}/{screen}: empty screen")
    check(f"screen sweep ({label}): all {len(SCREENS)} screens × 4 cases render cleanly", not problems, "; ".join(problems[:5]))


def run():
    reveal_session.set_catalog(RevealCatalog.load(video_dir=TMP / "no_videos"))
    d = Driver()

    # ---- 1. Fresh profile: unlocks consistent everywhere ------------------------------------
    check("fresh: only Case 001 open in the Case Library", lib_state(d) == {"case_001": True, "case_002": False, "case_003": False, "case_004": False}, lib_state(d))
    for case_id in ("case_002", "case_003", "case_004"):
        S.STATE["selected_case_id"] = case_id
        d.goto("briefing")
        check(f"fresh: {case_id} briefing shows clearance required", "Clearance required" in d.r.text and "brief_enter" not in d.r.buttons)
        d.goto("investigation")
        check(f"fresh: {case_id} cannot be investigated directly", "No investigation available" in d.r.text)
    S.STATE["selected_case_id"] = "case_001"
    screen_sweep(d, "fresh profile")

    # ---- 2. Case 001 partial run: evidence, decisions, examination, Lab; then save --------------
    d = restart_streamlit()
    d.play("case_001", CASE001["end_clean_sweep"][:4])
    examined = examine_some(d, "case_001")
    solved = solve_some(d, "case_001")
    check("case 001 mid-run: evidence examined through the vault", examined >= 1, examined)
    check("case 001 mid-run: Lab challenges solved through the answer widgets", solved >= 1, solved)
    # Interviews through the console's contact cards and the Interview Room topic buttons.
    d.goto("investigation")
    contacts = [k for k in d.r.buttons if k.startswith("contact_btn_") and not d.r.buttons[k]["disabled"]]
    asked = 0
    if contacts:
        d.click(contacts[0])
        check("contact card opens the Interview Room", d.screen == "interview", d.screen)
        for _ in range(3):
            topics = [k for k in d.r.buttons if k.startswith("talk_") and not d.r.buttons[k]["disabled"]]
            if not topics:
                break
            seq = isess.get_state(S.STATE, "case_001").seq
            d.click(topics[0])
            asked += isess.get_state(S.STATE, "case_001").seq > seq
        d.click("iv_back")
    check("interview topics answered through the UI", asked >= 1, asked)
    check("back from interview returns to the console", d.screen == "investigation", d.screen)
    d.goto("investigation")
    before = snapshot("case_001")
    check("evidence discovered in the investigation appears in the vault", all(f"vault_open_{e}" in (d.goto("vault") or d.r).buttons
                                                                             for e in before["evidence"]))
    d.goto("investigation")
    d.click("inv_file_save")
    check("save: confirmation shown", "Investigation saved" in d.r.text or "up to date" in d.r.text)
    nums_before = store_numbers()
    check("XP awarded for live actions before saving", nums_before["xp"] > 0, nums_before)

    # ---- 3. Restart Streamlit, resume from HQ -------------------------------------------------
    d = restart_streamlit()
    check("after restart: nothing loaded in session", inv.get_state(S.STATE, "case_001") is None)
    d.goto("hq")
    check("after restart: HQ offers resume", "hq_resume_case_001" in d.r.buttons)
    d.click("hq_resume_case_001")
    after = snapshot("case_001")
    check("resume: lands on the investigation console", d.screen == "investigation")
    for field in ("scene", "step", "evidence", "flags", "findings", "attempts", "complete"):
        check(f"resume: {field} restored exactly", before[field] == after[field], f"{before[field]} != {after[field]}")
    nums_after = store_numbers()
    check("resume: XP not duplicated", nums_after["xp"] == nums_before["xp"], (nums_before["xp"], nums_after["xp"]))
    check("resume: rank and achievements unchanged", (nums_after["rank"], nums_after["achievements"]) == (nums_before["rank"], nums_before["achievements"]))
    check("ledger: unique keys and consistent", nums_after["unique"] and not nums_after["consistency"], nums_after)

    # ---- 4. Finish Case 001 after resume; unlocks; completed stays completed ----------------------
    for choice in CASE001["end_clean_sweep"][4:]:
        d.click(f"inv_choice_{inv.get_state(S.STATE, 'case_001').step}_{choice}")
    check("resumed run reaches Clean Sweep", inv.get_state(S.STATE, "case_001").ending_id == "end_clean_sweep")
    check("reveal offered after a resumed successful run", "reveal_open" in d.r.buttons)
    nums_closed = store_numbers()
    check("completion pays XP once", nums_closed["xp"] > nums_after["xp"] and nums_closed["completed"] == ["case_001"], nums_closed)
    check("after 001 closed: Case 002 opens, 003/004 stay locked",
          lib_state(d) == {"case_001": True, "case_002": True, "case_003": False, "case_004": False}, lib_state(d))
    d.goto("profile")
    check("profile: case history lists The Midnight Breach", "The Midnight Breach" in d.r.text)

    # ---- 5. Second case saved separately; saves don't overwrite each other -----------------------
    d.open_case("case_002")
    d.click("brief_enter")
    first = success_path("case_002")[0]
    d.click(f"inv_choice_{inv.get_state(S.STATE, 'case_002').step}_{first}")
    solve_some(d, "case_002", limit=1)
    S.STATE["active_case_id"] = "case_002"
    d.goto("investigation")
    d.click("inv_file_save")
    snap2 = snapshot("case_002")
    pre_restart = store_numbers()
    d = restart_streamlit()
    d.goto("hq")
    check("HQ lists both saves (001 completed, 002 in progress)", {"hq_resume_case_001", "hq_resume_case_002"} <= set(d.r.buttons), sorted(d.r.buttons))
    d.click("hq_resume_case_002")
    check("case 002 save restored independently", snapshot("case_002") == snap2)
    d.goto("hq")
    d.click("hq_resume_case_001")
    s1 = inv.get_state(S.STATE, "case_001")
    check("case 001 still completed after restart (not overwritten)", s1.is_complete and s1.ending_id == "end_clean_sweep")
    check("completed case keeps its reveal after restart", "reveal_open" in d.r.buttons)
    n = store_numbers()
    check("restart + two resumes: XP, rank, achievements identical", (n["xp"], n["rank"], n["achievements"]) ==
          (pre_restart["xp"], pre_restart["rank"], pre_restart["achievements"]) and not n["consistency"], (pre_restart, n))

    # ---- 6. Close 002, 003 → 004 unlock chain ------------------------------------------------------
    d.goto("hq")
    for case_id in ("case_002", "case_003", "case_004"):
        S.STATE["selected_case_id"] = case_id
        S.STATE["active_case_id"] = case_id
        d.goto("investigation")
        if inv.get_state(S.STATE, case_id) is None:
            d.open_case(case_id)
            d.click("brief_enter")
        st = inv.get_state(S.STATE, case_id)
        for choice in success_path(case_id)[st.step:]:
            d.click(f"inv_choice_{inv.get_state(S.STATE, case_id).step}_{choice}")
        check(f"{case_id}: successful resolution through the UI", inv.get_state(S.STATE, case_id).ending_id == SUCCESS_ENDINGS[case_id])
        check(f"{case_id}: reveal offered after the success", "reveal_open" in d.r.buttons)
        expected = {"case_002": {"case_003": True, "case_004": False}, "case_003": {"case_003": True, "case_004": True},
                    "case_004": {"case_004": True}}[case_id]
        ls = lib_state(d)
        check(f"after {case_id} closed: unlock chain correct", {k: ls[k] for k in expected} == expected, ls)
    screen_sweep(d, "late game")

    # ---- 6b. Restart, then resume every closed case: ending, reveal and XP intact ------------------
    before_restart = store_numbers()
    d = restart_streamlit()
    for case_id in ("case_001", "case_002", "case_003", "case_004"):
        d.goto("hq")
        if f"hq_resume_{case_id}" not in d.r.buttons:
            check(f"after restart: HQ offers {case_id}", False, sorted(d.r.buttons))
            continue
        d.click(f"hq_resume_{case_id}")
        st = inv.get_state(S.STATE, case_id)
        expected_end = "end_clean_sweep" if case_id == "case_001" else SUCCESS_ENDINGS[case_id]
        check(f"after restart: {case_id} restored on its ending", st is not None and st.is_complete and st.ending_id == expected_end,
              st.ending_id if st else None)
        check(f"after restart: {case_id} reveal still offered", "reveal_open" in d.r.buttons)
    after_restart = store_numbers()
    check("after restart + 4 resumes: XP, rank, achievements, completions identical",
          (after_restart["xp"], after_restart["rank"], after_restart["achievements"], after_restart["completed"]) ==
          (before_restart["xp"], before_restart["rank"], before_restart["achievements"], before_restart["completed"])
          and not after_restart["consistency"], (before_restart, after_restart))

    # ---- 7. Replay a closed case worse: no XP removed, rank never drops ----------------------------
    before_replay = store_numbers()
    d.play("case_001", [])  # opens console (closed run)
    d.click("inv_replay")
    for choice in CASE001["end_wrong_suspect"]:
        d.click(f"inv_choice_{inv.get_state(S.STATE, 'case_001').step}_{choice}")
    after_replay = store_numbers()
    ranks = [r["rank_id"] for r in __import__("json").load(open(ROOT / "data/progression/ranks.json"))["ranks"]]
    check("worse replay: XP never decreases", after_replay["xp"] >= before_replay["xp"], (before_replay["xp"], after_replay["xp"]))
    check("worse replay: rank never drops", ranks.index(after_replay["rank"]) >= ranks.index(before_replay["rank"]))
    check("worse replay: achievements kept, ledger consistent", set(before_replay["achievements"]) <= set(after_replay["achievements"]) and not after_replay["consistency"])
    check("worse replay: case still counted completed", "case_001" in after_replay["completed"])
    check("worse replay: reveal still offered after the wrong-suspect ending (Phase 9.2)", "reveal_open" in d.r.buttons)
    xp_before_reveal = store_numbers()
    d.click("reveal_open")
    d.click("reveal_declassify")
    check("worse replay: the reveal declassifies the real culprit", "Sam Okoro" in d.r.text)
    check("worse replay: watching the reveal pays nothing and changes nothing", store_numbers() == xp_before_reveal)

    # ---- 8. Damaged save is rejected safely ------------------------------------------------------------
    progression_session.reset_cache()
    con = sqlite3.connect(DB)
    con.execute("UPDATE saves SET payload = substr(payload, 1, length(payload) - 20) || 'tampered-tampered!!!' WHERE case_id = 'case_002'")
    con.commit()
    con.close()
    keep = store_numbers()
    d = restart_streamlit()
    d.goto("hq")
    if "hq_resume_case_002" in d.r.buttons:
        d.click("hq_resume_case_002")
    check("tampered save: not restored", inv.get_state(S.STATE, "case_002") is None or not inv.get_state(S.STATE, "case_002").step)
    check("tampered save: player told plainly, no SQL/paths shown", "Could not resume" in d.r.text and "SELECT" not in d.r.text and str(TMP) not in d.r.text)
    still = store_numbers()
    check("tampered save: XP, history and other saves untouched", (still["xp"], still["completed"]) == (keep["xp"], keep["completed"]))

    # ---- 9. Unreadable database: game keeps running, nothing deleted ------------------------------------
    progression_session.reset_cache()
    bad = TMP / "garbage.db"
    bad.write_bytes(b"this is not a sqlite database" * 50)
    os.environ["EXIT404_DB_PATH"] = str(bad)
    d = restart_streamlit()
    d.goto("hq")
    check("unreadable DB: game still renders HQ", "topnav_hq" in d.r.buttons)
    check("unreadable DB: file left untouched", bad.read_bytes() == b"this is not a sqlite database" * 50)
    os.environ["EXIT404_DB_PATH"] = str(DB)
    progression_session.reset_cache()

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        code = run()
    finally:
        reveal_session.reset_catalog()
        progression_session.reset_cache()
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)
