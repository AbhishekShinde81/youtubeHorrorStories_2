"""Makes the short comparison scene in studio/sample_scene.json with free tools only.

    python -m studio.sample                      # real run (needs the Cloudflare secrets)
    STUDIO_MOCK=1 python -m studio.sample        # offline dry run

Pictures: FLUX.2 klein on Cloudflare with a portrait of each character as reference, or your own
files in assets/sample. Motion: your own clip_NN.mp4 there, else Wan 2.2 on free Hugging Face Spaces. Voice: Kokoro."""
from __future__ import annotations

import sys
from pathlib import Path

from .core import ASSETS, MOCK, ROOT, load_config, log, new_run_dir, read_json, write_json
from . import preflight
from .llm import LLM
from .render import assemble, audio, hf_motion, images, kokoro_voice, motion, styles, visuals, voice

SIZE = (1920, 1080)
PAUSE = 0.55


def own_picture(n: int) -> Path | None:
    return next((p for ext in ("png", "jpg", "jpeg", "webp")
                 if (p := ASSETS / "sample" / f"shot_{n:02d}.{ext}").exists()), None)


def own_clip(n: int) -> Path | None:
    p = ASSETS / "sample" / f"clip_{n:02d}.mp4"
    return p if p.exists() else None


def pictures(scene: dict, bible: dict, cfg: dict, run_dir: Path) -> None:
    budget = images.Budget(0)
    needed = {c for s in scene["shots"] if not own_picture(s["n"]) for c in s["characters"]}
    for c in bible["characters"]:
        if c["id"] in needed:
            prompt = (f"{styles.get(scene['style'])['prompt']}, head and shoulders portrait, neutral expression, "
                      f"{c['visual_prompt']}, wearing {c['outfit']}, plain dark background, no text")
            c["portrait_image"] = str(images.generate(prompt, run_dir / "characters" / f"{c['id']}.jpg", cfg,
                                                      (1024, 1024), c["seed"], budget=budget))
    llm = LLM(load_config()["llm"])
    for s in scene["shots"]:
        out = run_dir / "keyframes" / f"shot_{s['n']:02d}.jpg"
        mine = own_picture(s["n"])
        if mine:
            out.parent.mkdir(parents=True, exist_ok=True)
            images.fit_to_frame(mine, out, SIZE)
            s["image"] = str(out)
            log("pictures", f"shot {s['n']}: using your {mine.name}")
        else:
            s["image"] = visuals.keyframe(llm, s, bible, scene["style"], cfg, out, SIZE, budget)["image"]


def narrate(s: dict, vcfg: dict, run_dir: Path) -> dict:
    if MOCK:
        return voice.synth(s["narration"], run_dir / "voice" / f"{s['n']:02d}.mp3", "", {})
    who = "whisper" if s.get("voice") == "whisper" else "narrator"
    return kokoro_voice.synth(s["narration"], run_dir / "voice" / f"{s['n']:02d}.wav", vcfg[who], vcfg["speed"])


def main() -> int:
    config = load_config()
    scene = read_json(ROOT / "studio" / "sample_scene.json")
    if not MOCK:
        try:
            preflight.run_sample(config)
        except preflight.PreflightError as exc:
            log("preflight", str(exc))
            return 1
    cfg = {**config["image"], "cloudflare": {**config["image"]["cloudflare"],
                                             "model": config["image"]["cloudflare"]["reference_model"]}}
    run_dir = new_run_dir()
    bible = {"characters": [{**c, "costume_phases": [{"from_act": 1, "outfit": c["outfit"]}]} for c in scene["characters"]],
             "locations": [{**scene["location"], "seed": 1}]}
    segs, t = scene["shots"], 0.0
    for s in segs:
        s.update(location_id=scene["location"]["id"], act=1, key=False, ambience=scene["ambience"], size=SIZE)
        s.update({k: v for k, v in narrate(s, config["voice"]["kokoro"], run_dir).items() if k != "path"} |
                 {"audio": str(next((run_dir / "voice").glob(f"{s['n']:02d}.*")))})
        s["duration"] += PAUSE if s is not segs[-1] else 2.0
        s["start"], t = t, t + s["duration"]
    log("sample", f"{len(segs)} shots, {t:.1f} s")
    pictures(scene, bible, cfg, run_dir)

    ai: dict[int, Path] = {s["n"]: p for s in segs if (p := own_clip(s["n"]))}
    if not MOCK:
        animator = hf_motion.SpaceAnimator(config["motion"]["hf_space"])
        log("motion", "using your Hugging Face account" if animator.token else "no HF_TOKEN secret: using the small anonymous allowance")
        (run_dir / "ai_clips").mkdir()
        try:
            for s in sorted((s for s in segs if s["n"] not in ai), key=lambda x: x["motion_priority"]):
                ai[s["n"]] = animator.animate(Path(s["image"]), s["motion_prompt"], s["duration"],
                                              run_dir / "ai_clips" / f"shot_{s['n']:02d}.mp4")
        except hf_motion.Exhausted as exc:
            log("motion", f"{exc}; the other shots use camera moves")

    clips = []
    (run_dir / "clips").mkdir()
    fps, grain = config["video"]["fps"], config["video"]["film_grain"]
    for s in segs:
        out = run_dir / "clips" / f"{s['n']:02d}.mp4"
        if s["n"] in ai:
            motion.fit_clip(ai[s["n"]], out, s["duration"], SIZE, fps, scene["style"], False, grain, smooth=True)
        else:
            motion.kenburns(Path(s["image"]), out, s["duration"], s["camera_move"], SIZE, fps, scene["style"], False, grain)
        clips.append(out)
    mix = audio.build(config, segs, run_dir)
    ass = assemble.captions_ass(segs, run_dir / "captions.ass", SIZE, scene["style"], 5, None)
    final = assemble.finalize(clips, mix, ass, run_dir / "final.mp4", config)
    visuals.storyboard(segs, run_dir, scene["title"])
    write_json(run_dir / "sample.json", {"ai_motion_shots": sorted(ai), "seconds": round(t, 1), "shots": segs})
    log("sample", f"done: {final} | real AI motion in {len(ai)} of {len(segs)} shots")
    return 0


if __name__ == "__main__":
    sys.exit(main())
