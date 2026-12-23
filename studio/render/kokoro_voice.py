"""Kokoro (Apache 2.0) narration on the CPU, no account needed. Kokoro gives no word timings, so
caption timing is spread over each sentence by word length, with trailing silence trimmed."""
from __future__ import annotations

import re
from pathlib import Path

import requests

from ..core import STATE_DIR, log

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
MODELS = STATE_DIR / "kokoro"
SENTENCE_GAP = 0.32
_engine = None


def _load():
    global _engine
    if _engine is None:
        from kokoro_onnx import Kokoro
        MODELS.mkdir(parents=True, exist_ok=True)
        for f in FILES:
            if not (MODELS / f).exists():
                log("voice", f"downloading {f}")
                part = MODELS / (f + ".part")
                with requests.get(BASE + f, stream=True, timeout=120) as r:
                    r.raise_for_status()
                    with open(part, "wb") as fh:
                        for chunk in r.iter_content(1 << 20):
                            fh.write(chunk)
                part.rename(MODELS / f)
        _engine = Kokoro(str(MODELS / FILES[0]), str(MODELS / FILES[1]))
    return _engine


def _timed(sentence: str, start: float, dur: float) -> list[dict]:
    words = sentence.split()
    weights = [len(w) + 2 + (3 if w[-1] in ",.;:?!" else 0) for w in words]
    out, t = [], start
    for w, k in zip(words, weights):
        d = dur * k / sum(weights)
        out.append({"text": w, "start": t, "end": t + d})
        t += d
    return out


def synth(text: str, out: Path, voice: str, speed: float = 0.9) -> dict:
    """Returns {"path", "duration", "words"}, like voice.synth. `out` must end in .wav."""
    import numpy as np
    import soundfile as sf
    engine = _load()
    lang = "en-gb" if voice.startswith("b") else "en-us"
    parts, words, t = [], [], 0.0
    for sentence in re.split(r"(?<=[.?!])\s+", text.strip()):
        audio, rate = engine.create(sentence, voice=voice, speed=speed, lang=lang)
        audio = np.asarray(audio).squeeze()
        dur = len(audio) / rate
        words += _timed(sentence, t, dur)
        gap = np.zeros(int(SENTENCE_GAP * rate), dtype=audio.dtype)
        parts += [audio, gap]
        t += dur + len(gap) / rate
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out, np.concatenate(parts[:-1]), rate)
    return {"path": str(out), "duration": t - SENTENCE_GAP, "words": words}
