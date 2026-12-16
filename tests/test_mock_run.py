"""Offline end-to-end smoke test: STUDIO_MOCK=1 python -m pytest tests -q"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_mock_pipeline_renders_video():
    env = {**os.environ, "STUDIO_MOCK": "1"}
    res = subprocess.run([sys.executable, "-m", "studio.pipeline", "--force", "--no-upload"],
                         cwd=ROOT, env=env, capture_output=True, text=True, timeout=1800)
    assert res.returncode == 0, res.stdout + res.stderr
    runs = sorted((ROOT / "output").glob("*/final.mp4"))
    assert runs and runs[-1].stat().st_size > 100_000
