import os
import uuid
from datetime import datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
import httpx
from fastapi import Depends, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app import worker
from app.auth import SupabaseUser, get_current_photographer, get_current_user
from app.config import settings
from app.database import Base, _database_url, get_db
from app.main import app
from app.models import Event, FaceEmbedding, OrganizerAccess, Photo, Photographer, SearchSession, WorkerSchedule
from app.photo_access import create_photo_access_token, verify_photo_access_token
from app.routers import guest_gallery, public
from app.services import drive, indexing
from app.services.events import list_events


@pytest.fixture
def worker_db(monkeypatch):
    url = os.environ.get("SMARTGALLERY_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set SMARTGALLERY_TEST_DATABASE_URL to a test PostgreSQL database with pgvector")

    engine = create_engine(
        _database_url(url),
        poolclass=NullPool,
        connect_args={"prepare_threshold": None, "options": "-c lock_timeout=2000"},
    )
    schema = f"worker_test_{uuid.uuid4().hex}"
    with engine.begin() as db:
        db.execute(text(f'CREATE SCHEMA "{schema}"'))
    scoped_engine = engine.execution_options(schema_translate_map={None: schema})
    try:
        Base.metadata.create_all(scoped_engine)
        sessions = sessionmaker(bind=scoped_engine, autoflush=False)
        monkeypatch.setattr(indexing, "SessionLocal", sessions)
        monkeypatch.setattr(worker, "SessionLocal", sessions)
        monkeypatch.setattr(indexing.faces, "make_preview", lambda image: b"test preview")
        yield sessions
    finally:
        with engine.begin() as db:
            db.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def _queue_test_photo(sessions, suffix=""):
    with sessions() as db:
        photographer = Photographer(name="Test organizer", email=f"organizer{suffix}@example.invalid")
        event = Event(name="Test event", slug=f"test-event{suffix}", drive_folder_id="test-folder", photographer=photographer)
        photo = Photo(event=event, drive_file_id=f"drive-photo{suffix}", filename="test.jpg")
        db.add(photo)
        db.commit()
        assert indexing.queue_pending_event_photos(db, event).queued == 1
        return photo.id, event.id


def test_event_dashboard_metrics_and_guest_records_are_scoped(worker_db):
    _, event_id = _queue_test_photo(worker_db)
    _, other_id = _queue_test_photo(worker_db, "-other")
    with worker_db.begin() as db:
        event = db.get(Event, event_id)
        other = db.get(Event, other_id)
        owner_id = event.photographer_id
        sibling = Event(name="Sibling", slug="sibling", drive_folder_id="sibling", photographer_id=owner_id)
        db.add_all([
            SearchSession(event=event, guest_email="first@example.net", match_count=4),
            SearchSession(event=event, guest_email="second@example.net", match_count=7),
            SearchSession(event=sibling, guest_email="sibling@example.net", match_count=30),
            SearchSession(event=other, guest_email="other@example.net", match_count=50),
        ])

    with worker_db() as db:
        owner = db.get(Photographer, owner_id)
        result = list_events(db, owner, status_filter="all", slug="test-event")
        assert [event.id for event in result.events] == [event_id]
        assert result.stats.photos_total == 1
        assert result.stats.searches_total == 2
        assert result.stats.matches_total == 11
        assert {search.event_id for search in result.guest_searches} == {event_id}
        assert list_events(db, owner, slug="test-event-other").events == []
        full = list_events(db, owner, status_filter="all")
        overview = list_events(db, owner, status_filter="all", overview=True)
        assert overview.stats == full.stats
        assert [(item.id, item.photos_total, item.search_count) for item in overview.events] == [
            (item.id, item.photos_total, item.search_count) for item in full.events
        ]
        assert not overview.guest_searches
        assert all(not item.recent_searches for item in overview.events)


