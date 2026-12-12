from __future__ import annotations

import json

import httpx
import pytest

from ocw_mcp.ids import ItemId
from ocw_mcp.learn import LearnClient
from ocw_mcp.models import SolutionCandidate
from ocw_mcp.pairing import find_solution, list_course, match_solution

from .conftest import FIXTURES, Recorder


def cand(resource: str, title: str = "", slug: str = "c") -> SolutionCandidate:
    item = ItemId(1, slug, resource)
    return SolutionCandidate(id=item.encode(), title=title or resource, url=item.page_url())


def problem(resource: str) -> ItemId:
    return ItemId(1, "c", resource)


@pytest.mark.parametrize(
    "prob,title,expected,others",
    [
        (
            "mit18_06scf11_ex3",
            "MIT18_06SCF11_ex3.pdf",
            "mit18_06scf11_ex3s",
            ["mit18_06scf11_ex1s", "mit18_06scf11_final_exs"],
        ),
        ("ps_6", "ps_6.pdf", "ps_6_sol", ["ps_16_sol"]),
        (
            "mit18_06s10_exam3_s10",
            "Exam 3",
            "mit18_06s10_exam3_s10_soln",
            ["mit18_06s10_exam2_s10_soln"],
        ),
        (
            "mit18_06scf11_ses2-8prob",
            "MIT18_06SCF11_Ses2.8prob.pdf",
            "mit18_06scf11_ses2-8sol",
            ["mit18_06scf11_ses2-9sol"],
        ),
        (
            "mit18_03scf11_ps9_s34q",
            "MIT18_03SCF11_ps9_s34q.pdf",
            "mit18_03scf11_ps9_s34s",
            ["mit18_03scf11_ps9_ii_s34s"],
        ),
        (
            "mit18_03s10_ps7pdf",
            "MIT18_03S10_ps7.pdf",
            "mit18_03s10_ps7spdf",
            ["mit18_03s10_ps1spdf", "mit18_03s10_ps17spdf"],
        ),
        (
            "mites_1803_s24_probsect-week8_pdf",
            "ES.1803 S24: Recitation 08: Problems",
            "mites_1803_s24_probsect-week8-qa_pdf",
            ["mites_1803_s24_probsect-week13-qa_pdf"],
        ),
    ],
)
def test_match_confident(prob: str, title: str, expected: str, others: list[str]) -> None:
    candidates = [cand(r) for r in others] + [cand(expected)]
    assert match_solution(problem(prob), title, candidates) == cand(expected)


@pytest.mark.parametrize("prob", ["mit18_03s10_ps3a", "mit18_03s10_ps3b"])
def test_match_split_problem_set(prob: str) -> None:
    candidates = [cand("mit18_03s10_ps2s"), cand("mit18_03s10_ps3s"), cand("mit18_03s10_ps13s")]
    assert match_solution(problem(prob), f"{prob}.pdf", candidates) == cand("mit18_03s10_ps3s")


def test_match_by_title() -> None:
    candidates = [cand("a1", "Exam 2 solutions"), cand("b2", "Exam 3 solutions")]
    assert match_solution(problem("xyz"), "Exam 3", candidates) == cand("b2", "Exam 3 solutions")


def test_match_ambiguous_returns_candidates() -> None:
    candidates = [cand("mit18_03scf11_ps9_s34s"), cand("mit18_03scf11_ps9_ii_s34s")]
    assert (
        match_solution(problem("mit18_03scf11_ps9"), "MIT18_03SCF11_ps9.pdf", candidates)
        == candidates
    )


def test_match_no_candidates() -> None:
    assert match_solution(problem("ps_6"), "ps_6.pdf", []) == []


async def test_find_solution_uses_run(http: httpx.AsyncClient, recorder: Recorder) -> None:
    item = ItemId(3434, "18-06sc-linear-algebra-fall-2011", "mit18_06scf11_ex3")
    found = await find_solution(LearnClient(http), item, "MIT18_06SCF11_ex3.pdf", "exam")
    assert isinstance(found, SolutionCandidate)
    assert found.id == "3434:18-06sc-linear-algebra-fall-2011/mit18_06scf11_ex3s"
    params = recorder.requests[0].url.params
    assert (params["run_id"], params["content_feature_type"]) == ("3434", "Exam Solutions")


async def test_list_course() -> None:
    psets = json.loads((FIXTURES / "search_eigenvalues_psets.json").read_text())
    run = [r for r in psets["results"] if r["run_id"] == 2419]

    def route(request: httpx.Request) -> httpx.Response:
        if request.url.params["content_feature_type"] == "Problem Sets":
            return httpx.Response(200, json={"count": len(run), "results": run})
        return httpx.Response(200, json={"count": 0, "results": []})

    learn = LearnClient(httpx.AsyncClient(transport=httpx.MockTransport(route)))
    items = await list_course(learn, 2419)
    titles = [i.title for i in items]
    assert "MIT18_03SCF11_ps9_s34s.pdf" not in titles
    assert titles.index("MIT18_03SCF11_ps8_II_s33q.pdf") < titles.index(
        "MIT18_03SCF11_ps9_II_s34q.pdf"
    )


def test_natural_sort() -> None:
    from ocw_mcp import pairing

    assert sorted(["ps10", "ps2", "ps1"], key=pairing._natural_key) == ["ps1", "ps2", "ps10"]
