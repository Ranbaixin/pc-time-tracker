from pathlib import Path

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.database import init_db
from src.database import get_db
from src.deepseek_client import DeepSeekError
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


def insert_report(*, historical: bool = False) -> int:
    with get_db().connect() as conn:
        return conn.execute(
            """INSERT INTO ai_reports(
               report_range,detail_level,range_start,range_end,model,generated_at,
               payload_hash,report_markdown,prompt_tokens,completion_tokens,provider_key)
               VALUES ('today','standard','2026-07-22 00:00:00','2026-07-22 12:00:00',
                       'test','2026-07-22 12:01:00','chat-hash','# 报告',1,1,?)""",
            ("" if historical else ai_reports.provider_key(ai_reports.configured_base_url()),),
        ).lastrowid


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
        lambda value, detail_level="standard", **kwargs: calls.append(value) or {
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
    assert cached.json()["data"]["report_markdown"].endswith("# 今日报告")
    assert len(calls) == 1


def test_detail_levels_have_independent_caches(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ai_reports, "build_report_payload", lambda value: payload())
    monkeypatch.setattr(
        ai_reports,
        "generate_report",
        lambda value, detail_level="standard", **kwargs: calls.append(detail_level) or {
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

    def generate_with_competing_insert(value, detail_level, model, base_url):
        with ai_reports.get_db().connect() as conn:
            conn.execute(
                """INSERT INTO ai_reports(
                   report_range,detail_level,range_start,range_end,model,generated_at,
                   payload_hash,report_markdown,prompt_tokens,completion_tokens,provider_key,payload_version)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    "today", detail_level, value["range_start"], value["range_end"],
                    model, "2026-07-22 12:01:00", value["payload_hash"],
                    "# 竞争请求的报告", 10, 5, ai_reports.provider_key(base_url), ai_reports.PAYLOAD_VERSION,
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


def test_chat_success_persists_pair_and_clear_removes_both(tmp_path, monkeypatch):
    client = make_client(tmp_path)
    report_id = insert_report()
    captured = {}

    def reply(report_text, user_message, history, **kwargs):
        captured.update({"report": report_text, "message": user_message, "history": history})
        return {
            "content": "建议减少切换。",
            "model": "test",
            "usage": {"prompt_tokens": 3, "completion_tokens": 4},
        }

    monkeypatch.setattr(ai_reports, "chat_about_report", reply)

    response = client.post(f"/api/v1/ai-report/{report_id}/chat", json={"message": "怎么看？"})
    history = client.get(f"/api/v1/ai-report/{report_id}/chat").json()["data"]["messages"]

    assert response.status_code == 200
    assert captured == {"report": "# 报告", "message": "怎么看？", "history": []}
    assert history == [
        {"role": "user", "content": "怎么看？"},
        {"role": "assistant", "content": "建议减少切换。"},
    ]
    assert client.delete(f"/api/v1/ai-report/{report_id}/chat").json()["data"]["deleted"] == 2


def test_chat_failure_does_not_persist_user_message(tmp_path, monkeypatch):
    client = make_client(tmp_path)
    report_id = insert_report()
    monkeypatch.setattr(
        ai_reports,
        "chat_about_report",
        lambda **kwargs: (_ for _ in ()).throw(DeepSeekError("上游失败")),
    )

    response = client.post(f"/api/v1/ai-report/{report_id}/chat", json={"message": "问题"})

    assert response.status_code == 502
    assert client.get(f"/api/v1/ai-report/{report_id}/chat").json()["data"]["messages"] == []


def test_chat_validates_report_and_non_blank_message(tmp_path):
    client = make_client(tmp_path)
    report_id = insert_report()

    assert client.get("/api/v1/ai-report/999/chat").status_code == 404
    assert client.post(
        f"/api/v1/ai-report/{report_id}/chat", json={"message": "   "}
    ).status_code == 422


def test_report_cache_and_chat_follow_selected_model(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-flash")
    monkeypatch.setattr(ai_reports, "build_report_payload", lambda value: payload())
    calls = []

    def complete(*args, model=None, **kwargs):
        calls.append(model)
        return {"content": "report", "model": model,
                "usage": {"prompt_tokens": 1, "completion_tokens": 1}}

    monkeypatch.setattr(ai_reports, "generate_report", complete)
    monkeypatch.setattr(ai_reports, "chat_about_report", complete)
    client = make_client(tmp_path)
    root = "/api/v1/ai-report"
    status = client.get(root + "/status").json()["data"]
    assert {entry["id"] for entry in status["models"]} >= {"deepseek-flash", "deepseek-v4-pro"}
    reports = [
        client.post(root + "/generate", json={"range": "today", "model": model}).json()["data"]
        for model in ("deepseek-flash", "deepseek-v4-pro", "deepseek-v4-pro")
    ]
    assert reports[0]["id"] != reports[1]["id"] == reports[2]["id"]
    assert reports[2]["cached"]
    assert client.post(root + f"/{reports[1]['id']}/chat", json={"message": "why"}).is_success
    assert client.post(root + "/generate", json={"range": "today", "model": "unknown"}).status_code == 422
    assert calls == ["deepseek-flash", "deepseek-v4-pro", "deepseek-v4-pro"]


def test_same_generation_in_flight_calls_upstream_once(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from time import sleep

    monkeypatch.setattr(ai_reports, "build_report_payload", lambda value: payload())
    calls = []

    def complete(value, **kwargs):
        calls.append(value)
        sleep(0.1)
        return {"content": "report", "usage": {"prompt_tokens": 1, "completion_tokens": 1}}

    monkeypatch.setattr(ai_reports, "generate_report", complete)
    client = make_client(tmp_path)
    barrier = Barrier(2)

    def submit():
        barrier.wait(timeout=5)
        return client.post("/api/v1/ai-report/generate", json={"range": "today"}).json()["data"]

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = workers.map(lambda _: submit(), range(2))
    assert first["id"] == second["id"]
    assert {first["cached"], second["cached"]} == {False, True}
    assert len(calls) == 1


def test_endpoint_change_does_not_reuse_report_or_send_existing_chat(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_MODEL", "vendor/model")
    monkeypatch.setenv("DEEPSEEK_MODELS", "vendor/long,vendor/model")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://one.example/v1")
    monkeypatch.setattr(ai_reports, "build_report_payload", lambda value: payload())
    monkeypatch.setattr(ai_reports, "generate_report", lambda *a, **k: {
        "content": "report", "usage": {"prompt_tokens": 1, "completion_tokens": 1},
    })
    client = make_client(tmp_path)
    root = "/api/v1/ai-report"
    first = client.post(root + "/generate", json={"range": "today"}).json()["data"]
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://two.example/v1")
    assert client.get(root).json()["data"] is None
    assert client.post(root + f"/{first['id']}/chat", json={"message": "why"}).status_code == 409
    second = client.post(root + "/generate", json={"range": "today"}).json()["data"]
    assert second["id"] != first["id"]
    assert second["model"] == first["model"] == "vendor/model"


def test_history_can_be_read_but_cannot_send_to_an_unknown_provider(tmp_path, monkeypatch):
    client = make_client(tmp_path)
    report_id = insert_report(historical=True)
    with get_db().connect() as conn:
        conn.execute(
            "INSERT INTO ai_chat_messages(report_id,role,content,created_at) VALUES (?,?,?,?)",
            (report_id, "assistant", "old reply", "2026-07-22 12:01:00"),
        )
    monkeypatch.setattr(ai_reports, "chat_about_report", lambda **kwargs: pytest.fail("unexpected send"))
    path = f"/api/v1/ai-report/{report_id}/chat"
    root = "/api/v1/ai-report"
    assert "test" in client.get(root + "/status").json()["data"]["archived_models"]
    assert client.get(root, params={"model": "test"}).json()["data"]["id"] == report_id
    assert client.get(path).json()["data"]["messages"][0]["content"] == "old reply"
    assert client.post(path, json={"message": "why"}).status_code == 409
