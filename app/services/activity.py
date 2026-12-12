"""Local calendar buckets for the dashboard and the classic trend endpoint."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func
from sqlmodel import select


def local_midnight_utc(day: date) -> datetime:
    # The DB stores naive UTC; do not reuse today's UTC offset across DST changes.
    return datetime.combine(day, time.min).astimezone(timezone.utc).replace(tzinfo=None)  # noqa: UP017 (Python 3.10)


def activity_days(count: int) -> list[date]:
    today = date.today()
    return [today - timedelta(days=i) for i in reversed(range(count))]


def daily_counts(session, days: list[date], platform: str | None, *models, conditions=()):
    """Count scoped activity and all-platform totals for the last day without loading history."""
    start = local_midnight_utc(days[0])
    index = {day.isoformat(): i for i, day in enumerate(days)}
    counts = [0] * len(days)
    today = {}
    for model in models:
        local_day = func.date(model.created_at, 'localtime')
        statement = (select(model.platform, local_day, func.count())
                     .where(model.created_at >= start, *conditions)
                     .group_by(model.platform, local_day))
        for pf, label, n in session.exec(statement):
            i = index.get(label)
            if i is None:
                continue
            if i == len(days) - 1:
                today[pf] = today.get(pf, 0) + n
            if not platform or pf == platform:
                counts[i] += n
    return counts, today
