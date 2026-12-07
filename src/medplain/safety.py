"""Shared safety-cue detection for discharge-summary segments."""

import re

SAFETY_CUE = re.compile(
    r"\b(?:call|seek|urgent|emergency|avoid|do\s+not|stop|warning|chest\s+pain|bleeding)\b",
    re.IGNORECASE,
)
