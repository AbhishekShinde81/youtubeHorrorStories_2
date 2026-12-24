"""Thumbnail: a dedicated high-contrast image (not a random frame) plus bold 2-4 word text."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from ..agents.designer import costume_for
from ..core import FONTS
from . import images, styles


def build(pack: dict, bible: dict, style_name: str, cfg: dict, run_dir: Path, budget) -> Path:
    style = styles.get(style_name)
    t = pack["thumbnail"]
    chars = [c for c in bible["characters"] if c["id"] in t.get("character_ids", [])]
    loc = next((l for l in bible["locations"] if l["id"] == t.get("location_id")), bible["locations"][0])
    side = "left" if t.get("text_side") == "right" else "right"
    prompt = ", ".join([
        style["prompt"], "YouTube horror thumbnail, extreme fear, very high contrast, simple composition",
        f"one large Indian face filling about a third of the frame on the {side} side, eyes wide and brightly lit, "
        f"skin bright and well exposed, cold blue-teal night with a red glow, "
        f"empty dark negative space on the {t.get('text_side', 'right')}",
        t["focal"], *[f"{c['visual_prompt']}, wearing {costume_for(c, 4)}" for c in chars],
        *([f"behind them: {t['threat']}"] if t.get("threat") else []),
        *([f"clearly visible: {t['indian_object']}"] if t.get("indian_object") else []),
        f"background: {loc['visual_prompt']}", "no text"])
    refs = [Path(c["portrait_image"]) for c in chars if c.get("portrait_image")]
    raw = images.generate(prompt, run_dir / "thumbnail_raw.jpg", cfg, (1280, 720), 4242, refs=refs, budget=budget)

    im = Image.open(raw).convert("RGB")
    im = ImageEnhance.Contrast(im).enhance(1.25)
    im = ImageEnhance.Color(im).enhance(1.15)
    im = ImageEnhance.Sharpness(im).enhance(1.4)
    # vignette
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).ellipse([-200, -150, im.width + 200, im.height + 150], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(120))
    im = Image.composite(im, Image.new("RGB", im.size, (0, 0, 0)), mask)

    d = ImageDraw.Draw(im)
    words = t["text"].upper().split()
    lines = [" ".join(words[: (len(words) + 1) // 2]), " ".join(words[(len(words) + 1) // 2:])] if len(words) > 2 else [" ".join(words)]
    size = 150
    font = ImageFont.truetype(str(FONTS / style["font"]), size)
    while max(d.textlength(ln, font=font) for ln in lines) > im.width * 0.48 and size > 60:
        size -= 6
        font = ImageFont.truetype(str(FONTS / style["font"]), size)
    x0 = im.width * 0.5 if t.get("text_side", "right") == "right" else 40
    y = (im.height - len(lines) * size * 1.1) / 2
    for i, ln in enumerate(lines):
        color = style["thumb_accent"] if i == len(lines) - 1 and len(lines) > 1 else style["thumb_text_color"]
        d.text((x0, y), ln, font=font, fill=color, stroke_width=10, stroke_fill=(0, 0, 0))
        y += size * 1.1
    _place_plate(im, t.get("place", ""), x0 if t.get("text_side", "right") == "right" else 40, style)
    out = run_dir / "thumbnail.jpg"
    im.save(out, quality=90, optimize=True)
    return out


def _place_plate(im: Image.Image, place: str, x: float, style: dict) -> None:
    """Road-sign style plate with the place name (top of the text side), as top Indian horror channels do."""
    if not place:
        return
    d = ImageDraw.Draw(im)
    font = ImageFont.truetype(str(FONTS / style["font"]), 54)
    w = d.textlength(place, font=font)
    x, y = int(x), 40
    d.rounded_rectangle([x, y, x + w + 44, y + 80], radius=10, fill=(250, 204, 21), outline=(0, 0, 0), width=5)
    d.text((x + 22, y + 10), place, font=font, fill=(0, 0, 0))


def from_frame(pack: dict, frame: Path, style_name: str, run_dir: Path) -> Path:
    """Fallback thumbnail: the hook keyframe with the same text treatment."""
    style = styles.get(style_name)
    im = Image.open(frame).convert("RGB").resize((1280, 720))
    im = ImageEnhance.Contrast(im).enhance(1.3)
    d = ImageDraw.Draw(im)
    text = pack["thumbnail"]["text"].upper()
    size = 140
    font = ImageFont.truetype(str(FONTS / style["font"]), size)
    while d.textlength(text, font=font) > im.width * 0.9 and size > 50:
        size -= 6
        font = ImageFont.truetype(str(FONTS / style["font"]), size)
    d.text(((im.width - d.textlength(text, font=font)) / 2, im.height - size * 1.4), text, font=font,
           fill=style["thumb_text_color"], stroke_width=10, stroke_fill=(0, 0, 0))
    _place_plate(im, pack["thumbnail"].get("place", ""), 40, style)
    out = run_dir / "thumbnail.jpg"
    im.save(out, quality=90)
    return out
