"""Continuity supervisor ("manager/director").

Two passes:
1. Deterministic checks that never need an LLM: unknown character/location ids, narration that
   doesn't cover the story word-for-word, acts out of order, shot lengths out of range.
2. An LLM script-supervisor pass that reads the whole shot list against the bible and returns
   concrete patches (wrong outfit for the act, time of day jumps, prop that vanished, entity shown
   too early, lighting that contradicts the location, a character who can't be there).
Patches are applied automatically and logged in the report.
Image-level continuity (does the keyframe match the character sheet) is in render/keyframes.py.
"""
from __future__ import annotations

import re

from ..llm import LLM
from .designer import costume_for

SYSTEM = """You are a meticulous script supervisor on a horror production. You catch every
continuity error between shots: costume, props, injuries, hair, time of day, weather, lighting,
which characters can physically be present, screen direction, and whether the entity is
revealed too early. You fix errors with the smallest possible change."""


def _norm(t: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", t.lower())


def deterministic(story: dict, bible: dict, shots: list[dict]) -> list[str]:
    issues = []
    char_ids = {c["id"] for c in bible["characters"]}
    loc_ids = {l["id"] for l in bible["locations"]}
    last_act = 0
    by_name = {}
    for c in bible["characters"]:
        by_name[c["name"].lower()] = c["id"]
        by_name[c["name"].split()[0].lower()] = c["id"]
    loc_by_name = {l["name"].lower(): l["id"] for l in bible["locations"]}
    for s in shots:
        s["characters"] = [c if c in char_ids else by_name.get(str(c).lower(), c) for c in s.get("characters", [])]
        if s.get("location_id") not in loc_ids:
            s["location_id"] = loc_by_name.get(str(s.get("location_id")).lower(), s.get("location_id"))
        bad = [c for c in s.get("characters", []) if c not in char_ids]
        if bad:
            issues.append(f"shot {s['n']}: unknown character ids {bad} (removed)")
            s["characters"] = [c for c in s["characters"] if c in char_ids]
        if s.get("location_id") not in loc_ids:
            issues.append(f"shot {s['n']}: unknown location {s.get('location_id')!r} (set to previous)")
            s["location_id"] = shots[max(s["n"] - 2, 0)].get("location_id") if s["n"] > 1 else next(iter(loc_ids))
        if s.get("act", 1) < last_act:
            issues.append(f"shot {s['n']}: act goes backwards ({s['act']} after {last_act})")
        last_act = max(last_act, s.get("act", 1))
        words = len(s["narration"].split())
        if words > 40:
            issues.append(f"shot {s['n']}: narration too long for one shot ({words} words)")
    story_words, shot_words = _norm(story["full_text"]), _norm(" ".join(s["narration"] for s in shots))
    if story_words != shot_words:
        missing = len(story_words) - len(shot_words)
        issues.append(f"narration coverage mismatch: story {len(story_words)} words vs shots {len(shot_words)} "
                      f"({'missing' if missing > 0 else 'extra'} {abs(missing)}). Shot narration is used as the source of truth.")
    return issues


def supervise(llm: LLM, bible: dict, shots: list[dict], hook: dict) -> dict:
    """LLM pass returning patches. Applied in place; returns the report."""
    chars = {c["id"]: c for c in bible["characters"]}
    compact = []
    for s in shots:
        compact.append({"n": s["n"], "act": s["act"], "loc": s["location_id"], "chars": s["characters"],
                        "costumes": {c: costume_for(chars[c], s["act"]) for c in s["characters"] if c in chars},
                        "visual": s["visual"], "lighting": s["lighting"], "narration": s["narration"]})
    prompt = f"""PRODUCTION BIBLE:
characters: {[{k: c[k] for k in ('id', 'name', 'role', 'visual_prompt', 'costume_phases', 'signature_props')} for c in bible['characters']]}
locations: {[{k: l[k] for k in ('id', 'name', 'time_of_day', 'weather', 'lighting', 'key_props')} for l in bible['locations']]}

COLD OPEN: {hook.get('visual')}

SHOT LIST:
{compact}

List every continuity error and a minimal fix. Allowed fields to patch per shot: visual,
lighting, characters, location_id, camera_move. You may also add costume phases to a character
when the story implies an outfit change (e.g. blood, rain-soaked, torn).
Return JSON: {{"errors":[{{"shot":n,"problem":"...","field":"visual","new_value":"..."}}],
"costume_phase_additions":[{{"character_id":"...","phase":"...","from_act":3,"outfit":"..."}}],
"verdict":"pass|fixed"}}"""

    report = llm.ask_json(SYSTEM, prompt, mock={"errors": [], "costume_phase_additions": [], "verdict": "pass"},
                          temperature=0.2, required=["errors"])
    by_n = {s["n"]: s for s in shots}
    allowed = {"visual", "lighting", "characters", "location_id", "camera_move"}
    for e in report.get("errors", []):
        s = by_n.get(e.get("shot"))
        if s and e.get("field") in allowed and e.get("new_value") not in (None, ""):
            s[e["field"]] = e["new_value"]
    for add in report.get("costume_phase_additions", []):
        c = chars.get(add.get("character_id"))
        if c:
            c.setdefault("costume_phases", []).append(
                {"phase": add.get("phase", "change"), "from_act": int(add.get("from_act", 1)), "outfit": add["outfit"]})
    return report
