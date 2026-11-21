from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .models import Job


@dataclass
class JobFilter:
    """Case-insensitive whole-word filters on title and location.

    A job passes when:
      - its title contains at least one `title_include` term,
      - its title contains none of `title_exclude`,
      - its location is empty, or contains a `location_include` term
        and none of `location_exclude`.
    """

    title_include: list[str] = field(default_factory=list)
    title_exclude: list[str] = field(default_factory=list)
    location_include: list[str] = field(default_factory=list)
    location_exclude: list[str] = field(default_factory=list)
    # Skip postings published longer ago than this (re-listed old jobs). None = no limit.
    max_age_days: float | None = None

    def __post_init__(self) -> None:
        for name in ("title_include", "title_exclude", "location_include", "location_exclude"):
            setattr(self, name, [_term(t) for t in getattr(self, name)])

    @classmethod
    def from_config(cls, cfg: dict) -> JobFilter:
        lists = {k: cfg.get(k) or [] for k in (
            "title_include", "title_exclude", "location_include", "location_exclude"
        )}
        return cls(**lists, max_age_days=cfg.get("max_age_days"))

    def matches(self, job: Job) -> bool:
        if self.max_age_days is not None and job.published_at is not None:
            age = datetime.now(timezone.utc) - job.published_at
            if age > timedelta(days=self.max_age_days):
                return False

        title = job.title
        if self.title_include and not _any(self.title_include, title):
            return False
        if _any(self.title_exclude, title):
            return False

        location = job.location
        if not location.strip():
            return True
        if _any(self.location_exclude, location):
            return False
        if self.location_include and not _any(self.location_include, location):
            return False
        return True


def _term(term: str) -> re.Pattern:
    """Match a term as a whole word: 'intern' must not match 'Internal'."""
    t = term.lower().strip()
    left = r"(?<![a-z0-9])" if t[:1].isalnum() else ""
    right = r"(?![a-z0-9])" if t[-1:].isalnum() else ""
    return re.compile(left + re.escape(t) + right, re.IGNORECASE)


def _any(patterns: list[re.Pattern], text: str) -> bool:
    return any(p.search(text) for p in patterns)
