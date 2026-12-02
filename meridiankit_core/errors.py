from __future__ import annotations


class MeridianError(Exception):
    """Base class for errors an actor reports to the user."""


class ConfigError(MeridianError):
    """The input cannot work. Raised before any request is made."""


class FetchError(MeridianError):
    """A request failed after all retries."""

    def __init__(self, message: str, *, url: str, status: int | None = None) -> None:
        super().__init__(message)
        self.url = url
        self.status = status


class RateLimitError(FetchError):
    """The site kept answering HTTP 429."""


class ParseError(MeridianError):
    """A response arrived but its content was not what the parser expects."""
