"""Narration and character voices: Kokoro (free, on the CPU) with edge-tts as backup, one clip per segment."""
from __future__ import annotations

import asyncio
import re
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


# ---------------------------------------------------------------- casting + Kokoro
# Kokoro (Apache 2.0, runs on the CPU) sounds far more natural than edge-tts. Every spoken line
# in quotes gets its own voice, and threats get an unsettling treatment. edge-tts stays as backup.
FX = {
    "narrator": "highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=150,"
                "equalizer=f=180:t=q:w=1:g=2,equalizer=f=3200:t=q:w=1.2:g=2",
    "character": "highpass=f=90,acompressor=threshold=-20dB:ratio=2.5:attack=5:release=150,aecho=0.8:0.3:25:0.15",
    "elder": "highpass=f=90,aresample=24000,asetrate=24000*0.95,aresample=24000,atempo=1.0526,"
             "acompressor=threshold=-20dB:ratio=2.5,aecho=0.8:0.3:25:0.15",
    "threat": "highpass=f=80,aresample=24000,asetrate=24000*0.93,aresample=24000,atempo=1.075,"
              "aecho=0.8:0.7:70|190:0.35|0.2,acompressor=threshold=-22dB:ratio=3",
}


def _strip_quotes(t: str) -> str:
    return re.sub(r"^[\s\"'\u201c\u201d\u2018\u2019]+|[\s\"'\u201c\u201d\u2018\u2019]+$", "", t)


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", t.lower()).strip()


def speaker_for(narration: str, dialogue: list[dict]) -> dict | None:
    """The dialogue entry this shot speaks, if the shot is (almost) only a quoted line."""
    text = narration.strip()
    if not dialogue or not re.match(r"^[\"\u201c']", text):
        return None
    inner = _norm(_strip_quotes(text))
    for d in dialogue:
        line = _norm(d["line"])
        if line and (inner == line or (len(line) > 8 and (line in inner or inner in line))):
            return d
    return None


def cast(config: dict, bible: dict, story: dict, narrator_edge_id: str) -> dict:
    """Voice ids per role: narrator plus one per speaking character."""
    kcfg = config["voice"].get("kokoro") or {}
    vibe = next((n["vibe"] for n in config["voice"]["narrators"] if n["id"] == narrator_edge_id), "")
    female_narr = "female" in vibe
    cast_ = {"narrator": {"kokoro": kcfg.get("narrator_female" if female_narr else "narrator", "am_onyx"),
                          "edge": narrator_edge_id, "fx": "narrator", "speed": kcfg.get("speed", 0.9)}}
    pools = {"f": list(kcfg.get("female_voices", ["af_bella", "bf_emma", "af_nicole", "bf_isabella"])),
             "m": list(kcfg.get("male_voices", ["bm_george", "am_michael", "bm_lewis", "am_adam"]))}
    used = {cast_["narrator"]["kokoro"]}
    chars = {c.get("name", "").lower(): c for c in bible.get("characters", [])}
    for d in story.get("dialogue") or []:
        name = d["speaker"]
        if name in cast_:
            continue
        c = next((v for k, v in chars.items() if k and (k in name.lower() or name.lower() in k)), {})
        gender = "f" if re.search(r"female|woman|girl|mother|grand(ma|mother)|wife|aunt|sister|lady",
                                  f"{c.get('gender', '')} {name} {c.get('role', '')}", re.I) else "m"
        old = bool(re.search(r"\b([6-9]\d|old|elderly|grand)", f"{c.get('age', '')} {name}", re.I))
        voice = next((v for v in pools[gender] if v not in used), pools[gender][0])
        used.add(voice)
        threat = d.get("threat") or c.get("role") in ("antagonist", "entity")
        edge = ("en-US-AriaNeural" if gender == "f" else "en-GB-RyanNeural")
        cast_[name] = {"kokoro": voice, "edge": edge, "fx": "threat" if threat else ("elder" if old else "character"),
                       "speed": 0.82 if old else 0.9}
    return cast_


def speak(text: str, out_stem: Path, role: dict, config: dict) -> dict:
    """Synthesise one line for a cast role. Returns {"path", "duration", "words"}."""
    vcfg = config["voice"]
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    raw = None
    if vcfg.get("provider") == "kokoro" and not MOCK:
        try:
            from . import kokoro_voice
            raw = kokoro_voice.synth(text, out_stem.with_suffix(".raw.wav"), role["kokoro"], role.get("speed", 0.9))
        except Exception as exc:  # noqa: BLE001 - never lose a run over the voice
            from ..core import log
            log("voice", f"kokoro failed ({str(exc)[:150]}); using edge-tts")
    if raw is None:
        raw = synth(text, out_stem.with_suffix(".raw.mp3"), role["edge"], vcfg)
    if MOCK:
        return raw
    final = out_stem.with_suffix(".wav")
    ffmpeg(["-i", raw["path"], "-af", FX.get(role.get("fx", "narrator"), "anull") + ",loudnorm=I=-18:TP=-2:LRA=7,aresample=44100",
            str(final)], "voice-fx")
    return {"path": str(final), "duration": probe_duration(final) or raw["duration"], "words": raw["words"]}
