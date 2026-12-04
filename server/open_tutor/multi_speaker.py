"""Multi-speaker tagging and quiet-turn pruning for shared-microphone sessions (2026-12-04).

Two small pieces that let one tutor handle noisy rooms and shared speakerphones
without voiceprint enrollment or push-to-talk:

1. ``SpeakerTurnTracker`` watches the Soniox STT event stream for finalized
   segments carrying ``speaker_id`` and annotates the LLM's ``ChatMessage`` with
   ``[Speaker 1]`` / ``[Speaker 2]`` in ``on_user_turn_completed``. Because the
   prefix is added there rather than in ``stt_node`` — and stripped again before
   forwarding to the Screen or ``PageAnswers`` — captions and screen prompts
   stay clean while the model sees who said what across the session.

2. ``prune_quiet_turns`` removes completed ``stay_quiet`` turns (the ignored
   side-chatter user message plus the ``stay_quiet`` tool call and its output)
   before the next real turn, so background talk never piles up in ``chat_ctx``.
   Worker notes, screen messages, homework images and multi-tool batches are
   never touched.
"""

from __future__ import annotations

import os
import re
from collections.abc import AsyncIterable, AsyncIterator
from typing import Any

from livekit.agents import llm, stt

from .screen_context import SCREEN_EXTRA_KEY

ENV_DIARIZATION = "TUTOR_STT_DIARIZATION"
_TRUE = frozenset({"1", "true", "yes", "on"})
_FALSE = frozenset({"0", "false", "no", "off"})

# ChatMessage.extra key on worker-written notes (shared homework, a page answer
# the child also said aloud). Imported by agent.py so both share one constant.
WORKER_NOTE_KEY = "open_tutor_note"

# Extra keys that mark worker-injected messages (never pruned as side chatter).
PROTECTED_EXTRA_KEYS = (WORKER_NOTE_KEY, SCREEN_EXTRA_KEY)

_SPEAKER_ID_RE = re.compile(r"^[A-Za-z0-9]{1,8}$")
_SPEAKER_TAG_RE = re.compile(r"\[Speaker [A-Za-z0-9]{1,8}\]\s*")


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


def strip_speaker_tags(text: str) -> str:
    """Remove ``[Speaker N] `` annotations before passing child text to the Screen
    or ``PageAnswers`` (whose numeric heuristic would otherwise read the speaker
    number as a spoken digit)."""
    return _SPEAKER_TAG_RE.sub("", text).strip()


def _clean_speaker_id(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or not _SPEAKER_ID_RE.fullmatch(text):
        return None
    return text


def _match_segments_in_text(
    segments: list[tuple[str | None, str]], message_text: str
) -> list[tuple[str | None, int]]:
    """Return ``(speaker_id, char_offset)`` for buffered segments that actually
    appear in ``message_text`` in order.

    Drops stale segments left behind when a previous turn skipped
    ``on_user_turn_completed`` (for example talking over an uninterruptible
    greeting) instead of merging them into the next turn.
    """
    haystack = message_text.casefold()
    matched: list[tuple[str | None, int]] = []
    cursor = 0
    for sid, seg_text in segments:
        needle = seg_text.strip().casefold()
        if not needle:
            continue
        pos = haystack.find(needle, cursor)
        if pos == -1:
            continue
        matched.append((sid, pos))
        cursor = pos + len(needle)
    return matched


class SpeakerTurnTracker:
    """Captures per-segment ``speaker_id`` values from STT and annotates turns for the LLM."""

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
        """Annotate ``new_message`` in place with ``[Speaker N]`` tags for the LLM.

        Consumes buffered segments for the completed turn, keeping only segments
        whose text appears in ``new_message`` (dropping stale segments from
        skipped hooks). Never discards or rewrites transcript words. Returns a
        privacy-safe summary dict (speaker IDs and counts only, never transcript
        text) when tags were applied, or ``None`` otherwise.
        """
        segments = self._segments
        self._segments = []
        if not segments:
            return None

        text_idx = next(
            (i for i, part in enumerate(new_message.content) if isinstance(part, str)),
            None,
        )
        if text_idx is None:
            return None
        message_text = new_message.content[text_idx]

        matched = _match_segments_in_text(segments, message_text)
        distinct: list[str] = []
        for sid, _ in matched:
            if sid is not None and sid not in distinct:
                distinct.append(sid)
        if not distinct:
            return None

        if len(distinct) == 1:
            new_message.content[text_idx] = f"[Speaker {distinct[0]}] {message_text}"
        else:
            # Insert [Speaker N] tags in place at speaker-change boundaries so
            # every word of LiveKit's transcript is preserved verbatim.
            boundaries: list[tuple[int, str]] = []
            last_sid: str | None = None
            for sid, offset in matched:
                if sid is not None and sid != last_sid:
                    boundaries.append((offset, sid))
                    last_sid = sid
            annotated = message_text
            for offset, sid in reversed(boundaries):
                annotated = f"{annotated[:offset]}[Speaker {sid}] {annotated[offset:]}"
            new_message.content[text_idx] = annotated

        return {"speakers": distinct, "speakers_seen_total": len(self.speakers_seen)}


def _is_prunable_user_message(item: Any) -> bool:
    if getattr(item, "type", None) != "message" or getattr(item, "role", None) != "user":
        return False
    extra = getattr(item, "extra", None)
    if isinstance(extra, dict) and any(k in extra for k in PROTECTED_EXTRA_KEYS):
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
