import argparse
import logging
import time
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.database import SessionLocal
from app.models import Event, Photographer, WorkerHeartbeat, WorkerSchedule
from app.services import drive as drive_service
from app.services.faces import face_analysis
from app.services.indexing import claim_next_photo, process_photo_indexing, queue_pending_event_photos
from app.services.privacy import delete_expired_search_sessions

logger = logging.getLogger(__name__)
INDIA_TIME = timezone(timedelta(hours=5, minutes=30))


def sync_active_events() -> None:
    with SessionLocal.begin() as db:
        events = db.scalars(
            select(Event)
            .join(Photographer, Photographer.id == Event.photographer_id)
            .where(Event.status == "active", Event.sync_status.in_(("idle", "retry")), Photographer.google_oauth_token.is_not(None))
            .with_for_update(of=Event, skip_locked=True)
        ).all()
        for event in events:
            event.sync_status = "queued"


def run_requested_sync() -> None:
    with SessionLocal.begin() as db:
        event = db.scalar(select(Event).where(Event.status == "active", Event.sync_status == "queued")
                          .order_by(Event.updated_at, Event.id).limit(1).with_for_update(skip_locked=True))
        if event is None:
            return
        try:
            with db.begin_nested():
                drive_service.sync_event_photos(db, event.photographer, event)
                queue_pending_event_photos(db, event, retry_failed=False, commit=False)
        except Exception as exc:
            logger.exception("Drive sync failed for event %s", event.id)
            event.sync_status = "failed" if isinstance(exc, HTTPException) and exc.status_code < 500 else "retry"
            event.sync_error = str(exc.detail) if isinstance(exc, HTTPException) else "Drive sync failed. Try again."
            return
        event.last_synced_at = func.now()
        event.sync_status = "idle"
        event.sync_error = None


def record_heartbeat() -> None:
    with SessionLocal.begin() as db:
        db.execute(insert(WorkerHeartbeat).values(id=1, seen_at=func.now()).on_conflict_do_update(
            index_elements=[WorkerHeartbeat.id], set_={"seen_at": func.now()}
        ))


def cleanup_search_sessions() -> None:
    with SessionLocal() as db:
        count = delete_expired_search_sessions(db)
        logger.info("Removed %s expired search records", count)


def _next_cleanup(now: datetime) -> datetime:
    local_now = now.astimezone(INDIA_TIME)
    next_run = local_now.replace(hour=3, minute=0, second=0, microsecond=0)
    if next_run <= local_now:
        next_run += timedelta(days=1)
    return next_run


def run_due_maintenance() -> None:
    # Keep the schedule row locked on its own connection. The Drive and privacy
    # services manage their own transactions and may commit while a job runs.
    with SessionLocal.begin() as db:
        schedule = db.scalar(
            select(WorkerSchedule)
            .where(WorkerSchedule.next_run_at <= func.now())
            .order_by(WorkerSchedule.next_run_at, WorkerSchedule.name)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if schedule is None:
            return

        try:
            if schedule.name == "drive_sync":
                sync_active_events()
            else:
                cleanup_search_sessions()
        except Exception:
            logger.exception("Scheduled job %s failed", schedule.name)
            schedule.next_run_at = db.scalar(select(func.clock_timestamp())) + timedelta(minutes=1)
            return

        now = db.scalar(select(func.clock_timestamp()))
        if schedule.name == "drive_sync":
            schedule.next_run_at = now + timedelta(minutes=max(settings.auto_sync_interval_minutes, 1))
        else:
            schedule.next_run_at = _next_cleanup(now)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the SmartGallery PostgreSQL worker.")
    parser.add_argument("--once", action="store_true", help="Process one cycle and exit.")
    parser.add_argument("--prepare-model", action="store_true", help="Load the face model and exit.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.prepare_model:
        face_analysis()
        logger.info("Face model is ready")
        return
    logger.info("SmartGallery worker started")
    next_maintenance = 0.0
    try:
        while True:
            try:
                if time.monotonic() >= next_maintenance:
                    record_heartbeat()
                    run_due_maintenance()
                    next_maintenance = time.monotonic() + 10
                run_requested_sync()
                claim = claim_next_photo()
                if claim is not None:
                    process_photo_indexing(claim)
                if args.once:
                    return
                if claim is None:
                    time.sleep(2)
            except OperationalError:
                if args.once:
                    raise
                logger.exception("Worker database connection failed, retrying in 5 seconds")
                time.sleep(5)
    except KeyboardInterrupt:
        logger.info("SmartGallery worker stopped")


if __name__ == "__main__":
    main()
