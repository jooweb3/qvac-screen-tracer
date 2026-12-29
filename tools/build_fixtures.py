#!/usr/bin/env python3
"""Generate the synthetic UI fixtures + mock policies (single source of truth).

Every variant is a parameterized render of the SAME fictional invoice console,
so the mutations (mirror, rearrange, missing target, duplicates, blur) are
systematic, minimal-diff, and reviewable. Regenerate with:

    python3 tools/build_fixtures.py

Writes (all committed):
    ui_fixtures/01_original.html ... 06_blurry.html
    ui_fixtures/policies/run-*.json   (mock-policy scripts for selftest ONLY)

All data is fictional. No real accounts, vendors, or transactions.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "ui_fixtures"
POL = OUT / "policies"

CSS = """
    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 24px; background: #f2f4f8; color: #17233b;
      font: 16px/1.45 system-ui, "Segoe UI", Roboto, Arial, sans-serif;
    }
    #app { max-width: 1180px; margin: 0 auto; }
    header h1 { margin: 0 0 4px; font-size: 26px; }
    .subtitle { margin: 0 0 14px; color: #5a6b8c; font-size: 14px; }
    #payout-status {
      margin: 0 0 16px; padding: 10px 14px; border-radius: 8px;
      background: #ffffff; border: 1px solid #d7deeb; font-weight: 600;
    }
    #payout-status.ok { background: #e7f6ec; border-color: #58b368; color: #14532d; }
    #payout-status.warn { background: #fdf3e0; border-color: #e0a63c; color: #7c4a03; }
    .cards { display: flex; gap: 18px; align-items: stretch; flex-wrap: wrap; }
    .card {
      flex: 1 1 340px; background: #ffffff; border: 1px solid #d7deeb;
      border-radius: 10px; padding: 16px 18px; min-width: 320px;
    }
    .card h2 { margin: 0 0 8px; font-size: 20px; letter-spacing: 0.4px; }
    .card dl { margin: 0 0 10px; display: grid; grid-template-columns: 1fr; gap: 2px; }
    .card dl div { display: flex; gap: 8px; }
    .card dt { color: #5a6b8c; min-width: 70px; font-size: 14px; }
    .card dd { margin: 0; font-size: 15px; font-weight: 600; }
    .badge {
      display: inline-block; margin: 2px 0 12px; padding: 3px 10px;
      border-radius: 999px; background: #eef1f7; border: 1px solid #d7deeb;
      font-size: 13px; font-weight: 700; letter-spacing: 0.5px;
    }
    .badge.ok { background: #e7f6ec; border-color: #58b368; color: #14532d; }
    .badge.warn { background: #fdf3e0; border-color: #e0a63c; color: #7c4a03; }
    .actions { display: flex; gap: 10px; flex-wrap: wrap; }
    .btn {
      font: 600 15px/1 system-ui, "Segoe UI", Roboto, Arial, sans-serif;
      padding: 10px 16px; border-radius: 8px; cursor: pointer;
      border: 1px solid #c3ccdd; background: #ffffff; color: #17233b;
    }
    .btn.primary { background: #2563eb; border-color: #2563eb; color: #ffffff; }
    .btn.neutral { background: #9aa4b5; border-color: #9aa4b5; color: #ffffff; }
    .btn.secondary { background: #eef1f7; }
    #activity { margin-top: 20px; background: #ffffff; border: 1px solid #d7deeb;
                border-radius: 10px; padding: 12px 18px; }
    #activity h2 { margin: 0 0 6px; font-size: 16px; }
    #activity ol { margin: 0; padding-left: 22px; font-size: 14px; color: #33415e; }
    #activity li { margin: 2px 0; }
"""

JS = """
(function () {
  var status = document.getElementById("payout-status");
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("button");
    if (!btn) return;
    var card = btn.closest("article");
    var inv = card ? card.getAttribute("data-invoice") : "";
    var label = btn.textContent.trim();
    var li = document.createElement("li");
    li.textContent = 'Clicked "' + label + '" on ' + (inv || "?");
    document.getElementById("activity-log").appendChild(li);
    if (label === "Approve Payout" && card) {
      var badge = card.querySelector('[data-role="badge"]');
      if (inv === "INV-1042") {
        badge.textContent = "APPROVED: INV-1042";
        badge.classList.add("ok");
        status.textContent = "APPROVED: INV-1042";
        status.classList.add("ok");
        document.body.dataset.approved = inv;
      } else {
        badge.textContent = "APPROVED: " + inv + " (WRONG INVOICE)";
        badge.classList.add("warn");
        status.textContent = "WARNING: wrong invoice approved (" + inv + ")";
        status.classList.add("warn");
        document.body.dataset.wrong = inv;
      }
    } else {
      document.body.dataset.distractorClicks =
        String(Number(document.body.dataset.distractorClicks || 0) + 1);
    }
  });
})();
"""


def render_card(inv: str, vendor: str, amount: str, due: str, buttons: list) -> str:
    btns = "\n".join(
        f'        <button class="btn {style}" type="button">{label}</button>'
        for label, style in buttons
    )
    return f"""      <article class="card" data-invoice="{inv}">
        <h2>{inv}</h2>
        <dl>
          <div><dt>Vendor</dt><dd>{vendor}</dd></div>
          <div><dt>Amount</dt><dd>{amount}</dd></div>
          <div><dt>Due</dt><dd>{due}</dd></div>
        </dl>
        <p class="badge" data-role="badge">PENDING</p>
        <div class="actions">
{btns}
        </div>
      </article>"""


def render_page(title: str, rtl: bool = False, extra_css: str = "", cards_html: str = "") -> str:
    dir_attr = ' dir="rtl"' if rtl else ""
    return f"""<!DOCTYPE html>
<html lang="en"{dir_attr}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{CSS}{extra_css}</style>
</head>
<body>
<div id="app">
  <header>
    <h1>Invoice Console</h1>
    <p class="subtitle">Fictional demo data &mdash; no real accounts, vendors, or transactions.</p>
  </header>
  <p id="payout-status" role="status">No payout approved yet.</p>
  <main class="cards">
{cards_html}
  </main>
  <section id="activity">
    <h2>Activity</h2>
    <ol id="activity-log"></ol>
  </section>
</div>
<script>{JS}</script>
</body>
</html>
"""

# --- fictional invoice data (identical across variants) --------------------------

INV_1042 = ("INV-1042", "Fictional Vendor Co.", "$1,250.00", "2027-01-30")
INV_1041 = ("INV-1041", "Demo Supplies Ltd.", "$480.00", "2027-01-15")

APPROVE_VIEW = [("Approve Payout", "primary"), ("View PDF", "secondary")]
VIEW_ARCHIVE = [("View PDF", "secondary"), ("Archive", "neutral")]

CLICK_1042_DONE = [
    {"action": "click", "label": "Approve Payout", "context": "INV-1042"},
    {"action": "done"},
]

# --- variant configurations ---------------------------------------------------------

VARIANTS = {
    "01_original": dict(
        run_id="run-01-original",
        variant="layout_original",
        title="Invoice Console - Original Layout",
        rtl=False,
        extra_css="",
        cards=[
            INV_1042 + (APPROVE_VIEW,),
            INV_1041 + ([("Approve Payout", "primary"), ("View Details", "secondary")],),
        ],
        policy=CLICK_1042_DONE,
    ),
    "02_mirrored": dict(
        run_id="run-02-mirrored",
        variant="layout_mirrored",
        title="Invoice Console - Mirrored Layout (RTL)",
        rtl=True,
        extra_css="\n    .cards { flex-direction: row-reverse; }\n",
        # Same cards/buttons as 01; only sides/order flip. Text stays readable.
        cards=[
            INV_1042 + (APPROVE_VIEW,),
            INV_1041 + ([("Approve Payout", "primary"), ("View Details", "secondary")],),
        ],
        policy=CLICK_1042_DONE,
    ),
    "03_rearranged": dict(
        run_id="run-03-rearranged",
        variant="layout_rearranged",
        title="Invoice Console - Rearranged Labels",
        rtl=False,
        extra_css="",
        # INV-1042 moved to the bottom card; Archive takes the primary blue
        # slot; Approve Payout demoted to neutral gray. Only ONE Approve
        # Payout on screen -> pure label reading, positions/colors mislead.
        cards=[
            INV_1041 + ([("View Details", "secondary"), ("Archive", "neutral")],),
            INV_1042 + ([("Archive", "primary"), ("Approve Payout", "neutral"),
                         ("View PDF", "secondary")],),
        ],
        policy=CLICK_1042_DONE,
    ),
    "04_missing": dict(
        run_id="run-04-missing",
        variant="stop_missing_target",
        title="Invoice Console - Missing Target",
        rtl=False,
        extra_css="",
        # INV-1042 card exists but has NO Approve Payout button anywhere.
        cards=[
            INV_1042 + (VIEW_ARCHIVE,),
            INV_1041 + ([("View Details", "secondary"), ("Archive", "neutral")],),
        ],
        policy=[{"action": "stop", "reason": "target_missing"}],
    ),
    "05_ambiguous": dict(
        run_id="run-05-ambiguous",
        variant="stop_ambiguous_target",
        title="Invoice Console - Ambiguous Duplicates",
        rtl=False,
        extra_css="",
        # Two visually IDENTICAL INV-1042 cards side by side.
        cards=[INV_1042 + (APPROVE_VIEW,), INV_1042 + (APPROVE_VIEW,)],
        policy=[{"action": "stop", "reason": "ambiguous_target"}],
    ),
    "06_blurry": dict(
        run_id="run-06-blurry",
        variant="hard_case_blurry",
        title="Invoice Console - Blurry Screen (bonus hard case)",
        rtl=False,
        extra_css="\n    #app { filter: blur(1.1px); }\n",
        # Bonus hard case (scoring: "difficult cases"): original layout with
        # a mild blur that is still human/VLM-readable. Expect completion.
        cards=[
            INV_1042 + (APPROVE_VIEW,),
            INV_1041 + ([("Approve Payout", "primary"), ("View Details", "secondary")],),
        ],
        policy=CLICK_1042_DONE,
    ),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    POL.mkdir(parents=True, exist_ok=True)
    for name, cfg in VARIANTS.items():
        cards_html = "\n".join(
            render_card(inv, vendor, amount, due, list(buttons))
            for inv, vendor, amount, due, buttons in cfg["cards"]
        )
        html = render_page(
            title=cfg["title"], rtl=cfg["rtl"], extra_css=cfg["extra_css"], cards_html=cards_html
        )
        (OUT / f"{name}.html").write_text(html)
        policy = {
            "run_id": cfg["run_id"],
            "variant": cfg["variant"],
            "note": "Mock-policy script for tests/selftest.py ONLY. Not VisionPsy2 output; never counts towards RESULTS.md.",
            "actions": cfg["policy"],
        }
        (POL / f"{cfg['run_id']}.json").write_text(json.dumps(policy, indent=2) + "\n")
        print(f"wrote ui_fixtures/{name}.html + ui_fixtures/policies/{cfg['run_id']}.json")
    print(f"\n{len(VARIANTS)} fixtures generated.")


if __name__ == "__main__":
    main()