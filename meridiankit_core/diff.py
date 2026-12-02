from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime

from .models import CHANGE_NEW, CHANGE_UNCHANGED, Change


def classify(previous_ids: Iterable[str], current_ids: Iterable[str]) -> dict[str, Change]:
    seen = set(previous_ids)
    return {item_id: (CHANGE_UNCHANGED if item_id in seen else CHANGE_NEW) for item_id in current_ids}


def find_removed(
    previous: Mapping[str, datetime | None],
    current: Mapping[str, datetime | None],
    *,
    complete: bool,
) -> list[str]:
    """Ids seen before that should still be visible now but are not.

    Only items at or after the oldest current item count. Older ones simply
    fell out of the window the site shows. Nothing is reported when the fetch
    was incomplete or returned nothing, since a failed or empty page would
    otherwise look like a mass deletion.
    """
    if not complete:
        return []
    dated = [at for at in current.values() if at is not None]
    if not dated:
        return []
    oldest = min(dated)
    return sorted(
        item_id
        for item_id, at in previous.items()
        if item_id not in current and at is not None and at >= oldest
    )


def merge_seen(
    previous: Mapping[str, str | None],
    added: Mapping[str, str | None],
    removed: Iterable[str],
    *,
    cap: int,
) -> dict[str, str | None]:
    """Seen-id map for the next run, newest first, at most `cap` entries.

    Values are ISO timestamps. Ids without a timestamp sort last.
    """
    merged = {**previous, **added}
    for item_id in removed:
        merged.pop(item_id, None)
    ordered = sorted(merged.items(), key=lambda kv: kv[1] or "", reverse=True)
    return dict(ordered[:cap])
