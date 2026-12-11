"""Business day: shops close late, so a "day" runs START_HOUR:00 PKT -> START_HOUR:00 next morning.
Configurable with BUSINESS_DAY_START_HOUR (default 4). Pakistan has no DST, so PKT = UTC+5 always."""
from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta

from .parser import PKT


def start_hour() -> int:
    h = int(os.environ.get("BUSINESS_DAY_START_HOUR", "4"))
    if not 0 <= h <= 12:
        raise ValueError("BUSINESS_DAY_START_HOUR must be 0-12")
    return h


def business_date(moment: datetime) -> date:
    """The business day a moment belongs to (02:00 on the 12th -> the 11th, with a 04:00 start)."""
    local = moment.astimezone(PKT)
    return (local - timedelta(hours=start_hour())).date()


def window(day: date) -> tuple[datetime, datetime]:
    """[start, end) of a business day, in PKT."""
    start = datetime.combine(day, time(start_hour()), PKT)
    return start, start + timedelta(days=1)


def contains(day: date, moment: datetime | str | None) -> bool:
    if moment is None:
        return False
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment)
    start, end = window(day)
    return start <= moment < end


def calendar_days(day: date) -> list[str]:
    """Calendar dates a business day touches (for the by-calendar-day indexes)."""
    start, end = window(day)
    last = (end - timedelta(seconds=1)).date()
    return [start.date().isoformat()] + ([last.isoformat()] if last != start.date() else [])


def today(now: datetime | None = None) -> date:
    return business_date(now or datetime.now(PKT))


def parse(text: str) -> date:
    return date.fromisoformat(text)
