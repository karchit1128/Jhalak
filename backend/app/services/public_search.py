from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Event, FaceEmbedding, Photo, SearchSession
from app.photo_access import create_photo_access_token
from app.schemas import PublicPhotoResponse, PublicSearchResponse
from app.services import faces


def get_public_event_by_slug(db: Session, slug: str) -> Event:
    event = db.query(Event).filter(Event.slug == slug, Event.status == "active", Event.published.is_(True)).first()
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return event


def search_event_photos(
    db: Session,
    event: Event,
    selfie_bytes: bytes,
    guest_name: str | None,
    guest_phone: str | None,
    guest_email: str | None,
    guest_user_id: uuid.UUID | None = None,
) -> PublicSearchResponse:
    indexed_count = (
        db.query(Photo.id).filter(Photo.event_id == event.id, Photo.face_count > 0).first()
    )
    if indexed_count is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Event not ready yet. Photo indexing is still in progress.",
        )

    try:
        query_embedding = faces.primary_face_embedding(selfie_bytes)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    active_event_id = db.scalar(select(Event.id).where(
        Event.id == event.id, Event.status == "active", Event.published.is_(True)
    ).with_for_update(read=True))
    if active_event_id is None:
        raise HTTPException(404, "Event not found")

    distance = FaceEmbedding.embedding.cosine_distance(query_embedding)
    best_faces = (
        db.query(FaceEmbedding.photo_id, func.min(distance).label("distance"))
        .join(Photo, Photo.id == FaceEmbedding.photo_id)
        .filter(Photo.event_id == event.id, Photo.processed_at.is_not(None), distance < settings.max_face_distance)
        .group_by(FaceEmbedding.photo_id)
        .subquery()
    )
    matched_photos = (
        db.query(Photo)
        .join(best_faces, best_faces.c.photo_id == Photo.id)
        .order_by(best_faces.c.distance, Photo.id)
        .limit(settings.max_search_results)
        .all()
    )

    search_session = SearchSession(
        event_id=event.id,
        guest_name=guest_name,
        guest_phone=guest_phone,
        guest_email=guest_email,
        guest_user_id=guest_user_id,
        matched_photos=[(str(photo.id), photo.drive_revision) for photo in matched_photos],
        match_count=len(matched_photos),
    )
    db.add(search_session)
    db.flush()

    photos = [
        PublicPhotoResponse(
            id=photo.id,
            access_token=create_photo_access_token(event.id, photo.id, search_session.id, photo.drive_revision),
        )
        for photo in matched_photos
    ]

    result = PublicSearchResponse(
        session_id=search_session.id,
        match_count=len(photos),
        photos=photos,
    )
    db.commit()
    return result


def saved_guest_matches(db: Session, event: Event, user_id: uuid.UUID) -> PublicSearchResponse | None:
    search = db.scalar(select(SearchSession).where(
        SearchSession.event_id == event.id,
        SearchSession.guest_user_id == user_id,
        SearchSession.searched_at >= func.now() - timedelta(days=settings.search_session_retention_days),
    ).order_by(SearchSession.searched_at.desc(), SearchSession.id.desc()).limit(1))
    if search is None or search.matched_photos is None:
        return None

    references = [(uuid.UUID(photo_id), revision) for photo_id, revision in search.matched_photos]
    photos = {}
    if references:
        photos = {photo.id: photo for photo in db.scalars(select(Photo).where(
            Photo.event_id == event.id,
            Photo.id.in_([photo_id for photo_id, _ in references]),
            Photo.processed_at.is_not(None),
            Photo.drive_url.is_not(None),
        ))}
    matches = [
        PublicPhotoResponse(id=photo_id, access_token=create_photo_access_token(event.id, photo_id, search.id, revision))
        for photo_id, revision in references
        if photo_id in photos and photos[photo_id].drive_revision == revision
    ]
    return PublicSearchResponse(session_id=search.id, match_count=len(matches), photos=matches)
