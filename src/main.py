"""CLI entry point — command dispatch via argparse."""

import argparse
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

PROJECT_DIR = Path(__file__).resolve().parent.parent


def cmd_run(args):
    """Start both tracker and API server (primary mode)."""
    import uvicorn
    from .config import load_config
    from .api import create_app

    config = load_config()

    # Create the app (this also starts the tracker via lifespan)
    app = create_app()

    print("\n  PC Time Tracker starting...")
    print(f"  Dashboard: http://{config.server.host}:{config.server.port}")
    print(f"  API Docs:  http://{config.server.host}:{config.server.port}/docs")
    print(f"  Tracking mode: {config.tracker.tracking_mode}")
    print("  Press Ctrl+C to stop\n")

    uvicorn.run(
        app,
        host=config.server.host,
        port=config.server.port,
        log_level=config.logging.level.lower(),
    )


def cmd_track(args):
    """Start tracker only (no API server)."""
    from .config import load_config
    from .database import init_db
    from .tracker import TrackerEngine
    from .logging_setup import configure_logging
    from .runtime_status import RUNTIME_FILE, mark_runtime_running, mark_runtime_stopped

    config = load_config()
    configure_logging(config, base_dir=PROJECT_DIR)
    init_db(str(PROJECT_DIR / config.database.path))

    tracker = TrackerEngine(config)
    tracker.start()
    runtime_path = PROJECT_DIR / RUNTIME_FILE
    mark_runtime_running(
        runtime_path,
        project_dir=PROJECT_DIR,
        port=config.server.port,
        mode="track",
    )

    print(f"\n  Tracker running (mode: {config.tracker.tracking_mode})")
    print(f"  Poll interval: {config.tracker.poll_interval_seconds}s")
    print("  Press Ctrl+C to stop\n")

    reason = "graceful"
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n  Stopping tracker...")
    except BaseException:
        reason = "error"
        raise
    finally:
        tracker.stop()
        mark_runtime_stopped(runtime_path, reason=reason)
    print("  Done.")


