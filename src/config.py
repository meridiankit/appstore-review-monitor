from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pydantic.alias_generators import to_camel

from meridiankit_core.errors import ConfigError

from .constants import (
    COUNTRY_CODE,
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
    Mode,
)
from .source import AppRef, parse_app

MONITOR_NAME_MAX_LENGTH = 40
MONITOR_NAME = re.compile(rf"[A-Za-z0-9_-]{{1,{MONITOR_NAME_MAX_LENGTH}}}")

APPS_REQUIRED = "Add at least one App Store link or app id to 'apps'."
COUNTRIES_REQUIRED = (
    "Choose at least one App Store country in 'countries', for example 'us' or 'in'. "
    "Each country is a separate store with its own reviews."
)


class RunInput(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="ignore")

    apps: list[str]
    countries: list[str]
    max_reviews_per_app: int = Field(DEFAULT_MAX_REVIEWS, ge=MIN_REVIEWS, le=MAX_REVIEWS)
    ratings: list[int] = Field(default_factory=list)
    mode: Mode = MODE_ALL
    monitor_name: str = DEFAULT_MONITOR_NAME
    max_concurrency: int = Field(DEFAULT_CONCURRENCY, ge=MIN_CONCURRENCY, le=MAX_CONCURRENCY)
    proxy_configuration: dict[str, Any] | None = None

    @field_validator("apps", mode="before")
    @classmethod
    def _apps(cls, value: Any) -> list[str]:
        items = _string_list(value, "apps")
        if not items:
            raise ValueError(APPS_REQUIRED)
        return items

    @field_validator("countries", mode="before")
    @classmethod
    def _countries(cls, value: Any) -> list[str]:
        items = [c.lower() for c in _string_list(value, "countries")]
        if not items:
            raise ValueError(COUNTRIES_REQUIRED)
        bad = [c for c in items if not COUNTRY_CODE.fullmatch(c)]
        if bad:
            raise ValueError(
                f"Country codes must be two letters, like 'us', 'gb', or 'in'. Not valid: {', '.join(bad)}."
            )
        return list(dict.fromkeys(items))

    @field_validator("ratings", mode="before")
    @classmethod
    def _ratings(cls, value: Any) -> list[int]:
        if value in (None, "", []):
            return []
        if not isinstance(value, list):
            raise ValueError(f"'ratings' must be a list of star ratings from {MIN_RATING} to {MAX_RATING}.")
        out: list[int] = []
        for item in value:
            try:
                stars = int(str(item).strip())
            except ValueError:
                raise ValueError(f"'{item}' is not a star rating. Use numbers from {MIN_RATING} to {MAX_RATING}.") from None
            if not MIN_RATING <= stars <= MAX_RATING:
                raise ValueError(f"{stars} is not a star rating. Use numbers from {MIN_RATING} to {MAX_RATING}.")
            out.append(stars)
        return sorted(set(out))

    @field_validator("monitor_name", mode="before")
    @classmethod
    def _monitor_name(cls, value: Any) -> str:
        name = (str(value).strip() if value is not None else "") or DEFAULT_MONITOR_NAME
        if not MONITOR_NAME.fullmatch(name):
            raise ValueError(
                "'monitorName' can use letters, numbers, '-' and '_' only, "
                f"up to {MONITOR_NAME_MAX_LENGTH} characters."
            )
        return name

    @field_validator("max_reviews_per_app", "max_concurrency", mode="before")
    @classmethod
    def _blank_number_is_default(cls, value: Any, info: Any) -> Any:
        if value in (None, ""):
            return cls.model_fields[info.field_name].default
        return value


def load_input(raw: dict[str, Any] | None) -> tuple[RunInput, list[AppRef]]:
    """Validate everything before any request. All problems are reported at once."""
    try:
        cfg = RunInput.model_validate(raw or {})
    except ValidationError as exc:
        raise ConfigError(" ".join(_message(err) for err in exc.errors())) from None

    apps: list[AppRef] = []
    problems: list[str] = []
    for entry in cfg.apps:
        try:
            apps.append(parse_app(entry))
        except ConfigError as exc:
            problems.append(str(exc))
    if problems:
        raise ConfigError(" ".join(problems))

    unique = list({app.app_id: app for app in reversed(apps)}.values())[::-1]
    return cfg, unique


def _string_list(value: Any, field: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise ValueError(f"'{field}' must be a list.")
    out = [str(v).strip() for v in value if v is not None and str(v).strip()]
    return list(dict.fromkeys(out))


def _message(err: Any) -> str:
    field = ".".join(str(p) for p in err["loc"]) or "input"
    if err["type"] == "missing":
        if field == "countries":
            return COUNTRIES_REQUIRED
        if field == "apps":
            return APPS_REQUIRED
        return f"'{field}' is required."
    msg = str(err["msg"]).removeprefix("Value error, ")
    if err["type"] == "value_error":
        return msg
    return f"'{field}': {msg}."
