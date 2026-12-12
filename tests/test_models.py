
from datetime import datetime, timezone

import pytest

from core.models import (
    ContentType,
    NewsItem,
    SourceType,
)


def make_item(url: str) -> NewsItem:
    return NewsItem(
        title="Example AI News",
        url=url,
        source="OpenAI",
        source_type=SourceType.OFFICIAL,
        content_type=ContentType.NEWS,
        published_at=datetime(
            2026, 12, 12, 8, 0, tzinfo=timezone.utc
        ),
    )


def test_create_news_item():
    item = make_item("https://example.com/news")

    assert item.title == "Example AI News"
    assert item.source_type == SourceType.OFFICIAL
    assert item.content_type == ContentType.NEWS
    assert item.dedup_key


def test_url_tracking_parameters_do_not_affect_dedup():
    first = make_item(
        "https://example.com/news?utm_source=google"
    )
    second = make_item(
        "https://example.com/news?utm_source=github"
    )

    assert first.dedup_key == second.dedup_key


def test_url_fragment_does_not_affect_dedup():
    first = make_item("https://example.com/news#section1")
    second = make_item("https://example.com/news#section2")

    assert first.dedup_key == second.dedup_key


def test_different_urls_have_different_keys():
    first = make_item("https://example.com/news/1")
    second = make_item("https://example.com/news/2")

    assert first.dedup_key != second.dedup_key


def test_to_dict():
    item = make_item("https://example.com/news")
    data = item.to_dict()

    assert data["source_type"] == "official"
    assert data["content_type"] == "news"
    assert data["published_at"].endswith("+00:00")
    assert data["dedup_key"] == item.dedup_key


def test_invalid_url_rejected():
    with pytest.raises(ValueError):
        make_item("ftp://example.com/file")


def test_naive_datetime_rejected():
    with pytest.raises(ValueError):
        NewsItem(
            title="Test",
            url="https://example.com",
            source="Test",
            source_type=SourceType.MEDIA,
            content_type=ContentType.NEWS,
            published_at=datetime(2026, 12, 12),
        )
