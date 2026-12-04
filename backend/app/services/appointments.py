"""Appointment slot logic. Viewings run 09:00-20:00 Gulf Standard Time (UTC+4), 1-hour slots."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Appointment, utcnow

GST = timezone(timedelta(hours=4))
OPEN_HOUR, CLOSE_HOUR = 9, 20
ACTIVE = ("requested", "confirmed")


def has_conflict(db: Session, workspace_id: int, agent_id: int | None, start: datetime, end: datetime,
                 exclude_id: int | None = None) -> Appointment | None:
    if agent_id is None:
        return None
    q = select(Appointment).where(
        Appointment.workspace_id == workspace_id, Appointment.agent_id == agent_id,
        Appointment.status.in_(ACTIVE), Appointment.starts_at < end, Appointment.ends_at > start,
    )
    if exclude_id:
        q = q.where(Appointment.id != exclude_id)
    return db.scalars(q).first()


def within_hours(start: datetime, end: datetime) -> bool:
    s, e = start.astimezone(GST), end.astimezone(GST)
    return s.date() == e.date() and s.hour >= OPEN_HOUR and (e.hour < CLOSE_HOUR or (e.hour == CLOSE_HOUR and e.minute == 0))


def next_free_slot(db: Session, workspace_id: int, agent_id: int | None, after: datetime | None = None,
                   duration_minutes: int = 60) -> datetime:
    t = (after or utcnow() + timedelta(hours=20)).astimezone(GST)
    t = t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    for _ in range(24 * 14):
        if t.hour < OPEN_HOUR:
            t = t.replace(hour=OPEN_HOUR)
        if t.hour + duration_minutes / 60 > CLOSE_HOUR:
            t = (t + timedelta(days=1)).replace(hour=OPEN_HOUR)
            continue
        start, end = t.astimezone(timezone.utc), (t + timedelta(minutes=duration_minutes)).astimezone(timezone.utc)
        if not has_conflict(db, workspace_id, agent_id, start, end):
            return start
        t += timedelta(hours=1)
    raise ValueError("No free slot in the next 14 days")


def fmt_gst(dt: datetime) -> str:
    return dt.astimezone(GST).strftime("%a %d %b, %I:%M %p GST").replace(" 0", " ")
