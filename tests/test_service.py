from datetime import UTC, datetime

import pytest

from meridiankit_core.charge import unlimited
from src.config import load_input
from src.service import ReviewCollector, state_key
from tests.fakes import BASE, EMPTY_LOOKUP, FakeApple, FakeDataset, FakeState, boom, entry, feed, sink

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def collector(apple, dataset, state, allowed=unlimited):
    return ReviewCollector(apple, sink(dataset, allowed), state, base_url=BASE, clock=lambda: NOW)


def page(ids, *, last=10, rating=5, start_day=28):
    return (200, feed([entry(str(i), rating=rating, day=max(1, start_day - n // 24), hour=23 - n % 24) for n, i in enumerate(ids)], last=last))


def run_input(**overrides):
    raw = {"apps": ["111111"], "countries": ["us"], **overrides}
    return load_input(raw)


async def collect(apple, dataset=None, state=None, allowed=unlimited, **overrides):
    dataset = dataset or FakeDataset()
    state = state or FakeState()
    cfg, apps = run_input(**overrides)
    results = await collector(apple, dataset, state, allowed).run(cfg, apps)
    return results, dataset, state


async def test_happy_path_saves_every_field_a_buyer_reads():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(1, 4), last=1)], name="Acme")
    [result], dataset, _ = await collect(apple)

    assert result.status == "ok" and result.error is None
    assert (result.returned, result.new, result.pages) == (3, 3, 1)
    row = dataset.rows[0]
    assert row["appName"] == "Acme" and row["appId"] == "111111" and row["country"] == "us"
    assert row["reviewId"] == row["externalId"] == "1"
    assert row["rating"] == 5 and row["title"] == "Title 1" and row["text"] == "Body 1"
    assert row["version"] == "1.0" and row["author"] == "user1"
    assert row["date"] == "2026-11-29T06:00:00+00:00"
    assert row["change"] == "new"
    assert row["fetchedAt"] == "2026-12-02T12:00:00+00:00"
    assert row["sourceUrl"].endswith("/us/rss/customerreviews/page=1/id=111111/sortby=mostrecent/json")
    assert dataset.charged == 3


async def test_follows_pages_until_the_cap_and_stops_reading():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(n * 50, n * 50 + 50)) for n in range(10)])
    [result], dataset, _ = await collect(apple, maxReviewsPerApp=120)

    assert result.returned == 120 and len(dataset.rows) == 120
    assert apple.page_calls("111111", "us") == [1, 2, 3]


async def test_stops_at_apples_last_page_without_asking_for_more():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(0, 50), last=2), page(range(50, 60), last=2)])
    [result], _, _ = await collect(apple, maxReviewsPerApp=500)
    assert result.returned == 60 and result.status == "ok"
    assert apple.page_calls("111111", "us") == [1, 2]


async def test_depth_limit_400_after_page_one_ends_quietly():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(0, 50), last=None)])
    [result], _, _ = await collect(apple, maxReviewsPerApp=500)
    assert result.status == "ok" and result.returned == 50
    assert apple.page_calls("111111", "us") == [1, 2]


async def test_never_reads_past_ten_pages():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(n * 50, n * 50 + 50), last=None) for n in range(12)])
    [result], _, _ = await collect(apple, maxReviewsPerApp=500)
    assert result.returned == 500
    assert apple.page_calls("111111", "us") == list(range(1, 11))


async def test_app_with_no_reviews_succeeds_with_zero_rows_and_no_charge():
    apple = FakeApple()
    apple.app("111111", "us", [(200, feed([], last=None))])
    [result], dataset, state = await collect(apple)
    assert result.status == "ok" and result.returned == 0
    assert dataset.rows == [] and dataset.charged == 0
    assert state.writes == 0


async def test_rating_filter_keeps_reading_until_enough_matches():
    apple = FakeApple()
    five_star = page(range(0, 50), rating=5)
    one_star = page(range(50, 100), rating=1)
    apple.app("111111", "us", [five_star, one_star, page(range(100, 150), rating=1)])
    [result], dataset, _ = await collect(apple, ratings=["1"], maxReviewsPerApp=60)

    assert result.returned == 60
    assert {r["rating"] for r in dataset.rows} == {1}
    assert result.fetched == 150
    assert apple.page_calls("111111", "us") == [1, 2, 3]
    assert result.note is None


async def test_short_result_after_apples_500_review_limit_is_explained():
    apple = FakeApple()
    pages = [page(range(n * 50, n * 50 + 50), rating=5 if n else 1) for n in range(10)]
    apple.app("111111", "us", pages)
    [result], dataset, _ = await collect(apple, ratings=["1"], maxReviewsPerApp=120)

    assert result.status == "ok" and result.returned == 50
    assert result.note == "Apple only shows the newest 500 reviews per country; 50 of them matched your filters."
    assert result.as_dict()["note"] == result.note


