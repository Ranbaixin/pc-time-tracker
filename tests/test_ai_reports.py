from datetime import datetime
from pathlib import Path

from src.ai_reports import build_report_payload, report_bounds, sanitize_title
from src.config import AppConfig
from src.database import get_db, init_db


def test_sanitize_title_removes_sensitive_wrappers_and_noise():
    raw = (
        r"C:\Users\Ran-xin\客户A\报价.xlsx - Microsoft Edge "
        "和另外 3 个页面 user@example.com 192.168.1.8 "
        "https://example.com?a=secret"
    )

    cleaned = sanitize_title(raw)

    assert "Ran-xin" not in cleaned
    assert "客户A" not in cleaned
    assert "example.com" not in cleaned
    assert "192.168" not in cleaned
    assert "Microsoft Edge" not in cleaned
    assert "和另外" not in cleaned
    assert len(cleaned) <= 80


def test_report_bounds_cover_supported_ranges():
    now = datetime(2026, 7, 22, 15, 30)

    today = report_bounds("today", now)
    yesterday = report_bounds("yesterday", now)
    yesterday_today = report_bounds("yesterday_today", now)
    seven = report_bounds("recent_7_days", now)
    thirty = report_bounds("recent_30_days", now)

    assert today.current_start == datetime(2026, 7, 22)
    assert today.comparison_start == datetime(2026, 7, 21)
    assert today.comparison_end == datetime(2026, 7, 21, 15, 30)
    assert yesterday.current_start == datetime(2026, 7, 21)
    assert yesterday.current_end == datetime(2026, 7, 22)
    assert yesterday.comparison_start == datetime(2026, 7, 20)
    assert yesterday.comparison_end == datetime(2026, 7, 21)
    assert yesterday_today.current_start == datetime(2026, 7, 21)
    assert yesterday_today.current_end == now
    assert yesterday_today.comparison_start == datetime(2026, 7, 14)
    assert yesterday_today.comparison_end == datetime(2026, 7, 21)
    assert seven.current_start == datetime(2026, 7, 16)
    assert seven.comparison_start == datetime(2026, 7, 9)
    assert thirty.current_start == datetime(2026, 6, 23)
    assert thirty.comparison_start == datetime(2026, 5, 24)


def test_yesterday_today_scales_previous_seven_day_average(tmp_path: Path):
    init_db(str(tmp_path / "tracker.db"))
    with get_db().connect() as conn:
        sid = conn.execute(
            "INSERT INTO sessions(start_time,is_active) VALUES ('2026-07-01 00:00:00',0)"
        ).lastrowid
        for day in range(14, 21):
            conn.execute(
                """INSERT INTO window_activity(
                   session_id,process_name,window_title,start_time,end_time,
                   duration_seconds,source,category)
                   VALUES (?, 'Code.exe', 'baseline', ?, ?, 100, 'desktop', '开发')""",
                (sid, f"2026-07-{day:02d} 10:00:00", f"2026-07-{day:02d} 10:01:40"),
            )
        conn.execute(
            """INSERT INTO window_activity(
               session_id,process_name,window_title,start_time,end_time,
               duration_seconds,source,category)
               VALUES (?, 'Code.exe', 'current', '2026-07-21 10:00:00',
               '2026-07-21 10:00:50', 50, 'desktop', '开发')""",
            (sid,),
        )

    result = build_report_payload(
        "yesterday_today", now=datetime(2026, 7, 22, 12, 0)
    )

    assert result["comparison"]["active_seconds"] == 150
    assert result["comparison"]["window_switches"] == 2
    assert result["comparison"]["top_apps"] == [{"name": "Code.exe", "seconds": 150}]
    assert result["comparison"]["normalization"] == {
        "source_days": 7,
        "target_seconds": 129600,
    }


def test_payload_uses_normalized_duration_and_bounded_clean_titles(tmp_path: Path):
    init_db(str(tmp_path / "tracker.db"))
    with get_db().connect() as conn:
        sid = conn.execute(
            "INSERT INTO sessions(start_time,is_active) VALUES ('2026-07-22 09:00:00',1)"
        ).lastrowid
        for index in range(45):
            start = f"2026-07-22 09:{index:02d}:00"
            end = f"2026-07-22 09:{index:02d}:59"
            conn.execute(
                """INSERT INTO window_activity(
                   session_id,process_name,window_title,start_time,end_time,
                   duration_seconds,source,category)
                   VALUES (?, 'Code.exe', ?, ?, ?, 999, 'desktop', '开发')""",
                (sid, rf"C:\Users\secret\project-{index}.py - Visual Studio Code", start, end),
            )

    payload = build_report_payload(
        "today", now=datetime(2026, 7, 22, 15, 30), config=AppConfig()
    )

    assert payload["current"]["active_seconds"] == 45 * 59
    assert len(payload["major_activities"]) <= 40
    assert "Users" not in str(payload["major_activities"])
    assert "secret" not in str(payload["major_activities"])
    assert payload["payload_hash"]


def test_all_history_compacts_daily_trend(tmp_path: Path):
    init_db(str(tmp_path / "tracker.db"))
    with get_db().connect() as conn:
        sid = conn.execute(
            "INSERT INTO sessions(start_time,is_active) VALUES ('2020-01-01 00:00:00',0)"
        ).lastrowid
        for year in range(2020, 2027):
            conn.execute(
                """INSERT INTO window_activity(
                   session_id,process_name,window_title,start_time,end_time,
                   duration_seconds,source,category)
                   VALUES (?, 'Code.exe', 'project', ?, ?, 60, 'desktop', '开发')""",
                (sid, f"{year}-01-01 10:00:00", f"{year}-01-01 10:01:00"),
            )

    payload = build_report_payload(
        "all", now=datetime(2026, 7, 22, 15, 30), config=AppConfig()
    )

    assert "daily_active_seconds" not in payload["current"]
    assert len(payload["current"]["monthly_active_seconds"]) <= 60
    assert payload["current"]["yearly_active_seconds"]["2020"] == 60


def test_payload_hash_is_stable_when_only_query_time_changes(tmp_path: Path):
    init_db(str(tmp_path / "tracker.db"))
    with get_db().connect() as conn:
        sid = conn.execute(
            "INSERT INTO sessions(start_time,is_active) VALUES ('2026-07-22 10:00:00',1)"
        ).lastrowid
        conn.execute(
            """INSERT INTO window_activity(
               session_id,process_name,window_title,start_time,source,category)
               VALUES (?, 'Code.exe', 'project.py', '2026-07-22 10:00:00', 'desktop', '开发')""",
            (sid,),
        )

    first = build_report_payload("today", now=datetime(2026, 7, 22, 10, 5, 10))
    second = build_report_payload("today", now=datetime(2026, 7, 22, 10, 5, 50))

    assert first["payload_hash"] == second["payload_hash"]
    assert first["range_end"] == "2026-07-22 10:05:10"
    assert second["range_end"] == "2026-07-22 10:05:50"
