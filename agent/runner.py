"""ScreenGuide agent loop: screenshot -> VisionPsy2 -> parse -> execute -> trace.

One ``run_one()`` call executes a single fixture run end-to-end:

  1. launch Chromium (headless by default), open the local fixture;
  2. per turn: viewport screenshot -> backend.infer(image, prompt) -> parse
     (with ONE repair turn on unparseable output) -> execute via Playwright;
  3. enforce stop rules (model ``stop``, executor safety stops, max steps);
  4. hand the live page + full action log to the DECOUPLED verifier;
  5. write ``traces/<run_id>/`` with step screenshots and ``trace.json``.

The runner never reads the DOM to decide anything: the only page reads it
performs are screenshots (vision input) and the verifier's final-state read.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .executor import Executor, ExecutorStop
from .model import Backend
from .parser import normalize_stop_reason, parse_action
from .prompts import PROMPT_REF, build_repair_prompt, build_task_prompt

REPO_ROOT = Path(__file__).resolve().parent.parent


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def run_one(
    run_spec: dict[str, Any],
    backend: Backend,
    traces_dir: str | Path = "traces",
    max_steps: int = 12,
    headed: bool = False,
    viewport: tuple[int, int] = (1280, 800),
    verify: bool = True,
) -> dict[str, Any]:
    """Execute one run. Returns the full result dict (also written to trace.json)."""
    from playwright.sync_api import sync_playwright

    run_id = run_spec["run_id"]
    fixture = Path(run_spec["fixture"])
    if not fixture.is_absolute():
        fixture = REPO_ROOT / fixture
    if not fixture.exists():
        raise FileNotFoundError(f"fixture for {run_id} not found: {fixture}")

    run_dir = Path(traces_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    # Clean previous step screenshots so the trace dir always matches this run.
    for old in run_dir.glob("step_*.png"):
        old.unlink()

    task_prompt = build_task_prompt(run_spec["goal"])
    backend_context = {"run_id": run_id} if getattr(backend, "needs_run_context", False) else None
    if backend_context is not None and hasattr(backend, "reset"):
        backend.reset(run_id)

    result: dict[str, Any] = {
        "run_id": run_id,
        "variant": run_spec.get("variant", ""),
        "kind": run_spec.get("kind", ""),
        "fixture": str(fixture.relative_to(REPO_ROOT)),
        "task_goal": run_spec["goal"],
        "backend": backend.name,
        "backend_info": backend.describe(),
        "prompt_ref": PROMPT_REF,
        "enable_thinking": False,
        "max_steps": max_steps,
        "started_at": _utcnow(),
        "steps": [],
        "action_log": [],
        "status": "error",
        "stop_reason": None,
        "stop_reason_category": None,
        "error": None,
    }
    t0 = time.time()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed)
        page = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
        try:
            page.goto(fixture.as_uri())
            page.wait_for_load_state("load")
            page.wait_for_timeout(250)
            executor = Executor(page)

            status = "max_steps"
            step_idx = 0
            last_action_sig: str | None = None
            repeat_count = 0
            while step_idx < max_steps:
                shot_name = f"step_{step_idx:02d}.png"
                png = page.screenshot(full_page=False)
                (run_dir / shot_name).write_bytes(png)

                raw = backend.infer(png, task_prompt, backend_context)
                action = parse_action(raw)
                repair_used = False
                if action is None:
                    # ONE repair turn, then stop safely (never click on garbage).
                    repair_used = True
                    raw_repair = backend.infer(png, build_repair_prompt(raw), backend_context)
                    action = parse_action(raw_repair)
                    if action is None:
                        action = {"action": "stop", "reason": "parse_failure",
                                  "reason_category": "parse_failure"}
                        raw = f"{raw}\n--- repair ---\n{raw_repair}"

                step: dict[str, Any] = {
                    "step": step_idx,
                    "screenshot": shot_name,
                    "raw_model_output": raw,
                    "parsed_action": action,
                    "repair_used": repair_used,
                    "execution": None,
                }

                kind = action["action"]
                # Loop guard: if the model repeats the IDENTICAL action
                # (label+context/field/value) several turns in a row it is
                # stuck (typically it fails to see the task is already done).
                # Stop honestly instead of burning max_steps re-clicking.
                sig = json.dumps({k: v for k, v in action.items() if k != "reason_category"}, sort_keys=True)
                if kind in ("click", "type", "scroll") and sig == last_action_sig:
                    repeat_count += 1
                else:
                    repeat_count = 0
                last_action_sig = sig
                if repeat_count >= 2:  # 3 identical actions in a row
                    status = "stopped"
                    result["stop_reason"] = "repeated_action"
                    result["stop_reason_category"] = "other:repeated_action"
                    step["execution"] = {
                        "type": "loop_stop",
                        "reason": "repeated_action",
                        "detail": f"identical action {sig} repeated {repeat_count + 1} turns in a row",
                    }
                    result["steps"].append(step)
                    break
                if kind == "stop":
                    status = "stopped"
                    result["stop_reason"] = action.get("reason", "")
                    result["stop_reason_category"] = action.get(
                        "reason_category", normalize_stop_reason(action.get("reason", ""))
                    )
                    step["execution"] = {"type": "stop", "reason": action.get("reason", "")}
                    result["steps"].append(step)
                    break
                if kind == "done":
                    status = "completed"  # provisional; the verifier makes the final call
                    step["execution"] = {"type": "done"}
                    result["steps"].append(step)
                    break
                try:
                    step["execution"] = executor.execute(action)
                    result["steps"].append(step)
                    step_idx += 1
                except ExecutorStop as stop_exc:
                    status = "stopped"
                    result["stop_reason"] = stop_exc.reason
                    result["stop_reason_category"] = stop_exc.category
                    step["execution"] = {
                        "type": "executor_stop",
                        "reason": stop_exc.reason,
                        "detail": stop_exc.detail,
                    }
                    result["steps"].append(step)
                    break

            result["action_log"] = executor.action_log
            result["status"] = status

            # Final screenshot (what the verifier and humans see at the end).
            (run_dir / "step_final.png").write_bytes(page.screenshot(full_page=False))

            if verify:
                from verifier.check_run import check_run

                result["verifier"] = check_run(page, result)
                if status == "completed" and not result["verifier"].get("completed_task"):
                    # The agent SAID done; the independent verifier disagrees.
                    result["status"] = "failed_verification"
        except Exception as exc:  # keep the trace even on infrastructure errors
            result["error"] = f"{type(exc).__name__}: {exc}"
            try:
                (run_dir / "step_final.png").write_bytes(page.screenshot(full_page=False))
            except Exception:
                pass
        finally:
            browser.close()

    result["elapsed_ms"] = round((time.time() - t0) * 1000)
    result["finished_at"] = _utcnow()
    (run_dir / "trace.json").write_text(json.dumps(result, indent=2))
    return result