from pathlib import Path
from unittest.mock import Mock
import pytest
from app.media_core.voice_pipeline import VoiceInteractionPipeline, DummySTTProvider, DummyTTSProvider


def test_core_voice_pipeline_has_no_implicit_dummy(tmp_path):
    pipeline = VoiceInteractionPipeline(Mock())
    with pytest.raises(PermissionError):
        pipeline.process_voice_turn(tmp_path/"audio.wav")
    with pytest.raises(RuntimeError):
        pipeline.process_voice_turn(tmp_path/"audio.wav", consent=True)


def test_explicit_voice_simulation_marks_non_audio(tmp_path):
    agent = Mock()
    agent.handle_turn.return_value.response_text = "private synthetic text"
    stimulus = tmp_path/"input.fixture"
    stimulus.write_text("test")
    output = tmp_path/"output.fixture"
    pipeline = VoiceInteractionPipeline(agent, DummySTTProvider(), DummyTTSProvider())
    with pytest.raises(PermissionError):
        pipeline.process_voice_turn(stimulus, output, consent=True)
    result = pipeline.process_voice_turn(stimulus, output, consent=True, simulation=True)
    assert result.transcript == "test"
    assert b"private synthetic text" not in output.read_bytes()


def test_inbox_suggestion_is_local_draft_only(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]/"phoenix-client"))
    from agent_core.social_manager import InboxMessage, read_inbox, suggest_reply
    inbox = Mock()
    message = InboxMessage("synthetic", "sender@example.test", "Invoice", "test")
    inbox.list_messages.return_value = [message]
    with pytest.raises(PermissionError):
        read_inbox(inbox)
    inbox.list_messages.assert_not_called()
    assert read_inbox(inbox, consent=True)[0][1] == "billing"
    assert "review" in suggest_reply(message, "en")
