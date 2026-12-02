import pytest

from meridiankit_core.errors import ConfigError
from src.source import lookup_url, parse_app, reviews_url


@pytest.mark.parametrize(
    "raw",
    [
        "310633997",
        "id310633997",
        "ID310633997",
        "  310633997  ",
        "https://apps.apple.com/us/app/whatsapp-messenger/id310633997",
        "https://apps.apple.com/us/app/whatsapp-messenger/id310633997?platform=iphone",
        "https://apps.apple.com/us/app/whatsapp-messenger/id310633997/",
        "https://apps.apple.com/app/id310633997",
        "apps.apple.com/in/app/whatsapp-messenger/id310633997",
        "https://www.apps.apple.com/us/app/x/id310633997#reviews",
        "https://itunes.apple.com/us/app/whatsapp-messenger/id310633997?mt=8",
        "itms-apps://itunes.apple.com/app/id310633997",
        "https://itunes.apple.com/us/review?id=310633997&type=Purple%20Software",
    ],
)
def test_every_common_form_resolves_to_the_same_app(raw):
    assert parse_app(raw).app_id == "310633997"


def test_country_in_link_is_remembered_for_a_warning():
    assert parse_app("https://apps.apple.com/in/app/x/id310633997").url_country == "in"
    assert parse_app("https://apps.apple.com/app/id310633997").url_country is None
    assert parse_app("310633997").url_country is None


def test_google_play_link_says_so():
    with pytest.raises(ConfigError, match="Google Play links are not supported"):
        parse_app("https://play.google.com/store/apps/details?id=com.whatsapp")


@pytest.mark.parametrize(
    "raw",
    [
        "https://example.com/app/id310633997",
        "https://apps.apple.com.evil.test/us/app/id310633997",
        "ftp://apps.apple.com/us/app/id310633997",
        "whatsapp",
        "id12ab",
        "1234567890123",
    ],
)
def test_non_apple_input_is_rejected(raw):
    with pytest.raises(ConfigError, match="not an Apple App Store link"):
        parse_app(raw)


def test_short_numeric_id_is_left_for_apple_to_judge():
    assert parse_app("1234").app_id == "1234"


def test_apple_link_without_an_id_explains_where_to_find_it():
    with pytest.raises(ConfigError, match="has no app id"):
        parse_app("https://apps.apple.com/us/charts/iphone")


def test_urls_follow_apple_feed_shape():
    assert reviews_url("https://itunes.apple.com", "1", "us", 3) == (
        "https://itunes.apple.com/us/rss/customerreviews/page=3/id=1/sortby=mostrecent/json"
    )
    assert lookup_url("https://itunes.apple.com", "1", "in") == "https://itunes.apple.com/lookup?id=1&country=in"
