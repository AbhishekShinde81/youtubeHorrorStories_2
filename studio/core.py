"""Shared helpers: config, paths, run folder, JSON IO, ffmpeg, logging."""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / "state"
ASSETS = ROOT / "assets"
FONTS = ASSETS / "fonts"
OUTPUT_ROOT = ROOT / "output"

MOCK = os.environ.get("STUDIO_MOCK") == "1"  # offline dry-run: no network, placeholder media


def env(name: str) -> str:
    """Secret from the environment with stray whitespace/quotes removed (common copy-paste slip)."""
    return (os.environ.get(name) or "").strip().strip('"').strip("'").strip()


def log(stage: str, msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {stage}: {msg}", flush=True)


def load_config(path: Path | None = None) -> dict:
    with open(path or ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def read_json(path: Path, default=None):
    if not Path(path).exists():
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def new_run_dir() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    d = OUTPUT_ROOT / stamp
    d.mkdir(parents=True, exist_ok=True)
    return d


def ffmpeg(args: list[str], stage: str = "ffmpeg") -> None:
    res = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args],
                         capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"{stage}: ffmpeg failed: {res.stderr[-2000:]}")


def probe_duration(path: Path) -> float:
    res = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    return float(res.stdout.strip() or 0)


def resolution(config: dict) -> tuple[int, int]:
    return (1080, 1920) if config["channel"]["format"] == "short" else (1920, 1080)
