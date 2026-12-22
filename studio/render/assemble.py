"""Final edit: title/end cards, concatenation, burned-in captions (incl. the 3-second hook text),
audio mux and a YouTube-ready H.264/AAC master."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from ..core import FONTS, ffmpeg
from . import styles


def _font(name: str, size: int):
    return ImageFont.truetype(str(FONTS / name), size)


def text_card(bg: Path | None, out: Path, size, lines: list[tuple[str, int]], style_name: str) -> Path:
    """Darkened, blurred background image with centred text lines [(text, size_px)]."""
    w, h = size
    style = styles.get(style_name)
    if bg and Path(bg).exists():
        im = Image.open(bg).convert("RGB").resize(size).filter(ImageFilter.GaussianBlur(6))
        im = ImageEnhance.Brightness(im).enhance(0.35)
    else:
        im = Image.new("RGB", size, (6, 6, 8))
    d = ImageDraw.Draw(im)
    total = sum(s * 1.25 for _, s in lines)
    y = (h - total) / 2
    for text, s in lines:
        f = _font(style["font"], s)
        tw = d.textlength(text, font=f)
        if tw > w * 0.9:  # shrink to fit
            f = _font(style["font"], int(s * w * 0.9 / tw))
            tw = d.textlength(text, font=f)
        d.text(((w - tw) / 2, y), text, font=f, fill=style["thumb_text_color"], stroke_width=max(2, s // 18),
               stroke_fill=(0, 0, 0))
        y += s * 1.25
    im.save(out, quality=95)
    return out


def _ass_time(t: float) -> str:
    t = max(t, 0)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def captions_ass(segments: list[dict], out: Path, size, style_name: str, words_per: int, hook: dict | None) -> Path:
    w, h = size
    style = styles.get(style_name)
    font_name = {"Anton-Regular.ttf": "Anton", "SpecialElite-Regular.ttf": "Special Elite",
                 "Creepster-Regular.ttf": "Creepster", "Bangers-Regular.ttf": "Bangers"}[style["font"]]
    vertical = h > w
    cap_size = 78 if vertical else 64
    margin_v = int(h * (0.28 if vertical else 0.08))
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cap,{font_name},{cap_size},{style['caption_color']},&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,1,0,1,5,2,2,60,60,{margin_v},1",
        f"Style: Hook,{font_name},{int(cap_size * 1.9)},&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,2,0,1,8,4,5,60,60,0,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if hook and hook.get("overlay_text"):
        lines.append(f"Dialogue: 1,{_ass_time(0.05)},{_ass_time(min(hook['duration'], 3.0))},Hook,,0,0,0,,"
                     r"{\fad(80,200)\t(0,250,\fscx108\fscy108)}" + hook["overlay_text"].upper())
    for seg in segments:
        words = seg.get("words") or []
        for i in range(0, len(words), words_per):
            grp = words[i:i + words_per]
            start = seg["start"] + grp[0]["start"]
            end = seg["start"] + (words[i + words_per]["start"] if i + words_per < len(words) else grp[-1]["end"] + 0.15)
            text = " ".join(x["text"] for x in grp).replace("{", "").replace("}", "")
            lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Cap,,0,0,0,,{text}")
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def finalize(clips: list[Path], audio: Path, ass: Path | None, out: Path, config: dict) -> Path:
    lst = out.parent / "clips.txt"
    lst.write_text("".join(f"file '{Path(c).resolve()}'\n" for c in clips))
    silent = out.parent / "picture.mp4"
    ffmpeg(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(silent)], "assemble-concat")
    vf = []
    if ass is not None:
        vf.append(f"subtitles='{ass}':fontsdir='{FONTS}'")
    args = ["-i", str(silent), "-i", str(audio)]
    if vf:
        args += ["-vf", ",".join(vf)]
    # film grain makes CRF alone balloon to ~1 GB for 4 minutes; cap near YouTube's 1080p recommendation
    args += ["-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
             "-maxrate", "12M", "-bufsize", "24M",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(out)]
    ffmpeg(args, "assemble-final")
    return out
