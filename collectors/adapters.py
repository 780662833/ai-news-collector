from dataclasses import dataclass, field
from typing import Callable, Mapping, Any
from urllib.parse import quote

import feedparser
import httpx

from core.models import NewsItem, SourceType
from collectors.normalizers import (
    normalize_arxiv_entry,
    normalize_github_repo,
    normalize_hn_item,
    normalize_rss_entry,
)


USER_AGENT = "AI-News-Collector/0.1 (local research project)"
TIMEOUT = 25
GITHUB_HEADERS = {"Accept": "application/vnd.github+json"}

GOOGLE_NEWS_URL = (
    "https://news.google.com/rss/search?q="
    + quote('"artificial intelligence" OR "AI agent"')
    + "&hl=en-US&gl=US&ceid=US:en"
)
OPENAI_RSS_URL = "https://openai.com/news/rss.xml"
DEEPMIND_RSS_URL = "https://deepmind.google/blog/rss.xml"
ARXIV_RSS_URL = "https://rss.arxiv.org/rss/cs.AI+cs.LG+cs.CL+cs.SE"
GITHUB_SEARCH_URL = "https://api.github.com/search/repositories"
HN_TOP_STORIES_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{item_id}.json"


@dataclass
class SourceBatch:
    """One source's normalized records and source-specific snapshot payloads."""

    items: list[NewsItem] = field(default_factory=list)
    github_repositories: list[Mapping[str, Any]] = field(default_factory=list)
    fetched_count: int = 0
    rejected_count: int = 0


@dataclass(frozen=True)
class SourceDefinition:
    name: str
    source_type: SourceType
    fetcher: Callable[[httpx.Client], SourceBatch]


def _fetch_rss(
    client: httpx.Client,
    *,
    name: str,
    url: str,
    source_type: SourceType,
    normalizer: Callable[[Mapping[str, Any]], NewsItem] | None = None,
) -> SourceBatch:
    response = client.get(url)
    response.raise_for_status()
    feed = feedparser.parse(response.content)
    if not feed.entries and getattr(feed, "bozo", False):
        raise RuntimeError(f"{name} RSS parse failed: {feed.bozo_exception}")

    batch = SourceBatch(fetched_count=len(feed.entries))
    for entry in feed.entries:
        try:
            if normalizer is None:
                item = normalize_rss_entry(
                    entry,
                    source=name,
                    source_type=source_type,
                )
            else:
                item = normalizer(entry)
            batch.items.append(item)
        except (KeyError, TypeError, ValueError):
            batch.rejected_count += 1
    return batch


def fetch_google_news(client: httpx.Client) -> SourceBatch:
    return _fetch_rss(
        client,
        name="Google News",
        url=GOOGLE_NEWS_URL,
        source_type=SourceType.MEDIA,
    )


def fetch_openai_news(client: httpx.Client) -> SourceBatch:
    return _fetch_rss(
        client,
        name="OpenAI",
        url=OPENAI_RSS_URL,
        source_type=SourceType.OFFICIAL,
    )


def fetch_deepmind_news(client: httpx.Client) -> SourceBatch:
    return _fetch_rss(
        client,
        name="Google DeepMind",
        url=DEEPMIND_RSS_URL,
        source_type=SourceType.OFFICIAL,
    )


def fetch_arxiv_papers(client: httpx.Client) -> SourceBatch:
    return _fetch_rss(
        client,
        name="arXiv",
        url=ARXIV_RSS_URL,
        source_type=SourceType.PREPRINT,
        normalizer=normalize_arxiv_entry,
    )


def fetch_github_repositories(client: httpx.Client) -> SourceBatch:
    response = client.get(
        GITHUB_SEARCH_URL,
        params={
            "q": "AI Agent",
            "sort": "updated",
            "order": "desc",
            "per_page": 20,
        },
        headers=GITHUB_HEADERS,
    )
    response.raise_for_status()
    payload = response.json()
    repositories = payload.get("items", [])
    batch = SourceBatch(fetched_count=len(repositories))

    for repo in repositories:
        try:
            batch.items.append(normalize_github_repo(repo))
            batch.github_repositories.append(repo)
        except (KeyError, TypeError, ValueError):
            batch.rejected_count += 1
    return batch


def fetch_hacker_news(client: httpx.Client) -> SourceBatch:
    response = client.get(HN_TOP_STORIES_URL)
    response.raise_for_status()
    story_ids = response.json()[:20]
    batch = SourceBatch()

    for item_id in story_ids:
        item_response = client.get(HN_ITEM_URL.format(item_id=item_id))
        item_response.raise_for_status()
        payload = item_response.json()
        if not payload or payload.get("type") != "story":
            continue

        batch.fetched_count += 1
        try:
            batch.items.append(normalize_hn_item(payload))
        except (KeyError, TypeError, ValueError):
            batch.rejected_count += 1
    return batch


DEFAULT_SOURCES = (
    SourceDefinition("Google News", SourceType.MEDIA, fetch_google_news),
    SourceDefinition("OpenAI", SourceType.OFFICIAL, fetch_openai_news),
    SourceDefinition("Google DeepMind", SourceType.OFFICIAL, fetch_deepmind_news),
    SourceDefinition("GitHub", SourceType.CODE_HOST, fetch_github_repositories),
    SourceDefinition("Hacker News", SourceType.COMMUNITY, fetch_hacker_news),
    SourceDefinition("arXiv", SourceType.PREPRINT, fetch_arxiv_papers),
)
