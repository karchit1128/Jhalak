import asyncio
import ipaddress
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import PurePath
from tempfile import SpooledTemporaryFile
from threading import BoundedSemaphore
from urllib.parse import quote, urlparse
from zipfile import ZIP_STORED, ZipFile

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.background import BackgroundTask

from app.config import settings
from app.auth import SupabaseUser, get_current_user, security
from app.database import get_db
from app.models import Photo, SearchSession
from app.photo_access import create_photo_access_token, verify_photo_access_token
from app.rate_limit import client_ip, public_search_limiter
from app.schemas import PublicEventResponse, PublicPhotoResponse, PublicSearchResponse
from app.services import drive as drive_service
from app.services import faces, public_search

router = APIRouter(prefix="/public", tags=["public"])
search_slots = asyncio.Semaphore(settings.search_parallelism)
zip_slots = BoundedSemaphore(2)
MAX_ZIP_BYTES = 512 * 1024 * 1024


class ZipPhoto(BaseModel):
    id: uuid.UUID
    access_token: str = Field(min_length=1, max_length=1024)


class ZipRequest(BaseModel):
    photos: list[ZipPhoto] = Field(min_length=1, max_length=200)


class PhotoLinkRenewal(BaseModel):
    photos: list[ZipPhoto] = Field(min_length=1, max_length=settings.max_search_results)


def get_search_user(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(security)) -> SupabaseUser:
    token = settings.local_test_guest_token
    hosts = {"localhost", "127.0.0.1", "::1"}
    if (credentials and len(token) >= 32 and settings.app_environment.lower() == "development"
        and urlparse(settings.database_url).hostname in hosts and urlparse(settings.frontend_url).hostname in hosts
        and secrets.compare_digest(credentials.credentials, token)):
        try:
            loopback = request.client is not None and ipaddress.ip_address(request.client.host).is_loopback
        except ValueError:
            loopback = False
        if not loopback:
            raise HTTPException(403, "Test guest access is only available on this computer.")
        return SupabaseUser(uuid.UUID("00000000-0000-4000-8000-000000000002"), "guest-test@example.invalid", "Test guest")
    return get_current_user(request, credentials)


@router.head("/events/{slug}", status_code=204)
def public_event_availability(slug: str, db: Session = Depends(get_db)):
    try:
        public_search.get_public_event_by_slug(db, slug)
    except HTTPException as exc:
        if exc.status_code == 404:
            return Response(status_code=404, headers={"Cache-Control": "no-store"})
        raise
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/events/{slug}", response_model=PublicEventResponse)
def get_public_event(slug: str, db: Session = Depends(get_db)):
    event = public_search.get_public_event_by_slug(db, slug)

    photos_indexed = (
        db.query(func.count(Photo.id))
        .filter(Photo.event_id == event.id, Photo.face_count > 0)
        .scalar()
        or 0
    )

    return {
        "name": event.name,
        "slug": event.slug,
        "photos_indexed": photos_indexed,
        "ready": photos_indexed > 0,
        "observed_at": datetime.now(timezone.utc),
    }


