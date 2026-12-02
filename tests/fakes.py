"""Fake Apple endpoints, sink, and state store for collector tests."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from meridiankit_core.charge import ChargedSink, unlimited
from meridiankit_core.errors import FetchError
from meridiankit_core.fetch import Response

BASE = "https://apple.test"
LOOKUP = re.compile(r"/lookup\?id=(\d+)&country=([a-z]{2})$")
REVIEWS = re.compile(r"/([a-z]{2})/rss/customerreviews/page=(\d+)/id=(\d+)/sortby=mostrecent/json$")


def entry(review_id: str, *, rating: int = 5, day: int = 20, hour: int = 0) -> dict[str, Any]:
    return {
        "author": {"uri": {"label": f"https://itunes.apple.com/us/reviews/id{review_id}"}, "name": {"label": f"user{review_id}"}},
        "updated": {"label": f"2026-11-{day:02d}T{hour:02d}:00:00-07:00"},
        "im:rating": {"label": str(rating)},
        "im:version": {"label": "1.0"},
        "id": {"label": review_id},
        "title": {"label": f"Title {review_id}"},
        "content": {"label": f"Body {review_id}", "attributes": {"type": "text"}},
        "im:voteSum": {"label": "0"},
        "im:voteCount": {"label": "0"},
    }


def feed(entries: list[dict[str, Any]], *, last: int | None) -> str:
    href = f"https://itunes.apple.com/us/rss/customerreviews/page={last}/id=1/sortby=mostrecent/xml" if last else ""
    links = [{"attributes": {"rel": "last", "href": href}}]
    body: dict[str, Any] = {"link": links}
    if entries:
        body["entry"] = entries
    return json.dumps({"feed": body})


def lookup(name: str = "Test App") -> str:
    return json.dumps({"resultCount": 1, "results": [{"trackId": 1, "trackName": name, "trackViewUrl": "https://apps.apple.com/us/app/id1"}]})


EMPTY_LOOKUP = json.dumps({"resultCount": 0, "results": []})

Reply = tuple[int, str] | Exception


class FakeApple:
    """Serves lookups and review pages per (app, country).

    `pages[(app, country)]` is a list where item i is page i+1. Each item is a
    `(status, body)` reply or an exception to raise. Unlisted pages return
    Apple's depth-limit 400.
    """

    def __init__(self) -> None:
        self.lookups: dict[tuple[str, str], Reply] = {}
        self.pages: dict[tuple[str, str], list[Reply]] = {}
        self.calls: list[str] = []

    def app(self, app_id: str, country: str, pages: list[Reply], *, name: str = "Test App") -> None:
        self.lookups[(app_id, country)] = (200, lookup(name))
        self.pages[(app_id, country)] = pages

    async def get(self, url: str) -> Response:
        self.calls.append(url)
        path = url.removeprefix(BASE)
        if m := LOOKUP.search(path):
            reply = self.lookups.get((m.group(1), m.group(2)), (400, ""))
        elif m := REVIEWS.search(path):
            country, page, app_id = m.group(1), int(m.group(2)), m.group(3)
            pages = self.pages.get((app_id, country), [])
            reply = pages[page - 1] if page <= len(pages) else (400, "CustomerReviews RSS page depth is limited to 10")
        else:
            reply = (404, "")
        if isinstance(reply, Exception):
            raise reply
        return Response(url=url, status=reply[0], text=reply[1])

    def page_calls(self, app_id: str, country: str) -> list[int]:
        out = []
        for url in self.calls:
            m = REVIEWS.search(url.removeprefix(BASE))
            if m and m.group(3) == app_id and m.group(1) == country:
                out.append(int(m.group(2)))
        return out


class FakeDataset:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.charged = 0

    async def push(self, data: list[dict[str, Any]], *, charged_event_name: str) -> None:
        assert charged_event_name == "review"
        self.rows.extend(data)
        self.charged += len(data)


def sink(dataset: FakeDataset, allowed: Callable[[int], int] = unlimited) -> ChargedSink:
    return ChargedSink(dataset.push, allowed, "review")


class FakeState:
    def __init__(self, initial: dict[str, Any] | None = None) -> None:
        self.data: dict[str, Any] = dict(initial or {})
        self.writes = 0

    async def get_value(self, key: str) -> Any:
        return self.data.get(key)

    async def set_value(self, key: str, value: Any) -> None:
        self.writes += 1
        self.data[key] = value


def boom(url: str = BASE) -> FetchError:
    return FetchError("HTTP 503 after 4 attempt(s)", url=url, status=503)
