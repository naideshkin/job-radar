from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Company:
    name: str
    ats: str
    slug: str


@dataclass
class Job:
    source: str  # ATS name, e.g. "greenhouse"
    company: str
    external_id: str
    title: str
    location: str
    url: str
    published_at: datetime | None = None
    description: str = ""

    @property
    def uid(self) -> str:
        """Stable key across runs: one ATS + one company + one posting id."""
        return f"{self.source}:{self.company}:{self.external_id}"
