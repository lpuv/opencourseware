from __future__ import annotations

import httpx
import pytest

from ocw_mcp.learn import LearnClient, UpstreamError, make_http

from .conftest import Recorder


async def test_search_filters_solutions(http: httpx.AsyncClient) -> None:
    items = await LearnClient(http).search("eigenvalues", "problem_sets", 25)
    for item in items:
        if not item.contains_solutions:
            assert "sol" not in item.title.lower()
    ps6 = next(i for i in items if i.title == "ps_6.pdf")
    assert ps6.id == "3551:18-307-integral-equations-spring-2006/ps_6"
    assert ps6.term == "Spring 2006"
    assert ps6.kind == "problem_set"
    assert (
        ps6.url
        == "https://ocw.mit.edu/courses/18-307-integral-equations-spring-2006/resources/ps_6/"
    )


async def test_search_flags_combined(http: httpx.AsyncClient) -> None:
    items = await LearnClient(http).search("eigenvalues", "problem_sets", 25)
    combined = [i for i in items if i.contains_solutions]
    assert [i.title for i in combined] == ["18.03SCF11 text: Part I Problems and Solutions"]


async def test_search_platform_filter(http: httpx.AsyncClient) -> None:
    items = await LearnClient(http).search("eigenvalues", "both", 25)
    assert all(i.url.startswith("https://ocw.mit.edu/") for i in items)


async def test_search_both_merges(http: httpx.AsyncClient, recorder: Recorder) -> None:
    items = await LearnClient(http).search("eigenvalues", "both", 25)
    assert {i.kind for i in items} == {"problem_set", "exam"}
    assert len({i.id for i in items}) == len(items) <= 25
    assert len(recorder.requests) == 2


async def test_search_overfetch(http: httpx.AsyncClient, recorder: Recorder) -> None:
    await LearnClient(http).search("eigenvalues", "problem_sets", 10)
    assert recorder.requests[0].url.params["limit"] == "40"
    assert recorder.requests[0].url.params["offered_by"] == "ocw"


async def test_search_limit_clamped(http: httpx.AsyncClient) -> None:
    assert len(await LearnClient(http).search("eigenvalues", "problem_sets", 500)) <= 25
    assert len(await LearnClient(http).search("eigenvalues", "problem_sets", 0)) == 1


async def test_search_all_solutions_returns_empty(http: httpx.AsyncClient) -> None:
    assert await LearnClient(http).search("only solutions", "problem_sets", 10) == []


@pytest.mark.parametrize(
    "respond",
    [
        lambda r: httpx.Response(503),
        lambda r: (_ for _ in ()).throw(httpx.ConnectTimeout("slow", request=r)),
        lambda r: httpx.Response(200, text="<html>"),
    ],
)
async def test_search_api_error_is_tool_error(respond) -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    with pytest.raises(UpstreamError, match="MIT Learn"):
        await LearnClient(http).search("eigenvalues", "both", 5)


async def test_run_files(http: httpx.AsyncClient, recorder: Recorder) -> None:
    files = await LearnClient(http).run_files(3434, "Exam Solutions")
    assert [f["title"] for f in files] == [
        "MIT18_06SCF11_ex1s.pdf",
        "MIT18_06SCF11_ex2s.pdf",
        "MIT18_06SCF11_ex3s.pdf",
        "MIT18_06SCF11_final_exs.pdf",
    ]
    assert recorder.requests[0].url.params["run_id"] == "3434"


def test_make_http_user_agent() -> None:
    assert (
        make_http().headers["user-agent"]
        == "ocw-practice-mcp/0.1 (+https://github.com/lpuv/opencourseware)"
    )
