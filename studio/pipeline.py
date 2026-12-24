"""Horror Studio: one command produces and publishes one episode.

    python -m studio.pipeline                 # full run (respects the daily/alternate cadence)
    python -m studio.pipeline --force         # ignore cadence
    python -m studio.pipeline --no-upload     # produce only
    python -m studio.pipeline --resume output/20261216_190000   # continue a failed run
    STUDIO_MOCK=1 python -m studio.pipeline --no-upload         # offline dry run, placeholder media

Production unit (each is a module in studio/agents):
  showrunner -> writer -> designer (characters, costumes, locations) -> director (shots + 3s hook)
  -> continuity supervisor -> review manager (revise loop) -> packaging (title, thumb, description)
Render (studio/render): character sheets + location plates -> keyframes (+vision QA) -> narration
  -> motion -> sound design -> captions + final edit -> thumbnail -> storyboard
Publish (studio/publish): YouTube upload with AI disclosure, thumbnail, scheduled publish.
"""
from __future__ import annotations

import os

import argparse
import random
import sys
import traceback
from datetime import date, datetime, timezone
from pathlib import Path

from .agents import continuity, designer, director, packaging, reviewer, showrunner, writer
from .core import MOCK, STATE_DIR, load_config, log, new_run_dir, read_json, resolution, write_json
from . import preflight
from .llm import LLM
from .render import assemble, audio, images, motion, visuals, voice
from .render import thumbnail as thumbnail_mod

HISTORY = STATE_DIR / "history.json"


def find_unfinished(max_age_days: int = 4, long_only: bool = False) -> Path | None:
    """Latest run folder that has saved progress but no finished episode. Finished folders older
    than the newest one are deleted so the CI cache stays small."""
    from .core import OUTPUT_ROOT
    import shutil
    dirs = sorted((d for d in OUTPUT_ROOT.glob("*") if (d / "episode.json").exists()), reverse=True)
    for d in dirs[1:]:
        if (read_json(d / "episode.json", {}) or {}).get("done"):
            shutil.rmtree(d, ignore_errors=True)
    for d in dirs:
        ep = read_json(d / "episode.json", {}) or {}
        try:
            age = (datetime.now(timezone.utc) - datetime.strptime(d.name, "%Y%m%d_%H%M%S").replace(tzinfo=timezone.utc)).days
        except ValueError:
            continue
        if long_only and not ep.get("long"):
            continue
        if not ep.get("done") and ep.get("pitch") and age <= (14 if ep.get("long") else max_age_days):
            return d
    return None


def prune_finished(keep: Path) -> None:
    """Finished episodes from earlier runs are already in their own downloads: remove them so this run's
    download and the saved-progress cache hold only what is still needed."""
    from .core import OUTPUT_ROOT
    import shutil
    for d in OUTPUT_ROOT.glob("*"):
        if d.resolve() != keep.resolve() and (read_json(d / "episode.json", {}) or {}).get("done"):
            shutil.rmtree(d, ignore_errors=True)


def ci_report(title: str, text: str, level: str = "notice") -> None:
    """Show the outcome at the top of the GitHub run page (annotation + job summary)."""
    print(f"::{level} title={title}::{text}", flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"## {title}\n\n{text}\n\n")


def ci_episode_dir(run_dir: Path) -> None:
    """Tell the workflow which folder is this run's episode, so the download holds only that one."""
    env = os.environ.get("GITHUB_ENV")
    if env:
        with open(env, "a", encoding="utf-8") as f:
            f.write(f"EPISODE_DIR={os.path.relpath(run_dir)}\n")


def drop_unfinished_short() -> None:
    """A new story replaces half-made normal episodes. Half-made long episodes are kept (finished on days off)."""
    from .core import OUTPUT_ROOT
    import shutil
    for d in OUTPUT_ROOT.glob("*"):
        ep = read_json(d / "episode.json", {}) or {}
        if (d / "episode.json").exists() and not ep.get("done") and not ep.get("long"):
            log("pipeline", f"new story requested: dropping the unfinished episode in {d.name}")
            shutil.rmtree(d, ignore_errors=True)


