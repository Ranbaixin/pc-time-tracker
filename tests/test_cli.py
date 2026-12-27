from argparse import Namespace
from datetime import datetime

from src import main
from src.database import get_db, init_db


def test_cli_stats_uses_normalized_totals(tmp_path, monkeypatch, capsys):
    class TestDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 7, 13, 12, tzinfo=tz)

    monkeypatch.setattr(main, "datetime", TestDateTime)
    monkeypatch.setattr("src.statistics.datetime", TestDateTime)
    init_db(str(tmp_path / "tracker.db"))
    with get_db().connect() as conn:
        sid = conn.execute(
            "INSERT INTO sessions(start_time, is_active) VALUES ('2026-07-13 09:00:00', 0)"
        ).lastrowid
        today = main.datetime.now().strftime("%Y-%m-%d")
        conn.execute(
            """INSERT INTO window_activity(session_id, process_name, start_time, end_time,
               duration_seconds, source) VALUES (?, 'Code.exe', ?, ?, 600, 'desktop')""",
            (sid, f"{today} 10:00:00", f"{today} 10:10:00"),
        )
        conn.execute(
            """INSERT INTO window_activity(session_id, process_name, start_time, end_time,
               duration_seconds, source) VALUES (?, '[System Sleep]', ?, ?, 300, 'system')""",
            (sid, f"{today} 10:05:00", f"{today} 10:10:00"),
        )

    # Avoid cmd_stats reinitializing the global database from the real config.
    monkeypatch.setattr("src.database.init_db", lambda path: get_db())
    main.cmd_stats(Namespace())

    output = capsys.readouterr().out
    assert "Code.exe" in output
    assert "已记录活跃时间: 0小时5分钟0秒" in output
