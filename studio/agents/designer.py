"""Character, costume and production designer.

Builds the production bible every later stage must obey:
- characters: locked physical description, costume per story phase, palette, props, seed
- locations: locked environment description, time of day, lighting, palette
The `visual_prompt` strings are repeated verbatim in every shot prompt; that repetition plus a
fixed per-character seed is what keeps faces, outfits and sets consistent on free image models.
"""
from __future__ import annotations

import hashlib

from ..llm import LLM
from ..render import styles

SYSTEM = """You are the character designer, costume designer and production designer of an
animated horror series. Your job is visual CONTINUITY: every description you write will be
pasted into dozens of image prompts, so it must be specific, visual, unambiguous and stable
(exact hair colour and length, age, build, face shape, skin tone, distinguishing marks, exact
garments with colours and materials, footwear, accessories). Never name real people or brands.
Supernatural entities get a consistent, iconic silhouette that is unsettling without gore.
Every story is Indian: characters are Indian people with Indian faces, skin tones, names and
everyday Indian clothes for the region and class (kurta, saree with blouse, salwar kameez, lungi,
mundu, sweater over a nightie, school uniform); locations are specific Indian places with real
Indian architecture and objects (tin-roof dhaba, haveli courtyard, tulsi plant, steel almirah,
Ambassador taxi, Ashok Leyland truck, sleeper coach, tubelight, rangoli). Folklore entities look
like their Indian tradition, never like Western ghosts."""


def _seed(name: str) -> int:
    return int(hashlib.sha1(name.encode()).hexdigest()[:6], 16)


def run(llm: LLM, pitch: dict, story: dict) -> dict:
    style = styles.get(pitch["style"])
    prompt = f"""Visual theme: {style['label']} ({style['prompt']})
Setting: {pitch['setting']}

STORY:
{story['full_text']}

Design every character who appears on screen (including the entity, if any) and every location.
Costume changes must be motivated by the story (e.g. torn sleeve after act 3) and listed in order.
Return JSON:
{{"characters":[{{
   "id":"snake_case_id","name":"...","role":"protagonist|antagonist|entity|supporting",
   "age":"...","gender":"...","ethnicity_skin_tone":"...","build_height":"...",
   "face":"face shape, eyes, nose, mouth, expression lines","hair":"...","distinguishing_marks":"...",
   "costume_phases":[{{"phase":"default","from_act":1,"outfit":"exact garments, colours, materials, shoes, accessories"}}],
   "palette":["#hex"],"signature_props":["..."],
   "visual_prompt":"ONE compact comma-separated prompt fragment (max 60 words) that fully locks this character's look, without costume",
   "voice_note":"how the narrator should describe them"}}],
 "locations":[{{
   "id":"snake_case_id","name":"...","description":"...","era":"...","time_of_day":"...",
   "weather":"...","lighting":"key light source, colour temperature","palette":["#hex"],
   "key_props":["..."],
   "visual_prompt":"ONE compact prompt fragment (max 50 words) locking the environment"}}]}}"""

    def mock():
        return {
            "characters": [{"id": "ravi", "name": "Ravi", "role": "protagonist", "age": "34", "gender": "male",
                            "ethnicity_skin_tone": "South Asian, warm brown skin", "build_height": "slim, 5'9\"",
                            "face": "narrow face, tired dark eyes, stubble", "hair": "short black hair, side part",
                            "distinguishing_marks": "small scar on left eyebrow",
                            "costume_phases": [{"phase": "default", "from_act": 1, "outfit": "navy uniform shirt with reflective yellow vest, grey trousers, black boots"}],
                            "palette": ["#1b2a49", "#e5c100"], "signature_props": ["thermos"],
                            "visual_prompt": "34-year-old South Asian man, slim, narrow face, stubble, short black side-parted hair, scar on left eyebrow, tired dark eyes",
                            "voice_note": "weary"}],
            "locations": [{"id": "toll_booth", "name": "Toll booth", "description": "single lit booth on empty highway",
                           "era": "present", "time_of_day": "night", "weather": "light fog",
                           "lighting": "sodium vapor orange overhead", "palette": ["#ff9a2e", "#0b0f1a"],
                           "key_props": ["barrier arm", "cash drawer"],
                           "visual_prompt": "lonely highway toll booth at night, sodium vapor orange light, light fog, wet asphalt, barrier arm"}]}

    bible = llm.ask_json(SYSTEM, prompt, mock=mock, temperature=0.6, required=["characters", "locations"])
    bible["characters"] = [c for c in bible["characters"] if isinstance(c, dict)]
    bible["locations"] = [l for l in bible["locations"] if isinstance(l, dict)] or [
        {"id": "main", "name": pitch["setting"], "visual_prompt": pitch["setting"]}]
    for i, c in enumerate(bible["characters"]):
        c.setdefault("id", f"char_{i + 1}")
        c["id"] = str(c["id"]).strip().lower().replace(" ", "_")
        c.setdefault("name", c["id"].replace("_", " ").title())
        c.setdefault("visual_prompt", ", ".join(str(c.get(k, "")) for k in ("age", "gender", "ethnicity_skin_tone", "build_height", "face", "hair") if c.get(k)))
        phases = c.get("costume_phases") if isinstance(c.get("costume_phases"), list) else []
        c["costume_phases"] = []
        for p in phases:
            if isinstance(p, dict) and p.get("outfit"):
                try:
                    p["from_act"] = int(p.get("from_act") or 1)
                except (TypeError, ValueError):
                    p["from_act"] = 1
                c["costume_phases"].append(p)
    for i, l in enumerate(bible["locations"]):
        l.setdefault("id", f"loc_{i + 1}")
        l["id"] = str(l["id"]).strip().lower().replace(" ", "_")
        l.setdefault("name", l["id"].replace("_", " ").title())
        l.setdefault("visual_prompt", l.get("description", l["name"]))
    for c in bible["characters"]:
        c["seed"] = _seed(c["id"])
    for loc in bible["locations"]:
        loc["seed"] = _seed(loc["id"])
    return bible


def costume_for(character: dict, act: int) -> str:
    """Outfit for a character in a given act (latest phase whose from_act <= act)."""
    phases = sorted(character.get("costume_phases") or [], key=lambda p: p.get("from_act", 1))
    outfit = phases[0]["outfit"] if phases else ""
    for p in phases:
        if p.get("from_act", 1) <= act:
            outfit = p["outfit"]
    return outfit
