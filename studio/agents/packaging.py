"""Packaging: title, thumbnail concept, description with chapters, tags, pinned-comment draft."""
from __future__ import annotations

from ..llm import LLM

SYSTEM = """You are a YouTube packaging strategist for horror. Titles: under 60 characters,
curiosity gap, concrete noun, no clickbait lies, no ALL CAPS sentences. Thumbnails: ONE clear
focal subject (a face with a strong emotion or the entity half-revealed), high contrast,
2-4 words of text that ADD to the title instead of repeating it. Descriptions: first 2 lines
hook the reader (they show in search), then a short teaser, chapters, credits, hashtags."""


def run(llm: LLM, config: dict, pitch: dict, story: dict, bible: dict, hook: dict) -> dict:
    prompt = f"""Channel: {config['channel']['name']}
Logline: {pitch['logline']}
Twist (never reveal): {pitch['twist']}
Working title: {story['working_title']}
Cold open line: {hook['line']}
Characters: {[(c['id'], c['name'], c['role']) for c in bible['characters']]}
Locations: {[(l['id'], l['name']) for l in bible['locations']]}
Acts: {[a['name'] for a in story['acts']]}

Return JSON:
{{"title":"...","alt_titles":["...","..."],
  "thumbnail":{{"text":"2-4 WORDS","focal":"what fills the frame, emotion, composition",
     "character_ids":["..."],"location_id":"...","text_side":"left|right"}},
  "description_intro":"2 lines that hook",
  "description_teaser":"3-4 sentences, no spoilers",
  "chapter_titles":["one per act, 2-4 words"],
  "tags":["15 tags"],"hashtags":["#horrorstories","#..."],
  "pinned_comment":"question that invites comments"}}"""

    def mock():
        return {"title": "The Car That Came Back Every 7 Minutes", "alt_titles": [],
                "thumbnail": {"text": "ONE LESS", "focal": "terrified face lit orange", "character_ids": [bible['characters'][0]['id']],
                              "location_id": bible['locations'][0]['id'], "text_side": "right"},
                "description_intro": "Every seven minutes, the same car. Every time, one fewer passenger.",
                "description_teaser": "A night shift that never ends.", "chapter_titles": [a["name"] for a in story["acts"]],
                "tags": ["horror"], "hashtags": ["#horrorstories"], "pinned_comment": "Would you have opened the gate?"}

    pack = llm.ask_json(SYSTEM, prompt, mock=mock, temperature=0.8, required=["title", "thumbnail"])
    t = pack["thumbnail"] if isinstance(pack.get("thumbnail"), dict) else {}
    t.setdefault("text", " ".join(pack["title"].split()[:3]))
    t.setdefault("focal", pitch["logline"])
    t.setdefault("character_ids", [])
    t.setdefault("location_id", bible["locations"][0]["id"])
    pack["thumbnail"] = t
    pack.setdefault("description_intro", pitch["logline"])
    pack.setdefault("description_teaser", "")
    for k in ("tags", "hashtags", "chapter_titles"):
        if not isinstance(pack.get(k), list):
            pack[k] = []
    return pack


def description(config: dict, pack: dict, chapters: list[tuple[float, str]]) -> str:
    def ts(sec: float) -> str:
        sec = int(sec)
        return f"{sec // 60}:{sec % 60:02d}"

    lines = [pack["description_intro"], "", pack["description_teaser"], ""]
    if config["channel"]["format"] == "long" and len(chapters) >= 3:
        lines.append("Chapters")
        lines += [f"{ts(t)} {name}" for t, name in chapters]
        lines.append("")
    lines += [
        "This story is fiction. Narration, visuals and sound were produced with AI tools and edited by the channel.",
        "Music and sound effects: CC0 recordings from Freesound.org.",
        "",
        " ".join(pack.get("hashtags", [])[:5]),
    ]
    return "\n".join(lines)[:4900]
