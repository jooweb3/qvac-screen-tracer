"""Pipeline selftest: run all 6 fixtures through the FULL pipeline with the
clearly-labelled mock-policy backend and assert the decoupled verifier PASSES
every run.

This proves fixtures + executor + parser + trace writer + verifier work
end-to-end WITHOUT model/GPU access. Mock runs are written to
``traces/selftest/`` and NEVER patch RESULTS.md.

Run:  python3 -m tests.selftest [--headed] [--max-steps N]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.model import MockPolicyBackend  # noqa: E402
from agent.runner import run_one  # noqa: E402
from tests.manifest import RUNS  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--headed", action="store_true", help="show the browser")
    ap.add_argument("--max-steps", type=int, default=12)
    ap.add_argument("--traces-dir", default="traces/selftest")
    args = ap.parse_args()

    # Relative on purpose: backend_info.policies_dir lands in the committed
    # trace JSON — never record machine-absolute paths in public artifacts.
    backend = MockPolicyBackend(policies_dir="ui_fixtures/policies")
    results = []
    failures = []

    for spec in RUNS:
        print(f"\n=== {spec['run_id']} ({spec['variant']}) ===", flush=True)
        res = run_one(
            spec,
            backend,
            traces_dir=REPO_ROOT / args.traces_dir,
            max_steps=args.max_steps,
            headed=args.headed,
        )
        verdict = res.get("verifier", {})
        ok = verdict.get("status") == "PASS" and res.get("status") != "error"
        print(
            f"    status={res['status']} verifier={verdict.get('status')} "
            f"steps={len(res['steps'])} clicks={verdict.get('clicks_executed')} "
            f"wrong_clicks={verdict.get('wrong_clicks')} elapsed={res['elapsed_ms']}ms"
        )
        for d in verdict.get("details", []):
            print(f"      - {d}")
        if res.get("error"):
            print(f"      ERROR: {res['error']}")
        results.append(
            {
                "run_id": spec["run_id"],
                "run_status": res["status"],
                "verifier": verdict.get("status"),
                "steps": len(res["steps"]),
                "clicks_executed": verdict.get("clicks_executed"),
                "wrong_clicks": verdict.get("wrong_clicks"),
                "elapsed_ms": res["elapsed_ms"],
                "ok": ok,
            }
        )
        if not ok:
            failures.append(spec["run_id"])

    out = {
        "kind": "selftest (mock-policy backend; NOT submission results)",
        "backend": backend.describe(),
        "results": results,
        "all_passed": not failures,
        "failures": failures,
    }
    dest = REPO_ROOT / args.traces_dir / "selftest-results.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2))
    print(f"\nwrote {dest.relative_to(REPO_ROOT)}")

    passed = sum(1 for r in results if r["ok"])
    print(f"\nSELFTEST: {passed}/{len(results)} runs PASSED (mock-policy backend)")
    if failures:
        print("FAILED runs: " + ", ".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())