def due_today(config: dict, history: dict) -> bool:
    dates = [x for x in (history.get("last_published_date"), history.get("last_episode_date")) if x]
    last = max(dates) if dates else None
    if not last:
        return True
    gap = (date.today() - date.fromisoformat(last)).days
    # while a long episode is paused, keep every other day free so it can use that day's free pictures
    alternate = config["schedule"]["cadence"] == "alternate" or find_unfinished(long_only=True) is not None
    return gap >= (2 if alternate else 1)


# ------------------------------------------------------------------ pre-production
def preproduction(llm: LLM, config: dict, history: dict, run_dir: Path, ep: dict) -> dict:
    if "pitch" not in ep:
        ep["pitch"] = showrunner.run(llm, config, history)
        log("showrunner", f"{ep['pitch']['style']} | {ep['pitch']['logline']}")
        write_json(run_dir / "episode.json", ep)
    pitch = ep["pitch"]

    if "review" not in ep:
        story = writer.write(llm, config, pitch)
        review = None
        for rnd in range(config["review"]["max_revisions"] + 1):
            ep["story"] = story
            ep["bible"] = designer.run(llm, pitch, story)
            shots = director.shots(llm, config, pitch, story, ep["bible"])
            hook = director.hook(llm, pitch, story, ep["bible"], shots)
            issues = continuity.deterministic(story, ep["bible"], shots)
            report = continuity.supervise(llm, ep["bible"], shots, hook)
            ep.update(shots=shots, hook=hook, continuity={"deterministic": issues, "supervisor": report})
            review = reviewer.review(llm, pitch, story, hook, shots, history)
            log("review", f"round {rnd + 1}: overall {review.get('overall')} verdict {review.get('verdict')}")
            floor = config["review"].get("min_criterion", 0)
            weak = [k for k, v in (review.get("scores") or {}).items() if v < floor]
            ok = (review.get("overall", 0) >= config["review"]["min_score"] and not weak
                  and not review.get("blocking_policy_issue"))
            if weak:
                log("review", f"below {floor}: {', '.join(weak)}")
            if ok or rnd == config["review"]["max_revisions"]:
                break
            story = writer.revise(llm, config, pitch, story, review.get("notes", []))
        restart = config["review"].get("repitch_below", 0)
        if review.get("overall", 0) < restart and not ep.get("repitched"):
            log("review", f"best score {review.get('overall')} < {restart}: pitching a new story")
            for k in ("pitch", "story", "bible", "shots", "hook", "continuity"):
                ep.pop(k, None)
            ep["repitched"] = True
            return preproduction(llm, config, history, run_dir, ep)
        if review.get("blocking_policy_issue"):
            raise RuntimeError(f"review manager blocked the episode for policy: {review.get('notes')}")
        ep["review"] = review
        write_json(run_dir / "episode.json", ep)

    if "packaging" not in ep:
        ep["packaging"] = packaging.run(llm, config, pitch, ep["story"], ep["bible"], ep["hook"])
        write_json(run_dir / "episode.json", ep)
    return ep