async def test_small_app_with_few_reviews_gets_no_note():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(1, 4), last=1)])
    [result], _, _ = await collect(apple, maxReviewsPerApp=120)
    assert result.returned == 3 and result.note is None


async def test_review_repeated_on_the_next_page_is_returned_once():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(0, 50), last=2), page(range(49, 60), last=2)])
    [result], dataset, _ = await collect(apple, maxReviewsPerApp=500)
    ids = [r["reviewId"] for r in dataset.rows]
    assert len(ids) == len(set(ids)) == 60
    assert result.returned == 60


async def test_malformed_reviews_are_counted_not_returned():
    apple = FakeApple()
    bad = entry("bad", rating=9)
    apple.app("111111", "us", [(200, feed([entry("1"), bad, entry("2")], last=1))])
    [result], dataset, _ = await collect(apple)
    assert [r["reviewId"] for r in dataset.rows] == ["1", "2"]
    assert result.skipped_malformed == 1 and result.status == "ok"


async def test_server_error_on_page_two_keeps_page_one_and_marks_partial():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(0, 50)), boom()])
    [result], dataset, _ = await collect(apple, maxReviewsPerApp=200)
    assert result.status == "partial"
    assert len(dataset.rows) == 50
    assert "page 2" in result.error and "503" in result.error


async def test_truncated_page_keeps_earlier_rows_and_marks_partial():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(0, 50)), (200, '{"feed": {"entry": [')])
    [result], dataset, _ = await collect(apple, maxReviewsPerApp=200)
    assert result.status == "partial" and len(dataset.rows) == 50
    assert "not valid JSON" in result.error


async def test_unexpected_status_on_first_page_fails_that_app_only():
    apple = FakeApple()
    apple.app("111111", "us", [(403, "forbidden")])
    apple.app("222222", "us", [page(range(0, 3), last=1)])
    results, dataset, _ = await collect(apple, apps=["111111", "222222"])
    assert [r.status for r in results] == ["failed", "ok"]
    assert "HTTP 403" in results[0].error
    assert len(dataset.rows) == 3


async def test_unknown_country_is_reported_clearly():
    apple = FakeApple()
    [result], dataset, _ = await collect(apple, countries=["zz"])
    assert result.status == "country_not_available"
    assert "'zz' is not an App Store country" in result.error
    assert dataset.rows == []
    assert apple.page_calls("111111", "zz") == []


async def test_country_rejected_on_first_review_page_is_reported_too():
    apple = FakeApple()
    apple.app("111111", "zz", [(400, "")])
    [result], _, _ = await collect(apple, countries=["zz"])
    assert result.status == "country_not_available"


async def test_app_missing_from_a_store_says_which_store():
    apple = FakeApple()
    apple.lookups[("111111", "us")] = (200, EMPTY_LOOKUP)
    [result], dataset, _ = await collect(apple)
    assert result.status == "app_not_found"
    assert "not available in the 'us' App Store" in result.error
    assert dataset.rows == []


async def test_lookup_network_failure_fails_that_app():
    apple = FakeApple()
    apple.lookups[("111111", "us")] = boom()
    [result], _, _ = await collect(apple)
    assert result.status == "failed" and "Could not look up" in result.error


async def test_every_app_and_country_pair_is_read_with_country_on_each_row():
    apple = FakeApple()
    for app_id in ("111111", "222222"):
        for country in ("us", "in"):
            apple.app(app_id, country, [page([f"{app_id}{country}{i}" for i in range(2)], last=1)])
    results, dataset, _ = await collect(apple, apps=["111111", "222222"], countries=["us", "in"])
    assert [(r.app_id, r.country) for r in results] == [
        ("111111", "us"), ("111111", "in"), ("222222", "us"), ("222222", "in"),
    ]
    assert {(r["appId"], r["country"]) for r in dataset.rows} == {
        ("111111", "us"), ("111111", "in"), ("222222", "us"), ("222222", "in"),
    }


async def test_link_from_another_store_logs_a_warning(caplog):
    apple = FakeApple()
    apple.app("111111", "us", [page([1], last=1)])
    with caplog.at_level("WARNING"):
        await collect(apple, apps=["https://apps.apple.com/in/app/x/id111111"])
    assert "from the 'in' store" in caplog.text


async def test_second_run_marks_seen_reviews_unchanged():
    apple = FakeApple()
    apple.app("111111", "us", [page([1, 2], last=1)])
    _, _, state = await collect(apple)

    apple.app("111111", "us", [page([3, 1, 2], last=1)])
    [result], dataset, _ = await collect(apple, state=state)
    assert {r["reviewId"]: r["change"] for r in dataset.rows} == {"3": "new", "1": "unchanged", "2": "unchanged"}
    assert result.new == 1 and result.returned == 3


