"""Tell problems apart from solutions.

MIT's tags can't do it alone: pure solution files are usually tagged both
`Problem Sets` and `Problem Set Solutions`, exactly like combined
"problems and solutions" files. So a solution tag plus the title decides,
and when unsure we treat the file as a solution, since hiding a combined file
costs less than leaking an answer.
"""

from __future__ import annotations

import re
from typing import Literal

Kind = Literal["problem_set", "exam"]

_COMBINED_RE = re.compile(r"problems?\s+(and|&)\s+solutions?|\bwith\s+solutions?\b", re.IGNORECASE)


def _has_solution_tag(feature_types: list[str]) -> bool:
    return any(t.endswith("Solutions") for t in feature_types)


def contains_solutions(title: str, feature_types: list[str]) -> bool:
    """A solution-tagged file whose title says it holds both problems and answers."""
    return _has_solution_tag(feature_types) and bool(_COMBINED_RE.search(title))


def is_solution_file(title: str, feature_types: list[str]) -> bool:
    """True when the file should be kept out of search results as a solution."""
    if not _has_solution_tag(feature_types):
        return False
    return not contains_solutions(title, feature_types)


def kind_of(feature_types: list[str]) -> Kind | None:
    if any(t.startswith("Exam") for t in feature_types):
        return "exam"
    if any(t.startswith("Problem Set") for t in feature_types):
        return "problem_set"
    return None
