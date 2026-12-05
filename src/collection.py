"""Persist successful desktop polls independently of activity and API timestamps.

Coverage is bounded polling evidence, not proof of user presence or OS sleep.
All wall times use the existing database's machine-local, naive time convention.
"""
from datetime import datetime, timedelta
import logging
import sqlite3

from .database import get_db

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
STALE_AFTER_SECONDS = 86400
logger = logging.getLogger(__name__)


def stamp(value):
    return value.strftime(TIME_FORMAT)


def parse_sample_time(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, TIME_FORMAT)
    except (TypeError, ValueError):
        return None


def sample_cutoff(now, sample, session_end=None):
    """A missing or future sample cannot establish a duration."""
    evidence = parse_sample_time(sample)
    end = parse_sample_time(session_end)
    return min(evidence, end or now) if evidence is not None and evidence <= now else None


def session_sample(conn, session_id):
    row = conn.execute(
        """SELECT s.start_time, s.end_time,
                  COALESCE((SELECT last_success_at FROM collection_periods
                            WHERE session_id = s.id ORDER BY id DESC LIMIT 1),
                           s.last_poll_time) AS sample
           FROM sessions s WHERE s.id = ?""", (session_id,),
    ).fetchone()
    return row


def settle_open_activities(conn, session_id, now):
    """Close every open desktop/system activity at the last available evidence."""
    session = session_sample(conn, session_id)
    if session is None:
        return now
    end = sample_cutoff(now, session["sample"], session["end_time"])
    for row in conn.execute(
        """SELECT id,start_time FROM window_activity WHERE session_id = ?
           AND end_time IS NULL AND COALESCE(source,'desktop') IN ('desktop','system')""",
        (session_id,),
    ).fetchall():
        start = parse_sample_time(row["start_time"])
        if start is not None:
            cutoff = max(start, end or start)
            conn.execute(
                "UPDATE window_activity SET end_time=?,duration_seconds=? WHERE id=?",
                (stamp(cutoff), int((cutoff - start).total_seconds()), row["id"]),
            )
    start = parse_sample_time(session["start_time"]) or now
    return max(start, end or start)


class CollectionRecorder:
    """One instance per engine lifetime; never join coverage across restarts."""

    def __init__(self, clock):
        self.clock = clock
        self.period_id = None
        self.last_time = None
        self.last_monotonic = None
        self.last_session = None
        self.last_tolerance = None

    def interrupt(self):
        # Keep the persisted last success unchanged on failure/shutdown.
        period_id, self.period_id = self.period_id, None
        if period_id is not None:
            try:
                with get_db().connect() as conn:
                    conn.execute(
                        "UPDATE collection_periods SET interrupted = 1 WHERE id = ?",
                        (period_id,),
                    )
            except sqlite3.Error:
                # Disk failure must not terminate the retry loop or join periods
                # on recovery. The persisted timestamp still expires normally.
                logger.exception("Could not persist collection interruption")

    def record(self, now, session_id, observation, tolerance, *, write_activity=None):
        monotonic = self.clock.monotonic()
        continuous = (
            self.period_id is not None
            and self.last_session == session_id
            and self.last_tolerance == tolerance
            and 0 <= (now - self.last_time).total_seconds() <= tolerance
            and 0 <= monotonic - self.last_monotonic <= tolerance
        )
        with get_db().connect() as conn:
            if write_activity is not None:
                conn.execute("BEGIN IMMEDIATE")
                if not conn.execute(
                    "SELECT 1 FROM sessions WHERE id = ? AND is_active = 1", (session_id,)
                ).fetchone():
                    raise sqlite3.OperationalError("Tracking session was closed")
                write_activity(conn)
            if continuous:
                conn.execute(
                    """UPDATE collection_periods SET last_success_at = ?, observation = ?
                       WHERE id = ?""", (stamp(now), observation, self.period_id),
                )
                period_id = self.period_id
            else:
                period_id = conn.execute(
                    """INSERT INTO collection_periods
                       (session_id, started_at, last_success_at, observation, tolerance_seconds)
                       VALUES (?, ?, ?, ?, ?)""",
                    (session_id, stamp(now), stamp(now), observation, tolerance),
                ).lastrowid
            conn.execute("UPDATE sessions SET last_poll_time = ? WHERE id = ?", (stamp(now), session_id))
        # Advance in-memory state only after commit succeeds.
        self.period_id = period_id
        self.last_time = now
        self.last_monotonic = monotonic
        self.last_session = session_id
        self.last_tolerance = tolerance


