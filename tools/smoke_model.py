"""Smoke test: load VisionPsy2-850M and run ONE real inference on a captured
selftest screenshot. Prints timing + raw output so we can sanity-check the
action format before the full harness run.

Run:  python3 tools/smoke_model.py [path/to/screenshot.png]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from PIL import Image  # noqa: E402

from agent.model import VisionPsy2Backend  # noqa: E402
from agent.parser import parse_action  # noqa: E402
from agent.prompts import build_task_prompt  # noqa: E402
from tests.manifest import TASK_GOAL  # noqa: E402

DEFAULT_SHOT = "traces/selftest/run-01-original/step_00.png"


def main() -> int:
    shot = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO_ROOT / DEFAULT_SHOT
    if not shot.exists():
        print(f"screenshot not found: {shot}")
        return 2

    t0 = time.time()
    backend = VisionPsy2Backend(device="auto", max_new_tokens=160)
    print(f"load: {time.time() - t0:.1f}s device={backend.device} dtype={backend.dtype} "
          f"rev={backend.revision}", flush=True)
    print(f"device_info: {backend.device_info}", flush=True)

    img = Image.open(shot).convert("RGB")
    prompt = build_task_prompt(TASK_GOAL)
    t0 = time.time()
    out = backend.infer(img, prompt)
    dt = time.time() - t0
    print(f"infer: {dt:.1f}s")
    print("--- raw output ---")
    print(out)
    print("--- parsed ---")
    print(parse_action(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())