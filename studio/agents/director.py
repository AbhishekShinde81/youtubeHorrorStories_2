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
visual (what the camera SEES), never abstract emotions. Every story is set in India: each shot
names at least one concrete Indian detail of the place (signboard in the local script, steel
utensils, a calendar of a god on the wall, a rickshaw, a peepal tree), never generic Western sets."""

CAMERA_MOVES = ["slow_push_in", "slow_pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down",
                "handheld", "static_breathing", "snap_zoom", "dutch_drift"]


def shots(llm: LLM, config: dict, pitch: dict, story: dict, bible: dict) -> list[dict]:
    style = styles.get(pitch["style"])
    secs = "2-5" if config["channel"]["format"] == "short" else ("5-8" if config["channel"]["target_minutes"] >= 7 else "4-7")  # ~35 pictures: fits the free image allowance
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
    """Cold open for the first 3-5 seconds: two flash cuts of the scariest frames, then one spoken
    line (ideally the threat itself, in its own voice) and a red on-screen line. Three candidates
    are written and scored; the best one wins."""
    key = [s for s in shot_list if s.get("key")] or shot_list[-3:]
    lines = [d["speaker"] + ': "' + d["line"] + '"' for d in story.get("dialogue") or []]
    prompt = f"""Logline: {pitch['logline']}
Rule: {pitch.get('rule_or_mystery', '')}
Twist (do NOT reveal): {pitch['twist']}
Spoken lines in the story: {lines}
Key shots: {[{k: s[k] for k in ('n', 'visual', 'narration')} for s in key][:10]}

Write 3 DIFFERENT cold opens for the first 3-5 seconds, then score each 1-10 for "would a
scrolling viewer stop and stay". Proven patterns, use one per candidate:
- the threat speaks: one of the story's spoken lines, in the threat's voice (strongest)
- the rule as a warning: "If someone calls your name twice at night... don't answer."
- an impossible detail stated flatly: "My grandmother died in March. She called me last night."
Rules: spoken line max 14 words; on-screen text max 4 words, a warning or a question, not the
same words as the line; "flash_shots" = 2 key shot numbers (the most frightening images, shown
for half a second each before the line); never reveal the twist.
"speaker" is "narrator" or the exact speaker name from the spoken lines above.
Also a one-sentence "bridge" spoken right after the title that states the rule or the stakes
and opens a loop (e.g. "In my grandmother's village, there is only one rule after dark.").
Return JSON: {{"candidates":[{{"line":"...","speaker":"narrator","overlay_text":"...","source_shot":<n>,
"flash_shots":[<n>,<n>],"visual":"...","bridge":"...","score":0}}]}}"""

    def mock():
        return {"candidates": [{"line": "Every seven minutes, one of them disappears.", "speaker": "narrator",
                                "overlay_text": "DON'T COUNT THEM", "source_shot": key[0]["n"],
                                "flash_shots": [s["n"] for s in key[:2]], "visual": key[0]["visual"],
                                "bridge": "It started on my third night shift.", "score": 8}]}

    res = llm.ask_json(HOOK_SYSTEM, prompt, mock=mock, temperature=0.8, required=["candidates"])
    cands = [c for c in res.get("candidates") or [] if isinstance(c, dict) and str(c.get("line", "")).strip()]
    if not cands:
        raise ValueError("no usable cold open")

    def score(c):
        try:
            return float(c.get("score") or 0)
        except (TypeError, ValueError):
            return 0.0
    h = max(cands, key=score)
    h.setdefault("overlay_text", "")
    h.setdefault("bridge", "It started like any other night.")
    h.setdefault("visual", key[0]["visual"])
    h["camera_move"] = "snap_zoom"
    h.setdefault("sfx", "horror stinger")
    speakers = {d["speaker"] for d in story.get("dialogue") or []}
    if h.get("speaker") not in speakers:
        h["speaker"] = "narrator"
    known = {s["n"] for s in shot_list}
    flash = [n for n in (h.get("flash_shots") or []) if isinstance(n, int) and n in known][:2]
    h["flash_shots"] = flash or [s["n"] for s in key[:2]]
    src = next((s for s in shot_list if s["n"] == h.get("source_shot")), key[0])
    h.update(location_id=src["location_id"], characters=src["characters"], act=src["act"],
             framing="close-up", lens="35mm", lighting=src["lighting"], key=True)
    return h
