"""Stable ids for OCW resources, and the only place OCW URLs get built.

An id looks like `3434:18-06sc-linear-algebra-fall-2011/mit18_06scf11_ex3`:
the MIT Learn run id (needed to find sibling files such as solutions), the
course slug, and the resource name. Ids come back from the model, so they are
validated strictly before any URL is built from them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

OCW_BASE = "https://ocw.mit.edu"

_ID_RE = re.compile(r"^(\d{1,9}):([a-z0-9][a-z0-9-]{0,150})/([a-z0-9][a-z0-9_.-]{0,150})$")
_KEY_RE = re.compile(
    r"^courses/([a-z0-9][a-z0-9-]{0,150})/resources/([a-z0-9][a-z0-9_.-]{0,150})/$"
)


class InvalidId(ValueError):
    """Raised for anything that isn't a well-formed item id."""


@dataclass(frozen=True, slots=True)
class ItemId:
    run_id: int
    course_slug: str
    resource: str

    def __post_init__(self) -> None:
        # `..` would survive the character class, so reject it explicitly
        if ".." in self.resource:
            raise InvalidId(f"Invalid id: bad resource name {self.resource!r}")

    def encode(self) -> str:
        return f"{self.run_id}:{self.course_slug}/{self.resource}"

    def page_url(self) -> str:
        return f"{OCW_BASE}/courses/{self.course_slug}/resources/{self.resource}/"

    def data_json_url(self) -> str:
        return self.page_url() + "data.json"


def parse_item_id(s: str) -> ItemId:
    """Parse an id handed back by the model, refusing anything off-pattern."""
    match = _ID_RE.match(s or "")
    if not match:
        raise InvalidId(f"Invalid id: {s!r}. Use an id from search_problems.")
    return ItemId(int(match[1]), match[2], match[3])


def item_id_from_result(run_id: int, key: str) -> ItemId:
    """Build an id from a search result's run id and `courses/<slug>/resources/<name>/` key."""
    match = _KEY_RE.match(key or "")
    if not match:
        raise InvalidId(f"Invalid id: unexpected resource key {key!r}")
    return ItemId(int(run_id), match[1], match[2])