def test_organizer_dashboard_loads_profile_and_scoped_events(worker_db, monkeypatch):
    _queue_test_photo(worker_db, "-different-owner")
    user = SupabaseUser(uuid.uuid4(), "new-organizer@example.invalid", "New organizer", True)
    auth_checks = []

    def test_db():
        with worker_db() as db:
            yield db

    def current_user():
        auth_checks.append(user.id)
        return user

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, current_user)
    with TestClient(app) as client:
        assert client.get("/api/events/dashboard/initial").status_code == 403
        with worker_db.begin() as db:
            db.add(OrganizerAccess(email=user.email))

        auth_checks.clear()
        first = client.get("/api/events/dashboard/initial")
        assert first.status_code == 200
        assert auth_checks == [user.id]
        profile = first.json()["photographer"]
        assert profile["email"] == user.email
        assert first.json()["events"] == []

        with worker_db.begin() as db:
            owner = db.get(Photographer, uuid.UUID(profile["id"]))
            db.add(Event(name="Own event", slug="own-event", drive_folder_id="folder", photographer=owner))

        combined = client.get("/api/events/dashboard/initial").json()
        assert combined.pop("photographer") == client.get("/api/auth/me").json()
        assert combined == client.get("/api/events?overview=true").json()
        assert [event["slug"] for event in combined["events"]] == ["own-event"]
        detail = client.get("/api/events/dashboard/initial?status=all&slug=own-event").json()
        assert [event["slug"] for event in detail["events"]] == ["own-event"]


def test_guest_folders_and_gallery_media_require_event_access(worker_db, monkeypatch):
    _, event_id = _queue_test_photo(worker_db)
    user = SupabaseUser(uuid.uuid4(), "guest@example.net", "Guest", True)

    def test_db():
        with worker_db() as db:
            yield db

    def drive_response(request):
        assert request.url.params["alt"] == "media"
        assert request.headers["range"] == "bytes=0-2"
        return httpx.Response(206, headers={"Content-Range": "bytes 0-2/32", "Accept-Ranges": "bytes"}, stream=httpx.ByteStream(b"abc"))

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    monkeypatch.setattr(guest_gallery.drive, "list_gallery_media", lambda db, event: {
        "image": {"id": "image", "name": "photo.jpg", "mimeType": "image/jpeg"},
        "video": {"id": "video", "name": "clip.mp4", "mimeType": "video/mp4"},
    })
    monkeypatch.setattr(guest_gallery.drive, "_google_tokens", lambda owner: {"provider_token": "test"})
    monkeypatch.setattr(guest_gallery, "httpx", SimpleNamespace(
        Client=lambda **kwargs: httpx.Client(transport=httpx.MockTransport(drive_response), **kwargs),
        HTTPError=httpx.HTTPError,
    ))
    path = "/api/public/events/test-event"
    with TestClient(app) as client:
        assert client.get(path + "/gallery").status_code == 401
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
        assert client.post(path + "/join").status_code == 200
        assert client.post(path + "/join").status_code == 200
        assert client.get("/api/public/my-events").json() == [{"slug": "test-event", "name": "Test event"}]
        assert client.get(path + "/gallery").json() == {"browsing": False, "photos": [], "videos": []}

        with worker_db.begin() as db:
            db.get(Event, event_id).gallery_browsing = True
        gallery = client.get(path + "/gallery").json()
        assert gallery["photos"][0]["name"] == "photo.jpg"
        assert gallery["videos"][0]["name"] == "clip.mp4"
        token = gallery["videos"][0]["token"]
        media = client.get(path + "/media", params={"token": token}, headers={"Range": "bytes=0-2"})
        assert media.status_code == 206
        assert media.headers["content-range"] == "bytes 0-2/32"
        assert media.content == b"abc"

        with worker_db.begin() as db:
            db.get(Event, event_id).gallery_browsing = False
        assert client.get(path + "/media", params={"token": token}).status_code == 404


def test_worker_skips_a_photo_locked_by_another_connection(worker_db):
    first_photo, _ = _queue_test_photo(worker_db)
    second_photo, _ = _queue_test_photo(worker_db, "-2")
    with worker_db.begin() as db:
        db.scalar(select(Photo).where(Photo.id == first_photo).with_for_update())
        assert indexing.claim_next_photo().photo_id == second_photo
    assert indexing.claim_next_photo().photo_id == first_photo


