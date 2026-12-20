import re
from urllib.parse import quote

import httpx
from cryptography.fernet import InvalidToken
from fastapi import Depends, APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.auth import SupabaseUser, get_current_user
from app.config import settings
from app.crypto import decrypt_token_data, encrypt_token_data
from app.database import get_db
from app.models import Event, GuestEvent, Photo
from app.services import drive, public_search

router = APIRouter(prefix="/public", tags=["guest gallery"])
PHOTO_TYPES = drive.SUPPORTED_IMAGE_TYPES | {"image/gif", "image/avif", "image/bmp"}
TOKEN_PURPOSE = "guest-gallery-media"


@router.get("/my-events")
def my_events(user: SupabaseUser = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Event.slug, Event.name).join(GuestEvent, GuestEvent.event_id == Event.id)
                      .where(GuestEvent.user_id == user.id, Event.status == "active", Event.published.is_(True))
                      .order_by(GuestEvent.opened_at.desc(), Event.slug))
    return [{"slug": slug, "name": name} for slug, name in rows]


@router.post("/events/{slug}/join")
def join_event(slug: str, user: SupabaseUser = Depends(get_current_user), db: Session = Depends(get_db)):
    event = public_search.get_public_event_by_slug(db, slug)
    db.execute(insert(GuestEvent).values(event_id=event.id, user_id=user.id).on_conflict_do_nothing())
    db.commit()
    return {"slug": event.slug, "name": event.name}


@router.get("/events/{slug}/gallery", dependencies=[Depends(get_current_user)])
def event_gallery(slug: str, db: Session = Depends(get_db)):
    event = public_search.get_public_event_by_slug(db, slug)
    photos, videos = [], []
    if event.gallery_browsing:
        files = drive.list_gallery_media(db, event)
        for item in files.values():
            mime = item["mimeType"]
            if re.fullmatch(r"image/[a-zA-Z0-9.+-]+", mime):
                collection = photos
            elif re.fullmatch(r"video/[a-zA-Z0-9.+-]+", mime):
                collection = videos
            else:
                continue
            token = encrypt_token_data(settings.secret_key, {
                "purpose": TOKEN_PURPOSE, "event": str(event.id), "file": item["id"],
                "name": item["name"], "mime": mime, "key": item.get("resourceKey"),
                "revision": item.get("md5Checksum") or item.get("modifiedTime"),
            })
            collection.append({"id": item["id"], "name": item["name"], "token": token,
                               "previewable": mime in PHOTO_TYPES})
        db.commit()
    return {"browsing": event.gallery_browsing, "photos": photos, "videos": videos}


@router.get("/events/{slug}/media")
def gallery_media(slug: str, token: str, request: Request, preview: bool = False, download: bool = False,
                  db: Session = Depends(get_db)):
    event = public_search.get_public_event_by_slug(db, slug)
    if not event.gallery_browsing:
        raise HTTPException(404, "Gallery browsing is unavailable.")
    try:
        file = decrypt_token_data(settings.secret_key, token, ttl=settings.photo_access_token_minutes * 60)
    except (InvalidToken, ValueError, TypeError) as exc:
        raise HTTPException(403, "This media link expired. Refresh the event to try again.") from exc
    if file.get("purpose") != TOKEN_PURPOSE or file.get("event") != str(event.id):
        raise HTTPException(403, "This media link does not belong to the event.")

    if preview:
        if file["mime"] not in PHOTO_TYPES:
            raise HTTPException(404, "No photo preview is available.")
        jpeg = db.scalar(select(Photo.preview_jpeg).where(
            Photo.event_id == event.id, Photo.drive_file_id == file["file"], Photo.drive_revision == file["revision"],
        ))
        if jpeg:
            return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})

    range_header = request.headers.get("range")
    if range_header and not re.fullmatch(r"bytes=(?:[0-9]{1,19}-[0-9]{0,19}|-[0-9]{1,19})", range_header):
        raise HTTPException(416, "Unsupported byte range.")

    tokens = drive._google_tokens(event.photographer)
    if not tokens.get("provider_token"):
        tokens = drive._store_refreshed_access_token(db, event.photographer, tokens)
    client = httpx.Client(timeout=30)
    upstream = None
    try:
        for attempt in range(2):
            headers = {"Authorization": "Bearer " + tokens["provider_token"], "Accept-Encoding": "identity"}
            if range_header:
                headers["Range"] = range_header
            if file["key"]:
                headers["X-Goog-Drive-Resource-Keys"] = file["file"] + "/" + file["key"]
            source = "https://www.googleapis.com/drive/v3/files/" + quote(file["file"], safe="")
            upstream = client.send(client.build_request("GET", source, headers=headers,
                                   params={"alt": "media", "supportsAllDrives": "true"}), stream=True)
            if upstream.status_code not in (401, 403) or attempt or not tokens.get("provider_refresh_token"):
                break
            upstream.close()
            tokens = drive._store_refreshed_access_token(db, event.photographer, tokens)
        if upstream.status_code == 416:
            raise HTTPException(416, "Unsupported byte range.", headers={"Content-Range": upstream.headers.get("Content-Range", "")})
        if upstream.status_code not in (200, 206):
            code = upstream.status_code
            raise HTTPException(code if code in (401, 403, 404) else 502, "The organizer’s Drive could not serve this file.")
        db.commit()
    except BaseException as exc:
        if upstream is not None:
            upstream.close()
        client.close()
        if isinstance(exc, httpx.HTTPError):
            raise HTTPException(502, "The organizer’s Drive is temporarily unavailable.") from exc
        raise

    def close_stream():
        try:
            upstream.close()
        finally:
            client.close()

    def stream_bytes():
        try:
            yield from upstream.iter_raw()
        finally:
            close_stream()

    attachment = download or (file["mime"].startswith("image/") and file["mime"] not in PHOTO_TYPES)
    response_headers = {
        "Cache-Control": "private, no-store",
        "Content-Disposition": ("attachment" if attachment else "inline") + "; filename*=UTF-8''" + quote(file["name"], safe=""),
        "X-Content-Type-Options": "nosniff",
    }
    for header in ("accept-ranges", "content-length", "content-range"):
        if header in upstream.headers:
            response_headers[header] = upstream.headers[header]
    return StreamingResponse(stream_bytes(), status_code=upstream.status_code,
                             media_type="application/octet-stream" if attachment else file["mime"],
                             headers=response_headers, background=BackgroundTask(close_stream))
