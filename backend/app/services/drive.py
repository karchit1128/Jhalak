from __future__ import annotations

from dataclasses import dataclass
from hashlib import md5
from io import BytesIO
import json
import mimetypes
import re

import httpx
import httplib2
from fastapi import HTTPException, status
from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.crypto import decrypt_token_data, encrypt_token_data
from app.models import Event, FaceEmbedding, Photo, Photographer
from app.schemas import DriveFolderListResponse, DriveFolderResponse, parse_drive_folder

IMAGE_MIME_PREFIX = "image/"
FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
HEIF_IMAGE_TYPES = {"image/heic", "image/heif"}
SUPPORTED_IMAGE_TYPES = {
    "image/jpeg", "image/png", "image/webp", "image/avif", "image/gif",
    "image/bmp", "image/x-ms-bmp", "image/tiff", "image/x-tiff", "image/mpo", "image/x-mpo",
} | HEIF_IMAGE_TYPES
JPEG_PREVIEW_IMAGE_TYPES = SUPPORTED_IMAGE_TYPES - {
    "image/jpeg", "image/png", "image/webp", "image/gif", "image/bmp", "image/x-ms-bmp",
}
UNSUPPORTED_PHOTO_MESSAGE = "Unsupported format. Export the photo as JPEG and sync again."


@dataclass
class DriveSyncResult:
    scanned: int
    created: int
    updated: int
    deleted: int
    photos_total: int


def _google_tokens(photographer: Photographer) -> dict:
    if not photographer.google_oauth_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Drive access not connected for this photographer",
        )

    try:
        payload = decrypt_token_data(settings.secret_key, photographer.google_oauth_token)
    except Exception as exc:  # pragma: no cover - defensive for bad stored secrets
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stored Drive credentials could not be decrypted",
        ) from exc

    if not payload.get("provider_token") and not payload.get("provider_refresh_token"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Drive credentials are incomplete. Sign in again to reconnect Google Drive.",
        )

    return payload


def _refresh_access_token(refresh_token: str) -> str:
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Google token expired and backend refresh is not configured yet. "
                "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET or sign in again."
            ),
        )

    response = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=15.0,
    )

    if response.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google Drive access expired. Please sign in again.",
        )

    body = response.json()
    access_token = body.get("access_token")
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google Drive token refresh did not return an access token",
        )
    return access_token


def _google_credentials(tokens: dict) -> Credentials:
    access_token = tokens.get("provider_token")
    refresh_token = tokens.get("provider_refresh_token")

    credentials = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.google_client_id or None,
        client_secret=settings.google_client_secret or None,
        scopes=["https://www.googleapis.com/auth/drive.readonly"],
    )

    if not access_token and refresh_token:
        credentials.token = _refresh_access_token(refresh_token)

    return credentials


def _store_refreshed_access_token(db: Session, photographer: Photographer, tokens: dict) -> dict:
    refresh_token = tokens.get("provider_refresh_token")
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google Drive access expired. Please sign in again.",
        )

    access_token = _refresh_access_token(refresh_token)
    tokens["provider_token"] = access_token
    photographer.google_oauth_token = encrypt_token_data(settings.secret_key, tokens)
    db.flush()
    return tokens


def _drive_client(tokens):
    transport = AuthorizedHttp(_google_credentials(tokens), http=httplib2.Http(timeout=20))
    return build("drive", "v3", http=transport, cache_discovery=False)


def _drive_service(photographer: Photographer, db: Session):
    tokens = _google_tokens(photographer)
    return _drive_client(tokens), tokens


def _drive_error_reasons(error: HttpError) -> set[str]:
    try:
        details = json.loads(error.content).get("error", {})
    except (UnicodeError, ValueError):
        return set()
    return {
        item["reason"]
        for key in ("errors", "details")
        for item in (details.get(key) or [])
        if isinstance(item, dict) and isinstance(item.get("reason"), str)
    }


