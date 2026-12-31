from pathlib import Path
from unittest.mock import Mock

import pytest

from app.media_core import media_generator
from app.media_core.media_generator import DummyMediaProvider, MediaPipeline, ServerPolicyClient


@pytest.mark.parametrize("data", [
    [], True, {"allowed": "false"}, {"allowed": True}, {"status": "authorized"},
    {"status": "denied", "modality": "image"}, {"status": "authorized", "modality": "video"},
])
def test_malformed_or_denied_media_response_fails_closed(monkeypatch, data):
    response = Mock(status_code=200)
    response.json.return_value = data
    context = Mock()
    context.__enter__ = Mock(return_value=Mock(post=Mock(return_value=response)))
    context.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(media_generator.httpx, "Client", Mock(return_value=context))
    assert ServerPolicyClient(token="test-only").check_media_permission("test", "image")[0] is False


def test_media_policy_accepts_explicit_matching_authorization(monkeypatch):
    response = Mock(status_code=200)
    response.json.return_value = {"status": "authorized", "modality": "image"}
    context = Mock()
    context.__enter__ = Mock(return_value=Mock(post=Mock(return_value=response)))
    context.__exit__ = Mock(return_value=False)
    transport = Mock(return_value=context)
    monkeypatch.setattr(media_generator.httpx, "Client", transport)
    assert ServerPolicyClient(token="test-only").check_media_permission("test", "image")[0] is True
    assert transport.call_args.kwargs["follow_redirects"] is False


def test_missing_token_and_insecure_remote_url_fail_before_network(monkeypatch):
    transport = Mock()
    monkeypatch.setattr(media_generator.httpx, "Client", transport)
    assert ServerPolicyClient().check_media_permission("test", "image")[0] is False
    with pytest.raises(ValueError):
        ServerPolicyClient("http://server.example.invalid", token="test-only")
    transport.assert_not_called()


def test_no_provider_does_not_consume_quota(tmp_path):
    policy = Mock()
    pipeline = MediaPipeline(Mock(), policy_client=policy, output_dir=tmp_path)
    with pytest.raises(RuntimeError, match="provider"):
        pipeline.generate_media("test")
    policy.check_media_permission.assert_not_called()


@pytest.mark.parametrize("name", ["../outside.png", "/outside.png", "sub\\outside.png", "bad.mp4", "c:outside.png", ""])
def test_invalid_media_path_is_rejected_before_authorization(tmp_path, name):
    policy, provider = Mock(), Mock()
    pipeline = MediaPipeline(Mock(), provider, policy, output_dir=tmp_path)
    with pytest.raises(ValueError):
        pipeline.generate_media("test", filename=name)
    policy.check_media_permission.assert_not_called()
    provider.generate.assert_not_called()


def test_no_overwrites_or_real_provider_policy_bypass(tmp_path):
    policy, provider = Mock(), Mock()
    pipeline = MediaPipeline(Mock(), provider, policy, output_dir=tmp_path)
    (tmp_path / "existing.png").write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        pipeline.generate_media("test", filename="existing.png")
    with pytest.raises(PermissionError):
        pipeline.generate_media("test", enforce_server_policy=False)
    policy.check_media_permission.assert_not_called()
    provider.generate.assert_not_called()


def test_dummy_is_explicit_unprivileged_fixture(tmp_path):
    memory, policy = Mock(), Mock()
    pipeline = MediaPipeline(memory, DummyMediaProvider(), policy, output_dir=tmp_path)
    with pytest.raises(PermissionError):
        pipeline.generate_media("private test prompt")
    result = pipeline.generate_media("private test prompt", enforce_server_policy=False)
    assert result.server_authorized is False
    assert result.metadata["simulation"] is True
    assert result.file_path.suffix == ".fixture"
    assert b"private test prompt" not in result.file_path.read_bytes()
    memory.append_history.assert_not_called()
    policy.check_media_permission.assert_not_called()


def test_real_provider_requires_authorization_before_generating(tmp_path):
    memory, policy, provider = Mock(), Mock(), Mock()
    pipeline = MediaPipeline(memory, provider, policy, output_dir=tmp_path)
    policy.check_media_permission.return_value = (False, "denied")
    with pytest.raises(PermissionError):
        pipeline.generate_media("test")
    provider.generate.assert_not_called()

    policy.check_media_permission.return_value = (True, "authorized")
    def write_fixture(**kwargs):
        output = Path(kwargs["output_path"])
        output.write_bytes(b"synthetic test bytes")
        return output

    provider.generate.side_effect = write_fixture
    result = pipeline.generate_media("test", filename="generated.png")
    assert result.server_authorized is True
    assert result.file_path == tmp_path / "generated.png"
    memory.append_history.assert_called_once()


def test_reject_provider_returning_unexpected_path(tmp_path):
    policy, provider, memory = Mock(), Mock(), Mock()
    policy.check_media_permission.return_value = (True, "authorized")
    provider.generate.return_value = tmp_path / "different.png"
    pipeline = MediaPipeline(memory, provider, policy, output_dir=tmp_path)
    with pytest.raises(ValueError, match="output path"):
        pipeline.generate_media("test", filename="expected.png")
    memory.append_history.assert_not_called()


@pytest.mark.parametrize("status", [200, 302])
def test_invalid_json_and_redirect_are_denied(monkeypatch, status):
    response = Mock(status_code=status)
    response.json.side_effect = ValueError("not JSON")
    context = Mock()
    context.__enter__ = Mock(return_value=Mock(post=Mock(return_value=response)))
    context.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(media_generator.httpx, "Client", Mock(return_value=context))
    assert ServerPolicyClient(token="test-only").check_media_permission("test", "image")[0] is False
