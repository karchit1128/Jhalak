from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check():
    return {"status": "ok", "version": settings.app_version}


@router.get("/ready")
def readiness_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1 FROM worker_heartbeat LIMIT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(503, "The database or required migration is unavailable.") from exc
    return {"status": "ready"}