@router.get("/events/{slug}/photo-updates")
def public_event_photo_updates(
    slug: str,
    since: datetime,
    user: SupabaseUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = public_search.get_public_event_by_slug(db, slug)
    event_id = event.id
    try:
        drive_ids = drive_service.list_search_photo_ids(db, event)
        db.commit()
    except HTTPException:
        db.rollback()
        drive_ids = None

    # A Drive listing can take time. Check that guests still have access before returning its results.
    if public_search.get_public_event_by_slug(db, slug).id != event_id:
        raise HTTPException(404, "Event not found")

    last_search = db.scalar(select(func.max(SearchSession.searched_at)).where(
        SearchSession.event_id == event_id, func.lower(SearchSession.guest_email) == user.email.lower(),
    ))
    now = datetime.now(timezone.utc)
    cutoff = min(last_search or since.replace(tzinfo=since.tzinfo or timezone.utc), now)
    photos = db.execute(select(Photo.drive_file_id, Photo.created_at, Photo.face_count, Photo.processing_status)
                        .where(Photo.event_id == event_id)).all()
    new_photos = [photo for photo in photos if photo.created_at > cutoff]
    return {
        "ready": any((photo.face_count or 0) > 0 for photo in photos),
        "new_searchable": sum((photo.face_count or 0) > 0 for photo in new_photos),
        "new_indexing": sum(photo.processing_status in ("pending", "queued", "processing") for photo in new_photos),
        "new_other": sum(
            (photo.face_count or 0) == 0 and photo.processing_status not in ("pending", "queued", "processing")
            for photo in new_photos
        ),
        "waiting_for_sync": len(drive_ids - {photo.drive_file_id for photo in photos}) if drive_ids is not None else None,
    }


@router.post("/events/{slug}/search", response_model=PublicSearchResponse)
async def search_public_event(
    request: Request,
    slug: str,
    privacy_consent: bool = Form(...),
    selfie: UploadFile = File(...),
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
):
    allowed, retry_after = await run_in_threadpool(public_search_limiter.check, client_ip(request))
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many searches. Please wait before trying again.",
            headers={"Retry-After": str(retry_after)},
        )
    if not privacy_consent:
        raise HTTPException(status_code=400, detail="Privacy consent is required")
    if selfie.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(status_code=415, detail="Upload a JPEG, PNG, or WebP image")
    if selfie.size is not None and selfie.size > settings.max_selfie_bytes:
        raise HTTPException(status_code=413, detail="Selfie file is too large")

    selfie_bytes = await selfie.read(settings.max_selfie_bytes + 1)
    await selfie.close()
    if len(selfie_bytes) > settings.max_selfie_bytes:
        raise HTTPException(status_code=413, detail="Selfie file is too large")
    try:
        await asyncio.wait_for(search_slots.acquire(), timeout=10)
    except TimeoutError as exc:
        raise HTTPException(503, "Several guests are searching. Please try again in a moment.", headers={"Retry-After": "5"}) from exc
    try:
        return await run_in_threadpool(_run_search, db, slug, selfie_bytes, request, credentials)
    finally:
        search_slots.release()


def _run_search(db, slug, selfie_bytes, request, credentials):
    user = get_search_user(request, credentials) if request.headers.get("authorization") else None
    return public_search.search_event_photos(
        db,
        public_search.get_public_event_by_slug(db, slug),
        selfie_bytes,
        (user.name or user.email)[:255] if user else None,
        None,
        user.email[:255] if user else None,
        user.id if user else None,
    )


