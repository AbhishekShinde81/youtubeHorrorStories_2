"""Character sheets, location plates, per-shot keyframes with vision QA, and the storyboard."""
from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..agents.designer import costume_for
from ..core import FONTS, log
from ..llm import LLM, as_bool
from . import images, styles


def _font(size: int, name: str = "Anton-Regular.ttf"):
    return ImageFont.truetype(str(FONTS / name), size)


def _wrap(text: str, width: int) -> list[str]:
    lines, line = [], ""
    for w in text.split():
        if len(line) + len(w) + 1 > width:
            lines.append(line)
            line = ""
        line += w + " "
    return lines + [line] if line else lines


# ---------------------------------------------------------------- character sheets
def character_sheets(bible: dict, style_name: str, cfg: dict, run_dir: Path, budget) -> None:
    style = styles.get(style_name)
    d = run_dir / "characters"
    for c in bible["characters"]:
        if c.get("card_image") and Path(c["card_image"]).exists():
            continue
        outfit = costume_for(c, 1)
        sheet_prompt = (f"{style['sheet']}, character turnaround: full body front view, side view, back view, "
                        f"plus close-up face, same person in every view, {c['visual_prompt']}, wearing {outfit}, "
                        f"{style['prompt']}, no text")
        portrait_prompt = (f"{style['prompt']}, head and shoulders portrait, looking at camera, neutral expression, "
                           f"{c['visual_prompt']}, wearing {outfit}, plain dark background")
        sheet = images.generate(sheet_prompt, d / f"{c['id']}_turnaround.jpg", cfg, (1536, 1024), c["seed"], budget=budget)
        portrait = images.generate(portrait_prompt, d / f"{c['id']}_portrait.jpg", cfg, (1024, 1024), c["seed"], budget=budget)
        c["sheet_image"], c["portrait_image"] = str(sheet), str(portrait)
        c["card_image"] = str(_character_card(c, d / f"{c['id']}_card.png"))


def _character_card(c: dict, out: Path) -> Path:
    W, H = 2400, 1350
    card = Image.new("RGB", (W, H), (14, 14, 18))
    sheet = Image.open(c["sheet_image"]).resize((1500, 1000))
    card.paste(sheet, (40, 40))
    port = Image.open(c["portrait_image"]).resize((780, 780))
    card.paste(port, (1580, 40))
    d = ImageDraw.Draw(card)
    d.text((1580, 840), c["name"].upper(), font=_font(64), fill=(240, 240, 240))
    d.text((1580, 920), f"{c.get('role', '')} | {c.get('age', '')} | {c.get('build_height', '')}", font=_font(30), fill=(180, 180, 180))
    for i, hexcol in enumerate((c.get("palette") or [])[:6]):
        try:
            d.rectangle([1580 + i * 110, 975, 1680 + i * 110, 1035], fill=hexcol)
        except ValueError:
            pass
    y = 1070
    lines = [f"Face: {c.get('face', '')}", f"Hair: {c.get('hair', '')}", f"Marks: {c.get('distinguishing_marks', '')}"]
    lines += [f"Costume (act {p.get('from_act', 1)}+ {p.get('phase', '')}): {p['outfit']}" for p in c.get("costume_phases", [])]
    small = _font(26, "SpecialElite-Regular.ttf")
    for ln in lines:
        for wl in _wrap(ln, 60)[:2]:
            if y > H - 40:
                break
            d.text((1580, y), wl, font=small, fill=(210, 210, 210))
            y += 34
    y2 = 1070
    for ln in _wrap("Locked prompt: " + c["visual_prompt"], 110)[:7]:
        d.text((40, y2), ln, font=small, fill=(150, 150, 150))
        y2 += 34
    card.save(out)
    return out


def location_plates(bible: dict, style_name: str, cfg: dict, run_dir: Path, size, budget) -> None:
    style = styles.get(style_name)
    for loc in bible["locations"]:
        if loc.get("plate_image") and Path(loc["plate_image"]).exists():
            continue
        p = (f"{style['prompt']}, establishing shot, empty of people, {loc['visual_prompt']}, "
             f"{loc.get('time_of_day', '')}, {loc.get('weather', '')}, {loc.get('lighting', '')}, no text")
        loc["plate_image"] = str(images.generate(p, run_dir / "locations" / f"{loc['id']}.jpg", cfg, size, loc["seed"], budget=budget))


# ---------------------------------------------------------------- keyframes
def shot_prompt(shot: dict, bible: dict, style_name: str, extra: str = "") -> str:
    style = styles.get(style_name)
    chars = {c["id"]: c for c in bible["characters"]}
    loc = next((l for l in bible["locations"] if l["id"] == shot["location_id"]), bible["locations"][0])
    who = []
    for cid in shot.get("characters", []):
        c = chars.get(cid)
        if c:
            who.append(f"[{c['name']}: {c['visual_prompt']}, wearing {costume_for(c, shot.get('act', 1))}]")
    parts = [style["prompt"], f"{shot.get('framing', 'medium')} shot, {shot.get('lens', '35mm')} lens",
             shot["visual"], *who, f"setting: {loc['visual_prompt']}", f"lighting: {shot.get('lighting') or loc.get('lighting', '')}",
             extra, "no text, no watermark, no captions"]
    return ", ".join(p for p in parts if p)


def _seed_for(shot: dict, bible: dict) -> int:
    chars = shot.get("characters") or []
    base = next((c["seed"] for c in bible["characters"] if chars and c["id"] == chars[0]), 0)
    return (base + int(hashlib.sha1(f"{shot.get('n', 0)}{shot['visual']}".encode()).hexdigest()[:5], 16)) % 2**31


