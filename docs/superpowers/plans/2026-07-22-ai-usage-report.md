# AI Usage Report Implementation Plan

> **For agentic workers:** Execute inline with TDD; do not create Git commits without user authorization.

**Goal:** Replace the dashboard keyword cloud with privacy-balanced DeepSeek-generated usage reports for today, 7 days, 30 days, and all history.

**Architecture:** A local report service builds bounded normalized aggregates, sanitizes and merges activity titles, computes comparison trends, and hashes the payload. A small HTTPX client calls DeepSeek's OpenAI-compatible endpoint only on explicit generation; SQLite stores report text and metadata, not request titles.

**Tech Stack:** Python 3.11+, FastAPI, SQLite, HTTPX, vanilla HTML/JavaScript, pytest.

## Global Constraints

- Read `DEEPSEEK_API_KEY`; default base URL `https://api.deepseek.com` and model `deepseek-v4-flash`.
- Never log, persist, or return the API key.
- Keep `/api/v1/stats/keywords` compatible.
- Never call the external API during dashboard load or automated tests.
- Use normalized intervals for every duration.

### Task 1: Privacy-safe payload builder

**Files:** Create `src/ai_reports.py`; create `tests/test_ai_reports.py`.

- [ ] Test and implement title sanitization for paths, URLs, emails, IPs, browser suffixes, shell titles, short activity, deduplication, limits and 80-character truncation.
- [ ] Test and implement the four report ranges and comparison periods.
- [ ] Test and implement bounded aggregate payloads, trend deltas and stable SHA-256 hashes.

### Task 2: DeepSeek client and cache migration

**Files:** Modify `src/database.py`; create `src/deepseek_client.py`; extend `tests/test_database.py`; create `tests/test_deepseek_client.py`.

- [ ] Add schema v4 `ai_reports` table and migration backup behavior.
- [ ] Test missing key, successful request, authentication, timeout, malformed response and safe errors with HTTPX mock transport.
- [ ] Send `deepseek-v4-flash` in non-thinking mode with bounded output.

### Task 3: AI report API

**Files:** Create `src/routes/ai_reports.py`; modify `src/api.py`, `src/main.py`; create `tests/test_ai_report_routes.py`.

- [ ] Add status, preview, cached-report and explicit generate endpoints.
- [ ] Test cache hits, changed payload hashes, valid ranges, absence of secrets and upstream error mapping.
- [ ] Register the router in full and serve-only applications.

### Task 4: Dashboard report card

**Files:** Modify `static/dashboard.html`; extend `tests/test_api_app.py`.

- [ ] Replace keyword markup with report range selector, preview, generate control, status and Markdown-safe report rendering.
- [ ] Load cached reports only; ensure initialization never generates externally.
- [ ] Verify all four ranges and missing-key/error states are represented.

### Task 5: Verification

- [ ] Run targeted tests after every task.
- [ ] Run `python -m ruff check src mcp_server tests`.
- [ ] Run `python -m pytest -q`.
- [ ] Restart the local service to apply schema v4 and verify status, preview, cache endpoint and dashboard without generating a billed report.

### Task 6: Report detail levels

**Files:** Modify `src/deepseek_client.py`, `src/database.py`, `src/routes/ai_reports.py`, `static/dashboard.html`; modify related tests.

- [ ] Add failing tests for concise, standard and detailed prompt instructions and 600/1200/2400 token limits.
- [ ] Add schema v5 `detail_level`, backfill existing reports as `standard`, and rebuild the unique cache index with detail level.
- [ ] Include `detail` in generation and cache lookup APIs, defaulting to `standard`.
- [ ] Add the three-option dashboard selector and reload the matching cache when it changes.
- [ ] Verify migration, API compatibility, dashboard behavior, Ruff and full pytest.