def _coverage(rows, start, end):
    intervals = []
    for row in rows:
        left = max(start, datetime.strptime(row["started_at"], TIME_FORMAT))
        right = min(end, datetime.strptime(row["last_success_at"], TIME_FORMAT))
        if right <= left:
            continue
        if intervals and left <= intervals[-1][1]:
            intervals[-1] = (intervals[-1][0], max(right, intervals[-1][1]))
        else:
            intervals.append((left, right))
    unknown = []
    cursor = start
    for left, right in intervals:
        if left > cursor:
            unknown.append({"start": stamp(cursor), "end": stamp(left)})
        cursor = right
    if cursor < end:
        unknown.append({"start": stamp(cursor), "end": stamp(end)})
    covered = sum((right - left).total_seconds() for left, right in intervals)
    return {
        "start": stamp(start), "end": stamp(end),
        "status": "unknown" if not intervals else ("partial" if unknown else "complete"),
        "covered_seconds": int(covered),
        "observed_intervals": [{"start": stamp(a), "end": stamp(b)} for a, b in intervals],
        "unknown_intervals": unknown,
    }


def get_collection_quality(now=None, *, windows=None):
    """Read persisted evidence; an API read must never refresh collection time."""
    now = (now or datetime.now()).replace(microsecond=0)
    today = now.replace(hour=0, minute=0, second=0)
    week = today - timedelta(days=6)
    windows = windows if windows is not None else {"today": (today, now), "last_7_days": (week, now)}
    first = min(start for start, _ in windows.values())
    with get_db().connect() as conn:
        conn.execute("BEGIN")
        latest = conn.execute("SELECT * FROM collection_periods ORDER BY id DESC LIMIT 1").fetchone()
        rows = conn.execute(
            """SELECT * FROM collection_periods WHERE last_success_at >= ?
               AND started_at <= ? ORDER BY started_at, id""", (stamp(first), stamp(now)),
        ).fetchall()
        # Historical activity bounds are informational, never collection evidence.
        bounds = conn.execute(
            """SELECT MIN(start_time), MAX(COALESCE(end_time, start_time))
               FROM window_activity WHERE COALESCE(source, 'desktop') IN ('desktop', 'system')"""
        ).fetchone()
    age = None
    freshness = "unknown"
    status = "coverage_unknown"
    if latest:
        age = (now - datetime.strptime(latest["last_success_at"], TIME_FORMAT)).total_seconds()
        if age < 0:
            freshness = "unknown"
            status = "coverage_unknown"
        elif age > STALE_AFTER_SECONDS:
            freshness = "stale"
            status = "historical_stale"
        elif latest["interrupted"] or age > latest["tolerance_seconds"]:
            freshness = "expired"
            status = "interrupted"
        else:
            freshness = "fresh"
            status = {"active": "collecting", "idle": "idle", "filtered": "no_activity"}[
                latest["observation"]
            ]
    return {
        "source": "desktop_successful_poll",
        "time_basis": "machine_local_naive",
        "last_successful_collection_at": latest["last_success_at"] if latest else None,
        "last_observation": latest["observation"] if latest else None,
        "last_session_id": latest["session_id"] if latest else None,
        "age_seconds": age,
        "freshness": freshness,
        "collection_status": status,
        "freshness_threshold_seconds": latest["tolerance_seconds"] if latest else None,
        "stale_after_seconds": STALE_AFTER_SECONDS,
        "activity_record_bounds": {"oldest": bounds[0], "latest": bounds[1]},
        "coverage": {key: _coverage(rows, start, min(end, now))
                     for key, (start, end) in windows.items()},
    }
