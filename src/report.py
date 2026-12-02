from __future__ import annotations

from typing import Any

from .constants import SUMMARY_KEY, Status, USABLE
from .service import TargetResult


def summary(results: list[TargetResult]) -> dict[str, Any]:
    return {
        "reviewsReturned": sum(r.returned for r in results),
        "newReviews": sum(r.new for r in results),
        "targets": [r.as_dict() for r in results],
    }


def run_failed(results: list[TargetResult]) -> bool:
    """True when nothing in the run could be read, so a schedule should alert."""
    return not any(r.status in USABLE for r in results)


def status_message(results: list[TargetResult]) -> str:
    returned = sum(r.returned for r in results)
    new = sum(r.new for r in results)
    apps = len({r.app_id for r in results})
    countries = len({r.country for r in results})
    parts = [
        f"{returned} review(s) saved, {new} new, from {apps} app(s) in {countries} country store(s)."
    ]
    problems = [r for r in results if r.status != Status.OK]
    if problems:
        first = problems[0]
        more = f" ({len(problems) - 1} more)" if len(problems) > 1 else ""
        reason = (first.error or first.status).rstrip(".")
        parts.append(f"{len(problems)} need attention. {reason}{more}. See {SUMMARY_KEY} for each app.")
    elif returned == 0:
        parts.append("Apple shows no matching reviews for these apps right now.")
    return " ".join(parts)