def cmd_serve(args):
    """Start API server only (no tracker)."""
    import uvicorn
    from .config import load_config
    from .database import init_db
    from .logging_setup import configure_logging
    from .runtime_status import RUNTIME_FILE, mark_runtime_running, mark_runtime_stopped
    from .version import __version__

    config = load_config()
    configure_logging(config, base_dir=PROJECT_DIR)
    init_db(str(PROJECT_DIR / config.database.path))

    # Create a minimal app without tracker lifespan
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from .routes import sessions, activity, stats, agent, config_routes, system, browser_activity, classifications, ai_reports
    from .dashboard import dashboard_router

    app = FastAPI(
        title="PC Time Tracker (serve-only)",
        version=__version__,
        docs_url="/docs" if config.server.enable_swagger else None,
    )
    app.add_middleware(CORSMiddleware, allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?$",
                       allow_credentials=True, allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type"])
    app.include_router(sessions.router, prefix="/api/v1")
    app.include_router(activity.router, prefix="/api/v1")
    app.include_router(stats.router, prefix="/api/v1")
    app.include_router(agent.router, prefix="/api/v1")
    app.include_router(config_routes.router, prefix="/api/v1")
    app.include_router(system.router, prefix="/api/v1")
    app.include_router(system.autostart_router, prefix="/api/v1")
    app.include_router(system.backup_router, prefix="/api/v1")
    app.include_router(browser_activity.router, prefix="/api/v1")
    app.include_router(classifications.router, prefix="/api/v1")
    app.include_router(ai_reports.router, prefix="/api/v1")
    app.include_router(system.browser_router, prefix="/api/v1")

    if config.server.enable_dashboard:
        app.include_router(dashboard_router)

    print("\n  API server only (no tracking)")
    print(f"  Dashboard: http://{config.server.host}:{config.server.port}")
    print(f"  API Docs:  http://{config.server.host}:{config.server.port}/docs")
    print("  Press Ctrl+C to stop\n")

    runtime_path = PROJECT_DIR / RUNTIME_FILE
    mark_runtime_running(
        runtime_path,
        project_dir=PROJECT_DIR,
        port=config.server.port,
        mode="serve",
    )
    reason = "graceful"
    try:
        uvicorn.run(app, host=config.server.host, port=config.server.port,
                    log_level=config.logging.level.lower())
    except BaseException:
        reason = "error"
        raise
    finally:
        mark_runtime_stopped(runtime_path, reason=reason)


def cmd_stats(args):
    """Print quick terminal stats."""
    from .config import load_config
    from .database import init_db, get_db

    config = load_config()
    init_db(str(PROJECT_DIR / config.database.path))
    today = datetime.now().strftime("%Y-%m-%d")
    from .routes.stats import get_summary
    from .durations import format_duration

    summary = get_summary(today)["data"]
    total = summary["total_seconds"]
    idle = summary["idle_seconds"]
    top = summary["top_processes"]
    db = get_db()

    with db.connect() as conn:
        # Recent sessions
        sessions = conn.execute(
            "SELECT * FROM sessions ORDER BY id DESC LIMIT 5"
        ).fetchall()

    print(f"\n  === PC Time Tracker — {today} ===\n")
    print(f"  已记录活跃时间: {format_duration(total)}")
    print(f"  已记录空闲时间: {format_duration(idle)}")

    print("\n  Top 应用:")
    for i, app in enumerate(top, 1):
        duration = format_duration(app["total_seconds"])
        print(f"    {i}. {app['process_name']:<20s} {duration} "
              f"({app['percentage']}%)  — {app['window_count']} 条活动")

    print("\n  最近会话:")
    for s in sessions:
        sd = dict(s)
        print(f"    #{sd['id']}: {sd['start_time']} -> {sd.get('end_time') or '进行中'}")

    print()


def cmd_config(args):
    """Show current configuration."""
    import json
    from .config import load_config

    config = load_config()
    print(json.dumps(config.model_dump(), indent=2, ensure_ascii=False))


def cmd_status(args):
    """Print service diagnostics without changing runtime or database state."""
    from .config import load_config
    from .runtime_status import collect_offline_status

    status = collect_offline_status(load_config(), PROJECT_DIR)
    print("\n  === PC Time Tracker status ===")
    print(f"  service: {status['service_status']}")
    print(f"  process id: {status['process_id'] or '-'}")
    print(f"  port reachable: {status['port_reachable']}")
    print(f"  autostart: {status['autostart_enabled']}")
    print(f"  last heartbeat: {status['last_poll_time'] or '-'}")
    print(f"  heartbeat stale: {status['heartbeat_stale']}")
    print(f"  schema version: {status['schema_version'] or '-'}")
    print(f"  last launcher exit code: {status['latest_launcher_exit_code']}")


def cmd_backup(args):
    """Manually backup the database."""
    from .config import load_config
    from .backup import backup_database, list_backups

    config = load_config()
    path = backup_database(config.database.path, keep=config.logging.backup_count)
    if path:
        print(f"Backup created: {path}")
        print("\nAll backups:")
        for b in list_backups():
            size_kb = b['size_bytes'] / 1024
            print(f"  {b['name']}  ({size_kb:.1f} KB)  {b['created']}")
    else:
        print("Backup failed — database not found.")


def cmd_install(args):
    """Register per-user auto-start through the shared service."""
    from .autostart import get_autostart_service

    try:
        launcher = get_autostart_service().enable()
        print("  已成功注册开机自启")
        print(f"  启动器: {launcher}")
        print("  仪表盘地址: http://127.0.0.1:8088")
    except Exception as exc:
        print(f"  注册失败: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def cmd_uninstall(args):
    """Remove Windows Task Scheduler task."""
    from .autostart import get_autostart_service

    try:
        get_autostart_service().disable()
        print("  已移除开机自启")
    except Exception as exc:
        print(f"  移除失败: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def main():
    # Ensure CWD is project root so relative paths (db, logs) resolve correctly.
    # Critical for autostart via registry, where CWD is not the project dir.
    import os as _os
    _os.chdir(str(PROJECT_DIR))

    parser = argparse.ArgumentParser(
        description="PC Time Tracker — Windows 电脑使用时间追踪",
        prog="python -m src.main",
    )
    from .version import __version__

    parser.add_argument(
        "--version",
        action="version",
        version=f"PC Time Tracker {__version__}",
    )
    sub = parser.add_subparsers(dest="command", help="命令")

    sub.add_parser("run", help="启动追踪 + API（主模式）")

    sub.add_parser("track", help="仅追踪（无 API）")

    sub.add_parser("serve", help="仅 API 服务（无追踪）")

    sub.add_parser("stats", help="终端快速统计")

    sub.add_parser("config", help="查看当前配置")

    sub.add_parser("status", help="离线检查服务、自启动和数据库心跳")

    sub.add_parser("backup", help="手动备份数据库")

    sub.add_parser("install", help="注册开机自启")

    sub.add_parser("uninstall", help="移除开机自启")

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return

    # Dispatch
    commands = {
        "run": cmd_run,
        "track": cmd_track,
        "serve": cmd_serve,
        "stats": cmd_stats,
        "config": cmd_config,
        "status": cmd_status,
        "backup": cmd_backup,
        "install": cmd_install,
        "uninstall": cmd_uninstall,
    }

    commands[args.command](args)


if __name__ == "__main__":
    main()
