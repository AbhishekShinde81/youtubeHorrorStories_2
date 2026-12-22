"""Review manager: scores the whole package before anything is rendered, and blocks or
sends back for revision anything that would hurt retention or break YouTube policy."""
from __future__ import annotations

from ..llm import LLM, as_bool

SYSTEM = """You are the head of content review for a horror YouTube channel with millions of
subscribers. You are strict. You judge like a viewer who scrolls away at the first boring
second, and like a YouTube policy reviewer. YouTube demonetises content that is repetitive or
template-like, or that is designed mainly to shock or disgust; it requires that realistic
synthetic media be disclosed; it removes content with graphic violence against real people or
minors. Score honestly: 8+ only if you would personally share it.
Calibration: a competent but forgettable story is a 5-6. Generic settings ("an old house", "a
small town"), a monster that gets explained, a twist you saw coming, a slow first paragraph, or
sentences that sound AI-written ("a chill ran down my spine", "little did I know") each cap the
relevant criterion at 6. Most first drafts should be sent back with notes."""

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

    r = llm.ask_json(SYSTEM, prompt, mock=mock, temperature=0.2, required=["scores"], strong=True)
    scores = {}
    for k, v in (r.get("scores") or {}).items():
        try:
            scores[k] = float(v)
        except (TypeError, ValueError):
            pass
    r["scores"] = scores
    if scores:
        r["overall"] = round(sum(scores.values()) / len(scores), 2)
    else:
        try:
            r["overall"] = float(r.get("overall", 0))
        except (TypeError, ValueError):
            r["overall"] = 0.0
    r["blocking_policy_issue"] = as_bool(r.get("blocking_policy_issue"))
    if not isinstance(r.get("notes"), list):
        r["notes"] = [str(r.get("notes"))] if r.get("notes") else []
    return r
