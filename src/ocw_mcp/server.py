"""The MCP server: tool definitions and the HTTP entrypoint."""

from __future__ import annotations

import argparse
import asyncio
import base64
import os
import subprocess
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import (
    BlobResourceContents,
    EmbeddedResource,
    ImageContent,
    TextContent,
    ToolAnnotations,
)
from pydantic import Field

from ocw_mcp.classify import contains_solutions, is_solution_file, kind_of
from ocw_mcp.fetch import Extracted, Fetcher, ResolvedFile, extract, page_count, parse_pages
from ocw_mcp.ids import InvalidId, ItemId, parse_item_id
from ocw_mcp.learn import LearnClient, SearchKind, UpstreamError, make_http
from ocw_mcp.models import SearchResult, SolutionCandidate
from ocw_mcp.pairing import find_solution, list_course

LICENSE_LINE = "License: CC BY-NC-SA 4.0 (MIT OpenCourseWare)"
MAX_PDF_PASSTHROUGH = 10 * 1024 * 1024

INSTRUCTIONS = (
    "Finds practice problems and exams from MIT OpenCourseWare by topic. Use it to give a "
    "learner extra practice on what their own course is covering. Search by topic, fetch a "
    "problem with get_problem, and only call get_solution after the learner has attempted the "
    "problem or asks for the answer. Always show the OCW link and the license line when "
    "presenting a problem."
)

Format = Literal["auto", "text", "images", "pdf"]
Block = TextContent | ImageContent | EmbeddedResource

_READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
_FORMAT_HELP = (
    "auto: text, or page images if the PDF is scanned. text: extracted text only (math symbols "
    "often come out garbled). images: page images, best for anything with equations. pdf: the "
    "original file, which not every client can read; fall back to images if it doesn't work."
)


def _header(item: ItemId, resolved: ResolvedFile, extracted: Extracted | None) -> str:
    lines = [
        resolved.title,
        f"Course: {item.course_slug}",
        f"OCW: {item.page_url()}",
        LICENSE_LINE,
    ]
    if extracted:
        lines.append(f"Pages {extracted.first}–{extracted.last} of {extracted.total}")
        if extracted.truncated:
            nxt = extracted.last + 1
            end = min(extracted.total, nxt + 4) if extracted.kind == "images" else extracted.total
            lines.append(f'More pages: call again with pages="{nxt}-{end}"')
    if is_solution_file(resolved.title, resolved.feature_types):
        lines.append("This is a solution file.")
    elif contains_solutions(resolved.title, resolved.feature_types):
        lines.append("This file includes solutions. Don't show them until the learner asks.")
    return "\n".join(lines)


class Tools:
    """The server's tool implementations, kept apart from MCP wiring so errors map in one place."""

    def __init__(self, learn: LearnClient, fetcher: Fetcher) -> None:
        self.learn = learn
        self.fetcher = fetcher

    async def render(self, item: ItemId, pages: str | None, fmt: Format) -> list[Block]:
        resolved = await self.fetcher.resolve(item)
        pdf = await self.fetcher.pdf_path(item, resolved)
        if fmt == "pdf":
            if pdf.stat().st_size > MAX_PDF_PASSTHROUGH:
                raise ToolError('The PDF is over 10 MB; use format="images" instead.')
            blob = base64.b64encode(pdf.read_bytes()).decode()
            return [
                TextContent(type="text", text=_header(item, resolved, None)),
                EmbeddedResource(
                    type="resource",
                    resource=BlobResourceContents(
                        uri=resolved.pdf_url, mimeType="application/pdf", blob=blob
                    ),
                ),
            ]
        try:
            total = await asyncio.to_thread(page_count, pdf)
        except (subprocess.SubprocessError, UpstreamError) as e:
            # a broken cached copy would otherwise fail forever
            pdf.unlink(missing_ok=True)
            raise ToolError(
                f"Couldn't read the PDF, so the cached copy was cleared; try again, or open "
                f"it directly: {item.page_url()}"
            ) from e
        extracted = await asyncio.to_thread(extract, pdf, parse_pages(pages, total), fmt, total)
        blocks: list[Block] = [TextContent(type="text", text=_header(item, resolved, extracted))]
        if extracted.kind == "text":
            blocks.append(TextContent(type="text", text=extracted.text or ""))
        else:
            blocks += [
                ImageContent(
                    type="image", data=base64.b64encode(img).decode(), mimeType="image/png"
                )
                for img in extracted.images
            ]
        return blocks

    async def solution(self, item: ItemId, fmt: Format) -> list[Block]:
        resolved = await self.fetcher.resolve(item)
        if contains_solutions(resolved.title, resolved.feature_types):
            return [
                TextContent(
                    type="text",
                    text="The solutions are included in this file; fetch it with get_problem.",
                )
            ]
        kind = kind_of(resolved.feature_types) or "problem_set"
        found = await find_solution(self.learn, item, resolved.title, kind)
        if isinstance(found, SolutionCandidate):
            blocks = await self.render(parse_item_id(found.id), None, fmt)
            # some courses keep part of the answers elsewhere (e.g. drills from course notes)
            blocks[0] = TextContent(
                type="text",
                text=blocks[0].text
                + "\nThis solution file may not cover every part of the problem set; check "
                "before relying on it for a given problem.",
            )
            return blocks
        if not found:
            return [
                TextContent(type="text", text="No solution file was found for this course on OCW.")
            ]
        listing = "\n".join(f"- {c.id}  ({c.title})" for c in found)
        return [
            TextContent(
                type="text",
                text=(
                    "Couldn't tell which solution file goes with this problem. Candidates from "
                    f"the same course:\n{listing}\nPick the matching one and fetch it with "
                    "get_problem."
                ),
            )
        ]


