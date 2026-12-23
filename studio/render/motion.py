"""Turns each keyframe into a moving clip of exactly the segment's length.

kenburns (free): virtual camera moves on a 2x-oversampled still (push in, pull out, pan, tilt,
handheld shake, breathing, snap zoom, dutch drift), plus flicker on key shots and the style's
colour grade and film grain. fal (paid, off by default): real AI image-to-video on key shots."""
from __future__ import annotations

from pathlib import Path

import requests

from ..core import MOCK, ffmpeg, log, probe_duration
from . import images, styles

MOVES = {
    "slow_push_in":     ("1+0.12*on/{d}",                      "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    "slow_pull_out":    ("1.14-0.12*on/{d}",                   "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    "pan_left":         ("1.15",                               "(iw-iw/zoom)*(1-on/{d})", "ih/2-(ih/zoom/2)"),
    "pan_right":        ("1.15",                               "(iw-iw/zoom)*on/{d}", "ih/2-(ih/zoom/2)"),
    "tilt_up":          ("1.15",                               "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*(1-on/{d})"),
    "tilt_down":        ("1.15",                               "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*on/{d}"),
    "handheld":         ("1.10",                               "iw/2-(iw/zoom/2)+sin(on/9)*iw*0.006+sin(on/23)*iw*0.004",
                                                               "ih/2-(ih/zoom/2)+cos(on/11)*ih*0.006+sin(on/29)*ih*0.004"),
    "static_breathing": ("1.05+0.02*sin(on/45)",               "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    "snap_zoom":        ("if(lt(on,6),1+0.3*on/6,1.3+0.04*(on-6)/{d})", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    "dutch_drift":      ("1.2+0.05*on/{d}",                    "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
}


def _fx(style_name: str, key: bool, move: str, fps: int, grain_on: bool) -> str:
    style = styles.get(style_name)
    fx = [style["grade"]]
    if move == "dutch_drift":
        fx.append("rotate=a='0.035+0.015*t':fillcolor=black")
    if key:
        fx.append("eq=brightness='0.04*sin(t*31)*sin(t*7)':eval=frame")  # subtle light flicker
    if grain_on and style.get("grain"):
        fx.append(f"noise=alls={style['grain']}:allf=t+u")
    return ",".join(fx)


def kenburns(img: Path, out: Path, dur: float, move: str, size, fps: int, style_name: str, key: bool, grain: bool) -> None:
    w, h = size
    frames = max(int(round(dur * fps)), 1)
    z, x, y = MOVES.get(move, MOVES["slow_push_in"])
    zp = (f"zoompan=z='{z.format(d=frames)}':x='{x.format(d=frames)}':y='{y.format(d=frames)}'"
          f":d={frames}:s={w}x{h}:fps={fps}")
    vf = f"scale={w * 2}:{h * 2}:flags=lanczos,{zp},{_fx(style_name, key, move, fps, grain)},format=yuv420p"
    ffmpeg(["-loop", "1", "-i", str(img), "-vf", vf, "-frames:v", str(frames), "-r", str(fps),
            "-c:v", "libx264", "-preset", "veryfast" if MOCK else "medium", "-crf", "18", str(out)], "motion-kenburns")


def fit_clip(raw: Path, out: Path, dur: float, size, fps: int, style_name: str, key: bool, grain: bool,
             smooth: bool = False) -> None:
    """AI clip -> exact length, frame size and grade. `smooth` fills in frames for low-fps models."""
    clip_len = probe_duration(raw) or 5
    slow = min(max(dur / clip_len, 1.0), 1.6)  # stretch up to 1.6x, then hold the last frame
    w, h = size
    rate = f"minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:vsbmc=1,setpts=PTS-STARTPTS" if smooth else f"fps={fps}"
    vf = (f"setpts={slow:.3f}*PTS,{rate},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},"
          f"tpad=stop_mode=clone:stop_duration={dur:.2f},{_fx(style_name, key, 'none', fps, grain)},format=yuv420p")
    ffmpeg(["-i", str(raw), "-vf", vf, "-an", "-frames:v", str(max(round(dur * fps), 1)), "-c:v", "libx264", "-crf", "18", str(out)], "motion-fit")


def fal_clip(img: Path, out: Path, dur: float, prompt: str, size, fps: int, style_name: str, key: bool,
             grain: bool, mcfg: dict) -> None:
    res = images.fal_run(mcfg["fal"]["model"], {"prompt": prompt, "image_url": images._data_uri(img),
                                                "duration": str(mcfg["fal"].get("clip_seconds", 5))})
    raw = out.with_suffix(".raw.mp4")
    raw.write_bytes(requests.get(res["video"]["url"], timeout=300).content)
    fit_clip(raw, out, dur, size, fps, style_name, key, grain)
    raw.unlink(missing_ok=True)


_free = {"animator": None, "done": False}


def motion_prompt(seg: dict) -> str:
    """Image-to-video prompt: what moves in the frame, slow and subtle (free models overdo it)."""
    what = str(seg.get("visual") or seg.get("narration") or "")[:400]
    return (f"{what}. Subtle, slow, realistic motion: breathing, blinking, a slow head turn, hair and cloth "
            "moving, mist drifting, light flickering. Slow cinematic push-in. Horror film, no text.")


def free_ai_clip(seg: dict, out: Path, config: dict, style_name: str, ai_used: list) -> bool:
    """Free AI motion through Hugging Face Spaces (Wan 2.2). False when it isn't available."""
    hcfg = config["motion"].get("hf_space") or {}
    if MOCK or _free["done"] or not hcfg.get("enabled", True) or len(ai_used) >= hcfg.get("max_shots", 6):
        return False
    from . import hf_motion
    if _free["animator"] is None:
        _free["animator"] = hf_motion.SpaceAnimator(hcfg)
    raw = out.with_suffix(".ai.mp4")
    try:
        _free["animator"].animate(Path(seg["image"]), motion_prompt(seg), min(seg["duration"], 5.0), raw,
                                  seed=abs(hash(str(seg.get("n")))) % 100000)
    except hf_motion.Exhausted as exc:
        log("motion", f"{exc}; remaining shots use camera moves")
        _free["done"] = True
        return False
    except Exception as exc:  # noqa: BLE001
        log("motion", f"free AI clip failed for segment {seg.get('n')}: {str(exc)[:200]}")
        return False
    fit_clip(raw, out, seg["duration"], seg["size"], config["video"]["fps"], style_name, seg.get("key", False),
             config["video"]["film_grain"], smooth=True)
    ai_used.append(seg.get("n"))
    return True


def render(seg: dict, out: Path, config: dict, style_name: str, budget, ai_used: list) -> None:
    mcfg = config["motion"]
    size, fps, grain = seg["size"], config["video"]["fps"], config["video"]["film_grain"]
    want_ai = (mcfg["provider"] == "fal" and not MOCK and (mcfg["mode"] == "all" or seg.get("key"))
               and len(ai_used) < mcfg.get("max_ai_shots", 0))
    cost = mcfg["fal"]["cost_per_second_usd"] * mcfg["fal"].get("clip_seconds", 5)
    if want_ai and budget.can_spend(cost):
        try:
            fal_clip(Path(seg["image"]), out, seg["duration"], seg.get("motion_prompt", seg.get("visual", "")),
                     size, fps, style_name, seg.get("key", False), grain, mcfg)
            budget.spend(cost)
            ai_used.append(seg.get("n"))
            return
        except Exception as exc:  # noqa: BLE001 - always fall back to the free animator
            log("motion", f"AI clip failed for segment {seg.get('n')}, using kenburns: {exc}")
    if seg.get("key") and isinstance(seg.get("n"), (int, str)) and free_ai_clip(seg, out, config, style_name, ai_used):
        return
    kenburns(Path(seg["image"]), out, seg["duration"], seg.get("camera_move", "slow_push_in"), size, fps,
             style_name, seg.get("key", False), grain)
