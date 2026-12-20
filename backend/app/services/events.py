import uuid
from urllib.parse import urlencode

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Event, FaceEmbedding, Photo, Photographer, SearchSession, WorkerHeartbeat
from app.schemas import DashboardStatsResponse, EventCreate, EventListResponse, EventResponse, GuestSearchResponse, parse_drive_folder, slugify


def _public_url(slug: str) -> str:
    return f"{settings.frontend_url.rstrip('/')}/me/myphotos?{urlencode({'event': slug})}"


def _photo_counts():
    return (
        func.count(Photo.id),
        func.count(Photo.id).filter(Photo.processed_at.is_not(None)),
        func.count(Photo.id).filter(Photo.processing_status.in_(("pending", "queued"))),
        func.count(Photo.id).filter(Photo.processing_status == "processing"),
        func.count(Photo.id).filter(Photo.processing_status == "failed"),
        func.count(Photo.id).filter(Photo.face_count > 0),
        func.count(Photo.id).filter(Photo.face_count == 0),
    )


def _event_response(db: Session, event: Event, *, overview_counts=None, overview_search_stats=None) -> EventResponse:
    overview = overview_counts is not None
    totals = overview_counts if overview else db.query(*_photo_counts()).filter(Photo.event_id == event.id).one()
    photos_total, photos_indexed, photos_pending, photos_processing, photos_failed, photos_searchable, photos_no_face = totals
    failures = [] if overview else (
        db.query(Photo.filename, Photo.index_error)
        .filter(Photo.event_id == event.id, Photo.processing_status == "failed")
        .order_by(Photo.filename, Photo.id)
        .limit(10)
        .all()
    )

    search_count, last_searched_at = overview_search_stats if overview else (
        db.query(
            func.count(SearchSession.id).label("search_count"),
            func.max(SearchSession.searched_at).label("last_searched_at"),
        )
        .filter(SearchSession.event_id == event.id)
        .one()
    )
    recent_searches = [] if overview else (
        db.query(SearchSession)
        .filter(SearchSession.event_id == event.id)
        .order_by(SearchSession.searched_at.desc())
        .limit(8)
        .all()
    )
    return EventResponse(
        id=event.id,
        name=event.name,
        slug=event.slug,
        drive_folder_id=event.drive_folder_id,
        status=event.status,
        published=event.published,
        gallery_browsing=event.gallery_browsing,
        sync_status=event.sync_status,
        sync_error=event.sync_error,
        last_synced_at=event.last_synced_at,
        photos_total=photos_total,
        photos_indexed=photos_indexed,
        photos_pending=photos_pending,
        photos_processing=photos_processing,
        photos_failed=photos_failed,
        photos_searchable=photos_searchable,
        photos_no_face=photos_no_face,
        failed_photos=[{"filename": name, "reason": reason or "No failure details were recorded."} for name, reason in failures],
        search_count=search_count or 0,
        last_searched_at=last_searched_at,
        recent_searches=recent_searches,
        public_url=_public_url(event.slug) if event.published and event.status == "active" else "",
        created_at=event.created_at,
    )


