from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from meridiankit_core.charge import ChargedSink
from meridiankit_core.diff import classify, find_removed, merge_seen
from meridiankit_core.errors import FetchError, ParseError
from meridiankit_core.fetch import Fetcher
from meridiankit_core.models import CHANGE_NEW

from .config import RunInput
from .constants import MAX_PAGES, MODE_ALL, SEEN_KEY, STATE_CAP, UPDATED_AT_KEY, Status
from .models import AppInfo, RawReview, Review
from .parse import parse_feed, parse_lookup
from .source import AppRef, lookup_url, reviews_url

HTTP_OK = 200
HTTP_BAD_REQUEST = 400
HTTP_NOT_FOUND = 404
FIRST_PAGE = 1
# Apple uses 400 for a page past its cap and 404 when a page is missing.
FEED_ENDED = frozenset({HTTP_BAD_REQUEST, HTTP_NOT_FOUND})


class StateStore(Protocol):
    async def get_value(self, key: str) -> Any: ...
    async def set_value(self, key: str, value: Any) -> Any: ...


@dataclass
class TargetResult:
    app_id: str
    country: str
    app_input: str
    app_name: str | None = None
    status: str = Status.OK
    error: str | None = None
    note: str | None = None
    pages: int = 0
    fetched: int = 0
    returned: int = 0
    new: int = 0
    skipped_malformed: int = 0
    removed_review_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "appId": self.app_id,
            "appInput": self.app_input,
            "appName": self.app_name,
            "country": self.country,
            "status": self.status,
            "error": self.error,
            "note": self.note,
            "pagesRead": self.pages,
            "reviewsSeen": self.fetched,
            "reviewsReturned": self.returned,
            "newReviews": self.new,
            "malformedSkipped": self.skipped_malformed,
            "removedReviewIds": self.removed_review_ids,
        }


class CountryNotAvailable(Exception):
    pass


def state_key(monitor: str, app_id: str, country: str) -> str:
    return f"{monitor}-{app_id}-{country}"


