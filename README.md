# ScreenGuide — vision-grounded computer-use agent

**VisionPsy Hackathon · Track 02 (Computer use)** · Model: `qvac/VisionPsy2-850M`
**Deadline: 2027-01-17 18:00 UTC**

ScreenGuide reads a screenshot of a target web app and completes a multi-step
task by asking the VLM "what's on screen and what's the next action?" every
turn. It uses **no fixed coordinates, no DOM selectors for grounding, no
hidden page data, no live accounts, and no real transactions** — only
fictional fixtures. It also **stops before clicking** when the target is
missing or when two targets look identical.

**Live site (GitHub Pages):** <https://jooweb3.github.io/qvac-screen-tracer/> —
demo video, auto-generated results table, trace gallery and the six live UI
fixtures. Served from the committed [`docs/`](docs/) folder by
[`.github/workflows/pages.yml`](.github/workflows/pages.yml) on every push to
`main`; rebuild locally with `python3 -m tools.build_pages` (one-time: repo
Settings → Pages → Source: **GitHub Actions**).

## How it works

```
┌────────────────────────── one turn ──────────────────────────┐
│ page.screenshot() ──► VisionPsy2-850M (image BEFORE question,│
│                        enable_thinking=False, greedy)        │
│        ──► parser (JSON → action, 1 repair turn, else stop)  │
│        ──► executor (Playwright, locate by accessible name / │
│            visible text — never coordinates; unique-match    │
│            safety rules)                                     │
│        ──► trace step (screenshot + raw output + parsed +    │
│            execution)                                        │
└──────────────────────────────────────────────────────────────┘
at the end: verifier/check_run.py (imports NO agent code) judges the
final visible state independently — the agent's "done" claim is never trusted.
```

**Safety boundary.** Grounding = vision only. The DOM is touched in exactly
two places: (1) the executor resolves an *already-decided* target by
accessible name / visible text and lets Playwright compute the click point;
(2) the verifier reads the final visible state. Neither influences *what*
the agent decides to do.

## Repository layout

```
visionpsy-screen/
├── README.md                  ← this file (setup, run, device, model, prompts)
├── RESULTS.md                 ← metrics table (auto-patched) + traces + feedback
├── agent/
│   ├── prompts.py             ← exact prompts (single source of truth)
│   ├── prompts.md             ← prompts + tool descriptions (committed docs)
│   ├── model.py               ← VisionPsy2 backend + labelled mock test double
│   ├── parser.py              ← robust action parsing + stop-reason normalization
│   ├── executor.py            ← Playwright execution, no coordinates, stop rules
│   └── runner.py              ← agent loop + trace writer
├── verifier/
│   └── check_run.py           ← DECOUPLED verifier (no agent imports) + CLI
├── ui_fixtures/               ← fictional invoice console (generated, committed)
│   ├── 01_original.html … 06_blurry.html
│   └── policies/              ← mock-policy scripts (selftest ONLY)
├── tools/
│   ├── build_fixtures.py      ← regenerates fixtures + policies (single source)
│   ├── build_pages.py         ← rebuilds the docs/ Pages site from committed artifacts
│   ├── build_demo_video.py    ← generates the demo video (needs VISIONPSY_DOCS_DIR)
│   ├── build_logo.py          ← generates logo.png (needs VISIONPSY_DOCS_DIR)
│   └── smoke_model.py         ← loads model, runs one real inference
├── tests/
│   ├── manifest.py            ← run definitions (5 required + 1 bonus)
│   ├── selftest.py            ← pipeline validation w/ mock backend (no model)
│   ├── run_harness.py         ← real harness → traces/ + results.json + RESULTS.md
│   └── test_parser.py         ← parser unit tests (stdlib unittest)
├── docs/                      ← GitHub Pages site (index.html + fixture/trace/media copies)
├── .github/workflows/
│   ├── ci.yml                 ← parser tests + selftest + site build check
│   └── pages.yml              ← deploys docs/ to GitHub Pages (push to main)
└── traces/                    ← committed artifacts: screenshots + trace.json
```

## Setup

Requirements: Python 3.10+, ~4 GB free RAM (CPU inference) or a CUDA GPU
whose compute capability your torch build supports (the loader auto-detects
and falls back to CPU otherwise — see *Device* below).

