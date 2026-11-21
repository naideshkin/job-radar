"""Fetchers for public ATS job-board endpoints.

Every fetcher takes a Company and returns a list of Job objects.
The endpoints are the same ones the companies' own career widgets use:
no auth, no scraping of HTML.
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import datetime, timezone

import requests

from .models import Company, Job

TIMEOUT = 30
HEADERS = {"User-Agent": "job-radar/0.1 (personal job alert bot)"}

_session = requests.Session()
_session.headers.update(HEADERS)


def _get(url: str, **params) -> requests.Response:
    resp = _session.get(url, params=params or None, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp


def _parse_dt(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):  # Lever: epoch millis
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    s = str(value).strip().replace(" UTC", "+00:00").replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = html.unescape(html.unescape(text))  # Greenhouse double-escapes
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# --- Greenhouse -----------------------------------------------------------

def fetch_greenhouse(c: Company) -> list[Job]:
    data = _get(f"https://boards-api.greenhouse.io/v1/boards/{c.slug}/jobs", content="true").json()
    return [
        Job(
            source="greenhouse",
            company=c.name,
            external_id=str(j["id"]),
            title=j.get("title", ""),
            location=(j.get("location") or {}).get("name", ""),
            url=j.get("absolute_url", ""),
            published_at=_parse_dt(j.get("first_published") or j.get("updated_at")),
            description=_strip_html(j.get("content")),
        )
        for j in data.get("jobs", [])
    ]


# --- Ashby ----------------------------------------------------------------

def fetch_ashby(c: Company) -> list[Job]:
    data = _get(f"https://api.ashbyhq.com/posting-api/job-board/{c.slug}").json()
    jobs = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        locations = [j.get("location", "")] + [
            loc.get("location", "") for loc in j.get("secondaryLocations") or []
        ]
        jobs.append(
            Job(
                source="ashby",
                company=c.name,
                external_id=j["id"],
                title=j.get("title", ""),
                location=" / ".join(x for x in locations if x),
                url=j.get("jobUrl", ""),
                published_at=_parse_dt(j.get("publishedAt")),
                description=j.get("descriptionPlain") or _strip_html(j.get("descriptionHtml")),
            )
        )
    return jobs


# --- Lever ----------------------------------------------------------------

def fetch_lever(c: Company) -> list[Job]:
    data = _get(f"https://api.lever.co/v0/postings/{c.slug}", mode="json").json()
    jobs = []
    for j in data:
        cats = j.get("categories") or {}
        locations = cats.get("allLocations") or [cats.get("location", "")]
        jobs.append(
            Job(
                source="lever",
                company=c.name,
                external_id=j["id"],
                title=j.get("text", ""),
                location=" / ".join(x for x in locations if x),
                url=j.get("hostedUrl", ""),
                published_at=_parse_dt(j.get("createdAt")),
                description=j.get("descriptionPlain", ""),
            )
        )
    return jobs


# --- SmartRecruiters ------------------------------------------------------

def fetch_smartrecruiters(c: Company) -> list[Job]:
    jobs, offset, limit = [], 0, 100
    while True:
        data = _get(
            f"https://api.smartrecruiters.com/v1/companies/{c.slug}/postings",
            limit=limit,
            offset=offset,
        ).json()
        for j in data.get("content", []):
            loc = j.get("location") or {}
            location = loc.get("fullLocation") or ", ".join(
                x for x in (loc.get("city"), loc.get("country")) if x
            )
            if loc.get("remote"):
                location += " (remote)"
            jobs.append(
                Job(
                    source="smartrecruiters",
                    company=c.name,
                    external_id=str(j["id"]),
                    title=j.get("name", ""),
                    location=location,
                    url=f"https://jobs.smartrecruiters.com/{c.slug}/{j['id']}",
                    published_at=_parse_dt(j.get("releasedDate")),
                )
            )
        offset += limit
        if offset >= data.get("totalFound", 0):
            return jobs


# --- Personio -------------------------------------------------------------

def fetch_personio(c: Company) -> list[Job]:
    root = ET.fromstring(_get(f"https://{c.slug}.jobs.personio.de/xml").content)
    jobs = []
    for p in root.iter("position"):
        offices = [p.findtext("office", "")] + [
            o.text or "" for o in p.findall("additionalOffices/office")
        ]
        desc = " ".join(v.text or "" for v in p.iter("value"))
        job_id = p.findtext("id", "")
        jobs.append(
            Job(
                source="personio",
                company=c.name,
                external_id=job_id,
                title=p.findtext("name", ""),
                location=" / ".join(x for x in offices if x),
                url=f"https://{c.slug}.jobs.personio.de/job/{job_id}",
                published_at=_parse_dt(p.findtext("createdAt")),
                description=_strip_html(desc),
            )
        )
    return jobs


# --- Recruitee ------------------------------------------------------------

def fetch_recruitee(c: Company) -> list[Job]:
    data = _get(f"https://{c.slug}.recruitee.com/api/offers/").json()
    jobs = []
    for j in data.get("offers", []):
        location = j.get("location") or ", ".join(
            x for x in (j.get("city"), j.get("country")) if x
        )
        jobs.append(
            Job(
                source="recruitee",
                company=c.name,
                external_id=str(j["id"]),
                title=j.get("title", ""),
                location=location,
                url=j.get("careers_url", ""),
                published_at=_parse_dt(j.get("published_at") or j.get("created_at")),
                description=_strip_html(j.get("description")),
            )
        )
    return jobs


FETCHERS: dict[str, Callable[[Company], list[Job]]] = {
    "greenhouse": fetch_greenhouse,
    "ashby": fetch_ashby,
    "lever": fetch_lever,
    "smartrecruiters": fetch_smartrecruiters,
    "personio": fetch_personio,
    "recruitee": fetch_recruitee,
}


def fetch(company: Company) -> list[Job]:
    try:
        fetcher = FETCHERS[company.ats]
    except KeyError:
        raise ValueError(f"Unknown ATS '{company.ats}' for {company.name}") from None
    return fetcher(company)
