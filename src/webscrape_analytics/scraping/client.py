"""HTTP client module for polite, resilient web requests.

Responsibility:
    Manage a reusable `requests.Session` with a descriptive User-Agent header,
    request timeouts, retry/backoff policies for temporary failures, HTTP error
    handling, configurable delays between requests, and `robots.txt` checks.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from types import TracebackType
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "webscrape-analytics/0.1.0 (educational-project; +https://books.toscrape.com/)"
RETRYABLE_STATUS_CODES: tuple[int, ...] = (429, 500, 502, 503, 504)


class HttpClientError(RuntimeError):
    """Raised when an HTTP request fails after retries or returns an error status."""


class RobotsDisallowedError(HttpClientError):
    """Raised when fetching a URL is disallowed by `robots.txt` or access policy."""


class HttpClient:
    """Reusable HTTP client with retries, rate limiting, and `robots.txt` compliance."""

    def __init__(
        self,
        *,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout_seconds: float = 15.0,
        max_retries: int = 3,
        retry_backoff_seconds: float = 1.0,
        rate_limit_seconds: float = 0.5,
        respect_robots_txt: bool = True,
        allow_on_robots_error: bool = False,
        session: requests.Session | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError(f"timeout_seconds must be > 0, got {timeout_seconds}")
        if max_retries < 0:
            raise ValueError(f"max_retries must be >= 0, got {max_retries}")
        if retry_backoff_seconds < 0:
            raise ValueError(f"retry_backoff_seconds must be >= 0, got {retry_backoff_seconds}")
        if rate_limit_seconds < 0:
            raise ValueError(f"rate_limit_seconds must be >= 0, got {rate_limit_seconds}")

        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self.rate_limit_seconds = rate_limit_seconds
        self.respect_robots_txt = respect_robots_txt
        self.allow_on_robots_error = allow_on_robots_error

        self._sleep_fn = sleep_fn
        self._clock_fn = clock_fn
        self._last_request_time: float | None = None
        self._robots_cache: dict[str, RobotFileParser | None] = {}

        self._owns_session = session is None
        self.session = session if session is not None else requests.Session()
        self._configure_session()

    def _configure_session(self) -> None:
        """Apply default headers and mount retry-enabled HTTP adapters."""
        self.session.headers.update(
            {
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-GB,en;q=0.9",
            }
        )
        if self._owns_session:
            retry_strategy = Retry(
                total=self.max_retries,
                connect=self.max_retries,
                read=self.max_retries,
                status=self.max_retries,
                backoff_factor=self.retry_backoff_seconds,
                status_forcelist=RETRYABLE_STATUS_CODES,
                allowed_methods=frozenset({"GET", "HEAD"}),
                respect_retry_after_header=True,
                raise_on_status=False,
            )
            adapter = HTTPAdapter(max_retries=retry_strategy)
            self.session.mount("http://", adapter)
            self.session.mount("https://", adapter)

    def _enforce_rate_limit(self) -> None:
        """Sleep as needed so consecutive requests respect `rate_limit_seconds`."""
        if self.rate_limit_seconds <= 0 or self._last_request_time is None:
            return
        elapsed = self._clock_fn() - self._last_request_time
        remaining = self.rate_limit_seconds - elapsed
        if remaining > 0:
            logger.debug("Rate limit delay: sleeping %.3fs", remaining)
            self._sleep_fn(remaining)

    def _get_origin(self, url: str) -> str:
        """Return `scheme://netloc` for a validated HTTP(S) URL."""
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"Unsupported or invalid URL: {url!r}")
        return f"{parsed.scheme}://{parsed.netloc}"

    def _load_robots_parser(self, origin: str) -> RobotFileParser | None:
        """Fetch and parse `robots.txt` for an origin, caching the result."""
        if origin in self._robots_cache:
            return self._robots_cache[origin]

        robots_url = f"{origin}/robots.txt"
        logger.debug("Fetching robots.txt policy from %s", robots_url)
        parser = RobotFileParser()
        parser.set_url(robots_url)

        try:
            self._enforce_rate_limit()
            response = self.session.get(robots_url, timeout=self.timeout_seconds)
            self._last_request_time = self._clock_fn()
        except requests.RequestException as exc:
            logger.warning("Could not fetch %s: %s", robots_url, exc)
            self._robots_cache[origin] = None
            return None

        if response.status_code == 404:
            logger.info("No robots.txt found at %s (404); proceeding politely.", robots_url)
            parser.allow_all = True
            self._robots_cache[origin] = parser
            return parser

        if response.status_code in {401, 403}:
            logger.warning(
                "Access to %s denied (HTTP %d); disallowing crawling for origin.",
                robots_url,
                response.status_code,
            )
            parser.disallow_all = True
            self._robots_cache[origin] = parser
            return parser

        if response.status_code >= 400:
            logger.warning(
                "Unexpected HTTP %d while fetching %s.",
                response.status_code,
                robots_url,
            )
            self._robots_cache[origin] = None
            return None

        parser.parse(response.text.splitlines())
        self._robots_cache[origin] = parser
        return parser

    def is_allowed(self, url: str) -> bool:
        """Return True if fetching `url` is permitted by `robots.txt`."""
        origin = self._get_origin(url)
        if not self.respect_robots_txt:
            return True

        parser = self._load_robots_parser(origin)
        if parser is None:
            return self.allow_on_robots_error

        allowed = parser.can_fetch(self.user_agent, url)
        if not allowed:
            logger.warning("Blocked by robots.txt policy: %s", url)
        return allowed

    def _decode_response_text(self, response: requests.Response) -> str:
        """Decode response bytes safely, preferring UTF-8 over ISO-8859-1 fallback."""
        encoding = response.encoding
        if not encoding or encoding.lower() == "iso-8859-1":
            try:
                return response.content.decode("utf-8")
            except UnicodeDecodeError:
                apparent = getattr(response, "apparent_encoding", None)
                response.encoding = apparent or "utf-8"
        return response.text

    def get(self, url: str) -> str:
        """Fetch the HTML text content for `url`, respecting rate limits and `robots.txt`."""
        self._get_origin(url)
        if not self.is_allowed(url):
            raise RobotsDisallowedError(f"URL disallowed by robots.txt policy: {url}")

        self._enforce_rate_limit()
        logger.info("GET %s", url)

        try:
            response = self.session.get(url, timeout=self.timeout_seconds)
            self._last_request_time = self._clock_fn()
        except requests.Timeout as exc:
            logger.error("Request timed out for %s after %.1fs: %s", url, self.timeout_seconds, exc)
            raise HttpClientError(f"Request timed out for {url}") from exc
        except requests.RequestException as exc:
            logger.error("Request failed for %s: %s", url, exc)
            raise HttpClientError(f"Request failed for {url}: {exc}") from exc

        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            status = getattr(response, "status_code", "unknown")
            logger.error("HTTP error %s while fetching %s: %s", status, url, exc)
            raise HttpClientError(f"HTTP {status} error for {url}") from exc

        logger.debug(
            "Fetched %s (HTTP %d, %d bytes)",
            url,
            response.status_code,
            len(response.content),
        )
        return self._decode_response_text(response)

    def close(self) -> None:
        """Close the underlying HTTP session if owned by this client."""
        if self._owns_session:
            self.session.close()
            logger.debug("Closed HTTP session.")

    def __enter__(self) -> HttpClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
