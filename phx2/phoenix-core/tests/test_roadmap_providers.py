import asyncio
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

CLIENT = Path(__file__).resolve().parents[2] / "phoenix-client"


@pytest.fixture(autouse=True)
def client_path(monkeypatch):
    monkeypatch.syspath_prepend(str(CLIENT))


def test_market_observations_and_news_parser():
    from agent_core.market_researcher import MarketResearcher, NewsReader
    def handler(request):
        assert request.url.host == "api.coingecko.com"
        return httpx.Response(200, json={
            "bitcoin": {"usd": 42.5, "usd_24h_change": -1, "last_updated_at": 1700000000},
            "ethereum": {"usd": "NaN", "last_updated_at": 1700000000}})
    async def scenario():
        researcher = MarketResearcher(httpx.MockTransport(handler))
        quotes = await researcher.quotes(["bitcoin","ethereum"])
        assert len(quotes) == 1 and str(quotes[0].usd) == "42.5"
        assert "CoinGecko" in researcher.describe(quotes)
    asyncio.run(scenario())
    xml = b"<rss><channel><item><title>Test</title><link>https://example.test/a</link></item><item><title>Bad</title><link>javascript:x</link></item></channel></rss>"
    items = NewsReader.parse(xml, "Test source")
    assert len(items) == 1 and items[0].source == "Test source"
    with pytest.raises(ValueError):
        NewsReader.parse(b"<!DOCTYPE x><rss/>", "test")


def test_social_requires_approval_confirmation_and_rate_limit():
    from agent_core.social_manager import SocialMediaManager
    sender = Mock()
    sender.send.return_value = "synthetic receipt"
    manager = SocialMediaManager(sender=sender, limit=1)
    draft = manager.create_draft("email", "email", "recipient@example.test", "Test")
    with pytest.raises(FrozenInstanceError):
        draft.content = "changed"
    with pytest.raises(PermissionError):
        manager.approve_draft(draft.draft_id)
    with pytest.raises(PermissionError):
        manager.send_approved(draft.draft_id, confirmed=True)
    manager.approve_draft(draft.draft_id, reviewed=True)
    sender.send.assert_not_called()
    with pytest.raises(PermissionError):
        manager.send_approved(draft.draft_id)
    assert manager.send_approved(draft.draft_id, confirmed=True) == "synthetic receipt"
    with pytest.raises(PermissionError):
        manager.send_approved(draft.draft_id, confirmed=True)
    next_draft = manager.create_draft("email", "email", "b@example.test", "Second")
    manager.approve_draft(next_draft.draft_id, reviewed=True)
    with pytest.raises(RuntimeError, match="rate"):
        manager.send_approved(next_draft.draft_id, confirmed=True)
    sender.send.assert_called_once()


def test_social_unknown_outcome_never_retries():
    from agent_core.social_manager import SocialMediaManager
    sender = Mock()
    sender.send.side_effect = TimeoutError()
    mgr = SocialMediaManager(sender)
    draft = mgr.create_draft("x", "post", "account", "test")
    mgr.approve_draft(draft.draft_id, reviewed=True)
    with pytest.raises(TimeoutError):
        mgr.send_approved(draft.draft_id,confirmed=True)
    with pytest.raises(PermissionError):
        mgr.send_approved(draft.draft_id, confirmed=True)
    sender.send.assert_called_once()


def test_wake_gate_does_not_process_until_consent():
    from media.voice_session import VoiceWakeGate
    detector = Mock()
    detector.detected.return_value = True
    gate = VoiceWakeGate(detector)
    assert gate.feed(b"\x00\x00") is False
    detector.detected.assert_not_called()
    with pytest.raises(PermissionError):
        gate.arm()
    gate.arm(microphone_consent=True)
    assert gate.feed(b"\x00\x00") is True
    assert gate.feed(b"\x00\x00") is False
    detector.detected.assert_called_once()


def test_media_blocks_before_provider_and_reviews_output():
    from media.media_pipeline import MediaPipeline
    provider, policy, moderator = AsyncMock(), AsyncMock(), AsyncMock()
    provider.generate_image.return_value = b"synthetic fixture"
    policy.authorize_media.return_value = False
    moderator.allow.return_value = True
    pipeline = MediaPipeline(image_gen=provider, policy=policy, moderator=moderator)
    async def scenario():
        with pytest.raises(PermissionError):
            await pipeline.create_image("test")
        with pytest.raises(PermissionError):
            await pipeline.create_image("test", consent=True)
        provider.generate_image.assert_not_awaited()
        policy.authorize_media.return_value = True
        moderator.allow.return_value = False
        with pytest.raises(PermissionError):
            await pipeline.create_image("test", consent=True)
        moderator.allow.return_value = True
        assert await pipeline.create_image("test", consent=True) == b"synthetic fixture"
    asyncio.run(scenario())


