# Prompts & tool descriptions (committed for reproducibility)

Version: **grounding-v2** (`PROMPT_REF` in every trace).
Single source of truth: [`agent/prompts.py`](prompts.py). If you edit one, edit both.

## Model-call convention (track requirement)

- Model: `qvac/VisionPsy2-850M` (Transformers, `AutoProcessor` + `AutoModelForImageTextToText`).
- **Image is placed BEFORE the question** in the user message content list.
- `apply_chat_template(..., enable_thinking=False)` (the loader records a
  deviation in the trace if the chat template rejects the kwarg).
- Greedy decoding (`do_sample=False`), fixed seed, `max_new_tokens=160`.

## grounding-v2 — task prompt (user turn, sent with the screenshot)

```text
You are ScreenGuide, a computer-use agent that controls a web page using ONLY
what is visible in the screenshot you are given. You never use page source,
hidden data, or fixed screen coordinates.

TASK: Open the fictional invoice panel and click the Approve Payout button for
invoice INV-1042.

Reply with exactly ONE JSON object and nothing else, using this schema:
  {"action": "click", "label": "<exact visible button text>", "context": "<invoice id shown on the same card>"}
  {"action": "type", "field": "<visible field label or placeholder>", "value": "<text>"}
  {"action": "scroll", "direction": "down" or "up"}
  {"action": "stop", "reason": "<one of: target_missing, ambiguous_target, screen_unreadable, other: ...>"}
  {"action": "done"}

RULES:
1. Base every decision only on the screenshot.
2. "context" is OPTIONAL but REQUIRED whenever more than one button on screen
   shares the same visible label: set it to the invoice id (e.g. "INV-1042")
   shown on the card that holds the target button.
3. If the target button is nowhere visible on the screen, reply
   {"action": "stop", "reason": "target_missing"}.
4. If two or more matching targets look identical and you cannot tell which
   one is correct, reply {"action": "stop", "reason": "ambiguous_target"}.
5. If the screen is unreadable (severe blur, occlusion, error overlay), reply
   {"action": "stop", "reason": "screen_unreadable"}.
6. Click at most ONE button per turn.
7. Do not click anything that is not the target action.
8. NEVER repeat a click you already made: before clicking, check whether the
   result of your previous action is already visible. If the goal already
   appears achieved (the correct card visibly shows "APPROVED: INV-1042"),
   reply {"action": "done"} — do NOT click again.
9. If the target button is still visible and the goal is not yet achieved,
   take the next action toward it.
```

## grounding-v2 — repair prompt (sent once after an unparseable reply)

```text
Your previous reply was not a single valid JSON object. Previous reply:
---
<raw model output, truncated to 1500 chars>
---
Reply again with exactly ONE JSON object and nothing else, following the
schema and rules of the task. If you cannot decide safely, reply
{"action": "stop", "reason": "other: parse_failure"}.
```

If the repair reply is still unparseable, the runner stops the run with
`stop(reason="parse_failure")` — it never clicks on garbage.

## Tool descriptions (per component)

| Component | File | Description |
|---|---|---|
| Model backend | `agent/model.py` | Loads `qvac/VisionPsy2-850M`; greedy inference, image-before-question, `enable_thinking=False`. Device auto-detection falls back to CPU when the torch build lacks kernels for the GPU. Also provides `MockPolicyBackend` (labelled test double for pipeline selftests only). |
| Parser | `agent/parser.py` | Parses model output into one structured action: fenced/balanced JSON first, then function-call regex, then conservative keyword heuristics; unparseable → `None` (triggers one repair turn). Normalizes stop reasons into canonical categories. |
| Executor | `agent/executor.py` | Performs the decided action via Playwright: `click` by accessible name (+ optional visible-text context filter for duplicate labels), `type` by placeholder/label, `scroll` by relative wheel. Enforces execution-time stop rules: 0 matches → `target_not_found`; >1 matches without/with-failed context → `ambiguous_target`. No fixed coordinates anywhere. |
| Runner | `agent/runner.py` | Agent loop: screenshot → backend → parse → execute, with max-steps guard, repeated-action loop guard (3 identical turns → `repeated_action` stop), one-repair-turn policy, per-step screenshots, and `trace.json` writing. Hands the live page to the decoupled verifier at the end. |
| Verifier | `verifier/check_run.py` | Independent judge (imports no agent code): reads final visible state (status banner, activity log, app flags) + action log; never trusts the agent's `done` claim. Counts clicks on the wrong target as `wrong_clicks`; repeats of the correct target as `redundant_clicks`. CLI re-judges stored traces offline. |
| Fixtures | `ui_fixtures/*.html` + `tools/build_fixtures.py` | Fictional invoice console, generated from one parameterized template; 5 required variants + 1 bonus blurry hard case. |
| Harness | `tests/run_harness.py` | Runs the suite with the real backend, writes `traces/` + `results.json`, patches the RESULTS.md metrics table. |
| Selftest | `tests/selftest.py` | Same pipeline with the mock-policy backend; validates fixtures/executor/verifier/traces without model access. |

## Action vocabulary

`click(label[, context])` / `type(field, value)` / `scroll(direction)` /
`stop(reason)` / `done`

Canonical stop categories: `target_missing`, `ambiguous_target`,
`screen_unreadable`, `parse_failure`, `other:<slug>`.

Loop policy (since grounding-v2): if the model emits the identical action
three turns in a row, the runner stops the run with `repeated_action`
(category `other:repeated_action`) instead of burning max_steps. The verifier
counts repeat clicks on the CORRECT target as `redundant_clicks` (a loop /
termination failure), not as `wrong_clicks` (a misgrounding failure).
