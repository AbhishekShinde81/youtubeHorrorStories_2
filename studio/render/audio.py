"""Sound design: narration track, per-act music beds, per-location ambience, per-shot SFX,
music ducked under the voice, loudness-normalised for YouTube. All sounds are CC0 from Freesound."""
from __future__ import annotations

import hashlib
import random
import time
from pathlib import Path

import requests

from ..core import ASSETS, MOCK, STATE_DIR, env, ffmpeg, log

CACHE = STATE_DIR / "sound_cache"
MOOD_KEYWORDS = {
    "calm_unease": ["dark ambient drone", "eerie ambient pad", "unsettling ambience music"],
    "rising_tension": ["horror tension build", "suspense drone strings", "creepy tension loop"],
    "terror": ["horror intense drone", "terror dissonant strings", "nightmare horror atmosphere"],
    "aftermath": ["sad dark ambient", "melancholy drone", "haunting piano ambient"],
}


_last_search = [0.0]


def _freesound(query: str, kind: str) -> Path | None:
    key = env("FREESOUND_API_KEY")
    if MOCK or not key or not query:
        return None
    dest = CACHE / kind / (hashlib.sha1(query.lower().encode()).hexdigest()[:16] + ".mp3")
    if dest.exists():
        return dest
    dur = {"sfx": "[0.3 TO 10]", "ambience": "[20 TO 300]", "music": "[30 TO 400]"}[kind]
    wait = 1.1 - (time.time() - _last_search[0])  # Freesound allows 60 requests/minute
    if wait > 0:
        time.sleep(wait)
    _last_search[0] = time.time()
    try:
        r = requests.get("https://freesound.org/apiv2/search/text/", timeout=30,
                         headers={"Authorization": f"Token {key}"},
                         params={"query": query, "filter": f'license:"Creative Commons 0" duration:{dur}',
                                 "fields": "id,name,previews", "sort": "rating_desc" if kind == "music" else "score",
                                 "page_size": 5})
        r.raise_for_status()
        results = r.json().get("results", [])
        if not results:
            return None
        pick = results[0] if kind == "sfx" else random.Random(query).choice(results[:3])
        audio = requests.get(pick["previews"]["preview-hq-mp3"], timeout=60)
        audio.raise_for_status()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(audio.content)
        return dest
    except requests.RequestException as exc:
        log("audio", f"freesound {kind} {query!r} failed: {exc}")
        return None


def _local(kind: str, rnd: random.Random) -> Path | None:
    files = [p for p in (ASSETS / kind).glob("*") if p.suffix.lower() in {".mp3", ".wav", ".ogg", ".m4a"}]
    return rnd.choice(files) if files else None