async def _guard[T](coro) -> T:
    """Turn expected failures into tool errors the model can read."""
    try:
        return await coro
    except (InvalidId, UpstreamError, ValueError) as e:
        raise ToolError(str(e)) from e
    except subprocess.SubprocessError as e:
        raise ToolError(f"Couldn't read the PDF ({type(e).__name__})") from e


def build_server(learn: LearnClient, fetcher: Fetcher) -> MCPServer:
    tools = Tools(learn, fetcher)
    server = MCPServer("ocw-practice", instructions=INSTRUCTIONS, version="0.1.0")

    @server.tool(annotations=_READ_ONLY)
    async def search_problems(
        topic: Annotated[
            str, Field(description="What to practice, e.g. 'eigenvalues' or 'Laplace transform'")
        ],
        kind: SearchKind = "both",
        limit: Annotated[int, Field(ge=1, le=25)] = 10,
    ) -> SearchResult:
        """Search MIT OpenCourseWare problem sets and exams by topic. Solution files are left out;
        items with contains_solutions=true have the answers inside, so don't reveal them early."""
        items = await _guard(learn.search(topic, kind, limit))
        if items:
            return SearchResult(items=items)
        what = {"problem_sets": "problem sets", "exams": "exams"}.get(kind, "problem sets or exams")
        return SearchResult(
            items=[],
            note=(
                f"No {what} matched {topic!r} (solution files are left out). Try a broader or "
                "differently worded topic, or kind='both'."
            ),
        )

    @server.tool(annotations=_READ_ONLY)
    async def get_problem(
        id: Annotated[str, Field(description="An id from search_problems or list_course_problems")],
        pages: Annotated[str | None, Field(description="Page range like '3' or '2-4'")] = None,
        format: Annotated[Format, Field(description=_FORMAT_HELP)] = "auto",
    ) -> list[Block]:
        """Fetch a problem set or exam so you can read it. Prefer format="images" for math-heavy problems."""
        return await _guard(_parse_then(id, lambda item: tools.render(item, pages, format)))

    @server.tool(annotations=_READ_ONLY)
    async def get_solution(
        id: Annotated[str, Field(description="The id of the problem set or exam")],
        format: Annotated[Format, Field(description=_FORMAT_HELP)] = "auto",
    ) -> list[Block]:
        """Fetch the solutions for a problem. Only call this once the learner has attempted it or asks."""
        return await _guard(_parse_then(id, lambda item: tools.solution(item, format)))

    @server.tool(annotations=_READ_ONLY)
    async def list_course_problems(
        course_id: Annotated[
            str, Field(description="The number before ':' in any item id, e.g. '3434'")
        ],
    ) -> SearchResult:
        """Every problem set and exam in one OCW course, to browse beyond search results."""
        run = course_id.split(":", 1)[0].strip()
        if not run.isdigit() or len(run) > 9:
            raise ToolError(
                f"Invalid course id {course_id!r}; use the number before ':' in an item id."
            )
        items = await _guard(list_course(learn, int(run)))
        if items:
            return SearchResult(items=items)
        return SearchResult(items=[], note="This course has no problem sets or exams on OCW.")

    return server


async def _parse_then(id: str, then):
    # parse before anything touches the network
    return await then(parse_item_id(id))


def main() -> None:
    parser = argparse.ArgumentParser(description="MIT OpenCourseWare practice-problem MCP server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18766)
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path(os.environ.get("CACHE_DIRECTORY") or Path.home() / ".cache" / "ocw-mcp"),
    )
    args = parser.parse_args()

    http = make_http()
    server = build_server(LearnClient(http), Fetcher(http, args.cache_dir))
    asyncio.run(
        server.run_streamable_http_async(
            host=args.host, port=args.port, streamable_http_path="/mcp", stateless_http=True
        )
    )
