"""Story writer: turns the chosen pitch into a narration-ready story, and revises it from review notes."""
from __future__ import annotations

from ..core import ASSETS
from ..llm import LLM


def examples() -> str:
    """Full scripts of the channel's best episodes (assets/examples/*.txt), shown to the writer."""
    texts = [p.read_text(encoding="utf-8").strip() for p in sorted((ASSETS / "examples").glob("*.txt"))]
    if not texts:
        return ""
    return ("\n\nTHE CHANNEL'S BEST EPISODES. Match their voice, rhythm, plainness and spoken lines exactly. "
            "Never reuse their plots, names or images:\n\n" + "\n\n---\n\n".join(texts) + "\n")

SYSTEM = """You are a horror fiction writer for narrated YouTube videos. You write for the EAR:
short sentences, concrete sensory detail, present-feeling tension, no purple prose, no
dialogue tags that are hard to follow when narrated. Every paragraph must raise the stakes or
add a new unsettling detail. Build dread rather than gore: imply, don't describe viscera.
Never reference real people, brands, or real tragedies. No sexual content. No self-harm
instructions. The ending must land in the final two sentences.

What makes a horror narration go viral (follow all of it):
- Specific, not generic: a named place, an exact time ("at 12:07"), a job or ritual the narrator
  knows by heart. Specific details feel true; generic ones feel AI-written.
- A RULE or a promise in the first 30 seconds that the audience knows will be broken.
- Three escalating set-pieces, each scarier and closer than the last. Each ends on a beat that
  makes the listener lean in (a sound, a wrong detail, a line of dialogue).
- Plant a small detail early that the twist pays off, so the ending recontextualises the story.
- Vary rhythm: long sentence to build, then a two-word sentence to hit. Use "..." pauses sparingly.
- At least two short spoken lines of dialogue from the threat; they are the most quotable moments.
- No explaining the monster. The final line is a gut-punch the viewer will repeat in comments.

The channel tells INDIAN horror stories: Indian places, families and words (Dadi, beta, Khoka,
chai, the last local train), used naturally and explained by context, never in a glossary.
Listeners are mostly Indians living in the USA: narrate in clear English, name the place (state and
town) in the first lines, and let small home details (steel tumbler, tubelight hum, temple bell,
power cut) make them feel they are back there.
The story is fiction; never claim it is true or name real people, crimes or disasters.

The channel's best episodes set the bar. Match all of this:
- First person, told like a confession by someone who survived and still isn't safe.
- A culturally specific folk belief or job ritual with one simple rule ("if someone calls your
  name twice at night, don't answer"). The audience learns the rule in the first lines.
- Something TRUSTED turns wrong: a dead mother's voice, a grandmother, a regular passenger, a
  lullaby only the family knew. Love is the bait.
- Characters SPEAK: 4-8 short spoken lines in total from 2-3 people (the threat included). Each
  line is its own short paragraph in double quotes. Different actors voice them, so who speaks
  must be obvious from the sentence before.
- The planted detail is tiny and human (what grandmother always called him), and the reveal is
  one plain sentence: "Because Thakuma never called me Ronu. Only Maa did."
- The rule is spoken within the first 15 seconds. Every act ends on a one-line cliffhanger
  (a sound, a wrong detail, a voice) so nobody clicks away between acts.
- The ending pulls the threat into the present ("It has called twice. And tonight is the third night.").
Example of the voice (never reuse its content):
  I didn't answer. I bit my own hand until it bled... and I didn't answer. In the morning there
  were wet footprints outside the window, leading towards the pond.
  "She will come back for three nights," Thakuma said. "It only stops when someone answers.\""""


def _long_note(words: int) -> str:
    if words < 900:
        return ""
    return (f"\nThis is a LONG episode (~{words} words): a journey with a fresh turn about every 260 words"
            " (a new place on the route, a new clue, a new encounter, a new rule broken), each turn scarier than"
            " the last. Never pad: if a scene does not add dread or a clue, cut it.")


def target_words(config: dict) -> int:
    wpm = config["writer"]["narration_wpm"]
    if config["channel"]["format"] == "short":
        return int(config["channel"]["short_max_seconds"] / 60 * wpm) - 12  # leave room for the hook
    return int(config["channel"]["target_minutes"] * wpm)


