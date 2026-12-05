from datetime import datetime

from src.ai_reports import build_report_payload
from src.database import init_db
from src.statistics import activity_timeline


def dt(value):
    return datetime.fromisoformat(value)


def test_open_activity_stops_at_last_sample_and_history_splits_at_midnight(tmp_path):
    db = init_db(str(tmp_path / "timing.db"))
    with db.connect() as conn:
        sid = conn.execute(
            "INSERT INTO sessions(start_time,last_poll_time) VALUES"
            "('2026-07-31 23:50:00','2026-08-01 00:10:00')"
        ).lastrowid
        conn.execute(
            "INSERT INTO window_activity(session_id,process_name,start_time)"
            " VALUES (?,'editor.exe','2026-07-31 23:50:00')", (sid,)
        )
    now = dt("2026-08-02 00:10:00")
    assert activity_timeline(dt("2026-08-02"), now, now=now) == []
    report = build_report_payload("all", now=now)
    assert report["current"]["monthly_active_seconds"] == {"2026-07": 600, "2026-08": 600}
    with db.connect() as conn:
        assert conn.execute("SELECT end_time FROM window_activity").fetchone()[0] is None


def test_unchanged_report_content_reuses_fingerprint(tmp_path):
    init_db(str(tmp_path / "empty.db"))
    first = build_report_payload("today", now=dt("2026-08-02 00:10:00"))
    later = build_report_payload("today", now=dt("2026-08-02 00:11:00"))
    assert first["range_end"] != later["range_end"]
    assert first["payload_hash"] == later["payload_hash"]


def test_legacy_inferred_gap_does_not_mask_observed_activity(tmp_path):
    db = init_db(str(tmp_path / "timing.db"))
    with db.connect() as conn:
        conn.execute("INSERT INTO sessions(start_time) VALUES ('2026-08-02 00:00:00')")
        conn.execute("INSERT INTO sessions(start_time) VALUES ('2026-08-02 00:01:00')")
        conn.execute(
            """INSERT INTO window_activity(session_id,process_name,window_title,start_time,end_time)
               VALUES (1,'[System Sleep]','Recovered offline gap','2026-08-02 00:00:00','2026-08-02 00:10:00'),
                      (2,'editor.exe','document','2026-08-02 00:01:00','2026-08-02 00:06:00')"""
        )
    end = dt("2026-08-02 00:10:00")
    result = activity_timeline(dt("2026-08-02"), end, now=end)
    assert [(period.process_name, period.duration_seconds) for period in result] == [("editor.exe", 300)]