def list_events(
    db: Session, photographer: Photographer, status_filter: str = "active", guest_page: int = 1,
    slug: str | None = None, overview: bool = False,
) -> EventListResponse:
    if status_filter not in {"active", "archived", "all"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid event status filter")

    filters = [Event.photographer_id == photographer.id]
    if status_filter != "all":
        filters.append(Event.status == status_filter)
    if slug is not None:
        filters.append(Event.slug == slug)

    events = db.query(Event).filter(*filters).order_by(Event.created_at.desc()).all()
    if overview and events:
        event_ids = [event.id for event in events]
        counts = {row[0]: row[1:] for row in db.query(Photo.event_id, *_photo_counts())
                  .filter(Photo.event_id.in_(event_ids)).group_by(Photo.event_id)}
        searches = {row[0]: row[1:] for row in db.query(SearchSession.event_id, func.count(SearchSession.id), func.max(SearchSession.searched_at))
                    .filter(SearchSession.event_id.in_(event_ids)).group_by(SearchSession.event_id)}
        event_responses = [_event_response(db, event, overview_counts=counts.get(event.id, (0,) * 7),
                                           overview_search_stats=searches.get(event.id, (0, None))) for event in events]
    else:
        event_responses = [_event_response(db, event) for event in events]

    stats = DashboardStatsResponse(
        events_count=len(event_responses),
        ready_events_count=sum(1 for event in event_responses if event.published and event.photos_searchable > 0),
        photos_total=sum(event.photos_total for event in event_responses),
        photos_indexed=sum(event.photos_indexed for event in event_responses),
        searches_total=sum(event.search_count for event in event_responses),
    )
    matches_query = (
        db.query(func.coalesce(func.sum(SearchSession.match_count), 0))
        .join(Event, Event.id == SearchSession.event_id)
        .filter(*filters)
    )
    stats.matches_total = matches_query.scalar() or 0

    guest_search_rows = (
        db.query(SearchSession, Event.name.label("event_name"))
        .join(Event, Event.id == SearchSession.event_id)
        .filter(*filters)
    )
    page_size = 25
    guest_search_rows = [] if overview else guest_search_rows.order_by(SearchSession.searched_at.desc(), SearchSession.id.desc()).offset((guest_page - 1) * page_size).limit(page_size + 1).all()
    guest_searches = [
        GuestSearchResponse(
            id=session.id,
            event_id=session.event_id,
            event_name=event_name,
            guest_name=session.guest_name,
            guest_phone=session.guest_phone,
            guest_email=session.guest_email,
            match_count=session.match_count,
            searched_at=session.searched_at,
        )
        for session, event_name in guest_search_rows[:page_size]
    ]
    heartbeat = db.get(WorkerHeartbeat, 1)
    return EventListResponse(stats=stats, events=event_responses, guest_searches=guest_searches,
                             guest_searches_has_more=len(guest_search_rows) > page_size,
                             worker_seen_at=heartbeat.seen_at if heartbeat else None)


def create_event_model(db: Session, photographer: Photographer, data: EventCreate) -> Event:
    preferred_slug = data.slug or slugify(data.name)
    if not preferred_slug:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid event name")

    event_id = uuid.uuid4()
    slug = f"{preferred_slug[:67].rstrip('-')}-{event_id.hex}"
    folder_id, resource_key = parse_drive_folder(data.drive_folder_id)

    event = Event(
        id=event_id,
        photographer_id=photographer.id,
        name=data.name,
        slug=slug,
        drive_folder_id=folder_id,
        drive_resource_key=resource_key,
        include_subfolders=data.include_subfolders,
        published=False,
        sync_status="queued",
    )
    db.add(event)
    db.flush()
    return event


def create_event(db: Session, photographer: Photographer, data: EventCreate) -> EventResponse:
    event = create_event_model(db, photographer, data)
    db.commit()
    db.refresh(event)
    return _event_response(db, event)


def get_event(db: Session, photographer: Photographer, event_id: uuid.UUID) -> EventResponse:
    event = get_event_model(db, photographer, event_id)
    return _event_response(db, event)


def get_event_model(
    db: Session, photographer: Photographer, event_id: uuid.UUID, include_archived: bool = False
) -> Event:
    query = db.query(Event).filter(Event.id == event_id, Event.photographer_id == photographer.id)
    if not include_archived:
        query = query.filter(Event.status == "active")
    event = query.first()
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return event


def archive_event(db: Session, photographer: Photographer, event_id: uuid.UUID) -> None:
    event = get_event_model(db, photographer, event_id)
    event.status = "archived"
    db.commit()


def restore_event(db: Session, photographer: Photographer, event_id: uuid.UUID) -> EventResponse:
    event = get_event_model(db, photographer, event_id, include_archived=True)
    event.status = "active"
    event.sync_status = "queued"
    db.commit()
    db.refresh(event)
    return _event_response(db, event)


def publish_event(db: Session, photographer: Photographer, event_id: uuid.UUID, published: bool) -> EventResponse:
    event = get_event_model(db, photographer, event_id)
    if (published and not event.gallery_browsing
        and db.query(Photo.id).filter(Photo.event_id == event.id, Photo.face_count > 0).first() is None):
        raise HTTPException(409, "Wait until a photo is searchable or enable full-gallery browsing before publishing.")
    event.published = published
    db.commit()
    return _event_response(db, event)


def set_gallery_browsing(db: Session, photographer: Photographer, event_id: uuid.UUID, enabled: bool) -> EventResponse:
    event = get_event_model(db, photographer, event_id)
    event.gallery_browsing = enabled
    db.commit()
    return _event_response(db, event)


def permanently_delete_event(db: Session, photographer: Photographer, event_id: uuid.UUID) -> None:
    event = db.scalar(select(Event).where(Event.id == event_id, Event.photographer_id == photographer.id).with_for_update())
    if event is None:
        raise HTTPException(404, "Event not found")

    photo_ids = select(Photo.id).where(Photo.event_id == event.id)
    # Wait for any indexing write before removing its results.
    db.execute(photo_ids.order_by(Photo.id).with_for_update()).all()
    db.query(FaceEmbedding).filter(FaceEmbedding.photo_id.in_(photo_ids)).delete(synchronize_session=False)
    db.query(SearchSession).filter(SearchSession.event_id == event.id).delete(synchronize_session=False)
    db.query(Photo).filter(Photo.event_id == event.id).delete(synchronize_session=False)
    db.delete(event)
    db.commit()


def delete_guest_search(db: Session, photographer: Photographer, session_id: uuid.UUID) -> None:
    session = (
        db.query(SearchSession)
        .join(Event, Event.id == SearchSession.event_id)
        .filter(SearchSession.id == session_id, Event.photographer_id == photographer.id)
        .first()
    )
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guest search not found")
    db.delete(session)
    db.commit()
