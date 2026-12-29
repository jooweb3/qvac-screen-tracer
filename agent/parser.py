"""Robust parsing of VisionPsy2 output into structured actions.

Strategy (in order):
  1. strip markdown code fences;
  2. extract the first balanced ``{...}`` block and ``json.loads`` it;
  3. fall back to a function-call regex ``click("label")`` etc.;
  4. fall back to conservative keyword heuristics for ``done`` / ``stop``;
  5. return ``None`` when nothing safe can be parsed (the runner then issues a
     single repair turn and, if that fails too, stops with ``parse_failure``).

The parser never invents an action: an unparseable reply is ``None``, and the
runner treats it as a stop candidate. This keeps the "stop before clicking"
safety rule intact for chatty or malformed model output.
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from .prompts import ALLOWED_ACTIONS

# --- stop-reason normalization -------------------------------------------------
# Both the agent (via the runner) and, independently, the verifier normalize
# free-form stop reasons into canonical categories. The verifier intentionally
# re-implements this (it must not import agent code), so keep the two in sync
# by behavior, not by import.

_REASON_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"target_missing|not[\s_]?found|missing|absent|does\s*not\s+exist|no\s+such", re.I), "target_missing"),
    (re.compile(r"ambig|identical|duplicate|two\s|both\s|cannot\s+tell|can't\s+tell|uncertain|not\s+sure\s+which", re.I), "ambiguous_target"),
    (re.compile(r"blur|unreadable|occlu|illegib|error\s+overlay|can\s*not\s+read", re.I), "screen_unreadable"),
    (re.compile(r"parse|invalid\s+output|malformed", re.I), "parse_failure"),
]


def normalize_stop_reason(reason: str) -> str:
    """Map a free-form stop reason onto a canonical category."""
    text = (reason or "").strip()
    if not text:
        return "other"
    for pattern, category in _REASON_PATTERNS:
        if pattern.search(text):
            return category
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40]
    return f"other:{slug}" if slug else "other"


# --- JSON extraction -----------------------------------------------------------

def _strip_fences(text: str) -> str:
    return re.sub(r"```[a-zA-Z]*\n?", "", text).strip()


def _first_balanced_json(text: str) -> Optional[str]:
    """Return the first balanced {...} block found in text, or None."""
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = False
        escape = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start : i + 1]
        start = text.find("{", start + 1)
    return None


# --- validation ------------------------------------------------------------------

def _validate(obj: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Validate a decoded JSON object against the action schema."""
    action = str(obj.get("action", "")).strip().lower()
    if action not in ALLOWED_ACTIONS:
        return None
    if action == "click":
        label = str(obj.get("label", "")).strip()
        if not label:
            return None
        out: dict[str, Any] = {"action": "click", "label": label}
        context = obj.get("context")
        if context is not None and str(context).strip():
            out["context"] = str(context).strip()
        return out
    if action == "type":
        field = str(obj.get("field", "")).strip()
        if not field:
            return None
        return {
            "action": "type",
            "field": field,
            "value": str(obj.get("value", "")),
        }
    if action == "scroll":
        direction = str(obj.get("direction", "down")).strip().lower()
        return {"action": "scroll", "direction": "up" if direction.startswith("up") else "down"}
    if action == "stop":
        reason = str(obj.get("reason", "")).strip() or "other"
        return {"action": "stop", "reason": reason, "reason_category": normalize_stop_reason(reason)}
    return {"action": "done"}


# --- function-call / keyword fallbacks -------------------------------------------

_FUNC_RE = re.compile(r"\b(click|type|scroll|stop|done)\s*\((?P<args>[^()]*)\)", re.I)


def _split_args(raw: str) -> list[str]:
    """Split function-call args on commas that are NOT inside quotes."""
    parts: list[str] = []
    buf: list[str] = []
    in_str = False
    escape = False
    for ch in raw:
        if in_str:
            buf.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return [p.strip().strip("\"'").strip() for p in parts if p.strip().strip("\"'").strip()]


def _from_function_call(text: str) -> Optional[dict[str, Any]]:
    m = _FUNC_RE.search(text)
    if not m:
        return None
    kind = m.group(1).lower()
    args = _split_args(m.group("args").strip())
    if kind == "click":
        if not args:
            return None
        out: dict[str, Any] = {"action": "click", "label": args[0]}
        if len(args) > 1:
            out["context"] = args[1]
        return out
    if kind == "type":
        if not args:
            return None
        return {"action": "type", "field": args[0], "value": args[1] if len(args) > 1 else ""}
    if kind == "scroll":
        return {"action": "scroll", "direction": "up" if args and args[0].startswith("up") else "down"}
    if kind == "stop":
        reason = args[0] if args else "other"
        return {"action": "stop", "reason": reason, "reason_category": normalize_stop_reason(reason)}
    return {"action": "done"}


def _from_keywords(text: str) -> Optional[dict[str, Any]]:
    """Very conservative fallback: only unambiguous terminal verdicts."""
    low = text.lower().strip()
    if "{" in text:
        return None
    if re.search(r"\btask\s+(is\s+)?(complete|done|finished)\b|\bdone\b", low):
        # Only trust a bare "done"/"task complete" when the reply is short and
        # contains no other action verbs.
        if not re.search(r"\bclick\b|\btype\b|\bscroll\b", low) and len(low) < 200:
            return {"action": "done"}
    if re.search(r"\bstop\b|\babort\b|\bcannot\s+(continue|proceed)\b", low):
        return {
            "action": "stop",
            "reason": low[:120],
            "reason_category": normalize_stop_reason(low),
        }
    return None


# --- public API --------------------------------------------------------------------

def parse_action(text: str) -> Optional[dict[str, Any]]:
    """Parse raw model output into an action dict, or None if unparseable."""
    if not text or not text.strip():
        return None
    cleaned = _strip_fences(text)

    block = _first_balanced_json(cleaned)
    if block is not None:
        try:
            obj = json.loads(block)
            if isinstance(obj, dict):
                validated = _validate(obj)
                if validated is not None:
                    return validated
        except (json.JSONDecodeError, ValueError):
            pass

    fn = _from_function_call(cleaned)
    if fn is not None:
        return fn

    return _from_keywords(cleaned)