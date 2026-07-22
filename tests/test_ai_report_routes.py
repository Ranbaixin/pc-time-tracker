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
        lambda value: calls.append(value) or {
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

