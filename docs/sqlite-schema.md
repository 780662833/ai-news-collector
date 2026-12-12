# S2.1：SQLite 数据库结构设计

## 1. 数据库

- 文件：`data/collector.db`
- 引擎：SQLite
- 编码：UTF-8
- 时间：统一保存为带时区的 UTC ISO 8601 字符串
- 外键：启用 `PRAGMA foreign_keys = ON`

## 2. news

```sql
CREATE TABLE news (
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

CREATE INDEX idx_news_published_at
ON news(published_at);

CREATE INDEX idx_news_source
ON news(source);

CREATE INDEX idx_news_content_type
ON news(content_type);

CREATE INDEX idx_news_last_seen_at
ON news(last_seen_at);
```

## 3. collection_logs

```sql
CREATE TABLE collection_logs (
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

CREATE INDEX idx_collection_logs_run_id
ON collection_logs(run_id);

CREATE INDEX idx_collection_logs_source_started
ON collection_logs(source, started_at);
```

## 4. github_snapshots

```sql
CREATE TABLE github_snapshots (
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

CREATE INDEX idx_github_snapshots_repository_time
ON github_snapshots(repository_id, captured_at);

CREATE INDEX idx_github_snapshots_captured_at
ON github_snapshots(captured_at);
```

## 5. 数据写入契约

### news

- 由 Python 规范化 URL 并计算 `dedup_key`。
- 新记录使用 `INSERT`。
- 已存在的 `dedup_key` 不创建新记录。
- 重复出现时只更新 `last_seen_at`。
- 不覆盖原始 `published_at`、标题和来源。
- 不自动合并不同 URL 的转载内容。

### github_snapshots

- 以 GitHub API 的稳定仓库 ID 识别项目。
- 每次成功采集保存一个时间快照。
- 同一项目、同一采集时间不得重复。
- 采集失败不生成虚假快照。
- 不用仓库更新时间代替快照采集时间。

### collection_logs

- 每个数据源每轮采集独立记录。
- 同一轮任务的日志共用 `run_id`。
- 采集开始时记录 `running`。
- 结束时更新状态、数量和错误信息。
- 采集失败必须保留失败日志。

## 6. 事务与异常处理

- 每个数据源的内容写入使用独立事务。
- 一批记录全部验证后再写入。
- 单个数据源失败不应导致其他数据源的数据回滚。
- 数据库异常必须回滚当前事务。
- 外键约束必须开启。
- 第一版不自动删除历史数据。

## 7. 第一版明确不做

- 不引入 PostgreSQL、Redis。
- 不增加全文搜索引擎。
- 不增加向量数据库。
- 不做复杂的语义去重。
- 不做自动内容发布。
- 不保存网页全文。
- 不增加额外的业务表。