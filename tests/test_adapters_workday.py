"""Tests for catalyst/adapters/workday.py.

Uses recorded fixtures of real responses from Air Products's Workday CXS
API (tests/fixtures/workday_airproducts_page*.json) — never hits the live
endpoint.
"""
import json
import threading
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

from catalyst.adapters.workday import WorkdayAdapter
from catalyst.models import ATS, Employer, Level, Sector

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _load_fixture(name):
    with open(FIXTURES_DIR / name, encoding="utf-8") as f:
        return json.load(f)


def _make_employer(**overrides):
    defaults = dict(
        name="Air Products",
        sector=Sector.SPECIALTY_CHEM,
        ats=ATS.WORKDAY,
        careers_url="https://www.airproducts.com/careers",
        ats_config={"tenant": "airproducts", "wd_host": "wd5", "site": "AP0001"},
        hq_region="Allentown, PA",
    )
    defaults.update(overrides)
    return Employer(**defaults)


def _mock_response(payload, status_code=200):
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = payload
    response.raise_for_status = MagicMock()
    if status_code >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(f"{status_code} error")
    return response


def _patched_session(*payloads):
    """Patch requests.Session so session.post() yields *payloads* in order."""
    session = MagicMock()
    session.post.side_effect = [_mock_response(p) for p in payloads]
    session.__enter__.return_value = session
    session.__exit__.return_value = False
    return patch("catalyst.adapters.workday.requests.Session", return_value=session)


