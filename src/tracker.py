"""Core tracking engine — poll loop, session management, activity recording."""

import atexit
import logging
from contextlib import nullcontext
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from .config import AppConfig
from .database import get_db
from .collection import CollectionRecorder, settle_open_activities
from . import windows_api as win

logger = logging.getLogger(__name__)

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


class SystemClock:
    def now(self) -> datetime:
        return datetime.now()

    def monotonic(self) -> float:
        return time.monotonic()


class TrackerState:
    """Thread-safe tracker status, readable by the API layer."""

    def __init__(self):
        self._lock = threading.Lock()
        self.running = False
        self.current_session_id: Optional[int] = None
        self.current_window_title: Optional[str] = None
        self.current_process_name: Optional[str] = None
        self.current_activity_since: Optional[str] = None
        self.is_idle = False
        self.last_poll_time: Optional[str] = None
        self.total_polls: int = 0
        self.start_time: Optional[str] = None

    def update(self, **kwargs):
        with self._lock:
            for k, v in kwargs.items():
                if hasattr(self, k):
                    setattr(self, k, v)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "running": self.running,
                "current_session_id": self.current_session_id,
                "current_window_title": self.current_window_title,
                "current_process_name": self.current_process_name,
                "current_activity_since": self.current_activity_since,
                "is_idle": self.is_idle,
                "last_poll_time": self.last_poll_time,
                "total_polls": self.total_polls,
                "start_time": self.start_time,
            }


class SessionManager:
    """Manages session (boot/login) lifecycle in the database."""

    def __init__(self, config: AppConfig):
        self.config = config

    def get_active_session(self) -> Optional[dict]:
        db = get_db()
        with db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE is_active = 1 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            return dict(row) if row else None

    def ensure_session(self) -> dict:
        """Get or create an active session. Handles crash recovery."""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        boot_time = win.get_boot_time()

        active = self.get_active_session()

        if active:
            # Check if this is the same boot — if boot_time differs, system rebooted
            if active.get("boot_time") == boot_time:
                logger.info(f"Reusing active session id={active['id']}")
                return active
            else:
                # System was rebooted while tracker wasn't running — close stale session
                logger.info("Boot time mismatch — closing stale session")
                self.close_session(active["id"], reason="system_reboot")

        # Create new session
        db = get_db()
        with db.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO sessions (start_time, is_active, boot_time) VALUES (?, 1, ?)",
                (now, boot_time),
            )
            session_id = cursor.lastrowid
        logger.info(f"Created new session id={session_id}, boot_time={boot_time}")

        return {
            "id": session_id,
            "start_time": now,
            "is_active": True,
            "boot_time": boot_time,
        }

    def close_session(self, session_id: int, reason: str = "shutdown"):
        """Close a session and its activities using persisted sampling evidence."""
        with get_db().connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            end_time = settle_open_activities(conn, session_id, datetime.now()).strftime(TIME_FORMAT)
            conn.execute(
                "UPDATE sessions SET end_time = ?, is_active = 0 WHERE id = ?",
                (end_time, session_id),
            )
        logger.info(f"Closed session id={session_id} reason={reason}")


