# Culprit reveal data (Phase 9; universal since Phase 9.2)

`case_reveals.json` configures the **REVEAL THE CULPRIT** cinematic on the ending screen.

| Key | Meaning |
|---|---|
| `availability.policy` | `any_completed_ending` — the only supported value. The reveal is offered after **every** terminal ending of a case. |
| `videos` | `case_id → file name` inside `assets/videos/case_reveals/`. Plain file names only (no folders). |

## Policy (Phase 9.2)

The culprit reveal is a **storytelling and educational feature, not a reward**. Every player who reaches any
ending of a case can watch that case's reconstruction and declassify the real culprit — after a success, a partial
result, a wrong accusation, a cold case, or a preliminary report from a save made before Phase 9.1.

Availability depends only on two facts: the current investigation has reached a terminal ending, and the case has a
mapped video. It never depends on grade, score, accusation accuracy, ending outcome (`success` / `partial` /
`failure`), outcome class or objectives. It is never offered while an investigation is still active.

The loader rejects any other policy, and also rejects the old Phase 9 `eligibility` block, so performance gating
cannot be switched back on by editing data (tested).

## What the player sees

1. The ending screen and the Phase 7 report, exactly as earned. A **REVEAL THE CULPRIT** panel whose wording follows
   the player's real outcome (*Case successfully resolved* / *Case closed · partially resolved* / *Case closed ·
   unresolved*). It names nobody. The report's culprit-naming case explanation is sealed here and declassified in
   the reveal.
2. The case's own video in the centred cinematic panel (native controls, no autoplay, no automatic fullscreen).
3. **DECLASSIFY IDENTITY**: the real culprit (from `case.json → solution.culprit_id` and `characters.json`), what
   really happened (`solution.explanation`), the evidence that established it (`solution.key_evidence`), and how the
   player's investigation compares — their ending, their accusation against the truth, why the outcome was what it
   was, and the final grade, which the reveal does not change.

After a wrong accusation the identity is still the real culprit, never the person accused.

## What the reveal never changes

The ending, evaluation, grade, score, accusation accuracy, XP, rank, achievements, objectives, saves, case history
and unlocks. The reveal state lives only in the browser session and is never saved. Tested on all 22 endings by
comparing every progress table, the evaluation and the investigation state before and after a full reveal.
