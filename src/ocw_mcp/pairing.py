"""Find the solution file that goes with a problem, within the same course run.

OCW has no explicit link between the two, so names are compared after
stripping the markers courses use: `ps_6`/`ps_6_sol`, `ex3`/`ex3s`,
`ps9_s34q`/`ps9_s34s`, `ses2-8prob`/`ses2-8sol`, `week8_pdf`/`week8-qa_pdf`,
and titles like "Exam 3"/"Exam 3 solutions". Anything short of one exact
match returns every candidate so the model can choose rather than guess.
"""

from __future__ import annotations

import re

from ocw_mcp.classify import Kind
from ocw_mcp.ids import InvalidId, ItemId, item_id_from_result
from ocw_mcp.learn import LearnClient, to_item
from ocw_mcp.models import ProblemItem, SolutionCandidate

_SOLUTION_FEATURE: dict[str, str] = {
    "exam": "Exam Solutions",
    "problem_set": "Problem Set Solutions",
}

_PDF_SUFFIX = re.compile(r"[-_]?pdf$")
_MARKER = re.compile(r"[-_.]?(soln|sol|solutions?|answers|qa|prob|probs|problems?|questions?)$")
_DIGIT_MARKER = re.compile(r"(\d)[sq]$")
# split problem sets (ps3a, ps3b) usually share one solution file (ps3s)
_PART_SUFFIX = re.compile(r"(\d)[a-d]$")
_TITLE_WORDS = re.compile(r"\b(solutions?|soln|problems?|answers|with)\b")


def _norm_resource(name: str) -> str:
    name = _PDF_SUFFIX.sub("", name.lower())
    name = _DIGIT_MARKER.sub(r"\1", _MARKER.sub("", name))
    return re.sub(r"[-_.\s]", "", name)


def _norm_title(title: str) -> str:
    title = re.sub(r"\.pdf$", "", title.lower())
    return re.sub(r"[^a-z0-9]", "", _TITLE_WORDS.sub("", title))


def _natural_key(s: str) -> list[int | str]:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", s.lower())]


def match_solution(
    problem: ItemId, problem_title: str, solutions: list[SolutionCandidate]
) -> SolutionCandidate | list[SolutionCandidate]:
    """One confident match, or every candidate when there isn't exactly one."""
    target = _norm_resource(problem.resource)
    by_name = [c for c in solutions if _norm_resource(c.id.rsplit("/", 1)[1]) == target]
    if len(by_name) == 1:
        return by_name[0]
    whole = _PART_SUFFIX.sub(r"\1", target)
    if not by_name and whole != target:
        by_part = [c for c in solutions if _norm_resource(c.id.rsplit("/", 1)[1]) == whole]
        if len(by_part) == 1:
            return by_part[0]
    title = _norm_title(problem_title)
    by_title = [c for c in solutions if title and _norm_title(c.title) == title]
    if len(by_title) == 1:
        return by_title[0]
    return solutions


async def find_solution(
    learn: LearnClient, item: ItemId, title: str, kind: Kind
) -> SolutionCandidate | list[SolutionCandidate]:
    candidates: list[SolutionCandidate] = []
    for result in await learn.run_files(item.run_id, _SOLUTION_FEATURE[kind]):
        try:
            sol = item_id_from_result(result["run_id"], result.get("key", ""))
        except (InvalidId, KeyError, TypeError, ValueError):
            continue
        candidates.append(
            SolutionCandidate(id=sol.encode(), title=result.get("title") or "", url=sol.page_url())
        )
    return match_solution(item, title, candidates)


async def list_course(learn: LearnClient, run_id: int) -> list[ProblemItem]:
    """Every problem set and exam in one course run, solutions left out."""
    seen: dict[str, ProblemItem] = {}
    for feature in ("Problem Sets", "Exams"):
        for result in await learn.run_files(run_id, feature):
            item = to_item(result)
            if item:
                seen.setdefault(item.id, item)
    return sorted(seen.values(), key=lambda i: (i.kind, _natural_key(i.title)))
