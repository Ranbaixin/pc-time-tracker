"""Session endpoints — /api/v1/sessions/*"""

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query

from ..collection import get_collection_quality, sample_cutoff, session_sample, settle_open_activities
from ..database import get_db
from ..statistics import activity_timeline

router = APIRouter(prefix="/sessions", tags=["Sessions"])


@router.get("")
def list_sessions(
    limit: int = Query(default=30, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    include_active: bool = Query(default=True),
):
    """List sessions with pagination."""
    db = get_db()
    with db.connect() as conn:
        where = "" if include_active else "WHERE is_active = 0"
        rows = conn.execute(
            f"SELECT * FROM sessions {where} ORDER BY id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        total = conn.execute(
            f"SELECT COUNT(*) as cnt FROM sessions {where}"
        ).fetchone()["cnt"]

    sessions = []
    for r in rows:
        d = dict(r)
        # Convert is_active to bool
        d["is_active"] = bool(d["is_active"])
        sessions.append(d)

    return {"data": {"sessions": sessions, "total": total, "limit": limit, "offset": offset}}


@router.get("/current")
def get_current_session():
    """Get the current active session with live elapsed time."""
    db = get_db()
    now = datetime.now()
    quality = get_collection_quality(now, windows={"current": (now, now)})
    with db.connect() as conn:
        session = conn.execute(
            "SELECT * FROM sessions WHERE is_active = 1 ORDER BY id DESC LIMIT 1"
        ).fetchone()

        if not session:
            return {"data": None, "error": "No active session"}

        s = dict(session)

        # Calculate elapsed time
        start_dt = datetime.strptime(s["start_time"], "%Y-%m-%d %H:%M:%S")
        sample = session_sample(conn, s["id"])
        cutoff = sample_cutoff(now, sample["sample"], sample["end_time"])
        live = quality["freshness"] == "fresh" and quality["last_session_id"] == s["id"]
        elapsed = max(0, int(((now if live else cutoff or start_dt) - start_dt).total_seconds()))

        # Get current active window
        active_window = None
        current_activity = conn.execute(
            """SELECT * FROM window_activity
               WHERE session_id = ? AND end_time IS NULL
               ORDER BY id DESC LIMIT 1""",
            (s["id"],),
        ).fetchone()

        if live and quality["last_observation"] == "active" and current_activity:
            a = dict(current_activity)
            active_window = {
                "process_name": a["process_name"],
                "window_title": a["window_title"],
                "since": a["start_time"],
            }

        return {
            "data": {
                "id": s["id"],
                "start_time": s["start_time"],
                "elapsed_seconds": elapsed,
                "active_window": active_window,
                "collection_live": live,
                "observation": quality["last_observation"] if live else None,
                "is_active": True,
                "boot_time": s.get("boot_time"),
            }
        }


@router.get("/{session_id}")
def get_session(session_id: int):
    """Get a single session with aggregated activity breakdown."""
    db = get_db()
    with db.connect() as conn:
        session = conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()

        if not session:
            raise HTTPException(status_code=404, detail="Session not found")

        s = dict(session)
        s["is_active"] = bool(s["is_active"])

        start = datetime.strptime(s["start_time"], "%Y-%m-%d %H:%M:%S")
        end = datetime.strptime(s["end_time"], "%Y-%m-%d %H:%M:%S") if s["end_time"] else datetime.now()

    timeline = [x for x in activity_timeline(start, end, session_id=session_id) if not x.is_idle]
    totals: dict[str, int] = {}
    ids: dict[str, set[int]] = {}
    for item in timeline:
        totals[item.process_name] = totals.get(item.process_name, 0) + item.duration_seconds
        ids.setdefault(item.process_name, set()).add(item.activity_id)
    activities = sorted(totals.items(), key=lambda item: (-item[1], item[0]))
    total_time = sum(totals.values())

    return {
            "data": {
                "session": s,
                "activity_breakdown": [
                    {
                        "process_name": name,
                        "window_count": len(ids[name]),
                        "total_seconds": seconds,
                        "percentage": round(
                            (seconds / total_time * 100) if total_time > 0 else 0, 1
                        ),
                    }
                    for name, seconds in activities
                ],
                "total_active_seconds": total_time,
            }
        }


@router.post("/current/end")
def force_end_current_session():
    """Force-close the current active session."""
    db = get_db()
    now = datetime.now()

    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        session = conn.execute(
            "SELECT * FROM sessions WHERE is_active = 1 ORDER BY id DESC LIMIT 1"
        ).fetchone()

        if not session:
            return {"data": None, "error": "No active session to end"}

        s = dict(session)

        end_time = settle_open_activities(conn, s["id"], now).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "UPDATE sessions SET end_time = ?, is_active = 0 WHERE id = ?",
            (end_time, s["id"]),
        )

    return {"data": {"session_id": s["id"], "end_time": end_time, "closed": True}}