def test_gateway_and_educational_search_are_explicit_and_mocked():
    from media.provider_gateway import GatewayProvider
    from media.video_search import EducationalVideoSearch
    def handler(req):
        if req.url.host == "gateway.example.test":
            return httpx.Response(200, headers={"content-type":"image/png"}, content=b"fixture")
        assert req.url.host == "www.googleapis.com" and req.url.params["safeSearch"] == "strict"
        return httpx.Response(200, json={"items":[{"id":{"videoId":"abcdefghijk"},
             "snippet":{"title":"Test","channelTitle":"Example","publishedAt":"2025-01-01"}}]})
    transport = httpx.MockTransport(handler)
    async def scenario():
        gateway = GatewayProvider("https://gateway.example.test", "test-only", transport)
        assert await gateway.generate_image("test") == b"fixture"
        search = EducationalVideoSearch("test-only", transport)
        with pytest.raises(PermissionError):
            await search.search("test")
        assert len(await search.search("test",consent=True)) == 1
    asyncio.run(scenario())


def test_api_flow_claim_message_and_backup_mock():
    from api_client import PhoenixAPI
    seen = []
    def handler(req):
        seen.append(req)
        if req.url.path == "/auth/login":
            return httpx.Response(200, json={"access_token":"synthetic"})
        assert req.headers["authorization"] == "Bearer synthetic"
        if req.url.path == "/payments/claim-message":
            return httpx.Response(200,json={"message":"synthetic claim"})
        return httpx.Response(200,json={"status":"ok"})
    async def scenario():
        api = PhoenixAPI("https://api.example.test", httpx.MockTransport(handler))
        with pytest.raises(PermissionError):
            await api.account()
        await api.authenticate("user@example.test","test-only")
        assert await api.claim_message("0x"+"ab"*32,"monthly") == "synthetic claim"
        assert (await api.upload_backup({"encrypted_blob":"test-only"}))["status"] == "ok"
    asyncio.run(scenario())
    assert len(seen) == 3


def test_offline_market_chat_without_observations(monkeypatch, tmp_path, capsys):
    import main_client

    def unexpected_network(*args, **kwargs):
        pytest.fail("Offline chat attempted HTTP")

    monkeypatch.setattr(httpx.Client, "send", unexpected_network)
    monkeypatch.setattr(httpx.AsyncClient, "send", unexpected_network)
    monkeypatch.setattr("sys.argv", ["main_client.py", "--vault", str(tmp_path / "test.enc")])
    monkeypatch.setattr(main_client, "getpass", lambda _: "synthetic-only-for-testing")
    prompts = iter(["بازار امروز", "آخرین اخبار", "Latest news?", "Crypto market", "/exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(prompts))
    main_client.main()
    output = capsys.readouterr().out
    assert output.count("داده‌ای دریافت نشد") == 2
    assert output.count("No data was fetched") == 2
    assert "جمع‌آوری داده‌های لحظه‌ای" not in output


def test_market_chat_never_delegates_detected_requests_to_model():
    from agent_core.agent_session import PhoenixClientAgent

    model = Mock()
    memory = Mock()
    memory.get_all_preferences.return_value = {}
    agent = PhoenixClientAgent(memory, local_model=model)
    for prompt in ("قیمت بیت‌کوین", "Today's headlines", "Bitcoin price?", "اخبار امروز"):
        result = agent.handle_turn(prompt)
        assert result.plan.intent == "market_research"
        assert not result.plan.ready_to_execute and not result.plan.steps
    model.complete.assert_not_called()
    assert agent.reasoning_engine.detect_intent("Write a newsletter") == "general_assistant"


@pytest.mark.parametrize("kind", ["image", "video"])
def test_media_bounds_original_prompt_before_disclosure(kind):
    from media import MediaPipeline

    generator, policy, reviewer = AsyncMock(), AsyncMock(), AsyncMock()
    pipeline = MediaPipeline(image_gen=generator, video_gen=generator,
                             policy=policy, moderator=reviewer)
    create = getattr(pipeline, f"create_{kind}")
    generate = getattr(generator, f"generate_{kind}")
    policy.authorize_media.return_value = True
    generate.return_value = b"non-media sentinel"
    reviewer.allow.return_value = False

    async def scenario():
        for invalid in ("ok" + " " * 10000, "\u2003" + "س" * 2000, " x ", b"ok"):
            with pytest.raises(ValueError, match="^Invalid media prompt$"):
                await create(invalid, consent=True)
        policy.authorize_media.assert_not_awaited()
        generate.assert_not_awaited()
        reviewer.allow.assert_not_awaited()

        boundary = " " + "س" * 1998 + "\t"
        with pytest.raises(PermissionError, match="did not pass review"):
            await create(boundary, consent=True)
        assert policy.authorize_media.await_args.args[:2] == (boundary, kind)
        assert generate.await_args.kwargs["prompt"] == boundary
        reviewer.allow.assert_awaited_once_with(kind, b"non-media sentinel")

    asyncio.run(scenario())
