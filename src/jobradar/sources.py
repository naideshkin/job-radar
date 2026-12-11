"""Fetchers for public ATS job-board endpoints.

Every fetcher takes a Company and returns a list of Job objects.
The endpoints are the same ones the companies' own career widgets use:
no auth, no scraping of HTML.
"""
from __future__ import annotations

import html
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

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


def _post(url: str, payload: dict) -> requests.Response:
    resp = _session.post(url, json=payload, timeout=TIMEOUT)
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
    # Optional country filter in the slug: "BoschGroup@de" -> only German postings.
    slug, _, country = c.slug.partition("@")
    extra = {"country": country.lower()} if country else {}
    jobs, offset, limit = [], 0, 100
    while True:
        data = _get(
            f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
            limit=limit,
            offset=offset,
            **extra,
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
                    url=f"https://jobs.smartrecruiters.com/{slug}/{j['id']}",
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


# --- Workable -------------------------------------------------------------

def fetch_workable(c: Company) -> list[Job]:
    data = _get(
        f"https://apply.workable.com/api/v1/widget/accounts/{c.slug}", details="true"
    ).json()
    jobs = []
    for j in data.get("jobs", []):
        location = ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        if j.get("telecommuting"):
            location = f"{location} (remote)" if location else "Remote"
        jobs.append(
            Job(
                source="workable",
                company=c.name,
                external_id=str(j.get("shortcode") or j.get("id")),
                title=j.get("title", ""),
                location=location,
                url=j.get("url", ""),
                published_at=_parse_dt(j.get("published_on") or j.get("created_at")),
                description=_strip_html(j.get("description")),
            )
        )
    return jobs


# --- Teamtailor (public RSS feed) ----------------------------------------

_TT = "{https://teamtailor.com/locations}"


def fetch_teamtailor(c: Company) -> list[Job]:
    root = ET.fromstring(_get(f"https://{c.slug}.teamtailor.com/jobs.rss").content)
    jobs = []
    for item in root.iter("item"):
        places = []
        for loc in item.iter(f"{_TT}location"):
            places.append(
                ", ".join(
                    x for x in (loc.findtext(f"{_TT}city"), loc.findtext(f"{_TT}country")) if x
                )
            )
        location = " / ".join(dict.fromkeys(p for p in places if p))
        if item.findtext("remoteStatus", "none") not in ("none", ""):
            location = f"{location} (remote)" if location else "Remote"
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", ""))
        except (TypeError, ValueError):
            published = None
        link = item.findtext("link", "")
        jobs.append(
            Job(
                source="teamtailor",
                company=c.name,
                external_id=item.findtext("guid") or link,
                title=item.findtext("title", ""),
                location=location,
                url=link,
                published_at=published,
                description=_strip_html(item.findtext("description")),
            )
        )
    return jobs


# --- JOIN (join.com) ------------------------------------------------------
# JOIN has no public API. The company page embeds its job list as JSON in a
# <script> block (5 jobs per page). The block has changed once already, so
# both known shapes are accepted:
#   <script id="__NEXT_DATA__">   {"props": {"pageProps": {"pageData": ...}}}
#   <script id="island-page-data"> {"pageData": ...}

_JOIN_JSON = re.compile(
    r'<script[^>]*\bid="(?:__NEXT_DATA__|island-page-data)"[^>]*>(.*?)</script>', re.S
)


def _join_page(slug: str, page: int) -> dict:
    html_text = _get(f"https://join.com/companies/{slug}", page=page).text
    m = _JOIN_JSON.search(html_text)
    if not m:
        raise ValueError(f"join.com/{slug}: no embedded job data found (page layout changed?)")
    data = json.loads(m.group(1))
    page_data = data.get("pageData") or data["props"]["pageProps"]["pageData"]
    return page_data["jobs"]


def fetch_join(c: Company) -> list[Job]:
    jobs, page = [], 1
    while True:
        block = _join_page(c.slug, page)
        for j in block.get("items", []):
            city = j.get("city") or {}
            location = ", ".join(
                x for x in (city.get("cityName"), city.get("countryName")) if x
            )
            if j.get("workplaceType") == "REMOTE" or j.get("remoteType"):
                location = f"{location} (remote)" if location else "Remote"
            jobs.append(
                Job(
                    source="join",
                    company=c.name,
                    external_id=str(j["id"]),
                    title=j.get("title", ""),
                    location=location,
                    url=f"https://join.com/companies/{c.slug}/{j['idParam']}",
                    published_at=_parse_dt(j.get("createdAt")),
                )
            )
        pagination = block.get("pagination") or {}
        if page >= pagination.get("pageCount", 1):
            return jobs
        page += 1


# --- Workday --------------------------------------------------------------
# Slug is "tenant/wdN/site", read off the careers URL:
#   https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite
#   -> nvidia/wd5/NVIDIAExternalCareerSite
# The listing is newest-first but only has relative dates ("Posted 3 Days Ago"),
# and multi-location jobs show just "2 Locations". So the board is filtered
# server-side to its German locations (facet ids are looked up per tenant; a
# company with none returns nothing) and read until the postings are older
# than a month.

WORKDAY_PAGE = 20
WORKDAY_MAX_PAGES = 25
_POSTED = re.compile(r"posted\s+(?:(today)|(yesterday)|(\d+)\+?\s+days?\s+ago)", re.I)


def _workday_posted(text: str | None) -> datetime | None:
    m = _POSTED.search(text or "")
    if not m:
        return None
    days = 0 if m.group(1) else 1 if m.group(2) else int(m.group(3))
    now = datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)


