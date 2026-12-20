import uuid
import ipaddress
import secrets
from dataclasses import dataclass

import httpx
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt.exceptions import PyJWTError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import OrganizerAccess, Photographer

security = HTTPBearer(auto_error=False)
LOCAL_DEV_USER_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
supabase_http = httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0), limits=httpx.Limits(
    max_connections=24, max_keepalive_connections=12, keepalive_expiry=60,
))


@dataclass
class SupabaseUser:
    id: uuid.UUID
    email: str
    name: str | None
    email_confirmed: bool = False


def _user_from_supabase_payload(data: dict) -> SupabaseUser:
    user_id = data.get("id") or data.get("sub")
    email = data.get("email")
    if not user_id or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
        )

    metadata = data.get("user_metadata") or {}
    name = metadata.get("jhalak_name") or metadata.get("full_name") or metadata.get("name")
    name = name.strip()[:255] if isinstance(name, str) else None

    return SupabaseUser(
        id=uuid.UUID(str(user_id)),
        email=email,
        name=name,
    )


def _verify_via_supabase_api(token: str) -> SupabaseUser | None:
    """Validate token with Supabase Auth API (works with all signing key types)."""
    if not settings.supabase_url or not settings.supabase_service_role_key:
        return None

    try:
        response = supabase_http.send(httpx.Request(
            "GET",
            f"{settings.supabase_url.rstrip('/')}/auth/v1/user",
            headers={
                "Authorization": f"Bearer {token}",
                "apikey": settings.supabase_service_role_key,
            },
        ))
    except httpx.HTTPError as exc:
        if not settings.supabase_jwt_secret:
            raise HTTPException(503, "Sign-in service is temporarily unavailable.") from exc
        return None

    if response.status_code != 200:
        if not settings.supabase_jwt_secret:
            if response.status_code in {401, 403}:
                raise HTTPException(401, "Session expired. Sign in again.")
            raise HTTPException(503, "Sign-in service is temporarily unavailable.")
        return None

    data = response.json()
    user = _user_from_supabase_payload(data)
    user.email_confirmed = bool(data.get("email_confirmed_at"))
    return user


def _verify_via_jwt_secret(token: str) -> SupabaseUser:
    """Fallback for legacy HS256 JWT secret."""
    if not settings.supabase_jwt_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase JWT secret not configured",
        )

    try:
        issuer = f"{settings.supabase_url.rstrip('/')}/auth/v1"
        payload = jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            audience=settings.supabase_jwt_audience,
            issuer=issuer,
        )
    except PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    return _user_from_supabase_payload(payload)


def decode_supabase_jwt(token: str) -> SupabaseUser:
    user = _verify_via_supabase_api(token)
    if user is not None:
        return user

    return _verify_via_jwt_secret(token)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> SupabaseUser:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header required",
        )

    if settings.local_test_guest_token and secrets.compare_digest(credentials.credentials, settings.local_test_guest_token):
        raise HTTPException(403, "Test guest access is limited to photo search.")

    if settings.local_dev_auth and secrets.compare_digest(
        credentials.credentials, settings.local_dev_auth_token
    ):
        client_host = request.client.host if request.client else ""
        try:
            is_loopback = ipaddress.ip_address(client_host).is_loopback
        except ValueError:
            is_loopback = client_host == "localhost"
        if not is_loopback:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Local development authentication requires a loopback client",
            )
        return SupabaseUser(
            id=LOCAL_DEV_USER_ID,
            email=settings.local_dev_user_email,
            name="Local Developer",
        )

    return decode_supabase_jwt(credentials.credentials)


def is_admin(user: SupabaseUser) -> bool:
    email = settings.admin_email.strip().lower()
    return bool(email and user.email_confirmed and user.email.lower() == email)


def can_organize(user: SupabaseUser, db: Session) -> bool:
    if is_admin(user) or (settings.local_dev_auth and user.id == LOCAL_DEV_USER_ID):
        return True
    return user.email_confirmed and db.get(OrganizerAccess, user.email.lower()) is not None


def require_admin(user: SupabaseUser = Depends(get_current_user)) -> SupabaseUser:
    if not is_admin(user):
        raise HTTPException(403, "Administrator access required.")
    return user


def require_organizer(
    user: SupabaseUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SupabaseUser:
    if not can_organize(user, db):
        raise HTTPException(403, "Organizer access is required.")
    return user


def get_current_photographer(
    user: SupabaseUser = Depends(require_organizer),
    db: Session = Depends(get_db),
) -> Photographer:
    photographer = (
        db.query(Photographer)
        .filter(Photographer.supabase_user_id == user.id)
        .first()
    )
    if photographer is None:
        photographer = (
            db.query(Photographer).filter(Photographer.email == user.email, Photographer.supabase_user_id.is_(None)).first()
        )
    if photographer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Photographer profile not found. Call /auth/sync-profile first.",
        )
    return photographer
