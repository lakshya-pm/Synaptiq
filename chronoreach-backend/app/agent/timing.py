"""When an email may go out."""
import datetime as dt
import random
from zoneinfo import ZoneInfo, available_timezones

from app.models import Workspace


def is_timezone(name: str) -> bool:
    return name in available_timezones()


def in_window(ws: Workspace, at: dt.datetime) -> bool:
    local = at.astimezone(ZoneInfo(ws.timezone))
    return ws.send_start_hour <= local.hour < ws.send_end_hour and not (ws.weekdays_only and local.weekday() >= 5)


def next_window(ws: Workspace, at: dt.datetime) -> dt.datetime:
    """`at` itself if sending is allowed then, otherwise shortly after the next window opens."""
    if in_window(ws, at):
        return at
    zone = ZoneInfo(ws.timezone)
    local = at.astimezone(zone)
    for days in range(8):
        day = local.date() + dt.timedelta(days=days)
        opens = dt.datetime.combine(day, dt.time(ws.send_start_hour), tzinfo=zone)
        if opens > local and in_window(ws, opens):
            return (opens + dt.timedelta(minutes=random.uniform(0, 20))).astimezone(dt.UTC)
    raise ValueError("No sending window in the next week")


def send_gap(ws: Workspace) -> dt.timedelta:
    """A varied pause between two emails from one mailbox, short enough to fit the daily limit in the window."""
    window = (ws.send_end_hour - ws.send_start_hour) * 3600
    longest = min(180.0, window / max(ws.daily_send_limit, 1))
    return dt.timedelta(seconds=random.uniform(longest / 2, longest))
