from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from urllib.parse import urlparse


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local"),
        env_file_encoding="utf-8",
    )

    app_name: str = "SmartGallery"
    app_version: str = "0.1.0"
    app_environment: str = "production"
    debug: bool = False
    expose_api_docs: bool = False
    secret_key: str = ""
    local_dev_auth: bool = False
    local_dev_auth_token: str = ""
    local_test_guest_token: str = ""
    local_dev_user_email: str = "developer@localhost"
    admin_email: str = ""

    database_url: str = ""
    redis_url: str = ""
    # Read legacy dotenv files during upgrades without using their broker settings.
    celery_broker_url: str = Field(default="", exclude=True, repr=False)
    celery_result_backend: str = Field(default="", exclude=True, repr=False)

    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_audience: str = "authenticated"
    google_client_id: str = ""
    google_client_secret: str = ""

    max_face_distance: float = Field(default=0.4, gt=0, le=2, validation_alias=AliasChoices("MAX_FACE_DISTANCE", "SIMILARITY_THRESHOLD"))
    max_search_results: int = 200
    face_model_name: str = "buffalo_l"
    face_model_root: str = "~/.insightface"
    face_detection_size: int = 640
    face_detection_fallback_size: int = 1024
    auto_sync_interval_minutes: int = 30
    index_lease_seconds: int = Field(default=900, ge=1)
    max_drive_image_pixels: int = Field(default=64_000_000, ge=1)
    max_drive_photo_bytes: int = Field(default=32 * 1024 * 1024, ge=1)
    search_parallelism: int = Field(default=2, ge=1, le=16)
    face_group_second_pass: bool = False

    max_selfie_bytes: int = 8 * 1024 * 1024
    max_image_pixels: int = 25_000_000
    public_searches_per_minute: int = 60
    trusted_proxy_hops: int = 0
    photo_access_token_minutes: int = 15
    search_session_retention_days: int = 30

    frontend_url: str = "http://localhost:3000"

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, value: object) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "on", "debug", "development", "dev"}:
                return True
            if normalized in {"0", "false", "no", "off", "release", "production", "prod"}:
                return False
        return bool(value)

    @model_validator(mode="after")
    def validate_security_settings(self):
        normalized_secret = self.secret_key.lower()
        placeholder_markers = ("change-me", "replace-with", "your-secret", "example")
        if len(self.secret_key) < 32 or any(
            marker in normalized_secret for marker in placeholder_markers
        ):
            raise ValueError("SECRET_KEY must be a random value of at least 32 characters")
        if not self.supabase_jwt_audience.strip():
            raise ValueError("SUPABASE_JWT_AUDIENCE must not be empty")
        if self.max_selfie_bytes < 1024:
            raise ValueError("MAX_SELFIE_BYTES must be at least 1024")
        if self.public_searches_per_minute < 1:
            raise ValueError("PUBLIC_SEARCHES_PER_MINUTE must be at least 1")
        if self.search_session_retention_days < 1:
            raise ValueError("SEARCH_SESSION_RETENTION_DAYS must be at least 1")
        if self.local_test_guest_token:
            local_hosts = {"127.0.0.1", "localhost", "::1"}
            if (self.app_environment.lower() != "development" or len(self.local_test_guest_token) < 32
                or urlparse(self.database_url).hostname not in local_hosts
                or urlparse(self.frontend_url).hostname not in local_hosts):
                raise ValueError("LOCAL_TEST_GUEST_TOKEN requires local development and at least 32 characters")
        if self.local_dev_auth:
            if self.app_environment.lower() != "development":
                raise ValueError("LOCAL_DEV_AUTH is only allowed in development")
            if len(self.local_dev_auth_token) < 32:
                raise ValueError("LOCAL_DEV_AUTH_TOKEN must be at least 32 characters")
            local_hosts = {"127.0.0.1", "localhost", "::1"}
            if urlparse(self.database_url).hostname not in local_hosts:
                raise ValueError("LOCAL_DEV_AUTH requires a loopback database")
            if urlparse(self.frontend_url).hostname not in local_hosts:
                raise ValueError("LOCAL_DEV_AUTH requires a loopback frontend URL")
        return self


settings = Settings()
