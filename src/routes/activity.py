"""Activity endpoints — /api/v1/activity/*"""


from datetime import datetime

from fastapi import APIRouter, Query

from ..collection import get_collection_quality, parse_sample_time, sample_cutoff, session_sample
from ..database import get_db
from ..intervals import is_inferred_gap
from .stats import _range_bounds

router = APIRouter(prefix="/activity", tags=["Activity"])


@router.get("")
def list_activity(
    session_id: int = Query(default=None),
    process_name: str = Query(default=None),
    date_from: str = Query(default=None, description="ISO date, e.g. 2026-06-01"),
    date_to: str = Query(default=None, description="ISO date, e.g. 2026-06-22"),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
):
    """List activity records with optional filtering."""
    db = get_db()
    conditions = ["1=1"]
    params = []

    if session_id is not None:
        conditions.append("session_id = ?")
        params.append(session_id)
    if process_name:
        conditions.append("process_name = ?")
        params.append(process_name)
    if date_from is not None or date_to is not None:
        # The raw list supports a one-sided filter. Validate supplied endpoints.
        _range_bounds(date_from if date_from is not None else date_to,
                      date_to if date_to is not None else date_from)
    if date_from:
        conditions.append("start_time >= ?")
        params.append(date_from + " 00:00:00")
    if date_to:
        conditions.append("start_time <= ?")
        params.append(date_to + " 23:59:59")

    where = " AND ".join(conditions)

    with db.connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM window_activity WHERE {where} "
            f"ORDER BY id DESC LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()

        total = conn.execute(
            f"SELECT COUNT(*) as cnt FROM window_activity WHERE {where}", params
        ).fetchone()["cnt"]

    return {
        "data": {
            "activities": [dict(r) for r in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    }


@router.get("/recent")
def get_recent_activity(
    limit: int = Query(default=50, ge=1, le=500),
):
    """Get the most recent activity records."""
    now = datetime.now()
    quality = get_collection_quality(now, windows={"current": (now, now)})
    db = get_db()
    activities = []
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM window_activity ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        for row in rows:
            activity = dict(row)
            activity["inferred_gap"] = is_inferred_gap(row["process_name"], row["window_title"] or "")
            if row["end_time"] is None:
                sample = session_sample(conn, row["session_id"])
                start = parse_sample_time(row["start_time"])
                cutoff = sample_cutoff(now, sample["sample"], sample["end_time"]) if sample else None
                activity["observed_seconds"] = (
                    max(0, int((cutoff - start).total_seconds())) if cutoff and start else 0
                )
                activity["collection_live"] = (
                    quality["freshness"] == "fresh" and quality["last_session_id"] == row["session_id"]
                )
            activities.append(activity)
    return {"data": {"activities": activities, "limit": limit}}
