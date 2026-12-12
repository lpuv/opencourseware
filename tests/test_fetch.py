from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from ocw_mcp import fetch
from ocw_mcp.fetch import Fetcher, NotAPdf, extract, page_count, parse_pages
from ocw_mcp.ids import ItemId
from ocw_mcp.learn import UpstreamError

from .conftest import FIXTURES, Recorder

PS6 = ItemId(3551, "18-307-integral-equations-spring-2006", "ps_6")
PS6_PDF = "https://ocw.mit.edu/courses/18-307-integral-equations-spring-2006/fba4a2c834188d7ac9e417d37d7fdcb2_ps_6.pdf"


def ocw_route(data_json: str | dict | None = "data_ps_6.json"):
    def route(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/data.json"):
            if data_json is None:
                return httpx.Response(404)
            body = (
                data_json
                if isinstance(data_json, dict)
                else json.loads((FIXTURES / data_json).read_text())
            )
            return httpx.Response(200, json=body)
        if url == PS6_PDF:
            return httpx.Response(200, content=(FIXTURES / "text.pdf").read_bytes())
        return httpx.Response(404)

    return route


def make_fetcher(tmp_path: Path, route) -> tuple[Fetcher, Recorder]:
    recorder = Recorder(route)
    return Fetcher(httpx.AsyncClient(transport=httpx.MockTransport(recorder)), tmp_path), recorder


async def test_resolve_ps6(tmp_path: Path) -> None:
    fetcher, _ = make_fetcher(tmp_path, ocw_route())
    resolved = await fetcher.resolve(PS6)
    assert resolved.pdf_url == PS6_PDF
    assert "by-nc-sa" in resolved.license


async def test_resolve_non_pdf(tmp_path: Path) -> None:
    fetcher, _ = make_fetcher(tmp_path, ocw_route("data_zip.json"))
    with pytest.raises(NotAPdf, match=PS6.page_url()):
        await fetcher.resolve(PS6)


async def test_resolve_missing_file(tmp_path: Path) -> None:
    fetcher, _ = make_fetcher(tmp_path, ocw_route(None))
    with pytest.raises(UpstreamError):
        await fetcher.resolve(PS6)


@pytest.mark.parametrize(
    "file", ["https://evil.example/x.pdf", "//evil.example/x.pdf", "/elsewhere/x.pdf"]
)
async def test_resolve_rejects_foreign_file(tmp_path: Path, file: str) -> None:
    data = json.loads((FIXTURES / "data_ps_6.json").read_text()) | {"file": file}
    fetcher, _ = make_fetcher(tmp_path, ocw_route(data))
    with pytest.raises(UpstreamError):
        await fetcher.resolve(PS6)


async def test_pdf_cached(tmp_path: Path) -> None:
    fetcher, recorder = make_fetcher(tmp_path, ocw_route())
    first = await fetcher.pdf_path(PS6)
    second = await fetcher.pdf_path(PS6)
    assert first == second == tmp_path / "pdf" / PS6.course_slug / "ps_6.pdf"
    assert sum(1 for r in recorder.requests if str(r.url) == PS6_PDF) == 1


async def test_pdf_too_big(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "MAX_PDF_BYTES", 1000)
    fetcher, _ = make_fetcher(tmp_path, ocw_route())
    with pytest.raises(UpstreamError, match="too large"):
        await fetcher.pdf_path(PS6)
    assert not list(tmp_path.rglob("*.pdf"))


def test_extract_text() -> None:
    result = extract(FIXTURES / "text.pdf", None)
    assert result.kind == "text"
    assert "Integral Equations" in result.text
    assert (result.first, result.last, result.total, result.truncated) == (1, 2, 2, False)


def test_extract_force_images() -> None:
    assert extract(FIXTURES / "text.pdf", None, mode="images").kind == "images"


def test_extract_text_mode_never_falls_back() -> None:
    assert extract(FIXTURES / "scanned.pdf", None, mode="text").kind == "text"


def test_extract_scanned() -> None:
    result = extract(FIXTURES / "scanned.pdf", None)
    assert result.kind == "images"
    assert len(result.images) == 2
    assert all(img.startswith(b"\x89PNG") for img in result.images)


def test_page_count() -> None:
    assert page_count(FIXTURES / "scanned7.pdf") == 7


def test_page_range_ok() -> None:
    assert parse_pages("2-3", 5) == (2, 3)
    assert parse_pages("4", 5) == (4, 4)
    assert parse_pages(" 1 - 2 ", 5) == (1, 2)
    assert parse_pages(None, 5) is None


@pytest.mark.parametrize("bad", ["0", "6", "3-2", "a", "1-9"])
def test_page_range_bad(bad: str) -> None:
    with pytest.raises(ValueError, match="5 pages"):
        parse_pages(bad, 5)


def test_images_capped() -> None:
    result = extract(FIXTURES / "scanned7.pdf", None)
    assert len(result.images) == 5
    assert (result.first, result.last, result.total, result.truncated) == (1, 5, 7, True)


def test_images_range() -> None:
    result = extract(FIXTURES / "scanned7.pdf", (6, 7))
    assert len(result.images) == 2
    assert (result.first, result.last, result.truncated) == (6, 7, False)


def test_text_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "MAX_TEXT_CHARS", 100)
    result = extract(FIXTURES / "text.pdf", None)
    assert len(result.text) <= 100
    assert result.truncated


async def test_pdf_not_pdf_bytes_not_cached(tmp_path: Path) -> None:
    def html(request: httpx.Request) -> httpx.Response:
        if str(request.url) == PS6_PDF:
            return httpx.Response(200, text="<html>maintenance</html>")
        return ocw_route()(request)

    fetcher, _ = make_fetcher(tmp_path, html)
    with pytest.raises(UpstreamError, match="isn't a PDF"):
        await fetcher.pdf_path(PS6)
    assert not list(tmp_path.rglob("*.pdf"))
    fetcher, _ = make_fetcher(tmp_path, ocw_route())
    assert (await fetcher.pdf_path(PS6)).read_bytes().startswith(b"%PDF")


async def test_resolve_non_dict(tmp_path: Path) -> None:
    fetcher, _ = make_fetcher(tmp_path, lambda r: httpx.Response(200, json=[1, 2]))
    with pytest.raises(UpstreamError, match="unreadable"):
        await fetcher.resolve(PS6)


async def test_cache_ignores_run_id(tmp_path: Path) -> None:
    fetcher, recorder = make_fetcher(tmp_path, ocw_route())
    await fetcher.pdf_path(PS6)
    other = ItemId(999999999, PS6.course_slug, PS6.resource)
    assert await fetcher.pdf_path(other) == await fetcher.pdf_path(PS6)
    assert sum(1 for r in recorder.requests if str(r.url) == PS6_PDF) == 1


def test_extract_scanned_auto_is_cheap(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    real = fetch._run

    def counting(*args):
        calls.append(str(args[0]))
        return real(*args)

    monkeypatch.setattr(fetch, "_run", counting)
    result = extract(FIXTURES / "scanned7.pdf", None, total=7)
    assert result.kind == "images"
    assert calls.count("pdfinfo") == 0
    assert calls.count("pdftotext") <= 1


def test_extract_text_single_call(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    real = fetch._run

    def counting(*args):
        calls.append(str(args[0]))
        return real(*args)

    monkeypatch.setattr(fetch, "_run", counting)
    result = extract(FIXTURES / "text.pdf", None, mode="text")
    assert "--- page 2 ---" in result.text
    assert calls.count("pdftotext") == 1
