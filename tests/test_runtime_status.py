import json
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from src.config import AppConfig
from src.database import Database
from src.runtime_status import (
    collect_offline_status,
    inspect_runtime_process,
    mark_runtime_running,
    mark_runtime_stopped,
)


class FakeProcess:
    def __init__(self, pid: int, created: float):
        self.pid = pid
        self._created = created

    def create_time(self) -> float:
        return self._created


def test_runtime_file_distinguishes_live_stale_and_stopped_process(tmp_path: Path):
    path = tmp_path / "data" / "runtime.json"
    started = datetime(2026, 9, 21, 10, 30)

    state = mark_runtime_running(
        path,
        project_dir=tmp_path,
        port=8088,
        mode="run",
        pid=123,
        process_create_time=1000.25,
        now=started,
    )

    assert json.loads(path.read_text(encoding="utf-8"))["pid"] == 123
    assert inspect_runtime_process(
        state, process_factory=lambda pid: FakeProcess(pid, 1000.25)
    )["process_running"] is True
    stale = inspect_runtime_process(
        state, process_factory=lambda pid: FakeProcess(pid, 2000.0)
    )
    assert stale["process_running"] is False
    assert stale["state_source"] == "stale_runtime_file"

    stopped = mark_runtime_stopped(path, now=started + timedelta(minutes=5))
    assert stopped["status"] == "stopped"
    assert stopped["stopped_at"] == "2026-09-21 10:35:00"


def test_collect_offline_status_reports_stale_heartbeat_and_launcher_exit(tmp_path: Path):
    config = AppConfig()
    config.database.path = "data/tracker.db"
    config.logging.file = "logs/tracker.log"
    db_path = tmp_path / config.database.path
    db = Database(str(db_path))
    db.init_schema()
    with db.connect() as conn:
        conn.execute(
            """INSERT INTO sessions(start_time,is_active,last_poll_time)
               VALUES ('2026-09-21 10:30:00',1,'2026-09-21 10:31:00')"""
        )
    log_path = tmp_path / "logs" / "autostart.log"
    log_path.parent.mkdir(parents=True)
    log_path.write_text("2026-09-21 11:18:33 [EXIT] code=9\n", encoding="utf-8")
    mark_runtime_running(
        tmp_path / "data" / "runtime.json",
        project_dir=tmp_path,
        port=8088,
        mode="run",
        pid=123,
        process_create_time=1000,
        now=datetime(2026, 9, 21, 10, 30),
    )

    result = collect_offline_status(
        config,
        tmp_path,
        now=datetime(2026, 9, 21, 12, 0),
        process_factory=lambda pid: (_ for _ in ()).throw(ProcessLookupError()),
        port_probe=lambda host, port: False,
        autostart_service=SimpleNamespace(is_enabled=lambda: True),
    )

    assert result["service_status"] == "stopped"
    assert result["process_id"] is None
    assert result["recorded_process_id"] == 123
    assert result["runtime_state_source"] == "stale_runtime_file"
    assert result["port_reachable"] is False
    assert result["autostart_enabled"] is True
    assert result["schema_version"] == 9
    assert result["last_poll_time"] == "2026-09-21 10:31:00"
    assert result["heartbeat_stale"] is True
    assert result["latest_launcher_exit_code"] == 9


def test_collect_offline_status_tolerates_malformed_heartbeat(tmp_path: Path):
    config = AppConfig()
    config.database.path = "data/tracker.db"
    db = Database(str(tmp_path / config.database.path))
    db.init_schema()
    with db.connect() as conn:
        conn.execute(
            """INSERT INTO sessions(start_time,is_active,last_poll_time)
               VALUES ('2026-09-21 10:30:00',1,'not-a-timestamp')"""
        )

    result = collect_offline_status(
        config,
        tmp_path,
        now=datetime(2026, 9, 21, 12, 0),
        process_factory=lambda pid: (_ for _ in ()).throw(ProcessLookupError()),
        port_probe=lambda host, port: False,
        autostart_service=SimpleNamespace(is_enabled=lambda: False),
    )

    assert result["last_poll_time"] == "not-a-timestamp"
    assert result["heartbeat_age_seconds"] is None
    assert result["heartbeat_stale"] is None


def test_offline_status_reads_database_under_hash_directory(tmp_path: Path):
    base = tmp_path / "#workspace" / "pc-time-tracker"
    config = AppConfig()
    db = Database(str(base / config.database.path))
    db.init_schema()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO sessions(start_time,is_active,last_poll_time) "
            "VALUES ('2026-10-23 14:30:00',1,'2026-10-23 14:30:05')"
        )
    result = collect_offline_status(
        config, base,
        now=datetime(2026, 10, 23, 14, 30, 10),
        port_probe=lambda host, port: False,
        autostart_service=SimpleNamespace(is_enabled=lambda: False),
    )
    assert result["schema_version"] == 9
    assert result["last_poll_time"] == "2026-10-23 14:30:05"
    assert result["heartbeat_stale"] is False
