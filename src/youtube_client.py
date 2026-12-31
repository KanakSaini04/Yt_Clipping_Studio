"""YouTube Data API v3 & Analytics OAuth client for Yt_Clipping (separate token from BrainBounce_yt)."""

from __future__ import annotations

import json

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from .config import PROJECT_ROOT

SECRETS_DIR = PROJECT_ROOT / "secrets"
CLIENT_SECRET = SECRETS_DIR / "youtube_client_secret.json"
TOKEN_PATH = SECRETS_DIR / "token.json"

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",       # Read & reply to comments
    "https://www.googleapis.com/auth/yt-analytics.readonly",   # YouTube Analytics API
]


def _token_has_all_scopes() -> bool:
    try:
        data = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
        saved = set(data.get("scopes") or [])
        return set(SCOPES).issubset(saved)
    except Exception:
        return False


def _get_credentials(force_reauth: bool = False) -> Credentials:
    if not CLIENT_SECRET.exists():
        raise FileNotFoundError(
            f"Missing OAuth client file: {CLIENT_SECRET}\n"
            "Copy your Google Cloud Desktop OAuth JSON there as youtube_client_secret.json."
        )

    creds = None
    if TOKEN_PATH.exists() and not force_reauth:
        if _token_has_all_scopes():
            creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
        else:
            print(">>> Existing token lacks analytics/comments scopes. Re-authorizing...")

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token and not force_reauth:
            creds.refresh(Request())
        else:
            print(">>> Opening browser to authorize your NEW YouTube clipping channel...")
            print(">>> Includes: Upload + Read + Comments Reply + Analytics.")
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
            creds = flow.run_local_server(port=0)
        SECRETS_DIR.mkdir(parents=True, exist_ok=True)
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")

    return creds


def get_youtube_service(force_reauth: bool = False):
    """Return authenticated YouTube Data API v3 service."""
    return build("youtube", "v3", credentials=_get_credentials(force_reauth=force_reauth))


def get_youtube_analytics_service(force_reauth: bool = False):
    """Return authenticated YouTube Analytics API v2 service."""
    return build("youtubeAnalytics", "v2", credentials=_get_credentials(force_reauth=force_reauth))
