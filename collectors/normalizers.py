
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from time import struct_time
from typing import Any, Mapping

from core.models import ContentType, NewsItem, SourceType


def _get(data: Mapping[str, Any], key: str, default=None):
    """兼容普通字典和 feedparser 的原始字段。"""
    return data.get(key, default)


def _clean_text(value: Any) -> str:
    """去除摘要中的 HTML 标签，保留纯文本。"""
    if value is None:
        return ""

    text = unescape(str(value))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_datetime(
    parsed_value=None,
    text_value=None,
) -> datetime | None:
    """将常见 RSS 时间格式转换为带 UTC 时区的 datetime。"""

    if parsed_value:
        if isinstance(parsed_value, struct_time):
            return datetime(
                *parsed_value[:6],
                tzinfo=timezone.utc,
            )

        if isinstance(parsed_value, (tuple, list)):
            return datetime(
                *parsed_value[:6],
                tzinfo=timezone.utc,
            )

        if isinstance(parsed_value, datetime):
            if parsed_value.tzinfo is None:
                return parsed_value.replace(tzinfo=timezone.utc)
            return parsed_value.astimezone(timezone.utc)

    if not text_value:
        return None

    text = str(text_value).strip()

    try:
        value = datetime.fromisoformat(
            text.replace("Z", "+00:00")
        )
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    except ValueError:
        pass

    try:
        value = parsedate_to_datetime(text)
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def normalize_rss_entry(
    entry: Mapping[str, Any],
    source: str,
    source_type: SourceType = SourceType.MEDIA,
    content_type: ContentType = ContentType.NEWS,
) -> NewsItem:
    """将 Google News、官方 RSS 等 RSS 条目转换为 NewsItem。"""

    return NewsItem(
        title=_clean_text(_get(entry, "title", "")),
        url=_get(entry, "link", ""),
        source=source,
        source_type=source_type,
        content_type=content_type,
        published_at=_parse_datetime(
            _get(entry, "published_parsed")
            or _get(entry, "updated_parsed"),
            _get(entry, "published")
            or _get(entry, "updated"),
        ),
        summary=_clean_text(
            _get(entry, "summary", "")
        ),
        language=_get(entry, "language", "") or "",
    )


def normalize_github_repo(
    repo: Mapping[str, Any],
) -> NewsItem:
    """将 GitHub Search API 仓库结果转换为 NewsItem。"""

    full_name = _get(repo, "full_name", "")
    title = full_name or _get(repo, "name", "")

    return NewsItem(
        title=title,
        url=_get(repo, "html_url", ""),
        source="GitHub",
        source_type=SourceType.CODE_HOST,
        content_type=ContentType.REPOSITORY,
        published_at=None,
        summary=_clean_text(
            _get(repo, "description", "")
        ),
        language=_get(repo, "language", "") or "",
    )


def normalize_hn_item(
    item: Mapping[str, Any],
) -> NewsItem:
    """将 Hacker News Firebase API 故事转换为 NewsItem。"""

    item_id = _get(item, "id")
    if item_id is None:
        raise ValueError("Hacker News item 缺少 id")

    discussion_url = (
        f"https://news.ycombinator.com/item?id={item_id}"
    )

    # 优先保留故事原文链接；没有原文链接时使用讨论页。
    url = _get(item, "url") or discussion_url

    timestamp = _get(item, "time")
    published_at = None

    if timestamp is not None:
        published_at = datetime.fromtimestamp(
            int(timestamp),
            tz=timezone.utc,
        )

    return NewsItem(
        title=_clean_text(_get(item, "title", "")),
        url=url,
        source="Hacker News",
        source_type=SourceType.COMMUNITY,
        content_type=ContentType.DISCUSSION,
        published_at=published_at,
        summary="",
    )


def normalize_arxiv_entry(
    entry: Mapping[str, Any],
) -> NewsItem:
    """将 arXiv RSS 条目转换为 NewsItem。"""

    return normalize_rss_entry(
        entry=entry,
        source="arXiv",
        source_type=SourceType.PREPRINT,
        content_type=ContentType.PAPER,
    )
