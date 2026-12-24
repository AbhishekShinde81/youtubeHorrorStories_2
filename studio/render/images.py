"""Image generation behind one function: `generate(prompt, out, refs=[...])`.

Providers
- cloudflare   free tier (10k neurons/day, about 100+ FLUX-schnell images/day). No references.
- pollinations no signup, anonymous tier is slow (1 image / 45 s) and low resolution.
- fal          paid. `edit_model` accepts reference images (character sheets), the strongest
               way to keep the same face and costume across shots.

Without references, consistency comes from the production bible: every character has a locked
`visual_prompt` and a fixed seed, repeated verbatim in every shot, plus the vision QA retry loop.
"""
from __future__ import annotations

import base64
import io
import re
import time
import urllib.parse
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

from ..core import FONTS, MOCK, env, log

_last_call = {"pollinations": 0.0}


class DailyCapReached(RuntimeError):
    """Cloudflare's free daily allowance is used up and the run asked to wait for it (no fallback)."""


CAP_MARKERS = ("daily free allocation", " 4029")


class Budget:
    """Tracks paid spend for one run so optional paid providers never exceed config."""

    def __init__(self, limit_usd: float):
        self.limit = float(limit_usd or 0)
        self.spent = 0.0

    def can_spend(self, usd: float) -> bool:
        return self.spent + usd <= self.limit + 1e-9

    def spend(self, usd: float) -> None:
        self.spent += usd


def fit_to_frame(src: Path, out: Path, size: tuple[int, int]) -> None:
    """Center-crop and resize any image to the exact frame size."""
    w, h = size
    im = Image.open(src).convert("RGB")
    scale = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    left, top = (im.width - w) // 2, (im.height - h) // 2
    im.crop((left, top, left + w, top + h)).save(out, quality=95)


def _placeholder(prompt: str, out: Path, size: tuple[int, int], seed: int) -> None:
    import random
    rnd = random.Random(seed)
    im = Image.new("RGB", size, (rnd.randint(10, 60), rnd.randint(10, 40), rnd.randint(10, 60)))
    d = ImageDraw.Draw(im)
    for _ in range(25):
        x, y = rnd.randint(0, size[0]), rnd.randint(0, size[1])
        r = rnd.randint(20, 200)
        d.ellipse([x - r, y - r, x + r, y + r], outline=(80, 80, 90), width=2)
    font = ImageFont.truetype(str(FONTS / "Anton-Regular.ttf"), 34)
    words, line, lines = prompt.split()[:60], "", []
    for wd in words:
        if len(line) + len(wd) > 60:
            lines.append(line)
            line = ""
        line += wd + " "
    lines.append(line)
    d.multiline_text((40, 40), "\n".join(lines), font=font, fill=(220, 220, 220))
    im.save(out, quality=90)


def _small_jpeg(path: Path) -> bytes:
    """Cloudflare only accepts reference images under 512x512."""
    im = Image.open(path).convert("RGB")
    im.thumbnail((504, 504), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def _cloudflare_flux2(url: str, token: str, prompt: str, seed: int, size, refs) -> requests.Response:
    """FLUX.2 takes multipart form data, with up to four reference images."""
    scale = min(1.0, 1536 / max(size))
    form = {"prompt": (None, prompt[:3000]), "seed": (None, str(seed)),
            "width": (None, str(int(size[0] * scale) // 16 * 16)), "height": (None, str(int(size[1] * scale) // 16 * 16))}
    for i, ref in enumerate((refs or [])[:4]):
        form[f"input_image_{i}"] = (f"ref{i}.jpg", _small_jpeg(ref), "image/jpeg")
    return requests.post(url, headers={"Authorization": f"Bearer {token}"}, files=form, timeout=180)


def _cloudflare(prompt: str, cfg: dict, seed: int, size, refs=None) -> bytes:
    acct = env("CLOUDFLARE_ACCOUNT_ID")
    token = env("CLOUDFLARE_API_TOKEN")
    if not acct or not token:
        raise RuntimeError("images: CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN not set")
    model = cfg["cloudflare"]["model"]
    body = {"prompt": prompt[:2000], "steps": min(cfg["cloudflare"].get("steps", 6), 8)}
    if "schnell" not in model:  # schnell takes only prompt + steps (fixed 1024x1024, no seed)
        body.update(seed=seed, width=min(size[0], 1920), height=min(size[1], 1920))
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
    for _ in range(4):
        if "flux-2" in model:
            r = _cloudflare_flux2(url, token, prompt, seed, size, refs)
            break
        r = requests.post(url, headers={"Authorization": f"Bearer {token}"}, json=body, timeout=180)
        bad = re.search(r"unevaluated properties '/(\w+)'", r.text) if r.status_code == 400 else None
        if not bad or bad.group(1) not in body or bad.group(1) == "prompt":
            break
        log("images", f"cloudflare model rejects '{bad.group(1)}'; retrying without it")
        body.pop(bad.group(1))
    if r.status_code >= 400:
        if "7003" in r.text or "7000" in r.text:
            raise RuntimeError("cloudflare: request could not be routed; CLOUDFLARE_ACCOUNT_ID looks wrong "
                               "(it must be the 32-character Account ID from the Workers AI page)")
        raise RuntimeError(f"cloudflare {r.status_code}: {r.text[:300]}")
    if r.headers.get("content-type", "").startswith("image/"):
        return r.content
    return base64.b64decode(r.json()["result"]["image"])


def _pollinations(prompt: str, cfg: dict, seed: int, size) -> bytes:
    wait = cfg["pollinations"].get("request_delay_sec", 46) - (time.time() - _last_call["pollinations"])
    if wait > 0:
        time.sleep(wait)
    w, h = size
    scale = (768 * 768 / (w * h)) ** 0.5
    url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt[:1500], safe="")
    for _ in range(6):
        r = requests.get(url, params={"width": int(w * scale), "height": int(h * scale), "seed": seed, "nologo": "true"},
                         timeout=180)
        _last_call["pollinations"] = time.time()
        if r.status_code not in (402, 429, 503):
            break
        time.sleep(min(int(r.headers.get("Retry-After", "15") or 15), 60) + 5)
    if r.status_code >= 400:
        raise RuntimeError(f"pollinations {r.status_code}: {r.text[:200]}")
    return r.content


def _data_uri(path: Path) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(Path(path).read_bytes()).decode()


def fal_run(model: str, payload: dict, timeout_sec: int = 900) -> dict:
    """Submit to fal's queue API and wait for the result."""
    key = env("FAL_KEY")
    if not key:
        raise RuntimeError("FAL_KEY not set")
    h = {"Authorization": f"Key {key}"}
    sub = requests.post(f"https://queue.fal.run/{model}", headers=h, json=payload, timeout=60)
    sub.raise_for_status()
    job = sub.json()
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        st = requests.get(job["status_url"], headers=h, timeout=60).json()
        if st.get("status") == "COMPLETED":
            return requests.get(job["response_url"], headers=h, timeout=60).json()
        if st.get("status") in ("FAILED", "ERROR"):
            raise RuntimeError(f"fal job failed: {st}")
        time.sleep(4)
    raise RuntimeError("fal job timed out")


def _fal(prompt: str, cfg: dict, seed: int, size, refs: list[Path]) -> bytes:
    ar = "9:16" if size[1] > size[0] else "16:9"
    if refs:
        res = fal_run(cfg["fal"]["edit_model"], {"prompt": prompt, "image_urls": [_data_uri(p) for p in refs[:4]],
                                                  "aspect_ratio": ar, "num_images": 1})
    else:
        res = fal_run(cfg["fal"]["t2i_model"], {"prompt": prompt, "aspect_ratio": ar, "num_images": 1, "seed": seed})
    return requests.get(res["images"][0]["url"], timeout=120).content


SOFTEN = {"blood": "dark stains", "bloody": "stained", "corpse": "still figure", "dead body": "still figure",
          "gore": "shadow", "naked": "bare-shouldered", "nude": "shrouded", "severed": "detached", "wound": "scar",
          "skull": "pale face", "bones": "branches", "kill": "loom over", "murder": "menace", "flesh": "skin"}


def soften(prompt: str) -> str:
    """Tone down words that trip image-model safety filters on ordinary horror prompts."""
    out = prompt
    for k, v in SOFTEN.items():
        out = re.sub(rf"\b{k}\b", v, out, flags=re.I)
    return out + ", tasteful, implied horror, no gore"


def _with_retries(provider, prompt, cfg, seed, size, refs) -> bytes:
    for attempt in range(3):
        try:
            if provider == "cloudflare":
                return _cloudflare(prompt, cfg, seed, size, refs)
            if provider == "pollinations":
                return _pollinations(prompt, cfg, seed, size)
            if provider == "fal":
                return _fal(prompt, cfg, seed, size, refs or [])
            raise ValueError(f"unknown image provider {provider!r}")
        except ValueError:
            raise
        except Exception as exc:  # noqa: BLE001
            log("images", f"{provider} attempt {attempt + 1} failed: {str(exc)[:200]}")
            if attempt == 2 or any(m in str(exc) for m in ("daily free allocation", " 4029", "looks wrong")):
                raise
            if "NSFW" in str(exc) or "safety" in str(exc).lower():
                prompt = soften(prompt)
            time.sleep(10 * (attempt + 1))
    raise RuntimeError("unreachable")


def generate(prompt: str, out: Path, cfg: dict, size: tuple[int, int], seed: int = 7,
             refs: list[Path] | None = None, budget: Budget | None = None, fit: bool = True) -> Path:
    """Render one image to `out` at exactly `size` (cropped). Falls back to the free provider
    when the paid reference provider is unset or over budget."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = out.with_suffix(".raw.jpg")
    if MOCK:
        _placeholder(prompt, out, size, seed)
        return out

    provider = cfg["provider"]
    ref_provider = cfg.get("reference_provider") or ""
    cost = cfg.get("fal", {}).get("cost_per_image_usd", 0.04)
    if refs and ref_provider == "fal" and budget and budget.can_spend(cost):
        provider = "fal"
    if provider == "fal" and budget is not None and not budget.can_spend(cost):
        provider = "cloudflare"

    chain = [provider] + (["pollinations"] if provider == "cloudflare" else []) + (["cloudflare"] if provider == "fal" else [])
    for i, prov in enumerate(chain):
        try:
            data = _with_retries(prov, prompt, cfg, seed, size, refs)
            if prov == "fal" and budget:
                budget.spend(cost)
            raw.write_bytes(data)
            break
        except Exception as exc:  # noqa: BLE001 - provider errors vary widely
            if prov == "cloudflare" and cfg.get("on_daily_cap") == "wait" and any(m in str(exc) for m in CAP_MARKERS):
                raise DailyCapReached(str(exc)[:200]) from exc
            if i == len(chain) - 1:
                raise
            log("images", f"{prov} unavailable ({str(exc)[:120]}); falling back to {chain[i + 1]}")
    if fit:
        fit_to_frame(raw, out, size)
        raw.unlink(missing_ok=True)
    else:
        raw.rename(out)
    return out
