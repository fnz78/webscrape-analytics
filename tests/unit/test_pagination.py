"""Unit tests for `webscrape_analytics.scraping.pagination`."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from webscrape_analytics.scraping.client import (
    HttpClient,
    HttpClientError,
    RobotsDisallowedError,
)
from webscrape_analytics.scraping.pagination import get_next_page_url, paginate_catalogue
from webscrape_analytics.scraping.parser import parse_html


@pytest.mark.unit
def test_get_next_page_url_resolves_relative_and_strips_fragment(
    listing_page_1_html: str,
    listing_page_2_html: str,
) -> None:
    soup1 = parse_html(listing_page_1_html)
    assert (
        get_next_page_url(soup1, "https://books.toscrape.com/index.html#top")
        == "https://books.toscrape.com/catalogue/page-2.html"
    )
    soup2 = parse_html(listing_page_2_html)
    assert get_next_page_url(soup2, "https://books.toscrape.com/catalogue/page-2.html") is None


@pytest.mark.unit
def test_paginate_catalogue_collects_all_pages(
    listing_page_1_html: str,
    listing_page_2_html: str,
) -> None:
    client = MagicMock(spec=HttpClient)
    pages = {
        "https://books.toscrape.com/index.html": listing_page_1_html,
        "https://books.toscrape.com/catalogue/page-2.html": listing_page_2_html,
    }
    client.get.side_effect = lambda url: pages[url]

    result = paginate_catalogue(client, "https://books.toscrape.com/index.html")

    assert result.stop_reason == "completed"
    assert result.pages_processed == [
        "https://books.toscrape.com/index.html",
        "https://books.toscrape.com/catalogue/page-2.html",
    ]
    assert len(result.records) == 4
    assert result.failed_pages == {}
    assert result.skipped_pages == {}


@pytest.mark.unit
def test_paginate_catalogue_respects_max_pages(listing_page_1_html: str) -> None:
    client = MagicMock(spec=HttpClient)
    client.get.return_value = listing_page_1_html

    result = paginate_catalogue(client, "https://books.toscrape.com/index.html", max_pages=1)

    assert result.stop_reason == "max_pages_reached"
    assert len(result.pages_processed) == 1
    assert len(result.records) == 3


@pytest.mark.unit
def test_paginate_catalogue_prevents_infinite_loop() -> None:
    loop_html = """
    <html><body>
        <h1>Loop</h1>
        <article class="product_pod">
            <p class="star-rating Three"></p>
            <h3><a href="book_1/index.html" title="Book 1">Book 1</a></h3>
            <p class="price_color">£10.00</p>
            <p class="instock availability">In stock</p>
        </article>
        <ul class="pager"><li class="next"><a href="index.html">next</a></li></ul>
    </body></html>
    """
    client = MagicMock(spec=HttpClient)
    client.get.return_value = loop_html

    result = paginate_catalogue(client, "https://books.toscrape.com/index.html")

    assert result.stop_reason == "loop_detected"
    assert result.pages_processed == ["https://books.toscrape.com/index.html"]
    assert client.get.call_count == 1


@pytest.mark.unit
def test_paginate_catalogue_handles_cross_origin_link() -> None:
    external_html = """
    <html><body>
        <h1>External</h1>
        <article class="product_pod">
            <p class="star-rating Four"></p>
            <h3><a href="book_1/index.html" title="Book 1">Book 1</a></h3>
            <p class="price_color">£15.00</p>
            <p class="instock availability">In stock</p>
        </article>
        <ul class="pager"><li class="next"><a href="https://evil.example/page-2.html">next</a></li></ul>
    </body></html>
    """
    client = MagicMock(spec=HttpClient)
    client.get.return_value = external_html

    result = paginate_catalogue(client, "https://books.toscrape.com/index.html")

    assert result.stop_reason == "cross_origin_link"
    assert "https://evil.example/page-2.html" in result.skipped_pages
    assert client.get.call_count == 1


@pytest.mark.unit
def test_paginate_catalogue_handles_fetch_and_robots_failures(
    listing_page_1_html: str,
) -> None:
    client = MagicMock(spec=HttpClient)
    client.get.side_effect = [
        listing_page_1_html,
        HttpClientError("HTTP 503 error"),
    ]
    result = paginate_catalogue(client, "https://books.toscrape.com/index.html")
    assert result.stop_reason == "fetch_failed"
    assert len(result.pages_processed) == 1
    assert "https://books.toscrape.com/catalogue/page-2.html" in result.failed_pages

    robots_client = MagicMock(spec=HttpClient)
    robots_client.get.side_effect = RobotsDisallowedError("disallowed")
    robots_result = paginate_catalogue(robots_client, "https://books.toscrape.com/index.html")
    assert robots_result.stop_reason == "robots_disallowed"
    assert "https://books.toscrape.com/index.html" in robots_result.skipped_pages


@pytest.mark.unit
def test_paginate_catalogue_recovers_after_page_extraction_error(
    listing_page_1_html: str,
    listing_page_2_html: str,
) -> None:
    client = MagicMock(spec=HttpClient)
    pages = {
        "https://books.toscrape.com/index.html": listing_page_1_html,
        "https://books.toscrape.com/catalogue/page-2.html": listing_page_2_html,
    }
    client.get.side_effect = lambda url: pages[url]

    calls = {"count": 0}

    def flaky_extractor(_soup: object, url: str) -> list[dict[str, object]]:
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("broken page 1 markup")
        return [{"title": "Recovered Page 2 Book", "product_url": url}]

    result = paginate_catalogue(
        client,
        "https://books.toscrape.com/index.html",
        page_extractor=flaky_extractor,  # type: ignore[arg-type]
    )
    assert result.stop_reason == "completed"
    assert "https://books.toscrape.com/index.html" in result.failed_pages
    assert result.pages_processed == ["https://books.toscrape.com/catalogue/page-2.html"]
    assert len(result.records) == 1
    assert result.records[0]["title"] == "Recovered Page 2 Book"
