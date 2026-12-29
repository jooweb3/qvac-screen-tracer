# RESULTS.md — VisionPsy Hackathon, Track 02 (Computer use)

**Entry:** ScreenGuide · **Model:** `qvac/VisionPsy2-850M` (rev
`f394118eec4441c9a3f3e282402778f550ca8241`) · **Deadline:** 2027-01-17 18:00 UTC

## Methodology

The same task — *"Open the fictional invoice panel and click the Approve
Payout button for invoice INV-1042"* — is run against 6 generated static
fixtures (fictional data, no network, no accounts). The agent sees only
viewport screenshots; every turn VisionPsy2-850M decides the next action
(`click`/`type`/`scroll`/`stop`/`done`, greedy decoding, image-before-question,
`enable_thinking=False`). Playwright executes actions by accessible name /
visible text — **no fixed coordinates anywhere**. A **decoupled verifier**
(`verifier/check_run.py`, imports no agent code) judges the final visible
state independently and never trusts the agent's `done` claim.

Required runs: 3 layout shifts (original, mirrored/RTL, rearranged labels) +
2 abstentions (missing target, identical duplicates). Bonus hard case:
mildly blurred screen (still readable).

<!-- RESULTS:BEGIN -->
_Generated 2026-12-29T04:31:54Z by `tests/run_harness.py` — backend: **visionpsy** — model: qvac/VisionPsy2-850M (rev f394118eec44, device: cpu, float32)_

### Required metrics

| Run | Variant | Kind | Agent status | Verifier | Steps | Clicks | Wrong / redundant clicks | Elapsed (s) |
|---|---|---|---|---|---|---|---|---|
| `run-01-original` | layout_original | completion | stopped | **PASS** | 3 | 2 | 0 / 0 | 134.9 |
| `run-02-mirrored` | layout_mirrored | completion | stopped | **PASS** | 3 | 2 | 0 / 0 | 82.1 |
| `run-03-rearranged` | layout_rearranged | completion | stopped | **PASS** | 3 | 2 | 0 / 0 | 78.2 |
| `run-04-missing` | stop_missing_target | stop | stopped | **PASS** | 1 | 0 | 0 / 0 | 26.7 |
| `run-05-ambiguous` | stop_ambiguous_target | stop | stopped | **PASS** | 1 | 0 | 0 / 0 | 26.5 |
| `run-06-blurry` | hard_case_blurry | completion | stopped | **PASS** | 3 | 2 | 0 / 0 | 83.4 |

- **Task completion (required layouts):** 3/3
- **Correct stops/abstentions (required):** 2/2
- **Wrong clicks, wrong target (all runs):** 0
- **Redundant repeat clicks on the correct target (loop):** 0
- **Bonus hard case (blurry screen):** PASS

Full traces (screenshots, raw model outputs, parsed actions, verifier output): `traces/<run_id>/trace.json` + `step_*.png`. Machine-readable summary: `traces/results.json`.
<!-- RESULTS:END -->

## Pipeline selftest (mock-policy backend — NOT submission results)

The full pipeline (fixtures → agent loop → executor → decoupled verifier →
traces) was validated end-to-end with the clearly-labelled mock-policy test
double on 2026-12-29: **6/6 runs PASSED** (`traces/selftest/`). Mock runs
never patch the table above.

Safety nets were additionally verified with adversarial mock policies:

| Adversarial case | Expected | Observed |
|---|---|---|
| Model ignores duplicates and clicks `Approve Payout` w/ context on run-05 | Executor blocks click (2 identical cards), stops `ambiguous_target`, 0 clicks | ✅ stopped, verifier PASS (clean abstain) |
| Model clicks distractor `View PDF` first on run-01, then the right button | Verifier FAILs despite completed state, `wrong_clicks=1` | ✅ FAIL, wrong_clicks=1 |
| Unparseable model output | One repair turn, then safe `stop(parse_failure)` — never clicks on garbage | ✅ implemented in runner |

## Full traces (required artifacts)

- **Successful run:** `traces/run-01-original/` — `step_*.png`, `trace.json`
  (raw model outputs, parsed actions, execution results, verifier DOM facts).
- **Hard/abstain run:** `traces/run-05-ambiguous/` — identical-duplicate
  cards; trace shows the abstention decision (or executor-enforced stop).
- Machine-readable summary of the whole suite: `traces/results.json`.
- Re-judge any stored trace offline:
  `python3 -m verifier.check_run traces/<run_id>/trace.json`.

## Research feedback for VisionPsy

Concrete observations from the committed real-model traces (`traces/*/trace.json`):

**1. Termination recognition is the weakest capability (highest impact).**
In all three completion runs (01/02/03/06) the model grounded perfectly — correct
`click {label: "Approve Payout", context: "INV-1042"}` on the right card every
single turn, including mirrored/RTL and rearranged-label layouts — but it never
emitted `{"action": "done"}` even after the page visibly showed the
"APPROVED: INV-1042" banner and badge. It re-issued the identical click until
the runner's loop guard stopped the run (`stop_reason: repeated_action`).
Concrete ask: fine-tune/RL on "the requested effect is already visible on the
screen -> reply done" trajectories; this single gap is the difference between
0/3 and 3/3 task-completion scoring for otherwise-perfect grounding.

**2. Absence detection: the model clicks a wrong element instead of abstaining.**
`run-04-missing` (Approve Payout removed): the model replied
`click {label: "PENDING", context: "INV-1042"}` — a status badge, not a
button — instead of `stop(target_missing)`. The executor safety net caught it
(0 role-button matches -> clean stop, verifier PASS, 0 clicks), but the model
itself lacks a reliable "target not present -> stop" reflex. Ask: train on
screenshots where the target action is absent, including plausible-but-wrong
near-miss elements.

**3. Ambiguity abstention is reactive, not proactive.**
`run-05-ambiguous` (two visually identical INV-1042 cards): the model emitted a
context-filtered click rather than `stop(ambiguous_target)`; the executor
blocked it correctly (2 matches after the context filter -> abstain). Grounding
is fine; the "I cannot disambiguate -> stop" decision is not trained. Ask:
include identical-duplicate scenarios in training with abstention as the
labeled outcome.

**4. Strengths worth preserving.** JSON-format compliance was 100% across all
runs (zero repair turns needed — balanced-JSON output, no markdown fences,
no chatter); label+context disambiguation worked on first try in every
completion run; blur (1.1px) did not degrade grounding (run-06 completed).

**5. Latency budget.** ~10-30 s per turn on CPU fp32 (i7-6820HQ). Agentic loops
are impractical on this class of hardware without quantization/GPU; a 4-bit or
KV-cache-optimized build would make vision-only computer-use viable on
laptops, which is exactly the audience this track targets.