# ------------------------------------------------------------------ production
def production(llm: LLM, config: dict, run_dir: Path, ep: dict) -> dict:
    size = resolution(config)
    style = ep["pitch"]["style"]
    icfg = dict(config["image"])
    if ep.get("long"):  # a long episode waits for tomorrow's free pictures instead of using watermarked ones
        icfg["on_daily_cap"] = "wait"
    budget = images.Budget(config["motion"].get("max_cost_usd", 0))
    bible = ep["bible"]

    if not all(c.get("card_image") for c in bible["characters"]):
        visuals.character_sheets(bible, style, icfg, run_dir, budget)
        visuals.location_plates(bible, style, icfg, run_dir, size, budget)
        write_json(run_dir / "episode.json", ep)

    prev, fallbacks = None, 0
    frames = [*ep["shots"], ep["hook"]]  # hook last: it reuses a story shot's look
    for shot in frames:
        if shot.get("image") and Path(shot["image"]).exists():
            prev = shot["image"]
            continue
        name = "hook" if shot is ep["hook"] else f"shot_{shot['n']:03d}"
        out = run_dir / "keyframes" / f"{name}.jpg"
        try:
            res = visuals.keyframe(llm, shot, bible, style, icfg, out, size, budget)
            shot["image"], shot["qa"] = res["image"], res["qa"]
        except images.DailyCapReached:
            raise
        except Exception as exc:  # noqa: BLE001 - one bad frame shouldn't end the run
            fallbacks += 1
            log("keyframes", f"shot {shot.get('n')} failed ({str(exc)[:150]}); reusing location/previous frame")
            if fallbacks > max(3, len(frames) // 4):
                raise RuntimeError(f"too many image failures ({fallbacks}); image service is down. "
                                   "Progress is saved: the next run continues from here.") from exc
            shot["image"], shot["qa"] = visuals.fallback_frame(shot, bible, prev, out, size), {"fallback": True}
        prev = shot["image"]
        write_json(run_dir / "episode.json", ep)
    log("keyframes", f"done ({len(frames)} frames, {fallbacks} fallbacks)")

    # narration
    vcfg = config["voice"]
    vdir = run_dir / "voice"
    cast = ep.get("cast") or voice.cast(config, bible, ep["story"], ep["pitch"]["narrator_voice"])
    ep["cast"] = cast
    log("voice", "cast: " + ", ".join(f"{k}={v['kokoro']}" for k, v in cast.items()))
    narr = cast["narrator"]
    hook = ep["hook"]
    h = {"path": hook["audio"], "words": hook["words"], "duration": hook["duration"] - 0.4} \
        if hook.get("audio") and Path(hook["audio"]).exists() and hook.get("words") else voice.speak(
            hook["line"], vdir / "hook", cast.get(hook.get("speaker"), narr), config)
    hook.update(audio=h["path"], words=h["words"], duration=max(h["duration"] + 0.4, 2.2))
    b = ep.get("bridge_audio") or voice.speak(hook["bridge"], vdir / "bridge", narr, config)
    ep["bridge_audio"] = b
    dialogue = ep["story"].get("dialogue") or []
    for s in ep["shots"]:
        if s.get("audio") and Path(s["audio"]).exists() and s.get("words"):
            continue
        line = voice.speaker_for(s["narration"], dialogue)
        role = cast.get(line["speaker"], narr) if line else narr
        s["speaker"] = line["speaker"] if line else "narrator"
        r = voice.speak(s["narration"], vdir / f"shot_{s['n']:03d}", role, config)
        pause = vcfg["pause_between_shots_sec"] + (0.35 if line else 0)  # let spoken lines land
        s.update(audio=r["path"], words=r["words"], duration=r["duration"] + pause)

    # timeline: hook -> title card -> bridge -> shots -> end card
    title = ep["packaging"]["title"]
    title_img = assemble.text_card(Path(ep["shots"][0]["image"]), run_dir / "title_card.jpg", size,
                                   [(title.upper(), 110 if size[0] > size[1] else 90)], style)
    first_loc = ep["shots"][0]["location_id"]
    loc_plate = next((l.get("plate_image") for l in bible["locations"] if l["id"] == first_loc), None)
    end_img = assemble.text_card(Path(ep["shots"][-1]["image"]), run_dir / "end_card.jpg", size,
                                 [(config["channel"]["name"].upper(), 120), ("NEW STORY EVERY " +
                                  ("OTHER DAY" if config["schedule"]["cadence"] == "alternate" else "DAY"), 54)], style)
    by_n = {s["n"]: s for s in ep["shots"]}
    flashes = [{"n": f"flash{i}", "image": by_n[n]["image"], "duration": 0.5, "camera_move": "snap_zoom",
                "audio": None, "words": [], "mood": "terror", "ambience": "", "sfx": "", "flash": True}
               for i, n in enumerate(hook.get("flash_shots") or []) if n in by_n and by_n[n].get("image")]
    segs = [
        *flashes,
        {**hook, "n": "hook", "camera_move": hook.get("camera_move", "snap_zoom"), "mood": "terror", "ambience": ""},
        {"n": "title", "image": str(title_img), "duration": 1.6, "camera_move": "static_breathing", "audio": None,
         "sfx": "horror stinger hit", "mood": "calm_unease", "words": []},
        {"n": "bridge", "image": loc_plate or ep["shots"][0]["image"], "duration": b["duration"] + 0.4, "audio": b["path"],
         "words": b["words"], "camera_move": "slow_push_in", "mood": "calm_unease",
         "ambience": ep["shots"][0].get("ambience", ""), "sfx": ""},
        *[{**s} for s in ep["shots"]],
        {"n": "end", "image": str(end_img), "duration": float(config["video"]["end_card_sec"]), "audio": None,
         "camera_move": "slow_pull_out", "mood": "aftermath", "words": [], "sfx": ""},
    ]
    t = 0.0
    for s in segs:
        s["start"], s["size"] = t, size
        t += s["duration"]
    ep["runtime_sec"] = round(t, 2)
    log("timeline", f"{len(segs)} segments, {t / 60:.1f} min")

    # motion
    cdir = run_dir / "clips"
    cdir.mkdir(exist_ok=True)
    clips, ai_used = [], []
    for i, s in enumerate(segs):
        out = cdir / f"{i:03d}.mp4"
        if not out.exists():
            motion.render(s, out, config, style, budget, ai_used)
        clips.append(out)
    log("motion", f"{len(clips)} clips rendered ({len(ai_used)} AI clips, paid spend ${budget.spent:.2f})")

    mix = audio.build(config, segs, run_dir)
    ass = assemble.captions_ass(segs, run_dir / "captions.ass", size, style, config["video"]["caption_words"],
                                hook) if config["video"]["captions"] else None
    final = assemble.finalize(clips, mix, ass, run_dir / "final.mp4", config)

    try:
        thumb = thumbnail_mod.build(ep["packaging"], bible, style, icfg, run_dir, budget)
    except Exception as exc:  # noqa: BLE001 - fall back to the scariest keyframe
        log("thumbnail", f"generation failed ({str(exc)[:150]}); using the hook frame")
        thumb = thumbnail_mod.from_frame(ep["packaging"], Path(ep["hook"]["image"]), style, run_dir)
    try:
        ep["storyboard"] = visuals.storyboard([ep["hook"], *ep["shots"]], run_dir, title)
    except Exception as exc:  # noqa: BLE001 - storyboard is a by-product
        log("storyboard", f"skipped: {exc}")

    # chapters from act starts
    chapters, seen = [(0.0, "Cold open")], set()
    names = ep["packaging"].get("chapter_titles") or []
    for s in segs:
        act = s.get("act") if isinstance(s.get("n"), int) else None
        if act and act not in seen:
            seen.add(act)
            chapters.append((s["start"], names[act - 1] if act - 1 < len(names) else f"Part {act}"))
    ep["description"] = packaging.description(config, ep["packaging"], chapters)
    ep.update(final_video=str(final), thumbnail=str(thumb), paid_spend_usd=round(budget.spent, 2))
    for s in segs:  # keep episode.json readable
        s.pop("size", None)
    write_json(run_dir / "episode.json", ep)
    return ep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--resume", type=Path)
    ap.add_argument("--new-story", action="store_true", help="start a new story instead of continuing saved progress")
    ap.add_argument("--minutes", type=float, default=0, help="target length for this episode only (e.g. 10)")
    args = ap.parse_args()

    config = load_config()
    history = read_json(HISTORY, {}) or {}
    due = args.force or bool(args.resume) or due_today(config, history)
    if args.resume:
        run_dir = args.resume
    elif not due:
        # day off in the cadence: use the free pictures to continue a paused long episode, if any
        run_dir = find_unfinished(long_only=True)
        if not run_dir:
            log("pipeline", f"not due today (cadence={config['schedule']['cadence']}); exiting")
            ci_report("No episode today", "Not due today in the posting schedule, and nothing is paused.")
            return 0
        log("pipeline", "day off: continuing the paused long episode")
    elif args.new_story:
        drop_unfinished_short()
        run_dir = new_run_dir()
    else:
        run_dir = find_unfinished() or new_run_dir()

    prune_finished(keep=run_dir)
    ci_episode_dir(run_dir)
    upload = not args.no_upload and not MOCK
    try:
        upload = preflight.run(config, upload=upload)
    except preflight.PreflightError as exc:
        log("preflight", str(exc))
        ci_report("Episode not started", str(exc).replace("\n", " "), "error")
        return 1

    ep = read_json(run_dir / "episode.json", {}) or {}
    resuming = bool(ep.get("pitch"))
    if args.minutes and "pitch" not in ep:
        ep["target_minutes"] = args.minutes
    if ep.get("target_minutes"):
        config["channel"]["target_minutes"] = ep["target_minutes"]
        ep["long"] = ep["target_minutes"] >= 7
        if ep["long"] and "pitch" not in ep:  # long episodes: a journey story with a new turn every ~2 min
            config["subgenres"] = [s for s in config["subgenres"] if "journey" in s or "highway" in s] or config["subgenres"]
        log("pipeline", f"this episode: about {ep['target_minutes']:g} minutes")
    llm = LLM(config["llm"])
    log("pipeline", f"run dir {run_dir}{' (resuming saved progress)' if resuming else ' (new story)'}{' (MOCK)' if MOCK else ''}")
    try:
        preproduction(llm, config, history, run_dir, ep)
        if not (ep.get("final_video") and Path(ep["final_video"]).exists()):
            production(llm, config, run_dir, ep)
        if upload and not ep.get("youtube"):
            from .publish import youtube
            tags = list(dict.fromkeys(ep["packaging"].get("tags", []) + config["youtube"]["default_tags"]))
            ep["youtube"] = youtube.upload(config, Path(ep["final_video"]), Path(ep["thumbnail"]),
                                           ep["packaging"]["title"], ep["description"], tags)
            write_json(run_dir / "episode.json", ep)
    except images.DailyCapReached:
        made = sum(1 for s in ep.get("shots", []) if s.get("image") and Path(s["image"]).exists())
        log("pipeline", f"PAUSED: today's free pictures are used up ({made} of {len(ep.get('shots', []))} shots done). "
                        "Progress is saved; run again after 5:30 AM IST and it continues from here.")
        title = (ep.get("packaging") or {}).get("title", "")
        ci_report("Episode PAUSED (not finished yet)",
                  f"{title}: today's free pictures ran out after {made} of {len(ep.get('shots', []))} shots. "
                  "No video yet. Progress is saved; the next run after 5:30 AM IST continues it "
                  "(Run workflow with 'New story' unticked, or wait for the automatic run on a day off).", "warning")
        return 0
    except Exception:
        traceback.print_exc()
        log("pipeline", f"FAILED. Progress is saved in {run_dir}; the next run continues from the last finished step.")
        ci_report("Episode FAILED", "See the Produce episode step for the error. Progress is saved; "
                  "Run workflow with 'New story' unticked continues from the last finished step.", "error")
        return 1

    ep["done"] = True
    write_json(run_dir / "episode.json", ep)

    if not MOCK:
        history.setdefault("premises", []).append(ep["pitch"]["logline"])
        history.setdefault("styles", []).append(ep["pitch"]["style"])
        history.setdefault("subgenres", []).append(ep["pitch"]["subgenre"])
        history.setdefault("episodes", []).append({
            "date": datetime.now(timezone.utc).date().isoformat(), "title": ep["packaging"]["title"],
            "style": ep["pitch"]["style"], "score": ep["review"].get("overall"),
            "url": (ep.get("youtube") or {}).get("url")})
        if ep.get("youtube"):
            history["last_published_date"] = date.today().isoformat()
        if ep.get("youtube") or os.environ.get("GITHUB_EVENT_NAME") == "schedule":
            history["last_episode_date"] = date.today().isoformat()  # cadence counts automatic episodes too
        write_json(HISTORY, history)
    log("pipeline", f"done: {ep['final_video']} ({ep['runtime_sec']}s), review score {ep['review'].get('overall')}")
    yt = (ep.get("youtube") or {}).get("url")
    ci_report("Episode FINISHED", f"{ep['packaging']['title']} ({int(ep['runtime_sec']) // 60} min "
              f"{int(ep['runtime_sec']) % 60} s, review {ep['review'].get('overall')}). "
              + (f"Uploaded: {yt}" if yt else "Not uploaded: download it from Artifacts below."))
    return 0


if __name__ == "__main__":
    random.seed()
    sys.exit(main())
