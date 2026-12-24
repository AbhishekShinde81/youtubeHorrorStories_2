"""Packaging: title, thumbnail concept, description with chapters, tags, pinned-comment draft."""
from __future__ import annotations

from ..llm import LLM

SYSTEM = """You are a YouTube packaging strategist for an Indian horror channel watched mostly by
Indians living in the USA. Titles: under 60 characters, in English, shaped person + ordinary Indian
situation + place, with the place in the first 50 characters (e.g. "Couple's Night Bike Ride
Through a Sikkim Jungle", "My Nani's Rule About the Well in Bihar"). Curiosity gap, no lies, no ALL
CAPS sentences, never "real story" or "true story" (our stories are fiction).
Thumbnails: ONE large frightened Indian face (about a third of the frame, eyes lit, bright skin),
ONE clear threat behind or beside it (eyes, hands, a silhouette; low gore), and ONE Indian object
that sets the place (bridal jewellery, a truck, an Ambassador car, a railway platform, a temple
bell), blue-teal night or red glow. Text 2-5 words that ADD to the title, plus the place name
(state or region, one word) for a road-sign plate. Descriptions: first 2 lines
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
  "thumbnail":{{"text":"2-5 WORDS","place":"ONE WORD, e.g. ODISHA","focal":"the frightened face: who, emotion, lighting",
     "threat":"what is behind or beside them","indian_object":"one object that says where we are",
     "character_ids":["..."],"location_id":"...","text_side":"left|right"}},
  "description_intro":"2 lines that hook",
  "description_teaser":"3-4 sentences, no spoilers",
  "chapter_titles":["one per act, 2-4 words"],
  "tags":["15 tags"],"hashtags":["#horrorstories","#..."],
  "pinned_comment":"question that invites comments"}}"""

    def mock():
        return {"title": "The Car That Came Back Every 7 Minutes", "alt_titles": [],
                "thumbnail": {"text": "ONE LESS", "place": "KERALA", "focal": "terrified face lit orange",
                              "threat": "pale hand on the shoulder", "indian_object": "toll booth with a Malayalam signboard", "character_ids": [bible['characters'][0]['id']],
                              "location_id": bible['locations'][0]['id'], "text_side": "right"},
                "description_intro": "Every seven minutes, the same car. Every time, one fewer passenger.",
                "description_teaser": "A night shift that never ends.", "chapter_titles": [a["name"] for a in story["acts"]],
                "tags": ["horror"], "hashtags": ["#horrorstories"], "pinned_comment": "Would you have opened the gate?"}

    pack = llm.ask_json(SYSTEM, prompt, mock=mock, temperature=0.8, required=["title", "thumbnail"])
    t = pack["thumbnail"] if isinstance(pack.get("thumbnail"), dict) else {}
    t.setdefault("text", " ".join(pack["title"].split()[:3]))
    t.setdefault("focal", pitch["logline"])
    t.setdefault("character_ids", [])
    t.setdefault("threat", "")
    t.setdefault("indian_object", "")
    t["place"] = str(t.get("place") or "").upper().split(",")[0][:14].strip()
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
