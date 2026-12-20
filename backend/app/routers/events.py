import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth import SupabaseUser, get_current_photographer, require_organizer
from app.database import get_db
from app.models import Photographer
from app.schemas import (
    DriveFolderListResponse,
    EventCreate,
    EventListResponse,
    EventReindexResponse,
    EventResponse,
    OrganizerDashboardResponse,
    SyncProfileRequest,
    parse_drive_folder,
)
from app.services import drive as drive_service
from app.services import events as event_service
from app.services import indexing as indexing_service
from app.services.photographer import photographer_response, upsert_photographer

router = APIRouter(prefix="/events", tags=["events"])


@router.get("", response_model=EventListResponse)
def list_events(
    status: str = "active",
    guest_page: int = Query(1, ge=1, le=10000),
    slug: str | None = Query(None, min_length=1, max_length=100),
    overview: bool = False,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    return event_service.list_events(db, photographer, status_filter=status, guest_page=guest_page, slug=slug, overview=overview)


@router.get("/dashboard/initial", response_model=OrganizerDashboardResponse)
def organizer_dashboard(
    status: str = "active",
    guest_page: int = Query(1, ge=1, le=10000),
    slug: str | None = Query(None, min_length=1, max_length=100),
    user: SupabaseUser = Depends(require_organizer),
    db: Session = Depends(get_db),
):
    photographer = upsert_photographer(db, user, SyncProfileRequest())
    events = event_service.list_events(db, photographer, status_filter=status, guest_page=guest_page, slug=slug, overview=slug is None)
    return OrganizerDashboardResponse(**events.model_dump(), photographer=photographer_response(photographer))


@router.get("/drive-folders", response_model=DriveFolderListResponse)
def list_drive_folders(
    parent_id: str | None = None,
    page_token: str | None = None,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    try:
        return drive_service.list_drive_folders(db, photographer, parent_id=parent_id, page_token=page_token)
    except ValueError as exc:
        raise HTTPException(400, "Enter a valid Google Drive folder.") from exc


@router.get("/drive-folder-check")
def check_folder(link: str = Query(max_length=2048), photographer: Photographer = Depends(get_current_photographer), db: Session = Depends(get_db)):
    try:
        folder_id, resource_key = parse_drive_folder(link)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    result = drive_service.preview_event_folder(db, photographer, folder_id, resource_key)
    db.commit()
    return result


@router.post("", response_model=EventResponse, status_code=201)
def create_event(
    body: EventCreate,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    event = event_service.create_event_model(db, photographer, body)
    drive_service.validate_event_folder(db, photographer, event.drive_folder_id, event.drive_resource_key)
    db.commit()
    return event_service.get_event(db, photographer, event.id)


@router.delete("/search-sessions/{session_id}", status_code=204)
def delete_guest_search(
    session_id: uuid.UUID,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    event_service.delete_guest_search(db, photographer, session_id)


@router.get("/{event_id}", response_model=EventResponse)
def get_event(
    event_id: uuid.UUID,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    return event_service.get_event(db, photographer, event_id)


@router.delete("/{event_id}", status_code=204)
def delete_event(
    event_id: uuid.UUID,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    event_service.archive_event(db, photographer, event_id)


@router.post("/{event_id}/restore", response_model=EventResponse)
def restore_event(
    event_id: uuid.UUID,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    return event_service.restore_event(db, photographer, event_id)


@router.delete("/{event_id}/permanent", status_code=204)
def permanently_delete_event(
    event_id: uuid.UUID,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    event_service.permanently_delete_event(db, photographer, event_id)


@router.post("/{event_id}/sync", status_code=202)
def sync_event(
    event_id: uuid.UUID,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    event = event_service.get_event_model(db, photographer, event_id)
    event.sync_status = "queued"
    event.sync_error = None
    db.commit()
    return {"status": "queued"}


@router.post("/{event_id}/retry-failed", status_code=202)
def retry_failed(event_id: uuid.UUID, photographer: Photographer = Depends(get_current_photographer), db: Session = Depends(get_db)):
    event = event_service.get_event_model(db, photographer, event_id)
    return {"queued": indexing_service.queue_pending_event_photos(db, event, failed_only=True).queued}


@router.post("/{event_id}/publish", response_model=EventResponse)
def publish_event(event_id: uuid.UUID, photographer: Photographer = Depends(get_current_photographer), db: Session = Depends(get_db)):
    return event_service.publish_event(db, photographer, event_id, True)


@router.post("/{event_id}/unpublish", response_model=EventResponse)
def unpublish_event(event_id: uuid.UUID, photographer: Photographer = Depends(get_current_photographer), db: Session = Depends(get_db)):
    return event_service.publish_event(db, photographer, event_id, False)


@router.put("/{event_id}/gallery", response_model=EventResponse)
def set_gallery_browsing(
    event_id: uuid.UUID,
    enabled: bool,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    return event_service.set_gallery_browsing(db, photographer, event_id, enabled)


@router.post("/{event_id}/reindex", response_model=EventReindexResponse)
def reindex_event(
    event_id: uuid.UUID,
    photographer: Photographer = Depends(get_current_photographer),
    db: Session = Depends(get_db),
):
    event = event_service.get_event_model(db, photographer, event_id)
    result = indexing_service.queue_event_reindex(db, event)
    return EventReindexResponse(
        queued=result.queued,
        reset=result.reset,
        photos_total=result.photos_total,
    )
