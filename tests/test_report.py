from src.report import run_failed, status_message, summary
from src.service import TargetResult


def result(status="ok", returned=0, new=0, error=None, app="1", country="us"):
    return TargetResult(app, country, app, status=status, returned=returned, new=new, error=error)


def test_clean_run_message_counts_reviews_apps_and_stores():
    msg = status_message([result(returned=10, new=4), result(returned=5, app="2", country="in")])
    assert msg == "15 review(s) saved, 4 new, from 2 app(s) in 2 country store(s)."


def test_zero_reviews_explains_it_is_apples_answer():
    assert "no matching reviews" in status_message([result()])


def test_problems_lead_with_the_first_reason_without_double_periods():
    msg = status_message([result("app_not_found", error="App 1 is not available."), result("failed", error="x.")])
    assert "2 need attention. App 1 is not available (1 more)." in msg
    assert ".." not in msg


def test_run_fails_only_when_nothing_was_usable():
    assert run_failed([result("app_not_found"), result("country_not_available"), result("failed")])
    assert not run_failed([result("failed"), result("partial")])
    assert not run_failed([result("budget_reached")])
    assert not run_failed([result("ok")])


def test_summary_lists_each_target():
    data = summary([result(returned=2, new=1)])
    assert data["reviewsReturned"] == 2 and data["newReviews"] == 1
    assert data["targets"][0]["status"] == "ok" and data["targets"][0]["country"] == "us"
