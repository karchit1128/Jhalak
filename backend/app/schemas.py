import re
import uuid
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, Field, field_validator


def slugify(value: str) -> str:
    slug = value.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_-]+", "-", slug)
    return slug.strip("-")[:100]


def normalize_drive_folder_id(value: str) -> str:
    return parse_drive_folder(value)[0]


def parse_drive_folder(value: str) -> tuple[str, str | None]:
    candidate = value.strip()
    if re.fullmatch(r"[a-zA-Z0-9_-]{1,255}", candidate):
        return candidate, None
    parsed = urlsplit(candidate)
    if parsed.scheme == "https" and parsed.netloc == "drive.google.com":
        query = parse_qs(parsed.query)
        match = re.search(r"/folders/([a-zA-Z0-9_-]{1,255})/?$", parsed.path)
        folder_id = match.group(1) if match else query.get("id", [""])[0] if parsed.path == "/open" else ""
        resource_key = query.get("resourcekey", [None])[0]
        if re.fullmatch(r"[a-zA-Z0-9_-]{1,255}", folder_id) and (
            resource_key is None or re.fullmatch(r"[a-zA-Z0-9_-]{1,255}", resource_key)
        ):
            return folder_id, resource_key
    raise ValueError("Enter a Google Drive folder link or a folder ID")


class SyncProfileRequest(BaseModel):
    provider_token: str | None = None
    provider_refresh_token: str | None = None


class PhotographerResponse(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    has_drive_access: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class EventCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    slug: str | None = Field(default=None, max_length=100)
    drive_folder_id: str = Field(min_length=1, max_length=2048)
    include_subfolders: bool = False

    @field_validator("slug", mode="before")
    @classmethod
    def normalize_slug(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        return slugify(value)

    @field_validator("drive_folder_id", mode="before")
    @classmethod
    def normalize_drive_folder(cls, value: str) -> str:
        parse_drive_folder(value)
        return value.strip()



class EventSearchSessionResponse(BaseModel):
    id: uuid.UUID
    guest_name: str | None = None
    guest_phone: str | None = None
    guest_email: str | None = None
    match_count: int = 0
    searched_at: datetime

    model_config = {"from_attributes": True}

class EventResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    drive_folder_id: str
    status: str
    published: bool = False
    gallery_browsing: bool = False
    sync_status: str = "idle"
    sync_error: str | None = None
    last_synced_at: datetime | None = None
    photos_total: int = 0
    photos_indexed: int = 0
    photos_pending: int = 0
    photos_processing: int = 0
    photos_failed: int = 0
    photos_searchable: int = 0
    photos_no_face: int = 0
    failed_photos: list[dict[str, str]] = Field(default_factory=list)
    search_count: int = 0
    last_searched_at: datetime | None = None
    recent_searches: list[EventSearchSessionResponse] = Field(default_factory=list)
    public_url: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DashboardStatsResponse(BaseModel):
    events_count: int = 0
    ready_events_count: int = 0
    photos_total: int = 0
    photos_indexed: int = 0
    searches_total: int = 0
    matches_total: int = 0



class GuestSearchResponse(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    event_name: str
    guest_name: str | None = None
    guest_phone: str | None = None
    guest_email: str | None = None
    match_count: int = 0
    searched_at: datetime

class EventListResponse(BaseModel):
    stats: DashboardStatsResponse
    events: list[EventResponse]
    guest_searches: list[GuestSearchResponse] = Field(default_factory=list)
    guest_searches_has_more: bool = False
    worker_seen_at: datetime | None = None


class OrganizerDashboardResponse(EventListResponse):
    photographer: PhotographerResponse


class EventSyncResponse(BaseModel):
    scanned: int
    created: int
    updated: int
    deleted: int
    queued: int
    photos_total: int


class EventReindexResponse(BaseModel):
    queued: int
    reset: int
    photos_total: int


class DriveFolderResponse(BaseModel):
    id: str
    name: str


class DriveFolderListResponse(BaseModel):
    current_folder_id: str
    current_folder_name: str
    parent_folder_id: str | None = None
    folders: list[DriveFolderResponse]
    next_page_token: str | None = None


class PublicEventResponse(BaseModel):
    name: str
    slug: str
    photos_indexed: int
    ready: bool
    observed_at: datetime


class PublicPhotoResponse(BaseModel):
    id: uuid.UUID
    access_token: str

    model_config = {"from_attributes": True}


class PublicSearchResponse(BaseModel):
    session_id: uuid.UUID
    match_count: int
    photos: list[PublicPhotoResponse]
