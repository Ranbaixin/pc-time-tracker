# Persisted Tracker Heartbeat Implementation Plan

> **For agentic workers:** Execute inline with TDD; do not create Git commits without user authorization.

**Goal:** Prevent stale open activities from spanning service downtime and repair the confirmed July 22 anomaly.

**Architecture:** Schema v3 adds `sessions.last_poll_time`. Every successful poll persists its wall-clock timestamp. At startup, an open desktop/system row is closed at the persisted heartbeat and any remaining offline interval is recorded as `[System Sleep]` before foreground sampling resumes.

**Tech Stack:** Python 3.11+, SQLite, pytest.

## Global Constraints

- Preserve unrelated activity rows.
- Back up the real database before repair or migration.
- Use `[start, end)` intervals and never insert zero-length sleep rows.
- Keep `/api/v1` response contracts unchanged.

### Task 1: Schema v3 heartbeat

**Files:** `src/database.py`, `tests/test_database.py`

- [ ] Add a failing migration test for `sessions.last_poll_time` and schema version 3.
- [ ] Add idempotent v3 migration with a pre-migration online backup.
- [ ] Run the database tests.

### Task 2: Persist and recover polling state

**Files:** `src/tracker.py`, `tests/test_tracker.py`

- [ ] Replace the old restart test with a failing test that persists a heartbeat, closes the stale activity at that timestamp, and inserts sleep through restart time.
- [ ] Persist `last_poll_time` after each successful poll.
- [ ] Recover stale activity once before the first startup poll.
- [ ] Run tracker tests.

### Task 3: Repair and activate

**Files:** `data/tracker.db` runtime data only.

- [ ] Create and integrity-check a named online backup.
- [ ] Truncate activity `12358` to one poll interval and insert the offline interval as system sleep in one transaction.
- [ ] Restart the tracker so migration v3 and heartbeat recovery are active.
- [ ] Verify database integrity, corrected daily/timeline statistics, service health, Ruff, and the full pytest suite.
