"""Client for MIT Learn's public content file search, which indexes OCW files."""

from __future__ import annotations

from typing import Literal

import httpx

from ocw_mcp.classify import contains_solutions, is_solution_file, kind_of
from ocw_mcp.ids import InvalidId, item_id_from_result
from ocw_mcp.models import ProblemItem

BASE = "https://api.learn.mit.edu/api/v1/content_file_search/"
USER_AGENT = "ocw-practice-mcp/0.1 (+https://github.com/lpuv/opencourseware)"
MAX_LIMIT = 25

SearchKind = Literal["problem_sets", "exams", "both"]
_FEATURES: dict[str, list[str]] = {
    "problem_sets": ["Problem Sets"],
    "exams": ["Exams"],
    "both": ["Problem Sets", "Exams"],
}


class UpstreamError(RuntimeError):
    """MIT Learn or OCW failed; the message is meant to be shown to the model."""


def make_http() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=20.0,
        follow_redirects=True,
    )


def _term(result: dict) -> str:
    return " ".join(str(p) for p in (result.get("semester"), result.get("year")) if p)


def to_item(result: dict) -> ProblemItem | None:
    """Turn a search result into a ProblemItem, or None if it isn't a usable problem file."""
    if (result.get("platform") or {}).get("code") != "ocw":
        return None
    tags = result.get("content_feature_type") or []
    kind = kind_of(tags)
    title = result.get("title") or ""
    if kind is None or is_solution_file(title, tags):
        return None
    try:
        item_id = item_id_from_result(result["run_id"], result.get("key", ""))
    except (InvalidId, KeyError, TypeError, ValueError):
        return None
    return ProblemItem(
        id=item_id.encode(),
        course_number=", ".join(result.get("course_number") or []),
        course_title=result.get("run_title") or "",
        term=_term(result),
        title=title,
        kind=kind,
        contains_solutions=contains_solutions(title, tags),
        url=item_id.page_url(),
    )


class LearnClient:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self.http = http

    async def _query(self, params: dict[str, str | int]) -> list[dict]:
        try:
            response = await self.http.get(BASE, params={"offered_by": "ocw", **params})
            response.raise_for_status()
            return response.json()["results"]
        except httpx.HTTPStatusError as e:
            raise UpstreamError(f"MIT Learn search returned HTTP {e.response.status_code}") from e
        except httpx.HTTPError as e:
            raise UpstreamError(
                f"MIT Learn search could not be reached ({type(e).__name__})"
            ) from e
        except (ValueError, KeyError, TypeError) as e:
            raise UpstreamError(
                "MIT Learn search returned something that isn't search results"
            ) from e

    async def search(self, topic: str, kind: SearchKind, limit: int) -> list[ProblemItem]:
        """Problem sets and/or exams about a topic, with solution files left out."""
        limit = max(1, min(limit, MAX_LIMIT))
        # solutions get filtered out afterwards, so ask for more than we return
        fetch = min(4 * limit, 100)
        seen: dict[str, ProblemItem] = {}
        for feature in _FEATURES[kind]:
            for result in await self._query(
                {"q": topic, "content_feature_type": feature, "limit": fetch}
            ):
                item = to_item(result)
                if item and item.id not in seen:
                    seen[item.id] = item
        items = list(seen.values())
        if kind == "both":
            # interleave so exams aren't pushed past the limit by problem sets
            psets = [i for i in items if i.kind == "problem_set"]
            exams = [i for i in items if i.kind == "exam"]
            items = [i for pair in zip(psets, exams) for i in pair]
            items += psets[len(exams) :] + exams[len(psets) :]
        return items[:limit]

    async def run_files(self, run_id: int, feature_type: str) -> list[dict]:
        """Every file of one type in a single course run (no topic query)."""
        return await self._query(
            {"run_id": run_id, "content_feature_type": feature_type, "limit": 100}
        )
