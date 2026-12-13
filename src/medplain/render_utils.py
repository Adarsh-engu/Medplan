"""Shared cleanup for patient-facing render output."""

import re

_SEGMENT_CITATION = re.compile(r"\[\s*S\d+(?:\s*,\s*S\d+)*\s*\]", re.IGNORECASE)


def strip_segment_citations(text: str) -> str:
    """Remove source-segment citations without changing the underlying plan."""
    without_citations = _SEGMENT_CITATION.sub(" ", text)
    lines = []
    for line in without_citations.splitlines():
        indentation = re.match(r"[ \t]*", line).group(0)
        content = line[len(indentation) :]
        content = re.sub(r"[ \t]+([.,!?;:])", r"\1", content)
        content = re.sub(r"[ \t]{2,}", " ", content).rstrip()
        lines.append(indentation + content)
    return "\n".join(lines)
