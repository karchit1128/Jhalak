from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta

import numpy as np
from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import Event, FaceEmbedding, Photo
from app.services import drive as drive_service
from app.services import faces

logger = logging.getLogger(__name__)
MAX_INDEX_ATTEMPTS = 3


@dataclass
class ReindexResult:
    queued: int
    reset: int
    photos_total: int


@dataclass
class QueueResult:
    queued: int


@dataclass(frozen=True)
class PhotoClaim:
    photo_id: uuid.UUID
    claim_id: uuid.UUID


def queue_event_reindex(db: Session, event: Event) -> ReindexResult:
    photos = db.scalars(
        select(Photo)
        .where(Photo.event_id == event.id)
        .order_by(Photo.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if not photos:
        return ReindexResult(queued=0, reset=0, photos_total=0)

    for photo in photos:
        _queue_photo(photo)
    db.commit()
    return ReindexResult(queued=len(photos), reset=len(photos), photos_total=len(photos))


def queue_pending_event_photos(db: Session, event: Event, *, retry_failed: bool = True, failed_only: bool = False, commit: bool = True) -> QueueResult:
    eligible_statuses = ("failed",) if failed_only else ("pending", "failed") if retry_failed else ("pending",)
    photos = db.scalars(
        select(Photo)
        .where(Photo.event_id == event.id, Photo.processing_status.in_(eligible_statuses))
        .order_by(Photo.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if not photos:
        return QueueResult(queued=0)

    for photo in photos:
        _queue_photo(photo)
    if commit:
        db.commit()
    return QueueResult(queued=len(photos))


def _queue_photo(photo: Photo) -> None:
    photo.processing_status = "queued"
    photo.index_error = None
    photo.index_attempts = 0
    photo.index_available_at = func.now()
    photo.index_claim_id = None


def claim_next_photo() -> PhotoClaim | None:
    while True:
        with SessionLocal.begin() as db:
            photo = db.scalar(
                select(Photo)
                .join(Event, Photo.event_id == Event.id)
                .where(
                    Event.status == "active",
                    Photo.processing_status.in_(("queued", "processing")),
                    Photo.index_available_at <= func.now(),
                )
                .order_by(Photo.index_available_at, Photo.created_at, Photo.id)
                .limit(1)
                .with_for_update(of=Photo, skip_locked=True)
            )
            if photo is None:
                return None
            if photo.index_attempts >= MAX_INDEX_ATTEMPTS:
                # The previous process exited or lost its claim during the final attempt.
                photo.processing_status = "failed"
                photo.index_available_at = None
                photo.index_claim_id = None
                photo.index_error = "Worker stopped before the photo could finish. Retry the photo."
                logger.warning("Photo %s reached its indexing attempt limit", photo.id)
                continue

            photo.processing_status = "processing"
            photo.index_attempts += 1
            photo.index_claim_id = uuid.uuid4()
            now = db.scalar(select(func.now()))
            photo.index_available_at = now + timedelta(seconds=settings.index_lease_seconds)
            return PhotoClaim(photo.id, photo.index_claim_id)


def _claimed_photo(claim: PhotoClaim):
    return select(Photo).where(
        Photo.id == claim.photo_id,
        Photo.processing_status == "processing",
        Photo.index_claim_id == claim.claim_id,
    )


def process_photo_indexing(claim: PhotoClaim) -> None:
    try:
        # Fetch and infer without holding a photo lock.
        with SessionLocal() as db:
            photo = db.scalar(_claimed_photo(claim))
            if photo is None:
                return
            event_id = photo.event_id
            image_bytes = drive_service.download_photo_bytes(db, photo.event.photographer, photo)
        detected_faces = faces.extract_faces(image_bytes, max_pixels=settings.max_drive_image_pixels)
        preview = faces.make_preview(image_bytes)

        with SessionLocal.begin() as db:
            photo = db.scalar(_claimed_photo(claim).with_for_update())
            if photo is None:
                return
            if photo.event_id != event_id or photo.event.status != "active":
                _queue_photo(photo)
                return
            photo.face_count = _replace_embeddings(db, photo, detected_faces)
            photo.preview_jpeg = preview
            photo.processing_status = "done"
            photo.processed_at = func.now()
            photo.index_available_at = None
            photo.index_claim_id = None
    except Exception as exc:
        logger.exception("Photo indexing attempt failed for %s", claim.photo_id)
        if isinstance(exc, ValueError):
            reason = str(exc) if str(exc) in {"Image dimensions are too large", "Unsupported image format", "Image dimensions are invalid", "Downloaded file could not be decoded as an image", "Uploaded file is not a valid image"} else "The image could not be read by the face model."
            permanent = reason != "The image could not be read by the face model."
        elif isinstance(exc, HTTPException):
            reason = str(exc.detail)
            permanent = exc.status_code in {400, 401, 403, 404, 413}
        else:
            reason = "The worker could not process this photo. Retry the photo."
            permanent = False
        _retry_or_fail(claim, reason, permanent)


def _retry_or_fail(claim: PhotoClaim, reason: str, permanent: bool) -> None:
    with SessionLocal.begin() as db:
        photo = db.scalar(_claimed_photo(claim).with_for_update())
        if photo is None:
            return
        photo.index_claim_id = None
        photo.index_error = reason
        if permanent or photo.index_attempts >= MAX_INDEX_ATTEMPTS:
            photo.processing_status = "failed"
            photo.index_available_at = None
        else:
            photo.processing_status = "queued"
            now = db.scalar(select(func.now()))
            photo.index_available_at = now + timedelta(seconds=30 * 2 ** (photo.index_attempts - 1))


def _replace_embeddings(db: Session, photo: Photo, detected_faces) -> int:
    db.execute(delete(FaceEmbedding).where(FaceEmbedding.photo_id == photo.id))
    face_count = 0

    for face in detected_faces:
        embedding = getattr(face, "embedding", None)
        if embedding is None:
            continue
        face_count += 1

        bbox = getattr(face, "bbox", None)
        face_box = None
        if bbox is not None:
            face_box = {
                "x1": float(bbox[0]),
                "y1": float(bbox[1]),
                "x2": float(bbox[2]),
                "y2": float(bbox[3]),
            }

        db.add(
            FaceEmbedding(
                photo_id=photo.id,
                embedding=np.asarray(embedding, dtype=np.float32).tolist(),
                face_box=face_box,
            )
        )
    return face_count
