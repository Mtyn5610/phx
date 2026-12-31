import json
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest


@pytest.fixture
def local_model_module(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "phoenix-client"))
    from agent_core import local_model
    return local_model


def test_local_model_request_is_bounded_and_only_contains_explicit_context(local_model_module):
    mod = local_model_module

    def handler(request):
        assert str(request.url) == mod.LocalModelClient.ENDPOINT
        assert request.method == "POST"
        payload = json.loads(request.content)
        assert payload["stream"] is False
        assert payload["model"] == "installed-model:latest"
        assert payload["messages"][1:] == [{"role": "user", "content": "سلام"}]
        assert "tools" not in payload and "authorization" not in request.headers
        return httpx.Response(200, json={
            "done": True, "message": {"role": "assistant", "content": "سلام!",
                                       "thinking": "not a public answer"}})

    client = mod.LocalModelClient("installed-model:latest",
                                  transport=httpx.MockTransport(handler))
    assert client.complete([{"role": "user", "content": "سلام"}]) == "سلام!"


@pytest.mark.parametrize("name", ["example-cloud", "model:cloud", "https://remote.test/model", ""])
def test_cloud_and_invalid_model_names_rejected(local_model_module, name):
    with pytest.raises(ValueError):
        local_model_module.LocalModelClient(name)


@pytest.mark.parametrize("response", [
    httpx.Response(302, headers={"Location": "https://remote.test"}),
    httpx.Response(503, content=b"private-error-marker"),
    httpx.Response(200, content=b"invalid JSON"),
    httpx.Response(200, json={"done": False, "message": {"role": "assistant", "content": "ok"}}),
    httpx.Response(200, json={"done": True, "message": {
        "role": "assistant", "content": "ok", "tool_calls": [{"name": "execute"}]}}),
    httpx.Response(200, json={"done": True, "message": {
        "role": "assistant", "content": "x" * 8001}}),
    httpx.Response(200, content=b"x" * (256 * 1024 + 1)),
])
def test_local_model_fail_closed(local_model_module, response):
    mod = local_model_module
    client = mod.LocalModelClient("installed-model",
                                  transport=httpx.MockTransport(lambda request: response))
    with pytest.raises(mod.ModelUnavailable) as error:
        client.complete([{"role": "user", "content": "hello"}])
    assert "private-error-marker" not in str(error.value)


def test_model_context_has_no_vault_data_and_only_accepted_turns(local_model_module):
    from agent_core.agent_session import PhoenixClientAgent

    memory = Mock()
    memory.get_all_preferences.return_value = {"private": "vault-secret-marker"}
    model = Mock()
    model.complete.side_effect = [
        "First reply", "Second reply", "deepfake",
        local_model_module.ModelUnavailable("Unavailable"), "Reset reply",
    ]
    agent = PhoenixClientAgent(memory, local_model=model)
    assert agent.handle_turn("Hello").response_text == "First reply"
    assert agent.handle_turn("Continue").response_text == "Second reply"
    assert model.complete.call_args.args[0] == [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "First reply"},
        {"role": "user", "content": "Continue"},
    ]
    assert "vault-secret-marker" not in str(model.complete.call_args_list)
    assert agent.handle_turn("Another question").plan.intent == "blocked"
    assert agent.handle_turn("One more").plan.intent == "model_unavailable"
    assert memory.append_history.call_count == 4
    assert "Another question" not in str(model.complete.call_args.args[0])
    assert "deepfake" not in str(model.complete.call_args.args[0])
    assert agent.handle_turn("ｐｏｒｎ").plan.intent == "blocked"
    assert model.complete.call_count == 4

    agent.reset_session_context()
    assert agent.handle_turn("New turn").response_text == "Reset reply"
    assert model.complete.call_args.args[0] == [{"role": "user", "content": "New turn"}]