class ActivityRecorder:
    """Records window activity entries."""

    def __init__(self, config: AppConfig):
        self.config = config
        self._current_activity_id: Optional[int] = None

    def start_at(
        self, session_id: int, process_name: str, window_title: str,
        process_path: Optional[str], tracking_mode: str, started_at: datetime,
        source: str = "desktop", *, connection=None,
    ) -> int:
        """Insert a new activity row. Closes any lingering open activity first."""
        now = started_at.strftime(TIME_FORMAT)

        # Classify
        from .classifier import get_classifier
        clf = get_classifier()
        info = clf.classify(process_name, window_title, process_path or "", source)

        with (nullcontext(connection) if connection is not None else get_db().connect()) as conn:
            if connection is None:
                conn.execute("BEGIN IMMEDIATE")
            self.close_at(started_at, connection=conn)
            if source in {"desktop", "system"}:
                settle_open_activities(conn, session_id, started_at)
            cursor = conn.execute(
                """INSERT INTO window_activity
                   (session_id, window_title, process_name, process_path,
                    start_time, tracking_mode, interaction_count,
                    category, sub_category, site_name, project_name,
                    file_type, content_type, keywords, source,
                    mem_peak_mb, is_fullscreen, battery_pct, power_plugged)
                   VALUES (?, ?, ?, ?, ?, ?, 0,
                           ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, -1, 0)""",
                (session_id, window_title, process_name, process_path, now, tracking_mode,
                 info["category"], info["sub_category"], info["site_name"],
                 info["project_name"], info["file_type"], info["content_type"],
                 info["keywords"], source),
            )
            self._current_activity_id = cursor.lastrowid
        return self._current_activity_id

    def close_at(self, ended_at: datetime, *, connection=None) -> Optional[dict]:
        """Close the current open activity. Returns the closed row or None.
        Also verifies the activity exists and is still open to prevent duplicate closes."""
        if self._current_activity_id is None:
            return None

        now = ended_at.strftime(TIME_FORMAT)
        with (nullcontext(connection) if connection is not None else get_db().connect()) as conn:
            # Verify row still exists and is open
            existing = conn.execute(
                "SELECT id, start_time, end_time FROM window_activity WHERE id = ?",
                (self._current_activity_id,)
            ).fetchone()
            if not existing or existing["end_time"] is not None:
                # Already closed or missing — don't double-close
                self._current_activity_id = None
                return None

            start_dt = datetime.strptime(existing["start_time"], TIME_FORMAT)
            if ended_at < start_dt:
                now = existing["start_time"]

            conn.execute(
                """UPDATE window_activity
                   SET end_time = ?,
                       duration_seconds = CAST(
                           (strftime('%s', ?) - strftime('%s', start_time)) AS INTEGER
                       )
                   WHERE id = ? AND end_time IS NULL""",
                (now, now, self._current_activity_id),
            )
            row = conn.execute(
                "SELECT * FROM window_activity WHERE id = ?", (self._current_activity_id,)
            ).fetchone()

        self._current_activity_id = None
        return dict(row) if row else None

    def start_activity(
        self, session_id: int, process_name: str, window_title: str,
        process_path: Optional[str], tracking_mode: str,
    ) -> int:
        return self.start_at(
            session_id, process_name, window_title, process_path, tracking_mode, datetime.now()
        )

    def close_activity(self) -> Optional[dict]:
        return self.close_at(datetime.now())

    def update_title(self, window_title: str):
        """Update the window title of the current activity without resetting timer."""
        if self._current_activity_id is None:
            return
        db = get_db()
        with db.connect() as conn:
            conn.execute(
                "UPDATE window_activity SET window_title = ? WHERE id = ? AND end_time IS NULL",
                (window_title, self._current_activity_id),
            )

    def increment_interaction(self, *, connection=None):
        """Increment the interaction count for the current activity."""
        if self._current_activity_id is None:
            return
        with (nullcontext(connection) if connection is not None else get_db().connect()) as conn:
            conn.execute(
                "UPDATE window_activity SET interaction_count = interaction_count + 1 "
                "WHERE id = ? AND end_time IS NULL",
                (self._current_activity_id,),
            )

    @property
    def current_activity_id(self) -> Optional[int]:
        return self._current_activity_id


