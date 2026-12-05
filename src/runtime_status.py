"""Persistent, read-only diagnostics for the local service process."""

from __future__ import annotations

import json
import os
import re
import socket
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import psutil

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
RUNTIME_FILE = Path("data/runtime.json")


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(prefix="runtime-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def mark_runtime_running(
    path: Path,
    *,
    project_dir: Path,
    port: int,
    mode: str,
    pid: int | None = None,
    process_create_time: float | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    active_pid = pid if pid is not None else os.getpid()
    created = (
        process_create_time
        if process_create_time is not None
        else psutil.Process(active_pid).create_time()
    )
    payload = {
        "status": "running",
        "pid": active_pid,
        "process_create_time": created,
        "started_at": (now or datetime.now()).strftime(TIME_FORMAT),
        "stopped_at": None,
        "project_dir": str(project_dir.resolve()),
        "port": port,
        "mode": mode,
    }
    _write_json_atomic(path, payload)
    return payload


def mark_runtime_stopped(
    path: Path,
    *,
    now: datetime | None = None,
    reason: str = "graceful",
) -> dict[str, Any]:
    payload = read_runtime_state(path) or {}
    payload.update(
        {
            "status": "stopped",
            "stopped_at": (now or datetime.now()).strftime(TIME_FORMAT),
            "stop_reason": reason,
        }
    )
    _write_json_atomic(path, payload)
    return payload


def read_runtime_state(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def inspect_runtime_process(
    state: dict[str, Any] | None,
    *,
    process_factory: Callable[[int], Any] = psutil.Process,
) -> dict[str, Any]:
    result = dict(state or {})
    if not state:
        result.update(process_running=False, state_source="missing_runtime_file")
        return result
    if state.get("status") != "running":
        result.update(process_running=False, state_source="runtime_file")
        return result
    try:
        process = process_factory(int(state["pid"]))
        expected = float(state["process_create_time"])
        matches = abs(float(process.create_time()) - expected) < 1.0
    except (KeyError, TypeError, ValueError, OSError, psutil.Error, ProcessLookupError):
        matches = False
    result.update(
        process_running=matches,
        state_source="runtime_file" if matches else "stale_runtime_file",
    )
    return result


def _probe_port(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.25):
            return True
    except OSError:
        return False


def _database_snapshot(path: Path, now: datetime, stale_after: float) -> dict[str, Any]:
    result = {
        "schema_version": None,
        "current_session_id": None,
        "last_poll_time": None,
        "heartbeat_age_seconds": None,
        "heartbeat_stale": None,
    }
    if not path.exists():
        return result
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        try:
            version = connection.execute(
                "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
            ).fetchone()[0]
            session = connection.execute(
                "SELECT id,is_active,last_poll_time FROM sessions ORDER BY id DESC LIMIT 1"
            ).fetchone()
        finally:
            connection.close()
    except sqlite3.Error:
        return result
    result["schema_version"] = version
    if session:
        result["current_session_id"] = session["id"] if session["is_active"] else None
        result["last_poll_time"] = session["last_poll_time"]
        if session["last_poll_time"]:
            try:
                heartbeat = datetime.strptime(session["last_poll_time"], TIME_FORMAT)
            except (TypeError, ValueError):
                pass
            else:
                age = max(0, int((now - heartbeat).total_seconds()))
                result["heartbeat_age_seconds"] = age
                result["heartbeat_stale"] = bool(
                    session["is_active"] and age > stale_after
                )
    return result


def _latest_launcher_exit(log_path: Path) -> int | None:
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        match = re.search(r"\[EXIT\]\s+code=(-?\d+)", line)
        if match:
            return int(match.group(1))
    return None


def collect_offline_status(
    config: Any,
    base_dir: Path,
    *,
    now: datetime | None = None,
    process_factory: Callable[[int], Any] = psutil.Process,
    port_probe: Callable[[str, int], bool] = _probe_port,
    autostart_service: Any = None,
) -> dict[str, Any]:
    current = now or datetime.now()
    runtime = inspect_runtime_process(
        read_runtime_state(base_dir / RUNTIME_FILE), process_factory=process_factory
    )
    if autostart_service is None:
        from .autostart import get_autostart_service

        autostart_service = get_autostart_service()
    db_path = Path(config.database.path)
    if not db_path.is_absolute():
        db_path = base_dir / db_path
    stale_after = max(
        30.0,
        config.tracker.poll_interval_seconds
        * config.tracker.sleep_gap_threshold_multiplier
        * 2,
    )
    database = _database_snapshot(db_path, current, stale_after)
    return {
        "service_status": "running" if runtime["process_running"] else "stopped",
        "process_id": runtime.get("pid") if runtime["process_running"] else None,
        "recorded_process_id": runtime.get("pid"),
        "runtime_state_source": runtime["state_source"],
        "port_reachable": port_probe(config.server.host, config.server.port),
        "autostart_enabled": autostart_service.is_enabled(),
        "latest_launcher_exit_code": _latest_launcher_exit(
            base_dir / "logs" / "autostart.log"
        ),
        **database,
    }
