"""OAuth2 installed-app flow for the YouTube Data/Analytics APIs. Each
channel gets its own token file (channels.yaml `oauth_token_file`), so
multi-channel setups authorize independently.

One-time setup (see INSTALL.md):
  1. Create a Google Cloud project, enable "YouTube Data API v3" and
     "YouTube Analytics API".
  2. Create an OAuth 2.0 Client ID (type: Desktop app), download the JSON
     as config/secrets/client_secret.json.
  3. Run `python scripts/run.py auth --channel main` once -- opens a
     browser, you approve access, a token is cached to the channel's
     oauth_token_file for all future runs (auto-refreshed).
"""
from __future__ import annotations

from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from core.config import get_channel, resolve_path
from core.logging_setup import get_logger

log = get_logger("publishing.youtube_auth")

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

CLIENT_SECRET_PATH = "config/secrets/client_secret.json"


def _token_path(channel_id: str) -> Path:
    return resolve_path(get_channel(channel_id)["oauth_token_file"])


def run_interactive_auth(channel_id: str) -> Path:
    client_secret = resolve_path(CLIENT_SECRET_PATH)
    if not client_secret.exists():
        raise RuntimeError(
            f"Missing {client_secret}. Download your OAuth client JSON from Google "
            f"Cloud Console and save it there -- see INSTALL.md 'YouTube API setup'."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret), SCOPES)
    creds = flow.run_local_server(port=0)

    token_path = _token_path(channel_id)
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    log.info("Saved OAuth token for channel '%s' to %s", channel_id, token_path)
    return token_path


def get_credentials(channel_id: str) -> Credentials:
    token_path = _token_path(channel_id)
    if not token_path.exists():
        raise RuntimeError(
            f"No OAuth token for channel '{channel_id}' yet. Run: "
            f"python scripts/run.py auth --channel {channel_id}"
        )
    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds
