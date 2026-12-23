"""YouTube upload: video, metadata, AI disclosure flag, custom thumbnail, and scheduled publishing.

One-time setup (on your own computer):  python -m studio.publish.youtube --authorize
That writes token.json; paste its contents into the YOUTUBE_TOKEN_JSON GitHub secret.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..core import ROOT, log

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube"]
TOKEN = ROOT / "token.json"
CLIENT_SECRET = ROOT / "client_secret.json"


def _creds():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    if not TOKEN.exists():
        raise RuntimeError("token.json missing: run `python -m studio.publish.youtube --authorize` locally first")
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
    return creds


def token_channel(creds=None) -> tuple[str, str]:
    """(channel id, channel name) that the token uploads to."""
    from googleapiclient.discovery import build
    yt = build("youtube", "v3", credentials=creds or _creds())
    items = yt.channels().list(part="snippet", mine=True).execute().get("items") or []
    if not items:
        raise RuntimeError("the YouTube token has no channel")
    return items[0]["id"], items[0]["snippet"]["title"]


def check_channel(config: dict, creds=None) -> str:
    """Raises if the token would upload to a different channel than config youtube.channel_id."""
    want = (config.get("youtube") or {}).get("channel_id")
    cid, name = token_channel(creds)
    if want and cid != want:
        raise RuntimeError(
            f"the YouTube token uploads to '{name}' ({cid}), not the channel in config.yaml ({want}). "
            "Make a new token and choose the right channel when Google asks "
            "(python -m studio.publish.youtube --authorize), then update the YOUTUBE_TOKEN_JSON secret.")
    return f"{name} ({cid})"


def publish_time(config: dict) -> datetime | None:
    s = config["schedule"]
    if s["publish_mode"] != "scheduled":
        return None
    now = datetime.now(timezone.utc)
    t = now.replace(hour=s["publish_hour_utc"], minute=0, second=0, microsecond=0)
    if t < now + timedelta(minutes=30):
        t += timedelta(days=1)
    return t


def _clean(text: str) -> str:
    return text.replace("<", "").replace(">", "")  # the API rejects angle brackets


def _tags(tags: list[str]) -> list[str]:
    """YouTube rejects the whole upload if tags exceed 500 characters in total
    (a tag with a space counts its quotes too)."""
    out, total = [], 0
    for t in tags:
        t = _clean(str(t)).strip().lstrip("#")[:60]
        if not t or t.lower() in (o.lower() for o in out):
            continue
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if total + cost > 480:
            break
        out.append(t)
        total += cost
    return out


def upload(config: dict, video: Path, thumb: Path | None, title: str, description: str, tags: list[str]) -> dict:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = _creds()
    check_channel(config, creds)  # never upload to the wrong channel
    yt = build("youtube", "v3", credentials=creds)
    ycfg, mode = config["youtube"], config["schedule"]["publish_mode"]
    status = {"privacyStatus": "public" if mode == "public" else "private",
              "selfDeclaredMadeForKids": bool(ycfg["made_for_kids"]),
              "containsSyntheticMedia": bool(ycfg["contains_synthetic_media"])}
    when = publish_time(config)
    if when:
        status["publishAt"] = when.isoformat().replace("+00:00", "Z")  # requires privacyStatus=private
    if config["channel"]["format"] == "short" and "#shorts" not in title.lower():
        title = f"{title[:90]} #shorts"
    title, description = _clean(title).strip() or "Untitled horror story", _clean(description)
    body = {"snippet": {"title": title[:100], "description": description[:4900], "tags": _tags(tags),
                        "categoryId": ycfg["category_id"], "defaultLanguage": config["channel"]["language"]},
            "status": status}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    log("youtube", f"uploaded https://youtu.be/{vid} status={status}")
    if thumb and thumb.exists():
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
        except Exception as exc:  # noqa: BLE001 - custom thumbnails need a phone-verified channel
            log("youtube", f"thumbnail upload failed (verify your channel at youtube.com/verify): {exc}")
    return {"video_id": vid, "url": f"https://youtu.be/{vid}", "publish_at": status.get("publishAt"),
            "privacy": status["privacyStatus"]}


def _authorize():
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not CLIENT_SECRET.exists():
        raise SystemExit("Put your Google Cloud OAuth 'Desktop app' client file at client_secret.json first.")
    # select_account makes Google show the account and channel picker even if you are signed in
    creds = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES).run_local_server(
        port=0, prompt="consent select_account")
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    cid, name = token_channel(creds)
    print(f"\nThis token uploads to: {name} ({cid})")
    print(f"Saved {TOKEN}. Paste its contents into the YOUTUBE_TOKEN_JSON GitHub secret.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--authorize", action="store_true")
    if ap.parse_args().authorize:
        _authorize()
    else:
        ap.print_help()
