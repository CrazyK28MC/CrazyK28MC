"""Resumable YouTube upload via the Data API v3, with scheduled publish
support. Quota cost: videos.insert = 1600 units (~6/day on the free daily
cap before requesting an increase -- see README's tool comparison table).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import googleapiclient.errors
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from core.logging_setup import get_logger
from publishing.youtube_auth import get_credentials

log = get_logger("publishing.youtube_uploader")

CATEGORY_GAMING = "20"


@dataclass
class UploadResult:
    youtube_video_id: str
    url: str


def _get_service(channel_id: str):
    creds = get_credentials(channel_id)
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def upload_short(channel_id: str, video_path: Path, title: str, description: str,
                  hashtags: list[str], publish_at_iso: str | None = None,
                  thumbnail_path: Path | None = None, made_for_kids: bool = False,
                  max_retries: int = 4) -> UploadResult:
    """`publish_at_iso` (RFC3339, UTC, e.g. '2026-08-12T13:00:00Z') schedules
    a private upload to go public at that time; omit to publish immediately."""
    service = _get_service(channel_id)

    tags = [h.lstrip("#") for h in hashtags if h.strip("#")]
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags[:500],
            "categoryId": CATEGORY_GAMING,
        },
        "status": {
            "selfDeclaredMadeForKids": made_for_kids,
            "privacyStatus": "private" if publish_at_iso else "public",
        },
    }
    if publish_at_iso:
        body["status"]["publishAt"] = publish_at_iso

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = service.videos().insert(part="snippet,status", body=body, media_body=media)

    response = _execute_resumable(request, max_retries)
    video_id = response["id"]
    log.info("Uploaded video id=%s title=%r channel=%s", video_id, title, channel_id)

    if thumbnail_path and thumbnail_path.exists():
        try:
            service.thumbnails().set(videoId=video_id, media_body=str(thumbnail_path)).execute()
        except googleapiclient.errors.HttpError as e:
            log.warning("Thumbnail upload failed (channel may not be eligible for custom "
                        "thumbnails yet -- needs phone verification in YouTube Studio): %s", e)

    return UploadResult(youtube_video_id=video_id, url=f"https://youtube.com/shorts/{video_id}")


def _execute_resumable(request, max_retries: int):
    response = None
    retry = 0
    backoff = 2
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                log.info("Upload progress: %d%%", int(status.progress() * 100))
        except googleapiclient.errors.HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and retry < max_retries:
                retry += 1
                log.warning("Transient upload error (attempt %d/%d): %s -- retrying in %ds",
                            retry, max_retries, e, backoff)
                time.sleep(backoff)
                backoff *= 2
                continue
            raise
    return response
