"""Parser tests on trimmed real API responses (shapes captured Nov 2026)."""
from datetime import datetime, timezone

import pytest

from jobradar import sources
from jobradar.models import Company


class FakeResp:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload

    @property
    def content(self):
        return self.payload.encode()

    @property
    def text(self):
        return self.payload

    def raise_for_status(self):
        pass


@pytest.fixture
def fake_get(monkeypatch):
    def install(payload_by_url):
        def _get(url, **params):
            for key, payload in payload_by_url.items():
                if key in url:
                    return FakeResp(payload(params) if callable(payload) else payload)
            raise AssertionError(f"unexpected url {url}")
        monkeypatch.setattr(sources, "_get", _get)
    return install


def test_greenhouse(fake_get):
    fake_get({"greenhouse.io": {"jobs": [{
        "id": 8242571,
        "title": "Data Engineer",
        "location": {"name": "Berlin"},
        "absolute_url": "https://n26.com/en-eu/careers/positions/8242571?gh_jid=8242571",
        "first_published": "2026-10-01T07:42:40-04:00",
        "updated_at": "2026-11-16T10:01:26-05:00",
        "content": "&lt;p&gt;&lt;strong&gt;About&lt;/strong&gt; us&lt;/p&gt;",
    }]}})
    [job] = sources.fetch(Company("N26", "greenhouse", "n26"))
    assert job.uid == "greenhouse:N26:8242571"
    assert job.location == "Berlin"
    assert job.published_at == datetime(2026, 10, 1, 11, 42, 40, tzinfo=timezone.utc)
    assert job.description == "About us"


def test_ashby_skips_unlisted_and_joins_locations(fake_get):
    fake_get({"ashbyhq.com": {"jobs": [
        {
            "id": "c105", "title": "Data Engineer - Data Platform", "location": "Hamburg or Berlin",
            "secondaryLocations": [{"location": "Remote Germany"}], "isListed": True,
            "jobUrl": "https://jobs.ashbyhq.com/statista/c105",
            "publishedAt": "2026-08-26T11:59:05.622+00:00", "descriptionPlain": "facts",
        },
        {"id": "hidden", "title": "x", "isListed": False},
    ]}})
    [job] = sources.fetch(Company("Statista", "ashby", "statista"))
    assert job.location == "Hamburg or Berlin / Remote Germany"
    assert job.published_at.year == 2026


def test_lever_epoch_millis(fake_get):
    fake_get({"lever.co": [{
        "id": "94f1", "text": "Analytics Engineer",
        "categories": {"location": "Berlin", "allLocations": ["Berlin", "Munich"]},
        "hostedUrl": "https://jobs.lever.co/finn/94f1", "createdAt": 1706092210381,
        "descriptionPlain": "Your Role",
    }]})
    [job] = sources.fetch(Company("FINN", "lever", "finn"))
    assert job.location == "Berlin / Munich"
    assert job.published_at == datetime.fromtimestamp(1706092210.381, tz=timezone.utc)


def test_smartrecruiters_paginates(fake_get):
    def page(params):
        if params["offset"] == 0:
            items = [{"id": str(i), "name": f"Job {i}", "releasedDate": "2026-11-21T03:19:48.973Z",
                      "location": {"fullLocation": "Berlin, Germany", "remote": False}}
                     for i in range(100)]
        else:
            items = [{"id": "100", "name": "Data Engineer", "releasedDate": "2026-11-21T03:19:48.973Z",
                      "location": {"city": "Berlin", "country": "de", "remote": True}}]
        return {"totalFound": 101, "content": items}
    fake_get({"smartrecruiters.com": page})
    jobs = sources.fetch(Company("Delivery Hero", "smartrecruiters", "DeliveryHero"))
    assert len(jobs) == 101
    assert jobs[-1].location == "Berlin, de (remote)"
    assert jobs[-1].url == "https://jobs.smartrecruiters.com/DeliveryHero/100"


