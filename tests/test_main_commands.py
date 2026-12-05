from argparse import Namespace
from types import SimpleNamespace

import pytest

from src import main
from src.config import AppConfig


def patch_runtime(monkeypatch):
    config = AppConfig()
    monkeypatch.setattr("src.config.load_config", lambda: config)
    monkeypatch.setattr("src.database.init_db", lambda path: None)
    monkeypatch.setattr("src.logging_setup.configure_logging", lambda *args, **kwargs: None)
    monkeypatch.setattr("src.runtime_status.mark_runtime_running", lambda *args, **kwargs: None)
    monkeypatch.setattr("src.runtime_status.mark_runtime_stopped", lambda *args, **kwargs: None)
    return config


def test_run_and_serve_commands_build_apps_without_starting_server(monkeypatch):
    config = patch_runtime(monkeypatch)
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kwargs: calls.append((app, kwargs)))

    main.cmd_run(Namespace())
    main.cmd_serve(Namespace())

    assert len(calls) == 2
    assert all(call[1]["port"] == config.server.port for call in calls)


def test_track_command_starts_and_stops_engine(monkeypatch):
    patch_runtime(monkeypatch)
    events = []
    monkeypatch.setattr(
        "src.runtime_status.mark_runtime_running",
        lambda *args, **kwargs: events.append(("runtime-start", kwargs["mode"])),
    )
    monkeypatch.setattr(
        "src.runtime_status.mark_runtime_stopped",
        lambda *args, **kwargs: events.append(("runtime-stop", kwargs["reason"])),
    )

    class FakeEngine:
        def __init__(self, config):
            events.append("init")

        def start(self):
            events.append("start")

        def stop(self):
            events.append("stop")

    monkeypatch.setattr("src.tracker.TrackerEngine", FakeEngine)
    monkeypatch.setattr(main.time, "sleep", lambda seconds: (_ for _ in ()).throw(KeyboardInterrupt))

    main.cmd_track(Namespace())

    assert events == [
        "init",
        "start",
        ("runtime-start", "track"),
        "stop",
        ("runtime-stop", "graceful"),
    ]


def test_config_backup_and_autostart_commands(monkeypatch, capsys):
    patch_runtime(monkeypatch)
    monkeypatch.setattr("src.backup.backup_database", lambda *args, **kwargs: "backup.db")
    monkeypatch.setattr("src.backup.list_backups", lambda: [
        {"name": "backup.db", "size_bytes": 1024, "created": "now"}
    ])
    service = SimpleNamespace(
        enable=lambda: "launcher.vbs",
        disable=lambda: None,
    )
    monkeypatch.setattr("src.autostart.get_autostart_service", lambda: service)

    main.cmd_config(Namespace())
    main.cmd_backup(Namespace())
    main.cmd_install(Namespace())
    main.cmd_uninstall(Namespace())

    output = capsys.readouterr().out
    assert '"tracker"' in output
    assert "backup.db" in output
    assert "8088" in output


def test_autostart_command_failure_returns_nonzero(monkeypatch):
    def fail():
        raise OSError("denied")

    monkeypatch.setattr(
        "src.autostart.get_autostart_service",
        lambda: SimpleNamespace(enable=fail, disable=fail),
    )
    with pytest.raises(SystemExit) as install_error:
        main.cmd_install(Namespace())
    with pytest.raises(SystemExit) as uninstall_error:
        main.cmd_uninstall(Namespace())
    assert install_error.value.code == 1
    assert uninstall_error.value.code == 1


def test_status_command_prints_offline_diagnostics(monkeypatch, capsys):
    monkeypatch.setattr(
        "src.runtime_status.collect_offline_status",
        lambda config, base_dir: {
            "service_status": "stopped",
            "process_id": 123,
            "port_reachable": False,
            "autostart_enabled": True,
            "last_poll_time": "2026-09-21 11:18:33",
            "heartbeat_stale": True,
            "schema_version": 6,
            "latest_launcher_exit_code": 9,
        },
    )
    monkeypatch.setattr("src.config.load_config", AppConfig)

    main.cmd_status(Namespace())

    output = capsys.readouterr().out
    assert "stopped" in output
    assert "2026-09-21 11:18:33" in output
    assert "exit code: 9" in output


def test_serve_records_runtime_state_around_server(monkeypatch):
    patch_runtime(monkeypatch)
    events = []
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: events.append("serve"))
    monkeypatch.setattr(
        "src.runtime_status.mark_runtime_running",
        lambda *args, **kwargs: events.append(("running", kwargs["mode"])),
    )
    monkeypatch.setattr(
        "src.runtime_status.mark_runtime_stopped",
        lambda *args, **kwargs: events.append(("stopped", kwargs["reason"])),
    )

    main.cmd_serve(Namespace())

    assert events == [("running", "serve"), "serve", ("stopped", "graceful")]


def test_cli_version_uses_single_version_source(monkeypatch, capsys):
    monkeypatch.setattr(main.sys, "argv", ["pc-time-tracker", "--version"])

    with pytest.raises(SystemExit) as result:
        main.main()

    assert result.value.code == 0
    assert capsys.readouterr().out.strip() == "PC Time Tracker 1.1.0"
