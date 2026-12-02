from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

CHANGE_NEW = "new"
CHANGE_UNCHANGED = "unchanged"
Change = Literal["new", "unchanged"]


class Record(BaseModel):
    """Fields every dataset row carries, whatever the source."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, frozen=True)

    source_url: str
    fetched_at: str
    external_id: str
    change: Change

    def to_row(self) -> dict[str, Any]:
        return self.model_dump(by_alias=True, mode="json")
