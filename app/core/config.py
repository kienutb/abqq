"""Application settings and YAML configuration loader."""

from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional
import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"


def load_yaml(file_name: str) -> Dict[str, Any]:
    """Tải nội dung file cấu hình YAML từ thư mục config/."""
    file_path = CONFIG_DIR / file_name
    if not file_path.exists():
        return {}
    with open(file_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


class Settings(BaseSettings):
    """Cấu hình ứng dụng đọc từ biến môi trường và file .env."""
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = Field(default="development")
    DEBUG: bool = Field(default=False)
    APP_HOST: str = Field(default="127.0.0.1")
    APP_PORT: int = Field(default=9000)

    CORS_ORIGINS: str = Field(default="http://localhost:3000,http://localhost:5173,http://127.0.0.1:5173,http://localhost:9000,http://127.0.0.1:9000")

    DATABASE_URL: str = Field(default="sqlite:///./data/aqbb.db")
    GEMINI_API_KEY: Optional[str] = Field(default=None)
    GEMINI_API_KEYS: Optional[str] = Field(default=None)
    GEMINI_KEY_ROTATION_STRATEGY: str = Field(default="round_robin")
    GEMINI_KEY_COOLDOWN_SEC: int = Field(default=60)
    GEMINI_KEY_MAX_COOLDOWN_SEC: int = Field(default=600)
    GEMINI_MODEL: str = Field(default="gemini-helium")
    GEMINI_FAST_MODEL: str = Field(default="gemini-3.5-flash-lite")
    GEMINI_FALLBACK_MODELS: str = Field(
        default="gemini-helium,gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.6-flash"
    )

    SECRET_KEY: str = Field(default="dev-only-change-in-production-aqbb-secret-key")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=480)
    COOKIE_SECURE: bool = Field(default=False)
    SEED_DEMO_USERS: bool = Field(default=False)
    ADMIN_USERNAME: Optional[str] = Field(default=None)
    ADMIN_PASSWORD: Optional[str] = Field(default=None)

    DATA_DIR: str = Field(default="./data")
    UPLOAD_DIR: str = Field(default="./data/uploads")
    BANKS_DIR: str = Field(default="./data/banks")
    LOG_LEVEL: str = Field(default="INFO")

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def gemini_fallback_list(self) -> List[str]:
        return [m.strip() for m in self.GEMINI_FALLBACK_MODELS.split(",") if m.strip()]

    @property
    def gemini_api_key_list(self) -> List[str]:
        raw_parts: List[str] = []
        for raw in (self.GEMINI_API_KEYS, self.GEMINI_API_KEY):
            if raw:
                for token in raw.replace(";", ",").replace("\n", ",").split(","):
                    cleaned = token.strip()
                    if cleaned and cleaned not in raw_parts:
                        raw_parts.append(cleaned)
        return raw_parts


class AppConfig:
    """Tập hợp toàn bộ cấu hình hệ thống: biến môi trường + YAML nghiệp vụ."""
    def __init__(self, settings: Settings):
        self.settings = settings
        self.qd1059 = load_yaml("qd1059.yaml")
        self.bloom = load_yaml("bloom.yaml")
        self.models = load_yaml("models.yaml")
        self.critic_thresholds = load_yaml("critic_thresholds.yaml")


@lru_cache()
def get_settings() -> Settings:
    """Singleton instance cho Settings."""
    return Settings()


@lru_cache()
def get_app_config() -> AppConfig:
    """Singleton instance cho AppConfig."""
    return AppConfig(get_settings())

