"""Scene-by-scene director: breaks the story into shots and writes the 3-second cold-open hook.

Each shot carries the exact narration it covers (verbatim from the story, so audio and picture
stay in sync), its location, the characters in frame, camera, lighting, the camera move for the
free animator, SFX and ambience cues, and whether it is a key shot."""
from __future__ import annotations

from ..llm import LLM
from ..render import styles

SYSTEM = """You are a horror film director and storyboard artist. You think in shots: framing,
lens, camera move, lighting, blocking, and what is hidden from the viewer. You use classic
horror grammar: negative space, slow push-ins, something in the background out of focus,
reveal on the cut, Dutch angle only at peak dread. Your shot descriptions are concrete and
visual (what the camera SEES), never abstract emotions."""

CAMERA_MOVES = ["slow_push_in", "slow_pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down",
                "handheld", "static_breathing", "snap_zoom", "dutch_drift"]


def shots(llm: LLM, config: dict, pitch: dict, story: dict, bible: dict) -> list[dict]:
    style = styles.get(pitch["style"])
    secs = "2-5" if config["channel"]["format"] == "short" else "4-7"  # ~35 pictures: fits the free image allowance
    chars = ", ".join(f"{c['id']} ({c['name']})" for c in bible["characters"])
    locs = ", ".join(f"{l['id']} ({l['name']})" for l in bible["locations"])
    acts_txt = "\n".join(f"[ACT {a['act']}: {a['name']}]\n" + "\n".join(a["paragraphs"]) for a in story["acts"])
    prompt = f"""Visual theme: {style['label']}
Characters (use ids): {chars}
Locations (use ids): {locs}

STORY BY ACT:
{acts_txt}

Break the ENTIRE story into shots of {secs} seconds of narration each (about 10-17 words; cut on every new image or beat).
A spoken line in double quotes is always a shot of its own (so a different actor can voice it).
Rules:
- "narration" must be copied VERBATIM from the story, in order, covering every word exactly once.
- "characters" lists ids visible in frame ([] for empty/environment shots). Keep the entity
  mostly hidden early (silhouette, reflection, out of focus), and fully shown only at the climax.
- "visual": what the camera sees, 25-45 words, concrete. Mention each visible character's action and expression.
- "camera_move": one of {CAMERA_MOVES}.
- Mark 15-25% of shots "key": true (biggest reveals and scares).
- "sfx": short literal sound-effect search phrase or "" (e.g. "door creak", "distant thunder").
- "ambience": continuous background search phrase (e.g. "night highway wind").
- "music_mood": one of calm_unease, rising_tension, terror, aftermath.
Return JSON: {{"shots":[{{"act":1,"location_id":"...","characters":["id"],"narration":"...",
"visual":"...","framing":"extreme wide|wide|medium|close-up|extreme close-up|POV|insert",
"lens":"e.g. 24mm","lighting":"...","camera_move":"...","key":false,"sfx":"","ambience":"...",
"music_mood":"..."}}]}}"""

    def mock():
        out = []
        for a in story["acts"]:
            for p in a["paragraphs"]:
                out.append({"act": a["act"], "location_id": bible["locations"][0]["id"],
                            "characters": [bible["characters"][0]["id"]], "narration": p,
                            "visual": "operator inside booth watching headlights approach through fog",
                            "framing": "medium", "lens": "35mm", "lighting": "orange overhead",
                            "camera_move": CAMERA_MOVES[len(out) % len(CAMERA_MOVES)], "key": len(out) % 4 == 0,
                            "sfx": "car passing", "ambience": "night wind", "music_mood": "rising_tension"})
        return {"shots": out}

    res = llm.ask_json(SYSTEM, prompt, mock=mock, temperature=0.5, required=["shots"])
    out = [s for s in res["shots"] if isinstance(s, dict) and str(s.get("narration", "")).strip()]
    if not out:
        raise ValueError("director returned no usable shots")
    loc0 = bible["locations"][0]["id"]
    for i, s in enumerate(out, 1):
        s["n"] = i
        try:
            s["act"] = int(s.get("act") or 1)
        except (TypeError, ValueError):
            s["act"] = 1
        s["characters"] = [str(c) for c in (s.get("characters") or []) if c] if isinstance(s.get("characters"), list) else []
        s.setdefault("location_id", loc0)
        s.setdefault("visual", s["narration"])
        for k, v in (("framing", "medium"), ("lens", "35mm"), ("lighting", ""), ("sfx", ""), ("ambience", ""),
                     ("music_mood", "rising_tension")):
            if not isinstance(s.get(k), str):
                s[k] = v
        s["key"] = s.get("key") is True or str(s.get("key")).lower() == "true"
        if s.get("camera_move") not in CAMERA_MOVES:
            s["camera_move"] = "slow_push_in"
    return out


HOOK_SYSTEM = """You are a YouTube retention editor specialised in horror. The first 3 seconds
decide whether a viewer stays. You write cold opens: a flash-forward to the most terrifying
visual of the story plus ONE spoken line that creates an unanswerable question. Never spoil the
twist; tease it."""


def hook(llm: LLM, pitch: dict, story: dict, bible: dict, shot_list: list[dict]) -> dict:
    key = [s for s in shot_list if s.get("key")] or shot_list[-3:]
    prompt = f"""Logline: {pitch['logline']}
Twist (do NOT reveal): {pitch['twist']}
Key shots: {[{k: s[k] for k in ('n', 'visual', 'narration')} for s in key][:8]}

Write the cold open. Rules: spoken line max 12 words (under 3 seconds), on-screen text max
5 words in caps, the visual reuses a key shot's location and characters at its scariest moment.
Also write a one-sentence "bridge" spoken right after the hook that opens a loop
(e.g. "But to understand that night, you need to know about the rule.").
Return JSON: {{"line":"...","overlay_text":"...","source_shot":<n>,"visual":"...","camera_move":"snap_zoom",
"sfx":"...","bridge":"..."}}"""

    def mock():
        return {"line": "Every seven minutes, one of them disappears.", "overlay_text": "DON'T COUNT THEM",
                "source_shot": key[0]["n"], "visual": key[0]["visual"], "camera_move": "snap_zoom",
                "sfx": "horror stinger", "bridge": "It started on my third night shift."}

    h = llm.ask_json(HOOK_SYSTEM, prompt, mock=mock, temperature=0.8, required=["line"])
    h.setdefault("overlay_text", "")
    h.setdefault("bridge", "It started like any other night.")
    h.setdefault("visual", key[0]["visual"])
    h.setdefault("camera_move", "snap_zoom")
    src = next((s for s in shot_list if s["n"] == h.get("source_shot")), key[0])
    h.update(location_id=src["location_id"], characters=src["characters"], act=src["act"],
             framing="close-up", lens="35mm", lighting=src["lighting"], key=True)
    return h
