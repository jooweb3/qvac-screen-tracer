"""Decoupled verification package.

``check_run.py`` is intentionally independent from the agent: it imports no
agent code, reads only the final page state (visible status text, activity
log, app state flags) plus the recorded action log, and renders a verdict.
"""