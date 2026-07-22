from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.database import init_db
from src.routes import ai_reports


def make_client(tmp_path: Path) -> TestClient:
    init_db(str(tmp_path / "tracker.db"))
    app = FastAPI()
    app.include_router(ai_reports.router, prefix="/api/v1")
    return TestClient(app)


def payload(hash_value="hash-1"):
    return {
        "range": "today",
        "range_start": "2026-07-22 00:00:00",
        "range_end": "2026-07-22 12:00:00",
        "current": {"active_seconds": 60},
        "comparison": None,
        "changes": {},
        "major_activities": [],
        "payload_hash": hash_value,
    }


def test_status_never_exposes_key(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "secret-value")
    result = make_client(tmp_path).get("/api/v1/ai-report/status").json()

    assert result["data"]["available"] is True
    assert "secret-value" not in str(result)
    assert result["data"]["cached_ranges"]["today"] is None
    assert result["data"]["cached_ranges_by_detail"]["today"] == {
        "concise": None,
        "detailed": None,
        "standard": None,
    }


def test_preview_returns_exact_outbound_payload(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_reports, "build_report_payload", lambda value: payload())

    result = make_client(tmp_path).get(
        "/api/v1/ai-report/preview?range=today"
    ).json()

    assert result["data"]["payload_hash"] == "hash-1"
    assert result["data"]["current"]["active_seconds"] == 60


def test_generate_caches_identical_payload(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ai_reports, "build_report_payload", lambda value: payload())
    monkeypatch.setattr(
        ai_reports,
        "generate_report",
        lambda value, detail_level="standard": calls.append(value) or {
            "content": "# 今日报告",
            "model": "deepseek-v4-flash",
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        },
    )
    client = make_client(tmp_path)

    first = client.post("/api/v1/ai-report/generate", json={"range": "today"})
    second = client.post("/api/v1/ai-report/generate", json={"range": "today"})
    cached = client.get("/api/v1/ai-report?range=today")

    assert first.status_code == 200
    assert second.json()["data"]["cached"] is True
    assert cached.json()["data"]["report_markdown"] == "# 今日报告"
    assert len(calls) == 1


def test_detail_levels_have_independent_caches(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ai_reports, "build_report_payload", lambda value: payload())
    monkeypatch.setattr(
        ai_reports,
        "generate_report",
        lambda value, detail_level="standard": calls.append(detail_level) or {
            "content": f"# {detail_level}",
            "model": "deepseek-v4-flash",
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        },
    )
    client = make_client(tmp_path)

    concise = client.post(
        "/api/v1/ai-report/generate", json={"range": "today", "detail": "concise"}
    ).json()["data"]
    detailed = client.post(
        "/api/v1/ai-report/generate", json={"range": "today", "detail": "detailed"}
    ).json()["data"]

    assert concise["detail_level"] == "concise"
    assert detailed["detail_level"] == "detailed"
    assert calls == ["concise", "detailed"]


def test_generation_race_returns_winning_cached_report(tmp_path, monkeypatch):
    client = make_client(tmp_path)
    monkeypatch.setattr(ai_reports, "build_report_payload", lambda value: payload())

    def generate_with_competing_insert(value, detail_level="standard"):
        with ai_reports.get_db().connect() as conn:
            conn.execute(
                """INSERT INTO ai_reports(
                   report_range,detail_level,range_start,range_end,model,generated_at,
                   payload_hash,report_markdown,prompt_tokens,completion_tokens)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    "today", "standard", value["range_start"], value["range_end"],
                    "deepseek-v4-flash", "2026-07-22 12:01:00", value["payload_hash"],
                    "# 竞争请求的报告", 10, 5,
                ),
            )
        return {
            "content": "# 当前请求的报告",
            "model": "deepseek-v4-flash",
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }

    monkeypatch.setattr(ai_reports, "generate_report", generate_with_competing_insert)

    response = client.post("/api/v1/ai-report/generate", json={"range": "today"})

    assert response.status_code == 200
    assert response.json()["data"]["cached"] is True
    assert response.json()["data"]["report_markdown"] == "# 竞争请求的报告"