QA_SYSTEM = """You are a continuity checker comparing a generated film frame with character
reference images. Judge ONLY character continuity and defects: wrong hair colour, clearly wrong
age or gender, a clearly different outfit, visible text or watermark, badly deformed face or
hands. IGNORE framing, camera distance, pose, composition, lighting and small style or
accessory differences: those are fine. When unsure, answer ok=true."""


def _vision_qa(llm: LLM, img: Path, shot: dict, bible: dict) -> dict:
    chars = [c for c in bible["characters"] if c["id"] in shot.get("characters", [])]
    refs = [Path(c["portrait_image"]) for c in chars if c.get("portrait_image")][:2]
    prompt = (f"The LAST image is the generated frame. The earlier images are references for: "
              f"{[c['name'] + ': ' + c['visual_prompt'] + ', wearing ' + costume_for(c, shot.get('act', 1)) for c in chars]}.\n"
              f"Intended shot: {shot['visual']}\n"
              'Return JSON: {"ok":true|false,"issues":["..."],"prompt_fix":"short phrase to add to the prompt"}')
    return llm.ask_json(QA_SYSTEM, prompt, images=[*refs, img], mock={"ok": True, "issues": [], "prompt_fix": ""},
                        temperature=0.1, required=["ok"], attempts=2)


def keyframe(llm: LLM, shot: dict, bible: dict, style_name: str, cfg: dict, out: Path, size, budget) -> dict:
    chars = [c for c in bible["characters"] if c["id"] in shot.get("characters", [])]
    refs = [Path(c["portrait_image"]) for c in chars if c.get("portrait_image")]
    extra, seed, qa = "", _seed_for(shot, bible), None
    ref_note = ""
    if refs and cfg["provider"] == "cloudflare" and "flux-2" in cfg["cloudflare"]["model"]:
        ref_note = "same person, face and clothes as in the reference images: " + ", ".join(
            f"image {i} is {c['name']}" for i, c in enumerate(c for c in chars if c.get("portrait_image")))
    tries = 1 + (cfg.get("vision_qa_max_retries", 1) if cfg.get("vision_qa") and chars else 0)
    for attempt in range(tries):
        try:
            images.generate(shot_prompt(shot, bible, style_name, ", ".join(x for x in (ref_note, extra) if x)), out, cfg, size, seed + attempt * 101,
                            refs=refs, budget=budget)
        except Exception as exc:  # noqa: BLE001
            if attempt > 0 and out.exists():  # keep the first attempt rather than fail
                log("keyframes", f"retry for shot {shot.get('n')} failed, keeping first image: {exc}")
                break
            raise
        if not (cfg.get("vision_qa") and chars):
            break
        try:
            qa = _vision_qa(llm, out, shot, bible)
        except Exception as exc:  # noqa: BLE001 - QA is best-effort; never block the render
            log("keyframes", f"vision QA skipped for shot {shot.get('n')}: {exc}")
            break
        if as_bool(qa.get("ok")) or qa.get("ok") is True:
            break
        extra = qa.get("prompt_fix", "")
        log("keyframes", f"shot {shot.get('n')} failed QA ({'; '.join(qa.get('issues', []))[:160]}), regenerating")
    return {"image": str(out), "qa": qa}


# ---------------------------------------------------------------- storyboard
def storyboard(shots: list[dict], run_dir: Path, title: str) -> list[str]:
    pages, per_page, cols = [], 12, 4
    tw, th = 560, 315
    font, small = _font(26), _font(20, "SpecialElite-Regular.ttf")
    for p in range(0, len(shots), per_page):
        chunk = shots[p:p + per_page]
        rows = (len(chunk) + cols - 1) // cols
        page = Image.new("RGB", (cols * (tw + 30) + 30, 110 + rows * (th + 170)), (245, 242, 235))
        d = ImageDraw.Draw(page)
        d.text((30, 30), f"STORYBOARD: {title}  (page {p // per_page + 1})", font=_font(44), fill=(20, 20, 20))
        for i, s in enumerate(chunk):
            x, y = 30 + (i % cols) * (tw + 30), 110 + (i // cols) * (th + 170)
            if s.get("image") and Path(s["image"]).exists():
                page.paste(Image.open(s["image"]).convert("RGB").resize((tw, th)), (x, y))
            d.rectangle([x, y, x + tw, y + th], outline=(200, 20, 20) if s.get("key") else (60, 60, 60), width=4)
            d.text((x, y + th + 6), f"#{s.get('n', 'HOOK')}  {s.get('framing', '')}  {s.get('camera_move', '')}",
                   font=font, fill=(20, 20, 20))
            for j, ln in enumerate(_wrap(s.get("narration") or s.get("line", ""), 50)[:4]):
                d.text((x, y + th + 42 + j * 26), ln, font=small, fill=(60, 60, 60))
        out = run_dir / "storyboard" / f"storyboard_{p // per_page + 1:02d}.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        page.save(out, quality=88)
        pages.append(str(out))
    return pages


def fallback_frame(shot: dict, bible: dict, prev: str | None, out: Path, size) -> str:
    """Image to use when a keyframe can't be generated: the location plate, else the previous shot."""
    from shutil import copyfile
    from .images import fit_to_frame
    loc = next((l for l in bible["locations"] if l["id"] == shot.get("location_id")), None)
    src = (loc or {}).get("plate_image") or prev
    if not src or not Path(src).exists():
        raise RuntimeError("no fallback image available")
    out.parent.mkdir(parents=True, exist_ok=True)
    fit_to_frame(Path(src), out, size) if Path(src) != out else copyfile(src, out)
    return str(out)
