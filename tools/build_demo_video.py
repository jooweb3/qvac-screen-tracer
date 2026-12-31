"""Build the <=2 min demo video from committed trace artifacts.

Pipeline: per-line still image (trace screenshot or PIL text card) +
gTTS narration (pitch-shifted toward a male voice) -> per-line mp4 ->
ffmpeg concat -> burn small-font ASS subtitles -> $VISIONPSY_DOCS_DIR/demo_video/demo.mp4.

Run:  VISIONPSY_DOCS_DIR=/path/to/private-docs .venv/bin/python -m tools.build_demo_video
Deps: ffmpeg on PATH, gTTS + Pillow.
Output lives OUTSIDE the public repo; tools/build_pages.py then copies it into
docs/media/ so GitHub Pages serves it as a public, login-free link.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from gtts import gTTS
from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parent.parent
TRACES = REPO / "traces"
_docs = os.environ.get("VISIONPSY_DOCS_DIR", "")
if not _docs:
    raise SystemExit(
        "Set VISIONPSY_DOCS_DIR to your non-public docs folder, e.g.\n"
        "  VISIONPSY_DOCS_DIR=../my-private-docs .venv/bin/python -m tools.build_demo_video"
    )
OUT_DIR = Path(_docs).expanduser() / "demo_video"
W, H = 1280, 720
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
F_TITLE = str(FONT_DIR / "DejaVuSans-Bold.ttf")
F_BODY = str(FONT_DIR / "DejaVuSans.ttf")
F_MONO = str(FONT_DIR / "DejaVuSansMono.ttf")

BG = (15, 23, 42)
FG = (241, 245, 249)
ACCENT = (96, 165, 250)
GREEN = (74, 222, 128)
AMBER = (251, 191, 36)


def img_path(img: Image.Image, name: str) -> Path:
    p = Path(tempfile.gettempdir()) / "screenguide_video" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    img.save(p)
    return p


def card(title: str, lines: list) -> Path:
    """Render a 1280x720 text card; lines = [(text, color), ...]."""
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((64, 56), title, font=ImageFont.truetype(F_TITLE, 52), fill=ACCENT)
    y = 170
    for text, color in lines:
        d.text((64, y), text, font=ImageFont.truetype(F_BODY, 30), fill=color)
        y += 52
    return img_path(img, f"card_{abs(hash(title)) % 10**8}.png")


def fit_screenshot(src: Path) -> Path:
    img = Image.open(src).convert("RGB")
    img.thumbnail((W, H))
    canvas = Image.new("RGB", (W, H), BG)
    canvas.paste(img, ((W - img.width) // 2, (H - img.height) // 2))
    return img_path(canvas, f"shot_{src.parent.name}_{src.stem}.png")


def json_card(raw: str, note: str) -> Path:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((64, 56), note, font=ImageFont.truetype(F_TITLE, 40), fill=ACCENT)
    y = 160
    for line in raw.splitlines():
        d.text((64, y), line, font=ImageFont.truetype(F_MONO, 30), fill=GREEN)
        y += 44
    return img_path(img, "json_card.png")


def trace_step(run: str, idx: int) -> Path:
    t = json.loads((TRACES / run / "trace.json").read_text())
    step = t["steps"][idx]
    return fit_screenshot(TRACES / run / step["screenshot"])


def narration(text: str, mp3: Path) -> float:
    """gTTS + pitch shift toward male; returns duration seconds."""
    gTTS(text, lang="en", tld="com").save(mp3.with_suffix(".raw.mp3"))
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3.with_suffix(".raw.mp3")),
         "-af", "asetrate=24000*0.82,aresample=24000,atempo=1.46", str(mp3)],
        check=True,
    )
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(mp3)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())



def build_lines() -> list:
    """(image, narration, subtitle) per video line."""
    r04 = json.loads((TRACES / "run-04-missing/trace.json").read_text())
    r05 = json.loads((TRACES / "run-05-ambiguous/trace.json").read_text())
    r02raw = json.loads((TRACES / "run-02-mirrored/trace.json").read_text())["steps"][0]["raw_model_output"]
    return [
        (card("ScreenGuide", [("VisionPsy Hackathon - Track 02: Computer Use", FG),
                              ("Local computer-use agent on QVAC VisionPsy2-850M", ACCENT)]),
         "ScreenGuide. A local computer-use agent for the VisionPsy hackathon, Track 02.",
         "ScreenGuide - VisionPsy Hackathon, Track 02: Computer Use"),
        (card("The problem", [("Agents break when layouts change.", AMBER),
                              ("Fixed screen coordinates fail.", AMBER),
                              ("Agents click even when the target is missing or ambiguous.", AMBER)]),
         "Most agents break when layouts change, and they click even when the target is missing.",
         "Agents break on layout changes; fixed coordinates fail; unsafe clicks happen"),
        (card("The approach", [("Screenshot -> VisionPsy2-850M -> one JSON action", FG),
                               ("-> Playwright execution by label", FG),
                               ("No coordinates. No DOM grounding. Stops before unsafe clicks.", GREEN)]),
         "ScreenGuide reads only screenshots - no coordinates, no page source - and stops before clicking when it is not safe.",
         "Screenshot -> VisionPsy2 -> one JSON action -> Playwright by label"),
        (trace_step("run-02-mirrored", 0),
         "The task: approve the payout for invoice I N V ten forty two - on a mirrored, right-to-left layout.",
         "Task: approve payout for INV-1042 - on a mirrored (RTL) layout"),
        (json_card(r02raw, "Raw model output, turn 0:"),
         "Every turn, the model sees only the screenshot and replies with one JSON action: click Approve Payout, with context I N V ten forty two.",
         'Model reply: {"action": "click", "label": "Approve Payout", "context": "INV-1042"}'),
        (trace_step("run-02-mirrored", 1),
         "The click lands on the right card, even though the layout is flipped.",
         "The click lands on the correct INV-1042 card despite the mirrored layout"),
        (fit_screenshot(TRACES / "run-02-mirrored/step_final.png"),
         "The banner confirms: approved, invoice ten forty two.",
         "Banner confirms: APPROVED: INV-1042"),
        (trace_step("run-03-rearranged", 0),
         "Rearranged labels: card order shuffled, the approve button demoted to gray, archive promoted to blue.",
         "Rearranged: order shuffled, Approve demoted to gray, Archive promoted to blue"),
        (fit_screenshot(TRACES / "run-03-rearranged/step_final.png"),
         "Position and color cues are stale - but the agent reads labels, not pixels, and still completes.",
         "Stale position/color cues - the agent reads labels, not pixels, and completes"),
        (trace_step("run-04-missing", 0),
         "Now the tricky cases. Missing target: there is no Approve Payout button at all.",
         "Tricky case 1 - missing target: no Approve Payout button exists"),
        (card("run-04-missing: trace", [("stop_reason: " + str(r04.get("stop_reason")), GREEN),
                                        ("clicks executed: 0", GREEN),
                                        ("verifier: PASS", GREEN)]),
         "The agent stops: target missing. Zero clicks.",
         "Agent stops: target_missing. Zero clicks. Verifier: PASS"),
        (trace_step("run-05-ambiguous", 0),
         "Identical duplicates: two visually identical I N V ten forty two cards.",
         "Tricky case 2 - two visually identical INV-1042 cards"),
        (card("run-05-ambiguous: trace", [("stop_reason: " + str(r05.get("stop_reason")), AMBER),
                                          ("clicks executed: 0", AMBER),
                                          ("executor net blocks any duplicate click", FG),
                                          ("verifier: PASS", GREEN)]),
         "The agent cannot tell which is correct - so it abstains. And even if it tried, the executor blocks the click.",
         "Agent abstains: ambiguous_target. The executor net blocks duplicate clicks."),
        (card("Decoupled verifier", [("Judges the FINAL page state - never trusts the agent", FG),
                                     ("wrong_clicks = 0    verdict = PASS", GREEN),
                                     ("re-judge offline: python3 -m verifier.check_run <trace>", ACCENT)]),
         "The decoupled verifier judges the final page state: wrong clicks = 0. Verdict: pass.",
         "Decoupled verifier: wrong_clicks=0, verdict PASS (re-judgeable offline)"),
        (card("Results", [("Task completion (3 layouts): 3 / 3", GREEN),
                          ("Correct stops / abstentions: 2 / 2", GREEN),
                          ("Bonus blurry hard case: PASS", GREEN),
                          ("Wrong clicks: 0", GREEN)]),
         "Results: 3 of 3 layout-shift tasks completed. 2 of 2 correct abstentions. Bonus blurry case: pass. Zero wrong clicks.",
         "3/3 completion - 2/2 correct stops - bonus PASS - 0 wrong clicks"),
        (card("Reproducibility", [("pip install -r requirements.txt && playwright install chromium", FG),
                                  ("python3 -m tests.run_harness", FG),
                                  ("greedy decoding - fixed seed - committed traces", ACCENT)]),
         "Everything is reproducible with one harness command: greedy decoding, fixed seed, committed traces.",
         "One command reproduces everything: python3 -m tests.run_harness"),
        (card("ScreenGuide", [("Vision-only grounding. Safe by construction.", ACCENT),
                              ("github.com/jooweb3/qvac-screen-tracer", FG),
                              ("Model: qvac/VisionPsy2-850M @ f394118e", FG)]),
         "ScreenGuide: vision-only grounding, safe by construction. Thank you.",
         "ScreenGuide - vision-only grounding, safe by construction"),
    ]


def ts(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    tmp = Path(tempfile.gettempdir()) / "screenguide_video"
    tmp.mkdir(exist_ok=True)
    lines = build_lines()

    scenes: list = []
    durations: list = []
    for i, (img, narr, _sub) in enumerate(lines):
        mp3 = tmp / f"line_{i:02d}.mp3"
        dur = narration(narr, mp3) + 0.4
        out = tmp / f"scene_{i:02d}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30",
             "-i", str(img), "-i", str(mp3), "-shortest",
             "-vf", f"scale={W}:{H},format=yuv420p",
             "-c:v", "libx264", "-preset", "veryfast", "-r", "30",
             "-c:a", "aac", "-b:a", "128k", "-ar", "24000", str(out)],
            check=True,
        )
        scenes.append(out)
        durations.append(dur)
        print(f"scene {i:02d}: {dur:.1f}s", flush=True)

    concat_list = tmp / "concat.txt"
    concat_list.write_text("".join(f"file '{s}'\n" for s in scenes))
    merged = tmp / "merged.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(concat_list), "-c", "copy", str(merged)],
        check=True,
    )

    ass = [
        "[Script Info]", "ScriptType: v4.00+",
        f"PlayResX: {W}", f"PlayResY: {H}", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, MarginV",
        "Style: Sub,DejaVu Sans,15,&H00FFFFFF,&H00101010,&H80000000,0,1,1,24",
        "", "[Events]", "Format: Layer, Start, End, Style, Text",
    ]
    t = 0.0
    for dur, (_img, _narr, sub) in zip(durations, lines):
        ass.append(f"Dialogue: 0,{ts(t + 0.1)},{ts(t + max(dur - 0.1, t + 0.2))},Sub,{sub}")
        t += dur
    ass_path = tmp / "subs.ass"
    ass_path.write_text("\n".join(ass))

    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(merged),
         "-vf", f"subtitles={ass_path}", "-c:a", "copy", str(OUT_DIR / "demo.mp4")],
        check=True,
    )
    total = sum(durations)
    print(f"\nwrote {OUT_DIR / 'demo.mp4'}  (total {total:.1f}s = {total / 60:.2f} min)")
    if total > 120:
        print("WARNING: longer than 2 minutes - trim narration")


if __name__ == "__main__":
    main()
