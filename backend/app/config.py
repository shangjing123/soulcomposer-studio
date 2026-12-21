from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT.parent / ".env", ROOT / ".env"), extra="ignore")

    mock_mode: bool = True
    melody_review_only: bool = False
    songwriting_enabled: bool = False
    melody_index_path: Path | None = None
    local_music_engine: Literal["sample", "acestep"] = "sample"
    ace_instrumental: bool = False
    ace_bin_dir: Path = ROOT.parent / ".tools" / "ace" / "build"
    ace_guide_synth: Path | None = None
    ace_check_zh: bool = False
    ace_models_dir: Path = ROOT.parent / ".data" / "ace" / "models"
    gemini_api_key: SecretStr = SecretStr("")
    kilo_api_key: SecretStr = SecretStr("")
    gemini_text_model: Literal["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-2.5-flash-lite"] = "gemini-3.1-flash-lite"

    task_backend: Literal["local", "celery"] = "local"
    data_dir: Path = ROOT.parent / ".data"
    redis_url: str = "redis://localhost:6379/0"
    mock_full_duration_sec: float = Field(default=180.0, ge=1, le=210)
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000",
                               "http://localhost:3002", "http://127.0.0.1:3002"]
    max_upload_bytes: int = 20 * 1024 * 1024
    task_lease_seconds: int = Field(default=660, ge=60, le=3600)

    @property
    def music_engine(self) -> str:
        return self.local_music_engine if self.mock_mode else "lyria"

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key.get_secret_value().strip())

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "state.sqlite3"
