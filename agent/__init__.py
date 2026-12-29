"""ScreenGuide agent package (VisionPsy hackathon, Track 02 - Computer use).

Modules
-------
prompts.py   Exact prompts + action schema (single source of truth).
model.py     VisionPsy2 backend (real model) + mock-policy backend (test double).
parser.py    Robust parsing of model output into structured actions.
executor.py  Playwright-based action execution (no fixed coordinates).
runner.py    Agent loop: screenshot -> model -> parse -> execute -> trace.
"""