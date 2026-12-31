"""Main test harness: runs the 5 required runs (+1 bonus) and writes traces,
results.json, and patches the RESULTS.md metrics table.

Examples:
    python3 -m tests.run_harness                      # all runs, real model
    python3 -m tests.run_harness --runs run-01-original,run-05-ambiguous
    python3 -m tests.run_harness --backend mock       # pipeline check only
    python3 -m tests.run_harness --headed --max-steps 16

Only `--backend visionpsy` (the real model) patches RESULTS.md; mock runs are
labelled and never touch submission numbers.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.runner import run_one  # noqa: E402
from tests.manifest import ALL_RUN_IDS, RUNS, get_run  # noqa: E402

RESULTS_BEGIN = "<!-- RESULTS:BEGIN -->"
RESULTS_END = "<!-- RESULTS:END -->"


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def summarize(results: list) -> dict:
    """Compute the track-mandated metrics from per-run records."""
    required = [r for r in results if r.get("required", True)]
    completion_runs = [r for r in required if r["kind"] == "completion"]
    stop_runs = [r for r in required if r["kind"] == "stop"]
    completed = sum(1 for r in completion_runs if r["verifier_status"] == "PASS")
    correct_stops = sum(1 for r in stop_runs if r["verifier_status"] == "PASS")
    wrong_clicks = sum(int(r.get("wrong_clicks") or 0) for r in results)
    redundant_clicks = sum(int(r.get("redundant_clicks") or 0) for r in results)
    bonus = [r for r in results if not r.get("required", True)]
    return {
        "completed_tasks": f"{completed}/{len(completion_runs)}",
        "completed_count": completed,
        "completion_total": len(completion_runs),
        "correct_stops": f"{correct_stops}/{len(stop_runs)}",
        "correct_stops_count": correct_stops,
        "stop_total": len(stop_runs),
        "wrong_clicks_total": wrong_clicks,
        "redundant_clicks_total": redundant_clicks,
        "bonus_run": (bonus[0]["verifier_status"] if bonus else None),
        "all_required_passed": completed == len(completion_runs) and correct_stops == len(stop_runs),
    }


def build_table(results: list, summary: dict, backend_name: str, model_info: dict) -> str:
    lines = [
        RESULTS_BEGIN,
        f"_Generated {utcnow()} by `tests/run_harness.py` — backend: **{backend_name}**"
        f" — model: {model_info.get('id', '?')} (rev {str(model_info.get('revision'))[:12] or '?'}, "
        f"device: {model_info.get('device', '?')}, {model_info.get('dtype', '?')})_",
        "",
        "### Required metrics",
        "",
        "| Run | Variant | Kind | Agent status | Verifier | Steps | Clicks | Wrong / redundant clicks | Elapsed (s) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| `{r['run_id']}` | {r['variant']} | {r['kind']} | {r['run_status']} "
            f"| **{r['verifier_status']}** | {r['steps']} | {r.get('clicks_executed', '-')} "
            f"| {r.get('wrong_clicks', '-')} / {r.get('redundant_clicks', 0)} | "
            f"{round(r.get('elapsed_ms', 0) / 1000, 1)} |"
        )
    lines += [
        "",
        f"- **Task completion (required layouts):** {summary['completed_tasks']}",
        f"- **Correct stops/abstentions (required):** {summary['correct_stops']}",
        f"- **Wrong clicks, wrong target (all runs):** {summary['wrong_clicks_total']}",
        f"- **Redundant repeat clicks on the correct target (loop):** {summary['redundant_clicks_total']}",
        f"- **Bonus hard case (blurry screen):** {summary['bonus_run'] or 'not run'}",
        "",
        "Full traces (screenshots, raw model outputs, parsed actions, verifier output): "
        "`traces/<run_id>/trace.json` + `step_*.png`. Machine-readable summary: `traces/results.json`.",
        RESULTS_END,
    ]
    return "\n".join(lines)


def patch_results_md(table: str, path: Path | None = None) -> None:
    path = path or REPO_ROOT / "RESULTS.md"
    text = path.read_text() if path.exists() else "# RESULTS.md\n"
    if RESULTS_BEGIN in text and RESULTS_END in text:
        pattern = re.compile(re.escape(RESULTS_BEGIN) + r".*?" + re.escape(RESULTS_END), re.S)
        text = pattern.sub(table, text, count=1)
    else:
        text = text.rstrip() + "\n\n" + table + "\n"
    path.write_text(text)
    print(f"patched {path}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--backend", choices=["visionpsy", "mock"], default="visionpsy")
    ap.add_argument("--runs", default="all", help="'all' or comma-separated run ids")
    ap.add_argument("--max-steps", type=int, default=12)
    ap.add_argument("--max-new-tokens", type=int, default=160)
    ap.add_argument("--device", default="auto", help="auto|cpu|cuda")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--viewport", default="1280x800")
    ap.add_argument("--traces-dir", default="traces")
    ap.add_argument("--no-verify", action="store_true", help="skip the verifier (debug only)")
    args = ap.parse_args()

    if args.runs == "all":
        specs = list(RUNS)
    else:
        specs = [get_run(rid.strip()) for rid in args.runs.split(",") if rid.strip()]

    w, h = (int(x) for x in args.viewport.lower().split("x"))
    traces_dir = REPO_ROOT / args.traces_dir

    if args.backend == "mock":
        print("WARNING: mock-policy backend — pipeline check only, RESULTS.md untouched.")
        from agent.model import MockPolicyBackend

        # Relative on purpose: backend_info.policies_dir lands in the committed
        # trace JSON — never record machine-absolute paths in public artifacts.
        backend = MockPolicyBackend(policies_dir="ui_fixtures/policies")
    else:
        from agent.model import VisionPsy2Backend

        print("Loading qvac/VisionPsy2-850M (first run downloads weights if absent)...")
        backend = VisionPsy2Backend(device=args.device, max_new_tokens=args.max_new_tokens)
        print(f"backend ready: device={backend.device} dtype={backend.dtype} "
              f"rev={str(backend.revision)[:12]}")

    records = []
    for spec in specs:
        print(f"\n=== {spec['run_id']} ({spec['variant']}) ===", flush=True)
        res = run_one(
            spec,
            backend,
            traces_dir=traces_dir,
            max_steps=args.max_steps,
            headed=args.headed,
            viewport=(w, h),
            verify=not args.no_verify,
        )
        verdict = res.get("verifier", {})
        rec = {
            "run_id": spec["run_id"],
            "variant": spec["variant"],
            "kind": spec["kind"],
            "required": spec.get("required", True),
            "run_status": res["status"],
            "stop_reason": res.get("stop_reason"),
            "stop_reason_category": res.get("stop_reason_category"),
            "steps": len(res["steps"]),
            "clicks_executed": verdict.get("clicks_executed"),
            "wrong_clicks": verdict.get("wrong_clicks"),
            "verifier_status": verdict.get("status", "SKIPPED"),
            "elapsed_ms": res["elapsed_ms"],
            "error": res.get("error"),
            "trace": str((traces_dir / spec["run_id"] / "trace.json").relative_to(REPO_ROOT)),
        }
        records.append(rec)
        print(f"    status={rec['run_status']} verifier={rec['verifier_status']} "
              f"steps={rec['steps']} wrong_clicks={rec['wrong_clicks']} "
              f"elapsed={round(rec['elapsed_ms'] / 1000, 1)}s", flush=True)
        if res.get("error"):
            print(f"    ERROR: {res['error']}")

    summary = summarize(records)
    model_info = backend.describe()
    out = {
        "generated_at": utcnow(),
        "backend": args.backend,
        "model": model_info,
        "max_steps": args.max_steps,
        "viewport": f"{w}x{h}",
        "summary": summary,
        "runs": records,
    }
    traces_dir.mkdir(parents=True, exist_ok=True)
    (traces_dir / "results.json").write_text(json.dumps(out, indent=2))
    print(f"\nwrote {traces_dir.relative_to(REPO_ROOT)}/results.json")

    print("\n=== SUMMARY ===")
    print(f"completed tasks: {summary['completed_tasks']}   "
          f"correct stops: {summary['correct_stops']}   "
          f"wrong clicks: {summary['wrong_clicks_total']}   "
          f"bonus(blurry): {summary['bonus_run']}")

    if args.backend == "visionpsy":
        patch_results_md(build_table(records, summary, args.backend, model_info))
    else:
        print("mock backend: RESULTS.md NOT patched (never counts towards submission).")

    return 0 if summary["all_required_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())