class ReviewCollector:
    def __init__(
        self,
        fetcher: Fetcher,
        sink: ChargedSink,
        state: StateStore,
        *,
        base_url: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        log: logging.Logger | None = None,
    ) -> None:
        self.fetcher = fetcher
        self.sink = sink
        self.state = state
        self.base_url = base_url
        self.clock = clock
        self.log = log or logging.getLogger(__name__)

    async def run(self, cfg: RunInput, apps: list[AppRef]) -> list[TargetResult]:
        for app in apps:
            if app.url_country and app.url_country not in cfg.countries:
                self.log.warning(
                    "The link for app %s is from the '%s' store, but this run reads %s. "
                    "Add '%s' to countries if you want those reviews.",
                    app.app_id, app.url_country, ", ".join(cfg.countries), app.url_country,
                )

        semaphore = asyncio.Semaphore(cfg.max_concurrency)

        async def one(app: AppRef, country: str) -> TargetResult:
            async with semaphore:
                if self.sink.limit_reached:
                    return TargetResult(
                        app.app_id, country, app.raw, status=Status.SKIPPED,
                        error="Not read: the run's maximum charge was reached earlier.",
                    )
                return await self.collect(cfg, app, country)

        targets = [(app, country) for app in apps for country in cfg.countries]
        return list(await asyncio.gather(*(one(app, country) for app, country in targets)))

    async def collect(self, cfg: RunInput, app: AppRef, country: str) -> TargetResult:
        result = TargetResult(app.app_id, country, app.raw)
        label = f"app {app.app_id} in '{country}'"

        try:
            info = await self._lookup(app.app_id, country)
        except CountryNotAvailable:
            return self._country_missing(result)
        except (FetchError, ParseError) as exc:
            result.status, result.error = Status.FAILED, f"Could not look up {label}: {exc}"
            self.log.error(result.error)
            return result
        if info is None:
            result.status = Status.APP_NOT_FOUND
            result.error = (
                f"App {app.app_id} is not available in the '{country}' App Store. "
                "Check the id, or add the country where the app is sold."
            )
            self.log.warning(result.error)
            return result
        result.app_name = info.name

        fetched: dict[str, tuple[RawReview, str]] = {}
        matched: list[tuple[RawReview, str]] = []
        complete = True

        for page in range(FIRST_PAGE, MAX_PAGES + 1):
            url = reviews_url(self.base_url, app.app_id, country, page)
            try:
                response = await self.fetcher.get(url)
            except FetchError as exc:
                complete = False
                result.error = f"Stopped at page {page}: {exc}"
                break
            if response.status == HTTP_BAD_REQUEST and page == FIRST_PAGE:
                return self._country_missing(result)
            if response.status in FEED_ENDED:
                break
            if response.status != HTTP_OK:
                complete = False
                result.error = f"Stopped at page {page}: Apple returned HTTP {response.status}."
                break
            try:
                feed = parse_feed(response.text)
            except ParseError as exc:
                complete = False
                result.error = f"Stopped at page {page}: {exc}"
                break

            result.pages += 1
            result.skipped_malformed += feed.skipped
            for review in feed.reviews:
                if review.review_id in fetched:
                    continue
                fetched[review.review_id] = (review, url)
                if not cfg.ratings or review.rating in cfg.ratings:
                    matched.append((review, url))
            if not feed.reviews or len(matched) >= cfg.max_reviews_per_app:
                break
            if feed.last_page is not None and page >= feed.last_page:
                break

        if result.error:
            self.log.warning("%s: %s", label, result.error)
        result.fetched = len(fetched)
        if complete and result.pages == MAX_PAGES and len(matched) < cfg.max_reviews_per_app:
            result.note = (
                f"Apple only shows the newest {len(fetched)} reviews per country; "
                f"{len(matched)} of them matched your filters."
            )
            self.log.info("%s: %s", label, result.note)
        matched = matched[: cfg.max_reviews_per_app]

        key = state_key(cfg.monitor_name, app.app_id, country)
        previous = _seen(await self.state.get_value(key))
        changes = classify(previous, [r.review_id for r, _ in matched])
        fetched_at = self.clock().isoformat(timespec="seconds")
        rows = [
            _row(review, url, changes[review.review_id], app.app_id, country, info, fetched_at)
            for review, url in matched
            if cfg.mode == MODE_ALL or changes[review.review_id] == CHANGE_NEW
        ]

        pushed = await self.sink.push(rows)
        saved = rows[:pushed]
        result.returned = pushed
        result.new = sum(1 for row in saved if row["change"] == CHANGE_NEW)

        removed = find_removed(
            {k: _parse_date(v) for k, v in previous.items()},
            {rid: review.date for rid, (review, _) in fetched.items()},
            complete=complete and result.pages > 0,
        )
        result.removed_review_ids = removed

        if saved or removed:
            added = {row["reviewId"]: row["date"] for row in saved}
            await self.state.set_value(key, {
                SEEN_KEY: merge_seen(previous, added, removed, cap=STATE_CAP),
                UPDATED_AT_KEY: fetched_at,
            })

        if pushed < len(rows):
            result.status = Status.BUDGET_REACHED
            result.error = (
                f"Stopped at the run's maximum charge: {pushed} of {len(rows)} reviews were saved. "
                "Unsaved reviews stay new for the next run."
            )
            self.log.warning("%s: %s", label, result.error)
        elif not complete:
            result.status = Status.FAILED if result.pages == 0 else Status.PARTIAL

        self.log.info(
            "%s (%s) in '%s': %d review(s) saved, %d new, %d page(s) read.",
            info.name, app.app_id, country, result.returned, result.new, result.pages,
        )
        return result

    async def _lookup(self, app_id: str, country: str) -> AppInfo | None:
        response = await self.fetcher.get(lookup_url(self.base_url, app_id, country))
        if response.status == HTTP_BAD_REQUEST:
            raise CountryNotAvailable
        if response.status != HTTP_OK:
            raise FetchError(f"Apple returned HTTP {response.status}.", url=response.url, status=response.status)
        return parse_lookup(response.text)

    def _country_missing(self, result: TargetResult) -> TargetResult:
        result.status = Status.COUNTRY_NOT_AVAILABLE
        result.error = (
            f"'{result.country}' is not an App Store country Apple recognises. "
            "Use a two-letter store code such as 'us', 'gb', 'de', or 'in'."
        )
        self.log.warning(result.error)
        return result


def _row(
    review: RawReview, url: str, change: str, app_id: str, country: str, info: AppInfo, fetched_at: str
) -> dict[str, Any]:
    return Review(
        source_url=url,
        fetched_at=fetched_at,
        external_id=review.review_id,
        change=change,
        app_id=app_id,
        app_name=info.name,
        app_url=info.url,
        country=country,
        review_id=review.review_id,
        rating=review.rating,
        title=review.title,
        text=review.text,
        version=review.version,
        author=review.author,
        author_url=review.author_url,
        date=review.date.isoformat() if review.date else None,
        vote_sum=review.vote_sum,
        vote_count=review.vote_count,
    ).to_row()


def _seen(value: Any) -> dict[str, str | None]:
    seen = value.get(SEEN_KEY) if isinstance(value, dict) else None
    if not isinstance(seen, dict):
        return {}
    return {str(k): (v if isinstance(v, str) else None) for k, v in seen.items()}


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
