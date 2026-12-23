"""Free AI image-to-video through public Hugging Face Spaces (ZeroGPU).

The Spaces run open models (Wan 2.2: Apache 2.0). A free Hugging Face account has about 5 GPU
minutes a day, enough for roughly 6-8 short clips; without HF_TOKEN the allowance is smaller and
shared. Spaces change without notice, so arguments are matched by name against the live API and
several Spaces are tried in order. Callers must be ready to fall back to camera moves."""
from __future__ import annotations

import math
import shutil
from pathlib import Path

from ..core import env, log


class Exhausted(RuntimeError):
    """No Space can make another clip in this run."""


def _name(p: dict) -> str:
    return str(p.get("parameter_name") or p.get("label") or "").lower()


def pick_endpoint(api: dict) -> tuple[str, list[dict]]:
    """First named endpoint that takes a picture and a prompt."""
    for name, ep in (api.get("named_endpoints") or {}).items():
        params = ep.get("parameters") or []
        names = [_name(p) for p in params]
        if any("image" in n for n in names) and any(n == "prompt" for n in names):
            return name, params
    raise RuntimeError("no image-to-video endpoint found")


def arguments(params: list[dict], image, prompt: str, seconds: float, seed: int) -> dict:
    """Only what we care about; everything else keeps the Space's own default."""
    kw, image_set = {}, False
    for p in params:
        n = _name(p)
        if "image" in n and "last" not in n and "end" not in n and not image_set:
            kw[p["parameter_name"]], image_set = image, True
        elif "image" in n and not p.get("parameter_has_default"):
            kw[p["parameter_name"]] = None
        elif n == "prompt":
            kw[p["parameter_name"]] = prompt
        elif "duration" in n or n == "seconds":
            kw[p["parameter_name"]] = seconds
        elif n == "seed":
            kw[p["parameter_name"]] = seed
        elif n == "randomize_seed":
            kw[p["parameter_name"]] = False
    return kw


def find_video(result) -> str | None:
    if isinstance(result, dict):
        result = list(result.values())
    if isinstance(result, (list, tuple)):
        return next((v for v in map(find_video, result) if v), None)
    if isinstance(result, (str, Path)) and str(result).lower().endswith((".mp4", ".webm", ".mov")):
        return str(result)
    return None


class SpaceAnimator:
    def __init__(self, cfg: dict):
        self.spaces = list(cfg["spaces"])
        self.max_seconds = float(cfg.get("max_clip_seconds", 5))
        self.timeout = float(cfg.get("timeout_sec", 600))
        self.token = env("HF_TOKEN") or None
        self._clients: dict = {}

    def _client(self, space: str):
        if space not in self._clients:
            from gradio_client import Client
            client = Client(space, token=self.token, verbose=False)
            self._clients[space] = (client, *pick_endpoint(client.view_api(print_info=False, return_format="dict")))
        return self._clients[space]

    def animate(self, image: Path, prompt: str, seconds: float, out: Path, seed: int = 42) -> Path:
        from gradio_client import handle_file
        seconds = min(math.ceil(seconds * 2) / 2, self.max_seconds)
        while self.spaces:
            space = self.spaces[0]
            try:
                client, endpoint, params = self._client(space)
                kw = arguments(params, handle_file(str(image)), prompt, seconds, seed)
                video = find_video(client.submit(api_name=endpoint, **kw).result(timeout=self.timeout))
                if not video:
                    raise RuntimeError("the Space returned no video")
                shutil.copyfile(video, out)
                log("motion", f"AI clip {out.stem} made with {space} ({seconds:g}s)")
                return out
            except Exception as exc:  # noqa: BLE001 - Spaces fail in many ways
                msg = (str(exc) or type(exc).__name__)[:300]
                log("motion", f"{space} failed: {msg}")
                self.spaces.pop(0)
                if "gpu quota" in msg.lower():  # the quota belongs to the account, not to one Space
                    self.spaces.clear()
        raise Exhausted("no free AI motion left today")
