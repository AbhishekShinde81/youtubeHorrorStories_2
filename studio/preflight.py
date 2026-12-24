"""Checks every key and service in about 30 seconds, before any slow work starts.

Fails fast with a message naming the GitHub secret to fix, instead of failing 20 minutes in.
Temporary problems (a service is busy) only warn; wrong or missing keys fail.

    python -m studio.preflight          # same checks the pipeline runs first
"""
from __future__ import annotations

import sys

import requests

from .core import MOCK, ROOT, env, load_config, log


class PreflightError(RuntimeError):
    pass


def _gemini(cfg: dict) -> str:
    key = env("GEMINI_API_KEY")
    if not key:
        raise PreflightError("GEMINI_API_KEY secret is missing")
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 200},
                     headers={"x-goog-api-key": key}, timeout=30)
    if r.status_code in (400, 401, 403):
        raise PreflightError(f"GEMINI_API_KEY was rejected by Google ({r.status_code}). Create a new key at "
                             "https://aistudio.google.com/apikey and update the secret.")
    r.raise_for_status()
    available = {m["name"].split("/", 1)[1] for m in r.json().get("models", [])}
    g = cfg["llm"]["gemini"]
    wanted = [g["model"], *g.get("fallback_models", [])]
    usable = [m for m in wanted if m in available]
    if not usable:
        flash = sorted(m for m in available if "flash" in m)[:6]
        raise PreflightError(f"none of the Gemini models in config.yaml exist any more ({wanted}). "
                             f"Available flash models: {flash}")
    if usable[0] != g["model"]:
        g["model"] = usable[0]
    return f"Gemini OK (using {usable[0]})"


def _cloudflare(cfg: dict) -> str:
    acct, token = env("CLOUDFLARE_ACCOUNT_ID"), env("CLOUDFLARE_API_TOKEN")
    if not acct:
        raise PreflightError("CLOUDFLARE_ACCOUNT_ID secret is missing")
    if not token:
        raise PreflightError("CLOUDFLARE_API_TOKEN secret is missing")
    if len(acct) != 32 or any(c not in "0123456789abcdef" for c in acct.lower()):
        raise PreflightError(
            f"CLOUDFLARE_ACCOUNT_ID doesn't look like an Account ID (it has {len(acct)} characters; it must be "
            "32 letters/digits like 1a2b3c...). Copy it from Cloudflare > Workers AI > Use REST API, "
            "not the email, the token or the account name.")
    model = cfg["image"]["cloudflare"]["model"]
    r = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}",
                      headers={"Authorization": f"Bearer {token}"},
                      json={"prompt": "a small dark room", "steps": 1}, timeout=90)
    body = r.text
    if r.ok:
        return "Cloudflare images OK"
    if "7003" in body or "7000" in body:
        raise PreflightError("Cloudflare can't find that account: CLOUDFLARE_ACCOUNT_ID is wrong. Copy the "
                             "Account ID from Cloudflare > Workers AI > Use REST API.")
    if r.status_code in (401, 403) or '"code":10000' in body or "Authentication" in body:
        raise PreflightError("CLOUDFLARE_API_TOKEN was rejected. Create a new token with the Workers AI "
                             "template and update the secret.")
    if "4006" in body or "daily free allocation" in body:
        return "Cloudflare WARNING: today's free image quota is used up (resets 00:00 UTC); will use the backup"
    # keys work; anything else is a request/model issue the image step handles or reports itself
    return f"Cloudflare keys OK (test image returned {r.status_code}: {body[:150]})"


def _freesound() -> str:
    key = env("FREESOUND_API_KEY")
    if not key:
        return "Freesound WARNING: FREESOUND_API_KEY missing; video will have narration but no music/SFX"
    r = requests.get("https://freesound.org/apiv2/search/text/", params={"query": "wind", "page_size": 1},
                     headers={"Authorization": f"Token {key}"}, timeout=30)
    if r.status_code in (401, 403):
        raise PreflightError("FREESOUND_API_KEY was rejected. Copy the 'Client secret/Api key' value from "
                             "https://freesound.org/apiv2/apply/ (not the Client ID).")
    return "Freesound OK" if r.ok else f"Freesound WARNING: status {r.status_code}, continuing without it if needed"


class UploadBlocked(PreflightError):
    """The YouTube key can't upload to the channel: make the video anyway, skip the upload."""


def _youtube(config: dict) -> str:
    if not (ROOT / "token.json").exists():
        return "YouTube: no token.json, upload will be skipped"
    from .publish.youtube import _creds, check_channel
    try:
        creds = _creds()
    except Exception as exc:  # noqa: BLE001
        raise UploadBlocked(f"YOUTUBE_TOKEN_JSON can't be used ({str(exc)[:150]}). Run "
                             "`python -m studio.publish.youtube --authorize` again and update the secret.")
    try:
        return f"YouTube token OK, uploads to {check_channel(config, creds)}"
    except RuntimeError as exc:
        raise UploadBlocked(f"Wrong YouTube channel: {exc}") from exc


def run(config: dict, upload: bool) -> bool:
    """Checks every key. Returns whether the upload can go ahead; raises only for keys the video needs."""
    if MOCK:
        return upload
    checks = [lambda: _gemini(config) if config["llm"]["provider"] == "gemini" else "LLM: not Gemini, skipped",
              lambda: _cloudflare(config) if config["image"]["provider"] == "cloudflare" else "images: not Cloudflare",
              _freesound]
    if upload:
        checks.append(lambda: _youtube(config))
    errors = []
    for check in checks:
        try:
            log("preflight", check())
        except UploadBlocked as exc:
            upload = False
            log("preflight", f"UPLOAD SKIPPED (the video is still made and saved as the run's download): {exc}")
        except PreflightError as exc:
            errors.append(str(exc))
            log("preflight", f"FAIL: {exc}")
        except requests.RequestException as exc:  # network blip: don't block the run on it
            log("preflight", f"WARNING: check could not complete ({exc})")
    if errors:
        raise PreflightError("Fix these, then run again:\n- " + "\n- ".join(errors))
    return upload


def run_sample(config: dict) -> None:
    """The sample scene needs pictures and sounds only."""
    log("preflight", _cloudflare(config))
    try:
        log("preflight", _freesound())
    except (PreflightError, requests.RequestException) as exc:
        log("preflight", f"WARNING: no music or sound effects ({exc})")


if __name__ == "__main__":
    try:
        run(load_config(), upload=True)
        print("All checks passed.")
    except PreflightError as e:
        print(e)
        sys.exit(1)
