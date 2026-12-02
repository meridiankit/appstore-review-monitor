from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, Protocol


class PushFn(Protocol):
    def __call__(self, data: list[dict[str, Any]], *, charged_event_name: str) -> Awaitable[Any]: ...


class ChargedSink:
    """Pushes dataset rows and charges one event per row.

    `allowed(n)` says how many of n rows fit the user's maximum charge. Rows
    past it are dropped, not pushed for free, and `limit_reached` turns on so
    the caller can stop fetching. The count returned is exactly what was
    saved, so callers can remember only those rows as delivered.
    """

    def __init__(self, push: PushFn, allowed: Callable[[int], int], event: str) -> None:
        self._push = push
        self._allowed = allowed
        self.event = event
        self.limit_reached = False
        self._lock = asyncio.Lock()

    async def push(self, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        async with self._lock:
            batch = rows[: max(0, min(len(rows), self._allowed(len(rows))))]
            if batch:
                await self._push(batch, charged_event_name=self.event)
            if len(batch) < len(rows):
                self.limit_reached = True
            return len(batch)


def unlimited(count: int) -> int:
    return count


def apify_sink(event: str) -> ChargedSink:
    from apify import Actor

    def allowed(count: int) -> int:
        # Same rule Actor.push_data applies, including any per-row synthetic event.
        return Actor.get_charging_manager().compute_push_data_limit(count, event, is_default_dataset=True)

    return ChargedSink(Actor.push_data, allowed, event)
