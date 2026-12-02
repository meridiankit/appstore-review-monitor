from __future__ import annotations

import os
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from meridiankit_core.errors import ConfigError

from .constants import COUNTRY_CODE

DEFAULT_BASE_URL = "https://itunes.apple.com"

APPLE_HOSTS = {"apps.apple.com", "itunes.apple.com"}
APP_SCHEMES = {"http", "https", "itms-apps", "itms-appss"}
APP_ID_MIN_DIGITS = 1
APP_ID_MAX_DIGITS = 12
_APP_ID = rf"\d{{{APP_ID_MIN_DIGITS},{APP_ID_MAX_DIGITS}}}"
BARE_ID = re.compile(rf"(?:id)?({_APP_ID})", re.IGNORECASE)
PATH_ID = re.compile(rf"/id({_APP_ID})(?:$|/)", re.IGNORECASE)


@dataclass(frozen=True)
class AppRef:
    app_id: str
    raw: str
    url_country: str | None = None


def parse_app(raw: str) -> AppRef:
    text = raw.strip()
    bare = BARE_ID.fullmatch(text)
    if bare:
        return AppRef(app_id=bare.group(1), raw=raw)

    url = text if "://" in text else f"https://{text}"
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    if parsed.scheme.lower() not in APP_SCHEMES or host not in APPLE_HOSTS:
        hint = " Google Play links are not supported." if "play.google" in host else ""
        raise ConfigError(
            f"'{raw}' is not an Apple App Store link.{hint} "
            "Use a link from apps.apple.com, a numeric app id like 310633997, or id310633997."
        )

    match = PATH_ID.search(parsed.path)
    app_id = match.group(1) if match else None
    if app_id is None:
        query_id = parse_qs(parsed.query).get("id", [""])[0]
        app_id = (
            query_id
            if query_id.isdigit() and APP_ID_MIN_DIGITS <= len(query_id) <= APP_ID_MAX_DIGITS
            else None
        )
    if app_id is None:
        raise ConfigError(
            f"'{raw}' has no app id. Open the app's page on apps.apple.com and copy the link "
            "that ends in /id followed by numbers."
        )

    first_segment = parsed.path.strip("/").split("/", 1)[0].lower()
    url_country = first_segment if COUNTRY_CODE.fullmatch(first_segment) else None
    return AppRef(app_id=app_id, raw=raw, url_country=url_country)


def base_url() -> str:
    return (os.environ.get("APPSTORE_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")


def reviews_url(base: str, app_id: str, country: str, page: int) -> str:
    return f"{base}/{country}/rss/customerreviews/page={page}/id={app_id}/sortby=mostrecent/json"


def lookup_url(base: str, app_id: str, country: str) -> str:
    return f"{base}/lookup?id={app_id}&country={country}"
