# job-radar

Watches the job boards of selected companies and sends new matching postings to Telegram, usually within minutes of publication.

Most companies publish jobs in an Applicant Tracking System (ATS) first, and LinkedIn or job sites pick them up later. job-radar reads the public JSON/XML feeds of those ATS directly. These are the same endpoints the companies' own career pages use, so there is no scraping and no login.

## Supported ATS

| ATS | Endpoint |
|---|---|
| Greenhouse | `boards-api.greenhouse.io/v1/boards/{slug}/jobs` |
| Ashby | `api.ashbyhq.com/posting-api/job-board/{slug}` |
| Lever | `api.lever.co/v0/postings/{slug}` |
| SmartRecruiters | `api.smartrecruiters.com/v1/companies/{slug}/postings` |
| Personio | `{slug}.jobs.personio.de/xml` |
| Recruitee | `{slug}.recruitee.com/api/offers/` |
| Workable | `apply.workable.com/api/v1/widget/accounts/{slug}` |
| Teamtailor | `{slug}.teamtailor.com/jobs.rss` (public RSS feed) |
| JOIN | `join.com/companies/{slug}`: no API, reads the JSON embedded in the page (`__NEXT_DATA__`), so it is the most fragile source |
| Workday | `{tenant}.{wdN}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs` (JSON, filtered to Germany server-side; dates are relative, so approximate) |

## How it works

```
companies.csv ──► fetch all boards in parallel ──► SQLite: is this posting new?
                                                        │
                                       new + matches filters (title, location, age)
                                                        ▼
                                                 Telegram message
```

- **Idempotent:** each posting has a stable key (`ats:company:posting_id`) and is announced once.
- **Bootstrap:** the first time a company is polled its existing postings are stored. By default (`notify_on_first_run: false`) this is silent, so adding a company doesn't flood the chat. With `notify_on_first_run: true`, matching jobs are sent right away, limited by `max_age_days`.
- **Fault-isolated:** one broken board (timeout, renamed slug) is logged and skipped. The rest of the run continues.

## Setup

1. **Create a bot.** In Telegram, message [@BotFather](https://t.me/BotFather), send `/newbot` and copy the token.
2. **Get your chat id.** Send any message to your bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `message.chat.id`.
3. **Configure.**
   ```bash
   cp .env.example .env                  # paste token and chat id
   cp companies.example.csv companies.csv  # your own target list (git-ignored)
   ```
   Edit `config.yaml` (filters, poll interval) and `companies.csv` (`company,ats,slug`).
   `companies.csv` is git-ignored on purpose: the list of companies you watch stays private.
4. **Try it locally.**
   ```bash
   pip install -e ".[dev]"
   python -m jobradar --once --dry-run   # prints what would be sent; uses an in-memory DB, nothing is saved or sent
   ```
5. **Run it 24/7.** On any small VPS:
   ```bash
   docker compose up -d --build
   docker compose logs -f
   ```

## Adding a company

Open the company's careers page and look at the URL behind "Apply":

| URL looks like | ats | slug |
|---|---|---|
| `job-boards.greenhouse.io/acme/...` or `?gh_jid=` | greenhouse | `acme` |
| `jobs.ashbyhq.com/acme/...` | ashby | `acme` |
| `jobs.lever.co/acme/...` | lever | `acme` |
| `jobs.smartrecruiters.com/Acme/...` | smartrecruiters | `Acme` (case-sensitive; `Acme@de` keeps only German postings) |
| `acme.jobs.personio.de/...` | personio | `acme` |
| `acme.recruitee.com/...` | recruitee | `acme` |
| `apply.workable.com/acme/...` | workable | `acme` |
| `acme.teamtailor.com/...` | teamtailor | `acme` |
| `join.com/companies/acme/...` | join | `acme` |
| `acme.wd3.myworkdayjobs.com/en-US/Careers` | workday | `acme/wd3/Careers` (tenant/datacenter/site, all three needed) |

## Development

```bash
pytest -q
ruff check .
```

## Roadmap

- [ ] LinkedIn job-alert emails as a second source (via IMAP)
- [ ] LLM relevance score against my CV in each notification
- [ ] Inline buttons (applied / skip), with the result written back to the DB
- [ ] Postgres + dbt models: dedup across sources, job lifecycle (SCD2), market stats
- [ ] Source health alerts (board returned 0 jobs, schema changed)
