"""Tests for Soniox diarization tagging, interruption tuning, and stay_quiet pruning."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from livekit.agents import llm, stt

from open_tutor import agent, prompt
from open_tutor.multi_speaker import (
    SpeakerTurnTracker,
    diarization_enabled,
    prune_quiet_turns,
)


def _final_event(text: str, speaker_id: str | None = None) -> stt.SpeechEvent:
    return stt.SpeechEvent(
        type=stt.SpeechEventType.FINAL_TRANSCRIPT,
        alternatives=[
            stt.SpeechData(language="sv", text=text, speaker_id=speaker_id),
        ],
    )


def _interim_event(text: str, speaker_id: str | None = None) -> stt.SpeechEvent:
    return stt.SpeechEvent(
        type=stt.SpeechEventType.INTERIM_TRANSCRIPT,
        alternatives=[
            stt.SpeechData(language="sv", text=text, speaker_id=speaker_id),
        ],
    )


class TestDiarizationSetting:
    def test_defaults_on(self):
        assert diarization_enabled({}) is True

    @pytest.mark.parametrize("raw", ["1", "true", "TRUE", "yes", "on"])
    def test_truthy(self, raw):
        assert diarization_enabled({"TUTOR_STT_DIARIZATION": raw}) is True

    @pytest.mark.parametrize("raw", ["0", "false", "FALSE", "no", "off"])
    def test_falsy(self, raw):
        assert diarization_enabled({"TUTOR_STT_DIARIZATION": raw}) is False

    def test_unknown_raises(self):
        with pytest.raises(ValueError, match="TUTOR_STT_DIARIZATION"):
            diarization_enabled({"TUTOR_STT_DIARIZATION": "maybe"})


class TestInterruptionOptions:
    def test_defaults(self):
        opts = agent.interruption_options({})
        assert opts == {
            "enabled": True,
            "mode": "vad",
            "min_duration": 0.6,
            "resume_false_interruption": True,
            "false_interruption_timeout": 1.5,
        }

    def test_env_overrides(self):
        opts = agent.interruption_options({
            "TUTOR_INTERRUPT_MIN_S": "1.2",
            "TUTOR_FALSE_INTERRUPT_TIMEOUT_S": "2.5",
        })
        assert opts["min_duration"] == 1.2
        assert opts["false_interruption_timeout"] == 2.5

    def test_invalid_falls_back(self):
        opts = agent.interruption_options({
            "TUTOR_INTERRUPT_MIN_S": "abc",
            "TUTOR_FALSE_INTERRUPT_TIMEOUT_S": "-1",
        })
        assert opts["min_duration"] == 0.6
        assert opts["false_interruption_timeout"] == 0.0


class TestBuildStt:
    def test_defaults_to_v6_with_diarization(self, monkeypatch):
        monkeypatch.delenv("TUTOR_STT_MODEL", raising=False)
        monkeypatch.delenv("TUTOR_STT_DIARIZATION", raising=False)
        monkeypatch.setenv("SONIOX_API_KEY", "test-key")
        engine = agent.build_stt()
        assert engine._params.model == "stt-rt-v6"
        assert engine._params.enable_speaker_diarization is True
        assert engine._params.language_hints == ["sv"]

    def test_env_override_model_and_disable_diarization(self, monkeypatch):
        monkeypatch.setenv("TUTOR_STT_MODEL", "stt-rt-v5")
        monkeypatch.setenv("TUTOR_STT_DIARIZATION", "0")
        monkeypatch.setenv("SONIOX_API_KEY", "test-key")
        engine = agent.build_stt()
        assert engine._params.model == "stt-rt-v5"
        assert engine._params.enable_speaker_diarization is False


class TestSpeakerTurnTracker:
    @pytest.mark.asyncio
    async def test_single_speaker_prefixes_llm_message_without_mutating_stt_events(self):
        tracker = SpeakerTurnTracker()

        async def source():
            yield _interim_event("Hej", speaker_id="1")
            yield _final_event("Hej, kan du hjälpa mig med matte?", speaker_id="1")

        seen_events = [ev async for ev in tracker.track_events(source())]
        # Browser-facing STT events stay completely clean (no [Speaker 1] tag).
        assert seen_events[1].alternatives[0].text == "Hej, kan du hjälpa mig med matte?"

        msg = llm.ChatMessage(role="user", content=["Hej, kan du hjälpa mig med matte?"])
        summary = tracker.format_turn(msg)
        assert msg.content == ["[Speaker 1] Hej, kan du hjälpa mig med matte?"]
        assert summary == {"speakers": ["1"], "speakers_seen": 1}

    @pytest.mark.asyncio
    async def test_multiple_speakers_in_one_turn_collapses_runs(self):
        tracker = SpeakerTurnTracker()

        async def source():
            yield _final_event("Hur räknar man ut", speaker_id="1")
            yield _final_event("arean av en triangel?", speaker_id="1")
            yield _final_event("Vänta, jag har en fråga om fysik sen.", speaker_id="2")

        _ = [ev async for ev in tracker.track_events(source())]
        img = llm.ImageContent(image="data:image/png;base64,AAAA")
        msg = llm.ChatMessage(role="user", content=["raw combined", img])
        summary = tracker.format_turn(msg)
        assert msg.content == [
            "[Speaker 1] Hur räknar man ut arean av en triangel? "
            "[Speaker 2] Vänta, jag har en fråga om fysik sen.",
            img,
        ]
        assert summary == {"speakers": ["1", "2"], "speakers_seen": 2}

    def test_typed_message_without_stt_segments_untouched(self):
        tracker = SpeakerTurnTracker()
        msg = llm.ChatMessage(role="user", content=["Vad är 3 + 4?"])
        assert tracker.format_turn(msg) is None
        assert msg.content == ["Vad är 3 + 4?"]

    def test_diarization_off_none_speaker_id_untouched(self):
        tracker = SpeakerTurnTracker()
        tracker.record_final(None, "Hej")
        msg = llm.ChatMessage(role="user", content=["Hej"])
        assert tracker.format_turn(msg) is None
        assert msg.content == ["Hej"]


class TestPruneQuietTurns:
    def test_prunes_ignored_user_turn_and_stay_quiet_call_and_output(self):
        ctx = llm.ChatContext([
            llm.ChatMessage(role="system", content=["System prompt"]),
            llm.ChatMessage(role="user", content=["[Speaker 1] Vad är 2 + 2?"]),
            llm.ChatMessage(role="assistant", content=["Vad tror du själv?"]),
            llm.ChatMessage(role="user", content=["[Speaker 2] Vill du ha kaffe?"]),
            llm.FunctionCall(call_id="call_q1", name="stay_quiet", arguments="{}"),
            llm.FunctionCallOutput(call_id="call_q1", name="stay_quiet", output="", is_error=False),
            llm.ChatMessage(role="user", content=["[Speaker 1] Fyra!"]),
        ])
        removed = prune_quiet_turns(ctx)
        assert removed == 1
        assert [getattr(i, "role", getattr(i, "type", None)) for i in ctx.items] == [
            "system",
            "user",
            "assistant",
            "user",
        ]
        assert ctx.items[-1].content == ["[Speaker 1] Fyra!"]

    def test_preserves_worker_notes_and_homework_images(self):
        img_part = llm.ImageContent(image="data:image/png;base64,AAAA")
        ctx = llm.ChatContext([
            llm.ChatMessage(
                role="user",
                content=["[Shared homework: page 1]", img_part],
                extra={"open_tutor_worker_note": "homework"},
            ),
            llm.FunctionCall(call_id="call_q2", name="stay_quiet", arguments="{}"),
            llm.FunctionCallOutput(call_id="call_q2", name="stay_quiet", output="", is_error=False),
        ])
        removed = prune_quiet_turns(ctx)
        assert removed == 1
        # The stay_quiet call/output are gone, but the homework message survived.
        assert len(ctx.items) == 1
        assert ctx.items[0].role == "user"

    def test_never_splits_multi_tool_batch(self):
        ctx = llm.ChatContext([
            llm.ChatMessage(role="user", content=["[Speaker 1] Hej"]),
            llm.FunctionCall(call_id="c1", name="set_learner_name", arguments='{"name":"Elsa"}'),
            llm.FunctionCall(call_id="c2", name="stay_quiet", arguments="{}"),
            llm.FunctionCallOutput(call_id="c1", name="set_learner_name", output="Saved", is_error=False),
            llm.FunctionCallOutput(call_id="c2", name="stay_quiet", output="", is_error=False),
        ])
        assert prune_quiet_turns(ctx) == 0
        assert len(ctx.items) == 5


class TestTutorIntegration:
    @pytest.mark.asyncio
    async def test_on_user_turn_completed_prunes_quiet_and_tags_speaker(self):
        room = MagicMock()
        tutor = agent.Tutor(learner={"name": "", "grade": None, "notes": []}, room=room)
        initial_ctx = llm.ChatContext([
            llm.ChatMessage(role="user", content=["[Speaker 2] Ska vi gå sen?"]),
            llm.FunctionCall(call_id="q1", name="stay_quiet", arguments="{}"),
            llm.FunctionCallOutput(call_id="q1", name="stay_quiet", output="", is_error=False),
        ])
        await tutor.update_chat_ctx(initial_ctx)
        turn_ctx = tutor.chat_ctx.copy()

        tutor._speakers.record_final("1", "Kan vi räkna bråk?")
        new_msg = llm.ChatMessage(role="user", content=["Kan vi räkna bråk?"])

        await tutor.on_user_turn_completed(turn_ctx, new_msg)

        assert new_msg.content == ["[Speaker 1] Kan vi räkna bråk?"]
        # Both persisted chat_ctx and this turn's turn_ctx had the quiet turn pruned.
        assert all(getattr(i, "name", None) != "stay_quiet" for i in tutor.chat_ctx.items)
        assert all(getattr(i, "name", None) != "stay_quiet" for i in turn_ctx.items)

    def test_prompt_mentions_speaker_tags_and_forbids_reading_them_aloud(self):
        text = prompt.instructions({"name": "", "grade": None, "notes": []})
        assert "[Speaker 1]" in text
        assert "stay_quiet" in text
        assert "Never say `[Speaker 1]`" in text
