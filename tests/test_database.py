import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from core.database import (
    connect_db,
    create_collection_log,
    finish_collection_log,
    init_db,
    save_github_snapshot,
    save_news,
    transaction,
)
from core.models import ContentType, NewsItem, SourceType


@pytest.fixture
def db_conn(tmp_path):
    """每个测试使用独立临时数据库，不触碰正式数据库。"""
    db_path = tmp_path / "test_collector.db"
    init_db(db_path)

    conn = connect_db(db_path)
    try:
        yield conn
    finally:
        conn.close()


def make_news(
    *,
    title="AI agent update",
    url="https://example.com/article",
    collected_at=None,
):
    return NewsItem(
        title=title,
        url=url,
        source="example",
        source_type=SourceType.MEDIA,
        content_type=ContentType.NEWS,
        collected_at=collected_at
        or datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
        summary="test summary",
        language="en",
    )


def make_repo():
    return {
        "id": 123456,
        "full_name": "example/ai-agent",
        "html_url": "https://github.com/example/ai-agent",
        "description": "Example AI agent repository",
        "language": "Python",
        "stargazers_count": 100,
        "forks_count": 20,
        "open_issues_count": 5,
    }


def test_save_news_first_insert(db_conn):
    item = make_news()

    with transaction(db_conn):
        inserted = save_news(db_conn, item)

    rows = db_conn.execute("SELECT * FROM news").fetchall()

    assert inserted is True
    assert len(rows) == 1
    assert rows[0]["title"] == "AI agent update"
    assert rows[0]["source"] == "example"


def test_save_news_normalizes_timestamps_to_utc(db_conn):
    source_timezone = timezone(timedelta(hours=8))
    collected_at = datetime(2026, 12, 12, 18, 0, tzinfo=source_timezone)
    published_at = datetime(2026, 12, 12, 17, 30, tzinfo=source_timezone)
    item = NewsItem(
        title="Timezone test",
        url="https://example.com/timezone",
        source="example",
        source_type=SourceType.MEDIA,
        content_type=ContentType.NEWS,
        published_at=published_at,
        collected_at=collected_at,
    )

    with transaction(db_conn):
        save_news(db_conn, item)

    row = db_conn.execute(
        "SELECT published_at, collected_at, first_seen_at, last_seen_at FROM news"
    ).fetchone()

    expected_collected = "2026-12-12T10:00:00+00:00"
    expected_published = "2026-12-12T09:30:00+00:00"
    assert row["published_at"] == expected_published
    assert row["collected_at"] == expected_collected
    assert row["first_seen_at"] == expected_collected
    assert row["last_seen_at"] == expected_collected


def test_save_news_duplicate_does_not_insert(db_conn):
    first = make_news()
    duplicate = make_news(
        title="Different title",
        url="https://example.com/article?utm_source=test",
    )

    with transaction(db_conn):
        first_inserted = save_news(db_conn, first)

    with transaction(db_conn):
        duplicate_inserted = save_news(db_conn, duplicate)

    rows = db_conn.execute("SELECT * FROM news").fetchall()

    assert first_inserted is True
    assert duplicate_inserted is False
    assert len(rows) == 1


def test_duplicate_only_updates_last_seen_at(db_conn):
    first_time = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
    second_time = datetime(2026, 12, 12, 11, 0, tzinfo=timezone.utc)

    first = make_news(
        title="Original title",
        url="https://example.com/article",
        collected_at=first_time,
    )
    duplicate = make_news(
        title="Changed title",
        url="https://example.com/article?utm_source=test",
        collected_at=second_time,
    )

    with transaction(db_conn):
        save_news(db_conn, first)

    original = db_conn.execute(
        "SELECT * FROM news"
    ).fetchone()

    with transaction(db_conn):
        save_news(db_conn, duplicate)

    updated = db_conn.execute(
        "SELECT * FROM news"
    ).fetchone()

    assert updated["title"] == original["title"]
    assert updated["source"] == original["source"]
    assert updated["collected_at"] == original["collected_at"]
    assert updated["first_seen_at"] == original["first_seen_at"]
    assert updated["last_seen_at"] == second_time.isoformat()


def test_save_github_snapshot(db_conn):
    captured_at = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)

    with transaction(db_conn):
        log_id = create_collection_log(
            db_conn,
            run_id="test-run",
            source="github",
            source_type=SourceType.CODE_HOST.value,
        )

    with transaction(db_conn):
        inserted = save_github_snapshot(
            db_conn,
            make_repo(),
            collection_log_id=log_id,
            captured_at=captured_at,
        )

    row = db_conn.execute(
        "SELECT * FROM github_snapshots"
    ).fetchone()

    assert inserted is True
    assert row["repository_id"] == 123456
    assert row["full_name"] == "example/ai-agent"
    assert row["stars"] == 100
    assert row["collection_log_id"] == log_id

    with transaction(db_conn):
        duplicate_inserted = save_github_snapshot(
            db_conn,
            make_repo(),
            collection_log_id=log_id,
            captured_at=captured_at,
        )

    count = db_conn.execute(
        "SELECT COUNT(*) FROM github_snapshots"
    ).fetchone()[0]

    assert duplicate_inserted is False
    assert count == 1


def test_collection_log_lifecycle(db_conn):
    with transaction(db_conn):
        log_id = create_collection_log(
            db_conn,
            run_id="run-001",
            source="github",
            source_type=SourceType.CODE_HOST.value,
        )

    running = db_conn.execute(
        "SELECT * FROM collection_logs WHERE id = ?",
        (log_id,),
    ).fetchone()

    assert running["status"] == "running"
    assert running["finished_at"] is None

    with transaction(db_conn):
        finish_collection_log(
            db_conn,
            log_id,
            status="success",
            fetched_count=10,
            inserted_count=7,
            duplicate_count=2,
            rejected_count=1,
        )

    finished = db_conn.execute(
        "SELECT * FROM collection_logs WHERE id = ?",
        (log_id,),
    ).fetchone()

    assert finished["status"] == "success"
    assert finished["finished_at"] is not None
    assert finished["fetched_count"] == 10
    assert finished["inserted_count"] == 7
    assert finished["duplicate_count"] == 2
    assert finished["rejected_count"] == 1


def test_transaction_rolls_back_on_exception(db_conn):
    with pytest.raises(RuntimeError, match="force rollback"):
        with transaction(db_conn):
            save_news(db_conn, make_news())
            create_collection_log(
                db_conn,
                run_id="rollback-run",
                source="example",
                source_type=SourceType.MEDIA.value,
            )
            raise RuntimeError("force rollback")

    news_count = db_conn.execute(
        "SELECT COUNT(*) FROM news"
    ).fetchone()[0]
    log_count = db_conn.execute(
        "SELECT COUNT(*) FROM collection_logs"
    ).fetchone()[0]

    assert news_count == 0
    assert log_count == 0


def test_github_snapshot_rejects_invalid_foreign_key(db_conn):
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db_conn):
            save_github_snapshot(
                db_conn,
                make_repo(),
                collection_log_id=999999,
                captured_at=datetime(
                    2026, 12, 12, 10, 0, tzinfo=timezone.utc
                ),
            )

    count = db_conn.execute(
        "SELECT COUNT(*) FROM github_snapshots"
    ).fetchone()[0]

    assert count == 0
