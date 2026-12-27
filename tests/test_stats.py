from src.database import get_db, init_db
from src.routes.stats import get_categories, get_daily_stats, get_summary, get_timeline
from src.routes.sessions import get_session


def seed(tmp_path):
    init_db(str(tmp_path / "tracker.db"))
    with get_db().connect() as conn:
        session = conn.execute(
            "INSERT INTO sessions(start_time, is_active) VALUES ('2026-07-12 23:50:00', 0)"
        ).lastrowid
        conn.execute(
            """INSERT INTO window_activity(
                session_id, process_name, window_title, start_time, end_time,
                duration_seconds, source, category, sub_category, site_name
            ) VALUES (?, 'chrome.exe', 'GitHub - Chrome', '2026-07-12 23:50:00',
                      '2026-07-13 00:20:00', 1800, 'desktop', '浏览', '浏览器', 'GitHub')""",
            (session,),
        )
        conn.execute(
            """INSERT INTO window_activity(
                session_id, process_name, window_title, start_time, end_time,
                duration_seconds, source
            ) VALUES (?, '[System Sleep]', 'sleep', '2026-07-13 00:10:00',
                      '2026-07-13 00:15:00', 300, 'system')""",
            (session,),
        )
        conn.execute(
            """INSERT INTO window_activity(
                session_id, process_name, window_title, start_time, end_time,
                duration_seconds, source, site_name
            ) VALUES (?, '[Browser] github.com', 'GitHub', '2026-07-13 00:00:00',
                      '2026-07-13 00:10:00', 600, 'browser', 'github.com')""",
            (session,),
        )


def test_summary_clips_cross_day_and_removes_sleep_overlap(tmp_path):
    seed(tmp_path)

    result = get_summary("2026-07-13")["data"]

    assert result["total_seconds"] == 900
    assert result["idle_seconds"] == 300
    assert result["top_processes"][0]["process_name"] == "chrome.exe"
    assert result["top_processes"][0]["total_seconds"] == 900
    assert result["top_processes"][0]["percentage"] == 100.0


def test_daily_allocates_cross_midnight_to_each_day(tmp_path):
    seed(tmp_path)

    result = get_daily_stats(
        days=2, date_from="2026-07-12", date_to="2026-07-13"
    )["data"]["daily"]

    assert result == [
        {"date": "2026-07-12", "total_seconds": 600, "idle_seconds": 0,
         "top_process": "chrome.exe"},
        {"date": "2026-07-13", "total_seconds": 900, "idle_seconds": 300,
         "top_process": "chrome.exe"},
    ]


def test_timeline_never_counts_browser_as_extra_active_time(tmp_path):
    seed(tmp_path)

    timeline = get_timeline("2026-07-13")["data"]["timeline"]

    assert timeline[0]["active_seconds"] == 900
    assert max(x["active_seconds"] for x in timeline) <= 3600


def test_session_breakdown_uses_normalized_timeline(tmp_path):
    seed(tmp_path)

    result = get_session(1)["data"]

    assert result["total_active_seconds"] == 1500
    assert result["activity_breakdown"] == [{
        "process_name": "chrome.exe",
        "window_count": 1,
        "total_seconds": 1500,
        "percentage": 100.0,
    }]


def test_categories_include_app_breakdown_from_same_active_intervals(tmp_path):
    seed(tmp_path)
    with get_db().connect() as conn:
        conn.execute(
            """INSERT INTO window_activity(session_id,process_name,start_time,end_time,category,source)
               VALUES (1,'edge.exe','2026-07-13 00:20:00','2026-07-13 00:22:00','浏览','desktop'),
                      (1,'edge.exe','2026-07-13 00:22:00','2026-07-13 00:23:00','其他','desktop'),
                      (1,'chrome.exe','2026-07-13 00:23:00','2026-07-13 00:24:00','浏览','desktop')"""
        )
    data = get_categories("2026-07-13")["data"]
    assert data["applications_by_category"] == {
        "浏览": [
            {"process_name": "chrome.exe", "total_seconds": 960},
            {"process_name": "edge.exe", "total_seconds": 120},
        ],
        "其他": [{"process_name": "edge.exe", "total_seconds": 60}],
    }
    for category, apps in data["applications_by_category"].items():
        assert sum(item["total_seconds"] for item in apps) == data["categories"][category]
    assert get_categories("2026-07-14")["data"]["applications_by_category"] == {}


def test_category_scenes_split_one_app_and_preserve_category_time(tmp_path):
    seed(tmp_path)
    with get_db().connect() as conn:
        conn.execute(
            """INSERT INTO window_activity(
                   session_id,process_name,start_time,end_time,source,category,project_name,content_type)
               VALUES (1,'editor.exe','2026-07-13 00:20:00','2026-07-13 00:21:00','desktop','开发','项目甲',''),
                      (1,'editor.exe','2026-07-13 00:21:00','2026-07-13 00:23:00','desktop','开发','','文档'),
                      (1,'editor.exe','2026-07-13 00:23:00','2026-07-13 00:24:00','desktop','开发','','')"""
        )
    data = get_categories("2026-07-13")["data"]
    assert data["scenes_by_category"]["开发"] == [
        {"process_name": "editor.exe", "scene": "文档", "total_seconds": 120},
        {"process_name": "editor.exe", "scene": "未识别场景", "total_seconds": 60},
        {"process_name": "editor.exe", "scene": "项目甲", "total_seconds": 60},
    ]
    for category, scenes in data["scenes_by_category"].items():
        assert sum(scene["total_seconds"] for scene in scenes) == data["categories"][category]
    assert get_categories("2026-07-14")["data"]["scenes_by_category"] == {}
