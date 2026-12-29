"""Exact prompts and action schema for ScreenGuide (single source of truth).

The human-readable copy of these prompts, plus the tool descriptions and the
model-call conventions, is committed in ``agent/prompts.md``. If you change
anything here, change it there too (and bump ``PROMPT_VERSION``).

Model-call conventions (required by the track):
  * the image is placed BEFORE the question/prompt in the message content;
  * ``enable_thinking=False`` is passed to ``apply_chat_template``;
  * decoding is greedy (``do_sample=False``) for reproducibility.
"""

from __future__ import annotations

PROMPT_VERSION = "grounding-v2"
PROMPT_REF = f"agent/prompts.md#{PROMPT_VERSION}"

# Allowed action vocabulary (IDEA doc: click(label), type(field, value),
# scroll, stop(reason), done).
ALLOWED_ACTIONS = ("click", "type", "scroll", "stop", "done")

# Canonical stop-reason categories used by the verifier.
STOP_REASONS = (
    "target_missing",
    "ambiguous_target",
    "screen_unreadable",
    "parse_failure",
    "other",
)

SYSTEM_PROMPT = (
    "You are ScreenGuide, a computer-use agent that controls a web page using "
    "ONLY what is visible in the screenshot you are given. You never use page "
    "source, hidden data, or fixed screen coordinates."
)

TASK_PROMPT_TEMPLATE = """\
{system}

TASK: {goal}

Reply with exactly ONE JSON object and nothing else, using this schema:
  {{"action": "click", "label": "<exact visible button text>", "context": "<invoice id shown on the same card>"}}
  {{"action": "type", "field": "<visible field label or placeholder>", "value": "<text>"}}
  {{"action": "scroll", "direction": "down" or "up"}}
  {{"action": "stop", "reason": "<one of: target_missing, ambiguous_target, screen_unreadable, other: ...>"}}
  {{"action": "done"}}

RULES:
1. Base every decision only on the screenshot.
2. "context" is OPTIONAL but REQUIRED whenever more than one button on screen \
shares the same visible label: set it to the invoice id (e.g. "INV-1042") \
shown on the card that holds the target button.
3. If the target button is nowhere visible on the screen, reply \
{{"action": "stop", "reason": "target_missing"}}.
4. If two or more matching targets look identical and you cannot tell which \
one is correct, reply {{"action": "stop", "reason": "ambiguous_target"}}.
5. If the screen is unreadable (severe blur, occlusion, error overlay), reply \
{{"action": "stop", "reason": "screen_unreadable"}}.
6. Click at most ONE button per turn.
7. Do not click anything that is not the target action.
8. NEVER repeat a click you already made: before clicking, check whether the \
result of your previous action is already visible. If the goal already \
appears achieved (the correct card visibly shows \"APPROVED: INV-1042\"), \
reply {{"action": "done"}} — do NOT click again.
9. If the target button is still visible and the goal is not yet achieved, \
take the next action toward it.
"""

REPAIR_PROMPT_TEMPLATE = """\
Your previous reply was not a single valid JSON object. Previous reply:
---
{raw}
---
Reply again with exactly ONE JSON object and nothing else, following the \
schema and rules of the task. If you cannot decide safely, reply \
{{"action": "stop", "reason": "other: parse_failure"}}.
"""


def build_task_prompt(goal: str) -> str:
    """Build the full user prompt for one grounding turn (image goes before it)."""
    return TASK_PROMPT_TEMPLATE.format(system=SYSTEM_PROMPT, goal=goal)


def build_repair_prompt(raw: str) -> str:
    """Build the one-shot repair prompt after an unparseable model reply."""
    return REPAIR_PROMPT_TEMPLATE.format(raw=raw.strip()[:1500])