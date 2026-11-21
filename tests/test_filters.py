from datetime import datetime, timedelta, timezone

import pytest

from jobradar.filters import JobFilter
from jobradar.models import Job

F = JobFilter(
    title_include=["data engineer", "analytics engineer"],
    title_exclude=["intern", "werkstudent"],
    location_include=["berlin", "germany", "remote"],
    location_exclude=["united states", "us-"],
    max_age_days=7,
)


def job(title, location="Berlin", age_days=0):
    return Job("greenhouse", "Acme", "1", title, location, "https://x",
               published_at=datetime.now(timezone.utc) - timedelta(days=age_days))


@pytest.mark.parametrize("title,location,expected", [
    ("Senior Data Engineer (m/f/d)", "Berlin", True),
    ("Analytics Engineer - Marketing", "Remote, Germany", True),
    ("Data Engineer", "", True),                          # no location -> pass
    ("Backend Engineer", "Berlin", False),                # title not included
    ("Data Engineer Intern", "Berlin", False),            # excluded word
    ("Internal Tools Data Engineer", "Berlin", True),     # 'intern' != 'Internal'
    ("Data Engineer", "Remote - United States", False),   # excluded location
    ("Data Engineer", "US-CA-Menlo Park", False),
    ("Data Engineer", "Barcelona", False),                # location not included
])
def test_matches(title, location, expected):
    assert F.matches(job(title, location)) is expected


def test_old_posting_is_skipped():
    assert F.matches(job("Data Engineer", age_days=30)) is False


def test_from_config_handles_missing_keys():
    f = JobFilter.from_config({"title_include": ["dbt"]})
    assert f.matches(job("dbt Developer", "Anywhere"))
