from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_json(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


class Recorder:
    """A MockTransport handler that records requests and answers from a route function."""

    def __init__(self, route: Callable[[httpx.Request], httpx.Response]) -> None:
        self.route = route
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.route(request)


def learn_route(request: httpx.Request) -> httpx.Response:
    """Serve the recorded MIT Learn fixtures by query parameters."""
    params = request.url.params
    feature = params.get("content_feature_type")
    if params.get("run_id") == "3434" and feature == "Exam Solutions":
        return httpx.Response(200, json=fixture_json("run_3434_exam_solutions.json"))
    if params.get("q") == "eigenvalues" and feature == "Problem Sets":
        return httpx.Response(200, json=fixture_json("search_eigenvalues_psets.json"))
    if params.get("q") == "eigenvalues" and feature == "Exams":
        return httpx.Response(200, json=fixture_json("search_eigenvalues_exams.json"))
    if params.get("q") == "only solutions":
        return httpx.Response(200, json=fixture_json("search_only_solutions.json"))
    return httpx.Response(200, json={"count": 0, "results": []})


@pytest.fixture
def recorder() -> Recorder:
    return Recorder(learn_route)


@pytest.fixture
def http(recorder: Recorder) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(recorder))
