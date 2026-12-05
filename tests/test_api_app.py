from src import api
from src.config import AppConfig
from src.dashboard import get_dashboard_html
from fastapi.testclient import TestClient


def test_create_app_respects_dashboard_flag_and_registers_api(monkeypatch):
    disabled = AppConfig()
    disabled.server.enable_dashboard = False
    monkeypatch.setattr(api, "load_config", lambda: disabled)
    app = api.create_app()
    assert app.version == "1.1.0"
    paths = set(app.openapi()["paths"])
    assert "/" not in paths
    assert "/api/v1/stats/summary" in paths

    enabled = AppConfig()
    enabled.server.enable_dashboard = True
    monkeypatch.setattr(api, "load_config", lambda: enabled)
    app = api.create_app()
    assert app.version == "1.1.0"
    enabled_paths = set(app.openapi()["paths"])
    assert "/" in enabled_paths
    assert "/api/v1/ai-report/generate" in enabled_paths


def test_dashboard_replaces_keywords_with_manual_ai_report():
    html = get_dashboard_html()

    assert "AI 使用报告" in html
    assert "recent_30_days" in html
    assert 'value="all"' in html
    assert "previewAiReport" in html
    assert "generateAiReport" in html
    assert 'id="ai-report-detail"' in html
    assert 'value="concise"' in html
    assert 'value="standard" selected' in html
    assert 'value="detailed"' in html
    assert 'id="ai-report-model"' in html
    assert "JSON.stringify(selectedReport())" in html
    assert "keywords-cloud" not in html
    assert "loadKeywords()" not in html


def test_lifespan_records_running_and_graceful_stop(monkeypatch, tmp_path):
    config = AppConfig()
    config.database.path = str(tmp_path / "tracker.db")
    config.logging.file = str(tmp_path / "tracker.log")
    events = []

    class FakeTracker:
        def __init__(self, value):
            self.value = value
            self.state = type(
                "State",
                (),
                {"snapshot": lambda self: {"running": True, "start_time": None}},
            )()

        def start(self):
            events.append("tracker-start")

        def stop(self):
            events.append("tracker-stop")

    monkeypatch.setattr(api, "load_config", lambda: config)
    monkeypatch.setattr(api, "TrackerEngine", FakeTracker)
    monkeypatch.setattr(api, "configure_logging", lambda *args, **kwargs: None)
    monkeypatch.setattr(api, "init_db", lambda path: None)
    monkeypatch.setattr(
        api,
        "mark_runtime_running",
        lambda *args, **kwargs: events.append(("running", kwargs["mode"])),
    )
    monkeypatch.setattr(
        api,
        "mark_runtime_stopped",
        lambda *args, **kwargs: events.append(("stopped", kwargs["reason"])),
    )

    with TestClient(api.create_app()):
        pass

    assert events == [
        "tracker-start",
        ("running", "run"),
        "tracker-stop",
        ("stopped", "graceful"),
    ]
