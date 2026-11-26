"""job-radar: poll company ATS boards and push new matching jobs to Telegram.

python -m jobradar            # loop forever, poll every N minutes
python -m jobradar --once     # single poll (e.g. for cron)
python -m jobradar --dry-run  # print instead of sending to Telegram
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from .filters import JobFilter
from .models import Company, Job
from .sources import fetch
from .store import Store
from .telegram import Telegram, format_job

log = logging.getLogger("jobradar")


def load_companies(path: str | Path) -> list[Company]:
    with open(path, newline="", encoding="utf-8") as f:
        return [
            Company(
                name=r["company"].strip(),
                ats=r["ats"].strip().lower(),
                slug=r["slug"].strip(),
            )
            for r in csv.DictReader(f)
            if r.get("company") and not r["company"].startswith("#")
        ]


def _safe_fetch(company: Company) -> tuple[Company, list[Job] | None]:
    try:
        return company, fetch(company)
    except Exception as exc:  # one broken board must not stop the run
        log.warning("%s (%s/%s): %s", company.name, company.ats, company.slug, exc)
        return company, None


def poll_once(
    companies,
    store: Store,
    job_filter: JobFilter,
    notify,
    workers: int = 8,
    notify_on_first_run: bool = False,
) -> int:
    """Fetch all boards, store new postings, notify about new matching ones.

    The first time a company is seen, its current postings are stored silently,
    otherwise adding a company would flood the chat with its whole backlog.
    With notify_on_first_run=True matching jobs are sent right away; the
    filter's max_age_days then keeps old postings out.
    """
    sent = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_safe_fetch, companies))

    for company, jobs in results:
        if jobs is None:
            continue
        bootstrap = not store.known_company(company.name)
        new = store.new_jobs(jobs)
        for job in new:
            matched = job_filter.matches(job)
            notified = False
            if matched and (notify_on_first_run or not bootstrap):
                notified = notify(job)
                sent += int(notified)
            store.add(job, matched=matched, notified=notified)
        if bootstrap:
            store.mark_company_known(company.name)
            log.info(
                "%s: first run, stored %d existing jobs silently",
                company.name,
                len(new),
            )
        elif new:
            log.info("%s: %d new jobs", company.name, len(new))
    return sent


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="jobradar")
    parser.add_argument("--config", default=os.getenv("JOBRADAR_CONFIG", "config.yaml"))
    parser.add_argument("--once", action="store_true", help="poll once and exit")
    parser.add_argument(
        "--dry-run", action="store_true", help="print jobs instead of sending"
    )
    args = parser.parse_args(argv)
    env_file = Path(".env")
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())

    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    with open(args.config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    companies = load_companies(cfg.get("companies_file", "companies.csv"))
    # A dry run must not touch the real database: otherwise the jobs it
    # "announces" on the console are marked as notified and never reach Telegram.
    store = Store(":memory:" if args.dry_run else cfg.get("db_path", "data/jobradar.db"))
    job_filter = JobFilter.from_config(cfg.get("filters", {}))
    interval = int(cfg.get("poll_interval_minutes", 10)) * 60
    notify_first = bool(cfg.get("notify_on_first_run", False))

    if args.dry_run:

        def notify(job: Job) -> bool:
            print(format_job(job), end="\n\n")
            return True

    else:
        tg = Telegram(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"])
        notify = tg.send_job

    log.info("Watching %d companies, poll every %d min", len(companies), interval // 60)
    while True:
        started = time.monotonic()
        sent = poll_once(
            companies, store, job_filter, notify, notify_on_first_run=notify_first
        )
        log.info(
            "Poll done in %.1fs, %d notifications", time.monotonic() - started, sent
        )
        if args.once:
            break
        time.sleep(max(0, interval - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
