"""Multi-speaker tagging and quiet-turn pruning for shared-microphone sessions (2026-12-04).

Two small pieces that let one tutor handle noisy rooms and shared speakerphones
without voiceprint enrollment or push-to-talk:

1. ``SpeakerTurnTracker`` watches the Soniox STT event stream for finalized
   segments carrying ``speaker_id`` and prefixes the LLM's ``ChatMessage`` with
   ``[Speaker 1]`` / ``[Speaker 2]`` in ``on_user_turn_completed``. Because the
   prefix is added there rather than in ``stt_node``, browser captions stay
   clean while the model sees who said what across the session.

2. ``prune_quiet_turns`` removes completed ``stay_quiet`` turns (the ignored
   side-chatter user message plus the ``stay_quiet`` tool call and its output)
   before the next real turn, so background talk never piles up in ``chat_ctx``.
   Worker notes, screen messages, homework images and multi-tool batches are
   never touched.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterable, AsyncIterator
from typing import Any

from livekit.agents import llm, stt

ENV_DIARIZATION = "TUTOR_STT_DIARIZATION"
_TRUE = frozenset({"1", "true", "yes", "on"})
_FALSE = frozenset({"0", "false", "no", "off"})

# Extra keys that mark worker-injected messages (never pruned as side chatter).
_PROTECTED_EXTRA_KEYS = ("open_tutor_worker_note", "open_tutor_screen")


def diarization_enabled(environ: dict[str, str] | Any | None = None) -> bool:
    """Whether Soniox speaker diarization is enabled (default True).

    An unknown value raises at boot rather than silently running without
    speaker tags.
    """
    env = os.environ if environ is None else environ
    raw = (env.get(ENV_DIARIZATION) or "").strip().lower()
    if not raw:
        return True
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    raise ValueError(
        f"{ENV_DIARIZATION} must be a boolean (1/0, true/false), not {raw!r}"
    )


def _clean_speaker_id(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


class SpeakerTurnTracker:
    """Captures per-segment ``speaker_id`` values from STT and formats turns for the LLM."""

    def __init__(self) -> None:
        self._segments: list[tuple[str | None, str]] = []
        self.speakers_seen: set[str] = set()

    def record_final(self, speaker_id: Any, text: str) -> None:
        clean_text = (text or "").strip()
        if not clean_text:
            return
        sid = _clean_speaker_id(speaker_id)
        if sid is not None:
            self.speakers_seen.add(sid)
        self._segments.append((sid, clean_text))

    async def track_events(self, events: AsyncIterable[Any]) -> AsyncIterator[Any]:
        """Pass STT events through untouched while recording finalized speaker IDs."""
        async for event in events:
            if getattr(event, "type", None) == stt.SpeechEventType.FINAL_TRANSCRIPT:
                alternatives = getattr(event, "alternatives", None) or []
                if alternatives:
                    first = alternatives[0]
                    self.record_final(
                        getattr(first, "speaker_id", None),
                        getattr(first, "text", "") or "",
                    )
            yield event

    def format_turn(self, new_message: llm.ChatMessage) -> dict[str, Any] | None:
        """Prefix ``new_message`` with ``[Speaker N]`` tags for the LLM.

        Consumes buffered segments for the completed turn. Returns a privacy-safe
        summary dict (speaker IDs and counts only, never transcript text) when
        tags were applied, or ``None`` when no speaker IDs were present (e.g.
        diarization disabled or a typed message).
        """
        segments = self._segments
        self._segments = []
        if not segments:
            return None

        distinct: list[str] = []
        for sid, _ in segments:
            if sid is not None and sid not in distinct:
                distinct.append(sid)
        if not distinct:
            return None

        if len(distinct) == 1:
            prefix = f"[Speaker {distinct[0]}] "
            _prefix_message(new_message, prefix)
        else:
            # Multiple speakers spoke within one endpoint window: collapse
            # consecutive segments from the same speaker while preserving any
            # non-string content parts (such as images).
            grouped: list[tuple[str | None, list[str]]] = []
            for sid, text in segments:
                if grouped and grouped[-1][0] == sid:
                    grouped[-1][1].append(text)
                else:
                    grouped.append((sid, [text]))
            formatted = " ".join(
                f"[Speaker {sid}] {' '.join(texts)}" if sid is not None else " ".join(texts)
                for sid, texts in grouped
            )
            non_text = [part for part in new_message.content if not isinstance(part, str)]
            new_message.content[:] = [formatted, *non_text]

        return {"speakers": distinct, "speakers_seen": len(self.speakers_seen)}


def _prefix_message(message: llm.ChatMessage, prefix: str) -> None:
    for idx, part in enumerate(message.content):
        if isinstance(part, str):
            message.content[idx] = prefix + part
            return
    message.content.insert(0, prefix.rstrip())


def _is_prunable_user_message(item: Any) -> bool:
    if getattr(item, "type", None) != "message" or getattr(item, "role", None) != "user":
        return False
    extra = getattr(item, "extra", None)
    if isinstance(extra, dict) and any(k in extra for k in _PROTECTED_EXTRA_KEYS):
        return False
    content = getattr(item, "content", None) or []
    return all(isinstance(part, str) for part in content)


def prune_quiet_turns(chat_ctx: llm.ChatContext) -> int:
    """Remove completed ``stay_quiet`` turns from ``chat_ctx`` in place.

    A turn is pruned only when ``stay_quiet`` was the sole function call in that
    assistant step, so multi-tool batches (and Gemini thought-signature groups)
    are never split. Returns the number of quiet turns removed.
    """
    items = chat_ctx.items
    if not items:
        return 0

    remove_indices: set[int] = set()
    pruned = 0

    for idx, item in enumerate(items):
        if getattr(item, "type", None) != "function_call":
            continue
        if getattr(item, "name", None) != "stay_quiet":
            continue
        # Only prune when stay_quiet is the sole tool call in this step.
        prev_is_call = idx > 0 and getattr(items[idx - 1], "type", None) == "function_call"
        next_is_call = idx + 1 < len(items) and getattr(items[idx + 1], "type", None) == "function_call"
        if prev_is_call or next_is_call:
            continue

        call_id = getattr(item, "call_id", None)
        remove_indices.add(idx)

        # Remove the matching function_call_output if LiveKit recorded one.
        if call_id is not None:
            for j in range(idx + 1, len(items)):
                other = items[j]
                if (
                    getattr(other, "type", None) == "function_call_output"
                    and getattr(other, "call_id", None) == call_id
                ):
                    remove_indices.add(j)
                    break

        # Remove the immediately preceding plain user turn that triggered stay_quiet.
        if idx > 0 and (idx - 1) not in remove_indices and _is_prunable_user_message(items[idx - 1]):
            remove_indices.add(idx - 1)

        pruned += 1

    if remove_indices:
        items[:] = [item for i, item in enumerate(items) if i not in remove_indices]
    return pruned
