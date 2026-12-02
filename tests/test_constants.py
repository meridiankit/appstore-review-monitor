"""The input form and the README repeat limits that live in src/constants.py."""

import json
import re
from pathlib import Path
from typing import get_args

from src.constants import (
    ACTOR_NAME,
    DEFAULT_CONCURRENCY,
    DEFAULT_MAX_REVIEWS,
    DEFAULT_MONITOR_NAME,
    MAX_CONCURRENCY,
    MAX_RATING,
    MAX_REVIEWS,
    MIN_CONCURRENCY,
    MIN_RATING,
    MIN_REVIEWS,
    MODE_ALL,
    MODE_NEW_ONLY,
    Mode,
)

ROOT = Path(__file__).resolve().parents[1]


def test_input_form_matches_the_limits():
    schema = json.loads((ROOT / ".actor" / "input_schema.json").read_text())
    props = schema["properties"]

    reviews = props["maxReviewsPerApp"]
    assert (reviews["minimum"], reviews["maximum"], reviews["default"]) == (
        MIN_REVIEWS, MAX_REVIEWS, DEFAULT_MAX_REVIEWS,
    )
    assert re.search(rf"\b{MAX_REVIEWS}\b", reviews["description"])

    concurrency = props["maxConcurrency"]
    assert (concurrency["minimum"], concurrency["maximum"], concurrency["default"]) == (
        MIN_CONCURRENCY, MAX_CONCURRENCY, DEFAULT_CONCURRENCY,
    )

    assert props["mode"]["enum"] == [MODE_ALL, MODE_NEW_ONLY]
    assert props["mode"]["default"] == MODE_ALL
    assert get_args(Mode) == (MODE_ALL, MODE_NEW_ONLY)

    assert props["monitorName"]["default"] == DEFAULT_MONITOR_NAME
    assert props["ratings"]["items"]["enum"] == [str(n) for n in range(MIN_RATING, MAX_RATING + 1)]


def test_listing_name_matches_the_actor():
    actor = json.loads((ROOT / ".actor" / "actor.json").read_text())
    assert actor["name"] == ACTOR_NAME


def test_readme_states_apples_review_cap():
    readme = (ROOT / "README.md").read_text()
    assert re.search(rf"\b{MAX_REVIEWS}\b", readme)
