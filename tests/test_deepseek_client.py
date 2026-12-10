import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from src.deepseek_client import (
    DeepSeekError,
    chat_about_report,
    environment_value,
    generate_report,
)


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
    assert captured["body"]["model"] == "deepseek-flash"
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


@pytest.mark.parametrize(
    ("detail", "max_tokens", "instruction"),
    [
        ("concise", 600, "200–350"),
        ("standard", 1200, "500–900"),
        ("detailed", 2400, "1200–2000"),
    ],
)
def test_detail_level_controls_prompt_and_output_limit(
    monkeypatch, detail, max_tokens, instruction
):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "key")
    captured = {}

    def handler(request):
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))

    generate_report({}, detail_level=detail, client=client)

    assert captured["max_tokens"] == max_tokens
    assert instruction in captured["messages"][0]["content"]


def test_detailed_prompt_has_no_shared_concise_constraints(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "key")
    captured = {}

    def handler(request):
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    generate_report({}, detail_level="detailed", client=client)

    prompt = captured["messages"][0]["content"]
    assert "简短报告" not in prompt
    assert "1至3条" not in prompt
    assert "最多5条建议" in prompt


def test_chat_limits_history_to_twenty_messages(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "key")
    captured = {}

    def handler(request):
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "answer"}}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 2},
            },
        )

    history = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": str(index)}
        for index in range(24)
    ]
    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = chat_about_report("# report", "latest", history, client=client)

    assert [message["content"] for message in captured["messages"][2:-1]] == [
        str(index) for index in range(4, 24)
    ]
    assert captured["messages"][-1] == {"role": "user", "content": "latest"}
    assert result["usage"] == {"prompt_tokens": 4, "completion_tokens": 2}


@pytest.mark.parametrize("status", [401, 429, 500])
def test_chat_maps_upstream_errors_without_response_body(monkeypatch, status):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "key")
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(status, text="secret upstream body")
        )
    )

    with pytest.raises(DeepSeekError) as error:
        chat_about_report("report", "question", client=client)

    assert "secret upstream body" not in str(error.value)
