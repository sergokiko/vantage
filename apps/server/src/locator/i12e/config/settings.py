"""Typed configuration from environment variables (prefix ``LOCATOR_``) or ``.env``."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

TilesetKind = Literal["google", "ion", "url", "local", "synthetic", "none"]


class TilesetSettings(BaseModel):
    kind: TilesetKind = "google"
    location: str | None = None  # URL (kind=url) or tileset.json path (kind=local)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LOCATOR_", env_file=".env", env_nested_delimiter="__", extra="ignore")

    # reference scene
    tileset: TilesetSettings = TilesetSettings()
    google_maps_api_key: SecretStr | None = None
    public_maps_api_key: SecretStr | None = None  # browser key (restrict by HTTP referrer); defaults to the above
    cesium_ion_token: SecretStr | None = None

    # AI geolocation + geocoding
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-5"
    geocoder: Literal["auto", "google", "ion", "nominatim", "none"] = "auto"

    # runtime
    data_dir: Path = Path("var")
    max_upload_mb: int = 1024
    media_ttl_hours: int = 24
    device: str = "cpu"  # torch MPS aborts on macOS 14 for LightGlue ops; see kornia_matchers.py
    workers: int = 1
    youtube_enabled: bool = True
    # A link's video is downloaded whole up to this length (the user then picks one flight in it);
    # a longer one is cut to its start, which is slower (yt-dlp streams it through ffmpeg).
    youtube_max_minutes: float = 20.0
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    demo: bool = False  # synthetic city, no keys needed

    @property
    def effective_tileset(self) -> TilesetSettings:
        return TilesetSettings(kind="synthetic") if self.demo else self.tileset

    def secret(self, value: SecretStr | None) -> str | None:
        raw = value.get_secret_value().strip() if value is not None else ""
        return raw or None