_DE_PLACE = re.compile(
    r"germany|deutschland|berlin|m[uü]nchen|munich|hamburg|frankfurt|k[oö]ln|cologne|"
    r"d[uü]sseldorf|stuttgart|leipzig|dresden|hannover|n[uü]rnberg|nuremberg|bremen|"
    r"bonn|essen|dortmund|mannheim|karlsruhe|potsdam|walldorf",
    re.I,
)


def _workday_german_locations(facets: list, param: str | None = None) -> tuple[dict, bool]:
    """Collect ids of German locations from a Workday facet tree.

    Returns ({facetParameter: [ids]}, saw_location_facet). Location facets are
    the ones whose parameter name contains "location"; their leaves are
    entries like "Frankfurt, Germany" or "Germany (Virtual)".
    """
    found: dict[str, list[str]] = {}
    saw = False
    for node in facets:
        if "values" in node:
            sub, sub_saw = _workday_german_locations(
                node["values"], node.get("facetParameter") or param
            )
            for k, ids in sub.items():
                found.setdefault(k, []).extend(ids)
            saw = saw or sub_saw or "location" in (node.get("facetParameter") or "").lower()
        elif param and "location" in param.lower():
            saw = True
            if _DE_PLACE.search(str(node.get("descriptor", ""))):
                found.setdefault(param, []).append(node["id"])
    return found, saw


def fetch_workday(c: Company) -> list[Job]:
    try:
        tenant, dc, site = c.slug.split("/")
    except ValueError:
        raise ValueError(f"Workday slug must be tenant/wdN/site, got '{c.slug}'") from None
    base = f"https://{tenant}.{dc}.myworkdayjobs.com"
    api = f"{base}/wday/cxs/{tenant}/{site}/jobs"

    def page(offset: int, facets: dict, limit: int = WORKDAY_PAGE) -> dict:
        return _post(
            api, {"appliedFacets": facets, "limit": limit, "offset": offset, "searchText": ""}
        ).json()

    german, has_locations = _workday_german_locations(page(0, {}, limit=1).get("facets", []))
    if has_locations and not german:
        return []  # the company has no job location in Germany at all
    applied = german  # empty when the board has no location facet: read it unfiltered
    germany = bool(german)

    jobs: list[Job] = []
    total = None
    for n in range(WORKDAY_MAX_PAGES):
        data = page(n * WORKDAY_PAGE, applied)
        total = data.get("total") or total or 0  # only the first page reports it
        postings = data.get("jobPostings", [])
        for j in postings:
            location = j.get("locationsText", "")
            if germany and "germany" not in location.lower():
                location = f"{location}, Germany" if location else "Germany"
            path = j.get("externalPath", "")
            bullets = j.get("bulletFields") or []
            jobs.append(
                Job(
                    source="workday",
                    company=c.name,
                    external_id=str(bullets[0]) if bullets else path,
                    title=j.get("title", ""),
                    location=location,
                    url=f"{base}/en-US/{site}{path}",
                    published_at=_workday_posted(j.get("postedOn")),
                )
            )
        if not postings or (n + 1) * WORKDAY_PAGE >= total:
            break
        if all("30+" in (j.get("postedOn") or "") for j in postings):
            break
    return jobs


FETCHERS: dict[str, Callable[[Company], list[Job]]] = {
    "greenhouse": fetch_greenhouse,
    "ashby": fetch_ashby,
    "lever": fetch_lever,
    "smartrecruiters": fetch_smartrecruiters,
    "personio": fetch_personio,
    "recruitee": fetch_recruitee,
    "workable": fetch_workable,
    "teamtailor": fetch_teamtailor,
    "join": fetch_join,
    "workday": fetch_workday,
}


def fetch(company: Company) -> list[Job]:
    try:
        fetcher = FETCHERS[company.ats]
    except KeyError:
        raise ValueError(f"Unknown ATS '{company.ats}' for {company.name}") from None
    return fetcher(company)
