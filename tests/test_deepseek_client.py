import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from src.deepseek_client import DeepSeekError, environment_value, generate_report


def test_missing_key_is_safe(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr("src.deepseek_client.environment_value", lambda name, default=None: default)

    with pytest.raises(DeepSeekError, match="DEEPSEEK_API_KEY"):
        generate_report({"current": {}})


def test_generate_uses_flash_without_exposing_key(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "top-secret")
    captured = {}

    def handler(request: httpx.Request):
        captured["authorization"] = request.headers["Authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "# 使用报告\n正常"}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = generate_report({"current": {"active_seconds": 60}}, client=client)

    assert captured["authorization"] == "Bearer top-secret"
    assert captured["body"]["model"] == "deepseek-v4-flash"
    assert captured["body"]["thinking"] == {"type": "disabled"}
    assert result["content"].startswith("# 使用报告")
    assert "top-secret" not in str(result)


def test_upstream_error_does_not_return_response_body(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "secret")
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(401, text="internal secret details")
        )
    )

    with pytest.raises(DeepSeekError, match="认证失败") as error:
        generate_report({}, client=client)

    assert "internal secret" not in str(error.value)


def test_reads_windows_user_environment_when_process_env_missing(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    fake = SimpleNamespace(
        HKEY_CURRENT_USER=1,
        HKEY_LOCAL_MACHINE=2,
        OpenKey=lambda root, path: Key(),
        QueryValueEx=lambda key, name: ("user-level-key", 1),
    )
    monkeypatch.setitem(sys.modules, "winreg", fake)

    assert environment_value("DEEPSEEK_API_KEY") == "user-level-key"
