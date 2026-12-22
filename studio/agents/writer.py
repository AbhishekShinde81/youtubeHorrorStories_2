"""Story writer: turns the chosen pitch into a narration-ready story, and revises it from review notes."""
from __future__ import annotations

from ..llm import LLM

SYSTEM = """You are a horror fiction writer for narrated YouTube videos. You write for the EAR:
short sentences, concrete sensory detail, present-feeling tension, no purple prose, no
dialogue tags that are hard to follow when narrated. Every paragraph must raise the stakes or
add a new unsettling detail. Build dread rather than gore: imply, don't describe viscera.
Never reference real people, brands, or real tragedies. No sexual content. No self-harm
instructions. The ending must land in the final two sentences."""


def target_words(config: dict) -> int:
    wpm = config["writer"]["narration_wpm"]
    if config["channel"]["format"] == "short":
        return int(config["channel"]["short_max_seconds"] / 60 * wpm) - 12  # leave room for the hook
    return int(config["channel"]["target_minutes"] * wpm)


def _prompt(pitch: dict, words: int) -> str:
    return f"""Write the story.
Logline: {pitch['logline']}
Twist: {pitch['twist']}
Setting: {pitch['setting']}
POV: {pitch['pov']}
Core fear: {pitch['core_fear']}
Central rule or mystery: {pitch['rule_or_mystery']}
Length: {words} words (+/- 10%).

Structure in 4 acts: (1) normal world with one wrong detail, (2) escalation, (3) confrontation,
(4) twist and final image. Mark each act.
Return JSON:
{{"working_title":"...",
  "acts":[{{"act":1,"name":"...","paragraphs":["..."]}}],
  "ending_line":"the final sentence"}}"""


def _mock(pitch):
    p = ("I took the night shift at the toll plaza because nothing ever happens there. "
         "At 2:07 a grey sedan rolled through with four passengers. They did not look at me. ")
    return {"working_title": "The 2:07 Sedan", "ending_line": "And the driver was me.",
            "acts": [{"act": i, "name": f"Act {i}", "paragraphs": [p, p]} for i in range(1, 5)]}


def write(llm: LLM, config: dict, pitch: dict) -> dict:
    story = llm.ask_json(SYSTEM, _prompt(pitch, target_words(config)), mock=lambda: _mock(pitch), required=["acts"])
    return _finalise(story)


def revise(llm: LLM, config: dict, pitch: dict, story: dict, notes: list[str]) -> dict:
    prompt = f"""Revise this story using the review notes. Keep what works; fix every note.
Target length: {target_words(config)} words.
REVIEW NOTES:
{chr(10).join('- ' + n for n in notes)}

CURRENT STORY (JSON):
{_dump(story)}

Return the same JSON shape: {{"working_title":"...","acts":[{{"act":1,"name":"...","paragraphs":["..."]}}],"ending_line":"..."}}"""
    return _finalise(llm.ask_json(SYSTEM, prompt, mock=lambda: story, required=["acts"]))


def _dump(story):
    import json
    return json.dumps({k: story[k] for k in ("working_title", "acts", "ending_line")}, ensure_ascii=False)


def _finalise(story: dict) -> dict:
    acts = []
    for i, a in enumerate(story["acts"], 1):
        if isinstance(a, str):
            a = {"act": i, "name": f"Part {i}", "paragraphs": [a]}
        paras = a.get("paragraphs") or a.get("text") or []
        if isinstance(paras, str):
            paras = [p for p in paras.split("\n") if p.strip()]
        acts.append({"act": i, "name": a.get("name") or f"Part {i}", "paragraphs": [str(p) for p in paras]})
    story["acts"] = acts
    story.setdefault("working_title", "Untitled")
    story["full_text"] = "\n\n".join(p for a in story["acts"] for p in a["paragraphs"])
    story["word_count"] = len(story["full_text"].split())
    return story