def test_existing_reindex_api_queues_photo_for_native_worker(worker_db, monkeypatch):
    photo_id, event_id = _queue_test_photo(worker_db)
    before = indexing.claim_next_photo()

    def get_test_db():
        with worker_db() as db:
            yield db

    def get_test_organizer(db: Session = Depends(get_db)):
        return db.scalars(select(Photographer)).one()

    monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
    monkeypatch.setitem(app.dependency_overrides, get_current_photographer, get_test_organizer)
    with TestClient(app) as client:
        response = client.post(f"/api/events/{event_id}/reindex")
    assert response.status_code == 200
    assert response.json() == {"queued": 1, "reset": 1, "photos_total": 1}
    after = indexing.claim_next_photo()
    assert after.photo_id == photo_id
    assert before.claim_id != after.claim_id


def test_worker_recovers_expired_claim_and_stores_single_embedding(worker_db, monkeypatch):
    photo_id, _ = _queue_test_photo(worker_db)
    first_claim = indexing.claim_next_photo()
    assert first_claim.photo_id == photo_id
    assert indexing.claim_next_photo() is None

    with worker_db.begin() as db:
        db.get(Photo, photo_id).index_available_at = func.now()
    recovered_claim = indexing.claim_next_photo()
    assert recovered_claim.photo_id == photo_id
    assert recovered_claim.claim_id != first_claim.claim_id

    downloads = []

    def download_photo(db, photographer, photo):
        downloads.append(photo.id)
        return b"test image"

    monkeypatch.setattr(indexing.drive_service, "download_photo_bytes", download_photo)
    monkeypatch.setattr(
        indexing.faces,
        "extract_faces",
        lambda image, *, max_pixels: [SimpleNamespace(embedding=[0.25] * 512, bbox=[1, 2, 3, 4])],
    )
    indexing.process_photo_indexing(first_claim)
    indexing.process_photo_indexing(recovered_claim)
    assert downloads == [photo_id]
    with worker_db() as db:
        photo = db.get(Photo, photo_id)
        assert photo.processing_status == "done"
        assert photo.index_claim_id is None
        assert photo.processed_at is not None
        embedding = db.scalars(select(FaceEmbedding).where(FaceEmbedding.photo_id == photo_id)).one()
        assert embedding.face_box == {"x1": 1, "y1": 2, "x2": 3, "y2": 4}


def test_reindex_during_inference_discards_the_old_result(worker_db, monkeypatch):
    photo_id, event_id = _queue_test_photo(worker_db)
    claim = indexing.claim_next_photo()
    monkeypatch.setattr(indexing.drive_service, "download_photo_bytes", lambda *args: b"test image")

    def detect_faces(image, *, max_pixels):
        with worker_db() as db:
            assert indexing.queue_event_reindex(db, db.get(Event, event_id)).queued == 1
        return [SimpleNamespace(embedding=[0.25] * 512)]

    monkeypatch.setattr(indexing.faces, "extract_faces", detect_faces)
    indexing.process_photo_indexing(claim)
    with worker_db() as db:
        assert db.get(Photo, photo_id).processing_status == "queued"
        assert db.scalar(select(func.count()).select_from(FaceEmbedding)) == 0


def test_indexing_backs_off_then_allows_manual_retry(worker_db, monkeypatch):
    photo_id, event_id = _queue_test_photo(worker_db)

    def unavailable(*args):
        raise OSError("temporary Drive failure")

    monkeypatch.setattr(indexing.drive_service, "download_photo_bytes", unavailable)
    for attempt in range(1, indexing.MAX_INDEX_ATTEMPTS + 1):
        claim = indexing.claim_next_photo()
        indexing.process_photo_indexing(claim)
        assert indexing.claim_next_photo() is None
        with worker_db.begin() as db:
            photo = db.get(Photo, photo_id)
            assert photo.index_attempts == attempt
            if attempt < indexing.MAX_INDEX_ATTEMPTS:
                assert photo.processing_status == "queued"
                photo.index_available_at = func.now()

    with worker_db() as db:
        assert db.get(Photo, photo_id).processing_status == "failed"
        event = db.get(Event, event_id)
        assert indexing.queue_pending_event_photos(db, event, retry_failed=False).queued == 0
        assert indexing.queue_pending_event_photos(db, event).queued == 1
        assert db.get(Photo, photo_id).index_attempts == 0