async def test_new_only_mode_returns_and_charges_only_new_reviews():
    apple = FakeApple()
    apple.app("111111", "us", [page([1, 2], last=1)])
    _, _, state = await collect(apple, mode="newOnly")

    apple.app("111111", "us", [page([3, 1, 2], last=1)])
    [result], dataset, _ = await collect(apple, state=state, mode="newOnly")
    assert [r["reviewId"] for r in dataset.rows] == ["3"]
    assert dataset.charged == 1 and result.new == 1


async def test_new_only_with_nothing_new_charges_nothing():
    apple = FakeApple()
    apple.app("111111", "us", [page([1, 2], last=1)])
    _, _, state = await collect(apple, mode="newOnly")
    [result], dataset, _ = await collect(apple, state=state, mode="newOnly")
    assert dataset.rows == [] and dataset.charged == 0 and result.status == "ok"


async def test_monitor_names_keep_separate_memories():
    apple = FakeApple()
    apple.app("111111", "us", [page([1], last=1)])
    _, _, state = await collect(apple, mode="newOnly", monitorName="team-a")
    _, dataset, _ = await collect(apple, state=state, mode="newOnly", monitorName="team-b")
    assert [r["reviewId"] for r in dataset.rows] == ["1"]
    assert set(state.data) == {state_key("team-a", "111111", "us"), state_key("team-b", "111111", "us")}


async def test_budget_cut_saves_what_fits_and_keeps_the_rest_new():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(1, 6), last=1)])
    budget = {"left": 2}

    dataset = FakeDataset()

    async def push(data, *, charged_event_name):
        await dataset.push(data, charged_event_name=charged_event_name)
        budget["left"] -= len(data)

    from meridiankit_core.charge import ChargedSink

    cfg, apps = run_input(mode="newOnly")
    state = FakeState()

    def new_run():
        return ReviewCollector(apple, ChargedSink(push, lambda count: min(count, budget["left"]), "review"), state, base_url=BASE, clock=lambda: NOW)

    [result] = await new_run().run(cfg, apps)

    assert result.status == "budget_reached" and result.returned == 2
    assert "2 of 5" in result.error
    seen = state.data[state_key("default", "111111", "us")]["seen"]
    assert set(seen) == {"1", "2"}

    budget["left"] = 100
    [result] = await new_run().run(cfg, apps)
    assert result.status == "ok"
    assert [r["reviewId"] for r in dataset.rows[2:]] == ["3", "4", "5"]


async def test_after_budget_is_spent_remaining_apps_are_skipped():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(1, 4), last=1)])
    apple.app("222222", "us", [page(range(10, 14), last=1)])
    results, dataset, _ = await collect(apple, allowed=lambda count: 0, apps=["111111", "222222"], maxConcurrency=1)
    assert [r.status for r in results] == ["budget_reached", "skipped"]
    assert dataset.rows == []
    assert apple.page_calls("222222", "us") == []


async def test_removed_review_is_reported_only_inside_the_window():
    apple = FakeApple()
    apple.app("111111", "us", [(200, feed([entry("a", day=20), entry("b", day=18), entry("old", day=2)], last=1))])
    _, _, state = await collect(apple)

    apple.app("111111", "us", [(200, feed([entry("a", day=20), entry("c", day=10)], last=1))])
    [result], _, _ = await collect(apple, state=state)
    assert result.removed_review_ids == ["b"]
    seen = state.data[state_key("default", "111111", "us")]["seen"]
    assert "b" not in seen and "old" in seen


async def test_failed_page_never_reports_removals():
    apple = FakeApple()
    apple.app("111111", "us", [page(range(0, 50)), page(range(50, 100))])
    _, _, state = await collect(apple, maxReviewsPerApp=200)

    apple.app("111111", "us", [page(range(0, 50)), boom()])
    [result], _, _ = await collect(apple, state=state, maxReviewsPerApp=200)
    assert result.status == "partial" and result.removed_review_ids == []


async def test_corrupt_saved_state_is_treated_as_first_run():
    apple = FakeApple()
    apple.app("111111", "us", [page([1], last=1)])
    state = FakeState({state_key("default", "111111", "us"): "garbage"})
    [result], dataset, _ = await collect(apple, state=state)
    assert dataset.rows[0]["change"] == "new" and result.status == "ok"


@pytest.mark.parametrize("concurrency", [1, 3, 10])
async def test_results_keep_input_order_at_any_concurrency(concurrency):
    apple = FakeApple()
    ids = [str(100000 + i) for i in range(6)]
    for app_id in ids:
        apple.app(app_id, "us", [page([f"{app_id}-1"], last=1)])
    results, _, _ = await collect(apple, apps=ids, maxConcurrency=concurrency)
    assert [r.app_id for r in results] == ids