class TestWorkdayAdapter:
    @pytest.fixture(autouse=True)
    def _no_real_sleep(self):
        with patch("catalyst.adapters.workday.time.sleep"):
            yield

    def test_paginates_across_pages(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        page2 = _load_fixture("workday_airproducts_page2.json")
        empty_page = {"total": 0, "jobPostings": []}

        with _patched_session(page1, page2, empty_page):
            postings = WorkdayAdapter().fetch(_make_employer())

        assert len(postings) == 6
        titles = {p.title for p in postings}
        assert "Sr Contract Administrator" in titles
        assert "Senior Turbomachinery Design Engineer" in titles

    def test_sleeps_between_pages_but_not_after_the_last_one(self):
        # CLAUDE.md: 2s minimum between requests to the same host.
        job = {"title": "A", "externalPath": "/job/a", "locationsText": "X", "postedOn": "Posted Today"}
        page1 = {"total": 23, "jobPostings": [job] * 20}
        page2 = {"total": 0, "jobPostings": [job] * 3}

        with _patched_session(page1, page2), \
             patch("catalyst.adapters.workday.time.sleep") as mock_sleep:
            WorkdayAdapter().fetch(_make_employer())

        mock_sleep.assert_called_once_with(2.0)

    def test_no_sleep_when_only_one_page(self):
        page1 = _load_fixture("workday_airproducts_page1.json")  # 3 postings, total=396 but small fixture
        with _patched_session({"total": 3, "jobPostings": page1["jobPostings"]}), \
             patch("catalyst.adapters.workday.time.sleep") as mock_sleep:
            WorkdayAdapter().fetch(_make_employer())

        mock_sleep.assert_not_called()

    def test_stops_when_a_page_has_no_postings(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        empty_page = {"total": 0, "jobPostings": []}

        with _patched_session({"total": 3, "jobPostings": page1["jobPostings"]}, empty_page):
            postings = WorkdayAdapter().fetch(_make_employer())

        assert len(postings) == 3

    def test_uses_total_from_first_page_only(self):
        # First page claims total=3 (matches its own postings); a bogus
        # total=0 on a later page must NOT stop pagination early.
        job = {"title": "A", "externalPath": "/job/a", "locationsText": "X", "postedOn": "Posted Today"}
        page1 = {"total": 23, "jobPostings": [job] * 20}  # a full page; more remain
        page2 = {"total": 0, "jobPostings": [job] * 3}  # the real total's remainder

        with _patched_session(page1, page2):
            postings = WorkdayAdapter().fetch(_make_employer())

        assert len(postings) == 23  # 20 from page1 + 3 from page2, page2's total=0 ignored

    def test_builds_absolute_deep_link_from_external_path(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        with _patched_session(page1, {"total": 0, "jobPostings": []}):
            postings = WorkdayAdapter().fetch(_make_employer())

        first = postings[0]
        assert first.url == (
            "https://airproducts.wd5.myworkdayjobs.com/en-US/AP0001"
            "/job/Duba-Saudi-Arabia/Sr-Contract-Administrator_JR-2026-22165"
        )

    def test_parses_location(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        with _patched_session(page1, {"total": 0, "jobPostings": []}):
            postings = WorkdayAdapter().fetch(_make_employer())
        assert postings[0].location == "Duba, Saudi Arabia"

    def test_parses_posted_today(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        with _patched_session(page1, {"total": 0, "jobPostings": []}):
            postings = WorkdayAdapter().fetch(_make_employer())
        assert postings[0].posted_date == date.today()

    def test_parses_posted_days_ago(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        with _patched_session(page1, {"total": 0, "jobPostings": []}):
            postings = WorkdayAdapter().fetch(_make_employer())
        # "Posted 8 Days Ago"
        assert postings[1].posted_date == date.today() - timedelta(days=8)

    def test_parses_posted_yesterday(self):
        page = {
            "total": 1,
            "jobPostings": [
                {"title": "X", "externalPath": "/job/x", "locationsText": "Y", "postedOn": "Posted Yesterday"}
            ],
        }
        with _patched_session(page):
            postings = WorkdayAdapter().fetch(_make_employer())
        assert postings[0].posted_date == date.today() - timedelta(days=1)

    def test_parses_posted_30_plus_days_ago_as_floor(self):
        page2 = _load_fixture("workday_airproducts_page2.json")
        with _patched_session(page2, {"total": 0, "jobPostings": []}):
            postings = WorkdayAdapter().fetch(_make_employer())
        # "Posted 30+ Days Ago" — treated as a 30-day floor, not exact precision.
        assert postings[0].posted_date == date.today() - timedelta(days=30)

    def test_sets_employer_and_sector_from_employer(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        employer = _make_employer(name="Air Products", sector=Sector.SPECIALTY_CHEM)
        with _patched_session(page1, {"total": 0, "jobPostings": []}):
            postings = WorkdayAdapter().fetch(employer)
        assert all(p.employer == "Air Products" for p in postings)
        assert all(p.sector is Sector.SPECIALTY_CHEM for p in postings)

    def test_level_and_score_are_unclassified_placeholders(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        with _patched_session(page1, {"total": 0, "jobPostings": []}):
            postings = WorkdayAdapter().fetch(_make_employer())
        assert all(p.level is Level.UNKNOWN for p in postings)
        assert all(p.score == 0.0 for p in postings)
        assert all(p.tags == [] for p in postings)

    def test_raw_holds_untouched_payload(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        with _patched_session(page1, {"total": 0, "jobPostings": []}):
            postings = WorkdayAdapter().fetch(_make_employer())
        assert postings[0].raw == page1["jobPostings"][0]

    def test_incomplete_ats_config_returns_empty_without_request(self):
        with patch("catalyst.adapters.workday.requests.Session") as mock_session_cls:
            postings = WorkdayAdapter().fetch(_make_employer(ats_config={"tenant": "airproducts"}))
        assert postings == []
        mock_session_cls.assert_not_called()

    def test_http_error_degrades_to_empty_list(self):
        session = MagicMock()
        session.post.return_value = _mock_response({}, status_code=500)
        session.__enter__.return_value = session
        session.__exit__.return_value = False
        with patch("catalyst.adapters.workday.requests.Session", return_value=session):
            postings = WorkdayAdapter().fetch(_make_employer())
        assert postings == []

    def test_http_error_is_not_retried(self):
        # An HTTP error status is a real response, not a network hiccup —
        # retrying it just wastes the 5s backoff on something that will
        # deterministically fail the same way again.
        session = MagicMock()
        session.post.return_value = _mock_response({}, status_code=500)
        session.__enter__.return_value = session
        session.__exit__.return_value = False
        with patch("catalyst.adapters.workday.requests.Session", return_value=session):
            WorkdayAdapter().fetch(_make_employer())
        assert session.post.call_count == 1

    def test_connection_error_degrades_to_empty_list(self):
        session = MagicMock()
        session.post.side_effect = requests.ConnectionError("boom")
        session.__enter__.return_value = session
        session.__exit__.return_value = False
        with patch("catalyst.adapters.workday.requests.Session", return_value=session):
            postings = WorkdayAdapter().fetch(_make_employer())
        assert postings == []

    def test_connection_error_is_retried_once(self):
        session = MagicMock()
        session.post.side_effect = requests.ConnectionError("boom")
        session.__enter__.return_value = session
        session.__exit__.return_value = False
        with patch("catalyst.adapters.workday.requests.Session", return_value=session):
            WorkdayAdapter().fetch(_make_employer())
        assert session.post.call_count == 2  # 1 initial attempt + 1 retry, then gives up

    def test_timeout_is_retried_once(self):
        session = MagicMock()
        session.post.side_effect = requests.Timeout("timed out")
        session.__enter__.return_value = session
        session.__exit__.return_value = False
        with patch("catalyst.adapters.workday.requests.Session", return_value=session):
            postings = WorkdayAdapter().fetch(_make_employer())
        assert postings == []
        assert session.post.call_count == 2

    def test_retry_waits_before_retrying(self):
        session = MagicMock()
        session.post.side_effect = requests.ConnectionError("boom")
        session.__enter__.return_value = session
        session.__exit__.return_value = False
        with patch("catalyst.adapters.workday.requests.Session", return_value=session), \
             patch("catalyst.adapters.workday.time.sleep") as mock_sleep:
            WorkdayAdapter().fetch(_make_employer())
        mock_sleep.assert_called_once_with(5)

    def test_connection_error_then_success_returns_postings(self):
        # A transient reset on the first attempt shouldn't lose real data if
        # the retry succeeds.
        page1 = _load_fixture("workday_airproducts_page1.json")
        session = MagicMock()
        session.post.side_effect = [
            requests.ConnectionError("boom"),          # attempt 1: fails immediately
            _mock_response(page1),                     # attempt 2, page 1: succeeds
            _mock_response({"total": 0, "jobPostings": []}),  # attempt 2, page 2: ends pagination
        ]
        session.__enter__.return_value = session
        session.__exit__.return_value = False
        with patch("catalyst.adapters.workday.requests.Session", return_value=session):
            postings = WorkdayAdapter().fetch(_make_employer())
        assert len(postings) == 3
        assert postings[0].title == "Sr Contract Administrator"

    def test_malformed_json_degrades_to_empty_list(self):
        response = MagicMock()
        response.raise_for_status = MagicMock()
        response.json.side_effect = ValueError("not json")
        session = MagicMock()
        session.post.return_value = response
        session.__enter__.return_value = session
        session.__exit__.return_value = False
        with patch("catalyst.adapters.workday.requests.Session", return_value=session):
            postings = WorkdayAdapter().fetch(_make_employer())
        assert postings == []

    def test_requests_correct_jobs_url(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        session = MagicMock()
        session.post.side_effect = [_mock_response(page1), _mock_response({"total": 0, "jobPostings": []})]
        session.__enter__.return_value = session
        session.__exit__.return_value = False
        with patch("catalyst.adapters.workday.requests.Session", return_value=session):
            WorkdayAdapter().fetch(_make_employer())
        args, _ = session.post.call_args_list[0]
        assert args[0] == "https://airproducts.wd5.myworkdayjobs.com/wday/cxs/airproducts/AP0001/jobs"

    def test_requests_body_shape(self):
        page1 = _load_fixture("workday_airproducts_page1.json")
        session = MagicMock()
        session.post.side_effect = [_mock_response(page1), _mock_response({"total": 0, "jobPostings": []})]
        session.__enter__.return_value = session
        session.__exit__.return_value = False
        with patch("catalyst.adapters.workday.requests.Session", return_value=session):
            WorkdayAdapter().fetch(_make_employer())
        _, kwargs = session.post.call_args_list[0]
        assert kwargs["json"] == {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""}


class TestWorkdayHostLock:
    """No autouse time.sleep patch here — this class's fetches never reach a
    page-delay or retry-wait call, so there's nothing to mock, and keeping
    that patch out avoids any doubt about whether it's masking the result.
    """

    def test_serializes_concurrent_fetches_across_employers(self):
        # Real threads, not mocks — this is checking actual serialization
        # behavior of a threading.Lock, which a mock can't demonstrate.
        active = {"current": 0, "max": 0}
        active_lock = threading.Lock()

        def slow_post(*args, **kwargs):
            with active_lock:
                active["current"] += 1
                active["max"] = max(active["max"], active["current"])
            # Not time.sleep(): this class has no time.sleep patch, and using
            # a different primitive keeps that fact irrelevant either way.
            threading.Event().wait(0.05)
            with active_lock:
                active["current"] -= 1
            response = MagicMock()
            response.raise_for_status = MagicMock()
            response.json.return_value = {"total": 0, "jobPostings": []}
            return response

        session = MagicMock()
        session.post.side_effect = slow_post
        session.__enter__.return_value = session
        session.__exit__.return_value = False

        employer_a = _make_employer(name="Employer A")
        employer_b = _make_employer(name="Employer B")

        with patch("catalyst.adapters.workday.requests.Session", return_value=session):
            threads = [
                threading.Thread(target=WorkdayAdapter().fetch, args=(employer_a,)),
                threading.Thread(target=WorkdayAdapter().fetch, args=(employer_b,)),
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=5)

        assert active["max"] == 1, "two Workday fetches ran concurrently — the host lock isn't serializing them"


class TestWorkdayFetchDescription:
    @pytest.fixture(autouse=True)
    def _no_sleep(self):
        with patch("catalyst.adapters.workday.time.sleep"):
            yield

    def _posting(self, external_path="/job/Boise-ID/Intern---Dry-Etch_JR107326"):
        from catalyst.models import Posting
        return Posting(
            employer="Micron", title="Intern - Process Development Engineer, Dry Etch",
            url=None, location="Boise, ID", posted_date=None, first_seen=date.today(),
            sector=Sector.SEMICONDUCTOR, level=Level.UNKNOWN, score=0.0, tags=[],
            raw={"externalPath": external_path} if external_path else {},
        )

    def test_requests_cxs_detail_url_and_returns_plain_text(self):
        employer = _make_employer(name="Micron", ats_config={"tenant": "micron", "wd_host": "wd1", "site": "External"})
        payload = {"jobPostingInfo": {"jobDescription": "<ul><li>Currently pursuing an M.S. or Ph.D.</li></ul>"}}
        with patch("catalyst.adapters.workday.requests.get", return_value=_mock_response(payload)) as get:
            text = WorkdayAdapter().fetch_description(employer, self._posting())
        assert get.call_args[0][0] == (
            "https://micron.wd1.myworkdayjobs.com/wday/cxs/micron/External/job/Boise-ID/Intern---Dry-Etch_JR107326"
        )
        assert "Currently pursuing an M.S. or Ph.D." in text
        assert "<li>" not in text

    def test_http_error_returns_none(self):
        employer = _make_employer()
        with patch("catalyst.adapters.workday.requests.get", return_value=_mock_response({}, status_code=500)):
            assert WorkdayAdapter().fetch_description(employer, self._posting()) is None

    def test_connection_error_returns_none(self):
        employer = _make_employer()
        with patch("catalyst.adapters.workday.requests.get", side_effect=requests.ConnectionError("reset")):
            assert WorkdayAdapter().fetch_description(employer, self._posting()) is None

    def test_no_external_path_makes_no_request(self):
        employer = _make_employer()
        with patch("catalyst.adapters.workday.requests.get") as get:
            assert WorkdayAdapter().fetch_description(employer, self._posting(external_path=None)) is None
        get.assert_not_called()
