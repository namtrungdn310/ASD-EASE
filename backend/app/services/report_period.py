"""Calendar scopes use Vietnam receive dates, never ESP uptime or the host timezone."""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException

REPORT_TIMEZONE = timezone(timedelta(hours=7))


@dataclass(frozen=True)
class ReportPeriod:
    kind: str
    value: str
    start: datetime
    end: datetime


def parse_report_period(kind: str | None, value: str | None) -> ReportPeriod | None:
    if kind is None and value is None:
        return None
    try:
        if kind not in ('day', 'month') or value is None:
            raise ValueError
        pattern = r'[0-9]{4}-[0-9]{2}-[0-9]{2}' if kind == 'day' else r'[0-9]{4}-[0-9]{2}'
        if not re.fullmatch(pattern, value):
            raise ValueError
        start = datetime.fromisoformat(value if kind == 'day' else value + '-01').replace(tzinfo=REPORT_TIMEZONE)
        if kind == 'day':
            end = start + timedelta(days=1)
        elif start.month == 12:
            end = start.replace(year=start.year + 1, month=1)
        else:
            end = start.replace(month=start.month + 1)
        return ReportPeriod(kind, value, start.astimezone(timezone.utc), end.astimezone(timezone.utc))
    except (ValueError, OverflowError):
        raise HTTPException(422, 'INVALID_REPORT_PERIOD') from None
