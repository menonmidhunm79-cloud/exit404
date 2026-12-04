# Culprit reveal videos (Phase 9 / 9.1 / 9.2)

The four supplied case-reconstruction videos. They are **supplied assets**: the game only reads them. It never
renames, re-encodes, compresses, moves or writes them, and it serves a video only while that case's reveal panel is open.

| Case | File | Size | Verified format | The case's success ending(s), for reference (the video is offered after every ending) |
|---|---|---|---|---|
| `case_001` — The Midnight Breach (Operation Nightfall) | `case_001.mp4` | 6.1 MB · 6,433,930 bytes | H.264 1280×720, 24 fps · AAC 48 kHz stereo · 20.0 s | Caught in the Act · Clean Sweep |
| `case_002` — The Phantom Transaction (Operation Ghostpay) | `case_002.mp4` | 4.2 MB · 4,371,495 bytes | H.264 848×478, 24 fps · AAC 48 kHz stereo · 20.0 s | Ghost Route Closed |
| `case_003` — The 11:47 Mystery (Operation Still Hour) | `case_003.mp4` | 4.1 MB · 4,341,372 bytes | H.264 848×478, 24 fps · AAC 44.1 kHz stereo · 20.1 s | The Still Hour, Broken |
| `case_004` — The Broken System (Operation Gridlock) | `case_004.mp4` | 6.1 MB · 6,435,833 bytes | H.264 1280×720, 24 fps · AAC 48 kHz stereo · 20.0 s | Green Across the City |

All four are MP4 (ISO-BMFF, brand `mp42`), checked with `ffprobe` and by `python verify_project.py`. During Phase 9.1, five
frames sampled from each video (one every 4 s) were reviewed: each shows its own case's details. The mapping lives in `data/reveals/case_reveals.json`
(`case_00N → case_00N.mp4`).

## When a video plays

After **any** completed ending of its case (Phase 9.2) — success, partial, wrong accusation, cold case, or a
preliminary report from an older save. The reveal is a storytelling and educational feature, not a reward, so grade,
score and accusation accuracy play no part; it is never offered while an investigation is active. The player clicks
**REVEAL THE CULPRIT**; nothing autoplays and nothing goes fullscreen by itself. Each case plays only its own file, and
the declassified identity is always the real culprit from `case.json`, even after a wrong accusation.

## If a file is missing or unreadable

The reveal panel shows *Reconstruction footage unavailable*. The identity can still be declassified, and the game,
score, XP, saves and case history are not affected (tested with `python tools/qa/ui_clickthrough.py --no-videos`).

## Integrity

SHA-256 of the supplied files (identical before and after Phase 9.1; `sha256sum -c` in this folder):

```
6fb82879fa84fb44bc96cc6dce53d0c323b00cc1b51c8350bb0ada567b1b14fe  case_001.mp4
fb7375ae72ba5fbf232ff7fb62aafdc645d1030fbc6fba62b94b338eb632f37f  case_002.mp4
b49224d0d531a6094c8919befab465d53982605d4e461ad56515d69b0efaf0ca  case_003.mp4
ae56d3a15f934ab99c3a4062122ee2f81872820148bc6a2d88e9990c22ddd7c6  case_004.mp4
```
