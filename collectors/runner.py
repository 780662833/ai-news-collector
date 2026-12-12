from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

from core.database import (
    DEFAULT_DB_PATH,
    connect_db,
    create_collection_log,
    finish_collection_log,
    init_db,
    save_github_snapshot,
    save_news,
    transaction,
)
from collectors.adapters import DEFAULT_SOURCES, TIMEOUT, SourceDefinition


@dataclass
class SourceRunResult:
    source: str
    status: str
    fetched_count: int = 0
    inserted_count: int = 0
    duplicate_count: int = 0
    rejected_count: int = 0
    error_message: str = ""


@dataclass
class CollectionRunResult:
    run_id: str
    started_at: datetime
    finished_at: datetime
    sources: list[SourceRunResult]

    @property
    def failed_count(self) -> int:
        return sum(result.status == "failed" for result in self.sources)


def _run_sources(conn, client, sources, run_id: str) -> list[SourceRunResult]:
    results = []

    for source in sources:
        with transaction(conn):
            log_id = create_collection_log(
                conn,
                run_id=run_id,
                source=source.name,
                source_type=source.source_type.value,
            )

        batch = None
        try:
            batch = source.fetcher(client)
            inserted_count = 0
            duplicate_count = 0

            # Each source's complete write is atomic. A failed source cannot
            # roll back records committed by an earlier source.
            with transaction(conn):
                for item in batch.items:
                    if save_news(conn, item):
                        inserted_count += 1
                    else:
                        duplicate_count += 1

                for repository in batch.github_repositories:
                    if save_github_snapshot(
                        conn,
                        repository,
                        collection_log_id=log_id,
                    ):
                        inserted_count += 1
                    else:
                        duplicate_count += 1

            status = "partial" if batch.rejected_count else "success"
            with transaction(conn):
                finish_collection_log(
                    conn,
                    log_id,
                    status=status,
                    fetched_count=batch.fetched_count,
                    inserted_count=inserted_count,
                    duplicate_count=duplicate_count,
                    rejected_count=batch.rejected_count,
                )

            results.append(SourceRunResult(
                source=source.name,
                status=status,
                fetched_count=batch.fetched_count,
                inserted_count=inserted_count,
                duplicate_count=duplicate_count,
                rejected_count=batch.rejected_count,
            ))
        except Exception as exc:
            error_message = f"{type(exc).__name__}: {exc}"[:1000]
            fetched_count = batch.fetched_count if batch else 0
            rejected_count = batch.rejected_count if batch else 0
            with transaction(conn):
                finish_collection_log(
                    conn,
                    log_id,
                    status="failed",
                    fetched_count=fetched_count,
                    rejected_count=rejected_count,
                    error_message=error_message,
                )
            results.append(SourceRunResult(
                source=source.name,
                status="failed",
                fetched_count=fetched_count,
                rejected_count=rejected_count,
                error_message=error_message,
            ))

    return results


def run_collection(
    *,
    db_path: str | Path = DEFAULT_DB_PATH,
    sources: tuple[SourceDefinition, ...] = DEFAULT_SOURCES,
    client: httpx.Client | None = None,
) -> CollectionRunResult:
    """Run each configured source once; source failures are isolated."""
    started_at = datetime.now(timezone.utc)
    run_id = uuid4().hex
    init_db(db_path)

    with closing(connect_db(db_path)) as conn:
        if client is not None:
            results = _run_sources(conn, client, sources, run_id)
        else:
            with httpx.Client(
                timeout=TIMEOUT,
                headers={"User-Agent": "AI-News-Collector/0.1 (local research project)"},
                follow_redirects=True,
            ) as http_client:
                results = _run_sources(conn, http_client, sources, run_id)

    return CollectionRunResult(
        run_id=run_id,
        started_at=started_at,
        finished_at=datetime.now(timezone.utc),
        sources=results,
    )
