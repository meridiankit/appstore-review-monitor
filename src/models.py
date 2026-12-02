from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from meridiankit_core.models import Record


@dataclass(frozen=True)
class AppInfo:
    name: str
    seller: str | None
    url: str | None
    current_version: str | None
    average_rating: float | None
    rating_count: int | None


@dataclass(frozen=True)
class RawReview:
    review_id: str
    rating: int
    title: str
    text: str
    version: str | None
    author: str | None
    author_url: str | None
    date: datetime | None
    vote_sum: int
    vote_count: int


class Review(Record):
    app_id: str
    app_name: str | None
    app_url: str | None
    country: str
    review_id: str
    rating: int
    title: str
    text: str
    version: str | None
    author: str | None
    author_url: str | None
    date: str | None
    vote_sum: int
    vote_count: int