```bash
python3 -m venv --system-site-packages .venv   # or a plain venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## Run

```bash
# 0) parser unit tests (no browser, no model)
python3 -m unittest tests.test_parser -v

# 1) pipeline selftest: full loop on all 6 fixtures with the clearly-labelled
#    mock-policy backend; asserts the decoupled verifier PASSES every run.
#    Writes traces/selftest/ — NEVER touches RESULTS.md.
python3 -m tests.selftest

# 2) single run with the real model
python3 -m tests.run_harness --runs run-01-original

# 3) full required suite (+ bonus blurry hard case) with the real model;
#    patches the RESULTS.md metrics table and writes traces/results.json
python3 -m tests.run_harness

# 4) re-judge stored traces offline (verifier CLI, no browser needed)
python3 -m verifier.check_run traces/run-01-original/trace.json

# 5) rebuild the GitHub Pages site under docs/ from committed artifacts
python3 -m tools.build_pages

# regenerate fixtures/policies after editing tools/build_fixtures.py
python3 tools/build_fixtures.py
```

Useful flags: `--headed` (watch the browser), `--max-steps N`,
`--device auto|cpu|cuda`, `--max-new-tokens N`, `--viewport 1280x800`.

## Model & call convention

- Model: `qvac/VisionPsy2-850M` (Transformers `AutoProcessor` +
  `AutoModelForImageTextToText`; Qwen3.5-0.8B-based VLM), Apache-2.0.
- **Image is placed BEFORE the question** in the user message.
- `apply_chat_template(..., enable_thinking=False)`.
- Greedy decoding (`do_sample=False`), fixed seed (1234), `max_new_tokens=160`.
- Exact prompts: [`agent/prompts.md`](agent/prompts.md) (version `grounding-v2`,
  referenced by `prompt_ref` in every trace step).

## Device (test machine, measured)

| Component | Value |
|---|---|
| OS | Ubuntu 24.04.5 LTS |
| CPU | Intel Core i7-6820HQ @ 2.70GHz (8 cores) |
| RAM | 15 GiB |
| GPU | NVIDIA Quadro P3000 6GB (Pascal, sm_61) — **not usable**: installed torch 2.14.1+cu130 ships kernels for sm_75+ only, so the loader auto-falls back to CPU (fp32) |
| Python | 3.12.3 |
| torch / torchvision | 2.14.1+cu130 / 0.29.2+cu132 (CPU inference) |
| transformers | 5.24.1 |
| playwright / chromium | 1.66.1 / headless shell |
| Model revision | `f394118eec4441c9a3f3e282402778f550ca8241` |

## Per-tool description

| Tool | Role |
|---|---|
| `agent/model.py` | Loads the VLM; deterministic greedy inference (image-before-question, `enable_thinking=False`); device auto-detection with CPU fallback; also `MockPolicyBackend` (labelled test double for selftests only) |
| `agent/parser.py` | Model output → one structured action (fenced/balanced JSON → function-call regex → conservative keywords → `None`); stop-reason normalization |
| `agent/executor.py` | Performs decided actions via Playwright by accessible name / visible text; enforces unique-match stop rules; zero hardcoded coordinates |
| `agent/runner.py` | Screenshot→model→parse→execute loop; max-steps guard; repeated-action loop guard (3 identical turns → `repeated_action` stop); one repair turn then safe stop; writes `traces/<run_id>/` |
| `verifier/check_run.py` | Independent judge: reads final visible state + action log; never trusts the agent's claims; offline re-judge CLI |
| `tests/run_harness.py` | Real-model suite runner; writes `traces/results.json`; patches RESULTS.md between markers |
| `tests/selftest.py` | Same pipeline with mock policies; proves fixtures/executor/verifier/traces without model access |
| `tools/build_fixtures.py` | Single source of truth for the 6 fixtures + 6 policies |

## Reproducibility notes

- Fixtures are static local HTML (no network, no accounts, fictional data);
  they open via `file://` in headless Chromium.
- All runs are deterministic given the same weights/seed: greedy decoding,
  fixed viewport, fixed max-steps, generated fixtures.
- Every trace records: per-step screenshot path, raw model output, parsed
  action, execution result, the verifier's raw DOM facts and verdict.
- Mock-backend runs are stamped `"backend": "mock-policy"` and never patch
  RESULTS.md — submission numbers always come from `--backend visionpsy`.