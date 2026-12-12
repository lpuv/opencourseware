from __future__ import annotations

import pytest

from ocw_mcp.ids import InvalidId, ItemId, item_id_from_result, parse_item_id

SLUG = "18-06sc-linear-algebra-fall-2011"


def test_roundtrip() -> None:
    s = f"3434:{SLUG}/mit18_06scf11_ex3"
    assert parse_item_id(s).encode() == s


def test_from_result() -> None:
    item = item_id_from_result(3434, f"courses/{SLUG}/resources/mit18_06scf11_ex3/")
    assert item == ItemId(3434, SLUG, "mit18_06scf11_ex3")
    assert item.page_url() == f"https://ocw.mit.edu/courses/{SLUG}/resources/mit18_06scf11_ex3/"
    assert item.data_json_url() == (
        f"https://ocw.mit.edu/courses/{SLUG}/resources/mit18_06scf11_ex3/data.json"
    )


@pytest.mark.parametrize(
    "bad",
    [
        "1:../etc/passwd",
        "1:a/../../b",
        "1:evil.com/x",
        "1:a/b/c",
        "x:a/b",
        "1:a/b?q=1",
        "1:A/b",
        "1:" + "a" * 300 + "/b",
        "",
    ],
)
def test_parse_id_rejects_bad(bad) -> None:
    with pytest.raises(InvalidId):
        parse_item_id(bad)


def test_from_result_rejects_unexpected_key() -> None:
    with pytest.raises(InvalidId):
        item_id_from_result(1, "asset-v1:OCW+18.06SC+2T2019+type@asset+block@x.pdf")
