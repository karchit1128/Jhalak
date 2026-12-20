from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth import SupabaseUser, can_organize, get_current_user, is_admin, require_admin, require_organizer
from app.database import get_db
from app.schemas import PhotographerResponse, SyncProfileRequest
from app.models import OrganizerAccess
from app.services.photographer import upsert_photographer

router = APIRouter(prefix="/auth", tags=["auth"])


class OrganizerGrant(BaseModel):
    email: str = Field(max_length=255, pattern=r"^[^\s@/]+@[^\s@/]+\.[^\s@/]+$")


@router.get("/access")
def access(user: SupabaseUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"admin": is_admin(user), "organizer": can_organize(user, db)}


@router.get("/organizers", dependencies=[Depends(require_admin)])
def list_organizers(db: Session = Depends(get_db)):
    return list(db.scalars(select(OrganizerAccess.email).order_by(OrganizerAccess.email)))


@router.post("/organizers", status_code=204, dependencies=[Depends(require_admin)])
def grant_organizer(body: OrganizerGrant, db: Session = Depends(get_db)):
    db.execute(insert(OrganizerAccess).values(email=body.email.lower()).on_conflict_do_nothing())
    db.commit()


@router.delete("/organizers/{email}", status_code=204)
def revoke_organizer(email: str, admin: SupabaseUser = Depends(require_admin), db: Session = Depends(get_db)):
    if email.lower() == admin.email.lower():
        raise HTTPException(400, "The configured administrator always has access.")
    db.execute(delete(OrganizerAccess).where(OrganizerAccess.email == email.lower()))
    db.commit()


@router.post("/sync-profile", response_model=PhotographerResponse)
def sync_profile(
    body: SyncProfileRequest,
    user: SupabaseUser = Depends(require_organizer),
    db: Session = Depends(get_db),
):
    photographer = upsert_photographer(db, user, body)
    return PhotographerResponse(
        id=photographer.id,
        name=photographer.name,
        email=photographer.email,
        has_drive_access=photographer.google_oauth_token is not None,
        created_at=photographer.created_at,
    )


@router.get("/me", response_model=PhotographerResponse)
def get_me(
    user: SupabaseUser = Depends(require_organizer),
    db: Session = Depends(get_db),
):
    photographer = upsert_photographer(db, user, SyncProfileRequest())
    return PhotographerResponse(
        id=photographer.id,
        name=photographer.name,
        email=photographer.email,
        has_drive_access=photographer.google_oauth_token is not None,
        created_at=photographer.created_at,
    )


@router.post("/logout")
def logout():
    return {"status": "ok"}
