"""Find an OCW resource's PDF, cache it on disk, and turn it into text or page images."""

from __future__ import annotations

import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import httpx

from ocw_mcp.ids import OCW_BASE, ItemId
from ocw_mcp.learn import UpstreamError

MAX_PDF_BYTES = 50 * 1024 * 1024
MAX_TEXT_CHARS = 60_000
MAX_IMAGE_PAGES = 5
IMAGE_DPI = 110
# fewer non-whitespace characters per page than this means there's no real text layer
SCANNED_CHARS_PER_PAGE = 50

ExtractMode = Literal["auto", "text", "images"]


class NotAPdf(UpstreamError):
    """The resource exists but its file isn't a PDF (zip, video, html...)."""


@dataclass(slots=True)
class ResolvedFile:
    pdf_url: str
    title: str
    parent_title: str
    license: str
    feature_types: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Extracted:
    kind: Literal["text", "images"]
    text: str | None
    images: list[bytes] = field(default_factory=list)
    first: int = 1
    last: int = 1
    total: int = 1
    truncated: bool = False


def _run(*args: str | Path) -> bytes:
    return subprocess.run(
        [str(a) for a in args], check=True, capture_output=True, timeout=60
    ).stdout


class Fetcher:
    def __init__(self, http: httpx.AsyncClient, cache_dir: Path) -> None:
        self.http = http
        self.cache_dir = cache_dir

    async def resolve(self, item: ItemId) -> ResolvedFile:
        """Read the resource's data.json to find the file it points at."""
        try:
            response = await self.http.get(item.data_json_url())
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as e:
            raise UpstreamError(
                f"OCW returned HTTP {e.response.status_code} for {item.page_url()}"
            ) from e
        except httpx.HTTPError as e:
            raise UpstreamError(f"OCW could not be reached ({type(e).__name__})") from e
        except ValueError as e:
            raise UpstreamError(f"OCW sent unreadable metadata for {item.page_url()}") from e

        file = data.get("file") or ""
        if data.get("file_type") != "application/pdf" or not file.endswith(".pdf"):
            raise NotAPdf(
                f"This resource is not a PDF ({data.get('file_type') or 'unknown type'}); "
                f"link it instead: {item.page_url()}"
            )
        # only follow files inside the same course on ocw.mit.edu
        if not file.startswith(f"/courses/{item.course_slug}/") or ".." in file or "//" in file:
            raise UpstreamError(f"OCW metadata points outside the course for {item.page_url()}")
        return ResolvedFile(
            pdf_url=OCW_BASE + file,
            title=data.get("title") or item.resource,
            parent_title=data.get("parent_title") or "",
            license=data.get("license") or "",
            feature_types=list(data.get("learning_resource_types") or []),
        )

    async def pdf_path(self, item: ItemId, resolved: ResolvedFile | None = None) -> Path:
        """The PDF on disk, downloading it the first time."""
        path = self.cache_dir / "pdf" / str(item.run_id) / item.course_slug / f"{item.resource}.pdf"
        if path.exists():
            return path
        resolved = resolved or await self.resolve(item)
        path.parent.mkdir(parents=True, exist_ok=True)
        # write to a temp file and rename, so a failed download never looks cached
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            try:
                async with self.http.stream("GET", resolved.pdf_url) as response:
                    response.raise_for_status()
                    size = 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > MAX_PDF_BYTES:
                            raise UpstreamError(
                                f"The PDF is too large to fetch ({MAX_PDF_BYTES // 2**20} MB max); "
                                f"open it directly: {item.page_url()}"
                            )
                        tmp.write(chunk)
            except BaseException as e:
                tmp.close()
                tmp_path.unlink(missing_ok=True)
                if isinstance(e, httpx.HTTPError):
                    raise UpstreamError(
                        f"Downloading the PDF from OCW failed ({type(e).__name__})"
                    ) from e
                raise
        tmp_path.replace(path)
        return path


def page_count(pdf: Path) -> int:
    match = re.search(rb"^Pages:\s+(\d+)", _run("pdfinfo", pdf), re.MULTILINE)
    if not match:
        raise UpstreamError("Couldn't read the PDF's page count")
    return int(match[1])


def parse_pages(s: str | None, total: int) -> tuple[int, int] | None:
    """Parse `"3"` or `"2-4"` against a page count; None means the whole file."""
    if s is None:
        return None
    match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", s)
    if match:
        first = int(match[1])
        last = int(match[2] or first)
        if 1 <= first <= last <= total:
            return first, last
    raise ValueError(f"Invalid page range {s!r}: the file has {total} pages")


def _page_text(pdf: Path, page: int) -> str:
    return (
        _run("pdftotext", "-layout", "-f", page, "-l", page, pdf, "-")
        .decode("utf-8", "replace")
        .strip("\f\n")
    )


def _render(pdf: Path, first: int, last: int) -> list[bytes]:
    with tempfile.TemporaryDirectory() as tmp:
        _run("pdftoppm", "-png", "-r", IMAGE_DPI, "-f", first, "-l", last, pdf, Path(tmp) / "p")
        return [p.read_bytes() for p in sorted(Path(tmp).glob("p-*.png"))]


def _images(pdf: Path, first: int, last: int, total: int) -> Extracted:
    capped = min(last, first + MAX_IMAGE_PAGES - 1)
    return Extracted(
        kind="images",
        text=None,
        images=_render(pdf, first, capped),
        first=first,
        last=capped,
        total=total,
        truncated=capped < last,
    )


def extract(pdf: Path, pages: tuple[int, int] | None, mode: ExtractMode = "auto") -> Extracted:
    """Text for the given pages, or page images when asked or when there's no text layer."""
    total = page_count(pdf)
    first, last = pages or (1, total)
    if mode == "images":
        return _images(pdf, first, last, total)

    chunks: list[str] = []
    used = 0
    shown = first - 1
    truncated = False
    for page in range(first, last + 1):
        chunk = f"--- page {page} ---\n{_page_text(pdf, page)}\n"
        if used + len(chunk) > MAX_TEXT_CHARS:
            if not chunks:
                chunks.append(chunk[:MAX_TEXT_CHARS])
                shown = page
            truncated = True
            break
        chunks.append(chunk)
        used += len(chunk)
        shown = page

    text = "".join(chunks)
    if mode == "auto" and not truncated:
        body = re.sub(r"--- page \d+ ---|\s", "", text)
        if len(body) < SCANNED_CHARS_PER_PAGE * (last - first + 1):
            return _images(pdf, first, last, total)
    return Extracted(
        kind="text", text=text, first=first, last=shown, total=total, truncated=truncated
    )