class TrackerEngine:
    """Main tracking engine — runs a polling loop in a background thread."""

    def __init__(self, config: AppConfig, *, clock=None, windows=None):
        self.config = config
        self._config_lock = threading.RLock()
        self.clock = clock or SystemClock()
        self.collection = CollectionRecorder(self.clock)
        self.windows = windows or win
        self.state = TrackerState()
        self.session_mgr = SessionManager(config)
        self.activity_recorder = ActivityRecorder(config)
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._reload_event = threading.Event()

        # Tracking state
        self._previous_process: Optional[str] = None
        self._previous_title: Optional[str] = None
        self._last_poll_monotonic: Optional[float] = None
        self._last_poll_wall_time: Optional[datetime] = None
        self._sampling_interrupted = False
        self._segment_start: datetime | None = None

    def start(self):
        """Start the tracker in a background thread."""
        if self._thread and self._thread.is_alive():
            logger.warning("Tracker already running")
            return

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="tracker")
        self._thread.start()
        logger.info("Tracker started")

    def stop(self):
        """Signal the tracker to stop and wait for the thread."""
        if not self._thread or not self._thread.is_alive():
            return
        logger.info("Stopping tracker...")
        self._stop_event.set()
        self._thread.join(timeout=10.0)
        self.state.update(running=False)
        logger.info("Tracker stopped")

    def signal_reload(self):
        """Signal the tracker to reload config on the next poll cycle."""
        self._reload_event.set()

    def reload_config(self, config: AppConfig):
        with self._config_lock:
            self.config = config
            self.session_mgr.config = config
            self.activity_recorder.config = config
        self.signal_reload()

    def _run(self):
        """Main polling loop (runs in background thread)."""
        self.state.update(running=True, start_time=self.clock.now().strftime(TIME_FORMAT))

        # Register cleanup on exit
        atexit.register(self._cleanup)

        # Ensure we have an active session
        session = self.session_mgr.ensure_session()
        self.state.update(current_session_id=session["id"])
        self._recover_stale_activity(session["id"])

        logger.info(f"Tracker loop started. Mode={self.config.tracker.tracking_mode}")

        while not self._stop_event.is_set():
            try:
                t0 = time.time()

                # Handle config reload
                if self._reload_event.is_set():
                    self._reload_event.clear()
                    logger.info("Config reload signaled")

                # 1. Sleep detection
                # 1. Check for active session
                session = self.session_mgr.get_active_session()
                if session is None:
                    session = self.session_mgr.ensure_session()
                self.state.update(current_session_id=session["id"])
                slept = self._detect_sleep(session["id"])
                if slept:
                    session = self.session_mgr.get_active_session() or self.session_mgr.ensure_session()
                self._poll_once(session["id"])
                tracker_cfg = self.config.tracker
                self._sleep_until_next_poll(t0, tracker_cfg.poll_interval_seconds)

            except Exception:
                logger.exception("Error in tracker loop — continuing")
                self.collection.interrupt()
                self._sampling_interrupted = True
                self._stop_event.wait(0.1)

        # Clean shutdown
        self._shutdown()

    def _poll_once(self, session_id: int):
        now = self.clock.now()
        cfg = self.config.tracker
        idle_ticks = self.windows.get_last_input_ticks()
        segment_start = self._segment_start or now
        title = process = path = None
        started_at = now

        if cfg.idle_detection_enabled and idle_ticks > cfg.idle_threshold_seconds * 1000:
            observation = "idle"
            process, title = "[System Idle]", "User idle"
            started_at = max(segment_start, now - timedelta(milliseconds=idle_ticks))
        else:
            hwnd = self.windows.get_foreground_window()
            title = self.windows.get_window_text(hwnd) or ""
            if not title.strip() and cfg.ignore_windows_with_empty_title:
                observation = "filtered"
                title = None
            else:
                observation = "active"
                title = title if title.strip() else "[No Title]"
                pid = self.windows.get_window_process_id(hwnd)
                process = self.windows.get_process_name(pid)

        changed = (process, title) != (self._previous_process, self._previous_title)
        if changed and observation == "active":
            path = self.windows.get_process_path(pid)

        recorder = self.activity_recorder
        previous_activity = recorder.current_activity_id

        def write_activity(conn):
            if changed and observation == "filtered":
                recorder.close_at(now, connection=conn)
            elif changed:
                recorder.start_at(
                    session_id, process, title, path, cfg.tracking_mode, started_at,
                    source="system" if observation == "idle" else "desktop", connection=conn,
                )
            elif observation == "active" and cfg.tracking_mode == "interactive" and (
                idle_ticks < cfg.poll_interval_seconds * 1000
            ):
                recorder.increment_interaction(connection=conn)

        try:
            self.collection.record(
                now, session_id, observation,
                cfg.poll_interval_seconds * cfg.sleep_gap_threshold_multiplier,
                write_activity=write_activity,
            )
        except Exception:
            recorder._current_activity_id = previous_activity
            raise

        self._previous_process, self._previous_title = process, title
        self._segment_start = segment_start
        self._last_poll_wall_time = now
        self._last_poll_monotonic = self.collection.last_monotonic
        self._sampling_interrupted = False
        snapshot = self.state.snapshot()
        self.state.update(
            is_idle=observation == "idle",
            current_window_title=title if observation == "active" else None,
            current_process_name=process if observation == "active" else None,
            current_activity_since=(
                (now.strftime(TIME_FORMAT) if changed else snapshot["current_activity_since"])
                if observation == "active" else None
            ),
            last_poll_time=now.strftime(TIME_FORMAT),
            total_polls=snapshot["total_polls"] + 1,
        )

    def _recover_stale_activity(self, session_id: int) -> None:
        """Close orphaned rows. The following gap has no sampling evidence."""
        with get_db().connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            settle_open_activities(conn, session_id, self.clock.now())

    def _detect_sleep(self, session_id: int | None = None) -> bool:
        """Break continuity on a clock discontinuity, failed poll or long gap."""
        if self._last_poll_monotonic is None or self._last_poll_wall_time is None:
            return False
        now = self.clock.now()
        monotonic_gap = self.clock.monotonic() - self._last_poll_monotonic
        wall_gap = (now - self._last_poll_wall_time).total_seconds()
        threshold = (
            self.config.tracker.poll_interval_seconds
            * self.config.tracker.sleep_gap_threshold_multiplier
        )
        previous_session = self.collection.last_session
        if (
            not self._sampling_interrupted
            and threshold == self.collection.last_tolerance
            and (session_id is None or session_id == previous_session)
            and 0 <= monotonic_gap <= threshold
            and 0 <= wall_gap <= threshold
        ):
            return False

        if previous_session is not None:
            with get_db().connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                settle_open_activities(conn, previous_session, max(now, self._last_poll_wall_time))
        self.collection.interrupt()
        self._previous_process = None
        self._previous_title = None
        self._segment_start = None
        self._last_poll_monotonic = None
        self._last_poll_wall_time = None
        return True

    def _sleep_until_next_poll(self, t0: float, interval: float):
        """Sleep for the remaining time in this poll cycle."""
        elapsed = time.time() - t0
        sleep_time = max(0.1, interval - elapsed)
        # Use small sleeps so we can respond to stop signals quickly
        while sleep_time > 0 and not self._stop_event.is_set():
            time.sleep(min(0.5, sleep_time))
            sleep_time -= 0.5
            if self._reload_event.is_set():
                break

    def _shutdown(self):
        """Clean shutdown: close activity, session, and backup database."""
        try:
            self.collection.interrupt()
            session = self.session_mgr.get_active_session()
            if session:
                self.session_mgr.close_session(session["id"], reason="tracker_shutdown")
            # Auto-backup on clean shutdown
            try:
                from .backup import backup_database
                backup_database(
                    get_db().db_path, keep=self.config.logging.backup_count
                )
            except Exception:
                pass
        except Exception:
            logger.exception("Error during tracker shutdown")

    def _cleanup(self):
        """atexit handler — ensures clean shutdown on unexpected exit."""
        self._shutdown()
        self.state.update(running=False)