OUTLINE_PROMPT = """Before any prose, plan the story as a beat sheet.
Logline: {logline}
Twist: {twist}
Setting: {setting}
Core fear: {core_fear}
Central rule or mystery: {rule}

Return JSON:
{{"rule":"the rule or promise stated early",
  "planted_detail":"the small early detail the twist pays off",
  "set_pieces":["3 escalating scare scenes, one sentence each, each closer to the narrator"],
  "threat_lines":["2-3 short lines the threat says aloud"],
  "twist":"how the planted detail flips the meaning",
  "final_line":"the last sentence of the story"}}"""


def outline(llm: LLM, pitch: dict) -> dict:
    def mock():
        return {"rule": "", "planted_detail": "", "set_pieces": [], "threat_lines": [], "twist": pitch.get("twist", ""),
                "final_line": ""}
    try:
        return llm.ask_json(SYSTEM, OUTLINE_PROMPT.format(
            logline=pitch["logline"], twist=pitch["twist"], setting=pitch["setting"],
            core_fear=pitch["core_fear"], rule=pitch["rule_or_mystery"]),
            mock=mock, required=["set_pieces"], strong=True, attempts=3)
    except Exception as exc:  # the outline only helps; never let it stop the run
        from ..core import log
        log("writer", f"outline skipped: {str(exc)[:120]}")
        return {}


def _prompt(pitch: dict, words: int, plan: dict | None = None) -> str:
    beats = ""
    if plan:
        import json
        beats = "\nFollow this beat sheet (you may improve it):\n" + json.dumps(plan, ensure_ascii=False) + "\n"
    return f"""Write the story.
Logline: {pitch['logline']}
Twist: {pitch['twist']}
Setting: {pitch['setting']}
POV: {pitch['pov']}
Core fear: {pitch['core_fear']}
Central rule or mystery: {pitch['rule_or_mystery']}
Length: {words} words (+/- 10%).{_long_note(words)}
{beats}
Structure in 4 acts: (1) normal world with one wrong detail, (2) escalation, (3) confrontation,
(4) twist and final image. Mark each act. Plain words a 12-year-old understands; no technical
jargon, no lists of sensory adjectives. Every scene must make logical sense when heard once. Act 1 starts mid-moment (no "My name is", no weather
report): the first sentence must already be strange.
List every spoken line in "dialogue" as well, exactly as it appears in the paragraphs.
Return JSON:
{{"working_title":"...",
  "acts":[{{"act":1,"name":"...","paragraphs":["..."]}}],
  "dialogue":[{{"speaker":"character name","line":"the words inside the quotes","threat":false}}],
  "ending_line":"the final sentence"}}"""


def _mock(pitch):
    p = ("I took the night shift at the toll plaza because nothing ever happens there. "
         "At 2:07 a grey sedan rolled through with four passengers. They did not look at me. ")
    return {"working_title": "The 2:07 Sedan", "ending_line": "And the driver was me.",
            "acts": [{"act": i, "name": f"Act {i}", "paragraphs": [p, p]} for i in range(1, 5)]}


def write(llm: LLM, config: dict, pitch: dict) -> dict:
    plan = outline(llm, pitch)
    story = llm.ask_json(SYSTEM + examples(), _prompt(pitch, target_words(config), plan), mock=lambda: _mock(pitch),
                         required=["acts"], strong=True)
    story = _finalise(story)
    if plan:
        story["outline"] = plan
    return story


def revise(llm: LLM, config: dict, pitch: dict, story: dict, notes: list[str]) -> dict:
    prompt = f"""Revise this story using the review notes. Keep what works; fix every note.
Target length: {target_words(config)} words.
REVIEW NOTES:
{chr(10).join('- ' + n for n in notes)}

CURRENT STORY (JSON):
{_dump(story)}

Return the same JSON shape: {{"working_title":"...","acts":[{{"act":1,"name":"...","paragraphs":["..."]}}],
"dialogue":[{{"speaker":"character name","line":"the words inside the quotes","threat":false}}],"ending_line":"..."}}"""
    new = _finalise(llm.ask_json(SYSTEM + examples(), prompt, mock=lambda: story, required=["acts"], strong=True))
    if story.get("outline"):
        new["outline"] = story["outline"]
    return new


def _dump(story):
    import json
    return json.dumps({k: story.get(k) for k in ("working_title", "acts", "dialogue", "ending_line")}, ensure_ascii=False)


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
    lines = []
    for d in story.get("dialogue") or []:
        if isinstance(d, dict) and str(d.get("line", "")).strip() and str(d.get("speaker", "")).strip():
            lines.append({"speaker": str(d["speaker"]).strip(), "line": str(d["line"]).strip().strip('"\u201c\u201d '),
                          "threat": d.get("threat") is True or str(d.get("threat")).lower() == "true"})
    story["dialogue"] = lines
    return story
