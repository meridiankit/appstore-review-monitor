"""Limits and names shared by the code and the input form.

The state store name, SEEN_KEY, UPDATED_AT_KEY, the status strings, and
CHARGE_EVENT are already saved by scheduled runs. Renaming one makes a
monitor forget which reviews it returned, or charges an Apify event that
has no price. The pricing event in the Apify console must be named
exactly CHARGE_EVENT.
"""

import re
from typing import Literal

ACTOR_NAME = "appstore-review-monitor"
STATE_STORE = f"{ACTOR_NAME}-state"
CHARGE_EVENT = "review"
SUMMARY_KEY = "SUMMARY"

# Apple's public review feed: 50 reviews a page, 10 pages, so 500 reviews.
PAGE_SIZE = 50
MAX_PAGES = 10
MAX_REVIEWS = PAGE_SIZE * MAX_PAGES
MIN_REVIEWS = 1
DEFAULT_MAX_REVIEWS = 100

MIN_RATING = 1
MAX_RATING = 5

MIN_CONCURRENCY = 1
MAX_CONCURRENCY = 10
DEFAULT_CONCURRENCY = 3

MODE_ALL = "all"
MODE_NEW_ONLY = "newOnly"
Mode = Literal["all", "newOnly"]

DEFAULT_MONITOR_NAME = "default"

COUNTRY_CODE_LENGTH = 2
COUNTRY_CODE = re.compile(rf"[a-z]{{{COUNTRY_CODE_LENGTH}}}")

# Kept per monitor, newest first. A scheduled run reads these keys back.
STATE_CAP = 5000
SEEN_KEY = "seen"
UPDATED_AT_KEY = "updatedAt"


class Status:
    OK = "ok"
    PARTIAL = "partial"
    FAILED = "failed"
    BUDGET_REACHED = "budget_reached"
    SKIPPED = "skipped"
    APP_NOT_FOUND = "app_not_found"
    COUNTRY_NOT_AVAILABLE = "country_not_available"


USABLE = frozenset({Status.OK, Status.PARTIAL, Status.BUDGET_REACHED, Status.SKIPPED})
