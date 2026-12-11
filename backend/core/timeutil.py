"""All business times are Asia/Kolkata. Dates are 'YYYY-MM-DD', times 'HH:MM'."""
import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
UNIT_MIN = 30  # slot-lock granularity in minutes


def parse_date(s):
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def to_minutes(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def from_minutes(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def ist_to_utc(d, hhmm):
    return datetime(d.year, d.month, d.day, int(hhmm[:2]), int(hhmm[3:5]), tzinfo=IST).astimezone(UTC)


def today_ist(now=None):
    return (now or datetime.now(UTC)).astimezone(IST).date()


def unit_key(d, minutes):
    return f"{d.isoformat()}T{from_minutes(minutes).replace(':', '')}"


def fmt_ist(dt):
    return dt.astimezone(IST).strftime("%d %b %Y, %I:%M %p")


def days_in_month(year, month):
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return [first + timedelta(days=i) for i in range((nxt - first).days)]
