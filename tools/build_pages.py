"""Build/refresh the GitHub Pages site under ``docs/`` from committed artifacts.

Run:  .venv/bin/python -m tools.build_pages        (stdlib only — no deps)

What it does
------------
1. Copies the six fictional fixtures (``ui_fixtures/*.html``) to ``docs/fixtures/``
   so the site can serve the live UI (static HTML, inline JS, no network).
2. Copies the committed trace screenshots + ``trace.json`` of every
   ``traces/run-*/`` run to ``docs/assets/traces/<run_id>/`` and the suite
   summary to ``docs/assets/results.json``.
3. Refreshes the demo video + logo in ``docs/media/`` and ``docs/assets/``
   from the NON-PUBLIC media folder when ``VISIONPSY_DOCS_DIR`` points at it
   (skipped otherwise — the committed site assets are kept and the site still
   builds). This is what makes the demo video a public, login-free link for
   the submission form (GitHub Pages serves the mp4 directly).
4. Auto-patches the results table, hero badges and stat pills in
   ``docs/index.html`` between ``PAGES:*`` markers from ``traces/results.json``
   (same anti-drift pattern as the RESULTS.md auto-patch in run_harness.py).
5. Writes ``docs/.nojekyll``.

The gallery card captions in ``index.html`` describe the committed variants and
are intentionally static; the IMAGES they point at are always refreshed from
``traces/`` by this tool, so screenshots can never drift from the harness.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS = REPO_ROOT / "docs"
FIXTURES = REPO_ROOT / "ui_fixtures"
TRACES = REPO_ROOT / "traces"
RESULTS_JSON = TRACES / "results.json"
INDEX = DOCS / "index.html"

# Optional NON-PUBLIC media source folder (demo video + logo). The public repo
# never hardcodes that folder name: point VISIONPSY_DOCS_DIR at it locally when
# you want to refresh docs/media/demo.mp4 + docs/assets/logo.png from it, e.g.
#   VISIONPSY_DOCS_DIR=/path/to/private-docs  python -m tools.build_pages
# When unset (CI, fresh clones) the committed site assets are kept as-is.
MEDIA_DIR = (
    Path(os.environ["VISIONPSY_DOCS_DIR"]).expanduser()
    if os.environ.get("VISIONPSY_DOCS_DIR")
    else None
)
VIDEO_SRC = MEDIA_DIR / "demo_video" / "demo.mp4" if MEDIA_DIR else None
LOGO_SRC = MEDIA_DIR / "logo.png" if MEDIA_DIR else None

RESULTS_BEGIN = "<!-- PAGES:RESULTS:BEGIN -->"
RESULTS_END = "<!-- PAGES:RESULTS:END -->"
HERO_BEGIN = "<!-- PAGES:HERO:BEGIN -->"
HERO_END = "<!-- PAGES:HERO:END -->"

def copy_fixtures() -> int:
    dst = DOCS / "fixtures"
    dst.mkdir(parents=True, exist_ok=True)
    n = 0
    for src in sorted(FIXTURES.glob("*.html")):
        shutil.copy2(src, dst / src.name)
        n += 1
    return n


def copy_traces() -> list[str]:
    runs = sorted(p for p in TRACES.glob("run-*/") if p.is_dir())
    copied: list[str] = []
    for run_dir in runs:
        dst = DOCS / "assets" / "traces" / run_dir.name
        dst.mkdir(parents=True, exist_ok=True)
        for shot in sorted(run_dir.glob("*.png")):
            shutil.copy2(shot, dst / shot.name)
        trace = run_dir / "trace.json"
        if trace.exists():
            shutil.copy2(trace, dst / "trace.json")
        copied.append(run_dir.name)
    if RESULTS_JSON.exists():
        shutil.copy2(RESULTS_JSON, DOCS / "assets" / "results.json")
    return copied


def copy_media() -> list[str]:
    notes: list[str] = []
    if MEDIA_DIR is None:
        kept = [rel for rel in ("media/demo.mp4", "assets/logo.png") if (DOCS / rel).exists()]
        notes.append(
            "VISIONPSY_DOCS_DIR not set - keeping committed site assets as-is "
            f"({', '.join(kept) if kept else 'NONE PRESENT - set VISIONPSY_DOCS_DIR and rebuild'}); "
            "set it to refresh from the private media folder"
        )
        return notes
    if VIDEO_SRC.exists():
        dst = DOCS / "media"
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(VIDEO_SRC, dst / "demo.mp4")
        notes.append(f"demo video ({VIDEO_SRC.stat().st_size / 1e6:.1f} MB) -> docs/media/demo.mp4")
    else:
        notes.append(f"WARNING: {VIDEO_SRC} not found - demo video NOT copied (site still builds)")
    if LOGO_SRC.exists():
        dst = DOCS / "assets"
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(LOGO_SRC, dst / "logo.png")
        notes.append("logo -> docs/assets/logo.png")
    else:
        notes.append(f"WARNING: {LOGO_SRC} not found - logo NOT copied")
    return notes


def _esc(text) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_hero_block(data: dict) -> str:
    s = data.get("summary", {})
    return "\n".join([
        HERO_BEGIN,
        f'<span class="badge">tasks completed <b>{_esc(s.get("completed_tasks", "?"))}</b></span>',
        f'<span class="badge">correct abstentions <b>{_esc(s.get("correct_stops", "?"))}</b></span>',
        f'<span class="badge">wrong clicks <b>{_esc(s.get("wrong_clicks_total", "?"))}</b></span>',
        f'<span class="badge amber">bonus (blurry screen) <b>{_esc(s.get("bonus_run") or "n/a")}</b></span>',
        HERO_END,
    ])


def build_results_block(data: dict) -> str:
    summary = data.get("summary", {})
    model = data.get("model", {})
    rev = str(model.get("revision", ""))[:12] or "?"
    lines = [
        RESULTS_BEGIN,
        f'<p class="gen-note">Generated {_esc(data.get("generated_at", "?"))} by '
        f'<code>tools/build_pages.py</code> from <code>traces/results.json</code> - '
        f'backend: <b>{_esc(data.get("backend", "?"))}</b> - model: {_esc(model.get("id", "?"))} '
        f'(rev {_esc(rev)}, device: {_esc(model.get("device", "?"))}, {_esc(model.get("dtype", "?"))}). '
        f'Same numbers as <code>RESULTS.md</code>.</p>',
        '<div class="table-scroll"><table>',
        "<thead><tr><th>Run</th><th>Variant</th><th>Kind</th><th>Agent status</th>"
        "<th>Verifier</th><th>Steps</th><th>Clicks</th><th>Wrong clicks</th><th>Elapsed (s)</th></tr></thead>",
        "<tbody>",
    ]
    for r in data.get("runs", []):
        verdict = _esc(r.get("verifier_status", "?"))
        cls = ' class="pass"' if verdict == "PASS" else ""
        bonus = " <i>(bonus)</i>" if not r.get("required", True) else ""
        lines.append(
            "<tr>"
            f"<td><code>{_esc(r.get('run_id', '?'))}</code></td>"
            f"<td>{_esc(r.get('variant', ''))}{bonus}</td>"
            f"<td>{_esc(r.get('kind', ''))}</td>"
            f"<td>{_esc(r.get('run_status', ''))}</td>"
            f"<td{cls}>{verdict}</td>"
            f"<td>{_esc(r.get('steps', '-'))}</td>"
            f"<td>{_esc(r.get('clicks_executed', '-'))}</td>"
            f"<td>{_esc(r.get('wrong_clicks', '-'))}</td>"
            f"<td>{round(int(r.get('elapsed_ms') or 0) / 1000, 1)}</td>"
            "</tr>"
        )
    lines += [
        "</tbody></table></div>",
        f'<p class="gen-note">Task completion: <b>{_esc(summary.get("completed_tasks", "?"))}</b> - '
        f'correct stops: <b>{_esc(summary.get("correct_stops", "?"))}</b> - '
        f'wrong clicks: <b>{_esc(summary.get("wrong_clicks_total", "?"))}</b> - '
        f'redundant repeat clicks: <b>{_esc(summary.get("redundant_clicks_total", "?"))}</b> - '
        f'bonus (blurry): <b>{_esc(summary.get("bonus_run") or "not run")}</b></p>',
        RESULTS_END,
    ]
    return "\n".join(lines)


def patch_stat(html: str, name: str, value) -> str:
    pattern = re.compile(rf"(<!-- PAGES:STAT-{name} -->).*?(<!-- /PAGES:STAT-{name} -->)", re.S)
    return pattern.sub(lambda m: m.group(1) + _esc(value) + m.group(2), html)


def patch_index(data: dict) -> None:
    if not INDEX.exists():
        print(f"WARNING: {INDEX} missing - nothing to patch")
        return
    html = INDEX.read_text()
    for begin, end, block in (
        (HERO_BEGIN, HERO_END, build_hero_block(data)),
        (RESULTS_BEGIN, RESULTS_END, build_results_block(data)),
    ):
        pattern = re.compile(re.escape(begin) + r".*?" + re.escape(end), re.S)
        if pattern.search(html):
            html = pattern.sub(lambda _m: block, html, count=1)
        else:
            print(f"WARNING: markers {begin}...{end} not found in index.html")
    s = data.get("summary", {})
    html = patch_stat(html, "COMPLETION", s.get("completed_tasks", "?"))
    html = patch_stat(html, "STOPS", s.get("correct_stops", "?"))
    html = patch_stat(html, "WRONG", s.get("wrong_clicks_total", "?"))
    html = patch_stat(html, "BONUS", s.get("bonus_run") or "not run")
    INDEX.write_text(html)
    print(f"patched {INDEX.relative_to(REPO_ROOT)} (hero badges, results table, stat pills)")


def main() -> int:
    if not RESULTS_JSON.exists():
        print(f"ERROR: {RESULTS_JSON} missing - run the harness (or commit results.json) first", file=sys.stderr)
        return 1
    data = json.loads(RESULTS_JSON.read_text())

    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / ".nojekyll").write_text("")

    n_fix = copy_fixtures()
    runs = copy_traces()
    media_notes = copy_media()
    patch_index(data)

    print(f"fixtures copied:   {n_fix} -> docs/fixtures/")
    print(f"trace runs copied: {', '.join(runs) if runs else '(none)'} -> docs/assets/traces/")
    for note in media_notes:
        print(f"media: {note}")
    print("\ndocs/ is ready. Deployment: .github/workflows/pages.yml "
          "(one-time: Settings -> Pages -> Source: GitHub Actions)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