def test_personio_xml(fake_get):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <workzag-jobs><position>
      <id>2579097</id><office>München</office>
      <additionalOffices><office>Berlin</office></additionalOffices>
      <name>(Senior) Data Engineer (m/w/d)</name>
      <jobDescriptions><jobDescription><name>Was</name>
        <value><![CDATA[<ul><li>Pipelines</li></ul>]]></value></jobDescription></jobDescriptions>
      <createdAt>2026-03-27T14:26:18+00:00</createdAt>
    </position></workzag-jobs>"""
    fake_get({"personio.de": xml})
    [job] = sources.fetch(Company("OMMAX", "personio", "ommax"))
    assert job.location == "München / Berlin"
    assert job.url == "https://ommax.jobs.personio.de/job/2579097"
    assert job.description == "Pipelines"


def test_recruitee(fake_get):
    fake_get({"recruitee.com": {"offers": [{
        "id": 2835200, "title": "Data Engineer", "location": "Remote job",
        "careers_url": "https://jobs.softgames.de/o/data-engineer",
        "published_at": "2026-11-20 12:14:43 UTC", "description": "<p>Hi</p>",
    }]}})
    [job] = sources.fetch(Company("SOFTGAMES", "recruitee", "softgames"))
    assert job.published_at == datetime(2026, 11, 20, 12, 14, 43, tzinfo=timezone.utc)


def test_workable(fake_get):
    fake_get({"apply.workable.com": {"jobs": [{
        "title": "Data Engineer", "shortcode": "81B46579FE", "telecommuting": True,
        "url": "https://apply.workable.com/j/81B46579FE", "published_on": "2026-05-29",
        "city": "Paris", "country": "France", "description": "<p>Hi</p>",
    }]}})
    [job] = sources.fetch(Company("HF", "workable", "huggingface"))
    assert job.external_id == "81B46579FE"
    assert job.location == "Paris, France (remote)"
    assert job.published_at == datetime(2026, 5, 29, tzinfo=timezone.utc)


def test_teamtailor(fake_get):
    rss = """<?xml version="1.0"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><item>
<title>Data Engineer</title><description>&lt;p&gt;Hi&lt;/p&gt;</description>
<pubDate>Tue, 24 Nov 2026 10:33:49 +0100</pubDate>
<link>https://x.teamtailor.com/jobs/1-data-engineer</link>
<remoteStatus>hybrid</remoteStatus><guid>abc-123</guid>
<tt:locations><tt:location><tt:city>Berlin</tt:city><tt:country>Germany</tt:country></tt:location></tt:locations>
</item></channel></rss>"""
    fake_get({"teamtailor.com": rss})
    [job] = sources.fetch(Company("X", "teamtailor", "x"))
    assert job.external_id == "abc-123"
    assert job.location == "Berlin, Germany (remote)"
    assert job.published_at is not None and job.description == "Hi"


def test_join_paginates(fake_get):
    import json

    def page(params):
        n = params["page"]
        item = {"id": n, "idParam": f"{n}-data-engineer", "title": "Data Engineer",
                "createdAt": "2026-11-01T10:00:00.000Z", "workplaceType": "REMOTE",
                "city": {"cityName": "Berlin", "countryName": "Germany"}}
        data = {"props": {"pageProps": {"pageData": {"jobs": {
            "items": [item], "pagination": {"page": n, "pageCount": 2}}}}}}
        return ('<script id="__NEXT_DATA__" type="application/json">'
                + json.dumps(data) + "</script>")

    fake_get({"join.com": page})
    jobs = sources.fetch(Company("X", "join", "x"))
    assert [j.external_id for j in jobs] == ["1", "2"]
    assert jobs[0].location == "Berlin, Germany (remote)"
    assert jobs[0].url == "https://join.com/companies/x/1-data-engineer"


def test_unknown_ats():
    with pytest.raises(ValueError):
        sources.fetch(Company("X", "workday", "x"))
