"""Showrunner: picks today's visual theme, subgenre and narrator, then runs a pitch room
(5 premises) and chooses the one with the strongest viral hook that the channel hasn't done."""
from __future__ import annotations

import random

from ..llm import LLM
from ..render import styles

SYSTEM = """You are the showrunner of a fast-growing faceless YouTube channel of INDIAN horror stories.
Settings, names, families, food, festivals, jobs and folklore are Indian and specific (a named
district or town, a real-sounding local custom), and the characters talk like real Indian people.
The audience is mostly Indians living in the USA: they want home, told in English, with the
smells, sounds and family rules they grew up with. Every story is Indian in origin, set in India,
with a named state, district or town in the logline. Journeys (road trips, night bike rides,
camping, night buses and trains), rented houses, weddings, hostels and visits to village relatives
do best on this channel.
You know what makes horror stories go viral: a concrete, relatable setting; a specific uncanny
detail in the first sentence; escalating dread; one rule or mystery the viewer wants solved;
and a twist that recontextualises everything. You never copy existing creepypastas, films or
books, and you never use real, identifiable people or real tragedies."""


def pick_style(config: dict, history: dict, rnd: random.Random) -> str:
    weights = {k: v for k, v in config["styles"].items() if k in styles.STYLES and v > 0}
    last = (history.get("styles") or [None])[-1]
    if len(weights) > 1:
        weights.pop(last, None)
    names, w = zip(*weights.items())
    return rnd.choices(names, weights=w, k=1)[0]


def pick_subgenre(config: dict, history: dict, rnd: random.Random) -> str:
    recent = set((history.get("subgenres") or [])[-4:])
    pool = [s for s in config["subgenres"] if s not in recent] or config["subgenres"]
    return rnd.choice(pool)


def run(llm: LLM, config: dict, history: dict, seed: int | None = None) -> dict:
    rnd = random.Random(seed)
    style = pick_style(config, history, rnd)
    subgenre = pick_subgenre(config, history, rnd)
    narrators = config["voice"]["narrators"]
    past = (history.get("premises") or [])[-config["writer"]["history_window"]:]

    prompt = f"""Today's subgenre: {subgenre}
Visual theme of the episode: {styles.get(style)['label']}
Format: {config['channel']['format']} ({'under 60 seconds' if config['channel']['format'] == 'short' else f"about {config['channel']['target_minutes']} minutes narrated"})

Premises the channel ALREADY did (do not repeat or closely resemble):
{chr(10).join('- ' + p for p in past) or '- none yet'}

Available narrator voices:
{chr(10).join(f"- {n['id']}: {n['vibe']}" for n in narrators)}

What wins on this channel: first-person confessions rooted in a specific culture's folklore or
a job ritual, one simple rule the viewer learns early, and something trusted (a parent's voice,
a grandmother, a regular passenger) turning into the threat. Abstract or gimmicky premises
(cursed gadgets, glitching screens) score low.

Unless today's kind says "non-Indian", the story is set in India with Indian characters.
Every story is fiction: never present it as a true account, and never use a real person, a real
crime or a real disaster, even for "recent news" or "personal experience" kinds.
Hard requirement: the threat wears the face, voice or habit of someone the narrator loves or
trusts, and the rule fits in one spoken sentence.

Pitch 5 original premises, score each 1-10 for viral potential (hook strength, relatability,
re-watch twist, title/thumbnail appeal), then choose the best.
Return JSON:
{{"pitches":[{{"logline":"...","twist":"...","score":0}}],
  "chosen":{{"logline":"...","twist":"...","setting":"place + era","pov":"first person | third person",
             "core_fear":"...","rule_or_mystery":"...","narrator_voice":"<voice id>","why_viral":"..."}}}}"""

    def mock():
        return {"pitches": [], "chosen": {
            "logline": "A night-shift toll booth operator notices the same car passing every 7 minutes, each time with one fewer passenger.",
            "twist": "The last passenger is the operator himself.", "setting": "rural highway toll plaza, present day",
            "pov": "first person", "core_fear": "being counted", "rule_or_mystery": "who is disappearing and why",
            "narrator_voice": narrators[0]["id"], "why_viral": "simple countdown hook"}}

    res = llm.ask_json(SYSTEM, prompt, mock=mock, required=["chosen"])
    chosen = res["chosen"]
    for k in ("logline", "twist", "setting", "pov", "core_fear", "rule_or_mystery"):
        chosen.setdefault(k, "")
    if chosen.get("narrator_voice") not in {n["id"] for n in narrators}:
        chosen["narrator_voice"] = narrators[0]["id"]
    return {"style": style, "subgenre": subgenre, **chosen}
