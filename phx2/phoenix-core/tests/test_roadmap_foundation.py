import asyncio
import base64
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import bcrypt
import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth import hash_password, verify_password
from app.database import Base
from app.guardrails import guardrails
from app.models import User
from app.routes.vault_routes import upload_vault_backup, download_vault_backup
from app.schemas import VaultBackupUploadRequest

CLIENT = Path(__file__).resolve().parents[2] / "phoenix-client"


def test_new_and_legacy_passwords():
    password = "نمونه امن آزمایشی" * 5
    hashed = hash_password(password)
    assert hashed.startswith("$pbkdf2-sha256$")
    assert verify_password(password, hashed)
    assert not verify_password("wrong", hashed)
    legacy = bcrypt.hashpw(b"legacy-test", bcrypt.gensalt(rounds=4)).decode()
    assert verify_password("legacy-test", legacy)
    assert not verify_password("wrong", legacy)
    assert not verify_password(password, "broken")


def _blob(seed):
    # Synthetic envelope framing; actual encryption is covered by test_client_vault.
    data = {"v": 2, "salt": base64.b64encode(bytes([seed]) * 16).decode(),
            "nonce": base64.b64encode(bytes([seed]) * 12).decode(),
            "ciphertext": base64.b64encode(bytes([seed]) * 32).decode()}
    blob = base64.b64encode(json.dumps(data).encode()).decode()
    return blob, hashlib.sha256(blob.encode()).hexdigest()


def test_vault_compare_and_swap_and_account_isolation(tmp_path):
    async def scenario():
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'vault.db'}")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with sessions() as db:
                a = User(email="a@example.test", hashed_password="synthetic")
                b = User(email="b@example.test", hashed_password="synthetic")
                db.add_all([a,b])
                await db.commit()
                aid, bid = a.id, b.id

            async def submit(uid, seed, previous=None, bad_hash=False):
                blob, digest = _blob(seed)
                body = VaultBackupUploadRequest(encrypted_blob=blob,
                        state_hash="0" * 64 if bad_hash else digest, previous_state_hash=previous)
                async with sessions() as db:
                    user = await db.get(User, uid)
                    try:
                        return await upload_vault_backup(body, user, db, "fa")
                    except HTTPException as exc:
                        return exc

            first = await submit(aid, 1)
            assert first.state_hash == _blob(1)[1]
            assert (await submit(aid, 2)).status_code == 409
            assert (await submit(aid, 2, first.state_hash, bad_hash=True)).status_code == 400
            results = await asyncio.gather(submit(aid,2,first.state_hash), submit(aid,3,first.state_hash))
            assert sum(isinstance(x, HTTPException) for x in results) == 1
            assert next(x for x in results if isinstance(x, HTTPException)).status_code == 409
            # A different account may independently possess the same encrypted blob.
            second = await submit(bid, 1)
            assert second.state_hash == first.state_hash
            async with sessions() as db:
                user = await db.get(User, bid)
                downloaded = await download_vault_backup(user, db, "en")
                assert downloaded.state_hash == first.state_hash
        finally:
            await engine.dispose()
    asyncio.run(scenario())


def test_guardrail_normalizes_fullwidth_and_persian_format_controls():
    assert not guardrails.evaluate_text("ｐｏｒｎ").allowed
    assert not guardrails.evaluate_text("دیپ‌فیک").allowed
    assert guardrails.evaluate_text("سلام، آموزش برنامه نویسی").allowed


def test_multiturn_reasoning_completes_pending_fields(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(CLIENT))
    from agent_core import PhoenixClientAgent
    from client_privacy import LocalPrivacyVault, PhoenixLocalMemory
    agent = PhoenixClientAgent(PhoenixLocalMemory(LocalPrivacyVault("synthetic passphrase", tmp_path/"vault")))
    first = agent.handle_turn("برنامه بدنسازی برای عضله سازی در باشگاه")
    assert set(first.plan.missing_fields) == {"days_per_week", "injuries"}
    second = agent.handle_turn("۴ روز در هفته، هیچ آسیب‌دیدگی ندارم")
    assert second.plan.ready_to_execute and second.plan.intent == "fitness_planning"
    assert second.memory_updates["fitness_profile"]["days_per_week"] == 4


def test_sandbox_never_falls_back_to_host(monkeypatch):
    monkeypatch.syspath_prepend(str(CLIENT))
    from agent_core.coding_sandbox import LocalCodingSandbox
    with patch("agent_core.coding_sandbox.shutil.which", return_value=None), patch("agent_core.coding_sandbox.subprocess.Popen") as popen:
        assert not LocalCodingSandbox().run_python("print(1)").success
        popen.assert_not_called()


def test_sandbox_command_has_no_host_mounts_or_network(monkeypatch):
    monkeypatch.syspath_prepend(str(CLIENT))
    from agent_core.coding_sandbox import LocalCodingSandbox
    cmd = LocalCodingSandbox()._command("docker", "test")
    for option in ("--network=none", "--read-only", "--cap-drop=ALL", "--pull=never", "--user=65534:65534", "--memory=128m"):
        assert option in cmd
    assert "-v" not in cmd and "--privileged" not in cmd
