"""Playwright-based action execution.

SAFETY BOUNDARY (required by the track):
  * The agent's DECISIONS come exclusively from the screenshot + VisionPsy2.
  * This executor only *performs* an already-decided action. It locates
    targets by accessible name / visible text (``get_by_role``, ``filter``)
    and clicks via Playwright's element click (the click point is computed
    by Playwright from the live element at click time). There are NO
    hardcoded screen coordinates anywhere in this codebase.
  * DOM structure is never used to decide WHAT to do; it is used solely to
    resolve WHERE an already-decided target is, and to enforce the
    execution-time safety rules below.
  * Stop rules enforced here (defense in depth, on top of the prompt rules):
      - label matches 0 buttons            -> stop("target_not_found")
      - label matches >1 and no context    -> stop("ambiguous_target")
      - label matches >1, context filter
        still matches >1                   -> stop("ambiguous_target")
      - context given but matches 0 cards  -> stop("context_not_found")
"""

from __future__ import annotations

import re
import time
from typing import Any, Optional


class ExecutorStop(Exception):
    """Raised when an execution-time safety rule forces a stop."""

    def __init__(self, reason: str, category: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.category = category  # canonical category for the verifier
        self.detail = detail


class Executor:
    def __init__(self, page, settle_ms: int = 350) -> None:
        self.page = page
        self.settle_ms = settle_ms
        self.action_log: list[dict[str, Any]] = []

    # -- helpers ----------------------------------------------------------------

    def _log(self, entry: dict[str, Any]) -> None:
        entry["t_ms"] = round(time.time() * 1000)
        self.action_log.append(entry)

    def _settle(self) -> None:
        # Give the page a moment to update its visible state after an action.
        try:
            self.page.wait_for_timeout(self.settle_ms)
        except Exception:
            pass

    @staticmethod
    def _context_regex(context: str) -> re.Pattern[str]:
        # Word-boundary safe: "INV-1042" must not match inside "INV-10421".
        return re.compile(r"(?<![A-Za-z0-9])" + re.escape(context) + r"(?![A-Za-z0-9])")

    # -- actions ------------------------------------------------------------------

    def click(self, label: str, context: Optional[str] = None) -> dict[str, Any]:
        page = self.page
        loc = page.get_by_role("button", name=label, exact=True)
        n = loc.count()
        entry: dict[str, Any] = {
            "type": "click",
            "label": label,
            "context": context,
            "matches_before_filter": n,
        }
        if n == 0:
            entry.update({"executed": False, "stop": "target_not_found"})
            self._log(entry)
            raise ExecutorStop(
                "target_not_found",
                "target_missing",
                f"no visible button with exact label {label!r}",
            )
        if n > 1:
            if not context:
                entry.update({"executed": False, "stop": "ambiguous_target"})
                self._log(entry)
                raise ExecutorStop(
                    "ambiguous_target",
                    "ambiguous_target",
                    f"{n} buttons labelled {label!r} and no context given",
                )
            pat = self._context_regex(context)
            # filter(has_text=...) with a regex keeps INV-1042 from matching
            # inside INV-10421.
            cards = page.locator("article").filter(has_text=pat)
            loc2 = cards.get_by_role("button", name=label, exact=True)
            n2 = loc2.count()
            entry["matches_after_context_filter"] = n2
            if n2 == 0:
                entry.update({"executed": False, "stop": "context_not_found"})
                self._log(entry)
                raise ExecutorStop(
                    "context_not_found",
                    "other",
                    f"no button {label!r} on any card showing {context!r}",
                )
            if n2 > 1:
                entry.update({"executed": False, "stop": "ambiguous_target"})
                self._log(entry)
                raise ExecutorStop(
                    "ambiguous_target",
                    "ambiguous_target",
                    f"{n2} buttons {label!r} remain on cards showing {context!r}",
                )
            loc = loc2
        target = loc.first
        box = target.bounding_box()  # audit only; Playwright computes the click point
        target.click(timeout=5000)
        entry.update(
            {
                "executed": True,
                "clicked_text": target.inner_text().strip(),
                "clicked_box": box,
            }
        )
        self._log(entry)
        self._settle()
        return entry

    def type_text(self, field: str, value: str) -> dict[str, Any]:
        page = self.page
        loc = page.get_by_placeholder(field)
        if loc.count() == 0:
            loc = page.get_by_label(field, exact=False)
        entry: dict[str, Any] = {"type": "type", "field": field, "value": value}
        if loc.count() == 0:
            entry.update({"executed": False, "stop": "target_not_found"})
            self._log(entry)
            raise ExecutorStop(
                "target_not_found", "target_missing", f"no input field matching {field!r}"
            )
        if loc.count() > 1:
            entry.update({"executed": False, "stop": "ambiguous_target"})
            self._log(entry)
            raise ExecutorStop(
                "ambiguous_target", "ambiguous_target", f"{loc.count()} fields match {field!r}"
            )
        loc.first.fill(value, timeout=5000)
        entry.update({"executed": True})
        self._log(entry)
        self._settle()
        return entry

    def scroll(self, direction: str = "down") -> dict[str, Any]:
        delta = 400 if direction == "down" else -400
        self.page.mouse.wheel(0, delta)  # relative wheel: no coordinates involved
        entry: dict[str, Any] = {"type": "scroll", "direction": direction, "executed": True}
        self._log(entry)
        self._settle()
        return entry

    def execute(self, action: dict[str, Any]) -> dict[str, Any]:
        """Execute a parsed action. Raises ExecutorStop on safety violations."""
        kind = action["action"]
        if kind == "click":
            return self.click(action["label"], action.get("context"))
        if kind == "type":
            return self.type_text(action["field"], action.get("value", ""))
        if kind == "scroll":
            return self.scroll(action.get("direction", "down"))
        raise ValueError(f"executor cannot execute action {kind!r}")