def test_maintenance_records_next_run_in_postgresql(worker_db, monkeypatch):
    with worker_db.begin() as db:
        db.add(WorkerSchedule(name="search_cleanup", next_run_at=func.now()))

    runs = []
    monkeypatch.setattr(worker, "cleanup_search_sessions", lambda: runs.append("cleanup"))
    worker.run_due_maintenance()
    worker.run_due_maintenance()
    assert runs == ["cleanup"]
    with worker_db() as db:
        next_run = db.get(WorkerSchedule, "search_cleanup").next_run_at
        assert next_run > db.scalar(select(func.now()))
        assert next_run.astimezone(worker.INDIA_TIME).hour == 3


@pytest.mark.parametrize("event_status", ["active", "archived"])
def test_permanent_delete_removes_only_the_owners_event_data(worker_db, monkeypatch, event_status):
    photo_id, event_id = _queue_test_photo(worker_db)
    other_photo_id, other_event_id = _queue_test_photo(worker_db, "-other")
    with worker_db.begin() as db:
        event = db.get(Event, event_id)
        event.status = event_status
        event_slug = event.slug
        owner_id = event.photographer_id
        other_owner_id = db.get(Event, other_event_id).photographer_id
        db.get(Photo, photo_id).preview_jpeg = b"test preview"
        db.get(Photo, other_photo_id).drive_file_id = db.get(Photo, photo_id).drive_file_id
        db.add_all([
            FaceEmbedding(photo_id=photo_id, embedding=[0.25] * 512),
            FaceEmbedding(photo_id=other_photo_id, embedding=[0.5] * 512),
            SearchSession(event_id=event_id, match_count=1),
            SearchSession(event_id=other_event_id, match_count=1),
        ])
    selected_owner = other_owner_id

    def get_test_db():
        with worker_db() as db:
            yield db

    def get_test_organizer(db: Session = Depends(get_db)):
        return db.get(Photographer, selected_owner)

    monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
    monkeypatch.setitem(app.dependency_overrides, get_current_photographer, get_test_organizer)
    with TestClient(app) as client:
        assert client.delete(f"/api/events/{event_id}/permanent").status_code == 404
        selected_owner = owner_id
        assert client.delete(f"/api/events/{event_id}/permanent").status_code == 204
        assert client.get(f"/api/public/events/{event_slug}").status_code == 404

    with worker_db() as db:
        assert db.get(Event, event_id) is None
        assert db.get(Photo, photo_id) is None
        assert db.scalars(select(FaceEmbedding.photo_id)).all() == [other_photo_id]
        assert db.scalars(select(SearchSession.event_id)).all() == [other_event_id]
        assert db.get(Photo, other_photo_id) is not None


def test_guest_link_works_only_when_owner_publishes(worker_db, monkeypatch):
    photo_id, event_id = _queue_test_photo(worker_db)
    with worker_db.begin() as db:
        event = db.get(Event, event_id)
        event.published = False
        slug = event.slug

    def get_test_db():
        with worker_db() as db:
            yield db

    def get_test_organizer(db: Session = Depends(get_db)):
        return db.scalars(select(Photographer)).one()

    monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
    monkeypatch.setitem(app.dependency_overrides, get_current_photographer, get_test_organizer)
    admin_url = f"/api/events/{event_id}"
    guest_url = f"/api/public/events/{slug}"
    with TestClient(app) as client:
        assert client.get(admin_url).json()["public_url"] == ""
        assert client.get(guest_url).status_code == 404
        assert client.head(guest_url).status_code == 404
        assert client.post(f"{admin_url}/publish").status_code == 409
        with worker_db.begin() as db:
            photo = db.get(Photo, photo_id)
            photo.face_count = 1
            photo.processed_at = func.now()
            photo.processing_status = "done"
        published = client.post(f"{admin_url}/publish")
        assert published.status_code == 200
        assert published.json()["public_url"].endswith(f"/me/myphotos?event={slug}")
        assert client.get(guest_url).json()["ready"] is True
        live = client.head(guest_url)
        assert live.status_code == 204
        assert live.headers["Cache-Control"] == "no-store"
        assert client.post(f"{admin_url}/unpublish").json()["public_url"] == ""
        assert client.get(guest_url).status_code == 404
        revoked = client.head(guest_url)
        assert revoked.status_code == 404
        assert revoked.headers["Cache-Control"] == "no-store"


