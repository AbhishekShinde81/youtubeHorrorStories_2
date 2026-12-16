"""Visual themes. Each story picks one; it drives image prompts, motion prompts,
colour grade, captions and thumbnail typography so the whole video stays consistent."""
from __future__ import annotations

STYLES: dict[str, dict] = {
    "realistic_cinematic": {
        "label": "Realistic cinematic",
        "prompt": ("photorealistic cinematic film still, shot on ARRI Alexa, 35mm anamorphic lens, "
                   "natural skin texture, volumetric low-key lighting, deep shadows, subtle film grain, "
                   "muted teal and amber grade, shallow depth of field, ultra detailed"),
        "negative": "cartoon, anime, illustration, painting, 3d render, plastic skin, extra fingers, text, watermark",
        "sheet": "photorealistic character reference sheet, neutral grey studio backdrop, soft key light",
        "grade": "eq=contrast=1.08:saturation=0.82:gamma=0.95,curves=preset=darker,vignette=PI/5",
        "grain": 10,
        "font": "Anton-Regular.ttf",
        "caption_color": "&H00FFFFFF",
        "thumb_text_color": (255, 255, 255),
        "thumb_accent": (220, 20, 20),
    },
    "vintage_film": {
        "label": "Vintage 1970s film",
        "prompt": ("1970s horror film still, Kodak Ektachrome, heavy film grain, faded warm colors, "
                   "soft halation, practical lighting, period-accurate set dressing, realistic"),
        "negative": "modern, digital, clean, cartoon, anime, text, watermark",
        "sheet": "1970s film costume test photograph, plain backdrop",
        "grade": "colorbalance=rs=.08:gs=.02:bs=-.08,eq=saturation=0.7:contrast=1.05,curves=preset=vintage,vignette=PI/4",
        "grain": 22,
        "font": "SpecialElite-Regular.ttf",
        "caption_color": "&H00C8F0FF",
        "thumb_text_color": (255, 236, 200),
        "thumb_accent": (200, 60, 20),
    },
    "found_footage_vhs": {
        "label": "Found footage VHS",
        "prompt": ("found footage VHS camcorder frame, 1990s home video, low resolution, chromatic aberration, "
                   "tape noise, harsh on-camera light, realistic, unsettling candid framing"),
        "negative": "cinematic, clean, cartoon, anime, illustration, text, watermark",
        "sheet": "1990s camcorder still of the person, plain wall",
        "grade": "eq=saturation=0.75:contrast=1.15,rgbashift=rh=3:bh=-3,noise=alls=18:allf=t,vignette=PI/4",
        "grain": 0,
        "font": "SpecialElite-Regular.ttf",
        "caption_color": "&H00FFFFFF",
        "thumb_text_color": (255, 255, 255),
        "thumb_accent": (255, 40, 40),
    },
    "cartoon_3d": {
        "label": "Dark 3D animated",
        "prompt": ("dark stylized 3D animated film still, high-end feature animation, expressive characters, "
                   "subsurface scattering, moody rim lighting, eerie atmosphere, detailed environment"),
        "negative": "photo, live action, 2d, flat, text, watermark",
        "sheet": "3D animated character turnaround model sheet, front side back views, plain backdrop",
        "grade": "eq=contrast=1.05:saturation=0.95,vignette=PI/5",
        "grain": 4,
        "font": "Creepster-Regular.ttf",
        "caption_color": "&H00FFFFFF",
        "thumb_text_color": (255, 240, 90),
        "thumb_accent": (120, 0, 160),
    },
    "cartoon_2d": {
        "label": "2D cartoon",
        "prompt": ("dark 2D cartoon illustration, bold clean outlines, flat cel shading, limited eerie palette, "
                   "hand-drawn animation background, spooky but stylized"),
        "negative": "photo, realistic, 3d render, text, watermark",
        "sheet": "2D cartoon character model sheet, front side back, expressions, flat colors, white backdrop",
        "grade": "eq=contrast=1.04:saturation=1.0",
        "grain": 0,
        "font": "Bangers-Regular.ttf",
        "caption_color": "&H00FFFFFF",
        "thumb_text_color": (255, 255, 255),
        "thumb_accent": (255, 120, 0),
    },
    "dark_anime": {
        "label": "Dark anime",
        "prompt": ("dark anime film still, detailed cel animation, dramatic lighting, horror anime atmosphere, "
                   "painted background, cinematic composition"),
        "negative": "photo, realistic, 3d, western cartoon, text, watermark",
        "sheet": "anime character model sheet, front side back views, expressions, plain backdrop",
        "grade": "eq=contrast=1.06:saturation=0.9,vignette=PI/5",
        "grain": 3,
        "font": "Anton-Regular.ttf",
        "caption_color": "&H00FFFFFF",
        "thumb_text_color": (255, 255, 255),
        "thumb_accent": (200, 0, 60),
    },
    "graphic_novel": {
        "label": "Graphic novel",
        "prompt": ("horror graphic novel panel, heavy ink shadows, cross-hatching, muted watercolor wash, "
                   "dramatic angles, Mignola-inspired chiaroscuro"),
        "negative": "photo, 3d render, text, speech bubble, watermark",
        "sheet": "graphic novel character design sheet, ink and wash, plain paper backdrop",
        "grade": "eq=contrast=1.12:saturation=0.75,vignette=PI/4",
        "grain": 6,
        "font": "Bangers-Regular.ttf",
        "caption_color": "&H00FFFFFF",
        "thumb_text_color": (255, 255, 255),
        "thumb_accent": (230, 30, 30),
    },
}


def get(name: str) -> dict:
    if name not in STYLES:
        raise KeyError(f"unknown style {name!r}; options: {', '.join(STYLES)}")
    return STYLES[name]
