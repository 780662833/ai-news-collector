from datetime import datetime, timezone

import httpx

from collectors.adapters import (
    DEFAULT_SOURCES,
    GITHUB_SEARCH_URL,
    GOOGLE_NEWS_URL,
    SourceBatch,
    SourceDefinition,
    fetch_github_repositories,
    fetch_google_news,
    fetch_hacker_news,
)
from collectors.runner import run_collection
from core.models import ContentType, NewsItem, SourceType


class FakeResponse:
    def __init__(self, payload=None, content=b""):
        self._payload = payload
        self.content = content

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = self.responses[url]
        if isinstance(response, Exception):
            raise response
        return response


def make_item(url="https://example.com/one"):
    return NewsItem(
        title="AI update",
        url=url,
        source="test",
        source_type=SourceType.MEDIA,
        content_type=ContentType.NEWS,
        published_at=datetime(2026, 12, 12, tzinfo=timezone.utc),
    )


def test_default_sources_contains_six_enabled_sources_and_no_gdelt():
    assert len(DEFAULT_SOURCES) == 6
    assert {source.name for source in DEFAULT_SOURCES} == {
        "Google News",
        "OpenAI",
        "Google DeepMind",
        "GitHub",
        "Hacker News",
        "arXiv",
    }


def test_hacker_news_fetches_and_normalizes_stories():
    client = FakeClient({
        "https://hacker-news.firebaseio.com/v0/topstories.json":
            FakeResponse([101]),
        "https://hacker-news.firebaseio.com/v0/item/101.json":
            FakeResponse({
                "id": 101,
                "type": "story",
                "title": "New AI system",
                "url": "https://example.com/story",
                "time": 1797033600,
            }),
    })

    batch = fetch_hacker_news(client)

    assert batch.fetched_count == 1
    assert batch.rejected_count == 0
    assert len(batch.items) == 1
    assert batch.items[0].title == "New AI system"
    assert batch.items[0].url == "https://example.com/story"



def test_google_news_rss_adapter_normalizes_entries():
    rss = b"""<?xml version="1.0"?>
    <rss version="2.0"><channel><title>Google News</title>
    <item><title>AI RSS story</title>
    <link>https://example.com/rss-story</link>
    <pubDate>Sat, 12 Dec 2026 10:00:00 GMT</pubDate>
    <description>Short summary</description></item>
    </channel></rss>"""
    client = FakeClient({GOOGLE_NEWS_URL: FakeResponse(content=rss)})

    batch = fetch_google_news(client)

    assert batch.fetched_count == 1
    assert batch.rejected_count == 0
    assert batch.items[0].title == "AI RSS story"
    assert batch.items[0].source == "Google News"


def test_github_adapter_returns_normalized_items_and_snapshot_payloads():
    repository = {
        "id": 123,
        "full_name": "example/agent",
        "html_url": "https://github.com/example/agent",
        "description": "agent framework",
        "language": "Python",
        "stargazers_count": 5,
        "forks_count": 2,
        "open_issues_count": 1,
    }
    client = FakeClient({
        GITHUB_SEARCH_URL: FakeResponse({"items": [repository]})
    })

    batch = fetch_github_repositories(client)

    assert batch.fetched_count == 1
    assert batch.rejected_count == 0
    assert batch.items[0].title == "example/agent"
    assert batch.github_repositories == [repository]


def test_runner_saves_news_and_updates_success_log(tmp_path):
    def fetch(_client):
        return SourceBatch(items=[make_item()], fetched_count=1)

    source = SourceDefinition("test-source", SourceType.MEDIA, fetch)
    result = run_collection(
        db_path=tmp_path / "collector.db",
        sources=(source,),
        client=FakeClient({}),
    )

    assert result.failed_count == 0
    assert result.sources[0].status == "success"
    assert result.sources[0].inserted_count == 1


def test_runner_counts_duplicate_news(tmp_path):
    def fetch(_client):
        return SourceBatch(items=[make_item()], fetched_count=1)

    source = SourceDefinition("test-source", SourceType.MEDIA, fetch)
    db_path = tmp_path / "collector.db"

    first = run_collection(db_path=db_path, sources=(source,), client=FakeClient({}))
    second = run_collection(db_path=db_path, sources=(source,), client=FakeClient({}))

    assert first.sources[0].inserted_count == 1
    assert second.sources[0].duplicate_count == 1


def test_runner_isolates_source_failure_and_continues(tmp_path):
    def fail(_client):
        raise httpx.ConnectError("offline")

    def succeed(_client):
        return SourceBatch(items=[make_item()], fetched_count=1)

    sources = (
        SourceDefinition("broken", SourceType.MEDIA, fail),
        SourceDefinition("working", SourceType.MEDIA, succeed),
    )
    result = run_collection(
        db_path=tmp_path / "collector.db",
        sources=sources,
        client=FakeClient({}),
    )

    assert [source.status for source in result.sources] == ["failed", "success"]
    assert result.failed_count == 1
    assert result.sources[1].inserted_count == 1


def test_runner_rolls_back_source_batch_and_keeps_failed_log(tmp_path):
    def fetch(_client):
        return SourceBatch(
            items=[make_item(), object()],
            fetched_count=2,
        )

    source = SourceDefinition("bad-batch", SourceType.MEDIA, fetch)
    db_path = tmp_path / "collector.db"
    result = run_collection(
        db_path=db_path,
        sources=(source,),
        client=FakeClient({}),
    )

    assert result.sources[0].status == "failed"
    import sqlite3
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM news").fetchone()[0] == 0
        log = conn.execute(
            "SELECT status, fetched_count, error_message FROM collection_logs"
        ).fetchone()
    finally:
        conn.close()

    assert log[0] == "failed"
    assert log[1] == 2
    assert "AttributeError" in log[2]


def test_runner_persists_github_snapshots(tmp_path):
    repo = {
        "id": 123,
        "full_name": "example/agent",
        "html_url": "https://github.com/example/agent",
        "description": "agent",
        "language": "Python",
        "stargazers_count": 5,
        "forks_count": 2,
        "open_issues_count": 1,
    }

    def fetch(_client):
        return SourceBatch(
            items=[make_item("https://github.com/example/agent")],
            github_repositories=[repo],
            fetched_count=1,
        )

    source = SourceDefinition("GitHub", SourceType.CODE_HOST, fetch)
    result = run_collection(
        db_path=tmp_path / "collector.db",
        sources=(source,),
        client=FakeClient({}),
    )

    assert result.sources[0].inserted_count == 2