def test_guest_photo_refresh_distinguishes_new_uploads_from_indexing(worker_db, monkeypatch):
    photo_id, event_id = _queue_test_photo(worker_db)
    now = datetime.now(timezone.utc)
    with worker_db.begin() as db:
        old = db.get(Photo, photo_id)
        old.created_at = now - timedelta(hours=2)
        old.face_count = 2
        old.processing_status = "done"
        db.add(SearchSession(event_id=event_id, guest_email="guest@example.net",
                             searched_at=now - timedelta(hours=1), match_count=1))
        db.add_all([
            Photo(event_id=event_id, drive_file_id="new-ready", filename="ready.jpg",
                  created_at=now, face_count=1, processing_status="done"),
            Photo(event_id=event_id, drive_file_id="new-indexing", filename="indexing.jpg",
                  created_at=now, processing_status="queued"),
        ])

    def get_test_db():
        with worker_db() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
    monkeypatch.setitem(app.dependency_overrides, get_current_user,
                        lambda: SupabaseUser(uuid.uuid4(), "guest@example.net", "Guest", True))
    monkeypatch.setattr(drive, "list_search_photo_ids",
                        lambda db, event: {"drive-photo", "new-ready", "new-indexing", "not-synced"})
    with TestClient(app) as client:
        url = "/api/public/events/test-event/photo-updates"
        response = client.get(url, params={"since": now.isoformat()})
        assert response.status_code == 200
        assert response.json() == {
            "ready": True, "new_searchable": 1, "new_indexing": 1, "new_other": 0, "waiting_for_sync": 1,
        }

        def unavailable_drive(db, event):
            raise HTTPException(403, "Drive permission unavailable")

        monkeypatch.setattr(drive, "list_search_photo_ids", unavailable_drive)
        partial = client.get(url, params={"since": now.isoformat()}).json()
        assert partial["waiting_for_sync"] is None
        assert partial["new_searchable"] == 1


def test_republished_event_renews_expired_matches_only_for_original_guest(worker_db, monkeypatch):
    photo_id, event_id = _queue_test_photo(worker_db)
    with worker_db.begin() as db:
        event = db.get(Event, event_id)
        event.published = False
        slug = event.slug
        photo = db.get(Photo, photo_id)
        photo.drive_url = "https://example.invalid/photo"
        photo.drive_revision = "test-revision"
        photo.processed_at = func.now()
        photo.face_count = 1
        search = SearchSession(event_id=event.id, guest_email="guest@example.net", match_count=1)
        db.add(search)
        db.flush()
        search_id = search.id

    def get_test_db():
        with worker_db() as db:
            yield db

    def get_test_organizer(db: Session = Depends(get_db)):
        return db.scalars(select(Photographer)).one()

    with monkeypatch.context() as expiry:
        expiry.setattr(settings, "photo_access_token_minutes", -1)
        expired_token = create_photo_access_token(event_id, photo_id, search_id, "test-revision")

    guest = SupabaseUser(uuid.uuid4(), "guest@example.net", "Guest", True)
    monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
    monkeypatch.setitem(app.dependency_overrides, get_current_photographer, get_test_organizer)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: guest)
    guest_url = f"/api/public/events/{slug}"
    body = {"photos": [{"id": str(photo_id), "access_token": expired_token}]}
    with TestClient(app) as client:
        assert client.post(f"{guest_url}/photos/renew", json=body).status_code == 404
        assert client.post(f"/api/events/{event_id}/publish").status_code == 200
        assert client.head(guest_url).status_code == 204
        assert client.get(f"{guest_url}/photos/{photo_id}/thumbnail", params={"token": expired_token}).status_code == 403
        result = client.post(f"{guest_url}/photos/renew", json=body)
        assert result.status_code == 200
        [photo] = result.json()
        assert photo["id"] == str(photo_id)
        assert verify_photo_access_token(photo["access_token"], event_id, photo_id, "test-revision") == search_id
        monkeypatch.setitem(app.dependency_overrides, get_current_user,
                            lambda: SupabaseUser(uuid.uuid4(), "other@example.net", "Other", True))
        assert client.post(f"{guest_url}/photos/renew", json=body).json() == []
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: guest)
        assert client.delete(f"/api/events/search-sessions/{search_id}").status_code == 204
        assert client.post(f"{guest_url}/photos/renew", json=body).json() == []


