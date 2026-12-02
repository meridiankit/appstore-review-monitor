from datetime import UTC, datetime
from pathlib import Path

import pytest

from meridiankit_core.errors import ParseError
from src.parse import parse_feed, parse_lookup

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_real_apple_page_parses_every_review():
    page = parse_feed(load("real_us_page1.json"))
    assert len(page.reviews) == 50
    assert page.skipped == 0
    assert page.last_page == 10
    assert len({r.review_id for r in page.reviews}) == 50

    first = page.reviews[0]
    assert first.review_id == "14857205033"
    assert first.rating == 1
    assert first.title == "sticker update is bad"
    assert first.text.startswith("hi can you guys undo")
    assert first.version == "26.46.74"
    assert first.author == "Taytay_13swift"
    assert first.author_url == "https://itunes.apple.com/us/reviews/id408234491"
    assert first.date == datetime(2026, 12, 1, 8, 45, 54, tzinfo=UTC)
    assert all(1 <= r.rating <= 5 and r.text for r in page.reviews)


def test_empty_feed_has_no_entry_key_and_no_last_page():
    page = parse_feed(load("empty_feed.json"))
    assert page.reviews == [] and page.skipped == 0 and page.last_page is None


def test_single_review_comes_as_an_object_not_a_list():
    page = parse_feed(load("single_entry.json"))
    assert [r.review_id for r in page.reviews] == ["1001"]
    assert page.last_page == 1


def test_app_metadata_entry_is_ignored_not_counted_as_bad():
    page = parse_feed(load("app_entry_first.json"))
    assert [r.review_id for r in page.reviews] == ["2001", "2002"]
    assert page.skipped == 0


def test_malformed_entries_are_skipped_and_good_ones_kept():
    page = parse_feed(load("malformed_entries.json"))
    ids = [r.review_id for r in page.reviews]
    assert ids == ["3004", "3005", "3006", "3007"]
    assert page.skipped == 4

    by_id = {r.review_id: r for r in page.reviews}
    assert by_id["3004"].date is None
    assert by_id["3005"].text == ""
    assert by_id["3006"].vote_sum == 0 and by_id["3006"].vote_count == 0 and by_id["3006"].version is None


def test_html_entities_are_decoded_and_emoji_kept():
    review = parse_feed(load("html_entities.json")).reviews[0]
    assert review.title == "Love it & hate it"
    assert review.text.startswith("Crashes on iOS 18 <3 'sometimes' \U0001F621")
    assert review.text.endswith("Still 5 stars \u2764\ufe0f")
    assert "\n\n" in review.text


@pytest.mark.parametrize("name", ["truncated.json", "depth_limit.txt"])
def test_cut_off_or_plain_text_body_is_a_parse_error(name):
    with pytest.raises(ParseError, match="not valid JSON"):
        parse_feed(load(name))


@pytest.mark.parametrize("text", ["", "null", "[]", '{"feed": []}', load("not_a_feed.json")])
def test_json_that_is_not_a_feed_is_a_parse_error(text):
    with pytest.raises(ParseError):
        parse_feed(text)


def test_entry_of_wrong_type_is_a_parse_error():
    with pytest.raises(ParseError, match="unexpected 'entry'"):
        parse_feed('{"feed": {"entry": "oops"}}')


def test_content_given_as_list_prefers_plain_text():
    text = (
        '{"feed": {"entry": [{"id": {"label": "9"}, "im:rating": {"label": "4"},'
        ' "content": [{"label": "<b>html</b>", "attributes": {"type": "html"}},'
        ' {"label": "plain", "attributes": {"type": "text"}}]}]}}'
    )
    assert parse_feed(text).reviews[0].text == "plain"


def test_date_without_timezone_is_treated_as_utc():
    text = '{"feed": {"entry": {"id": {"label": "9"}, "im:rating": {"label": "4"}, "updated": {"label": "2026-11-01T10:00:00"}}}}'
    assert parse_feed(text).reviews[0].date == datetime(2026, 11, 1, 10, tzinfo=UTC)


def test_lookup_reads_app_details():
    info = parse_lookup(load("lookup_whatsapp.json"))
    assert info is not None
    assert info.name == "WhatsApp"
    assert info.url and info.url.startswith("https://apps.apple.com/")
    assert info.rating_count and info.rating_count > 0


def test_lookup_with_no_results_means_app_not_in_this_store():
    assert parse_lookup(load("lookup_missing.json")) is None


@pytest.mark.parametrize("text", ["", "<html>", '{"resultCount": 1}'])
def test_broken_lookup_is_a_parse_error(text):
    with pytest.raises(ParseError):
        parse_lookup(text)