def _drive_scope_error(error: HttpError) -> bool:
    return error.resp.status == 403 and bool(
        _drive_error_reasons(error) & {"insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}
    )


def _drive_call(db, photographer, operation):
    try:
        drive, tokens = _drive_service(photographer, db)
        try:
            return operation(drive)
        except HttpError as exc:
            if not tokens.get("provider_refresh_token") or (exc.resp.status != 401 and not _drive_scope_error(exc)):
                raise
            return operation(_drive_client(_store_refreshed_access_token(db, photographer, tokens)))
    except RefreshError as exc:
        raise HTTPException(401, "Google Drive access expired. Reconnect Google Drive.") from exc
    except HttpError as exc:
        code = exc.resp.status
        if code == 401:
            raise HTTPException(401, "Google Drive access expired. Reconnect Google Drive.") from exc
        if code == 403:
            if _drive_scope_error(exc):
                raise HTTPException(403, "Google Drive permission is missing. Reconnect Google Drive.") from exc
            if _drive_error_reasons(exc) & {"rateLimitExceeded", "userRateLimitExceeded", "dailyLimitExceeded"}:
                raise HTTPException(503, "Google Drive is busy. Try again shortly.") from exc
            raise HTTPException(403, "Google Drive denied access. Check folder sharing and Drive permissions.") from exc
        if code == 404:
            raise HTTPException(404, "The Drive file or folder was not found or is no longer shared.") from exc
        raise HTTPException(502, "Google Drive could not complete the request. Try again shortly.") from exc


def _with_resource_key(request, file_id, resource_key):
    if resource_key:
        request.headers["X-Goog-Drive-Resource-Keys"] = f"{file_id}/{resource_key}"
    return request


def build_drive_service_for_photographer(photographer: Photographer, db: Session):
    drive, _tokens = _drive_service(photographer, db)
    return drive


def download_photo_bytes(db: Session, photographer: Photographer, photo: Photo) -> bytes:
    limit = settings.max_drive_photo_bytes
    if photo.mime_type and photo.mime_type not in SUPPORTED_IMAGE_TYPES:
        raise HTTPException(400, UNSUPPORTED_PHOTO_MESSAGE)
    if photo.drive_file_size is not None and photo.drive_file_size > limit:
        raise HTTPException(413, f"Photo exceeds the {limit // (1024 * 1024)} MB Drive photo limit.")

    def download(drive):
        request = drive.files().get_media(fileId=photo.drive_file_id, supportsAllDrives=True)
        _with_resource_key(request, photo.drive_file_id, photo.drive_resource_key)
        buffer = BytesIO()
        downloader = MediaIoBaseDownload(buffer, request, chunksize=min(limit, 8 * 1024 * 1024))
        done = False
        while not done:
            progress, done = downloader.next_chunk()
            if buffer.tell() > limit or (progress and progress.total_size and progress.total_size > limit):
                raise HTTPException(413, f"Photo exceeds the {limit // (1024 * 1024)} MB Drive photo limit.")
        data = buffer.getvalue()
        revision = photo.drive_revision or ""
        if re.fullmatch(r"[0-9a-f]{32}", revision) and md5(data, usedforsecurity=False).hexdigest() != revision:
            raise HTTPException(409, "This Drive photo changed. Sync the event to refresh it.")
        return data

    return _drive_call(db, photographer, download)


def delete_photo_record(db: Session, photo: Photo) -> None:
    photo = db.query(Photo).filter(Photo.id == photo.id).with_for_update().first()
    if photo is None:
        return
    db.query(FaceEmbedding).filter(FaceEmbedding.photo_id == photo.id).delete(synchronize_session=False)
    db.delete(photo)
    db.commit()

def guess_photo_content_type(photo: Photo) -> str:
    content_type, _encoding = mimetypes.guess_type(photo.filename)
    return photo.mime_type or content_type or "image/jpeg"


def _thumbnail_url(file_id: str, api_thumbnail: str | None) -> str:
    if api_thumbnail:
        separator = "&" if "?" in api_thumbnail else "?"
        return f"{api_thumbnail}{separator}sz=w800"
    return f"https://drive.google.com/thumbnail?id={file_id}&sz=w800"


def _folder_details(drive, folder_id, resource_key=None):
    item = _with_resource_key(
        drive.files().get(fileId=folder_id, fields="id,name,parents,mimeType,trashed,resourceKey", supportsAllDrives=True),
        folder_id,
        resource_key,
    ).execute()
    if item.get("mimeType") != FOLDER_MIME_TYPE or item.get("trashed"):
        raise HTTPException(400, "Select an accessible Google Drive folder.")
    return item


def _folder_page(drive, folder_id, resource_key, *, page_token=None, folders_only=False, include_videos=False):
    mime_filter = (
        f"mimeType = '{FOLDER_MIME_TYPE}'"
        if folders_only else f"(mimeType = '{FOLDER_MIME_TYPE}' or mimeType contains '{IMAGE_MIME_PREFIX}')"
    )
    if include_videos:
        mime_filter = f"({mime_filter} or mimeType contains 'video/')"
    request = drive.files().list(
        q=f"'{folder_id}' in parents and trashed = false and {mime_filter}",
        fields=(
            "nextPageToken,incompleteSearch,files(id,name,mimeType,size,md5Checksum,modifiedTime,"
            "webViewLink,thumbnailLink,resourceKey,imageMediaMetadata(width,height))"
        ),
        orderBy="name_natural",
        pageSize=100 if folders_only else 200,
        pageToken=page_token,
        includeItemsFromAllDrives=True,
        supportsAllDrives=True,
    )
    response = _with_resource_key(request, folder_id, resource_key).execute()
    if response.get("incompleteSearch"):
        raise HTTPException(502, "Drive returned an incomplete folder list. Try syncing again.")
    return response


def list_drive_folders(
    db: Session, photographer: Photographer, parent_id: str | None = None, page_token: str | None = None,
) -> DriveFolderListResponse:
    folder_id, resource_key = parse_drive_folder(parent_id or "root")

    def browse(drive):
        details = _folder_details(drive, folder_id, resource_key) if folder_id != "root" else {}
        page = _folder_page(drive, folder_id, resource_key, page_token=page_token, folders_only=True)
        return DriveFolderListResponse(
            current_folder_id=folder_id,
            current_folder_name=details.get("name", "My Drive"),
            parent_folder_id=(details.get("parents") or [None])[0],
            folders=[DriveFolderResponse(id=item["id"], name=item.get("name", "Untitled folder")) for item in page.get("files", [])],
            next_page_token=page.get("nextPageToken"),
        )

    result = _drive_call(db, photographer, browse)
    db.commit()
    return result


def validate_event_folder(db: Session, photographer: Photographer, folder_id: str, resource_key: str | None):
    return _drive_call(db, photographer, lambda drive: _folder_details(drive, folder_id, resource_key))


def preview_event_folder(db: Session, photographer: Photographer, folder_id: str, resource_key: str | None):
    def preview(drive):
        details = _folder_details(drive, folder_id, resource_key)
        response = _folder_page(drive, folder_id, resource_key)
        photos = sum(item.get("mimeType") in SUPPORTED_IMAGE_TYPES for item in response.get("files", []))
        return {"name": details.get("name", "Drive folder"), "photos": photos,
                "has_more": bool(response.get("nextPageToken"))}

    return _drive_call(db, photographer, preview)


def _list_event_images(drive, event, *, include_videos=False):
    _folder_details(drive, event.drive_folder_id, event.drive_resource_key)
    folders = [(event.drive_folder_id, event.drive_resource_key)]
    visited = set()
    items = {}
    while folders:
        folder_id, resource_key = folders.pop()
        if folder_id in visited:
            continue
        visited.add(folder_id)
        page_token = None
        while True:
            if include_videos:
                response = _folder_page(drive, folder_id, resource_key, page_token=page_token, include_videos=True)
            else:
                response = _folder_page(drive, folder_id, resource_key, page_token=page_token)
            for item in response.get("files", []):
                if item.get("mimeType") == FOLDER_MIME_TYPE:
                    if event.include_subfolders:
                        folders.append((item["id"], item.get("resourceKey")))
                else:
                    items[item["id"]] = item
            page_token = response.get("nextPageToken")
            if not page_token:
                break
    return items


def list_gallery_media(db: Session, event: Event):
    return _drive_call(db, event.photographer, lambda client: _list_event_images(client, event, include_videos=True))


def list_search_photo_ids(db: Session, event: Event) -> set[str]:
    images = _drive_call(db, event.photographer, lambda client: _list_event_images(client, event))
    return {file_id for file_id, item in images.items() if item.get("mimeType") in SUPPORTED_IMAGE_TYPES}


def _photo_issue(item, file_size):
    if item.get("mimeType") not in SUPPORTED_IMAGE_TYPES:
        return UNSUPPORTED_PHOTO_MESSAGE
    if file_size and file_size > settings.max_drive_photo_bytes:
        return f"Photo exceeds the {settings.max_drive_photo_bytes // (1024 * 1024)} MB Drive photo limit."
    dimensions = item.get("imageMediaMetadata") or {}
    if dimensions.get("width", 0) * dimensions.get("height", 0) > settings.max_drive_image_pixels:
        return f"Photo exceeds the {settings.max_drive_image_pixels // 1_000_000} MP Drive photo limit."
    return None


def sync_event_photos(db: Session, photographer: Photographer, event: Event) -> DriveSyncResult:
    # Do not apply any archive changes until the complete listing has succeeded.
    items = _drive_call(db, photographer, lambda drive: _list_event_images(drive, event))
    existing = {p.drive_file_id: p for p in db.scalars(
        select(Photo).where(Photo.event_id == event.id).order_by(Photo.id).with_for_update()
    )}
    created = updated = 0

    for file_id, item in items.items():
        file_size = int(item["size"]) if item.get("size") else None
        issue = _photo_issue(item, file_size)
        revision = item.get("md5Checksum") or item.get("modifiedTime")
        photo = existing.pop(file_id, None)
        if photo is None:
            photo = Photo(event_id=event.id, drive_file_id=file_id, filename=item["name"], processing_status="pending")
            db.add(photo)
            created += 1
        else:
            changed_content = bool(revision and photo.drive_revision and revision != photo.drive_revision)
            if changed_content or (issue and photo.index_error != issue):
                db.query(FaceEmbedding).filter(FaceEmbedding.photo_id == photo.id).delete(synchronize_session=False)
                photo.processed_at = None
                photo.preview_jpeg = None
                photo.face_count = None
                photo.index_claim_id = None
                photo.index_available_at = None
                photo.index_attempts = 0
                photo.processing_status = "pending"
                photo.index_error = None
            if changed_content or photo.filename != item["name"]:
                updated += 1
        photo.filename = item["name"]
        photo.drive_url = item.get("webViewLink") or f"https://drive.google.com/file/d/{file_id}/view"
        photo.thumbnail_url = _thumbnail_url(file_id, item.get("thumbnailLink"))
        photo.drive_revision = revision
        photo.drive_file_size = file_size
        photo.drive_resource_key = item.get("resourceKey")
        photo.mime_type = item.get("mimeType")
        if issue:
            photo.processing_status = "failed"
            photo.index_error = issue

    stale_ids = [photo.id for photo in existing.values()]
    if stale_ids:
        db.query(FaceEmbedding).filter(FaceEmbedding.photo_id.in_(stale_ids)).delete(synchronize_session=False)
        db.query(Photo).filter(Photo.id.in_(stale_ids)).delete(synchronize_session=False)
    db.flush()
    return DriveSyncResult(len(items), created, updated, len(stale_ids), len(items))
