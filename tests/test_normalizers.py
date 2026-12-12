
from datetime import datetime, timezone
from email.utils import format_datetime

import pytest

from collectors.normalizers import (
    normalize_arxiv_entry,
    normalize_github_repo,
    normalize_hn_item,
    normalize_rss_entry,
)
from core.models import ContentType, SourceType


def test_google_news_rss():
    item = normalize_rss_entry(
        {
            "title": "AI Agent News",
            "link": "https://example.com/news",
            "published": "Fri, 11 Dec 2026 10:00:00 GMT",
            "summary": "<p>AI agent update</p>",
        },
        source="Google News",
    )

    assert item.source == "Google News"
    assert item.source_type == SourceType.MEDIA
    assert item.content_type == ContentType.NEWS
    assert item.title == "AI Agent News"
    assert item.summary == "AI agent update"
    assert item.published_at == datetime(
        2026, 12, 11, 10, 0, tzinfo=timezone.utc
    )


def test_official_rss():
    item = normalize_rss_entry(
        {
            "title": "Official AI Update",
            "link": "https://example.com/official",
        },
        source="OpenAI",
        source_type=SourceType.OFFICIAL,
    )

    assert item.source_type == SourceType.OFFICIAL
    assert item.content_type == ContentType.NEWS
    assert item.published_at is None


def test_github_repository():
    item = normalize_github_repo(
        {
            "full_name": "example/ai-agent",
            "html_url": "https://github.com/example/ai-agent",
            "description": "An AI agent project",
            "language": "Python",
            "updated_at": "2026-12-12T08:00:00Z",
        }
    )

    assert item.title == "example/ai-agent"
    assert item.source == "GitHub"
    assert item.source_type == SourceType.CODE_HOST
    assert item.content_type == ContentType.REPOSITORY
    assert item.summary == "An AI agent project"
    assert item.language == "Python"

    # 仓库更新时间不能冒充新闻发布时间。
    assert item.published_at is None


def test_hacker_news_story():
    item = normalize_hn_item(
        {
            "id": 12345,
            "title": "AI Agent Discussion",
            "url": "https://example.com/article",
            "time": 1797062400,
        }
    )

    assert item.source == "Hacker News"
    assert item.source_type == SourceType.COMMUNITY
    assert item.content_type == ContentType.DISCUSSION
    assert item.url == "https://example.com/article"
    assert item.published_at == datetime.fromtimestamp(
        1797062400, tz=timezone.utc
    )


def test_hacker_news_without_external_url():
    item = normalize_hn_item(
        {
            "id": 12345,
            "title": "Discussion without external URL",
            "time": 1797062400,
        }
    )

    assert item.url == (
        "https://news.ycombinator.com/item?id=12345"
    )


def test_hacker_news_missing_id_rejected():
    with pytest.raises(ValueError):
        normalize_hn_item({"title": "Missing ID"})


def test_arxiv_entry():
    item = normalize_arxiv_entry(
        {
            "title": "A Study of AI Agents",
            "link": "https://arxiv.org/abs/2601.12345",
            "published": format_datetime(
                datetime(2026, 12, 12, tzinfo=timezone.utc)
            ),
            "summary": "Research abstract",
        }
    )

    assert item.source == "arXiv"
    assert item.source_type == SourceType.PREPRINT
    assert item.content_type == ContentType.PAPER
    assert item.title == "A Study of AI Agents"
    assert item.summary == "Research abstract"


def test_rss_invalid_date_does_not_fake_publish_time():
    item = normalize_rss_entry(
        {
            "title": "Unknown Date",
            "link": "https://example.com/unknown-date",
            "published": "not-a-valid-date",
        },
        source="Test RSS",
    )

    assert item.published_at is None
    assert item.collected_at.tzinfo is not None


def test_normalized_items_have_dedup_keys():
    item = normalize_github_repo(
        {
            "full_name": "example/project",
            "html_url": "https://github.com/example/project",
        }
    )

    assert len(item.dedup_key) == 64
