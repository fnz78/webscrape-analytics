"""Unit tests for `webscrape_analytics.scraping.client`."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import requests

from webscrape_analytics.scraping.client import (
    RETRYABLE_STATUS_CODES,
    HttpClient,
    HttpClientError,
    RobotsDisallowedError,
)


def _make_response(
    status_code: int = 200,
    content: bytes = b"<html>ok</html>",
    encoding: str | None = "utf-8",
) -> requests.Response:
    """Build a synthetic `requests.Response` without network calls."""
    response = requests.Response()
    response.status_code = status_code
    response._content = content
    response.encoding = encoding
    return response


@pytest.mark.unit
def test_client_sets_descriptive_user_agent_and_timeout() -> None:
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    session.get.side_effect = [
        _make_response(200, b"User-agent: *\nAllow: /\n"),
        _make_response(200, b"<html>books</html>"),
    ]

    client = HttpClient(
        user_agent="test-bot/1.0 (unit-test)",
        timeout_seconds=7.5,
        rate_limit_seconds=0.0,
        session=session,
    )
    html = client.get("https://books.toscrape.com/index.html")

    assert html == "<html>books</html>"
    assert session.headers["User-Agent"] == "test-bot/1.0 (unit-test)"
    assert session.get.call_args_list[1].kwargs["timeout"] == 7.5


@pytest.mark.unit
def test_client_configures_retry_adapter_on_owned_session() -> None:
    with HttpClient(max_retries=4, retry_backoff_seconds=0.25) as client:
        adapter = client.session.get_adapter("https://books.toscrape.com/")
        retries = adapter.max_retries
        assert retries.total == 4
        assert retries.backoff_factor == 0.25
        assert set(RETRYABLE_STATUS_CODES).issubset(set(retries.status_forcelist))


@pytest.mark.unit
def test_client_enforces_rate_limit_delay() -> None:
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    session.get.side_effect = [
        _make_response(200, b"<html>page1</html>"),
        _make_response(200, b"<html>page2</html>"),
    ]

    sleeps: list[float] = []
    now = {"value": 10.0}

    def fake_clock() -> float:
        return now["value"]

    def fake_sleep(seconds: float) -> None:
        sleeps.append(round(seconds, 3))
        now["value"] += seconds

    client = HttpClient(
        rate_limit_seconds=1.5,
        respect_robots_txt=False,
        session=session,
        sleep_fn=fake_sleep,
        clock_fn=fake_clock,
    )
    client.get("https://books.toscrape.com/page-1.html")
    now["value"] = 10.4
    client.get("https://books.toscrape.com/page-2.html")

    assert sleeps == [1.1]


@pytest.mark.unit
def test_client_respects_robots_disallow() -> None:
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    session.get.return_value = _make_response(200, b"User-agent: *\nDisallow: /private/\n")

    client = HttpClient(rate_limit_seconds=0.0, respect_robots_txt=True, session=session)
    with pytest.raises(RobotsDisallowedError):
        client.get("https://books.toscrape.com/private/secret.html")

    assert session.get.call_count == 1


@pytest.mark.unit
def test_client_allows_when_robots_txt_returns_404() -> None:
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    session.get.side_effect = [
        _make_response(404, b"Not Found"),
        _make_response(200, b"<html>allowed</html>"),
    ]

    client = HttpClient(rate_limit_seconds=0.0, respect_robots_txt=True, session=session)
    assert client.get("https://books.toscrape.com/index.html") == "<html>allowed</html>"


@pytest.mark.unit
def test_client_raises_http_error_on_404_and_500() -> None:
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    session.get.side_effect = [
        _make_response(404, b"Missing"),
        _make_response(500, b"Server Error"),
    ]

    client = HttpClient(rate_limit_seconds=0.0, respect_robots_txt=False, session=session)
    with pytest.raises(HttpClientError, match="HTTP 404"):
        client.get("https://books.toscrape.com/missing.html")
    with pytest.raises(HttpClientError, match="HTTP 500"):
        client.get("https://books.toscrape.com/error.html")


@pytest.mark.unit
def test_client_wraps_timeout_and_request_exceptions() -> None:
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    session.get.side_effect = [
        requests.Timeout("timed out"),
        requests.ConnectionError("connection reset"),
    ]

    client = HttpClient(rate_limit_seconds=0.0, respect_robots_txt=False, session=session)
    with pytest.raises(HttpClientError, match="timed out"):
        client.get("https://books.toscrape.com/slow.html")
    with pytest.raises(HttpClientError, match="Request failed"):
        client.get("https://books.toscrape.com/down.html")


@pytest.mark.unit
def test_client_fixes_iso_8859_1_utf8_pound_sign() -> None:
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    session.get.return_value = _make_response(
        200,
        "£51.77".encode(),
        encoding="ISO-8859-1",
    )

    client = HttpClient(rate_limit_seconds=0.0, respect_robots_txt=False, session=session)
    assert client.get("https://books.toscrape.com/book.html") == "£51.77"


@pytest.mark.unit
def test_client_validates_configuration_and_url_scheme() -> None:
    with pytest.raises(ValueError, match="timeout_seconds"):
        HttpClient(timeout_seconds=0)
    with pytest.raises(ValueError, match="max_retries"):
        HttpClient(max_retries=-1)
    with pytest.raises(ValueError, match="retry_backoff_seconds"):
        HttpClient(retry_backoff_seconds=-0.1)
    with pytest.raises(ValueError, match="rate_limit_seconds"):
        HttpClient(rate_limit_seconds=-0.5)

    with HttpClient(respect_robots_txt=False) as client, pytest.raises(
        ValueError, match="Unsupported or invalid URL"
    ):
        client.get("ftp://books.toscrape.com/file.html")


@pytest.mark.unit
def test_client_robots_txt_error_and_forbidden_fail_closed() -> None:
    forbidden_session = MagicMock(spec=requests.Session)
    forbidden_session.headers = {}
    forbidden_session.get.return_value = _make_response(403, b"Forbidden")
    forbidden_client = HttpClient(rate_limit_seconds=0.0, session=forbidden_session)
    with pytest.raises(RobotsDisallowedError):
        forbidden_client.get("https://books.toscrape.com/index.html")

    error_session = MagicMock(spec=requests.Session)
    error_session.headers = {}
    error_session.get.side_effect = requests.ConnectionError("dns failure")
    error_client = HttpClient(rate_limit_seconds=0.0, session=error_session)
    with pytest.raises(RobotsDisallowedError):
        error_client.get("https://books.toscrape.com/index.html")

    server_err_session = MagicMock(spec=requests.Session)
    server_err_session.headers = {}
    server_err_session.get.side_effect = [
        _make_response(500, b"Internal Error"),
        _make_response(200, b"<html>ok</html>"),
    ]
    permissive_client = HttpClient(
        rate_limit_seconds=0.0,
        allow_on_robots_error=True,
        session=server_err_session,
    )
    assert permissive_client.get("https://books.toscrape.com/index.html") == "<html>ok</html>"
