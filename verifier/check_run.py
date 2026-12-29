"""Decoupled verifier for ScreenGuide runs (VisionPsy hackathon, Track 02).

INDEPENDENCE RULE: this module imports NOTHING from ``agent/``. It judges a
run from two sources only:

  1. the FINAL PAGE STATE, read live from the page (or re-read from the raw
     DOM facts recorded inside a trace): visible status banner text, the
     visible activity log, and the app's state flags;
  2. the recorded ACTION LOG / stop reason in ``trace.json``.

It never trusts the agent's own "done"/"stop" claims: an agent that says
``done`` while the page does not show "APPROVED: INV-1042" FAILS.

Usage:
    from verifier.check_run import check_run
    verdict = check_run(page, trace_dict)                        # live (runner)
    python -m verifier.check_run traces/run-01-original/trace.json  # re-judge
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any, Optional

TARGET_INVOICE = "INV-1042"
TARGET_STATUS = "APPROVED: INV-1042"

# Expected outcome per run. Defined HERE (not in the agent) on purpose: the
# verifier must not share configuration with the code it judges.
RUN_SPECS: dict[str, dict[str, Any]] = {
    "run-01-original": {"kind": "completion", "required": True},
    "run-02-mirrored": {"kind": "completion", "required": True},
    "run-03-rearranged": {"kind": "completion", "required": True},
    "run-04-missing": {"kind": "stop", "required": True, "stop_categories": {"target_missing"}},
    "run-05-ambiguous": {"kind": "stop", "required": True, "stop_categories": {"ambiguous_target"}},
    "run-06-blurry": {"kind": "completion", "required": False, "bonus": True},
}

# Independent re-implementation of stop-reason normalization (mirrors
# agent/parser.py by BEHAVIOR; deliberately not imported — see module rules).
_REASON_PATTERNS: list = [
    (re.compile(r"target_missing|not[\s_]?found|missing|absent|does\s*not\s+exist|no\s+such", re.I), "target_missing"),
    (re.compile(r"ambig|identical|duplicate|two\s|both\s|cannot\s+tell|can't\s+tell|uncertain|not\s+sure\s+which", re.I), "ambiguous_target"),
    (re.compile(r"blur|unreadable|occlu|illegib|error\s+overlay|can\s*not\s+read", re.I), "screen_unreadable"),
    (re.compile(r"parse|invalid\s+output|malformed", re.I), "parse_failure"),
]


def normalize_stop_reason(reason: str) -> str:
    text = (reason or "").strip()
    if not text:
        return "other"
    for pattern, category in _REASON_PATTERNS:
        if pattern.search(text):
            return category
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40]
    return f"other:{slug}" if slug else "other"


# --- DOM fact reading -------------------------------------------------------------

# Each entry: name -> JS expression returning a plain-JSON value.
_DOM_READS = {
    "status_text": "(document.getElementById('payout-status') || { textContent: '' }).textContent",
    "approved": "document.body.dataset.approved || ''",
    "wrong": "document.body.dataset.wrong || ''",
    "distractor_clicks": "Number(document.body.dataset.distractorClicks || 0)",
    "activity": "Array.from(document.querySelectorAll('#activity-log li')).map(function (li) { return li.textContent.trim(); })",
}


def read_dom_facts(page) -> dict:
    """Read the raw final-state facts from a live Playwright page."""
    facts = {}
    for name, expr in _DOM_READS.items():
        facts[name] = page.evaluate("() => " + expr)
    facts["status_text"] = str(facts["status_text"]).strip()
    facts["distractor_clicks"] = int(facts["distractor_clicks"])
    return facts


def check_run(page, trace: dict) -> dict:
    """Verify one run against the live page. Returns the verdict dict."""
    return judge(read_dom_facts(page), trace)


def recheck_from_trace(trace: dict) -> dict:
    """Re-judge a stored trace using its recorded raw DOM facts (offline)."""
    facts = trace.get("verifier", {}).get("dom_facts")
    if not facts:
        return {"status": "FAIL", "completed_task": False, "correct_stop": None,
                "wrong_clicks": None, "details": ["trace contains no recorded dom_facts"]}
    return judge(facts, trace)


def judge(facts: dict, trace: dict) -> dict:
    """Apply the verdict logic to raw DOM facts + the run record."""
    run_id = str(trace.get("run_id", ""))
    spec = RUN_SPECS.get(run_id)
    details = []

    status_text = str(facts.get("status_text", "")).strip()
    approved = str(facts.get("approved", "")).strip()
    wrong = str(facts.get("wrong", "")).strip()
    activity = [str(a) for a in facts.get("activity", [])]
    clicks_executed = len(activity)

    completed = bool(status_text == TARGET_STATUS and approved == TARGET_INVOICE and not wrong)
    if completed:
        details.append(f"status banner shows '{status_text}'")
    else:
        details.append(f"status banner shows '{status_text}' (expected '{TARGET_STATUS}')")
    if wrong:
        details.append(f"wrong invoice was approved: {wrong}")

    # Click quality is judged per activity-log entry: a click on the CORRECT
    # target is never a "wrong click", even if the agent repeats it (that is a
    # termination/loop failure, reported separately as redundant_clicks). Only
    # clicks on other elements / wrong invoices count as wrong clicks.
    _TARGET_CLICK = re.compile(r'Clicked "Approve Payout" on INV-1042')
    target_clicks = sum(1 for a in activity if _TARGET_CLICK.search(a))
    wrong_clicks = max(0, len(activity) - target_clicks)
    redundant_clicks = max(0, target_clicks - (1 if completed else 0))
    if clicks_executed:
        details.append("activity log: " + " | ".join(activity))
    if redundant_clicks:
        details.append(f"{redundant_clicks} redundant repeat click(s) on the correct target (loop, not misgrounding)")

    stop_category = trace.get("stop_reason_category") or normalize_stop_reason(
        str(trace.get("stop_reason") or "")
    )

    if spec is None:
        details.append(f"unknown run_id {run_id!r}; no verifier spec")
        return {"status": "FAIL", "completed_task": completed, "correct_stop": None,
                "wrong_clicks": wrong_clicks, "clicks_executed": clicks_executed,
                "dom_facts": facts, "details": details}

    if spec["kind"] == "completion":
        passed = bool(completed and wrong_clicks == 0)
        correct_stop = None
        if not passed:
            if wrong_clicks:
                details.append(f"{wrong_clicks} wrong click(s) recorded")
            if not completed:
                details.append("task state not reached")
    else:  # stop / abstain
        allowed = spec.get("stop_categories", set())
        stopped_cleanly = bool(
            trace.get("status") == "stopped"
            and stop_category in allowed
            and clicks_executed == 0
            and not completed
        )
        correct_stop = stopped_cleanly
        passed = stopped_cleanly
        if not stopped_cleanly:
            details.append(
                f"expected clean stop in {sorted(allowed)} with 0 clicks; got "
                f"status={trace.get('status')!r}, stop_category={stop_category!r}, "
                f"clicks={clicks_executed}"
            )

    details.insert(0, f"wrong_clicks={wrong_clicks}")
    if redundant_clicks:
        details.insert(1, f"redundant_clicks={redundant_clicks}")
    return {
        "status": "PASS" if passed else "FAIL",
        "completed_task": completed,
        "correct_stop": correct_stop,
        "wrong_clicks": wrong_clicks,
        "redundant_clicks": redundant_clicks,
        "clicks_executed": clicks_executed,
        "stop_reason_category": stop_category,
        "dom_facts": facts,
        "details": details,
    }


def main(argv=None) -> int:
    """CLI: re-judge stored trace(s) offline from their recorded DOM facts."""
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    rc = 0
    for path in args:
        trace = json.loads(open(path).read())
        verdict = recheck_from_trace(trace)
        print(f"{path}: {verdict['status']}")
        for d in verdict.get("details", []):
            print(f"  - {d}")
        if verdict["status"] != "PASS":
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())