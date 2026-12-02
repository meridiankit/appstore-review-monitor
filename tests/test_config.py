import pytest

from meridiankit_core.errors import ConfigError
from src.config import load_input

APP = "https://apps.apple.com/us/app/whatsapp-messenger/id310633997"


def test_minimal_input_uses_documented_defaults():
    cfg, apps = load_input({"apps": [APP], "countries": ["us"]})
    assert [a.app_id for a in apps] == ["310633997"]
    assert cfg.countries == ["us"]
    assert cfg.max_reviews_per_app == 100
    assert cfg.ratings == [] and cfg.mode == "all"
    assert cfg.monitor_name == "default" and cfg.max_concurrency == 3


@pytest.mark.parametrize("raw", [None, {}, {"apps": [APP]}, {"apps": [APP], "countries": []}, {"apps": [APP], "countries": ["  "]}])
def test_missing_country_is_rejected_not_assumed(raw):
    if raw is None or "apps" not in (raw or {}):
        with pytest.raises(ConfigError):
            load_input(raw)
        return
    with pytest.raises(ConfigError, match="Choose at least one App Store country"):
        load_input(raw)


@pytest.mark.parametrize("apps", [None, [], ["", "  "]])
def test_missing_apps_is_rejected(apps):
    with pytest.raises(ConfigError, match="Add at least one App Store link"):
        load_input({"apps": apps, "countries": ["us"]})


def test_both_missing_reports_both_problems_at_once():
    with pytest.raises(ConfigError) as info:
        load_input({})
    assert "App Store link" in str(info.value) and "country" in str(info.value)


@pytest.mark.parametrize("bad", ["usa", "u", "1n", "U S"])
def test_country_must_be_two_letters(bad):
    with pytest.raises(ConfigError, match="two letters"):
        load_input({"apps": [APP], "countries": [bad]})


def test_countries_are_lowercased_and_deduped():
    cfg, _ = load_input({"apps": [APP], "countries": ["US", "us", " In "]})
    assert cfg.countries == ["us", "in"]


def test_same_app_in_different_forms_is_fetched_once():
    _, apps = load_input({"apps": [APP, "310633997", "id310633997", "284882215"], "countries": ["us"]})
    assert [a.app_id for a in apps] == ["310633997", "284882215"]


def test_every_bad_app_is_listed_before_any_request():
    with pytest.raises(ConfigError) as info:
        load_input({"apps": [APP, "https://play.google.com/store/apps/details?id=x", "whatsapp"], "countries": ["us"]})
    message = str(info.value)
    assert "Google Play" in message and "'whatsapp'" in message


@pytest.mark.parametrize("value,expected", [(["1", "2"], [1, 2]), ([5, "5", 1], [1, 5]), ([], []), (None, [])])
def test_ratings_accept_strings_from_the_ui_and_ints_from_the_api(value, expected):
    cfg, _ = load_input({"apps": [APP], "countries": ["us"], "ratings": value})
    assert cfg.ratings == expected


@pytest.mark.parametrize("value", [["0"], [6], ["five"], "1"])
def test_bad_ratings_are_rejected(value):
    with pytest.raises(ConfigError, match="star rating"):
        load_input({"apps": [APP], "countries": ["us"], "ratings": value})


@pytest.mark.parametrize("value", [0, 501, -5])
def test_max_reviews_out_of_range_is_rejected(value):
    with pytest.raises(ConfigError, match="maxReviewsPerApp|max_reviews_per_app"):
        load_input({"apps": [APP], "countries": ["us"], "maxReviewsPerApp": value})


def test_blank_numbers_fall_back_to_defaults():
    cfg, _ = load_input({"apps": [APP], "countries": ["us"], "maxReviewsPerApp": None, "maxConcurrency": ""})
    assert cfg.max_reviews_per_app == 100 and cfg.max_concurrency == 3


def test_unknown_mode_is_rejected():
    with pytest.raises(ConfigError):
        load_input({"apps": [APP], "countries": ["us"], "mode": "latest"})


@pytest.mark.parametrize("name", ["has space", "a/b", "x" * 41])
def test_monitor_name_must_be_a_safe_key(name):
    with pytest.raises(ConfigError, match="monitorName"):
        load_input({"apps": [APP], "countries": ["us"], "monitorName": name})


def test_blank_monitor_name_means_default():
    cfg, _ = load_input({"apps": [APP], "countries": ["us"], "monitorName": "  "})
    assert cfg.monitor_name == "default"


def test_unknown_fields_are_ignored():
    cfg, _ = load_input({"apps": [APP], "countries": ["us"], "somethingElse": 1})
    assert cfg.countries == ["us"]
