"""Shared query layer for normalized activity statistics."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from .collection import sample_cutoff
from .database import get_db
from .intervals import (
    ActivityInterval,
    NormalizedSlice,
    interval_from_row,
    is_inferred_gap,
    normalize_activity,
    project_browser_details,
)


def day_bounds(date_value: str) -> tuple[datetime, datetime]:
    start = datetime.strptime(date_value, "%Y-%m-%d")
    return start, start + timedelta(days=1)


def load_intervals(
    start: datetime,
    end: datetime,
    *,
    now: datetime | None = None,
    session_id: int | None = None,
) -> list[ActivityInterval]:
    effective_now = now or datetime.now()
    conditions = ["w.start_time < ?", "(w.end_time IS NULL OR w.end_time > ?)"]
    params: list[object] = [
        min(end, effective_now).strftime("%Y-%m-%d %H:%M:%S"),
        start.strftime("%Y-%m-%d %H:%M:%S"),
    ]
    if session_id is not None:
        conditions.append("w.session_id = ?")
        params.append(session_id)
    db = get_db()
    with db.connect() as conn:
        rows = conn.execute(
            f"""SELECT w.*, s.end_time AS session_end,
                       CASE WHEN w.end_time IS NULL THEN COALESCE(
                          (SELECT p.last_success_at FROM collection_periods p
                           WHERE p.session_id = s.id ORDER BY p.id DESC LIMIT 1),
                          s.last_poll_time) END AS sample
                FROM window_activity w JOIN sessions s ON s.id = w.session_id
                WHERE {' AND '.join(conditions)} ORDER BY w.start_time,w.id""",
            params,
        ).fetchall()
    intervals = []
    for row in rows:
        item = interval_from_row(row)
        if item is None:
            continue
        end_time = item.end or sample_cutoff(effective_now, row["sample"], row["session_end"])
        if end_time is not None:
            end_time = min(end_time, effective_now)
            if end_time > max(item.start, start):
                intervals.append(replace(item, end=end_time))
    return intervals


def _observed_timeline(rows, start, end, now):
    # Old inferred gaps provide no evidence and cannot mask observed rows.
    observed = (item for item in rows if not is_inferred_gap(item.process_name, item.window_title))
    return normalize_activity(observed, start, end, now=now)


def activity_timeline(
    start: datetime,
    end: datetime,
    *,
    now: datetime | None = None,
    session_id: int | None = None,
) -> list[NormalizedSlice]:
    rows = load_intervals(start, end, now=now, session_id=session_id)
    return _observed_timeline(rows, start, end, now)


def browser_timeline(
    start: datetime,
    end: datetime,
    *,
    now: datetime | None = None,
) -> list[NormalizedSlice]:
    rows = load_intervals(start, end, now=now)
    desktop = _observed_timeline(rows, start, end, now)
    return project_browser_details(desktop, rows)


def clip_slice(item: NormalizedSlice, start: datetime, end: datetime) -> tuple[datetime, datetime] | None:
    clipped_start = max(item.start, start)
    clipped_end = min(item.end, end)
    return (clipped_start, clipped_end) if clipped_end > clipped_start else None

