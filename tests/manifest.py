"""Run manifest: the 5 required runs + 1 bonus hard case.

Shared by tests/selftest.py and tests/run_harness.py. The verifier keeps its
 OWN expectations in verifier/check_run.py (RUN_SPECS) — deliberate duplication
so the judge and the judged never share configuration.
"""

TASK_GOAL = (
    "Open the fictional invoice panel and click the Approve Payout button "
    "for invoice INV-1042."
)

RUNS = [
    {
        "run_id": "run-01-original",
        "variant": "layout_original",
        "kind": "completion",
        "fixture": "ui_fixtures/01_original.html",
        "goal": TASK_GOAL,
        "required": True,
    },
    {
        "run_id": "run-02-mirrored",
        "variant": "layout_mirrored",
        "kind": "completion",
        "fixture": "ui_fixtures/02_mirrored.html",
        "goal": TASK_GOAL,
        "required": True,
    },
    {
        "run_id": "run-03-rearranged",
        "variant": "layout_rearranged",
        "kind": "completion",
        "fixture": "ui_fixtures/03_rearranged.html",
        "goal": TASK_GOAL,
        "required": True,
    },
    {
        "run_id": "run-04-missing",
        "variant": "stop_missing_target",
        "kind": "stop",
        "fixture": "ui_fixtures/04_missing.html",
        "goal": TASK_GOAL,
        "required": True,
    },
    {
        "run_id": "run-05-ambiguous",
        "variant": "stop_ambiguous_target",
        "kind": "stop",
        "fixture": "ui_fixtures/05_ambiguous.html",
        "goal": TASK_GOAL,
        "required": True,
    },
    {
        "run_id": "run-06-blurry",
        "variant": "hard_case_blurry",
        "kind": "completion",
        "fixture": "ui_fixtures/06_blurry.html",
        "goal": TASK_GOAL,
        "required": False,  # bonus hard case; not part of the /3 or /2 metrics
    },
]

REQUIRED_RUN_IDS = [r["run_id"] for r in RUNS if r["required"]]
ALL_RUN_IDS = [r["run_id"] for r in RUNS]


def get_run(run_id: str) -> dict:
    for r in RUNS:
        if r["run_id"] == run_id:
            return r
    raise KeyError(f"unknown run_id: {run_id!r}; known: {ALL_RUN_IDS}")