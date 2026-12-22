"""Narration: one TTS clip per segment (free edge-tts), with word timings for captions."""
from __future__ import annotations

import asyncio
from pathlib import Path

from ..core import MOCK, ffmpeg, probe_duration

TICKS = 1e7


async def _tts(text: str, voice: str, rate: str, pitch: str, out: Path) -> list[dict]:
    import edge_tts

    com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    words = []
    with open(out, "wb") as f:
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                s = chunk["offset"] / TICKS
                words.append({"text": chunk["text"], "start": s, "end": s + chunk["duration"] / TICKS})
    return words


def synth(text: str, out: Path, voice: str, cfg: dict, rate: str | None = None) -> dict:
    """Returns {"path", "duration", "words"}."""
    out.parent.mkdir(parents=True, exist_ok=True)
    if MOCK:
        dur = max(len(text.split()) / 2.4, 1.0)
        ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{dur:.2f}", str(out)])
        words, t = [], 0.0
        for w in text.split():
            words.append({"text": w, "start": t, "end": t + 0.38})
            t += dur / max(len(text.split()), 1)
        return {"path": str(out), "duration": dur, "words": words}
    last = None
    for _ in range(3):
        try:
            words = asyncio.run(_tts(text, voice, rate or cfg["rate"], cfg["pitch"], out))
            if out.stat().st_size > 0:
                return {"path": str(out), "duration": probe_duration(out), "words": words}
        except Exception as exc:  # noqa: BLE001 - edge-tts raises assorted network errors
            last = exc
    backup = "en-US-GuyNeural" if voice != "en-US-GuyNeural" else "en-US-ChristopherNeural"
    try:  # an occasional voice id is withdrawn; one retry with a stock voice
        words = asyncio.run(_tts(text, backup, rate or cfg["rate"], cfg["pitch"], out))
        if out.stat().st_size > 0:
            return {"path": str(out), "duration": probe_duration(out), "words": words}
    except Exception as exc:  # noqa: BLE001
        last = exc
    raise RuntimeError(f"voice: edge-tts failed for voice {voice} (and backup {backup}): {last}")
