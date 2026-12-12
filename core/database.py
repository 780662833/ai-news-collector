
import sqlite3
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Any


DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "collector.db"


SCHEMA = """
CREATE TABLE IF NOT EXISTS news (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    source TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (
        source_type IN (
            'official', 'media', 'community',
            'code_host', 'preprint'
        )
    ),
    content_type TEXT NOT NULL CHECK (
        content_type IN (
            'news', 'repository', 'discussion', 'paper'
        )
    ),
    published_at TEXT,
    collected_at TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_news_published_at
ON news(published_at);

CREATE INDEX IF NOT EXISTS idx_news_source
ON news(source);

CREATE INDEX IF NOT EXISTS idx_news_content_type
ON news(content_type);

CREATE INDEX IF NOT EXISTS idx_news_last_seen_at
ON news(last_seen_at);


CREATE TABLE IF NOT EXISTS collection_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    source TEXT NOT NULL,
    source_type TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('running', 'success', 'partial', 'failed')
    ),
    fetched_count INTEGER NOT NULL DEFAULT 0
        CHECK (fetched_count >= 0),
    inserted_count INTEGER NOT NULL DEFAULT 0
        CHECK (inserted_count >= 0),
    duplicate_count INTEGER NOT NULL DEFAULT 0
        CHECK (duplicate_count >= 0),
    rejected_count INTEGER NOT NULL DEFAULT 0
        CHECK (rejected_count >= 0),
    error_message TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_collection_logs_run_id
ON collection_logs(run_id);

CREATE INDEX IF NOT EXISTS idx_collection_logs_source_started
ON collection_logs(source, started_at);


CREATE TABLE IF NOT EXISTS github_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repository_id INTEGER NOT NULL,
    full_name TEXT NOT NULL,
    html_url TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    stars INTEGER NOT NULL DEFAULT 0 CHECK (stars >= 0),
    forks INTEGER NOT NULL DEFAULT 0 CHECK (forks >= 0),
    open_issues INTEGER NOT NULL DEFAULT 0 CHECK (open_issues >= 0),
    captured_at TEXT NOT NULL,
    collection_log_id INTEGER NOT NULL,
    UNIQUE(repository_id, captured_at),
    FOREIGN KEY (collection_log_id)
        REFERENCES collection_logs(id)
        ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_github_snapshots_repository_time
ON github_snapshots(repository_id, captured_at);

CREATE INDEX IF NOT EXISTS idx_github_snapshots_captured_at
ON github_snapshots(captured_at);
"""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def timestamp_text(value: datetime | None = None) -> str:
    value = value or utc_now()

    if value.tzinfo is None:
        raise ValueError("时间必须包含时区")

    return value.astimezone(timezone.utc).isoformat()


def connect_db(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """创建数据库连接，并启用外键约束。"""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


def init_db(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """初始化数据库及所有表、索引。"""
    with closing(connect_db(db_path)) as conn:
        conn.executescript(SCHEMA)


@contextmanager
def transaction(conn: sqlite3.Connection):
    """为一个数据源的一批写入提供独立事务。"""
    conn.execute("BEGIN IMMEDIATE")

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def save_news(conn: sqlite3.Connection, item) -> bool:
    """
    保存 NewsItem。

    返回 True：新记录。
    返回 False：已存在，只更新 last_seen_at。
    调用方负责提供事务。
    """
    data = item.to_dict()
    now = timestamp_text(item.collected_at)
    published_at = (
        timestamp_text(item.published_at)
        if item.published_at is not None
        else None
    )

    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO news (
            dedup_key, title, url, source, source_type,
            content_type, published_at, collected_at,
            summary, language, first_seen_at, last_seen_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data["dedup_key"],
            data["title"],
            data["url"],
            data["source"],
            data["source_type"],
            data["content_type"],
            published_at,
            now,
            data["summary"],
            data["language"],
            now,
            now,
        ),
    )

    if cursor.rowcount == 1:
        return True

    conn.execute(
        """
        UPDATE news
        SET last_seen_at = ?
        WHERE dedup_key = ?
        """,
        (now, data["dedup_key"]),
    )

    return False


def create_collection_log(
    conn: sqlite3.Connection,
    run_id: str,
    source: str,
    source_type: str,
) -> int:
    """创建一条 running 状态的采集日志。"""
    cursor = conn.execute(
        """
        INSERT INTO collection_logs (
            run_id, source, source_type, started_at, status
        )
        VALUES (?, ?, ?, ?, 'running')
        """,
        (
            run_id,
            source,
            source_type,
            timestamp_text(),
        ),
    )

    return cursor.lastrowid


def finish_collection_log(
    conn: sqlite3.Connection,
    log_id: int,
    status: str,
    fetched_count: int = 0,
    inserted_count: int = 0,
    duplicate_count: int = 0,
    rejected_count: int = 0,
    error_message: str = "",
) -> None:
    """更新采集日志的结束状态和统计信息。"""
    if status not in {"success", "partial", "failed"}:
        raise ValueError("不支持的采集结束状态")

    counts = (
        fetched_count,
        inserted_count,
        duplicate_count,
        rejected_count,
    )
    if any(value < 0 for value in counts):
        raise ValueError("采集数量不能为负数")

    cursor = conn.execute(
        """
        UPDATE collection_logs
        SET finished_at = ?,
            status = ?,
            fetched_count = ?,
            inserted_count = ?,
            duplicate_count = ?,
            rejected_count = ?,
            error_message = ?
        WHERE id = ? AND status = 'running'
        """,
        (
            timestamp_text(),
            status,
            fetched_count,
            inserted_count,
            duplicate_count,
            rejected_count,
            error_message,
            log_id,
        ),
    )

    if cursor.rowcount != 1:
        raise ValueError("采集日志不存在或已经结束")


def save_github_snapshot(
    conn: sqlite3.Connection,
    repo: Mapping[str, Any],
    collection_log_id: int,
    captured_at: datetime | None = None,
) -> bool:
    """
    保存 GitHub 仓库指标快照。

    返回 True：成功新增。
    返回 False：相同仓库和时间的快照已存在。
    调用方负责提供事务。
    """
    repository_id = repo.get("id")
    full_name = repo.get("full_name")
    html_url = repo.get("html_url")

    if not isinstance(repository_id, int) or repository_id <= 0:
        raise ValueError("GitHub repository id 无效")

    if not full_name or not html_url:
        raise ValueError("GitHub 仓库名称或 URL 缺失")

    stars = repo.get("stargazers_count", 0)
    forks = repo.get("forks_count", 0)
    open_issues = repo.get("open_issues_count", 0)

    for value in (stars, forks, open_issues):
        if not isinstance(value, int) or value < 0:
            raise ValueError("GitHub 指标必须是非负整数")

    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO github_snapshots (
            repository_id, full_name, html_url,
            description, language, stars, forks,
            open_issues, captured_at, collection_log_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            repository_id,
            full_name,
            html_url,
            repo.get("description") or "",
            repo.get("language") or "",
            stars,
            forks,
            open_issues,
            timestamp_text(captured_at),
            collection_log_id,
        ),
    )

    return cursor.rowcount == 1
