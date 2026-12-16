"""Review manager: scores the whole package before anything is rendered, and blocks or
sends back for revision anything that would hurt retention or break YouTube policy."""
from __future__ import annotations

from ..llm import LLM

SYSTEM = """You are the head of content review for a horror YouTube channel with millions of
subscribers. You are strict. You judge like a viewer who scrolls away at the first boring
second, and like a YouTube policy reviewer. YouTube demonetises content that is repetitive or
template-like, or that is designed mainly to shock or disgust; it requires that realistic
synthetic media be disclosed; it removes content with graphic violence against real people or
minors. Score honestly: 8+ only if you would personally share it."""

CRITERIA = ["hook_first_3_seconds", "originality", "escalation_and_pacing", "clarity_when_narrated",
            "character_believability", "twist_and_ending", "visual_storytelling", "title_thumbnail_potential",
            "policy_safety"]


def review(llm: LLM, pitch: dict, story: dict, hook: dict, shots: list[dict], history: dict) -> dict:
    prompt = f"""PITCH: {pitch}
COLD OPEN: {hook}
STORY:
{story['full_text']}
SHOT COUNT: {len(shots)}; key shots: {[s['visual'] for s in shots if s.get('key')][:10]}
RECENT CHANNEL PREMISES: {(history.get('premises') or [])[-15:]}

Score each criterion 0-10: {CRITERIA}.
"policy_safety" must be below 5 if anything needs to change for YouTube policy.
Give at most 6 concrete, actionable revision notes, each naming the paragraph or moment.
Return JSON: {{"scores":{{"criterion":0}},"overall":0.0,"blocking_policy_issue":false,
"notes":["..."],"verdict":"approve|revise"}}"""

    def mock():
        return {"scores": {c: 8 for c in CRITERIA}, "overall": 8.4, "blocking_policy_issue": False,
                "notes": [], "verdict": "approve"}

    r = llm.ask_json(SYSTEM, prompt, mock=mock, temperature=0.2)
    scores = r.get("scores", {})
    if scores:
        r["overall"] = round(sum(float(v) for v in scores.values()) / len(scores), 2)
    return r