def test_guest_can_restore_search_matches_after_reloading(worker_db, monkeypatch):
    photo_id, event_id = _queue_test_photo(worker_db)
    embedding = [1.0] + [0.0] * 511
    with worker_db.begin() as db:
        slug = db.get(Event, event_id).slug
        photo = db.get(Photo, photo_id)
        photo.drive_url = "https://example.invalid/photo"
        photo.drive_revision = "original"
        photo.processed_at = func.now()
        photo.face_count = 1
        db.add(FaceEmbedding(photo_id=photo_id, embedding=embedding))

    def get_test_db():
        with worker_db() as db:
            yield db

    guest = SupabaseUser(uuid.uuid4(), "guest@example.net", "Guest", True)
    monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
    monkeypatch.setitem(app.dependency_overrides, public.get_search_user, lambda: guest)
    monkeypatch.setattr(indexing.faces, "primary_face_embedding", lambda selfie: embedding)
    guest_url = f"/api/public/events/{slug}"
    with TestClient(app) as client:
        assert client.get(f"{guest_url}/photos/matches").json() is None
        response = client.post(f"{guest_url}/search", data={"privacy_consent": "true"},
                               files={"selfie": ("selfie.jpg", b"test input", "image/jpeg")})
        assert response.status_code == 200
        search_id = uuid.UUID(response.json()["session_id"])
        reopened = client.get(f"{guest_url}/photos/matches")
        assert reopened.status_code == 200
        assert reopened.headers["Cache-Control"] == "private, no-store"
        [photo] = reopened.json()["photos"]
        assert photo["id"] == str(photo_id)
        assert verify_photo_access_token(photo["access_token"], event_id, photo_id, "original") == search_id
        monkeypatch.setitem(app.dependency_overrides, public.get_search_user,
                            lambda: SupabaseUser(uuid.uuid4(), "guest@example.net", "Other account", True))
        assert client.get(f"{guest_url}/photos/matches").json() is None
        monkeypatch.setitem(app.dependency_overrides, public.get_search_user, lambda: guest)
        with worker_db.begin() as db:
            db.get(Event, event_id).published = False
        assert client.get(f"{guest_url}/photos/matches").status_code == 404
        with worker_db.begin() as db:
            db.get(Event, event_id).published = True
            db.get(Photo, photo_id).drive_revision = "changed"
        assert client.get(f"{guest_url}/photos/matches").json()["photos"] == []


def test_zip_download_preserves_originals_and_checks_each_photo(worker_db, monkeypatch):
    photo_id, event_id = _queue_test_photo(worker_db)
    original = b"original Drive file bytes"
    with worker_db.begin() as db:
        event = db.get(Event, event_id)
        slug = event.slug
        photo = db.get(Photo, photo_id)
        photo.drive_url = "https://example.invalid/photo"
        photo.processed_at = func.now()
        photo.processing_status = "done"
        session = SearchSession(event_id=event_id, match_count=1)
        db.add(session)
        db.flush()
        token = create_photo_access_token(event_id, photo_id, session.id)

    def get_test_db():
        with worker_db() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
    monkeypatch.setattr(indexing.drive_service, "download_photo_bytes", lambda *args: original)
    with TestClient(app) as client:
        path = f"/api/public/events/{slug}"
        request = {"photos": [{"id": str(photo_id), "access_token": token}]}
        response = client.post(f"{path}/download-zip", json=request)
        assert response.status_code == 200
        with ZipFile(BytesIO(response.content)) as archive:
            assert archive.namelist() == ["test.jpg"]
            assert archive.read("test.jpg") == original
        single = client.get(f"{path}/photos/{photo_id}/download", params={"token": token})
        assert single.content == original
        assert single.headers["content-disposition"].startswith("attachment")
        request["photos"][0]["access_token"] = "invalid"
        assert client.post(f"{path}/download-zip", json=request).status_code == 403
