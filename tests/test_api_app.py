from src import api
from src.config import AppConfig
from src.dashboard import get_dashboard_html


def test_create_app_respects_dashboard_flag_and_registers_api(monkeypatch):
    disabled = AppConfig()
    disabled.server.enable_dashboard = False
    monkeypatch.setattr(api, "load_config", lambda: disabled)
    app = api.create_app()
    paths = {route.path for route in app.routes}
    assert "/" not in paths
    assert "/api/v1/stats/summary" in paths

    enabled = AppConfig()
    enabled.server.enable_dashboard = True
    monkeypatch.setattr(api, "load_config", lambda: enabled)
    app = api.create_app()
    assert "/" in {route.path for route in app.routes}
    assert "/api/v1/ai-report/generate" in {route.path for route in app.routes}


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
    assert "JSON.stringify({range, detail})" in html
    assert "keywords-cloud" not in html
    assert "loadKeywords()" not in html
