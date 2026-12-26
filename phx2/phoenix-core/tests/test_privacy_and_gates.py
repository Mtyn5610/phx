import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from app.client_privacy.vault import LocalPrivacyVault
from app.main import app
from app.models import User
from app.routes import media_routes
from app.schemas import MediaGenerateRequest


def test_validation_error_does_not_echo_private_input(peer_database):
    client = TestClient(app)
    marker = "private-test-marker"
    response = client.post("/auth/register", json={"email": "not-an-email", "password":marker*20},
                           headers={"Accept-Language":"fa"})
    assert response.status_code == 422
    assert marker not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["detail"] == "اطلاعات درخواست نامعتبر است."


def test_expired_user_uses_remaining_free_media_quota(monkeypatch):
    user = User(id=23, subscription_expires_at=datetime.now(timezone.utc)-timedelta(days=1))
    quota = AsyncMock(return_value=1)
    monkeypatch.setattr(media_routes, "consume_quota", quota)
    result = asyncio.run(media_routes.authorize_media_generation(
        MediaGenerateRequest(modality="image",prompt="safe test"), user, Mock(), "en"))
    assert result["mode"] == "free_tier"
    quota.assert_awaited_once()


def test_legacy_local_vault_requires_explicit_passphrase_and_rejects_empty_file(tmp_path):
    with pytest.raises(ValueError):
        LocalPrivacyVault(vault_path=tmp_path/"vault")
    vault = LocalPrivacyVault(vault_path=tmp_path/"vault", passphrase="synthetic test phrase")
    vault.save_to_disk({"test": True})
    assert vault.load_from_disk() == {"test":True}
    vault.vault_path.write_bytes(b"")
    with pytest.raises(ValueError):
        vault.load_from_disk()


def test_client_agent_blocks_input_and_output_without_memory_writes(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]/"phoenix-client"))
    from agent_core.agent_session import PhoenixClientAgent
    from agent_core.reasoning_engine import AgentTurnResult, ReasoningPlan
    memory, engine = Mock(), Mock()
    memory.get_all_preferences.return_value = {}
    agent = PhoenixClientAgent(memory, engine)
    assert agent.handle_turn("ｐｏｒｎ").plan.intent == "blocked"
    engine.build_response.assert_not_called()
    engine.build_response.return_value = AgentTurnResult("deepfake", ReasoningPlan("general",[],[],[],True))
    assert agent.handle_turn("Hello").plan.intent == "blocked"
    memory.append_history.assert_not_called()
    memory.save.assert_not_called()
