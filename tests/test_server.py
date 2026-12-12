from __future__ import annotations

import base64
from pathlib import Path

import httpx
import pytest
from mcp import Client

from ocw_mcp.fetch import Fetcher
from ocw_mcp.learn import LearnClient
from ocw_mcp.server import LICENSE_LINE, build_server

from .conftest import FIXTURES, Recorder, learn_route
from .test_fetch import PS6, ocw_route

PS6_ID = PS6.encode()


def make_client(tmp_path: Path, ocw=None) -> tuple[Client, Recorder]:
    ocw = ocw or ocw_route()

    def route(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.learn.mit.edu":
            return learn_route(request)
        return ocw(request)

    recorder = Recorder(route)
    http = httpx.AsyncClient(transport=httpx.MockTransport(recorder))
    server = build_server(LearnClient(http), Fetcher(http, tmp_path))
    return Client(server), recorder


async def test_lists_four_tools(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    async with client as c:
        tools = (await c.list_tools()).tools
    assert {t.name for t in tools} == {
        "search_problems",
        "get_problem",
        "get_solution",
        "list_course_problems",
    }
    assert all(t.annotations.read_only_hint for t in tools)


async def test_instructions_mention_solutions(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    async with client as c:
        assert "only call get_solution after" in c.instructions


async def test_search_tool(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    async with client as c:
        result = await c.call_tool(
            "search_problems", {"topic": "eigenvalues", "kind": "problem_sets"}
        )
    items = result.structured_content["items"]
    assert items
    assert not any("sol" in i["title"].lower() and not i["contains_solutions"] for i in items)


async def test_search_tool_empty_says_so(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    async with client as c:
        result = await c.call_tool(
            "search_problems", {"topic": "only solutions", "kind": "problem_sets"}
        )
    assert not result.is_error
    assert result.structured_content["items"] == []
    assert "No problem sets matched 'only solutions'" in result.structured_content["note"]


async def test_get_problem_text(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    async with client as c:
        result = await c.call_tool("get_problem", {"id": PS6_ID, "format": "text"})
    header, body = result.content[0].text, result.content[1]
    assert LICENSE_LINE in header
    assert PS6.page_url() in header
    assert "Pages 1–2 of 2" in header
    assert body.type == "text" and "Integral Equations" in body.text


async def test_get_problem_images(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    async with client as c:
        result = await c.call_tool("get_problem", {"id": PS6_ID, "format": "images", "pages": "2"})
    assert [b.type for b in result.content] == ["text", "image"]
    assert result.content[1].mime_type == "image/png"
    assert "Pages 2–2 of 2" in result.content[0].text


async def test_get_problem_pdf_format(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    async with client as c:
        result = await c.call_tool("get_problem", {"id": PS6_ID, "format": "pdf"})
    resource = result.content[1].resource
    assert resource.mime_type == "application/pdf"
    assert base64.b64decode(resource.blob).startswith(b"%PDF")


async def test_get_problem_truncation_hint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ocw_mcp import fetch

    monkeypatch.setattr(fetch, "MAX_TEXT_CHARS", 1500)
    client, _ = make_client(tmp_path)
    async with client as c:
        result = await c.call_tool("get_problem", {"id": PS6_ID, "format": "text"})
    assert 'pages="2-2"' in result.content[0].text


async def test_get_problem_bad_id(tmp_path: Path) -> None:
    client, recorder = make_client(tmp_path)
    async with client as c:
        result = await c.call_tool("get_problem", {"id": "1:../x"})
    assert result.is_error
    assert "Invalid id" in result.content[0].text
    assert recorder.requests == []


async def test_get_problem_bad_pages(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    async with client as c:
        result = await c.call_tool("get_problem", {"id": PS6_ID, "pages": "9"})
    assert result.is_error
    assert "2 pages" in result.content[0].text


async def test_get_problem_upstream_down(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path, ocw=lambda r: httpx.Response(503))
    async with client as c:
        result = await c.call_tool("get_problem", {"id": PS6_ID})
        assert result.is_error
        assert "OCW returned HTTP 503" in result.content[0].text
        again = await c.call_tool("search_problems", {"topic": "eigenvalues"})
        assert not again.is_error


async def test_get_solution_candidates(tmp_path: Path) -> None:
    data = {
        "file": "/courses/18-06sc-linear-algebra-fall-2011/x.pdf",
        "file_type": "application/pdf",
        "title": "Unit review",
        "learning_resource_types": ["Exams"],
        "license": "",
    }

    def ocw(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=data)

    client, _ = make_client(tmp_path, ocw=ocw)
    async with client as c:
        result = await c.call_tool(
            "get_solution", {"id": "3434:18-06sc-linear-algebra-fall-2011/unit-review"}
        )
    text = result.content[0].text
    assert not result.is_error
    assert "3434:18-06sc-linear-algebra-fall-2011/mit18_06scf11_ex1s" in text
    assert "get_problem" in text


async def test_list_course_problems_bad_id(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path)
    async with client as c:
        result = await c.call_tool("list_course_problems", {"course_id": "abc"})
    assert result.is_error


async def test_get_problem_unreadable_cached_pdf(tmp_path: Path) -> None:
    cached = tmp_path / "pdf" / PS6.course_slug / "ps_6.pdf"
    cached.parent.mkdir(parents=True)
    cached.write_bytes(b"%PDF-1.4 garbage")
    client, _ = make_client(tmp_path)
    async with client as c:
        result = await c.call_tool("get_problem", {"id": PS6_ID})
        assert result.is_error
        assert "Couldn't read the PDF" in result.content[0].text
        assert not cached.exists()
        again = await c.call_tool("get_problem", {"id": PS6_ID, "format": "text"})
        assert not again.is_error


async def test_get_solution_combined_file(tmp_path: Path) -> None:
    data = {
        "file": "/courses/18-06sc-linear-algebra-fall-2011/x.pdf",
        "file_type": "application/pdf",
        "title": "Part I Problems and Solutions",
        "learning_resource_types": ["Problem Sets", "Problem Set Solutions"],
        "license": "",
    }
    client, _ = make_client(tmp_path, ocw=lambda r: httpx.Response(200, json=data))
    async with client as c:
        result = await c.call_tool(
            "get_solution", {"id": "3434:18-06sc-linear-algebra-fall-2011/part1"}
        )
    assert "solutions are included in this file" in result.content[0].text


async def test_get_solution_notes_partial_coverage(tmp_path: Path) -> None:
    pdf = (FIXTURES / "text.pdf").read_bytes()

    def ocw(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("data.json"):
            name = request.url.path.split("/")[-2]
            return httpx.Response(
                200,
                json={
                    "file": f"/courses/18-06sc-linear-algebra-fall-2011/{name}.pdf",
                    "file_type": "application/pdf",
                    "title": f"{name}.pdf",
                    "learning_resource_types": ["Exams"],
                    "license": "",
                },
            )
        return httpx.Response(200, content=pdf)

    client, _ = make_client(tmp_path, ocw=ocw)
    async with client as c:
        result = await c.call_tool(
            "get_solution",
            {"id": "3434:18-06sc-linear-algebra-fall-2011/mit18_06scf11_ex3", "format": "text"},
        )
    header = result.content[0].text
    assert "mit18_06scf11_ex3s.pdf" in header
    assert "may not cover every part" in header
