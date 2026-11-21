from __future__ import annotations

import html
import logging
import time
from datetime import datetime, timezone

import requests

from .models import Job

log = logging.getLogger(__name__)


def _ago(dt: datetime | None) -> str:
    if dt is None:
        return "дата публикации неизвестна"
    minutes = int((datetime.now(timezone.utc) - dt).total_seconds() // 60)
    if minutes < 60:
        return f"опубликовано {max(minutes, 0)} мин назад"
    if minutes < 48 * 60:
        return f"опубликовано {minutes // 60} ч назад"
    return f"опубликовано {minutes // 1440} дн назад"


def format_job(job: Job) -> str:
    e = html.escape
    return (
        f"<b>{e(job.title)}</b>\n"
        f"🏢 {e(job.company)}\n"
        f"📍 {e(job.location or '—')}\n"
        f"🕒 {_ago(job.published_at)}\n"
        f'<a href="{e(job.url, quote=True)}">Открыть вакансию</a>'
    )


class Telegram:
    def __init__(self, token: str, chat_id: str):
        self.url = f"https://api.telegram.org/bot{token}/sendMessage"
        self.chat_id = chat_id

    def send(self, text: str) -> bool:
        for _attempt in range(3):
            resp = requests.post(
                self.url,
                json={
                    "chat_id": self.chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
                timeout=20,
            )
            if resp.status_code == 429:  # rate limited: Telegram says how long to wait
                retry = resp.json().get("parameters", {}).get("retry_after", 5)
                time.sleep(retry)
                continue
            if resp.ok:
                return True
            log.error("Telegram error %s: %s", resp.status_code, resp.text[:300])
            return False
        return False

    def send_job(self, job: Job) -> bool:
        return self.send(format_job(job))
