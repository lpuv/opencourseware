"""What the tools hand back to the model."""

from __future__ import annotations

from pydantic import BaseModel

from ocw_mcp.classify import Kind


class ProblemItem(BaseModel):
    """One problem set or exam file on OCW."""

    id: str
    course_number: str
    course_title: str
    term: str
    title: str
    kind: Kind
    contains_solutions: bool
    url: str


class SolutionCandidate(BaseModel):
    """A solution file that might belong to a given problem."""

    id: str
    title: str
    url: str


class SearchResult(BaseModel):
    """Search or listing results, with a note for the model when there's nothing to show."""

    items: list[ProblemItem]
    note: str | None = None
