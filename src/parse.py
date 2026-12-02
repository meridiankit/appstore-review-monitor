from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from meridiankit_core.errors import ParseError

from .constants import MAX_RATING, MIN_RATING
from .models import AppInfo, RawReview

LAST_PAGE = re.compile(r"/page=(\d+)/")


class Feed:
    """Field names in Apple's customer-review JSON."""

    ROOT = "feed"
    ENTRY = "entry"
    RATING = "im:rating"
    APP_NAME = "im:name"
    ID = "id"
    TITLE = "title"
    VERSION = "im:version"
    UPDATED = "updated"
    VOTE_SUM = "im:voteSum"
    VOTE_COUNT = "im:voteCount"
    CONTENT = "content"
    AUTHOR = "author"
    NAME = "name"
    URI = "uri"
    LABEL = "label"
    LINK = "link"
    ATTRIBUTES = "attributes"
    REL = "rel"
    REL_LAST = "last"
    HREF = "href"
    TYPE = "type"
    PLAIN_TEXT = "text"


class Lookup:
    """Field names in Apple's app lookup JSON."""

    RESULTS = "results"
    TRACK_ID = "trackId"
    TRACK_NAME = "trackName"
    SELLER = "sellerName"
    URL = "trackViewUrl"
    VERSION = "version"
    AVERAGE_RATING = "averageUserRating"
    RATING_COUNT = "userRatingCount"


@dataclass(frozen=True)
class FeedPage:
    reviews: list[RawReview]
    skipped: int
    last_page: int | None


def parse_feed(text: str) -> FeedPage:
    data = _json(text, "review feed")
    feed = data.get(Feed.ROOT) if isinstance(data, dict) else None
    if not isinstance(feed, dict):
        raise ParseError("Apple's review feed did not contain a 'feed' object.")

    raw_entries = feed.get(Feed.ENTRY)
    if raw_entries is None:
        entries: list[Any] = []
    elif isinstance(raw_entries, dict):
        entries = [raw_entries]
    elif isinstance(raw_entries, list):
        entries = raw_entries
    else:
        raise ParseError("Apple's review feed had an unexpected 'entry' value.")

    reviews: list[RawReview] = []
    skipped = 0
    for entry in entries:
        if isinstance(entry, dict) and Feed.RATING not in entry and Feed.APP_NAME in entry:
            continue
        review = _review(entry)
        if review is None:
            skipped += 1
        else:
            reviews.append(review)
    return FeedPage(reviews=reviews, skipped=skipped, last_page=_last_page(feed))


def parse_lookup(text: str) -> AppInfo | None:
    data = _json(text, "app lookup")
    results = data.get(Lookup.RESULTS) if isinstance(data, dict) else None
    if not isinstance(results, list):
        raise ParseError("Apple's app lookup did not contain a 'results' list.")
    for item in results:
        if isinstance(item, dict) and item.get(Lookup.TRACK_ID) and item.get(Lookup.TRACK_NAME):
            return AppInfo(
                name=str(item[Lookup.TRACK_NAME]),
                seller=_str(item.get(Lookup.SELLER)),
                url=_str(item.get(Lookup.URL)),
                current_version=_str(item.get(Lookup.VERSION)),
                average_rating=_float(item.get(Lookup.AVERAGE_RATING)),
                rating_count=_int(item.get(Lookup.RATING_COUNT)),
            )
    return None


def _json(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        raise ParseError(f"Apple's {what} was not valid JSON (the response may be cut off).") from None


def _review(entry: Any) -> RawReview | None:
    if not isinstance(entry, dict):
        return None
    review_id = _label(entry, Feed.ID)
    rating = _int(_label(entry, Feed.RATING))
    if not review_id or rating is None or not MIN_RATING <= rating <= MAX_RATING:
        return None
    raw_author = entry.get(Feed.AUTHOR)
    author = raw_author if isinstance(raw_author, dict) else {}
    return RawReview(
        review_id=review_id,
        rating=rating,
        title=_clean(_label(entry, Feed.TITLE)),
        text=_clean(_content(entry)),
        version=_label(entry, Feed.VERSION) or None,
        author=_label(author, Feed.NAME) or None,
        author_url=_label(author, Feed.URI) or None,
        date=_date(_label(entry, Feed.UPDATED)),
        vote_sum=_int(_label(entry, Feed.VOTE_SUM)) or 0,
        vote_count=_int(_label(entry, Feed.VOTE_COUNT)) or 0,
    )


def _label(obj: dict[str, Any], key: str) -> str | None:
    value = obj.get(key)
    if isinstance(value, dict):
        label = value.get(Feed.LABEL)
        return label.strip() if isinstance(label, str) else None
    return None


def _content(entry: dict[str, Any]) -> str | None:
    content = entry.get(Feed.CONTENT)
    if isinstance(content, list):
        plain = [
            c for c in content
            if isinstance(c, dict) and c.get(Feed.ATTRIBUTES, {}).get(Feed.TYPE) == Feed.PLAIN_TEXT
        ]
        content = (plain or content)[0] if content else None
    if isinstance(content, dict) and isinstance(content.get(Feed.LABEL), str):
        return content[Feed.LABEL]
    return None


def _clean(value: str | None) -> str:
    return html.unescape(value or "").strip()


def _date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _last_page(feed: dict[str, Any]) -> int | None:
    links = feed.get(Feed.LINK)
    if isinstance(links, dict):
        links = [links]
    if not isinstance(links, list):
        return None
    for link in links:
        attrs = link.get(Feed.ATTRIBUTES) if isinstance(link, dict) else None
        if isinstance(attrs, dict) and attrs.get(Feed.REL) == Feed.REL_LAST:
            match = LAST_PAGE.search(str(attrs.get(Feed.HREF) or ""))
            return int(match.group(1)) if match else None
    return None


def _int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _str(value: Any) -> str | None:
    return str(value) if value not in (None, "") else None