def build(config: dict, segments: list[dict], run_dir: Path) -> Path:
    """segments: dicts with start, duration, audio (path|None), sfx, ambience, mood, location_id."""
    acfg = config["audio"]
    adir = run_dir / "audio"
    adir.mkdir(parents=True, exist_ok=True)
    total = segments[-1]["start"] + segments[-1]["duration"]
    rnd = random.Random(total)

    # 1. narration: each clip placed at its segment start
    narr_inputs, narr_filters = [], []
    for i, seg in enumerate(s for s in segments if s.get("audio")):
        narr_inputs += ["-i", seg["audio"]]
        narr_filters.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={int(seg['start'] * 1000)}:all=1[n{i}]")
    narration = adir / "narration.wav"
    n = len(narr_filters)
    ffmpeg([*narr_inputs, "-filter_complex",
            ";".join(narr_filters) + ";" + "".join(f"[n{i}]" for i in range(n)) +
            f"amix=inputs={n}:normalize=0:duration=longest,apad=whole_dur={total:.3f}[out]",
            "-map", "[out]", "-t", f"{total:.3f}", str(narration)], "audio-narration")

    layers: list[tuple[Path, float, float, float, bool]] = []  # (file, start, dur, db, loop)

    # 2. music: one bed per contiguous mood block
    blocks, cur = [], None
    for seg in segments:
        mood = seg.get("mood") or "rising_tension"
        if cur and cur["mood"] == mood:
            cur["dur"] += seg["duration"]
        else:
            cur = {"mood": mood, "start": seg["start"], "dur": seg["duration"]}
            blocks.append(cur)
    for b in blocks:
        src = (_freesound(rnd.choice(MOOD_KEYWORDS.get(b["mood"], MOOD_KEYWORDS["rising_tension"])), "music")
               if acfg["music_source"] == "freesound" else _local("music", rnd))
        if src:
            layers.append((src, b["start"], b["dur"], acfg["music_db"], True))

    # 3. ambience per contiguous location block, 4. sfx per segment
    amb_blocks, cur = [], None
    for seg in segments:
        key = seg.get("ambience") or ""
        if cur and cur["q"] == key:
            cur["dur"] += seg["duration"]
        else:
            cur = {"q": key, "start": seg["start"], "dur": seg["duration"]}
            amb_blocks.append(cur)
    for b in amb_blocks:
        src = _freesound(b["q"], "ambience") if acfg["sfx_source"] == "freesound" else None
        if src:
            layers.append((src, b["start"], b["dur"], acfg["ambience_db"], True))
    for seg in segments:
        src = _freesound(seg.get("sfx", ""), "sfx") if acfg["sfx_source"] == "freesound" else None
        if src:
            layers.append((src, seg["start"] + 0.15, min(seg["duration"], 8), acfg["sfx_db"], False))

    # 5. made-here layers that need no download: a low detuned drone under everything (the
    #    "something is wrong" feeling) and a sub-bass hit on every key shot and the cold open
    if acfg.get("synth_drone", True):
        drone, hit = adir / "drone.wav", adir / "hit.wav"
        ffmpeg(["-f", "lavfi", "-i", "sine=f=55:d=30", "-f", "lavfi", "-i", "sine=f=58.3:d=30", "-f", "lavfi",
                "-i", "anoisesrc=c=brown:a=0.3:d=30", "-filter_complex",
                "[0][1]amix=2[s];[2]lowpass=f=120[n];[s][n]amix=2,tremolo=f=0.13:d=0.5,"
                "afade=t=in:d=1,afade=t=out:st=29:d=1[out]", "-map", "[out]", "-ar", "44100", "-ac", "2", str(drone)],
               "audio-drone")
        ffmpeg(["-f", "lavfi", "-i", "sine=f=42:d=2.6", "-af", "afade=t=out:d=2.6,volume=2.2", "-ar", "44100", "-ac", "2",
                str(hit)], "audio-hit")
        layers.append((drone, 0.0, total, acfg.get("drone_db", -22), True))
        for seg in segments:
            if seg.get("key") or seg.get("n") == "hook" or seg.get("flash"):
                layers.append((hit, max(seg["start"] - 0.05, 0), 2.6, acfg.get("hit_db", -6), False))

    beds = adir / "beds.wav"
    if layers:
        ins, fl = [], []
        for i, (src, start, dur, db, loop) in enumerate(layers):
            ins += (["-stream_loop", "-1"] if loop else []) + ["-i", str(src)]
            fade = min(1.5, dur / 3)
            fl.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
                      f"afade=t=in:d={fade:.2f},afade=t=out:st={max(dur - fade, 0):.2f}:d={fade:.2f},"
                      f"volume={db}dB,adelay={int(start * 1000)}:all=1[l{i}]")
        fl.append("".join(f"[l{i}]" for i in range(len(layers))) +
                  f"amix=inputs={len(layers)}:normalize=0:duration=longest,apad=whole_dur={total:.3f}[out]")
        ffmpeg([*ins, "-filter_complex", ";".join(fl), "-map", "[out]", "-t", f"{total:.3f}", str(beds)], "audio-beds")
    else:
        log("audio", "no music/SFX available (no FREESOUND_API_KEY or mock); narration only")
        ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{total:.3f}", str(beds)])

    # 5. duck beds under narration, mix, loudness-normalise
    # a split second of near-silence right before each scare makes the hit land (pattern interrupt)
    dips = [s["start"] for s in segments if s.get("key") and isinstance(s.get("n"), int) and s["start"] > 3]
    gate = "+".join(f"between(t,{t - 0.55:.2f},{t - 0.05:.2f})" for t in dips[:30])
    dip = f"volume='if({gate},0.12,1)':eval=frame," if gate else ""
    mixed = adir / "mix.wav"
    ffmpeg(["-i", str(narration), "-i", str(beds), "-filter_complex",
            f"[0:a]asplit=2[v][sc];[1:a]{dip}anull[bd];[bd][sc]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=450[duck];"
            f"[v][duck]amix=inputs=2:normalize=0,loudnorm=I={acfg['loudness_lufs']}:TP=-1.5:LRA=11[out]",
            "-map", "[out]", "-ar", "48000", str(mixed)], "audio-mix")
    return mixed
