"""Resolve the code and repository roots for both supported layouts."""

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def code_root() -> Path:
    """Return the nearest directory containing pyproject.toml."""
    start = Path(__file__).resolve()
    for parent in start.parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    return start.parents[2]


@lru_cache(maxsize=1)
def repo_root() -> Path:
    """Return the nearest directory containing submission, or the code root."""
    start = Path(__file__).resolve()
    for parent in start.parents:
        if (parent / "submission").is_dir():
            return parent
    return code_root()
