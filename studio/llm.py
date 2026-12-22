"""One interface over Gemini, Anthropic and any OpenAI-compatible endpoint.

Every agent calls `ask_json(system, prompt)` and gets a parsed dict back.
`look(...)` sends images too (used by the continuity / vision QA checks).
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
from pathlib import Path

import requests

from .core import MOCK, log


class LLMError(RuntimeError):
    pass


def _extract_json(text: str):
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=0)
    text = text[start:]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # trim trailing junk after the last closing brace
        end = max(text.rfind("}"), text.rfind("]"))
        return json.loads(text[: end + 1])


def _b64(path: Path) -> tuple[str, str]:
    data = Path(path).read_bytes()
    mime = "image/png" if str(path).endswith(".png") else "image/jpeg"
    return mime, base64.b64encode(data).decode()


class LLM:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.provider = cfg["provider"]
        self.temperature = cfg.get("temperature", 0.9)

    # -- public -------------------------------------------------------------
    def ask_json(self, system: str, prompt: str, images: list[Path] | None = None,
                 temperature: float | None = None, mock=None):
        if MOCK:
            if mock is None:
                raise LLMError("mock mode: agent supplied no mock response")
            return mock() if callable(mock) else mock
        system = system + "\n\nRespond with ONLY valid JSON. No markdown, no commentary."
        last = None
        for attempt in range(4):
            try:
                text = self._call(system, prompt, images or [], temperature)
                return _extract_json(text)
            except (json.JSONDecodeError, requests.RequestException, LLMError) as exc:
                last = exc
                log("llm", f"attempt {attempt + 1} failed: {str(exc)[:200]}")
                # free tiers rate-limit per minute: back off hard on 429
                time.sleep((30 if "429" in str(exc) else 5) * (attempt + 1))
        raise LLMError(f"LLM failed after 4 attempts: {last}")

    # -- providers ------------------------------------------------------------
    def _call(self, system, prompt, images, temperature):
        t = self.temperature if temperature is None else temperature
        if self.provider == "gemini":
            return self._gemini(system, prompt, images, t)
        if self.provider == "anthropic":
            return self._anthropic(system, prompt, images, t)
        if self.provider == "openai_compat":
            return self._openai(system, prompt, images, t)
        raise LLMError(f"unknown llm.provider {self.provider!r}")

    def _gemini(self, system, prompt, images, t):
        """Tries the configured model, then each fallback. Google retires model ids often
        (a retired id returns 404), so the first id that answers is remembered for the run."""
        key = os.environ.get("GEMINI_API_KEY") or _missing("GEMINI_API_KEY")
        gcfg = self.cfg["gemini"]
        models = [gcfg["model"], *gcfg.get("fallback_models", [])]
        parts = [{"text": prompt}]
        for img in images:
            mime, data = _b64(img)
            parts.append({"inline_data": {"mime_type": mime, "data": data}})
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": t, "responseMimeType": "application/json"},
        }
        errors = []
        for model in dict.fromkeys(models):
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key}, json=body, timeout=300)
            if r.status_code == 404:
                errors.append(f"{model}: 404 (retired or unknown)")
                continue
            if r.status_code >= 400:
                raise LLMError(f"gemini {model} {r.status_code}: {r.text[:400]}")
            if gcfg["model"] != model:
                log("llm", f"gemini model {gcfg['model']!r} unavailable, using {model!r}")
                gcfg["model"] = model
            cand = r.json()["candidates"][0]
            return "".join(p.get("text", "") for p in cand["content"]["parts"])
        raise LLMError("no Gemini model in config answered: " + "; ".join(errors) +
                       ". Set llm.gemini.model in config.yaml to a current id from aistudio.google.com")

    def _anthropic(self, system, prompt, images, t):
        key = os.environ.get("ANTHROPIC_API_KEY") or _missing("ANTHROPIC_API_KEY")
        content = []
        for img in images:
            mime, data = _b64(img)
            content.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}})
        content.append({"type": "text", "text": prompt})
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            json={"model": self.cfg["anthropic"]["model"], "max_tokens": 16000, "system": system,
                  "temperature": t, "messages": [{"role": "user", "content": content}]},
            timeout=600)
        if r.status_code >= 400:
            raise LLMError(f"anthropic {r.status_code}: {r.text[:400]}")
        return "".join(b.get("text", "") for b in r.json()["content"] if b["type"] == "text")

    def _openai(self, system, prompt, images, t):
        c = self.cfg["openai_compat"]
        key = os.environ.get(c.get("api_key_env", "OPENAI_API_KEY")) or _missing(c.get("api_key_env"))
        content = [{"type": "text", "text": prompt}]
        for img in images:
            mime, data = _b64(img)
            content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}})
        r = requests.post(
            f"{c['base_url'].rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": c["model"], "temperature": t,
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]},
            timeout=600)
        if r.status_code >= 400:
            raise LLMError(f"openai_compat {r.status_code}: {r.text[:400]}")
        return r.json()["choices"][0]["message"]["content"]


def _missing(name):
    raise LLMError(f"{name} is not set (needed by the configured llm.provider)")
