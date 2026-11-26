from datetime import datetime, timezone

from jobradar import main as jr
from jobradar.filters import JobFilter
from jobradar.models import Company, Job
from jobradar.store import Store

ACME = Company("Acme", "greenhouse", "acme")
F = JobFilter(title_include=["data engineer"])


def make(i, title="Data Engineer"):
    return Job("greenhouse", "Acme", str(i), title, "Berlin", f"https://x/{i}",
               published_at=datetime.now(timezone.utc))


def run(monkeypatch, store, jobs):
    monkeypatch.setattr(jr, "fetch", lambda c: list(jobs))
    sent = []
    jr.poll_once([ACME], store, F, lambda j: sent.append(j.uid) or True)
    return sent


def test_first_run_is_silent_then_only_new_jobs_notify(monkeypatch, tmp_path):
    store = Store(tmp_path / "db.sqlite")

    assert run(monkeypatch, store, [make(1), make(2)]) == []           # bootstrap
    assert run(monkeypatch, store, [make(1), make(2)]) == []           # nothing new
    assert run(monkeypatch, store, [make(1), make(3), make(4, "Designer")]) == [
        "greenhouse:Acme:3"                                             # new + matching only
    ]


def test_notify_on_first_run(monkeypatch, tmp_path):
    store = Store(tmp_path / "db.sqlite")
    monkeypatch.setattr(jr, "fetch", lambda c: [make(1), make(2, "Designer")])
    sent = []
    jr.poll_once([ACME], store, F, lambda j: sent.append(j.uid) or True,
                 notify_on_first_run=True)
    assert sent == ["greenhouse:Acme:1"]


def test_company_with_empty_board_is_bootstrapped(monkeypatch, tmp_path):
    store = Store(tmp_path / "db.sqlite")
    assert run(monkeypatch, store, []) == []
    assert run(monkeypatch, store, [make(1)]) == ["greenhouse:Acme:1"]


def test_failing_source_does_not_break_run(monkeypatch, tmp_path):
    store = Store(tmp_path / "db.sqlite")

    def boom(c):
        raise RuntimeError("503")
    monkeypatch.setattr(jr, "fetch", boom)
    assert jr.poll_once([ACME], store, F, lambda j: True) == 0
    assert not store.known_company("Acme")  # will bootstrap once it recovers
