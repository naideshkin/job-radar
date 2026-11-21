from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    uid           TEXT PRIMARY KEY,
    source        TEXT NOT NULL,
    company       TEXT NOT NULL,
    title         TEXT NOT NULL,
    location      TEXT,
    url           TEXT,
    published_at  TEXT,
    first_seen_at TEXT NOT NULL,
    matched       INTEGER NOT NULL DEFAULT 0,
    notified_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company);
CREATE TABLE IF NOT EXISTS companies (
    name          TEXT PRIMARY KEY,
    first_seen_at TEXT NOT NULL
);
"""


class Store:
    """Remembers every posting ever seen, so each job is announced once."""

    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def known_company(self, company: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM companies WHERE name = ?", (company,)).fetchone()
        return row is not None

    def mark_company_known(self, company: str) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO companies (name, first_seen_at) VALUES (?, ?)",
            (company, datetime.now(timezone.utc).isoformat()),
        )
        self.conn.commit()

    def new_jobs(self, jobs: list[Job]) -> list[Job]:
        if not jobs:
            return []
        uids = [j.uid for j in jobs]
        placeholders = ",".join("?" * len(uids))
        seen = {
            r[0]
            for r in self.conn.execute(f"SELECT uid FROM jobs WHERE uid IN ({placeholders})", uids)
        }
        return [j for j in jobs if j.uid not in seen]

    def add(self, job: Job, matched: bool, notified: bool) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            """INSERT OR IGNORE INTO jobs
               (uid, source, company, title, location, url, published_at,
                first_seen_at, matched, notified_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                job.uid, job.source, job.company, job.title, job.location, job.url,
                job.published_at.isoformat() if job.published_at else None,
                now, int(matched), now if notified else None,
            ),
        )
        self.conn.commit()
