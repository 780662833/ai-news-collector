from collectors.runner import run_collection


def main() -> int:
    result = run_collection()
    print(f"Collection run: {result.run_id}")
    for source in result.sources:
        print(
            f"[{source.status.upper()}] {source.source}: "
            f"fetched={source.fetched_count}, "
            f"inserted={source.inserted_count}, "
            f"duplicates={source.duplicate_count}, "
            f"rejected={source.rejected_count}"
        )
        if source.error_message:
            print(f"  error: {source.error_message}")

    print(
        f"Finished: {result.finished_at.isoformat()} "
        f"(failed sources: {result.failed_count})"
    )
    return 1 if result.failed_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
