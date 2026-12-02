"""Runs the real actor process against a local fake Apple server.

Pay-per-event is simulated by the Apify SDK, so charging and the user's
maximum charge are exercised without a real account.
"""

import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from tests.fakes import EMPTY_LOOKUP, entry, feed, lookup

ROOT = Path(__file__).resolve().parents[1]
DATASET_ITEM = "apify-default-dataset-item"


def pricing(row_price=0.0):
    # Locally the SDK prices any unlisted event at $1; on Apify an unlisted event is free.
    return {
        "pricingModel": "PAY_PER_EVENT",
        "apifyMarginPercentage": 0.2,
        "createdAt": "2026-12-01T00:00:00.000Z",
        "startedAt": "2026-12-01T00:00:00.000Z",
        "pricingPerEvent": {"actorChargeEvents": {
            "review": {"eventTitle": "Review", "eventPriceUsd": 0.001},
            DATASET_ITEM: {"eventTitle": "Dataset row", "eventPriceUsd": row_price},
        }},
    }

LOOKUP = re.compile(r"^/lookup\?id=(\d+)&country=([a-z]{2})$")
REVIEWS = re.compile(r"^/([a-z]{2})/rss/customerreviews/page=(\d+)/id=(\d+)/sortby=mostrecent/json$")


class Apple(BaseHTTPRequestHandler):
    apps: dict = {}
    hits: list = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.hits.append(self.path)
        if m := LOOKUP.match(self.path):
            app = self.apps.get((m.group(1), m.group(2)))
            if m.group(2) == "zz":
                return self._send(400, "")
            return self._send(200, lookup(app["name"]) if app else EMPTY_LOOKUP)
        if m := REVIEWS.match(self.path):
            country, page, app_id = m.group(1), int(m.group(2)), m.group(3)
            pages = (self.apps.get((app_id, country)) or {}).get("pages", [])
            if page > len(pages):
                return self._send(400, "CustomerReviews RSS page depth is limited to 10")
            status, body = pages[page - 1]
            return self._send(status, body)
        self._send(404, "")

    def _send(self, status, body):
        data = body.encode()
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def reviews(ids, *, last):
    return (200, feed([entry(str(i), rating=1 + int(str(i)[-1]) % 5, day=25 - n // 24, hour=23 - n % 24) for n, i in enumerate(ids)], last=last))


@pytest.fixture
def apple():
    Apple.apps = {
        ("310633997", "us"): {"name": "WhatsApp", "pages": [reviews(range(1000, 1050), last=2), reviews(range(1050, 1060), last=2)]},
        ("310633997", "in"): {"name": "WhatsApp", "pages": [reviews(range(2000, 2003), last=1)]},
    }
    Apple.hits = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Apple)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def run(tmp_path, base_url, actor_input, max_charge=None, row_price=0.0):
    storage = tmp_path / "storage"
    kv = storage / "key_value_stores" / "default"
    kv.mkdir(parents=True, exist_ok=True)
    (kv / "INPUT.json").write_text(json.dumps(actor_input))
    env = {
        **os.environ,
        "APIFY_LOCAL_STORAGE_DIR": str(storage),
        "APPSTORE_BASE_URL": base_url,
        "ACTOR_TEST_PAY_PER_EVENT": "true",
        "APIFY_ACTOR_PRICING_INFO": json.dumps(pricing(row_price)),
        "APIFY_CHARGED_ACTOR_EVENT_COUNTS": json.dumps({"review": 0}),
    }
    env.pop("APIFY_TOKEN", None)
    if max_charge is not None:
        env["ACTOR_MAX_TOTAL_CHARGE_USD"] = str(max_charge)
    proc = subprocess.run([sys.executable, "-m", "src"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    rows = [json.loads(p.read_text()) for p in sorted((storage / "datasets" / "default").glob("0*.json"))]
    summary_file = kv / "SUMMARY.json"
    if not summary_file.exists():
        summary_file = kv / "SUMMARY"
    summary = json.loads(summary_file.read_text()) if summary_file.exists() else None
    return proc, rows, summary


def test_full_run_two_stores_and_a_missing_app(tmp_path, apple):
    proc, rows, summary = run(tmp_path, apple, {
        "apps": ["https://apps.apple.com/us/app/whatsapp-messenger/id310633997", "999999999"],
        "countries": ["us", "in"],
        "maxReviewsPerApp": 500,
    })
    assert proc.returncode == 0, proc.stderr[-3000:]

    assert len(rows) == 63
    assert {r["country"] for r in rows} == {"us", "in"}
    assert all(r["appName"] == "WhatsApp" and r["change"] == "new" for r in rows)
    assert all(r["text"] and r["sourceUrl"].startswith(apple) for r in rows)

    by_target = {(t["appId"], t["country"]): t for t in summary["targets"]}
    assert by_target[("310633997", "us")]["reviewsReturned"] == 60
    assert by_target[("310633997", "us")]["pagesRead"] == 2
    assert by_target[("999999999", "us")]["status"] == "app_not_found"
    assert summary["reviewsReturned"] == 63


def test_scheduled_new_only_run_returns_only_fresh_reviews(tmp_path, apple):
    first, rows, _ = run(tmp_path, apple, {"apps": ["310633997"], "countries": ["in"], "mode": "newOnly"})
    assert first.returncode == 0, first.stderr[-3000:]
    assert len(rows) == 3

    Apple.apps[("310633997", "in")]["pages"] = [reviews([2099, 2000, 2001, 2002], last=1)]
    second, rows, summary = run(tmp_path, apple, {"apps": ["310633997"], "countries": ["in"], "mode": "newOnly"})
    assert second.returncode == 0, second.stderr[-3000:]
    assert [r["reviewId"] for r in rows] == ["2099"]
    assert summary["newReviews"] == 1


def test_maximum_charge_stops_cleanly(tmp_path, apple):
    proc, rows, summary = run(
        tmp_path, apple, {"apps": ["310633997"], "countries": ["us"], "maxReviewsPerApp": 50}, max_charge=0.005,
    )
    assert proc.returncode == 0, proc.stderr[-3000:]
    assert len(rows) == 5
    assert summary["targets"][0]["status"] == "budget_reached"
    assert "5 of 50" in summary["targets"][0]["error"]


def test_paid_dataset_rows_count_against_the_maximum_charge(tmp_path, apple):
    actor_input = {"apps": ["310633997"], "countries": ["us"], "maxReviewsPerApp": 50, "mode": "newOnly"}
    proc, rows, summary = run(tmp_path, apple, actor_input, max_charge=0.005, row_price=0.001)
    assert proc.returncode == 0, proc.stderr[-3000:]
    assert len(rows) == 2
    assert summary["targets"][0]["reviewsReturned"] == 2
    assert "2 of 50" in summary["targets"][0]["error"]

    proc, rows, summary = run(tmp_path, apple, actor_input)
    assert proc.returncode == 0, proc.stderr[-3000:]
    assert [r["reviewId"] for r in rows] == [str(i) for i in range(1002, 1050)]


def test_invalid_input_fails_before_any_request(tmp_path, apple):
    proc, rows, _ = run(tmp_path, apple, {"apps": ["https://play.google.com/store/apps/details?id=x"], "countries": ["us"]})
    assert proc.returncode != 0
    assert rows == []
    assert Apple.hits == []
    assert "Google Play" in proc.stdout + proc.stderr


def test_missing_country_fails_before_any_request(tmp_path, apple):
    proc, rows, _ = run(tmp_path, apple, {"apps": ["310633997"]})
    assert proc.returncode != 0 and rows == [] and Apple.hits == []


def test_run_where_nothing_works_fails_so_schedules_alert(tmp_path, apple):
    proc, rows, summary = run(tmp_path, apple, {"apps": ["999999999"], "countries": ["zz", "us"]})
    assert proc.returncode != 0
    assert rows == []
    assert {t["status"] for t in summary["targets"]} == {"country_not_available", "app_not_found"}
