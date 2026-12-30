"""Persistent sliding-window rate limits (SQLite, WAL)."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel

PRUNE_AFTER_SECONDS = 90 * 86400


class BucketUsage(BaseModel):
    bucket: str
    used: int
    oldest_ts: float | None  # when the oldest counted call leaves the window


class LimitStore:
    """One row per executed risky call. A fresh connection per operation keeps it safe across
    threads and processes; ``BEGIN IMMEDIATE`` makes check-and-insert atomic."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS calls (bucket TEXT NOT NULL, ts REAL NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS calls_bucket_ts ON calls (bucket, ts)")
        path.chmod(0o600)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def try_acquire(
        self, bucket: str, max_calls: int, window_seconds: int, now: float | None = None
    ) -> bool:
        """Atomically count calls inside the window and record one if below ``max_calls``."""
        now = time.time() if now is None else now
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("DELETE FROM calls WHERE ts <= ?", (now - PRUNE_AFTER_SECONDS,))
                (used,) = db.execute(
                    "SELECT COUNT(*) FROM calls WHERE bucket = ? AND ts > ?",
                    (bucket, now - window_seconds),
                ).fetchone()
                if used >= max_calls:
                    db.execute("ROLLBACK")
                    return False
                db.execute("INSERT INTO calls (bucket, ts) VALUES (?, ?)", (bucket, now))
                db.execute("COMMIT")
                return True
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def usage(self, bucket: str, window_seconds: int, now: float | None = None) -> BucketUsage:
        now = time.time() if now is None else now
        with closing(self._connect()) as db:
            used, oldest = db.execute(
                "SELECT COUNT(*), MIN(ts) FROM calls WHERE bucket = ? AND ts > ?",
                (bucket, now - window_seconds),
            ).fetchone()
        return BucketUsage(bucket=bucket, used=used, oldest_ts=oldest)

    def buckets(self) -> list[str]:
        with closing(self._connect()) as db:
            return [row[0] for row in db.execute("SELECT DISTINCT bucket FROM calls ORDER BY 1")]

    def reset(self, bucket: str) -> int:
        with closing(self._connect()) as db:
            return db.execute("DELETE FROM calls WHERE bucket = ?", (bucket,)).rowcount