@router.get("/events/{slug}/photos/matches", response_model=PublicSearchResponse | None)
def get_saved_guest_matches(
    slug: str,
    response: Response,
    user: SupabaseUser = Depends(get_search_user),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "private, no-store"
    event = public_search.get_public_event_by_slug(db, slug)
    return public_search.saved_guest_matches(db, event, user.id)


def _authorized_photo(slug: str, photo_id: uuid.UUID, token: str, db: Session) -> Photo:
    event = public_search.get_public_event_by_slug(db, slug)
    photo = (
        db.query(Photo)
        .filter(Photo.id == photo_id, Photo.event_id == event.id, Photo.processed_at.is_not(None))
        .first()
    )
    if photo is None or not photo.drive_url:
        raise HTTPException(status_code=404, detail="Photo not found")
    session_id = verify_photo_access_token(token, event.id, photo.id, photo.drive_revision)
    if db.query(SearchSession.id).filter(SearchSession.id == session_id, SearchSession.event_id == event.id).first() is None:
        raise HTTPException(403, "Photo access link is no longer available. Search again to get a new link.")
    return photo


@router.post("/events/{slug}/photos/renew", response_model=list[PublicPhotoResponse])
def renew_photo_links(
    slug: str,
    body: PhotoLinkRenewal,
    user: SupabaseUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = public_search.get_public_event_by_slug(db, slug)
    if not user.email_confirmed:
        return []

    photos = {photo.id: photo for photo in db.scalars(select(Photo).where(
        Photo.event_id == event.id,
        Photo.id.in_([item.id for item in body.photos]),
        Photo.processed_at.is_not(None),
        Photo.drive_url.is_not(None),
    ))}
    grants = {}
    for item in body.photos:
        photo = photos.get(item.id)
        if photo is None:
            continue
        try:
            grants[photo.id] = verify_photo_access_token(
                item.access_token, event.id, photo.id, photo.drive_revision, allow_expired=True,
            )
        except HTTPException:
            continue
    if not grants:
        return []

    owned_sessions = set(db.scalars(select(SearchSession.id).where(
        SearchSession.event_id == event.id,
        SearchSession.id.in_(set(grants.values())),
        func.lower(SearchSession.guest_email) == user.email.lower(),
        SearchSession.searched_at >= func.now() - timedelta(days=settings.search_session_retention_days),
    )))
    return [
        PublicPhotoResponse(id=photo_id, access_token=create_photo_access_token(
            event.id, photo_id, session_id, photos[photo_id].drive_revision,
        ))
        for photo_id, session_id in grants.items()
        if session_id in owned_sessions
    ]


@router.get("/events/{slug}/photos/{photo_id}/download")
def download_public_photo(slug: str, photo_id: uuid.UUID, token: str, inline: bool = False, db: Session = Depends(get_db)):
    photo = _authorized_photo(slug, photo_id, token, db)
    if inline and photo.mime_type in drive_service.JPEG_PREVIEW_IMAGE_TYPES:
        return preview_public_photo(slug, photo_id, token, db)
    image_bytes = drive_service.download_photo_bytes(db, photo.event.photographer, photo)
    filename = quote(photo.filename, safe="")
    disposition = "inline" if inline else "attachment"
    return Response(
        content=image_bytes,
        media_type=drive_service.guess_photo_content_type(photo),
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{filename}",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _zip_filename(filename: str, used: set[str]) -> str:
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", filename).strip(" .") or "photo"
    path = PurePath(base)
    stem, suffix = path.stem[:160], path.suffix[:16]
    if stem.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        stem = f"_{stem}"
    candidate = f"{stem}{suffix}"
    index = 2
    while candidate.casefold() in used:
        candidate = f"{stem} ({index}){suffix}"
        index += 1
    used.add(candidate.casefold())
    return candidate


@router.post("/events/{slug}/download-zip")
def download_zip(slug: str, body: ZipRequest, db: Session = Depends(get_db)):
    photo_ids = {item.id for item in body.photos}
    if len(photo_ids) != len(body.photos):
        raise HTTPException(400, "Select each photo only once.")
    if not zip_slots.acquire(blocking=False):
        raise HTTPException(503, "Other ZIP downloads are being prepared. Try again in a moment.")
    archive = None

    def cleanup():
        try:
            if archive is not None:
                archive.close()
        finally:
            zip_slots.release()

    try:
        event = public_search.get_public_event_by_slug(db, slug)
        available = {photo.id: photo for photo in db.scalars(select(Photo).where(
            Photo.event_id == event.id, Photo.id.in_(photo_ids), Photo.processed_at.is_not(None), Photo.drive_url.is_not(None),
        ))}
        if len(available) != len(photo_ids):
            raise HTTPException(404, "A selected photo is no longer available. Search again to refresh your results.")
        sessions = {
            verify_photo_access_token(item.access_token, event.id, item.id, available[item.id].drive_revision)
            for item in body.photos
        }
        valid_sessions = set(db.scalars(select(SearchSession.id).where(
            SearchSession.event_id == event.id, SearchSession.id.in_(sessions),
        )))
        if valid_sessions != sessions:
            raise HTTPException(403, "A photo access link is no longer available. Search again to refresh your links.")
        photos = [available[item.id] for item in body.photos]
        if sum(photo.drive_file_size or 0 for photo in photos) > MAX_ZIP_BYTES:
            raise HTTPException(413, "This ZIP is too large. Choose fewer photos and try again.")
        archive = SpooledTemporaryFile(max_size=8 * 1024 * 1024, mode="w+b")
        used: set[str] = set()
        total = 0
        with ZipFile(archive, "w", compression=ZIP_STORED) as photos_zip:
            for photo in photos:
                image_bytes = drive_service.download_photo_bytes(db, event.photographer, photo)
                total += len(image_bytes)
                if total > MAX_ZIP_BYTES:
                    raise HTTPException(413, "This ZIP is too large. Choose fewer photos and try again.")
                photos_zip.writestr(_zip_filename(photo.filename, used), image_bytes)
        length = archive.tell()
        archive.seek(0)
        return StreamingResponse(
            iter(lambda: archive.read(1024 * 1024), b""), media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(slug, safe='')}-photos.zip",
                     "Content-Length": str(length), "Cache-Control": "private, no-store"},
            background=BackgroundTask(cleanup),
        )
    except BaseException:
        cleanup()
        raise


@router.get("/events/{slug}/photos/{photo_id}/thumbnail")
def preview_public_photo(slug: str, photo_id: uuid.UUID, token: str, db: Session = Depends(get_db)):
    photo = _authorized_photo(slug, photo_id, token, db)

    image_bytes = photo.preview_jpeg
    if image_bytes is None:
        image_bytes = faces.make_preview(drive_service.download_photo_bytes(db, photo.event.photographer, photo))
        db.query(Photo).filter(Photo.id == photo.id, Photo.drive_revision == photo.drive_revision,
                               Photo.processed_at == photo.processed_at, Photo.preview_jpeg.is_(None)).update(
            {Photo.preview_jpeg: image_bytes}, synchronize_session=False
        )
        db.commit()
    return Response(
        content=image_bytes,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )
